import test from 'node:test';
import assert from 'node:assert/strict';
import { aggregateRows, selectPublication, previousPublication, historicalDates, matchingWeekdays, findComparisons, difference } from '../nyc311/frontend/outlook.mjs';

const row = (category, forecast, observed, status = 'admitted', borough = 'QUEENS') =>
  ({ borough, complaint_type_group: category, y_pred: forecast, observed_count: observed, label_status: status });
const run = (date, rows, id = date) => ({ run_id: id, target_date: date, forecasts: rows });
const calendar = { today: '2026-11-29', tomorrow: '2026-11-30', runs: [
  { run_id: 'tomorrow-new', target_date: '2026-11-30' }, { run_id: 'tomorrow-old', target_date: '2026-11-30' },
  { run_id: 'today', target_date: '2026-11-29' }, { run_id: 'last-monday', target_date: '2026-11-23' },
  { run_id: 'last-monday-old', target_date: '2026-11-23' }, { run_id: 'old', target_date: '2026-11-16' },
] };

test('tomorrow is exact; a missing publication does not reuse today or a previous run', () => {
  assert.equal(selectPublication(calendar, 'tomorrow')?.run_id, 'tomorrow-new');
  assert.equal(selectPublication({ ...calendar, tomorrow: '2026-12-01' }, 'tomorrow'), null);
  assert.equal(selectPublication(calendar, 'tomorrow', null, 'last-monday'), null);
});

test('a separate previous publication selects the latest earlier date without changing the requested date', () => {
  assert.equal(previousPublication(calendar).run_id, 'today');
  assert.equal(previousPublication({...calendar,tomorrow:'2026-12-01'}).run_id, 'tomorrow-new');
  assert.equal(previousPublication({...calendar,runs:[]}), null);
  assert.equal(previousPublication({...calendar,runs:calendar.runs.slice(0,2)}), null);
  const unordered = {...calendar,runs:[calendar.runs[3],calendar.runs[2],calendar.runs[0]]};
  assert.equal(previousPublication(unordered).run_id, 'today');
  assert.equal(selectPublication(calendar, 'history', '2026-10-01'), null);
});

test('history includes published Tomorrow and keeps versions accessible without substituting missing runs', () => {
  assert.deepEqual(historicalDates(calendar), ['2026-11-30', '2026-11-29', '2026-11-23', '2026-11-16']);
  assert.deepEqual(historicalDates({...calendar,runs:[...calendar.runs,{target_date:'2026-12-01'}]}), historicalDates(calendar));
  assert.equal(selectPublication(calendar, 'history', '2026-11-23', 'last-monday-old').run_id, 'last-monday-old');
  assert.equal(selectPublication(calendar, 'history', '2026-10-01'), null);
  assert.equal(selectPublication(calendar, 'history', '2026-11-23', 'nonexistent'), null);
});

test('comparison candidates are matching weekdays, before the forecast, with one latest version per date', () => {
  assert.deepEqual(matchingWeekdays(calendar, '2026-11-30').map(r => r.run_id), ['last-monday', 'old']);
});

test('unavailable and partial observations never become zero or admitted totals', () => {
  assert.deepEqual(aggregateRows([row('A', 10, 0), row('B', 20, null, 'unavailable')]),
    { forecast: 30, observed: null, status: 'unavailable' });
  assert.deepEqual(aggregateRows([row('A', 10, 0), row('B', 20, 2, 'provisional')]),
    { forecast: 30, observed: 2, status: 'provisional' });
  assert.deepEqual(aggregateRows([]), { forecast: 0, observed: null, status: 'unavailable' });
});

test('zero is a real observation; a zero denominator does not create infinite percentage change', () => {
  assert.deepEqual(aggregateRows([row('A', 0, 0)]), { forecast: 0, observed: 0, status: 'admitted' });
  assert.deepEqual(difference(5, 0), { delta: 5, percent: null });
  assert.equal(difference(5, null), null);
  assert.equal(difference(null, 10), null);
  assert.equal(difference(NaN, 10), null);
  assert.deepEqual(difference(12, 10), { delta: 2, percent: 20 });
});

test('checked comparison skips recent provisional and incomplete groups, and uses selected borough coverage', async () => {
  const current = run('2026-11-30', [row('A', 10, null, 'unavailable'), row('B', 20, null, 'unavailable')]);
  const references = {
    '2026-11-23': run('2026-11-23', [row('A', 8, 7), row('B', 8, 2, 'provisional')]),
    '2026-11-16': run('2026-11-16', [row('A', 8, 7)]),
    '2026-11-09': run('2026-11-09', [row('A', 8, 7), row('B', 8, 12), row('A', 1, 1, 'provisional', 'BRONX')]),
  };
  const dates = { ...calendar, runs: Object.values(references) };
  const chosen = await findComparisons(dates, current, 'QUEENS', async id => references[id]);
  assert.deepEqual(chosen.runs.map(r => r.target_date), ['2026-11-09']);
  assert.equal(chosen.incomplete, false);
  assert.equal((await findComparisons(dates, current, '', async id => references[id])).runs.length, 0);
});

test('comparisons stop at four qualified dates, rather than averaging versions or accepting provisional counts', async () => {
  const dates = ['2026-11-23', '2026-11-16', '2026-11-09', '2026-11-02', '2026-10-26'];
  const references = dates.map(date => run(date, [row('A', 1, 1)]));
  const found = await findComparisons({ ...calendar, runs: references }, run('2026-11-30', [row('A', 4, null)]), '',
    async id => references.find(r => r.run_id === id));
  assert.deepEqual(found.runs.map(r => r.target_date), dates.slice(0, 4));
});

test('one unavailable publication preserves checked comparisons and continues through older dates', async () => {
  const dates = ['2026-11-23', '2026-11-16', '2026-11-09', '2026-11-02'];
  const references = dates.map(date => run(date, [row('A', 1, 1)]));
  const current = run('2026-11-30', [row('A', 10, null)]);
  for (const failedDate of [dates[0], dates[2]]) {
    const found = await findComparisons({ ...calendar, runs: references }, current, '', async id => {
      if (id === failedDate) throw new Error('offline');
      return references.find(r => r.run_id === id);
    });
    assert.deepEqual(found.runs.map(r => r.target_date), dates.filter(date => date !== failedDate));
    assert.equal(found.incomplete, true);
  }
});

test('all unavailable comparisons report incomplete history while cancellation still aborts', async () => {
  const current = run('2026-11-30', [row('A', 10, null)]);
  assert.deepEqual(await findComparisons(calendar, current, '', async () => { throw new Error('offline'); }), { runs: [], incomplete: true });
  const controller = new AbortController();controller.abort();
  await assert.rejects(findComparisons(calendar, current, '', async () => current, controller.signal), { name: 'AbortError' });
  const pending = new AbortController();
  await assert.rejects(findComparisons(calendar, current, '', async () => {
    pending.abort();throw new Error('offline');
  }, pending.signal), { name: 'AbortError' });
});

test('a category uses its latest checked weekday even when another category is still provisional', async () => {
  const current = run('2026-11-30', [row('A', 10, null), row('B', 20, null)]);
  const references = [run('2026-11-23', [row('A', 8, 7), row('B', 8, 2, 'provisional')]),
    run('2026-11-16', [row('A', 8, 5), row('B', 8, 6)])];
  const result = await findComparisons({ ...calendar, runs: references }, current, 'QUEENS',
    async id => references.find(r => r.run_id === id), undefined, 'A');
  assert.deepEqual(result.runs.map(r => r.target_date), ['2026-11-23', '2026-11-16']);
});

test('fractional or negative admitted counts cannot displace usable older weekday comparisons', async () => {
  const current = run('2026-11-30', [row('A', 10, null)]);
  for (const invalid of [1.5, -1]) {
    const references = [run('2026-11-23', [row('A', 8, invalid)]), run('2026-11-16', [row('A', 8, 5)])];
    const result = await findComparisons({ ...calendar, runs: references }, current, '', async id => references.find(r => r.run_id === id));
    assert.deepEqual(result.runs.map(r => r.target_date), ['2026-11-16']);
  }
});
