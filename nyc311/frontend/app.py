import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from nyc311.storage.mongo_client import MongoDBHandler
from nyc311.modeling.diagnostics import metrics
from nyc311.core.common import load_config
from nyc311.frontend.model_audit import get_model_audit
from nyc311.frontend.accuracy import BOROUGHS, LEGACY_CATEGORIES, get_accuracy


def get_results(db, run_id=None, offset=0, limit=20):
    query = {"status": "completed"}
    if run_id:
        query["_id"] = run_id
    runs = list(db.prediction_results.find(query, {"manifest_values": 0, "parameters": 0}).sort(
        [("issued_at", -1), ("_id", 1)]).skip(offset).limit(limit))
    for run in runs:
        run["model_audit"] = get_model_audit(db, run)
        run["diagnostics"] = list(db.diagnostics.find({"run_id": run["run_id"]},
            {"_id": 0, "operation_id": 0, "write_sequence": 0}).limit(250))
        run["forecasts"] = list(db.forecasts.find({"forecast_run_id": run["run_id"]}, {"expected_count": 0}).sort(
            [("borough", 1), ("complaint_type_group", 1)]).limit(250))
        for forecast in run["forecasts"]:
            evaluation = db.forecast_evaluations.find_one({"forecast_id": forecast["_id"]},
                sort=[("label_as_of_at", -1), ("evaluated_at", -1), ("_id", 1)])
            forecast["y_true"] = evaluation["y_true"] if evaluation else None
            forecast["label_version"] = evaluation["label_version"] if evaluation else None
            forecast["observed_count"] = evaluation.get("observed_count", evaluation["y_true"]) if evaluation else None
            forecast["label_status"] = evaluation.get("label_status", "admitted") if evaluation else "unavailable"
            forecast["label_quality"] = evaluation.get("label_quality") if evaluation else None
            forecast["source_observed_at"] = evaluation.get("source_observed_at") if evaluation else None
        forecasts = run["forecasts"]
        observed = [f["observed_count"] for f in forecasts]
        admitted = bool(forecasts) and all(f["label_status"] == "admitted" for f in forecasts)
        run["observed_total"] = sum(observed) if observed and all(n is not None for n in observed) else None
        run["actual_status"] = "admitted" if admitted else "provisional" if any(f["label_status"] == "provisional" for f in forecasts) else "unavailable"
        run["actual_metrics"] = metrics([f["y_true"] for f in forecasts], [f["y_pred"] for f in forecasts]) if admitted else metrics([], [])
    return runs


def get_calendar(db, now=None, business_timezone="America/New_York"):
    local_zone = ZoneInfo(business_timezone)
    today = (now or datetime.now(timezone.utc)).astimezone(local_zone).date()
    tomorrow = today + timedelta(days=1)
    rows = db.prediction_results.find(
        {"status": "completed", "purpose": "production"},
        {"_id": 0, "run_id": 1, "target_date": 1, "issued_at": 1},
    ).sort([("target_date", -1), ("issued_at", -1), ("_id", 1)])
    runs = []
    for row in rows:
        try:
            valid = date.fromisoformat(row["target_date"]).isoformat() == row["target_date"]
        except (KeyError, TypeError, ValueError):
            valid = False
        if valid and row.get("run_id") and row.get("issued_at"):
            runs.append(row)
    return {"today": today.isoformat(), "tomorrow": tomorrow.isoformat(), "timezone": business_timezone,
            "refresh_at": datetime.combine(tomorrow, datetime.min.time(), tzinfo=local_zone).isoformat(),
            "runs": runs}


def get_observation_schedule(now=None, business_timezone="America/New_York"):
    # The ingest job starts at 10:00 local time (ops/jobs/nyc311.groovy).
    # These are planned cycle starts, not job status or guaranteed publication times.
    local_now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(business_timezone))
    today_start = local_now.replace(hour=10, minute=0, second=0, microsecond=0)
    previous = today_start if local_now >= today_start else today_start - timedelta(days=1)
    return {"previous_cycle_at": previous.isoformat(),
            "next_cycle_at": (previous + timedelta(days=1)).isoformat(), "timezone": business_timezone}


def make_handler(store):
    assets = {"/": ("index.html", "text/html; charset=utf-8"),
              "/index.html": ("index.html", "text/html; charset=utf-8"),
              "/styles.css": ("styles.css", "text/css; charset=utf-8"),
              "/app.js": ("app.js", "text/javascript; charset=utf-8"),
              "/outlook.mjs": ("outlook.mjs", "text/javascript; charset=utf-8"),
              "/map-model.mjs": ("map-model.mjs", "text/javascript; charset=utf-8"),
              "/forecast-map.mjs": ("forecast-map.mjs", "text/javascript; charset=utf-8"),
              "/boroughs.mjs": ("boroughs.mjs", "text/javascript; charset=utf-8"),
              "/map.css": ("map.css", "text/css; charset=utf-8"),
              "/calendar.mjs": ("calendar.mjs", "text/javascript; charset=utf-8"),
              "/routes.mjs": ("routes.mjs", "text/javascript; charset=utf-8"),
              "/model-details.mjs": ("model-details.mjs", "text/javascript; charset=utf-8"),
              "/category-icons.mjs": ("category-icons.mjs", "text/javascript; charset=utf-8"),
              "/forecast-context.mjs": ("forecast-context.mjs", "text/javascript; charset=utf-8"),
              "/observation-status.mjs": ("observation-status.mjs", "text/javascript; charset=utf-8")}

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, body, content_type):
            content = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/health":
                    store.healthcheck()
                    self.respond(200, "ok", "text/plain")
                elif parsed.path in {"/tomorrow", "/history"} or re.fullmatch(r"/forecast/[0-9]{4}-[0-9]{2}-[0-9]{2}", parsed.path):
                    self.respond(200, (Path(__file__).parent / "index.html").read_text(encoding="utf-8"), "text/html; charset=utf-8")
                elif parsed.path in assets:
                    name, content_type = assets[parsed.path]
                    self.respond(200, (Path(__file__).parent / name).read_text(encoding="utf-8"), content_type)
                elif parsed.path == "/api/forecast-calendar":
                    result = get_calendar(store.db, business_timezone=store.config.business_timezone)
                    result["observation_schedule"] = get_observation_schedule(business_timezone=store.config.business_timezone)
                    self.respond(200, json.dumps(result, default=str), "application/json")
                elif parsed.path == "/api/forecast-accuracy":
                    params = parse_qs(parsed.query)
                    borough, category = params.get("borough", [""])[0], params.get("category", [""])[0]
                    if borough not in ["", *BOROUGHS] or category not in ["", *LEGACY_CATEGORIES, "HEAT/HOT WATER"]:
                        raise ValueError("Invalid accuracy scope")
                    keys = LEGACY_CATEGORIES + (["HEAT/HOT WATER"] if params.get("mapping") == ["heat"] else [])
                    today = datetime.now(ZoneInfo(store.config.business_timezone)).date().isoformat()
                    result = get_accuracy(store.db, today, borough, category, keys, store.config.business_timezone)
                    self.respond(200, json.dumps(result, default=str), "application/json")
                elif parsed.path == "/api/prediction-results":
                    params = parse_qs(parsed.query)
                    offset = int(params.get("offset", [0])[0])
                    limit = int(params.get("limit", [20])[0])
                    if not 0 <= offset <= 10000 or not 1 <= limit <= 100:
                        raise ValueError("Pagination out of range")
                    result = get_results(store.db, params.get("run_id", [None])[0], offset, limit)
                    self.respond(200, json.dumps(result, default=str), "application/json")
                else:
                    self.respond(404, "Not found", "text/plain")
            except ValueError:
                self.respond(400, "Invalid query", "text/plain")
            except Exception:
                self.respond(503, "Results unavailable", "text/plain")

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("--port", type=int, default=30130)
    parser.add_argument("--host", choices=["127.0.0.1", "0.0.0.0"], default="127.0.0.1")
    args = parser.parse_args(argv)
    store = MongoDBHandler(load_config(args.config))

    try:
        ThreadingHTTPServer((args.host, args.port), make_handler(store)).serve_forever()
    finally:
        store.close()


if __name__ == "__main__":
    main()
