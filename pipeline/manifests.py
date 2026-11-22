"""Explicit lineage, immutable logical run context and durable stage manifests."""
import json
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.common import (ConfigError, SCHEMA, artifact_dir, day, git_commit,
                             identifier, utcnow, write_json)


def init_run(handler, cfg, run_id, attempt_id, mode, parameters, resume, lease):
    identifier(run_id)
    existing = handler.db.pipeline_runs.find_one({"_id": run_id})
    if existing:
        if not resume:
            raise ConfigError("run_id already exists; use --resume with identical parameters")
        if existing["config_hash"] != cfg.hash or existing["mode"] != mode:
            raise ConfigError("Resume configuration/mode differs from original run")
        for key, value in parameters.items():
            if value is not None and existing["parameters"].get(key) != value:
                raise ConfigError("Resume parameter differs: " + key)
        return existing
    if resume:
        raise ConfigError("--resume requires an existing run_id")
    started = utcnow()
    origin = day(parameters.get("forecast_origin_date") or started.astimezone(ZoneInfo(cfg.business_timezone)).date())
    target = day(parameters.get("target_date") or origin + timedelta(days=1))
    purpose = parameters.get("purpose", "production")
    if purpose == "production" and target != origin + timedelta(days=1):
        raise ConfigError("Production target must equal origin + 1 local day")
    params = {**parameters, "forecast_origin_date": origin.isoformat(), "target_date": target.isoformat()}
    context = {"_id": run_id, "run_id": run_id, "attempt_id": attempt_id, "mode": mode,
               "parameters": params, "config_hash": cfg.hash, "started_at": started,
               "forecast_origin_date": origin.isoformat(), "target_date": target.isoformat(),
               "timezone": cfg.business_timezone, "as_of_at": None, "snapshot_id": None,
               "purpose": purpose, "git_commit": git_commit(), "schema_version": SCHEMA}
    lease.commit("pipeline_runs", run_id, context)
    return context


def stage_manifest(context, attempt_id, stage, status, **values):
    return {"_id": context["run_id"] + ":" + stage, "schema_version": SCHEMA,
            "data_schema_version": SCHEMA, "run_id": context["run_id"], "attempt_id": attempt_id,
            "stage": stage, "status": status, "input_manifest_ids": [], "dataset_id": None,
            "ingestion_run_id": context["run_id"],
            "snapshot_id": context.get("snapshot_id"), "as_of_at": context.get("as_of_at"),
            "target_date": context["target_date"], "forecast_origin_date": context["forecast_origin_date"],
            "timezone": context["timezone"], "purpose": context["purpose"],
            "git_commit": context["git_commit"], "config_hash": context["config_hash"],
            "started_at": context["started_at"], "finished_at": utcnow(), "error": None,
            "quality_checks": {}, "artifact_refs": {}, **values}


def save_manifest(handler, manifest, lease, output=None):
    lease.commit("manifests", manifest["_id"], manifest)
    export_manifest(manifest, output)


def export_manifest(manifest, output=None):
    directory = artifact_dir("run") / identifier(manifest["run_id"])
    write_json(directory / (manifest["stage"] + "_manifest.json"), manifest)
    write_json(directory / "manifest.json", manifest)
    if output:
        write_json(output, manifest)


def input_manifest(handler, reference, expected_stage, run_id, config_hash):
    if not reference:
        raise ConfigError("--input-manifest is required (JSON path or manifest id)")
    path = Path(reference)
    manifest_id = json.loads(path.read_text(encoding="utf-8-sig"))["_id"] if path.is_file() else reference
    manifest = handler.db.manifests.find_one({"_id": manifest_id})
    if not manifest or manifest["stage"] != expected_stage or manifest["status"] != "completed":
        raise ConfigError("Input manifest missing, incomplete or wrong stage")
    if manifest["run_id"] != run_id or manifest["config_hash"] != config_hash:
        raise ConfigError("Input manifest run/config mismatch")
    return manifest


def record_failure(handler, run_id, attempt_id, stage, error, output=None):
    """Best effort only; never replaces the original exception or a completed run."""
    from pipeline.common import LeaseLost, PipelineError
    if isinstance(error, LeaseLost):
        return
    try:
        with handler.lease(stage + ":" + run_id, attempt_id) as lease:
            old = handler.db.manifests.find_one({"_id": run_id + ":" + stage})
            context = handler.db.pipeline_runs.find_one({"_id": run_id})
            if not context or (old and old["status"] == "completed"):
                return
            publication = handler.db.prediction_results.find_one({"_id": run_id}) if stage == "prediction" else None
            if publication and (publication["status"] == "completed" or publication.get("attempt_id") != attempt_id):
                return
            manifest = stage_manifest(context, attempt_id, stage, "failed", error={"type": type(error).__name__,
                                      "message": str(error) if isinstance(error, PipelineError) else "Stage failed; see structured exception type"})
            save_manifest(handler, manifest, lease, output)
            if publication:
                lease.commit("prediction_results", run_id, {**publication, "status": "failed", "error": manifest["error"]})
    except Exception:
        pass
