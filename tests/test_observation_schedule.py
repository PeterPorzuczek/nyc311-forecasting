from datetime import datetime

import pytest

from nyc311.frontend.app import get_observation_schedule


@pytest.mark.parametrize('instant,previous,next_check', [
    ('2026-12-02T14:59:59+00:00', '2026-12-01T10:00:00-05:00', '2026-12-02T10:00:00-05:00'),
    ('2026-12-02T15:00:00+00:00', '2026-12-02T10:00:00-05:00', '2026-12-03T10:00:00-05:00'),
    ('2026-03-07T16:00:00+00:00', '2026-03-07T10:00:00-05:00', '2026-03-08T10:00:00-04:00'),
    ('2026-10-31T15:00:00+00:00', '2026-10-31T10:00:00-04:00', '2026-11-01T10:00:00-05:00'),
])
def test_recheck_schedule_follows_new_york_clock_including_dst(instant, previous, next_check):
    result = get_observation_schedule(now=datetime.fromisoformat(instant))
    assert result['previous_cycle_at'] == previous
    assert result['next_cycle_at'] == next_check
    assert result['timezone'] == 'America/New_York'
