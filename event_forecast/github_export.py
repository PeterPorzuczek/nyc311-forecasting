import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time

import requests

from event_forecast.panel import dates


class GitHubClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(Accept="application/vnd.github+json", **{"X-GitHub-Api-Version": "2022-11-28"})
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            self.session.headers["Authorization"] = "Bearer " + token
        self.previous_request = 0.0
        self.interval = 2.2 if token else 6.2

    def __call__(self, endpoint, params):
        for attempt in range(4):
            time.sleep(max(0, self.interval - (time.monotonic() - self.previous_request)))
            self.previous_request = time.monotonic()
            response = self.session.get("https://api.github.com/" + endpoint, params=params, timeout=(10, 60))
            if response.status_code in (429, 500, 502, 503, 504) or (
                response.status_code == 403 and (response.headers.get("X-RateLimit-Remaining") == "0"
                                                or "Retry-After" in response.headers)
            ):
                if attempt < 3:
                    delay = max(2 ** attempt, float(response.headers.get("Retry-After", 5)))
                    if response.headers.get("X-RateLimit-Remaining") == "0":
                        delay = max(delay, float(response.headers.get("X-RateLimit-Reset", 0)) - time.time() + 1)
                    if delay > 90:
                        raise RuntimeError("GitHub rate limit requires a later export attempt")
                    while delay > 0:
                        pause = min(delay, 30)
                        time.sleep(pause)
                        delay -= pause
                    continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("GitHub request failed")


def month_ranges(start, end):
    value, end = date.fromisoformat(start), date.fromisoformat(end)
    while value <= end:
        next_month = (value.replace(day=28) + timedelta(days=4)).replace(day=1)
        stop = min(next_month - timedelta(days=1), end)
        yield value.isoformat(), stop.isoformat()
        value = stop + timedelta(days=1)


def export_issues(repositories, start_date, end_date, output, request=None):
    calendar = list(dates(start_date, end_date))
    if not calendar or date.fromisoformat(end_date) >= datetime.now(timezone.utc).date():
        raise ValueError("Export requires an ordered, past UTC date range")
    if not repositories or len(set(repositories)) != len(repositories) or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name) for name in repositories
    ):
        raise ValueError("Use distinct owner/repository names")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    request = request or GitHubClient()
    started = datetime.now(timezone.utc).isoformat()
    events, partitions, identities = [], [], set()

    def partition(repository, start, end):
        query = f"repo:{repository} is:issue created:{start}..{end}"
        params = {"q": query, "sort": "created", "order": "asc", "per_page": 100, "page": 1}
        response = request("search/issues", params)
        total = response.get("total_count")
        if response.get("incomplete_results") is not False or type(total) is not int or total < 0:
            raise ValueError("Incomplete or invalid GitHub search result")
        if total > 1000:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
            if first == last:
                raise ValueError("One day exceeds the GitHub search limit")
            middle = first + (last - first) // 2
            child_count = partition(repository, start, middle.isoformat())
            child_count += partition(repository, (middle + timedelta(days=1)).isoformat(), end)
            if child_count != total:
                raise ValueError("Split search counts disagree with the original query")
            check = request("search/issues", {**params, "per_page": 1})
            if check.get("incomplete_results") is not False or check.get("total_count") != total:
                raise ValueError("Parent count changed after splitting the search")
            partitions.append({"repository": repository, "query": query, "api_total": total,
                               "unique_events": child_count, "split_check": True, "count_rechecked": True})
            return child_count
        found = []
        pages = max(1, (total + 99) // 100)
        for number in range(1, pages + 1):
            if number > 1:
                response = request("search/issues", {**params, "page": number})
            if response.get("incomplete_results") is not False or response.get("total_count") != total:
                raise ValueError("GitHub search changed or became incomplete during pagination")
            items = response.get("items", [])
            if len(items) != min(100, max(0, total - (number - 1) * 100)):
                raise ValueError("GitHub pagination did not return every expected issue")
            for item in items:
                created = item.get("created_at", "")
                if ("pull_request" in item or type(item.get("id")) is not int
                        or item.get("repository_url") != "https://api.github.com/repos/" + repository
                        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", created)
                        or not start <= created[:10] <= end):
                    raise ValueError("Unexpected identity, repository or date in GitHub export")
                key = str(item["id"])
                if key in identities:
                    raise ValueError("Duplicate issue across export pages")
                identities.add(key)
                found.append({"event_id": key, "created_at": created, "area": repository, "category": "issue"})
        check = request("search/issues", {**params, "per_page": 1, "page": 1})
        if check.get("incomplete_results") is not False or check.get("total_count") != total:
            raise ValueError("GitHub count changed after pagination")
        events.extend(found)
        partitions.append({"repository": repository, "query": query, "api_total": total,
                           "unique_events": len(found), "pages": pages, "count_rechecked": True})
        print(json.dumps({"repository": repository, "start": start, "end": end, "events": len(found)}), flush=True)
        return len(found)

    for repository in repositories:
        if request("repos/" + repository, {}).get("private") is not False:
            raise ValueError("Only public repositories may be exported")
        for start, end in month_ranges(start_date, end_date):
            partition(repository, start, end)
    events.sort(key=lambda row: (row["created_at"], row["area"], row["event_id"]))
    events_path = output / "events.csv"
    with events_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["event_id", "created_at", "area", "category"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(events)
    coverage = {"data_kind": "real_github_issues", "timezone": "UTC", "holiday_calendar": "none",
                "start_date": start_date, "end_date": end_date, "areas": repositories,
                "categories": ["issue"], "groups": [[name, "issue"] for name in repositories],
                "complete_dates": calendar,
                "completeness_scope": "All public issues returned by the checked search queries at extraction time",
                "experiment": {"folds": 2, "fold_days": 14, "holdout_days": 14,
                               "catboost_iterations": 100, "catboost_depth": 4, "catboost_loss": "MAE",
                               "catboost_feature_set": "seasonal", "catboost_offset": True,
                               "feature_schema_version": "nyc311-features-v3"}}
    coverage_path = output / "coverage.json"
    coverage_bytes = (json.dumps(coverage, indent=2) + "\n").encode()
    manifest = {"schema_version": "github-event-export-v1", "started_at": started,
                "finished_at": datetime.now(timezone.utc).isoformat(), "events": len(events),
                "endpoint": "https://api.github.com/search/issues", "api_version": "2022-11-28",
                "partitions": partitions, "events_sha256": hashlib.sha256(events_path.read_bytes()).hexdigest(),
                "coverage_sha256": hashlib.sha256(coverage_bytes).hexdigest(),
                "limitations": ["Search visibility at extraction is not a historical source snapshot",
                                "Deleted, transferred or unindexed issues can change a future export",
                                "Equal counts do not prove an immutable source",
                                "No issue titles, bodies, authors or comments are retained"]}
    (output / "fetch_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    coverage_path.write_bytes(coverage_bytes)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export public GitHub issue creation events with explicit coverage")
    parser.add_argument("--repository", action="append", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = export_issues(args.repository, args.start, args.end, args.output)
    print(json.dumps({"events": report["events"], "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
