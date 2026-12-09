import json
from unittest.mock import Mock

import pytest
import requests

from nyc311.ingestion.nyc311_scraper import APIError, NYC311Scraper


def response(payload, code=200, headers=None):
    r = requests.Response()
    r.status_code = code
    r._content = json.dumps(payload).encode()
    r.headers.update(headers or {})
    return r


def row(key="1", created="2026-11-01T01:00:00.000", **kwargs):
    return {"unique_key": key, "created_date": created, "borough": "QUEENS", "complaint_type": "Noise - Residential", **kwargs}


def test_keyset_ties_and_text_order(config):
    session = Mock()
    session.get.side_effect = [response([row("10"), row("2")]), response([row("3")])]
    api = NYC311Scraper(config, session)
    bounds = api.day_bounds("2026-11-01")
    first, cursor = api.page("created", *bounds)
    second, cursor = api.page("created", *bounds, cursor)
    assert [r["unique_key"] for r in first + second] == ["10", "2", "3"]
    query = session.get.call_args.kwargs["params"]
    assert "unique_key > '2'" in query["$where"]
    assert "2026-11-02T00:00:00" in query["$where"]


@pytest.mark.parametrize("payload", [{"error": "bad"}, None, [42]])
def test_objects_are_not_empty_pages(config, payload):
    session = Mock()
    session.get.return_value = response(payload)
    with pytest.raises(APIError):
        NYC311Scraper(config, session).request({})


def test_retry_429_5xx_timeout(config):
    session, sleep = Mock(), Mock()
    session.get.side_effect = [response({}, 429, {"Retry-After": "0"}), response({}, 503), requests.Timeout(), response([])]
    api = NYC311Scraper(config, session, sleep)
    assert api.request({}) == []
    assert api.retries == 3 and sleep.call_count == 3


def test_permanent_4xx_and_timeout_exhaustion(config):
    session = Mock()
    session.get.return_value = response({}, 403)
    with pytest.raises(APIError, match="permanent"):
        NYC311Scraper(config, session).request({})
    assert session.get.call_count == 1
    session.get.side_effect = requests.Timeout()
    with pytest.raises(APIError, match="exhausted"):
        NYC311Scraper(config, session, Mock()).request({})


def test_truncated_response_retries_same_page(config):
    session, sleep = Mock(), Mock()
    session.get.side_effect = [requests.exceptions.ChunkedEncodingError("Response ended prematurely"),
                               response([row("2")])]
    api = NYC311Scraper(config, session, sleep)
    rows, cursor = api.page("created", *api.day_bounds("2026-11-01"))
    assert rows == [row("2")] and cursor == [row()["created_date"], "2"]
    assert session.get.call_args_list[0] == session.get.call_args_list[1]
    assert api.retries == 1 and sleep.call_count == 1


def test_truncated_response_exhaustion_is_not_empty_day(config):
    session, sleep = Mock(), Mock()
    session.get.side_effect = requests.exceptions.ChunkedEncodingError("Response ended prematurely")
    api = NYC311Scraper(config, session, sleep)
    with pytest.raises(APIError, match="exhausted"):
        api.page("created", *api.day_bounds("2026-11-01"))
    assert session.get.call_count == config.retry_attempts
    assert sleep.call_count == config.retry_attempts - 1


@pytest.mark.parametrize('failure', [response({}, 503), requests.Timeout(), requests.exceptions.ChunkedEncodingError()])
def test_exhausted_transient_failure_has_restartable_exit_status(config, failure):
    session = Mock()
    if isinstance(failure, Exception):
        session.get.side_effect = failure
    else:
        session.get.return_value = failure
    with pytest.raises(APIError) as caught:
        NYC311Scraper(config, session, Mock()).request({})
    assert caught.value.code == 75


@pytest.mark.parametrize('status', [400, 403, 429])
def test_nonrestartable_http_failure_does_not_request_process_retry(config, status):
    session = Mock()
    session.get.return_value = response({}, status, {'Retry-After': '3600'})
    with pytest.raises(APIError) as caught:
        NYC311Scraper(config, session, Mock()).request({})
    assert caught.value.code == 3


def test_loop_and_out_of_range_rejected(config):
    session = Mock()
    api = NYC311Scraper(config, session)
    session.get.return_value = response([row("2")])
    with pytest.raises(APIError, match="advance"):
        api.page("created", *api.day_bounds("2026-11-01"), [row()["created_date"], "2"])
    session.get.return_value = response([row("2", "2026-11-02T00:00:00.000")])
    with pytest.raises(APIError, match="filter"):
        api.page("created", *api.day_bounds("2026-11-01"))


def test_update_time_type_and_cursor(config):
    session = Mock()
    session.get.return_value = response([{**row(), ":updated_at": "2026-11-01T03:00:00Z"}])
    api = NYC311Scraper(config, session)
    rows, cursor = api.page("updated", "2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z")
    assert cursor == ["2026-11-01T03:00:00Z", "1"]
    assert ":updated_at" in session.get.call_args.kwargs["params"]["$order"]
