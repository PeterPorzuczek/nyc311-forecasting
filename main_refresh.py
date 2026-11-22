"""Refresh current source data or publish a forecast from an admitted snapshot."""
import argparse
from contextlib import closing
from uuid import uuid4
from zoneinfo import ZoneInfo

from load.mongo_client import MongoDBHandler
from pipeline.common import PipelineError, identifier, load_config, log, utcnow, write_json
from pipeline.refresh import fetch_current, refresh_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["fetch", "model"])
    parser.add_argument("--config", default="config/production.json")
    parser.add_argument("--run-id")
    parser.add_argument("--training-policy", choices=["auto", "train", "reuse"], default="auto")
    parser.add_argument("--output", default="artifacts/refresh.json")
    args = parser.parse_args()
    cfg = load_config(args.config)
    today = utcnow().astimezone(ZoneInfo(cfg.business_timezone)).strftime("%Y%m%d")
    run_id = identifier(args.run_id or f"nyc311-{args.stage}-{today}")
    attempt = uuid4().hex
    try:
        with closing(MongoDBHandler(cfg)) as store:
            store.ensure_indexes()
            result = (fetch_current(store, cfg, run_id, attempt) if args.stage == "fetch" else
                      refresh_model(store, cfg, run_id, attempt, args.training_policy))
        write_json(args.output, result)
        log("refresh_completed", run_id, attempt, args.stage, result=result)
        return 0
    except PipelineError as exc:
        log("refresh_failed", run_id, attempt, args.stage, "ERROR", error=type(exc).__name__, message=str(exc))
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
