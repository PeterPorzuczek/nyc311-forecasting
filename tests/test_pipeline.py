import json
import os
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.error import URLError
from urllib.request import urlopen

import pytest

from nyc311.core.common import ConfigError, QualityError, ROOT, utcnow
from nyc311.ingestion.service import Ingestor
from tests.conftest import safe_test_database
from tests.fixtures import FixtureAPI, FixtureServer
from tests.test_api import row


def check_frontend(settings, env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [sys.executable, str(ROOT / "main.py"), "front", "--config", str(settings), "--port", str(port)]
    with subprocess.Popen(command, cwd=settings.parent, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as process:
        try:
            url = f"http://127.0.0.1:{port}"
            ready = False
            for _ in range(100):
                if process.poll() is not None:
                    pytest.fail(process.stderr.read().decode())
                try:
                    with urlopen(url + "/health", timeout=1) as response:
                        ready = response.read() == b"ok"
                    if ready:
                        break
                except URLError:
                    time.sleep(.1)
            assert ready, "Frontend did not become healthy"
            with urlopen(url + "/api/prediction-results?run_id=smoke", timeout=10) as response:
                results = json.load(response)
            assert results[0]["run_id"] == "smoke"
            assert all(type(row["y_pred"]) is int for row in results[0]["forecasts"])
            for path, content_type in [("/tomorrow", "text/html"), ("/app.js", "text/javascript"), ("/styles.css", "text/css")]:
                with urlopen(url + path, timeout=5) as response:
                    assert response.status == 200 and response.headers["Content-Type"].startswith(content_type)
                    assert len(response.read()) > 100
        finally:
            process.terminate()
            process.wait(timeout=15)


def test_test_database_guard(monkeypatch):
    for name in ("nyc311_forecasting", "test", "nyc311_test_x", "nyc311_test_a/b"):
        with pytest.raises(ValueError):
            safe_test_database(name)
    monkeypatch.setenv("MONGO_DB_NAME", "nyc311_test_application")
    with pytest.raises(ValueError):
        safe_test_database("nyc311_test_application")


def test_cli_dates_mongo_failure_dry_run(tmp_path):
    env = {**os.environ, "MONGO_URI": "mongodb://127.0.0.1:1", "RUN_ARTIFACT_DIR": str(tmp_path / "runs")}
    config = tmp_path / "settings.json"
    config.write_text(json.dumps({"mongo_timeout_ms": 100}), encoding="utf-8")
    for task, args, expected in [
        ("seed", ["--start-date", "bad"], 2),
        ("seed", ["--start-date", "2026-11-02", "--end-date", "2026-11-01"], 2),
        ("daily", [], 3),
        ("daily", ["--dry-run"], 0),
    ]:
        completed = subprocess.run([sys.executable, str(ROOT / "main.py"), task, "--run-id", "cli-test", "--config", str(config), *args],
                                   env=env, capture_output=True, text=True)
        assert completed.returncode == expected, completed.stdout + completed.stderr


@pytest.mark.integration
def test_daily_requires_bootstrap_and_resume_parameter_match(mongo, config):
    with pytest.raises(ConfigError, match="bootstrap"):
        Ingestor(mongo, config, FixtureAPI([])).run("no-state", "a", "daily")
    Ingestor(mongo, config, FixtureAPI([])).run("seed", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    with pytest.raises(ConfigError, match="differs"):
        Ingestor(mongo, config, FixtureAPI([])).run("seed", "b", "backfill", "2026-11-02", resume=True, purpose="backtest")


@pytest.mark.integration
def test_partial_ingestion_checkpoint_resume(mongo, config):
    config.daily_page_budget = 1
    api = FixtureAPI([row("1"), row("2"), row("3")], config.page_size)
    with pytest.raises(QualityError, match="Partial"):
        Ingestor(mongo, config, api).run("limited", "a", "daily", start="2026-11-01", end="2026-11-01", purpose="backtest")
    cp = mongo.db.checkpoints.find_one({"run_id": "limited"})
    assert cp["state"] == "running" and cp["cursor"][1] == "2"
    assert mongo.db.manifests.find_one({"_id": "limited:ingestion"})["status"] == "partial"
    manifest = Ingestor(mongo, config, api).run("limited", "b", "daily", resume=True, purpose="backtest")
    assert manifest["status"] == "completed"
    assert mongo.db.raw_current.count_documents({}) == 3
    assert mongo.db.raw_history.count_documents({}) == 3


@pytest.mark.integration
def test_update_stream_budget_and_older_closed(mongo, config):
    config.update_mode = "enabled"
    api = FixtureAPI([row("1", status="Closed")], config.page_size, updates=True)
    Ingestor(mongo, config, api).run("seed", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    config.daily_page_budget = 2
    config.lookback_days = 1


    updated = (utcnow() - timedelta(seconds=1)).isoformat()
    api.rows = [{**row(str(i), status="Closed", descriptor="changed"), ":updated_at": updated} for i in (1, 2, 3)]
    with pytest.raises(QualityError):
        Ingestor(mongo, config, api).run("changes", "b", "daily", start="2026-11-02", end="2026-11-02", purpose="backtest")
    state = mongo.db.ingestion_state.find_one({"_id": "updated"})
    assert not state["complete"] and state["cursor"][1] == "2"
    try:
        Ingestor(mongo, config, api).run("changes", "c", "daily", resume=True, purpose="backtest")
    except QualityError:
        Ingestor(mongo, config, api).run("changes", "d", "daily", resume=True, purpose="backtest")
    assert mongo.db.raw_current.find_one({"_id": "1"})["source_payload"]["descriptor"] == "changed"
    assert mongo.db.ingestion_state.find_one({"_id": "updated"})["complete"]


@pytest.mark.integration
@pytest.mark.smoke
@pytest.mark.parametrize('relative', [False, True])
def test_full_native_cli_smoke(mongo, config, tmp_path, relative):
    if relative:
        config.catboost_loss = 'MAE'
        config.catboost_offset = True
        config.catboost_feature_set = 'seasonal'
        config.feature_schema_version = 'nyc311-features-v3'
        config.catboost_relative_residual = True
        config.validate()
    origin = utcnow().astimezone(ZoneInfo(config.business_timezone)).date()
    end = origin - timedelta(days=1)
    start = end - timedelta(days=34)
    rows = []
    for n in range(35):
        d = start + timedelta(days=n)
        for k in range(1 + n % 3):
            rows.append(row(f"{n:03d}-{k}", d.isoformat() + "T12:00:00.000"))
    with FixtureServer(rows) as server:
        config.endpoint = server.url
        settings = tmp_path / "settings.json"
        settings.write_text(json.dumps(asdict(config)), encoding="utf-8")
        env = {**os.environ, "MONGO_URI": os.environ["MONGO_TEST_URI"], "MONGO_DB_NAME": mongo.db.name}
        common = ["--run-id", "smoke", "--config", str(settings)]
        manifests = [tmp_path / f"{x}.json" for x in ("ingestion", "dataset", "prediction")]
        commands = [
            ["main.py", "seed", *common, "--start-date", str(start), "--end-date", str(end), "--output-manifest", str(manifests[0])],
            ["main.py", "prepare", *common, "--input-manifest", str(manifests[0]), "--output-manifest", str(manifests[1])],
            ["main.py", "predict", *common, "--input-manifest", str(manifests[1]), "--training-policy", "train", "--output-manifest", str(manifests[2])],
        ]
        logs = []
        for command in commands:
            result = subprocess.run([sys.executable, *command], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
            logs.append({"command": command, "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
            assert result.returncode == 0, result.stdout + result.stderr
        raw_count, history_count = mongo.db.raw_current.count_documents({}), mongo.db.raw_history.count_documents({})
        forecasts = list(mongo.db.forecasts.find({"forecast_run_id": "smoke"}))
        assert len(forecasts) == len(config.groups)
        assert {f["target_date"] for f in forecasts} == {(origin + timedelta(days=1)).isoformat()}
        assert all(f["effective_horizon_days"] == 3 for f in forecasts)
        assert all(isinstance(f["y_pred"], int) and f["y_pred"] >= 0 for f in forecasts)
        assert mongo.db.model_runs.count_documents({"run_id": "smoke"}) == 3
        if relative:
            candidate = mongo.db.model_runs.find_one({'run_id': 'smoke', 'candidate': 'catboost_mae'})
            assert candidate['status'] == 'ok'
            assert candidate['target_transform'] == 'weekday_relative_residual'
            from nyc311.frontend.app import get_results
            audit = get_results(mongo.db, 'smoke')[0]['model_audit']
            assert next(row for row in audit['candidates'] if row['candidate'] == 'catboost_mae')['target_transform'] == 'weekday_relative_residual'
        assert mongo.db.diagnostics.count_documents({"run_id": "smoke"}) == len(config.groups)
        snapshot_id = json.loads(manifests[0].read_text())["snapshot_id"]
        verification = tmp_path / "verification.json"
        result = subprocess.run([sys.executable, "main.py", "verify", "--config", str(settings),
            "--snapshot-id", snapshot_id, "--forecast-run-id", "smoke", "--output", str(verification)],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(verification.read_text())["forecast_rows"] == len(config.groups)
        for command in commands:
            result = subprocess.run([sys.executable, *command, "--resume"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
            assert result.returncode == 0, result.stdout + result.stderr
        assert mongo.db.raw_current.count_documents({}) == raw_count
        assert mongo.db.raw_history.count_documents({}) == history_count
        assert list(mongo.db.forecasts.find({"forecast_run_id": "smoke"})) == forecasts

        workspace = tmp_path / "disposable_workspace"
        workspace.mkdir()
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(workspace / ".venv")], check=True)
        shutil.rmtree(workspace)
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(workspace / ".venv")], check=True)
        assert mongo.db.forecasts.count_documents({}) == len(forecasts)
        model = mongo.db.models.find_one({"status": "completed"})
        assert Path(model["artifact"]["path"]).is_file()
        if relative:
            expected_transform = 'weekday_relative_residual' if model['selection']['selected_model'] == 'catboost_mae' else None
            assert model['target_transform'] == expected_transform
        assert (Path(os.environ["RUN_ARTIFACT_DIR"]) / "smoke" / "prediction_manifest.json").is_file()
        result = subprocess.run([sys.executable, "main.py", "evaluate", "--forecast-run-id", "smoke", "--config", str(settings)],
                                cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0 and '"evaluated":0' in result.stdout

        check_frontend(settings, env)

        artifact = ROOT / "artifacts" / "smoke-execution.json"
        artifact.parent.mkdir(exist_ok=True)
        artifact.write_text(json.dumps({"steps": logs, "raw_count": raw_count, "forecast_count": len(forecasts),
                                       "selected_model": model["selection"]["selected_model"]}, indent=2), encoding="utf-8")
