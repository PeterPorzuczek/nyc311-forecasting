import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from load.mongo_client import MongoDBHandler
from analytics.diagnostics import metrics
from pipeline.common import load_config


def get_results(db, run_id=None, offset=0, limit=20):
    query = {"status": "completed"}
    if run_id:
        query["_id"] = run_id
    runs = list(db.prediction_results.find(query, {"manifest_values": 0, "parameters": 0}).sort(
        [("issued_at", -1), ("_id", 1)]).skip(offset).limit(limit))
    for run in runs:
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("--port", type=int, default=30130)
    parser.add_argument("--host", choices=["127.0.0.1", "0.0.0.0"], default="127.0.0.1")
    args = parser.parse_args()
    store = MongoDBHandler(load_config(args.config))

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, body, content_type):
            content = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/health":
                    store.healthcheck()
                    self.respond(200, "ok", "text/plain")
                elif parsed.path in ("/", "/index.html"):
                    self.respond(200, (Path(__file__).parent / "index.html").read_text(encoding="utf-8"), "text/html; charset=utf-8")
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

    try:
        ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
    finally:
        store.close()


if __name__ == "__main__":
    main()
