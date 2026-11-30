import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("task, options, stage", [
    ("seed", ["--start-date", "2026-01-01"], "backfill"),
    ("daily", [], "daily"),
    ("prepare", ["--input-manifest", "cli:ingestion"], "dataset"),
    ("predict", ["--input-manifest", "cli:dataset"], "prediction"),
])
def test_tasks_keep_dry_run_offline_from_another_directory(tmp_path, task, options, stage):
    env = dict(os.environ, MONGO_URI="mongodb://127.0.0.1:1")
    result = subprocess.run([sys.executable, str(ROOT / "main.py"), task, "--run-id", "cli", "--dry-run", *options],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    plan = json.loads(result.stdout)
    assert plan["event"] == "dry_run_plan"
    assert plan["stage"] == stage
    assert plan["writes"] is False


def test_unknown_task_and_missing_task_have_nonzero_exit_status():
    for args in [[], ["unknown-task"], ["seed", "--unknown-option"]]:
        result = subprocess.run([sys.executable, "main.py", *args], cwd=ROOT, capture_output=True, text=True, timeout=15)
        assert result.returncode == 2
        assert "usage:" in result.stderr


@pytest.mark.parametrize("task", ["fetch", "model", "verify", "front", "run", "example", "healthcheck"])
def test_task_help_is_available_without_database(task):
    result = subprocess.run([sys.executable, "main.py", task, "--help"], cwd=ROOT, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout
