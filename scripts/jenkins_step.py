"""Small Jenkins command adapter; orchestration only, no domain logic."""
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.common import artifact_dir, identifier, load_config  # noqa: E402


def main():
    stage = sys.argv[1]
    config = os.getenv("CONFIG_PATH", "config/default.json")
    load_config(config)
    run_id = identifier(os.environ["RUN_ID"])
    common = ["--run-id", run_id, "--config", config]
    if os.getenv("RESUME", "false").lower() == "true":
        common.append("--resume")
    commands = {
        "health": ["main_healthcheck.py", "--config", config, "--write"],
        "backfill": ["main_fetch_period.py", *common, "--output-manifest", "artifacts/ingestion.json"],
        "daily": ["main_fetch.py", *common, "--output-manifest", "artifacts/ingestion.json"],
        "transform": ["main_transform.py", *common, "--input-manifest", "artifacts/ingestion.json", "--output-manifest", "artifacts/dataset.json"],
        "prediction": ["main_prediction.py", *common, "--input-manifest", "artifacts/dataset.json", "--training-policy", os.getenv("TRAINING_POLICY", "auto"),
                       "--output-manifest", "artifacts/prediction.json"],
        "evaluate": ["main_evaluate.py", "--config", config],
    }
    if stage == "export":
        source = artifact_dir("run") / run_id
        destination = ROOT / "artifacts" / "reports"
        destination.mkdir(parents=True, exist_ok=True)
        if source.exists():
            for path in source.iterdir():
                if path.is_file() and path.suffix in (".json", ".csv") and path.stat().st_size < 10_000_000:
                    shutil.copy2(path, destination / path.name)
        return 0
    command = commands[stage]
    if stage in ("daily", "backfill"):
        for env, option in [("FORECAST_ORIGIN_DATE", "--forecast-origin-date"), ("TARGET_DATE", "--target-date")]:
            if os.getenv(env):
                command += [option, os.environ[env]]
    start = time.monotonic()
    result = subprocess.run([sys.executable, *command], cwd=ROOT)
    suite = ET.Element("testsuite", name="pipeline." + stage, tests="1", failures=str(int(result.returncode != 0)))
    case = ET.SubElement(suite, "testcase", name=stage, time=str(time.monotonic() - start))
    if result.returncode:
        ET.SubElement(case, "failure", message=f"Stage exit code {result.returncode}")
    (ROOT / "artifacts").mkdir(exist_ok=True)
    ET.ElementTree(suite).write(ROOT / "artifacts" / (stage + "-junit.xml"), encoding="utf-8", xml_declaration=True)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
