"""Open holdout only after selection is frozen; never tune from its result."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from load.mongo_client import MongoDBHandler  # noqa: E402
from models.tuning import score_frame  # noqa: E402
from models.validation import validate_candidate  # noqa: E402
from pipeline.common import Config, digest, load_config, utcnow, write_json  # noqa: E402
from transform.feature_engineer import FeatureEngineer  # noqa: E402


def main():
    load_config(ROOT / "config/local_six_months.json")
    out = ROOT / "artifacts/tuning_20261122"
    frozen_bytes = (out / "frozen_selection.json").read_bytes()
    frozen = json.loads(frozen_bytes)
    protocol = json.loads((out / "protocol.json").read_text(encoding="utf-8"))
    assert frozen["protocol_hash"] == protocol["protocol_hash"] and not frozen["holdout_used"]
    cfg = Config(**frozen["config"]).validate()
    assert cfg.hash == frozen["config_hash"]
    implementation = digest({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                             for name in ["models/count_model.py", "models/tuning.py", "transform/feature_engineer.py", "pipeline/common.py"]})
    assert implementation == protocol["implementation_hash"], "Model code changed after tuning"
    frozen_hash = hashlib.sha256(frozen_bytes).hexdigest()
    if (out / "holdout_gate.json").exists():
        gate = json.loads((out / "holdout_gate.json").read_text(encoding="utf-8"))
        assert gate["frozen_selection_sha256"] == frozen_hash
        print(json.dumps(gate, indent=2))
        return
    opened = {"opened_at": utcnow(), "frozen_selection_sha256": frozen_hash, "protocol_hash": frozen["protocol_hash"]}
    if (out / "holdout_opened.json").exists():
        assert json.loads((out / "holdout_opened.json").read_text(encoding="utf-8"))["frozen_selection_sha256"] == frozen_hash
    else:
        write_json(out / "holdout_opened.json", opened)
    with closing(MongoDBHandler(cfg)) as store:
        source = store.db.prediction_results.find_one({"_id": protocol["source_run_id"], "status": "completed"})
        panel = pd.DataFrame(store.db.daily_counts.find({"dataset_id": source["dataset_id"], "date": {"$lte": protocol["holdout_end"]}},
                           {"_id": 0, "date": 1, "borough": 1, "complaint_type_group": 1, "request_count": 1}))
    panel = panel.sort_values(["date", "borough", "complaint_type_group"]).reset_index(drop=True)
    development = json.loads((out / "development_data.json").read_text(encoding="utf-8"))
    assert digest(panel[panel.date <= development["max_date"]].to_dict("records")) == development["checksum"]
    dates = pd.date_range(protocol["holdout_start"], protocol["holdout_end"]).strftime("%Y-%m-%d").tolist()
    print("Evaluating frozen finalist", frozen["trial"], flush=True)
    finalist = score_frame(FeatureEngineer(cfg).training_frame(panel), cfg, dates)
    write_json(out / "finalist_holdout.json", finalist)
    baseline = validate_candidate("weekday_mean4", panel, cfg, dates)
    write_json(out / "incumbent_holdout.json", baseline)
    promote = frozen["eligible"] and finalist["metrics"]["mae"] < baseline["metrics"]["mae"]
    gate = {"completed_at": utcnow(), "protocol_hash": frozen["protocol_hash"], "frozen_selection_sha256": frozen_hash,
            "dataset_id": source["dataset_id"], "panel_checksum": digest(panel.to_dict("records")),
            "trial": frozen["trial"], "selection_eligible": frozen["eligible"], "finalist_holdout": finalist["metrics"],
            "incumbent_holdout": baseline["metrics"], "decision": "promote" if promote else "retain_incumbent",
            "reason": "selection_threshold_and_lower_holdout_MAE" if promote else "new_model_did_not_pass_both_predeclared_gates",
            "holdout_used_for_tuning": False, "holdout_used_for_promotion_gate": True}
    write_json(out / "holdout_gate.json", gate)
    print(json.dumps(gate, indent=2, default=str), flush=True)


if __name__ == "__main__":
    main()
