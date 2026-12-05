from collections import Counter
from datetime import timedelta
from uuid import uuid4

import pandas as pd
from pymongo import InsertOne

from nyc311.core.common import (QualityError, SCHEMA, artifact_dir, dates, day, digest,
                             utcnow, write_json)
from nyc311.core.manifests import export_manifest, save_manifest, stage_manifest
from nyc311.core.category_mapping import complaint_group


class DatasetBuilder:
    def __init__(self, handler, config):
        self.store, self.db, self.cfg = handler, handler.db, config

    def write_rows(self, lease, collection, rows):
        mutations = []
        for key, document in rows:
            mutations.append({"collection": collection, "key": key, "document": document, "history": None})
            if len(mutations) == self.cfg.write_batch_size:
                lease.commit_batch(mutations)
                mutations = []
        if mutations:
            lease.commit_batch(mutations)

    def snapshot(self, context, lease):
        if context.get("snapshot_id"):
            return context


        snapshot_id = context["run_id"] + "-" + uuid4().hex
        end = context["ingestion_plan"]["end"]
        first = self.db.dataset_coverage.find_one({}, sort=[("date", 1)])
        if first is None:
            raise QualityError("No coverage to snapshot")
        admitted = self.db.dataset_coverage.find_one({"date": {"$lte": end}, "ingestion_complete": True,
            "data_maturity_status": "mature"}, sort=[("date", -1)])
        training_end = admitted["date"] if admitted else end
        start = max(day(first["date"]), day(training_end) - timedelta(days=self.cfg.max_training_days - 1)).isoformat()
        operations, count = [], 0
        for row in self.db.raw_current.find({"created_day": {"$gte": start, "$lte": end}}, {
            "unique_key": 1, "created_day": 1, "borough": 1, "complaint_type_group": 1,
            "revision": 1, "payload_hash": 1, "last_changed_at": 1, "first_seen_at": 1,
            "source_payload.complaint_type": 1, "source_payload.borough": 1}).batch_size(1000):
            if not operations:
                lease.check()


            payload = row.pop("source_payload", {})
            area = str(payload.get("borough", "UNKNOWN")).upper()
            row["borough"] = area if area in self.cfg.boroughs else "UNKNOWN"
            row["complaint_type_group"] = complaint_group(payload.get("complaint_type", "OTHER"), self.cfg)
            row["_id"] = digest([snapshot_id, row["unique_key"]])
            row["snapshot_id"] = snapshot_id
            operations.append(InsertOne(row))
            count += 1
            if len(operations) == 1000:
                self.db.snapshot_rows.bulk_write(operations)
                operations = []
        if operations:
            self.db.snapshot_rows.bulk_write(operations)
        for coverage in self.db.dataset_coverage.find({"date": {"$gte": start, "$lte": end}}):
            lease.check()
            coverage["_id"] = digest([snapshot_id, coverage["date"]])
            self.db.snapshot_coverage.insert_one({**coverage, "snapshot_id": snapshot_id})
        lease.check()


        as_of = utcnow()
        manifest = {"_id": snapshot_id, "snapshot_id": snapshot_id, "status": "completed",
                    "run_id": context["run_id"], "as_of_at": as_of, "start_date": start, "end_date": end,
                    "raw_records": count, "schema_version": SCHEMA, "config_hash": self.cfg.hash,
                    "category_mapping_version": self.cfg.category_mapping_version,
                    "knowledge_mode": "observed_snapshot", "history_reference": "unique_key + revision"}
        lease.commit("snapshots", snapshot_id, manifest)
        context = {**context, "snapshot_id": snapshot_id, "as_of_at": as_of}
        lease.commit("pipeline_runs", context["run_id"], context)
        return context

    def build(self, ingestion, attempt_id, output=None, resume=False):
        try:
            return self._build(ingestion, attempt_id, output, resume)
        except Exception as exc:
            from nyc311.core.manifests import record_failure
            record_failure(self.store, ingestion["run_id"], attempt_id, "dataset", exc, output)
            raise

    def _build(self, ingestion, attempt_id, output=None, resume=False):
        run_id = ingestion["run_id"]
        with self.store.lease("dataset:" + run_id, attempt_id) as lease:
            old = self.db.manifests.find_one({"_id": run_id + ":dataset"})
            if old and old["status"] == "completed":
                if not resume:
                    from nyc311.core.common import ConfigError
                    raise ConfigError("Dataset already completed; use --resume")
                export_manifest(old, output)
                return old
            context = self.db.pipeline_runs.find_one({"_id": run_id})
            snapshot_id = ingestion["snapshot_id"]
            snap = self.db.snapshots.find_one({"_id": snapshot_id, "status": "completed"})
            if not snap or context["snapshot_id"] != snapshot_id:
                raise QualityError("Missing completed snapshot/lineage mismatch")
            dataset_id = digest([snapshot_id, self.cfg.hash, self.cfg.feature_schema_version])
            coverage = {r["date"]: r for r in self.db.snapshot_coverage.find({"snapshot_id": snapshot_id})}
            counts = Counter()
            excluded = 0
            rows_count = 0
            balance_hash = []

            aggregate = self.db.snapshot_rows.aggregate([
                {"$match": {"snapshot_id": snapshot_id}},
                {"$group": {"_id": {"date": "$created_day", "borough": "$borough", "category": "$complaint_type_group"}, "count": {"$sum": 1}}}
            ], allowDiskUse=True)
            for row in aggregate:
                key = row["_id"]
                rows_count += row["count"]
                if key["borough"] == "UNKNOWN" and self.cfg.unknown_policy == "exclude":
                    excluded += row["count"]
                    continue
                counts[(key["date"], key["borough"], key["category"])] = row["count"]
            panel = []
            count_rows = []
            mature_days = []
            for date_value in dates(snap["start_date"], snap["end_date"]):
                cov = coverage.get(date_value, {})
                eligible = cov.get("ingestion_complete", False) and cov.get("data_maturity_status") == "mature"
                if eligible:
                    mature_days.append(date_value)
                for area, category in self.cfg.groups:
                    count = counts[(date_value, area, category)] if eligible else None
                    row = {"_id": digest([dataset_id, date_value, area, category]), "dataset_id": dataset_id,
                           "snapshot_id": snapshot_id, "date": date_value, "borough": area,
                           "complaint_type_group": category, "request_count": count,
                           "observed_count": counts[(date_value, area, category)],
                           "coverage_status": "mature" if eligible else "missing_or_immature",
                           "ingestion_complete": cov.get("ingestion_complete", False),
                           "source_observed_at": cov.get("source_observed_at"),
                           "label_quality": cov.get("label_quality"),
                           "coverage_version": cov.get("version"), "schema_version": SCHEMA}
                    count_rows.append((row["_id"], row))
                    panel.append({k: row[k] for k in ("date", "borough", "complaint_type_group", "request_count")})
                    balance_hash.append([date_value, area, category, count])
            self.write_rows(lease, "daily_counts", count_rows)
            if sum(counts.values()) + excluded != rows_count or rows_count != snap["raw_records"]:
                raise QualityError("Snapshot-panel conservation failed")
            if not mature_days:
                raise QualityError("No mature days: wait and reconcile (maturity requires separate observations)")
            through = max(mature_days)


            if list(dates(snap["start_date"], through)) != mature_days:
                raise QualityError("Internal missing/immature days block modeling; backfill/reconcile them")
            frame = pd.DataFrame(panel)
            from nyc311.preparation.feature_engineer import FeatureEngineer
            features = FeatureEngineer(self.cfg).training_frame(frame)
            feature_rows = []
            for row in features.to_dict("records"):
                clean = {k: None if pd.isna(v) else v for k, v in row.items()}
                key = digest([dataset_id, row["date"], row["borough"], row["complaint_type_group"]])
                feature_rows.append((key, {**clean, "dataset_id": dataset_id, "feature_schema_version": self.cfg.feature_schema_version}))
            self.write_rows(lease, "features", feature_rows)
            quality = {"raw_records": rows_count, "panel_observed_total": sum(counts.values()), "excluded_unknown": excluded,
                       "unknown_records": self.db.snapshot_rows.count_documents({"snapshot_id": snapshot_id, "borough": "UNKNOWN"}),
                       "conservation_passed": True, "mature_days": len(mature_days), "data_through_date": through,
                       "trailing_unavailable_days": (day(snap["end_date"]) - day(through)).days,
                       "target_imputation": "none", "panel_checksum": digest(balance_hash)}
            manifest = stage_manifest(context, attempt_id, "dataset", "completed", dataset_id=dataset_id,
                                      input_manifest_ids=[ingestion["_id"]], quality_checks=quality,
                                      data_through_date=through, start_date=snap["start_date"],
                                      feature_schema_version=self.cfg.feature_schema_version,
                                      category_keys=self.cfg.categories + ["OTHER"],
                                      category_mapping_version=self.cfg.category_mapping_version)
            lease.commit("dataset_manifests", dataset_id, manifest)
            save_manifest(self.store, manifest, lease, output)
            directory = artifact_dir("run") / run_id
            write_json(directory / "dataset_quality.json", quality)
            return manifest

    def load_panel(self, dataset_id):
        manifest = self.db.dataset_manifests.find_one({"_id": dataset_id, "status": "completed"})
        if not manifest:
            raise QualityError("Unknown completed dataset")
        rows = self.db.daily_counts.find({"dataset_id": dataset_id, "date": {"$lte": manifest["data_through_date"]}},
                                        {"_id": 0, "date": 1, "borough": 1, "complaint_type_group": 1, "request_count": 1})
        return pd.DataFrame(rows).sort_values(["date", "borough", "complaint_type_group"]).reset_index(drop=True)
