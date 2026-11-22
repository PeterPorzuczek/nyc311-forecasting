"""Run a frozen experiment grid without fetching any holdout labels."""
import json
import hashlib
from dataclasses import replace
from contextlib import closing
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from load.mongo_client import MongoDBHandler  # noqa: E402
from models.tuning import score_frame, trial_config, trial_grid  # noqa: E402
from pipeline.common import digest, git_commit, load_config, utcnow, write_json  # noqa: E402
from transform.feature_engineer import FeatureEngineer  # noqa: E402


def main():
    cfg = load_config(ROOT / "config/local_six_months.json")
    out = ROOT / "artifacts/tuning_20261122"
    out.mkdir(parents=True, exist_ok=True)
    if (out / "holdout_gate.json").exists() or (out / "holdout_opened.json").exists():
        raise RuntimeError("Holdout already opened; this experiment cannot be tuned again")
    source_run = "nyc311-catboost-6m-20261122"
    end = "2026-10-23"
    evaluation_dates = pd.date_range("2026-09-12", end).strftime("%Y-%m-%d").tolist()
    protocol_path = out / "protocol.json"
    protocol = {"source_run_id": source_run, "selection_dates": evaluation_dates,
                "holdout_start": "2026-10-24", "holdout_end": "2026-11-20", "grid": trial_grid(),
                "primary_metric": "MAE of nonnegative rounded group/day predictions", "seed": cfg.seed,
                "refit_days": cfg.refit_days, "availability_lag_days": cfg.maturity_days,
                "selection_rule": "minimum pooled selection MAE; require >=2% improvement over weekday_mean4",
                "deployment_rule": "one frozen finalist vs incumbent on holdout; promote only if finalist MAE is strictly lower; no further tuning after holdout",
                "holdout_access_during_tuning": False}
    protocol["implementation_hash"] = digest({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                                             for name in ["models/count_model.py", "models/tuning.py", "transform/feature_engineer.py", "pipeline/common.py"]})
    if protocol_path.exists():
        old = json.loads(protocol_path.read_text(encoding="utf-8"))
        assert old["protocol_hash"] == digest(protocol), "Experiment protocol changed"
    else:
        write_json(protocol_path, {**protocol, "protocol_hash": digest(protocol), "created_at": utcnow(), "git_commit": git_commit()})
    if (out / "frozen_selection.json").exists():
        print("Selection already frozen; no trials repeated", flush=True)
        return
    with closing(MongoDBHandler(cfg)) as store:
        source = store.db.prediction_results.find_one({"_id": source_run, "status": "completed"})
        # Exclude holdout at the database query, not only after loading it.
        panel = pd.DataFrame(store.db.daily_counts.find({"dataset_id": source["dataset_id"], "date": {"$lte": end}},
                           {"_id": 0, "date": 1, "borough": 1, "complaint_type_group": 1, "request_count": 1}))
        baseline = store.db.model_runs.find_one({"run_id": source_run, "candidate": "weekday_mean4", "status": "ok"})["metrics"]["mae"]
    panel = panel.sort_values(["date", "borough", "complaint_type_group"]).reset_index(drop=True)
    assert panel.date.max() == end and len(panel) == 156 * len(cfg.groups)
    write_json(out / "development_data.json", {"dataset_id": source["dataset_id"], "rows": len(panel), "min_date": panel.date.min(),
               "max_date": panel.date.max(), "checksum": digest(panel.to_dict("records")), "holdout_rows_loaded": 0})
    frames = {}
    for schema in ("nyc311-features-v2", "nyc311-features-v3"):
        print("FEATURES", schema, flush=True)
        frames[schema] = FeatureEngineer(replace(cfg, feature_schema_version=schema)).training_frame(panel)
    summaries = []
    for spec in trial_grid():
        path = out / (spec["name"] + ".json")
        tuned = trial_config(cfg, spec)
        if path.exists():
            report = json.loads(path.read_text(encoding="utf-8"))
            assert report["config_hash"] == tuned.hash
        else:
            print("TRIAL", spec["name"], flush=True)
            report = score_frame(frames[tuned.feature_schema_version], tuned, evaluation_dates, development_end=end)
            write_json(path, {"trial": spec, **report})
        summaries.append({"trial": spec["name"], **report["metrics"], "seconds": report["duration_seconds"]})
        pd.DataFrame(summaries).sort_values("mae").to_csv(out / "selection_trials.csv", index=False)
        print(json.dumps(summaries[-1]), flush=True)
    best = min(summaries, key=lambda x: (x["mae"], x["trial"]))
    best_report = json.loads((out / (best["trial"] + ".json")).read_text(encoding="utf-8"))
    selection = {"frozen_at": utcnow(), "protocol_hash": digest(protocol), "trial": best["trial"], "config": best_report["config"],
                 "config_hash": best_report["config_hash"], "selection_metrics": best_report["metrics"],
                 "baseline_selection_mae": baseline, "eligible": best["mae"] <= baseline * (1 - cfg.min_baseline_gain),
                 "holdout_used": False, "trials": len(summaries)}
    write_json(out / "frozen_selection.json", selection)
    print("FROZEN", json.dumps({k: v for k, v in selection.items() if k != "config"}, default=str), flush=True)


if __name__ == "__main__":
    main()
