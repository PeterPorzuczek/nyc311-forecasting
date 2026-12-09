import json
from unittest.mock import Mock

import requests

from nyc311 import cli
from nyc311.ingestion.nyc311_scraper import NYC311Scraper


def test_fetch_failure_records_identity_for_safe_resume(tmp_path, monkeypatch, config):
    session = Mock()
    session.get.side_effect = requests.Timeout()
    api = NYC311Scraper(config, session, Mock())
    monkeypatch.setattr(cli, 'load_config', lambda path: config)
    monkeypatch.setattr(cli, 'MongoDBHandler', lambda cfg: Mock())
    monkeypatch.setattr(cli, 'fetch_current', lambda *args, **kwargs: api.request({}))
    output = tmp_path / 'fetch.json'
    status = cli.refresh(['fetch', '--run-id', 'fixed-source', '--output', str(output)])
    assert status == 75
    failure = json.loads(output.read_text())
    assert failure['run_id'] == 'fixed-source'
    assert failure['stage'] == 'fetch'
    assert failure['status'] == 'failed' and failure['retryable'] is True
