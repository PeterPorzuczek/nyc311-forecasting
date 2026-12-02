const count = value => Number.isSafeInteger(value) && value >= 0;
const number = value => value.toLocaleString('en-US');
const instant = value => typeof value === 'string'
  ? Date.parse(value.replace(' ', 'T').replace(/(\.\d{3})\d+/, '$1')) : NaN;
const timeLabel = (value, timezone) => Number.isFinite(value)
  ? `${new Intl.DateTimeFormat('en-US', {month:'short', day:'numeric', year:'numeric', hour:'numeric', minute:'2-digit', timeZone:timezone}).format(value)} (${timezone === 'America/New_York' ? 'New York time' : timezone})` : null;

function reason(code, quality) {
  switch (code) {
    case 'minimum_age_not_reached':
      return ['Source day too recent', 'This source day is too recent to pass the minimum age check.'];
    case 'awaiting_separated_reread':
      return ['Spaced reread needed', 'Another sufficiently spaced source reread is needed to confirm stability.'];
    case 'source_day_has_missing_hours': {
      const hours = count(quality.active_hours) ? ` The citywide source contains records in ${quality.active_hours} of 24 hours.` : '';
      const latest = count(quality.latest_hour) ? ` The latest covered hour starts at ${String(quality.latest_hour).padStart(2,'0')}:00 New York time.` : '';
      const empty = quality.observed_count === 0 ? ' An empty source result does not mean there were no requests.' : '';
      return ['Incomplete hourly coverage', `Source hourly coverage is incomplete.${hours}${latest}${empty}`];
    }
    case 'daily_count_still_changing': {
      const counts = count(quality.previous_observed_count) && count(quality.observed_count)
        ? ` The citywide count changed from ${number(quality.previous_observed_count)} to ${number(quality.observed_count)} since the previous qualified read.` : '';
      return ['Source count changed', `Source counts changed beyond the stability limit.${counts}`];
    }
    default:
      return ['Check details unavailable', 'A specific reason is not available in the saved check.'];
  }
}

function qualityReasons(quality) {
  if (quality?.status === 'admitted') return [];
  if (Array.isArray(quality?.components) && quality.components.length) return quality.components.flatMap(qualityReasons);
  const codes = Array.isArray(quality?.reasons) && quality.reasons.length ? quality.reasons : [null];
  return codes.map(code => reason(code, quality || {}));
}

export function observationStatus(rows, schedule) {
  const provisional = (rows || []).filter(row => row.label_status === 'provisional');
  if (!provisional.length) return null;
  const descriptions = provisional.flatMap(row => {
    const saved = qualityReasons(row.label_quality);
    return saved.length ? saved : [reason(null, {})];
  });
  const times = provisional.map(row => instant(row.source_observed_at));
  // Use the oldest saved check in a mixed selection, never hide stale rows behind a newer one.
  const oldest = times.every(Number.isFinite) ? Math.min(...times) : NaN;
  const timezone = schedule?.timezone || 'America/New_York';
  const previous = instant(schedule?.previous_cycle_at);
  return {
    shortReason: [...new Set(descriptions.map(item => item[0]))].join(' · '),
    reasons: [...new Set(descriptions.map(item => item[1]))],
    lastChecked: timeLabel(oldest, timezone),
    nextCheck: timeLabel(instant(schedule?.next_cycle_at), timezone),
    previousCheck: timeLabel(previous, timezone),
    pendingCycle: Number.isFinite(oldest) && Number.isFinite(previous) && oldest < previous,
  };
}
