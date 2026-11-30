import argparse
import csv
from dataclasses import asdict
from datetime import timedelta
import hashlib
from html import escape
from importlib.metadata import version
import json
from pathlib import Path
import pickle
import platform
import subprocess

import numpy as np
import pandas as pd

from nyc311.modeling.output import integer_counts
from nyc311.modeling.selection import ModelSelector
from nyc311.modeling.validation import candidate_names, date_folds, make_model, validate_candidate
from nyc311.core.common import ROOT, day, git_commit, write_json
from event_forecast.panel import prepare_daily_panel
from event_forecast.config import experiment_config


def neutral_records(records):
    return [{({"borough": "area", "complaint_type_group": "category"}.get(key, key)): value
             for key, value in row.items()} for row in records]


def run_example(events_path, coverage_path, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    events_path, coverage_path = Path(events_path), Path(coverage_path)
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    config = experiment_config(coverage)
    with events_path.open(encoding="utf-8", newline="") as stream:
        panel = prepare_daily_panel(
            csv.DictReader(stream), start_date=coverage["start_date"], end_date=coverage["end_date"],
            complete_dates=coverage["complete_dates"], groups=config.groups, timezone=config.business_timezone,
        )
    if panel['count'].isna().any():
        raise ValueError("This comparison requires complete coverage for every example date")
    panel.to_csv(output / "panel.csv", index=False)
    panel = panel.rename(columns={"area": "borough", "category": "complaint_type_group", "count": "request_count"})
    folds, holdout_dates = date_folds(panel, config)
    selection_dates = [date for fold in folds for date in fold]
    if not selection_dates or not holdout_dates:
        raise ValueError("Insufficient history for chronological selection and holdout")
    selection_panel = panel[panel.date < min(holdout_dates)]
    validation = [validate_candidate(name, selection_panel, config, selection_dates) for name in candidate_names(config)]
    selection = ModelSelector(config).select(validation)
    write_json(output / "selection.json", selection)
    selection_digest = hashlib.sha256((output / "selection.json").read_bytes()).hexdigest()
    holdout_comparison = [validate_candidate(name, panel, config, holdout_dates) for name in candidate_names(config)]
    if hashlib.sha256((output / "selection.json").read_bytes()).hexdigest() != selection_digest:
        raise RuntimeError("Selection changed during holdout evaluation")
    holdout = next(result for result in holdout_comparison if result["candidate"] == selection["selected_model"])
    through = panel.date.max()
    target = (day(through) + timedelta(days=config.maturity_days + 1)).isoformat()
    model = make_model(selection["selected_model"], config).fit(panel)
    means = model.predict(panel, target, through)
    payload = pickle.dumps(model)
    restored = pickle.loads(payload).predict(panel, target, through)
    np.testing.assert_allclose(means, restored, rtol=0, atol=0)
    (output / "model.pickle").write_bytes(payload)
    predictions = integer_counts(means)
    forecasts = [{"date": target, "area": area, "category": category, "y_pred": int(prediction)}
                 for (area, category), prediction in zip(config.groups, predictions, strict=True)]
    for name, records in (
        ("validation", [dict(row, candidate=result["candidate"]) for result in validation for row in result["records"]]),
        ("holdout", holdout["records"]), ("forecasts", forecasts),
        ("holdout_comparison", [dict(row, candidate=result["candidate"]) for result in holdout_comparison for row in result["records"]]),
    ):
        pd.DataFrame(neutral_records(records)).to_csv(output / (name + ".csv"), index=False)
    rows = "".join(f"<tr><td>{escape(row['area'])}</td><td>{escape(row['category'])}</td><td>{row['y_pred']}</td></tr>"
                   for row in forecasts)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Research example</title>'
        '<h1>Offline research example</h1><p>Offline experiment. Results describe this archived input and do not establish prospective accuracy.</p>'
        f'<p>Target date: {target}. Data through: {through}.</p>'
        f'<table><thead><tr><th>Area</th><th>Category</th><th>Count</th></tr></thead><tbody>{rows}</tbody></table></html>',
        encoding="utf-8",
    )
    try:
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, stderr=subprocess.DEVNULL))
    except (OSError, subprocess.CalledProcessError):
        dirty = None
    report = {
        "schema_version": "research-example-v2", "data_kind": coverage.get("data_kind", "user_supplied"),
        "application_commit": git_commit(), "config": asdict(config),
        "application_working_tree_dirty": dirty,
        "python": platform.python_version(),
        "dependencies": {name: version(name) for name in ("numpy", "pandas", "catboost")},
        "input_sha256": hashlib.sha256(events_path.read_bytes()).hexdigest(),
        "coverage_sha256": hashlib.sha256(coverage_path.read_bytes()).hexdigest(),
        "panel_sha256": hashlib.sha256((output / "panel.csv").read_bytes()).hexdigest(),
        "groups": len(config.groups), "panel_rows": len(panel),
        "selection_dates": selection_dates, "holdout_dates": holdout_dates,
        "holdout_used_for_selection": False, "selection": selection,
        "study_design_independence": "Not established by chronological splitting alone. Record any prior inspection or candidate changes separately.",
        "validation": [{key: value for key, value in result.items() if key != "records"} for result in validation],
        "holdout": {key: value for key, value in holdout.items() if key != "records"},
        "holdout_comparison": [{key: value for key, value in result.items() if key != "records"} for result in holdout_comparison],
        "selection_sha256": selection_digest,
        "roundtrip_predictions_equal": True, "forecasts": forecasts,
        "limitations": ["Retrospective export does not reconstruct past source visibility or deleted events",
                        "Shared model internals retain legacy column names behind the neutral input adapter",
                        "Does not exercise MongoDB, the source API, Jenkins or the production viewer"],
    }
    write_json(output / "report.json", report)
    return report


def main(argv=None):
    fixture = ROOT / "examples" / "service_requests"
    parser = argparse.ArgumentParser(description="Reproduce chronological model selection on an offline event export")
    parser.add_argument("--events", type=Path, default=fixture / "events.csv")
    parser.add_argument("--coverage", type=Path, default=fixture / "coverage.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run_example(args.events, args.coverage, args.output)
    print(json.dumps({"report": str(args.output / "report.json"), "selected_model": report["selection"]["selected_model"]}))


if __name__ == "__main__":
    main()
