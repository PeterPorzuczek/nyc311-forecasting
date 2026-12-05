import hashlib
import importlib.metadata
import os
import pickle
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from nyc311.modeling.diagnostics import QuantDiagnostics
from nyc311.modeling.uncertainty import build_error_range
from nyc311.modeling.stability import StabilityManager
from nyc311.modeling.budget import bounded, fit_model
from nyc311.modeling.artifacts import load_trusted_model
from nyc311.modeling.selection import ModelSelector
from nyc311.modeling.output import ROUNDING_POLICY, integer_counts
from nyc311.modeling.validation import candidate_names, date_folds, make_model, validate_candidate
from nyc311.core.common import (ConfigError, ModelingError, QualityError, artifact_dir, day,
                             digest, ensure_future, git_commit, horizons, log, utcnow, write_json)
from nyc311.core.manifests import export_manifest, save_manifest, stage_manifest
from nyc311.preparation.dataset_builder import DatasetBuilder


def library_versions():
    return {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "catboost", "pymongo")}


def save_model(model, model_id, cfg):
    path = artifact_dir("model") / (model_id + ".pickle")
    data = pickle.dumps(model, protocol=5)
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "format": "trusted_local_python_pickle_v5",
            "library_versions": library_versions(), "feature_schema_version": cfg.feature_schema_version}


def load_model(metadata, cfg):
    if metadata["config_hash"] != cfg.hash or metadata["artifact"]["feature_schema_version"] != cfg.feature_schema_version:
        raise ModelingError("Model configuration or feature schema incompatible")
    if metadata["artifact"]["library_versions"] != library_versions():
        raise ModelingError("Model library versions differ; retrain")
    path = Path(metadata["artifact"]["path"]).resolve()
    if artifact_dir("model") not in path.parents:
        raise ModelingError("Model path outside configured trusted artifact directory")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != metadata["artifact"]["sha256"]:
        raise ModelingError("Model artifact checksum mismatch")
    return load_trusted_model(data)


class Predictor:
    def __init__(self, handler, config):
        self.store, self.db, self.cfg = handler, handler.db, config

    def run(self, dataset, attempt_id, policy="auto", model_id=None, resume=False, output=None):
        try:
            return self._run(dataset, attempt_id, policy, model_id, resume, output)
        except Exception as exc:
            from nyc311.core.manifests import record_failure
            record_failure(self.store, dataset["run_id"], attempt_id, "prediction", exc, output)
            raise

    def _run(self, dataset, attempt_id, policy="auto", model_id=None, resume=False, output=None):
        run_id, cfg = dataset["run_id"], self.cfg
        with self.store.lease("prediction:" + run_id, attempt_id) as lease:
            previous = self.db.manifests.find_one({"_id": run_id + ":prediction"})
            context = self.db.pipeline_runs.find_one({"_id": run_id})
            existing = self.db.prediction_results.find_one({"_id": run_id})
            parameters = {"dataset_id": dataset["dataset_id"], "training_policy": policy, "requested_model_id": model_id}
            if existing and existing["parameters"] != parameters:
                raise ConfigError("Prediction resume parameters differ")
            if previous and previous["status"] == "completed":
                if not resume:
                    raise ConfigError("Forecast already completed; use --resume")
                export_manifest(previous, output)
                return previous
            if existing and existing["status"] == "completed":

                manifest = stage_manifest(context, attempt_id, "prediction", "completed", **existing["manifest_values"])
                save_manifest(self.store, manifest, lease, output)
                return manifest
            if existing and not resume:
                raise ConfigError("Unfinished prediction requires --resume")
            ensure_future(context)
            temporal = horizons(context["forecast_origin_date"], context["target_date"], dataset["data_through_date"])
            if temporal["data_staleness_days"] > cfg.max_staleness_days:
                raise QualityError("Data too stale for an admissible forecast")
            if temporal["effective_horizon_days"] <= 0:
                raise ModelingError("Target is not after the last admitted day")
            lease.commit("prediction_results", run_id, {"run_id": run_id, "status": "running", "parameters": parameters,
                          "target_date": context["target_date"], "started_at": utcnow(), "purpose": context["purpose"], "attempt_id": attempt_id})
            panel = DatasetBuilder(self.store, cfg).load_panel(dataset["dataset_id"])
            directory = artifact_dir("run") / run_id
            started = time.monotonic()
            metadata = self.db.models.find_one({"_id": model_id, "status": "completed"}) if model_id else self.db.models.find_one(
                {"config_hash": cfg.hash, "status": "completed", "trained_through": {"$lte": dataset["data_through_date"]}}, sort=[("trained_at", -1)])
            model = None
            reuse_error = None
            if policy != "train" and metadata:
                age = (day(dataset["data_through_date"]) - day(metadata["trained_through"])).days
                if age < 0:
                    raise ModelingError("Model was trained beyond this dataset cutoff")
                if policy == "reuse" or 0 <= age < cfg.refit_days:
                    try:
                        model = load_model(metadata, cfg)
                    except (ModelingError, OSError) as exc:
                        reuse_error = str(exc)
                        if policy == "reuse":
                            raise
            if policy == "reuse" and model is None:
                raise ModelingError("reuse requires a completed compatible model artifact")
            if model is None:
                model, metadata = self.train(panel, dataset, context, lease, directory)
                metadata["auto_retrain_reason"] = reuse_error or "missing_or_due_for_refit"
            else:
                write_json(directory / "selection_report.json", {**metadata["selection"], "reused": True,
                            "selection_run_id": metadata["selection_run_id"], "selection_date": metadata["selection_date"]})
                prior_reports = list(self.db.model_runs.find({"run_id": metadata["selection_run_id"]}, {"_id": 0}))
                write_json(directory / "model_comparison.json", {"reused_from": metadata["selection_run_id"], "reports": prior_reports})
                pd.DataFrame([{"candidate": r["candidate"], "status": r["status"], **r.get("metrics", {})}
                              for r in prior_reports]).to_csv(directory / "model_comparison.csv", index=False)
            self.diagnose(panel, run_id, lease, directory)
            lease.check()
            predictions = model.predict(panel, context["target_date"], dataset["data_through_date"])
            if len(predictions) != len(cfg.groups) or not np.isfinite(predictions).all() or (predictions < 0).any():
                raise ModelingError("Invalid forecast values or group coverage")
            expected = predictions
            predictions = integer_counts(expected)
            issued_at = utcnow()
            ensure_future(context, issued_at)
            rows = []
            selection = metadata["selection"]
            fallback_reason = selection.get("fallback_reason")
            for group, value, mean in zip(cfg.groups, predictions, expected, strict=True):
                key = digest([run_id, context["target_date"], *group])
                row = {"_id": key, "forecast_run_id": run_id, "model_id": metadata["_id"],
                       "snapshot_id": dataset["snapshot_id"], "dataset_id": dataset["dataset_id"],
                       "feature_schema_version": cfg.feature_schema_version, "as_of_at": context["as_of_at"],
                       "issued_at": issued_at, "forecast_origin_date": context["forecast_origin_date"],
                       "target_date": context["target_date"], "data_through_date": dataset["data_through_date"], **temporal,
                       "borough": group[0], "complaint_type_group": group[1], "y_pred": int(value), "expected_count": float(mean), "rounding_policy": ROUNDING_POLICY,
                       "quantiles": None, "interval_reason": "no_calibrated_interval", "quality_status": "admitted",
                       "fallback_reason": fallback_reason, "purpose": context["purpose"]}
                lease.commit("forecasts", key, row)
                rows.append(row)

            ensure_future(context)
            if self.db.forecasts.count_documents({"forecast_run_id": run_id}) != len(cfg.groups):
                raise ModelingError("Incomplete publication")
            values = {"dataset_id": dataset["dataset_id"], "input_manifest_ids": [dataset["_id"]],
                      "model_id": metadata["_id"], "artifact_refs": metadata["artifact"],
                      "selection_run_id": metadata["selection_run_id"], "selected_model": selection["selected_model"],
                      "selection_reason": selection["selection_reason"], "forecast_rows": len(rows), "rounding_policy": ROUNDING_POLICY,
                      "forecast_total": sum(r["y_pred"] for r in rows),
                      "category_keys": cfg.categories + ["OTHER"],
                      "borough_keys": sorted({area for area, _ in cfg.groups}),
                      "category_mapping_version": cfg.category_mapping_version,
                      "data_through_date": dataset["data_through_date"], **temporal}
            result = {"_id": run_id, "run_id": run_id, "status": "completed", "parameters": parameters,
                      "issued_at": issued_at, "completed_at": utcnow(), "target_date": context["target_date"],
                      "purpose": context["purpose"], "selection": selection, "manifest_values": values,
                      "duration_seconds": time.monotonic() - started, **values}
            if context["purpose"] == "production":
                result["publication_deadline"] = datetime.combine(day(context["target_date"]), datetime.min.time(),
                                                                  ZoneInfo(context["timezone"]))
            lease.commit("prediction_results", run_id, result)
            manifest = stage_manifest(context, attempt_id, "prediction", "completed", **values)
            save_manifest(self.store, manifest, lease, output)
            pd.DataFrame(rows).drop(columns=["_id", "expected_count"]).to_csv(directory / "forecasts.csv", index=False)
            write_json(directory / "run_report.json", {"status": "completed", "target_date": context["target_date"],
                       "selected_model": selection["selected_model"], "reason": selection["selection_reason"], **temporal})
            return manifest

    def train(self, panel, dataset, context, lease, directory):
        cfg, run_id = self.cfg, context["run_id"]
        candidates = candidate_names(cfg)
        folds, holdout = date_folds(panel, cfg)
        reports = []
        holdout_records = []
        if folds:
            evaluation_dates = [d for fold in folds for d in fold]
            for name in candidates:
                lease.check()
                log("candidate_started", run_id, stage="prediction", candidate=name)
                try:
                    report = bounded(validate_candidate, (name, panel, cfg, evaluation_dates), cfg)
                except ModelingError as exc:
                    report = {"candidate": name, "status": "failed", "error": str(exc),
                              "target_transform": getattr(make_model(name, cfg), "target_transform", None)}
                records = report.pop("records", [])
                report_id = digest([run_id, name])

                write_json(directory / (name + "_validation.json"), {"predictions": records})
                lease.commit("model_runs", report_id, {**report, "run_id": run_id,
                             "artifact": str(directory / (name + "_validation.json"))})
                reports.append(report)
                log("candidate_completed", run_id, stage="prediction", candidate=name, status=report["status"], metrics=report.get("metrics"))
            selection = ModelSelector(cfg).select(reports)
            winner = selection["selected_model"]
            try:
                holdout_result = bounded(validate_candidate, (winner, panel, cfg, holdout), cfg)
                holdout_records = holdout_result.pop("records", [])
                write_json(directory / "holdout_predictions.json", holdout_records)
            except ModelingError as exc:


                raise ModelingError("Chosen model failed final holdout: " + str(exc)) from exc
        else:
            winner = "seasonal_naive"
            selection = {"selected_model": winner, "selection_reason": "insufficient_history_for_full_validation",
                         "fallback_reason": "short_history", "primary_metric": "MAE",
                         "aggregation_method": "equal_weight_required_group_day_rows", "tie_break_rule": list(candidates),
                         "minimal_gain": cfg.min_baseline_gain, "holdout_used_for_selection": False,
                         "baseline": winner, "improvement_over_baseline": None}
            holdout_result = {"status": "not_applicable", "reason": "short_history"}
            reports = [{"candidate": name, "status": "not_evaluated", "reason": "short_history"} for name in candidates]
        baseline_holdout = holdout_result
        if folds and winner != selection["baseline"]:

            baseline_holdout = bounded(validate_candidate, (selection["baseline"], panel, cfg, holdout), cfg)
            baseline_holdout.pop("records", None)
        model = bounded(fit_model, (winner, panel, cfg), cfg)
        model.predict(panel, context["target_date"], dataset["data_through_date"])
        model_id = digest([run_id, dataset["dataset_id"], cfg.hash])
        artifact = save_model(model, model_id, cfg)
        metadata = {"_id": model_id, "status": "completed", "config_hash": cfg.hash,
                    "dataset_id": dataset["dataset_id"], "snapshot_id": dataset["snapshot_id"], "artifact": artifact,
                    "selection_run_id": run_id, "selection_date": utcnow(), "trained_at": utcnow(),
                    "trained_from": panel.date.min(), "trained_through": panel.date.max(), "selection": selection,
                    "folds": folds, "holdout_dates": holdout, "holdout_result": holdout_result, "baseline_holdout_result": baseline_holdout,
                    "validation_mode": "retrospective_reconstructed", "availability_lag_days": cfg.maturity_days,
                    "refit_days": cfg.refit_days, "seed": cfg.seed, "git_commit": git_commit(), "ingestion_git_commit": context["git_commit"],
                    "rounding_policy": ROUNDING_POLICY, "training_rows": getattr(model, "training_rows", None),
                    "prediction_statistic": "conditional_median" if winner == "catboost_mae" else "conditional_mean",
                    "target_transform": getattr(model, "target_transform", None),
                    "feature_importance": getattr(model, "feature_importance", {}),
                    "scope": "one_shared_model_for_all_groups"}
        metadata["composition"] = {"scope": "global_panel", "component": winner, "groups": len(cfg.groups)}
        metadata["error_range"] = build_error_range(holdout_records, cfg.groups, cfg.maturity_days + 1)

        restored = load_model(metadata, cfg)
        if not np.allclose(model.predict(panel, context["target_date"], dataset["data_through_date"]),
                           restored.predict(panel, context["target_date"], dataset["data_through_date"]), rtol=1e-7, atol=1e-7):
            raise ModelingError("Model serialization changed forecasts")
        lease.commit("models", model_id, metadata)
        write_json(directory / "model_comparison.json", reports)
        if not folds:
            for report in reports:
                lease.commit("model_runs", digest([run_id, report["candidate"]]), {**report, "run_id": run_id})
        pd.DataFrame([{**{k: v for k, v in r.items() if k in ("candidate", "status", "error", "duration_seconds")},
                       **r.get("metrics", {})} for r in reports]).to_csv(directory / "model_comparison.csv", index=False)
        write_json(directory / "selection_report.json", {**selection, "selection_run_id": run_id, "reused": False,
                   "validation_mode": "retrospective_reconstructed", "folds": folds, "holdout": holdout_result, "baseline_holdout": baseline_holdout})
        return model, metadata

    def diagnose(self, panel, run_id, lease, directory):
        diagnostics = []
        for (area, cat), series in panel.groupby(["borough", "complaint_type_group"], sort=True):
            row = {"borough": area, "complaint_type_group": cat,
                   "counts": QuantDiagnostics.describe_counts(series.request_count),
                   "stability": StabilityManager().diagnose(series.request_count)}
            diagnostics.append(row)
            lease.commit("diagnostics", digest([run_id, area, cat]), {**row, "run_id": run_id})
        write_json(directory / "diagnostics.json", diagnostics)
