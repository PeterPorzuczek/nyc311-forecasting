import argparse
import sys
from contextlib import closing
from uuid import uuid4
from zoneinfo import ZoneInfo

from nyc311.storage.mongo_client import MongoDBHandler
from nyc311.core.common import PipelineError, identifier, load_config, log, utcnow, write_json
from nyc311.workflow import fetch_current, refresh_model, verify_forecast


def refresh(argv):
    parser = argparse.ArgumentParser(prog="main.py", description="Refresh source data, publish or verify a forecast.")
    parser.add_argument("stage", choices=["fetch", "model", "verify"])
    parser.add_argument("--config", default="config/production.json")
    parser.add_argument("--run-id")
    parser.add_argument("--snapshot-id", help="Completed snapshot handed off by the upstream fetch")
    parser.add_argument("--forecast-run-id", help="Forecast publication to verify")
    parser.add_argument("--force-refresh", action="store_true", help="Fetch again using a new ingestion run; preserves earlier snapshots")
    parser.add_argument("--training-policy", choices=["auto", "train", "reuse"], default="auto")
    parser.add_argument("--output", default="artifacts/refresh.json")
    args = parser.parse_args(argv)
    if args.force_refresh and args.stage != "fetch":
        parser.error("--force-refresh applies only to fetch")
    if args.stage == "verify" and (not args.snapshot_id or not args.forecast_run_id):
        parser.error("verify requires --snapshot-id and --forecast-run-id")
    cfg = load_config(args.config)
    today = utcnow().astimezone(ZoneInfo(cfg.business_timezone)).strftime("%Y%m%d")
    suffix = "-refresh-" + uuid4().hex[:8] if args.force_refresh else ""
    run_id = identifier(args.run_id or f"nyc311-{args.stage}-{today}{suffix}")
    attempt = uuid4().hex
    try:
        with closing(MongoDBHandler(cfg)) as store:
            store.ensure_indexes()
            if args.stage == "fetch":
                result = fetch_current(store, cfg, run_id, attempt, force_refresh=args.force_refresh)
            elif args.stage == "model":
                result = refresh_model(store, cfg, run_id, attempt, args.training_policy, args.snapshot_id)
            else:
                result = verify_forecast(store, cfg, args.forecast_run_id, args.snapshot_id)
        write_json(args.output, result)
        log("refresh_completed", run_id, attempt, args.stage, result=result)
        return 0
    except PipelineError as exc:
        write_json(args.output, {"status": "failed", "stage": args.stage, "run_id": run_id,
                                 "attempt_id": attempt, "retryable": exc.code == 75,
                                 "error": type(exc).__name__, "message": str(exc)})
        log("refresh_failed", run_id, attempt, args.stage, "ERROR", error=type(exc).__name__, message=str(exc))
        return exc.code


def main(argv=None):
    tasks = {
        "fetch": "Admit current source data, or reuse a current snapshot without API calls",
        "seed": "Import a historical date range",
        "prepare": "Build a complete panel and features from an ingestion manifest",
        "model": "Prepare, forecast and evaluate from an admitted snapshot",
        "front": "Serve the results application",
        "run": "Run seed, prepare, predict and evaluate in sequence",
        "daily": "Run incremental ingestion with an explicit run identifier",
        "predict": "Publish predictions from an explicit dataset manifest",
        "evaluate": "Evaluate forecasts when observations are available",
        "verify": "Check a forecast publication against its source snapshot",
        "healthcheck": "Check MongoDB and optionally the source API",
        "example": "Run the isolated offline research example",
        "backfill-error-range": "Inspect or attach an empirical range from verified holdout evidence",
    }
    parser = argparse.ArgumentParser(
        description="NYC311 tasks. Use main.py TASK --help for task options.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Tasks:\n" + "\n".join(f"  {name:22} {description}" for name, description in tasks.items()),
    )
    parser.add_argument("task", choices=tasks, metavar="TASK")
    parser.add_argument("options", nargs=argparse.REMAINDER)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.task in {"fetch", "model", "verify"}:
        return refresh([args.task, *args.options])
    stages = {"seed": "backfill", "prepare": "dataset", "predict": "prediction",
              "daily": "daily", "evaluate": "evaluate", "healthcheck": "healthcheck"}
    if args.task in stages:
        from nyc311.core.stages import entry
        return entry(stages[args.task], args.options)
    if args.task == "front":
        from nyc311.frontend.app import main as task
    elif args.task == "run":
        from nyc311.local import main as task
    elif args.task == "example":
        from nyc311.modeling.example import main as task
    else:
        from nyc311.modeling.backfill_error_range import main as task
    return task(args.options)
