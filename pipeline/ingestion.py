"""Shared daily/backfill ingestion with bounded change stream and reconciliation."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from extract.nyc311_scraper import APIError, NYC311Scraper
from pipeline.common import ConfigError, QualityError, artifact_dir, dates, day, instant, log, utcnow, write_json
from pipeline.manifests import export_manifest, init_run, save_manifest, stage_manifest


class Ingestor:
    def __init__(self, handler, config, scraper=None):
        self.store, self.db, self.cfg = handler, handler.db, config
        self.api = scraper or NYC311Scraper(config)
        self.pages = 0

    def run(self, run_id, attempt_id, mode, start=None, end=None, resume=False,
            origin=None, target=None, purpose="production", output=None):
        cfg = self.cfg
        params = {"start_date": start, "end_date": end, "forecast_origin_date": origin,
                  "target_date": target, "purpose": purpose}
        with self.store.lease("ingestion", attempt_id) as lease:
            context = init_run(self.store, cfg, run_id, attempt_id, mode, params, resume, lease)
            previous = self.db.manifests.find_one({"_id": run_id + ":ingestion"})
            if previous and previous["status"] == "completed":
                export_manifest(previous, output)
                return previous
            if "ingestion_plan" not in context:
                plan = self.plan(mode, start, end, context)
                context["ingestion_plan"] = plan
                lease.commit("pipeline_runs", run_id, context)
            plan = context["ingestion_plan"]
            self.run_id, self.attempt_id, self.lease = run_id, attempt_id, lease
            self.supports_updates = plan["updates"]["supported"]
            self.budget = cfg.daily_page_budget if mode == "daily" else None
            if context.get("snapshot_id"):
                # Snapshot/context already committed, but reporting crashed. Do
                # not re-read the API or mutate coverage after the frozen cutoff.
                summary = self.summary(plan, "completed")
                manifest = stage_manifest(context, attempt_id, "ingestion", "completed",
                    ranges={"start": plan["start"], "end": plan["end"]}, counters=summary,
                    quality_checks={"all_required_reads_complete": True})
                save_manifest(self.store, manifest, lease, output)
                write_json(artifact_dir("run") / run_id / "ingestion_summary.json", summary)
                return manifest
            status = "completed"
            error = None
            try:
                for date_value in dates(plan["start"], plan["end"]):
                    if not self.read_day(date_value, "created"):
                        status = "partial"
                        break
                if status == "completed":
                    state = self.db.ingestion_state.find_one({"_id": "created"}) or {}
                    first_date = min(state.get("start_date", plan["start"]), plan["start"])
                    expected = day(first_date)
                    through = (expected - timedelta(days=1)).isoformat()
                    # Disjoint manual backfills must not advance daily over an
                    # unimported hole just because another range ends later.
                    for covered in self.db.dataset_coverage.find({"date": {"$gte": first_date}},
                                                                  {"date": 1, "ingestion_complete": 1}).sort("date", 1):
                        if covered["date"] != expected.isoformat() or not covered.get("ingestion_complete"):
                            break
                        through = covered["date"]
                        expected += timedelta(days=1)
                    lease.commit("ingestion_state", "created", {"source": cfg.source,
                        "through_date": through, "start_date": first_date, "run_id": run_id})
                    if mode == "daily":
                        if self.supports_updates and not self.read_updates(plan):
                            status = "partial"
                        for older in plan["reconcile_days"]:
                            if not self.read_day(older, "reconciliation"):
                                status = "partial"
                                break
                        if not self.refresh_open(plan):
                            status = "partial"
                if status == "completed":
                    from transform.dataset_builder import DatasetBuilder
                    context = DatasetBuilder(self.store, cfg).snapshot(context, lease)
            except Exception as exc:
                status, error = "failed", {"type": type(exc).__name__, "message": str(exc) if isinstance(exc, (ConfigError, QualityError, APIError)) else "Ingestion failed; see exception type"}
                raise
            finally:
                # Do not hide an original DB/lease exception with error-reporting failure.
                try:
                    summary = self.summary(plan, status)
                    manifest = stage_manifest(context, attempt_id, "ingestion", status, ranges={"start": plan["start"], "end": plan["end"]},
                                              counters=summary, error=error, quality_checks={"all_required_reads_complete": status == "completed"})
                    save_manifest(self.store, manifest, lease, output)
                    write_json(artifact_dir("run") / run_id / "ingestion_summary.json", summary)
                except Exception:
                    if error is None:
                        raise
                log("ingestion_finished", run_id, attempt_id, "ingestion", status=status, pages=self.pages)
            if status != "completed":
                raise QualityError("Partial ingestion: resume the same run to drain the fixed window; modeling is blocked")
            return manifest

    def plan(self, mode, start, end, context):
        cfg = self.cfg
        last_closed = day(context["forecast_origin_date"]) - timedelta(days=cfg.source_completed_lag_days)
        end = day(end) if end else last_closed
        if end > last_closed:
            raise ConfigError("End date exceeds the configured completed-day policy")
        state = self.db.ingestion_state.find_one({"_id": "created"})
        if mode == "backfill":
            if not start:
                raise ConfigError("Backfill requires --start-date or START_DATE")
            start = day(start)
        elif start:
            start = day(start)
        elif state:
            start = max(day(state["start_date"]), day(state["through_date"]) - timedelta(days=cfg.lookback_days - 1))
        else:
            raise ConfigError("First daily requires --bootstrap-start or an initial backfill")
        if start > end or start < day(cfg.source_start_date):
            raise ConfigError("Invalid date range; erm2-nwe9 starts at 2020-01-01")
        updates = self.api.probe_updates() if cfg.update_mode != "disabled" else {"supported": False, "reason": "disabled explicitly"}
        if cfg.update_mode == "enabled" and not updates["supported"]:
            raise APIError("Required update stream unavailable")
        now = utcnow()
        update_state = self.db.ingestion_state.find_one({"_id": "updated"})
        if update_state and not update_state.get("complete", True):
            lower, upper = update_state["lower"], update_state["upper"]
            cursor = update_state.get("cursor")
        else:
            # First daily starts at the oldest local observation, not historical
            # created_date. Earlier unknown revisions remain reconciliation work.
            oldest = self.db.raw_current.find_one({}, sort=[("first_seen_at", 1)])
            base = instant(update_state["upper"]) if update_state else oldest["first_seen_at"] if oldest else context["started_at"]
            lower = (base - timedelta(seconds=cfg.update_overlap_seconds)).isoformat()
            upper, cursor = now.isoformat(), None
        older = list(self.db.dataset_coverage.find({"date": {"$lt": start.isoformat()}}, {"date": 1}).sort([
            ("source_observed_at", 1), ("date", 1)]).limit(cfg.reconciliation_days_per_run))
        open_keys = [x["unique_key"] for x in self.db.raw_current.find({"source_payload.status": {"$nin": ["Closed", "CLOSED"]},
                      "created_day": {"$lt": start.isoformat()}}, {"unique_key": 1}).sort([
                          ("last_checked_at", 1), ("unique_key", 1)]).limit(cfg.open_keys_per_run)]
        return {"start": start.isoformat(), "end": end.isoformat(), "updates": updates,
                "update_lower": lower, "update_upper": upper, "update_cursor": cursor,
                "reconcile_days": [x["date"] for x in older], "open_keys": open_keys,
                "window_fixed_at": now}

    def available(self):
        return self.budget is None or self.pages < self.budget

    def read_day(self, value, stream):
        low, high = self.api.day_bounds(value)
        key = f"{self.run_id}:{stream}:{value}"
        cp = self.db.checkpoints.find_one({"_id": key})
        coverage = self.db.dataset_coverage.find_one({"_id": value}) or {"date": value, "qualified_reads": 0, "version": 0}
        if cp and cp["state"] == "completed":
            if coverage.get("ingestion_complete"):
                return True
            if coverage.get("pending_run_id") != self.run_id:
                # Another incomplete refresh intervened. An old checkpoint is
                # not a new full read; perform a fresh bounded read of the day.
                cp = None
        # A currently partial refresh cannot certify a day as complete.
        self.lease.commit("dataset_coverage", value, {**coverage, "ingestion_complete": False, "pending_run_id": self.run_id})
        complete = self.read_range(key, "created", low, high, cp)
        if not complete:
            return False
        cp = self.db.checkpoints.find_one({"_id": key})
        if cp["counters"].get("quarantined", 0):
            raise QualityError("Quarantined rows prevent certification of " + value)
        now = cp["source_observed_at"]
        old_qualified = coverage.get("last_qualified_read_at")
        qualified = old_qualified is None or (now - old_qualified).total_seconds() >= self.cfg.maturity_read_separation_hours * 3600
        count = coverage.get("qualified_reads", 0) + int(qualified)
        age = (now.astimezone(ZoneInfo(self.cfg.business_timezone)).date() - day(value)).days
        mature = age >= self.cfg.maturity_days and count >= self.cfg.maturity_min_reads
        result = {**coverage, "date": value, "ingestion_complete": True, "pending_run_id": None, "source_observed_at": now,
                  "last_qualified_read_at": now if qualified else old_qualified, "qualified_reads": count,
                  "data_maturity_status": "mature" if mature else "immature", "version": coverage.get("version", 0) + 1,
                  "read_run_id": self.run_id, "record_count": self.db.raw_current.count_documents({"created_day": value}),
                  "counters": cp["counters"], "source": self.cfg.source}
        self.lease.commit("dataset_coverage", value, result)
        return True

    def read_range(self, key, stream, lower, upper, cp=None, cursor=None):
        cp = cp or {"_id": key, "source": self.cfg.source, "stream": stream, "run_id": self.run_id,
                    "lower": lower, "upper": upper, "cursor": cursor, "state": "running", "counters": {}, "pages": 0}
        if cp["state"] == "completed":
            if stream == "updated":
                self.advance_update_state(cp)
            return True
        while self.available():
            self.lease.check()
            try:
                rows, new_cursor = self.api.page(stream, lower, upper, cp.get("cursor"), self.supports_updates)
            except APIError as exc:
                if hasattr(exc, "bad_record"):
                    self.store.observe(exc.bad_record, self.run_id, self.lease)
                raise
            self.pages += 1
            # Every HTTP response is a new observation. Replays happen only inside
            # the durable journal, never with a fabricated earlier observed_at.
            observed_at = utcnow()
            counters = dict(cp["counters"])
            results = self.store.bulk_upsert_documents(rows, self.run_id, self.lease, observed_at)
            for outcome, count in results.items():
                counters[outcome] = counters.get(outcome, 0) + count
            counters["fetched"] = counters.get("fetched", 0) + len(rows)
            complete = len(rows) < self.cfg.page_size
            cp = {**cp, "cursor": new_cursor, "counters": counters, "pages": cp["pages"] + 1,
                  "state": "completed" if complete else "running", "source_observed_at": observed_at}
            self.lease.commit("checkpoints", key, cp)
            log("page_committed", self.run_id, self.attempt_id, "ingestion", stream=stream,
                range_start=lower, page=cp["pages"], fetched=len(rows), complete=complete)
            if stream == "updated":
                self.advance_update_state(cp)
            if complete:
                return True
        return False

    def advance_update_state(self, checkpoint):
        current = self.db.ingestion_state.find_one({"_id": "updated"})
        upper = checkpoint["upper"]
        complete = checkpoint["state"] == "completed"
        if current:
            if instant(current["upper"]) > instant(upper):
                return
            if instant(current["upper"]) == instant(upper):
                if current.get("complete"):
                    return
                old_cursor, new_cursor = current.get("cursor"), checkpoint.get("cursor")
                if not complete and old_cursor and (not new_cursor or
                    (instant(old_cursor[0]), old_cursor[1]) >= (instant(new_cursor[0]), new_cursor[1])):
                    return
        self.lease.commit("ingestion_state", "updated", {"source": self.cfg.source, "lower": checkpoint["lower"], "upper": upper,
                          "cursor": checkpoint.get("cursor"), "complete": complete, "run_id": self.run_id})

    def read_updates(self, plan):
        key = self.run_id + ":updated"
        cp = self.db.checkpoints.find_one({"_id": key})
        return self.read_range(key, "updated", plan["update_lower"], plan["update_upper"], cp, plan["update_cursor"])

    def refresh_open(self, plan):
        for offset in range(0, len(plan["open_keys"]), 100):
            key = f"{self.run_id}:open:{offset}"
            if self.db.checkpoints.find_one({"_id": key, "state": "completed"}):
                continue
            if not self.available():
                return False
            keys = plan["open_keys"][offset:offset + 100]
            rows = self.api.by_keys(keys, self.supports_updates)
            self.pages += 1
            counters = self.store.bulk_upsert_documents(rows, self.run_id, self.lease)
            missing = sorted(set(keys) - {x["unique_key"] for x in rows})
            for missing_key in missing:
                current = self.db.raw_current.find_one({"_id": missing_key})
                if current:
                    # Rotate missing open cases too, without claiming we saw a
                    # source version or deleting a case absent from one response.
                    self.lease.commit("raw_current", missing_key, {**current, "last_checked_at": utcnow(),
                                      "last_lookup_result": "not_returned"})
            self.lease.commit("checkpoints", key, {"run_id": self.run_id, "stream": "open", "state": "completed",
                              "counters": {**counters, "fetched": len(rows)}, "missing_keys": missing, "pages": 1})
        return True

    def summary(self, plan, status):
        counts = {}
        incomplete = []
        pages = 0
        for cp in self.db.checkpoints.find({"run_id": self.run_id}):
            pages += cp.get("pages", 0)
            for key, value in cp.get("counters", {}).items():
                counts[key] = counts.get(key, 0) + value
            if cp["state"] != "completed":
                incomplete.append(cp["_id"])
        # Business-change counts come from durable transitions, including a
        # response committed before a crash preceding its page checkpoint.
        counts["inserted"] = self.db.raw_history.count_documents({"ingestion_run_id": self.run_id, "revision": 1})
        counts["source_changed"] = self.db.raw_history.count_documents({"ingestion_run_id": self.run_id, "revision": {"$gt": 1}})
        counts["quarantined"] = self.db.quarantine.count_documents({"ingestion_run_id": self.run_id})
        return {**{k: 0 for k in ("fetched", "inserted", "source_changed", "unchanged", "quarantined")}, **counts,
                "pages": pages, "retries_this_attempt": self.api.retries, "status": status,
                "incomplete_checkpoints": incomplete, "updates_supported": self.supports_updates,
                "update_watermark": self.db.ingestion_state.find_one({"_id": "updated"}),
                "reconciliation_scheduled": plan["reconcile_days"],
                "reconciliation_backlog_days": self.db.dataset_coverage.count_documents({"date": {"$lt": plan["start"]}, "read_run_id": {"$ne": self.run_id}}),
                "oldest_last_checked": self.db.dataset_coverage.find_one({}, {"source_observed_at": 1, "date": 1}, sort=[("source_observed_at", 1)]),
                "read_completeness_is_not_source_finality": True}
