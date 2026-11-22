"""Shared, secret-free CLI; nonzero exit codes are part of the pipeline contract."""
import argparse
import os
from uuid import uuid4

from pymongo.errors import PyMongoError

from load.mongo_client import MongoDBHandler
from pipeline.common import ConfigError, PipelineError, artifact_dir, day, identifier, load_config, log
from pipeline.manifests import input_manifest


def parser(stage):
    result = argparse.ArgumentParser(description="NYC311 native pipeline: " + stage)
    result.add_argument("--config", help="JSON configuration; env overrides PAGE_SIZE/LOOKBACK_DAYS/CPU_THREADS")
    result.add_argument("--run-id", default=os.getenv("RUN_ID"))
    result.add_argument("--attempt-id", default=os.getenv("BUILD_TAG") or uuid4().hex)
    result.add_argument("--resume", action="store_true")
    result.add_argument("--dry-run", action="store_true")
    result.add_argument("--output-manifest")
    if stage in ("daily", "backfill"):
        result.add_argument("--start-date" if stage == "backfill" else "--bootstrap-start", dest="start", default=os.getenv("START_DATE"))
        result.add_argument("--end-date", default=os.getenv("END_DATE"))
        result.add_argument("--page-size", type=int)
        result.add_argument("--forecast-origin-date")
        result.add_argument("--target-date")
        result.add_argument("--purpose", choices=["production", "backtest"], default="production")
    elif stage in ("dataset", "prediction"):
        result.add_argument("--input-manifest", required=True)
        if stage == "prediction":
            result.add_argument("--calculation-type", choices=["future_forecast"], default="future_forecast")
            result.add_argument("--training-policy", choices=["train", "reuse", "auto"], default="auto")
            result.add_argument("--model-id")
    elif stage == "evaluate":
        result.add_argument("--forecast-run-id")
        result.add_argument("--dataset-id")
        result.add_argument("--max-runs", type=int, default=100)
    elif stage == "healthcheck":
        result.add_argument("--write", action="store_true")
        result.add_argument("--probe-api", action="store_true")
    return result


def entry(stage, argv=None):
    args = parser(stage).parse_args(argv)
    store = None
    try:
        cfg = load_config(args.config)
        if getattr(args, "page_size", None) is not None:
            cfg.page_size = args.page_size
            cfg.validate()
        if stage not in ("evaluate", "healthcheck"):
            if not args.run_id:
                raise ConfigError("--run-id is required")
            identifier(args.run_id)
        for value in (getattr(args, "start", None), getattr(args, "end_date", None),
                      getattr(args, "forecast_origin_date", None), getattr(args, "target_date", None)):
            if value:
                day(value)
        if stage == "backfill" and not args.start and not args.resume:
            raise ConfigError("--start-date or START_DATE is required")
        if getattr(args, "start", None) and getattr(args, "end_date", None) and day(args.start) > day(args.end_date):
            raise ConfigError("start-date must not exceed end-date")
        # Dry-run is strictly read-only, including indexes and local artifacts.
        if args.dry_run:
            log("dry_run_plan", args.run_id, args.attempt_id, stage, config_hash=cfg.hash,
                details={k: v for k, v in vars(args).items() if k not in ("config",)}, writes=False)
            return 0
        if stage not in ("healthcheck", "evaluate"):
            artifact_dir("run")
        if stage == "prediction":
            artifact_dir("model")
        store = MongoDBHandler(cfg)
        if stage == "healthcheck":
            result = store.healthcheck(args.write)
            if args.probe_api:
                from extract.nyc311_scraper import NYC311Scraper
                result["api"] = NYC311Scraper(cfg).probe_updates()
            log("healthcheck", stage=stage, **result)
            return 0
        store.ensure_indexes()
        if stage in ("daily", "backfill"):
            from pipeline.ingestion import Ingestor
            result = Ingestor(store, cfg).run(args.run_id, args.attempt_id, stage, args.start, args.end_date,
                     args.resume, args.forecast_origin_date, args.target_date, args.purpose, args.output_manifest)
        elif stage == "dataset":
            from transform.dataset_builder import DatasetBuilder
            manifest = input_manifest(store, args.input_manifest, "ingestion", args.run_id, cfg.hash)
            result = DatasetBuilder(store, cfg).build(manifest, args.attempt_id, args.output_manifest, args.resume)
        elif stage == "prediction":
            from pipeline.prediction import Predictor
            manifest = input_manifest(store, args.input_manifest, "dataset", args.run_id, cfg.hash)
            result = Predictor(store, cfg).run(manifest, args.attempt_id, args.training_policy, args.model_id,
                                             args.resume, args.output_manifest)
        else:
            from pipeline.evaluation import evaluate
            if not 1 <= args.max_runs <= 10000:
                raise ConfigError("max-runs must be 1..10000")
            result = evaluate(store, args.forecast_run_id, args.dataset_id, args.max_runs)
        log("stage_completed", args.run_id, args.attempt_id, stage, result_id=result.get("_id"),
            **({"evaluation": result} if stage == "evaluate" else {}))
        return 0
    except PipelineError as exc:
        log("stage_failed", args.run_id, args.attempt_id, stage, "ERROR", error=type(exc).__name__, message=str(exc), exit_code=exc.code)
        return exc.code
    except PyMongoError as exc:
        # Driver messages may contain URIs/credentials. Report safe type only.
        log("stage_failed", args.run_id, args.attempt_id, stage, "ERROR", error=type(exc).__name__, exit_code=3)
        return 3
    except (OSError, ValueError, KeyError) as exc:
        log("stage_failed", args.run_id, args.attempt_id, stage, "ERROR", error=type(exc).__name__, exit_code=2)
        return 2
    except Exception as exc:
        log("stage_failed", args.run_id, args.attempt_id, stage, "ERROR", error=type(exc).__name__, exit_code=5)
        return 5
    finally:
        if store is not None:
            store.close()
