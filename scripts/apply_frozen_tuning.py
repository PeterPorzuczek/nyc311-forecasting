"""Apply an already evaluated tuning decision through the existing pipeline."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from load.mongo_client import MongoDBHandler  # noqa: E402
from models.budget import bounded, fit_model  # noqa: E402
from models.output import ROUNDING_POLICY  # noqa: E402
from models.validation import candidate_names  # noqa: E402
from pipeline.common import Config, artifact_dir, digest, ensure_future, git_commit, load_config, utcnow, write_json  # noqa: E402
from pipeline.manifests import init_run, save_manifest, stage_manifest  # noqa: E402
from pipeline.prediction import Predictor, save_model  # noqa: E402
from pipeline.evaluation import evaluate  # noqa: E402
from transform.dataset_builder import DatasetBuilder  # noqa: E402


def main():
    load_config(ROOT / "config/local_six_months.json")
    out = ROOT / "artifacts/tuning_20261122"
    def read(name):
        return json.loads((out / name).read_text(encoding="utf-8"))
    frozen, gate, protocol = read("frozen_selection.json"), read("holdout_gate.json"), read("protocol.json")
    assert hashlib.sha256((out / "frozen_selection.json").read_bytes()).hexdigest() == gate["frozen_selection_sha256"]
    assert frozen["protocol_hash"] == gate["protocol_hash"] == protocol["protocol_hash"]
    implementation = digest({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                             for name in ["models/count_model.py", "models/tuning.py", "transform/feature_engineer.py", "pipeline/common.py"]})
    assert implementation == protocol["implementation_hash"]
    cfg = Config(**frozen["config"]).validate()
    assert cfg.hash == frozen["config_hash"]
    audit_dir = artifact_dir("run") / "nyc311-tuning-20261122"
    audit_dir.mkdir(parents=True, exist_ok=True)
    for path in out.glob("*.json"):
        shutil.copy2(path, audit_dir / path.name)
    shutil.copy2(out / "selection_trials.csv", audit_dir / "selection_trials.csv")
    with closing(MongoDBHandler(cfg)) as store:
        with store.lease("tuning:20261122") as lease:
            lease.commit("tuning_runs", "nyc311-tuning-20261122", {"status": "completed", "protocol": protocol,
                         "frozen_selection": frozen, "holdout_gate": gate, "artifact_directory": str(audit_dir)})
        if gate["decision"] == "retain_incumbent":
            result = {"decision": "retained", "active_run_id": protocol["source_run_id"], "model": "weekday_mean4"}
            write_json(out / "applied.json", result)
            write_json(audit_dir / "applied.json", result)
            print(json.dumps(result))
            return
        assert gate["decision"] == "promote" and frozen["eligible"]
        assert gate["finalist_holdout"]["mae"] < gate["incumbent_holdout"]["mae"]
        source_id, run_id = protocol["source_run_id"], "nyc311-tuned-20261122"
        source = store.db.pipeline_runs.find_one({"_id": source_id})
        source_dataset = store.db.manifests.find_one({"_id": source_id + ":dataset", "status": "completed"})
        assert source_dataset["dataset_id"] == gate["dataset_id"]
        snap = store.db.snapshots.find_one({"_id": source["snapshot_id"], "status": "completed"})
        assert snap["category_mapping_version"] == cfg.category_mapping_version
        source_panel = DatasetBuilder(store, cfg).load_panel(source_dataset["dataset_id"])
        assert digest(source_panel.to_dict("records")) == gate["panel_checksum"]
        assert set(zip(source_panel.borough, source_panel.complaint_type_group)) == set(cfg.groups)
        attempt = uuid4().hex
        parameters = {"source_run_id": source_id, "experiment_hash": frozen["protocol_hash"], "purpose": "production"}
        with store.lease("model_refresh:" + run_id, attempt) as lease:
            context = init_run(store, cfg, run_id, attempt, "model_refresh", parameters,
                               bool(store.db.pipeline_runs.find_one({"_id": run_id})), lease)
            context = {**context, "snapshot_id": source["snapshot_id"], "as_of_at": source["as_of_at"],
                       "source_run_id": source_id, "ingestion_plan": source["ingestion_plan"]}
            ensure_future(context)
            lease.commit("pipeline_runs", run_id, context)
            ingestion = stage_manifest(context, attempt, "ingestion", "completed", source_run_id=source_id,
                        input_manifest_ids=[source_id + ":ingestion"], fetch_performed=False,
                        quality_checks={"reused_completed_snapshot": True, "panel_checksum_verified": True})
            save_manifest(store, ingestion, lease)
        dataset = DatasetBuilder(store, cfg).build(ingestion, attempt, resume=True)
        panel = DatasetBuilder(store, cfg).load_panel(dataset["dataset_id"])
        assert digest(panel.to_dict("records")) == gate["panel_checksum"]
        directory = artifact_dir("run") / run_id
        model_id = digest([run_id, dataset["dataset_id"], cfg.hash])
        candidate = candidate_names(cfg)[-1]
        metadata = store.db.models.find_one({"_id": model_id, "status": "completed"})
        if metadata is None:
            print("Fitting approved model on all admitted history", candidate, flush=True)
            model = bounded(fit_model, (candidate, panel, cfg), cfg)
            artifact = save_model(model, model_id, cfg)
            selected_report = read(frozen["trial"] + ".json")
            holdout = read("finalist_holdout.json")
            write_json(directory / "holdout_predictions.json", holdout.pop("records"))
            selection = {"selected_model": candidate, "selection_reason": "frozen_development_MAE_and_passed_holdout_gate",
                         "baseline": "weekday_mean4", "baseline_mae": frozen["baseline_selection_mae"],
                         "improvement_over_baseline": 1 - frozen["selection_metrics"]["mae"] / frozen["baseline_selection_mae"],
                         "primary_metric": "MAE", "aggregation_method": "equal_weight_required_group_day_rows",
                         "tie_break_rule": list(candidate_names(cfg)), "minimal_gain": cfg.min_baseline_gain,
                         "holdout_used_for_selection": False, "holdout_used_for_promotion_gate": True, "fallback_reason": None}
            metadata = {"_id": model_id, "status": "completed", "config_hash": cfg.hash, "dataset_id": dataset["dataset_id"],
                        "snapshot_id": dataset["snapshot_id"], "artifact": artifact, "selection_run_id": run_id,
                        "selection_date": frozen["frozen_at"], "trained_at": utcnow(), "trained_from": panel.date.min(),
                        "trained_through": panel.date.max(), "selection": selection, "holdout_result": holdout,
                        "baseline_holdout_result": {"metrics": gate["incumbent_holdout"]}, "promotion_gate": gate,
                        "folds": [protocol["selection_dates"][i:i+cfg.fold_days] for i in range(0, len(protocol["selection_dates"]), cfg.fold_days)],
                        "validation_mode": "retrospective_reconstructed", "availability_lag_days": cfg.maturity_days,
                        "refit_days": cfg.refit_days, "seed": cfg.seed, "git_commit": git_commit(), "source_run_id": source_id,
                        "training_rows": model.training_rows, "feature_importance": model.feature_importance,
                        "rounding_policy": ROUNDING_POLICY, "scope": "one_shared_model_for_all_groups",
                        "prediction_statistic": "conditional_median" if cfg.catboost_loss == "MAE" else "conditional_mean",
                        "composition": {"scope": "global_panel", "component": candidate, "groups": len(cfg.groups)},
                        "tuning_protocol_hash": frozen["protocol_hash"], "tuning_trial": frozen["trial"]}
            with store.lease("approved_model:" + run_id) as lease:
                for name in candidate_names(cfg):
                    if name == candidate:
                        report = {k: v for k, v in selected_report.items() if k not in ("records", "config")}
                        write_json(directory / (name + "_validation.json"), {"predictions": selected_report["records"]})
                    else:
                        original = store.db.model_runs.find_one({"run_id": source_id, "candidate": name})
                        report = {k: v for k, v in original.items() if k not in ("_id", "operation_id", "write_sequence")}
                    lease.commit("model_runs", digest([run_id, name]), {**report, "candidate": name, "run_id": run_id})
                lease.commit("models", model_id, metadata)
        manifest = Predictor(store, cfg).run(dataset, attempt, policy="reuse", model_id=model_id, resume=True)
        result = {"decision": "promoted", "active_run_id": run_id, "model": candidate, "model_id": model_id,
                  "target_date": manifest["target_date"], "forecast_total": manifest["forecast_total"], "config_hash": cfg.hash}
        result["evaluation"] = evaluate(store, run_id)
        write_json(ROOT / "config/local_tuned.json", frozen["config"])
        write_json(out / "applied.json", result)
        write_json(audit_dir / "applied.json", result)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
