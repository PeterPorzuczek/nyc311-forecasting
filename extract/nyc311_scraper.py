"""Socrata adapter with a persistent Session and bounded HTTP retries."""
from __future__ import annotations

import os
import random
import time
from datetime import timedelta
from email.utils import parsedate_to_datetime

import requests

from pipeline.common import ConfigError, PipelineError, day, instant, log, utcnow


class APIError(PipelineError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


class NYC311Scraper:
    def __init__(self, config, session=None, sleeper=time.sleep):
        self.config = config
        self.session = session or requests.Session()
        self.session.headers.update({"Accept": "application/json", "User-Agent": "nyc311-forecast/1"})
        if os.getenv("SOCRATA_APP_TOKEN"):
            self.session.headers["X-App-Token"] = os.environ["SOCRATA_APP_TOKEN"]
        self.sleep = sleeper
        self.retries = 0
        self.requests = 0

    def request(self, params):
        for attempt in range(self.config.retry_attempts):
            response = None
            try:
                self.requests += 1
                response = self.session.get(self.config.endpoint, params=params,
                                            timeout=(self.config.connect_timeout_seconds, self.config.read_timeout_seconds))
                status = response.status_code
                if status == 429 or 500 <= status <= 599:
                    raise requests.HTTPError(response=response)
                if status >= 400:
                    raise APIError(f"Socrata permanent HTTP {status}", status)
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise APIError("Invalid JSON response") from exc
                if not isinstance(payload, list) or any(not isinstance(x, dict) for x in payload):
                    raise APIError("Expected array of records, received error/object")
                return payload
            except (requests.Timeout, requests.ConnectionError, requests.HTTPError,
                    requests.exceptions.ChunkedEncodingError) as exc:
                if attempt + 1 == self.config.retry_attempts:
                    raise APIError("Socrata transport/retry budget exhausted (HTTP " + str(getattr(response, "status_code", None)) + ")", getattr(response, "status_code", None)) from exc
                delay = min(self.config.retry_base_seconds * 2 ** attempt + random.random(), self.config.retry_max_seconds)
                retry_after = response.headers.get("Retry-After") if response is not None else None
                if retry_after:
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        delay = max(0, (parsedate_to_datetime(retry_after) - utcnow()).total_seconds())
                    if delay > self.config.retry_max_seconds:
                        raise APIError("Retry-After exceeds configured wait budget; retry later", 429)
                log("api_retry", stage="ingestion", http_status=getattr(response, "status_code", None),
                    error_type=type(exc).__name__, attempt=attempt+1, wait_seconds=round(delay, 2))
                self.retries += 1
                self.sleep(max(0, delay))
        raise APIError("Unreachable retry state")

    def probe_updates(self):
        try:
            rows = self.request({"$select": "unique_key,:updated_at", "$where": ":updated_at >= '2020-01-01T00:00:00Z'",
                                 "$order": ":updated_at,unique_key", "$limit": 2})
        except APIError as exc:
            if exc.status in (400, 404):
                return {"supported": False, "reason": "system field not supported", "checked_at": utcnow()}
            raise
        if not rows or any(not x.get(":updated_at") or not isinstance(x.get("unique_key"), str) for x in rows):
            return {"supported": False, "reason": "probe lacked typed keys", "checked_at": utcnow()}
        pairs = [(instant(x[":updated_at"]), x["unique_key"]) for x in rows]
        if pairs != sorted(pairs):
            raise APIError("Unstable updated_at ordering")
        return {"supported": True, "checked_at": utcnow(), "rows": len(rows)}

    def page(self, stream, lower, upper, cursor=None, include_system=True):
        field = "created_date" if stream == "created" else ":updated_at"
        where = f"{field} >= {quote(lower)} AND {field} < {quote(upper)}"
        if cursor:
            t, key = cursor
            where += f" AND ({field} > {quote(t)} OR ({field} = {quote(t)} AND unique_key > {quote(key)}))"
        rows = self.request({"$select": "*, :updated_at" if include_system else "*", "$where": where,
                             "$order": f"{field},unique_key", "$limit": self.config.page_size})
        previous = self._pair(stream, cursor) if cursor else None
        for row in rows:
            if not isinstance(row.get("unique_key"), str) or not row.get(field):
                # Carry the malformed row for quarantine; never certify the day.
                error = APIError("Unpageable source record: missing identity/timestamp")
                error.bad_record = row
                raise error
            pair = self._pair(stream, (row[field], row["unique_key"]))
            low = instant(lower) if stream == "updated" else lower
            high = instant(upper) if stream == "updated" else upper
            if not low <= pair[0] < high:
                raise APIError("Server filter mismatch")
            if previous is not None and pair <= previous:
                raise APIError("Pagination did not advance (timestamp/text key)")
            previous = pair
        end_cursor = [rows[-1][field], rows[-1]["unique_key"]] if rows else cursor
        return rows, end_cursor

    @staticmethod
    def _pair(stream, cursor):
        return (instant(cursor[0]) if stream == "updated" else cursor[0], cursor[1])

    def day_bounds(self, value):
        value = day(value)
        if value < day(self.config.source_start_date):
            raise ConfigError("erm2-nwe9 supports 2020 onward; configure and verify an archive for older dates")
        return value.isoformat() + "T00:00:00", (value + timedelta(days=1)).isoformat() + "T00:00:00"

    def by_keys(self, keys, include_system=True):
        if not keys:
            return []
        rows = self.request({"$select": "*, :updated_at" if include_system else "*",
                             "$where": "unique_key in (" + ",".join(quote(x) for x in keys) + ")",
                             "$limit": len(keys), "$order": "unique_key"})
        if any(row.get("unique_key") not in keys for row in rows):
            raise APIError("Key lookup returned an unexpected key")
        return rows
