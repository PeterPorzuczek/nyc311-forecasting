"""Standalone persistence: durable journal slot, lease takeover and sequence CAS.

A successor finishes its predecessor's pending operation before accepting another
one. A delayed old writer can only replay that immutable operation, never revert a
newer document. No multi-document transactions or replica set are required.
"""
from __future__ import annotations

import os
import threading
from datetime import timedelta
from uuid import uuid4

from bson import BSON
from pymongo import MongoClient, ReplaceOne, ReturnDocument, UpdateOne
from pymongo.errors import BulkWriteError, DuplicateKeyError
from pymongo.write_concern import WriteConcern

from pipeline.common import Config, ConfigError, LeaseLost, ModelingError, SCHEMA, digest, instant, local_created_date, utcnow


class MongoDBHandler:
    def __init__(self, config=None, uri=None, db_name=None):
        self.config = config or Config()
        self.db_name = db_name or os.getenv("MONGO_DB_NAME", "nyc311_forecasting")
        self.client = MongoClient(uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
                                  serverSelectionTimeoutMS=self.config.mongo_timeout_ms,
                                  connectTimeoutMS=self.config.mongo_timeout_ms,
                                  socketTimeoutMS=60000, tz_aware=True, retryWrites=False)
        self.db = self.client.get_database(self.db_name, write_concern=WriteConcern(w=1, j=True))
        self.client.admin.command("ping")

    def close(self):
        self.client.close()

    def get_collection(self, name):
        return self.db[name]

    def healthcheck(self, write=False):
        self.client.admin.command("ping")
        self.db.raw_current.find_one({}, {"_id": 1})
        if write:
            key = "health:" + uuid4().hex
            self.db.healthchecks.create_index("expires_at", expireAfterSeconds=0)
            self.db.healthchecks.insert_one({"_id": key, "expires_at": utcnow() + timedelta(minutes=10)})
            self.db.healthchecks.delete_one({"_id": key})
        return {"status": "ok", "database": self.db_name,
                "server_version": self.client.server_info()["version"]}

    def ensure_indexes(self):
        existing = self.db.raw_current.find_one({}, {"source": 1})
        if existing and existing.get("source") != self.config.source:
            raise ConfigError("raw_current belongs to a different or unknown source; use a separate database")
        indexes = {
            "raw_current": [([("unique_key", 1)], True), ([("created_day", 1)], False),
                            ([("source_payload.status", 1), ("last_checked_at", 1)], False)],
            "raw_history": [([("unique_key", 1), ("revision", 1)], True), ([("observed_at", 1)], False)],
            "journal": [([("status", 1)], False)],
            "dataset_coverage": [([("source_observed_at", 1)], False)],
            "snapshot_rows": [([("snapshot_id", 1), ("unique_key", 1)], True)],
            "snapshot_coverage": [([("snapshot_id", 1), ("date", 1)], True)],
            "daily_counts": [([("dataset_id", 1), ("date", 1), ("borough", 1), ("complaint_type_group", 1)], True)],
            "features": [([("dataset_id", 1), ("date", 1), ("borough", 1), ("complaint_type_group", 1)], True)],
            "forecasts": [([("forecast_run_id", 1), ("target_date", 1), ("borough", 1), ("complaint_type_group", 1)], True)],
            "forecast_evaluations": [([("forecast_id", 1), ("label_version", 1)], True)],
            "prediction_results": [([("status", 1), ("issued_at", -1)], False)],
            "models": [([("config_hash", 1), ("trained_at", -1)], False)],
        }
        for name, specs in indexes.items():
            for keys, unique in specs:
                self.db[name].create_index(keys, unique=unique)

    def bulk_upsert(self, collection_name, operations):
        if not operations:
            return {"upserted": 0, "modified": 0}
        return self.db[collection_name].bulk_write(operations, ordered=True)

    def lease(self, name="ingestion", owner=None):
        return MongoLease(self, name, owner)

    def observe(self, payload, ingestion_run_id, lease, observed_at=None, fail_at=None):
        lease.check()
        lease.recover()
        observed = observed_at or utcnow()
        key = payload.get("unique_key")
        old = self.db.raw_current.find_one({"_id": key}) if isinstance(key, str) and key else None
        outcome, mutation = self.prepare_observation(payload, ingestion_run_id, old, observed)
        if mutation:
            lease.commit(mutation["collection"], mutation["key"], mutation["document"], history=mutation["history"], fail_at=fail_at)
        return outcome

    def prepare_observation(self, payload, ingestion_run_id, old, observed):
        key = payload.get("unique_key")
        if not isinstance(key, str) or not key.strip():
            return "quarantined", {"collection": "quarantine", "key": uuid4().hex, "history": None,
                "document": {"source_payload": payload, "reason": "missing_or_nontext_unique_key",
                             "observed_at": observed, "ingestion_run_id": ingestion_run_id}}
        try:
            created = local_created_date(payload["created_date"], self.config.business_timezone)
        except (KeyError, ValueError, TypeError):
            return "quarantined", {"collection": "quarantine", "key": uuid4().hex, "history": None,
                "document": {"source_payload": payload, "reason": "invalid_created_date",
                             "observed_at": observed, "ingestion_run_id": ingestion_run_id}}
        source_updated = instant(payload[":updated_at"]) if payload.get(":updated_at") else None
        if old and (observed < old["last_seen_at"] or
                    (source_updated and old.get("source_updated_at") and source_updated < old["source_updated_at"])):
            return "stale_ignored", None
        phash = digest({k: v for k, v in payload.items() if not k.startswith(":")})
        changed = old is None or old["payload_hash"] != phash
        area = str(payload.get("borough", "UNKNOWN")).upper()
        area = area if area in self.config.boroughs else "UNKNOWN"
        category = payload.get("complaint_type", "OTHER")
        category = category if category in self.config.categories else "OTHER"
        revision = (old["revision"] if old else 0) + int(changed)
        document = {"_id": key, "unique_key": key, "source": self.config.source,
                    "source_payload": payload, "payload_hash": phash, "first_seen_at": old["first_seen_at"] if old else observed,
                    "last_seen_at": observed, "last_checked_at": observed,
                    "last_changed_at": observed if changed else old["last_changed_at"],
                    "source_updated_at": source_updated, "revision": revision, "ingestion_run_id": ingestion_run_id,
                    "schema_version": SCHEMA, "created_day": created, "borough": area,
                    "complaint_type_group": category}
        history = {**document, "observed_at": observed} if changed else None
        outcome = "inserted" if old is None else "source_changed" if changed else "unchanged"
        return outcome, {"collection": "raw_current", "key": key, "document": document, "history": history}

    def bulk_upsert_documents(self, documents, ingestion_run_id, lease, observed_at=None, fail_at=None):
        result = {k: 0 for k in ("inserted", "source_changed", "unchanged", "quarantined", "stale_ignored")}
        observed = observed_at or utcnow()
        for offset in range(0, len(documents), self.config.write_batch_size):
            lease.recover()
            chunk = documents[offset:offset + self.config.write_batch_size]
            keys = [p["unique_key"] for p in chunk if isinstance(p.get("unique_key"), str)]
            if len(set(keys)) != len(keys):
                # Multiple observations of one key must preserve every transition.
                for payload in chunk:
                    result[self.observe(payload, ingestion_run_id, lease, observed)] += 1
                continue
            existing = {d["_id"]: d for d in self.db.raw_current.find({"_id": {"$in": keys}}, {"source_payload": 0})}
            mutations = []
            for payload in chunk:
                key = payload.get("unique_key")
                old = existing.get(key) if isinstance(key, str) else None
                outcome, mutation = self.prepare_observation(payload, ingestion_run_id, old, observed)
                result[outcome] += 1
                if mutation:
                    mutations.append(mutation)
            if mutations:
                lease.commit_batch(mutations, fail_at=fail_at)
        return result


class MongoLease:
    def __init__(self, handler, name, owner):
        self.handler, self.db, self.name = handler, handler.db, name
        self.owner = owner or uuid4().hex
        self.seconds = handler.config.lease_seconds
        self.stop = threading.Event()
        self.lost = False
        self.thread = None

    def __enter__(self):
        try:
            self.db.pipeline_locks.update_one({"_id": self.name}, {"$setOnInsert": {
                "owner": None, "expires_at": utcnow() - timedelta(days=1), "fence": 0, "sequence": 0, "pending": None}}, upsert=True)
        except DuplicateKeyError:
            pass
        now = utcnow()
        locked = self.db.pipeline_locks.find_one_and_update(
            {"_id": self.name, "expires_at": {"$lte": now}},
            {"$set": {"owner": self.owner, "expires_at": now + timedelta(seconds=self.seconds)}, "$inc": {"fence": 1}},
            return_document=ReturnDocument.AFTER)
        if not locked:
            raise LeaseLost(f"Lease busy: {self.name}")
        self.fence = locked["fence"]
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)
        self.thread.start()
        try:
            self.recover()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _filter(self):
        return {"_id": self.name, "owner": self.owner, "fence": self.fence,
                "expires_at": {"$gt": utcnow()}}

    def check(self):
        if self.lost or not self.db.pipeline_locks.find_one(self._filter(), {"_id": 1}):
            self.lost = True
            raise LeaseLost("Lease lost; no further writes permitted")

    def _heartbeat(self):
        while not self.stop.wait(max(0.1, self.seconds / 4)):
            try:
                result = self.db.pipeline_locks.update_one(self._filter(), {"$set": {"expires_at": utcnow() + timedelta(seconds=self.seconds)}})
                if not result.matched_count:
                    self.lost = True
                    return
            except Exception:
                self.lost = True
                return

    def recover(self):
        self.check()
        state = self.db.pipeline_locks.find_one({"_id": self.name})
        if state.get("pending"):
            operation = self.db.journal.find_one({"_id": state["pending"]})
            if not operation:
                raise LeaseLost("Journal corruption: pending operation missing")
            self._apply(operation, state["sequence"])

    def commit(self, collection, key, document, history=None, fail_at=None):
        self.check()
        self.recover()
        op_id = uuid4().hex
        op = {"_id": op_id, "lock": self.name, "collection": collection, "key": key,
              "document": {**document, "_id": key}, "history": history, "status": "prepared", "prepared_at": utcnow()}
        return self._commit_operation(op, fail_at)

    def commit_batch(self, mutations, fail_at=None):
        self.check()
        self.recover()
        op = {"_id": uuid4().hex, "lock": self.name, "mutations": mutations,
              "status": "prepared", "prepared_at": utcnow()}
        if len(BSON.encode(op)) > 12_000_000:
            raise ConfigError("Journal batch exceeds 12 MB; reduce write_batch_size")
        return self._commit_operation(op, fail_at)

    def _commit_operation(self, op, fail_at):
        op_id = op["_id"]
        self.db.journal.insert_one(op)
        self._fail(fail_at, "prepared")
        # Drafts not attached here are never replayed or considered observations.
        state = self.db.pipeline_locks.find_one_and_update(
            {**self._filter(), "pending": None}, {"$set": {"pending": op_id}, "$inc": {"sequence": 1}},
            return_document=ReturnDocument.AFTER)
        if not state:
            raise LeaseLost("Journal authorization rejected")
        self._fail(fail_at, "authorized")
        self._apply(op, state["sequence"], fail_at)
        return op_id

    @staticmethod
    def _fail(requested, boundary):
        if requested == boundary:
            raise RuntimeError("Injected failure at " + boundary)

    def _apply(self, op, sequence, fail_at=None):
        self.check()
        if "mutations" in op:
            return self._apply_batch(op, sequence, fail_at)
        if op.get("history"):
            history = {**op["history"], "_id": op["_id"], "operation_id": op["_id"], "write_sequence": sequence}
            self.db.raw_history.update_one({"_id": op["_id"]}, {"$setOnInsert": history}, upsert=True)
        self._fail(fail_at, "history")
        self.check()
        doc = {**op["document"], "write_sequence": sequence, "operation_id": op["_id"]}
        collection = self.db[op["collection"]]
        query = {"_id": op["key"], "$or": [
            {"write_sequence": {"$lt": sequence}}, {"write_sequence": {"$exists": False}}]}
        deadline = doc.get("publication_deadline") if op["collection"] == "prediction_results" and doc.get("status") == "completed" else None
        if deadline:
            # Server-side clock predicate closes the midnight race between the
            # Python check and the atomic completed publication. No upsert: the
            # run must already exist in running state.
            result = collection.replace_one({**query, "$expr": {"$lt": ["$$NOW", deadline]}}, doc)
            current = collection.find_one({"_id": op["key"]})
            if not result.matched_count and (not current or current.get("write_sequence", -1) < sequence):
                self.check()
                self.db.journal.update_one({"_id": op["_id"]}, {"$set": {"status": "rejected", "reason": "late_publication"}})
                self.db.pipeline_locks.update_one({**self._filter(), "pending": op["_id"]}, {"$set": {"pending": None}})
                raise ModelingError("late_run: server rejected publication at or after target midnight")
        else:
            try:
                collection.replace_one(query, doc, upsert=True)
            except DuplicateKeyError:
                current = collection.find_one({"_id": op["key"]})
                if not current or current.get("write_sequence", -1) < sequence:
                    raise
        self._fail(fail_at, "current")
        self._acknowledge(op, sequence, fail_at)

    def _apply_batch(self, op, sequence, fail_at=None):
        histories, writes, documents = [], {}, {}
        for index, mutation in enumerate(op["mutations"]):
            operation_id = op["_id"] + ":" + str(index)
            if mutation.get("history"):
                history = {**mutation["history"], "_id": operation_id, "operation_id": operation_id, "write_sequence": sequence}
                histories.append(UpdateOne({"_id": operation_id}, {"$setOnInsert": history}, upsert=True))
            name, key = mutation["collection"], mutation["key"]
            doc = {**mutation["document"], "_id": key, "write_sequence": sequence, "operation_id": operation_id}
            writes.setdefault(name, []).append(ReplaceOne({"_id": key, "$or": [
                {"write_sequence": {"$lt": sequence}}, {"write_sequence": {"$exists": False}}]}, doc, upsert=True))
            documents.setdefault(name, []).append(doc)
        self.check()
        if histories:
            self.db.raw_history.bulk_write(histories, ordered=False)
        self._fail(fail_at, "history")
        for name, operations in writes.items():
            self.check()
            try:
                self.db[name].bulk_write(operations, ordered=False)
            except BulkWriteError as exc:
                # Replay uses upsert-CAS: existing equal/newer sequences cause
                # duplicate-key errors, which are benign only after verification.
                if exc.details.get("writeConcernErrors"):
                    raise
                for error in exc.details.get("writeErrors", []):
                    if error["code"] != 11000:
                        raise
                    key = documents[name][error["index"]]["_id"]
                    current = self.db[name].find_one({"_id": key}, {"write_sequence": 1})
                    if not current or current.get("write_sequence", -1) < sequence:
                        raise
        self._fail(fail_at, "current")
        self._acknowledge(op, sequence, fail_at)

    def _acknowledge(self, op, sequence, fail_at=None):
        self.check()
        self.db.journal.update_one({"_id": op["_id"]}, {"$set": {"status": "applied", "sequence": sequence}})
        self._fail(fail_at, "applied")
        result = self.db.pipeline_locks.update_one({**self._filter(), "pending": op["_id"]}, {"$set": {"pending": None}})
        if not result.matched_count:
            raise LeaseLost("Lease lost before journal acknowledgement")

    def __exit__(self, *args):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=2)
        try:
            self.db.pipeline_locks.update_one({"_id": self.name, "owner": self.owner, "fence": self.fence},
                                               {"$set": {"owner": None, "expires_at": utcnow()}})
        finally:
            self.lost = True
