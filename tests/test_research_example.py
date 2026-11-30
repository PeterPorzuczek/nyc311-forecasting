import json
import subprocess
import sys

from pipeline.common import ROOT


def test_offline_example_produces_auditable_integer_forecasts(tmp_path):
    output = tmp_path / "research"
    result = subprocess.run(
        [sys.executable, "-m", "scripts.research_example", "--output", str(output)],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((output / "report.json").read_text())
    assert report["data_kind"] == "synthetic"
    assert report["holdout_used_for_selection"] is False
    assert max(report["selection_dates"]) < min(report["holdout_dates"])
    assert report["groups"] == 4
    assert report["panel_rows"] == 336
    assert len(report["input_sha256"]) == 64
    assert isinstance(report["application_working_tree_dirty"], bool)
    assert report["roundtrip_predictions_equal"] is True
    assert all(isinstance(row["y_pred"], int) and row["y_pred"] >= 0 for row in report["forecasts"])
    assert len(report["forecasts"]) == 4
    again = subprocess.run(
        [sys.executable, "-m", "scripts.research_example", "--output", str(output)],
        cwd=ROOT, capture_output=True, text=True, timeout=15,
    )
    assert again.returncode != 0
