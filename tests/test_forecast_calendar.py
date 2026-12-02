from datetime import datetime, timedelta, timezone
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
import json

import pytest

from nyc311.frontend import app


def publication(run_id, target, issued, **extra):
    return {'_id': run_id, 'run_id': run_id, 'status': 'completed', 'purpose': 'production',
            'target_date': target, 'issued_at': issued, **extra}


@pytest.mark.integration
@pytest.mark.parametrize('instant,today,tomorrow,refresh_at', [
    ('2026-11-30T04:59:59+00:00', '2026-11-29', '2026-11-30', '2026-11-30T00:00:00-05:00'),
    ('2026-11-30T05:00:00+00:00', '2026-11-30', '2026-12-01', '2026-12-01T00:00:00-05:00'),
    ('2026-07-01T03:59:59+00:00', '2026-06-30', '2026-07-01', '2026-07-01T00:00:00-04:00'),
    ('2026-07-01T04:00:00+00:00', '2026-07-01', '2026-07-02', '2026-07-02T00:00:00-04:00'),
    ('2026-03-08T05:00:00+00:00', '2026-03-08', '2026-03-09', '2026-03-09T00:00:00-04:00'),
    ('2026-11-01T04:00:00+00:00', '2026-11-01', '2026-11-02', '2026-11-02T00:00:00-05:00'),
])
def test_calendar_uses_new_york_calendar_day_even_when_empty(mongo, instant, today, tomorrow, refresh_at):
    result = app.get_calendar(mongo.db, now=datetime.fromisoformat(instant))
    assert result == {'today': today, 'tomorrow': tomorrow, 'timezone': 'America/New_York',
                      'refresh_at': refresh_at, 'runs': []}


@pytest.mark.integration
def test_calendar_preserves_all_dates_and_versions_without_heavy_payloads(mongo):
    now = datetime(2026, 11, 29, 16, tzinfo=timezone.utc)
    documents = [publication(f'run-{i:03}', (now.date() - timedelta(days=i)).isoformat(), now - timedelta(days=i),
                             manifest_values={'heavy': 'unused'}, parameters={'secret': 'unused'}) for i in range(125)]
    documents += [publication('new-version', '2026-11-29', now + timedelta(seconds=1)),
                  publication('excluded-test', '2026-11-30', now, purpose='backtest'),
                  publication('excluded-running', '2026-11-30', now, status='running')]
    mongo.db.prediction_results.insert_many(documents)
    result = app.get_calendar(mongo.db, now=now)
    assert len(result['runs']) == 126
    assert [r['run_id'] for r in result['runs'][:2]] == ['new-version', 'run-000']
    assert result['runs'][-1]['run_id'] == 'run-124'
    assert all(set(row) == {'run_id', 'target_date', 'issued_at'} for row in result['runs'])
    assert result['tomorrow'] == '2026-11-30'  # Missing tomorrow is not silently substituted.


@pytest.mark.integration
def test_outlook_http_preserves_existing_contract_and_explicit_asset_allowlist(mongo):
    now = datetime.now(timezone.utc)
    mongo.db.prediction_results.insert_one(publication('visible', now.date().isoformat(), now))
    server = ThreadingHTTPServer(('127.0.0.1', 0), app.make_handler(mongo))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        for path, mime in [('/', 'text/html'), ('/tomorrow', 'text/html'), ('/history', 'text/html'),
                           ('/forecast/2026-11-30?borough=BRONX', 'text/html'),
                           ('/styles.css', 'text/css'), ('/app.js', 'text/javascript'),
                           ('/outlook.mjs', 'text/javascript'), ('/map-model.mjs', 'text/javascript'),
                           ('/forecast-map.mjs', 'text/javascript'), ('/boroughs.mjs', 'text/javascript'),
                           ('/map.css', 'text/css'), ('/calendar.mjs', 'text/javascript'), ('/routes.mjs', 'text/javascript'),
                           ('/model-details.mjs', 'text/javascript'), ('/category-icons.mjs', 'text/javascript'),
                           ('/observation-status.mjs', 'text/javascript')]:
            with urlopen(base + path) as response:
                assert response.status == 200
                assert mime in response.headers['Content-Type']
                assert response.headers['Cache-Control'] == 'no-store'
                assert response.read()
        with urlopen(base + '/api/forecast-calendar') as response:
            calendar = json.load(response)
            assert calendar['runs'][0]['run_id'] == 'visible'
            assert datetime.fromisoformat(calendar['observation_schedule']['next_cycle_at']) > now
        with urlopen(base + '/api/prediction-results?run_id=visible') as response:
            assert json.load(response)[0]['run_id'] == 'visible'
        with urlopen(base + '/health') as response:
            assert response.read() == b'ok'
        for path, code in [('/../.env', 404), ('/unknown', 404), ('/forecast/2026-11-30/extra', 404),
                           ('/forecast/../../.env', 404), ('/api/prediction-results?limit=101', 400)]:
            with pytest.raises(HTTPError) as error:
                urlopen(base + path)
            assert error.value.code == code
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
