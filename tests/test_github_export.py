import json

import pytest


def issue(number, created="2026-01-03T12:00:00Z"):
    return {"id": number, "created_at": created, "repository_url": "https://api.github.com/repos/a/b"}


def export(tmp_path, replies):
    from event_forecast.github_export import export_issues
    responses = iter(replies)
    return export_issues(["a/b"], "2026-01-01", "2026-01-31", tmp_path / "export",
                         request=lambda endpoint, params: next(responses))


def page(items, count=None, incomplete=False):
    return {"items": items, "total_count": len(items) if count is None else count, "incomplete_results": incomplete}


def test_export_writes_coverage_only_after_complete_pagination(tmp_path):
    result = export(tmp_path, [{"private": False}, page([issue(1), issue(2)]), page([], 2)])
    coverage = json.loads((tmp_path / "export" / "coverage.json").read_text())
    assert len(coverage["complete_dates"]) == 31
    assert coverage["holiday_calendar"] == "none"
    assert result["events"] == 2
    assert len(result["events_sha256"]) == 64
    assert result["partitions"][0]["unique_events"] == 2


@pytest.mark.parametrize("replies", [
    [{"private": True}],
    [{"private": False}, page([issue(1)], incomplete=True)],
    [{"private": False}, page([issue(1)], 2)],
    [{"private": False}, page([issue(1), issue(1)], 2)],
    [{"private": False}, page([issue(1)]), page([], 2)],
    [{"private": False}, page([dict(issue(1), pull_request={})])],
    [{"private": False}, page([issue(1, "2025-12-31T23:59:59Z")])],
])
def test_failed_export_cannot_admit_days(tmp_path, replies):
    with pytest.raises((ValueError, StopIteration)):
        export(tmp_path, replies)
    assert not (tmp_path / "export" / "coverage.json").exists()


def test_export_does_not_overwrite_existing_evidence(tmp_path):
    directory = tmp_path / "export"
    directory.mkdir()
    (directory / "keep").write_text("original")
    with pytest.raises(FileExistsError):
        export(tmp_path, [])
    assert (directory / "keep").read_text() == "original"


def test_split_search_rejects_disagreement_with_parent_count(tmp_path):
    with pytest.raises(ValueError):
        export(tmp_path, [{"private": False}, page([], 1001), page([], 0), page([], 0), page([], 0), page([], 0)])
    assert not (tmp_path / "export" / "coverage.json").exists()


def test_rate_limit_retry_waits_for_server_reset(monkeypatch):
    import requests
    from event_forecast import github_export
    limited = requests.Response()
    limited.status_code = 403
    limited.headers.update({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1055"})
    success = requests.Response()
    success.status_code = 200
    success._content = b'{"ok": true}'
    client = github_export.GitHubClient()
    client.interval = 0
    responses = iter([limited, success])
    delays = []
    monkeypatch.setattr(client.session, "get", lambda *a, **k: next(responses))
    monkeypatch.setattr(github_export.time, "time", lambda: 1000)
    monkeypatch.setattr(github_export.time, "sleep", delays.append)
    assert client("search/issues", {}) == {"ok": True}
    assert sum(delays) >= 55


def test_label_categories_use_declared_precedence_and_archive_extraction_labels(tmp_path):
    import csv
    from event_forecast.github_export import export_issues
    policy = {'categories': [{'name': 'bug', 'labels': ['bug']}, {'name': 'docs', 'labels': ['documentation']}], 'fallback': 'other'}
    items = [dict(issue(1), labels=[{'name': 'Documentation'}, {'name': 'BUG'}]), dict(issue(2), labels=[])]
    replies = iter([{'private': False}, page(items), page([], 2)])
    result = export_issues(['a/b'], '2026-01-01', '2026-01-31', tmp_path / 'categorized',
                           request=lambda *args: next(replies), category_policy=policy)
    rows = list(csv.DictReader((tmp_path / 'categorized/events.csv').open()))
    assert [row['category'] for row in rows] == ['bug', 'other']
    coverage = json.loads((tmp_path / 'categorized/coverage.json').read_text())
    assert coverage['groups'] == [['a/b', c] for c in ['bug', 'docs', 'other']]
    assert 'labels_sha256' in result and result['category_policy'] == policy
    assert len(list(csv.DictReader((tmp_path / 'categorized/labels.csv').open()))) == 2


def test_categorized_export_rejects_missing_label_snapshot(tmp_path):
    from event_forecast.github_export import export_issues
    policy = {'categories': [{'name': 'bug', 'labels': ['bug']}], 'fallback': 'other'}
    replies = iter([{'private': False}, page([issue(1)])])
    with pytest.raises(ValueError):
        export_issues(['a/b'], '2026-01-01', '2026-01-31', tmp_path / 'categorized',
                      request=lambda *args: next(replies), category_policy=policy)
    assert not (tmp_path / 'categorized/coverage.json').exists()
