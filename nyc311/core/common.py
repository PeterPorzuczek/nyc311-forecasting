from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from nyc311.core.atomic import replace_file

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "nyc311-v2"


class PipelineError(Exception):
    code = 3


class ConfigError(PipelineError):
    code = 2


class QualityError(PipelineError):
    code = 4


class ModelingError(PipelineError):
    code = 5


class LeaseLost(PipelineError):
    pass


def utcnow():

    now = datetime.now(UTC)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ConfigError("Expected YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError("Invalid calendar date") from exc


def instant(value):
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        return datetime.fromtimestamp(float(value), UTC)
    result = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ConfigError("Technical timestamp must include a UTC offset")
    return result.astimezone(UTC)


def local_created_date(value, tz="America/New_York"):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(ZoneInfo(tz))
    return parsed.date().isoformat()


def dates(start, end):
    value = day(start)
    while value <= day(end):
        yield value.isoformat()
        value += timedelta(days=1)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value or ""):
        raise ConfigError("Identifier must be 1-120 letters, digits, dot, dash or underscore")
    return value


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, default=str, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    replace_file(temp, path)


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


@dataclass
class Config:
    endpoint: str = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
    source: str = "nyc311:erm2-nwe9"
    source_start_date: str = "2020-01-01"
    business_timezone: str = "America/New_York"
    holiday_calendar: str = "us_federal"
    categories: list = field(default_factory=lambda: ["Noise - Residential", "Noise - Street/Sidewalk", "Noise - Commercial", "Illegal Parking", "Blocked Driveway"])
    boroughs: list = field(default_factory=lambda: ["BRONX", "BROOKLYN", "MANHATTAN", "QUEENS", "STATEN ISLAND"])
    unknown_policy: str = "include"
    category_mapping_version: str = "nyc311-groups-v1"
    page_size: int = 5000
    write_batch_size: int = 250
    lookback_days: int = 7
    cpu_threads: int = 2
    connect_timeout_seconds: int = 10
    read_timeout_seconds: int = 60
    retry_attempts: int = 6
    retry_base_seconds: float = 5
    retry_max_seconds: int = 60
    lease_seconds: int = 120
    maturity_days: int = 2
    maturity_min_reads: int = 2
    maturity_read_separation_hours: float = 12
    maturity_hour_check_min_count: int = 0
    maturity_min_active_hours: int = 22
    maturity_max_revision_fraction: float = 0.02
    source_completed_lag_days: int = 1
    update_mode: str = "auto"
    update_overlap_seconds: int = 3600
    daily_page_budget: int = 200
    reconciliation_days_per_run: int = 2
    open_keys_per_run: int = 500
    min_train_days: int = 90
    folds: int = 3
    fold_days: int = 14
    holdout_days: int = 28
    refit_days: int = 7
    max_training_days: int = 730
    candidate_timeout_seconds: int = 1800
    catboost_iterations: int = 400
    catboost_depth: int = 6
    catboost_learning_rate: float = 0.05
    catboost_l2_leaf_reg: float = 10.0
    catboost_loss: str = "Poisson"
    catboost_feature_set: str = "legacy"
    catboost_offset: bool = False
    catboost_relative_residual: bool = False
    min_feature_history_days: int = 28
    min_baseline_gain: float = 0.02
    max_staleness_days: int = 7
    seed: int = 42
    feature_schema_version: str = "nyc311-features-v2"
    mongo_timeout_ms: int = 5000

    def validate(self):
        if self.holiday_calendar not in ("us_federal", "none"):
            raise ConfigError("holiday_calendar must be us_federal or none")
        if not isinstance(self.write_batch_size, int) or not 1 <= self.write_batch_size <= 1000:
            raise ConfigError("write_batch_size must be an integer in 1..1000")
        if self.maturity_hour_check_min_count < 0 or not 1 <= self.maturity_min_active_hours <= 23:
            raise ConfigError("Invalid maturity hourly coverage policy")
        if not 0 <= self.maturity_max_revision_fraction < 1:
            raise ConfigError("Invalid maturity revision tolerance")
        day(self.source_start_date)
        ZoneInfo(self.business_timezone)
        positive = ["page_size", "cpu_threads", "retry_attempts", "lease_seconds", "maturity_days", "maturity_min_reads", "daily_page_budget", "min_train_days", "folds", "fold_days", "holdout_days", "refit_days", "candidate_timeout_seconds", "catboost_iterations", "catboost_depth", "min_feature_history_days", "retry_base_seconds", "source_completed_lag_days", "max_staleness_days"]
        if any(getattr(self, key) <= 0 for key in positive):
            raise ConfigError("Positive configuration values required")
        if self.unknown_policy not in ("include", "exclude") or self.update_mode not in ("auto", "enabled", "disabled"):
            raise ConfigError("Invalid UNKNOWN or updates policy")
        if self.page_size > 50000 or self.min_train_days < 7 or self.maturity_days < self.source_completed_lag_days:
            raise ConfigError("Invalid page size, training length or maturity lag")
        if len(set(self.categories)) != len(self.categories) or "OTHER" in self.categories:
            raise ConfigError("Categories must be distinct; OTHER is added automatically")
        if not 1 <= self.catboost_depth <= 10 or not 0 < self.catboost_learning_rate <= 1 or self.catboost_l2_leaf_reg < 0:
            raise ConfigError("Invalid CatBoost parameters")
        if self.catboost_loss not in ("Poisson", "MAE") or self.catboost_feature_set not in ("legacy", "stationary", "seasonal"):
            raise ConfigError("Invalid count-model objective or feature set")
        if not isinstance(self.catboost_offset, bool):
            raise ConfigError("catboost_offset must be boolean")
        if not isinstance(self.catboost_relative_residual, bool):
            raise ConfigError("catboost_relative_residual must be boolean")
        if self.catboost_relative_residual and (
                self.catboost_loss != "MAE" or not self.catboost_offset
                or self.catboost_feature_set != "seasonal"
                or self.feature_schema_version not in ("nyc311-features-v3", "event-count-features-v3")):
            raise ConfigError("catboost_relative_residual requires MAE, weekday offset and seasonal v3 features")
        if self.max_training_days < self.min_train_days + self.folds * self.fold_days + self.holdout_days + self.maturity_days:
            raise ConfigError("Training window too small for validation contract")
        if not 0 <= self.min_baseline_gain < 1:
            raise ConfigError("min_baseline_gain must be in [0,1)")
        return self

    @property
    def hash(self):
        data = asdict(self)

        for key, default in (("catboost_loss", "Poisson"), ("catboost_feature_set", "legacy"),
                             ("catboost_offset", False), ("catboost_relative_residual", False),
                             ("holiday_calendar", "us_federal")):
            if data[key] == default:
                del data[key]
        return digest(data)

    @property
    def groups(self):
        areas = self.boroughs + (["UNKNOWN"] if self.unknown_policy == "include" else [])
        return [(b, c) for b in areas for c in self.categories + ["OTHER"]]


def load_config(path=None):

    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
    data = json.loads(Path(path).read_text(encoding="utf-8-sig")) if path else {}
    for key in ("page_size", "lookback_days", "cpu_threads"):
        if key.upper() in os.environ:
            data[key] = int(os.environ[key.upper()])
    try:
        return Config(**data).validate()
    except (TypeError, ValueError) as exc:
        raise ConfigError("Invalid configuration") from exc


def artifact_dir(kind):
    value = os.environ.get(f"{kind.upper()}_ARTIFACT_DIR")
    if not value:
        raise ConfigError(f"Set {kind.upper()}_ARTIFACT_DIR to a persistent absolute path")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ConfigError("Artifact path must be absolute")
    path = path.resolve()
    workspace = Path(os.environ.get("WORKSPACE", str(ROOT))).resolve()
    if path == workspace or workspace in path.parents:
        raise ConfigError("Persistent artifacts must be outside workspace")
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_future(context, now=None):
    if context.get("purpose", "production") != "production":
        return
    boundary = datetime.combine(day(context["target_date"]), datetime.min.time(), ZoneInfo(context["timezone"]))
    cutoff = instant(context["as_of_at"]) if context.get("as_of_at") else (now or utcnow())
    if cutoff >= boundary or (now or utcnow()) >= boundary:
        raise ModelingError("late_run: target day has already started; ordinary future publication blocked")


def horizons(origin, target, through):
    return {"business_horizon_days": (day(target) - day(origin)).days,
            "effective_horizon_days": (day(target) - day(through)).days,
            "data_staleness_days": (day(origin) - day(through)).days}


def log(event, run_id=None, attempt_id=None, stage=None, level="INFO", **fields):
    print(canonical({"event": event, "time": utcnow(), "level": level, "run_id": run_id,
                     "attempt_id": attempt_id, "stage": stage, **fields}), flush=True)
