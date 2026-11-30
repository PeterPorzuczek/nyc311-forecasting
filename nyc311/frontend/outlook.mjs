// Pure view-model helpers. Forecasts and observations remain immutable inputs.
export function historicalDates(calendar) {
  return [...new Set(calendar.runs.map(run => run.target_date).filter(date => date <= calendar.tomorrow))].sort().reverse();
}

export function selectPublication(calendar, mode, historyDate, runId = null) {
  const target = mode === 'tomorrow' ? calendar.tomorrow : historyDate;
  const versions = calendar.runs.filter(run => run.target_date === target);
  return (runId ? versions.find(run => run.run_id === runId) : versions[0]) || null;
}

export function previousPublication(calendar) {
  // The API lists the newest publication first within each date.
  return calendar.runs.filter(run => run.target_date < calendar.tomorrow)
    .reduce((latest, run) => !latest || run.target_date > latest.target_date ? run : latest, null);
}

export function scopeRows(run, borough = '') {
  return run.forecasts.filter(row => !borough || row.borough === borough);
}

export function aggregateRows(rows) {
  const observed = rows.length && rows.every(row => Number.isFinite(row.observed_count))
    ? rows.reduce((sum, row) => sum + row.observed_count, 0) : null;
  const admitted = observed !== null && rows.every(row => row.label_status === 'admitted');
  return {
    forecast: rows.reduce((sum, row) => sum + row.y_pred, 0),
    observed,
    status: admitted ? 'admitted' : rows.some(row => row.label_status === 'provisional') ? 'provisional' : 'unavailable',
  };
}

export function difference(forecast, observed) {
  if (!Number.isFinite(forecast) || !Number.isFinite(observed)) return null;
  const delta = forecast - observed;
  return { delta, percent: observed > 0 ? delta / observed * 100 : null };
}

export function matchingWeekdays(calendar, target) {
  const weekday = new Date(`${target}T12:00:00Z`).getUTCDay();
  const latest = new Map();
  for (const run of calendar.runs) {
    if (run.target_date < target && new Date(`${run.target_date}T12:00:00Z`).getUTCDay() === weekday
        && !latest.has(run.target_date)) latest.set(run.target_date, run);
  }
  return [...latest.values()].sort((a, b) => b.target_date.localeCompare(a.target_date));
}

function sameCoverage(currentRows, referenceRows) {
  const key = row => JSON.stringify([row.borough, row.complaint_type_group]);
  const expected = new Set(currentRows.map(key));
  const actual = new Set(referenceRows.map(key));
  return expected.size > 0 && expected.size === currentRows.length && actual.size === referenceRows.length
    && expected.size === actual.size && [...expected].every(value => actual.has(value));
}

export async function findComparisons(calendar, current, borough, loadRun, signal, category = '') {
  const result = [];
  let incomplete = false;
  const selectedRows = run => scopeRows(run, borough).filter(row => !category || row.complaint_type_group === category);
  const currentRows = selectedRows(current);
  for (const metadata of matchingWeekdays(calendar, current.target_date)) {
    signal?.throwIfAborted();
    let reference;
    try {
      reference = await loadRun(metadata.run_id, signal);
    } catch (error) {
      signal?.throwIfAborted();
      if (error.name === 'AbortError') throw error;
      incomplete = true;
      continue;
    }
    signal?.throwIfAborted();
    const rows = selectedRows(reference);
    const categoryKeys = run => JSON.stringify([...(run.category_keys || new Set(run.forecasts.map(r=>r.complaint_type_group)))].sort());
    const sameOther = category !== 'OTHER' || categoryKeys(current) === categoryKeys(reference);
    if (sameOther && reference.target_date === metadata.target_date && sameCoverage(currentRows, rows)
        && rows.every(row => row.label_status === 'admitted' && Number.isSafeInteger(row.observed_count)
          && row.observed_count >= 0)) result.push(reference);
    if (result.length === 4) break;
  }
  return { runs: result, incomplete };
}
