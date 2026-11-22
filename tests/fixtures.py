"""Deterministic fixture source; only the smoke server handles actual HTTP."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from pipeline.common import instant


class FixtureAPI:
    def __init__(self, rows, page_size=2, updates=False):
        self.rows, self.page_size, self.updates = rows, page_size, updates
        self.retries = 0
        self.failure = None

    def probe_updates(self):
        return {"supported": self.updates, "reason": "fixture"}

    def day_bounds(self, value):
        from datetime import timedelta
        from pipeline.common import day
        return value + "T00:00:00", (day(value) + timedelta(days=1)).isoformat() + "T00:00:00"

    def page(self, stream, lower, upper, cursor=None, include_system=True):
        if self.failure:
            failure, self.failure = self.failure, None
            raise failure
        field = "created_date" if stream == "created" else ":updated_at"
        convert = instant if stream == "updated" else lambda x: x
        rows = [r for r in self.rows if field in r and convert(lower) <= convert(r[field]) < convert(upper)]
        rows.sort(key=lambda r: (convert(r[field]), r["unique_key"]))
        if cursor:
            rows = [r for r in rows if (convert(r[field]), r["unique_key"]) > (convert(cursor[0]), cursor[1])]
        rows = rows[:self.page_size]
        return rows, [rows[-1][field], rows[-1]["unique_key"]] if rows else cursor

    def by_keys(self, keys, include_system=True):
        return [r for r in self.rows if r["unique_key"] in keys]


class FixtureServer:
    def __init__(self, rows):
        fixture = self
        self.rows = rows

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                params = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                where = params.get("$where", "")
                stream = "updated" if params.get("$order", "").startswith(":updated_at") else "created"
                field = ":updated_at" if stream == "updated" else "created_date"
                bounds = re.findall(re.escape(field) + r"\s*(?:>=|<)\s*'([^']+)'", where)
                api = FixtureAPI(fixture.rows, int(params.get("$limit", 5000)), True)
                cursor_match = re.search(re.escape(field) + r" = '([^']+)' AND unique_key > '([^']+)'", where)
                cursor = list(cursor_match.groups()) if cursor_match else None
                if len(bounds) == 2:
                    rows, _ = api.page(stream, *bounds, cursor)
                elif "unique_key in" in where:
                    rows = api.by_keys(re.findall(r"'([^']+)'", where))
                else:
                    rows = sorted(fixture.rows, key=lambda r: (r.get(":updated_at", ""), r["unique_key"]))[:2]
                encoded = json.dumps(rows).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/resource/fixture.json"

    def __enter__(self):
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
