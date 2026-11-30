import test from 'node:test';
import assert from 'node:assert/strict';
import { measure, completeRows } from '../nyc311/frontend/map-model.mjs';

const boroughs = ['BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND', 'UNKNOWN'];
const categories = ['OTHER', 'Illegal Parking', 'Blocked Driveway', 'Noise - Residential', 'Noise - Street/Sidewalk', 'Noise - Commercial'];
const fixture = () => ({ forecasts: boroughs.flatMap(borough => categories.map(complaint_type_group => ({
  borough, complaint_type_group, y_pred: borough === 'BRONX' && complaint_type_group === 'Illegal Parking' ? 10 : 1,
  observed_count: 2, label_status: 'admitted',
}))) });

test('geographic totals scope category and borough independently and include UNKNOWN in NYC', () => {
  const run = fixture();
  assert.equal(measure(run), 45);
  assert.equal(measure(run, 'BRONX'), 15);
  assert.equal(measure(run, '', 'Illegal Parking'), 15);
  assert.equal(measure(run, 'BRONX', 'Illegal Parking'), 10);
  assert.equal(measure(run, 'UNKNOWN'), 6);
});

test('missing and duplicated groups do not become complete city or borough totals', () => {
  const run = fixture();run.forecasts.pop();
  assert.equal(measure(run), null);
  assert.equal(measure(run, 'UNKNOWN'), null);
  assert.equal(measure(run, 'BRONX'), 15);
  assert.equal(measure(run, '', 'Illegal Parking'), 15);
  run.forecasts.push({ ...run.forecasts[0] });
  assert.equal(measure(run), null);
  assert.equal(measure(run, 'BRONX'), null);
});

test('real zero remains zero but invalid counts and unknown selection remain unavailable', () => {
  const run = fixture();run.forecasts.forEach(r => r.y_pred = 0);
  assert.equal(measure(run), 0);
  assert.equal(measure(run, 'BRONX', 'Illegal Parking'), 0);
  for (const value of [null, undefined, -1, 1.5, '1', NaN]) {
    run.forecasts[0].y_pred = value;assert.equal(measure(run), null);
  }
  assert.equal(measure(run, 'NOT A BOROUGH'), null);
  assert.equal(measure(run, '', 'NOT A CATEGORY'), null);
  assert.equal(measure({ forecasts: [] }), null);
});

test('weekday comparison only sums complete admitted observations for the selected scope', () => {
  const run = fixture();
  assert.equal(measure(run, '', '', 'observed_count'), 72);
  assert.equal(measure(run, 'BRONX', 'Illegal Parking', 'observed_count'), 2);
  run.forecasts[0].label_status = 'provisional';
  assert.equal(measure(run, 'BRONX', '', 'observed_count'), null);
  assert.equal(measure(run, 'BRONX', 'Illegal Parking', 'observed_count'), 2);
  assert.equal(measure(run, '', '', 'observed_count'), null);
});

test('full results always contains 36 unique groups with unavailable invalid or duplicated values', () => {
  const run = fixture();run.forecasts.pop();run.forecasts[0].y_pred = 1.5;
  run.forecasts.push({ ...run.forecasts[1] });
  const rows = completeRows(run);
  assert.equal(rows.length, 36);
  assert.equal(new Set(rows.map(r => JSON.stringify([r.borough, r.complaint_type_group]))).size, 36);
  assert.equal(rows.find(r => r.borough === 'UNKNOWN' && r.complaint_type_group === 'Noise - Commercial').y_pred, null);
  assert.equal(rows.find(r => r.borough === 'BRONX' && r.complaint_type_group === 'OTHER').y_pred, null);
  assert.equal(rows.find(r => r.borough === 'BRONX' && r.complaint_type_group === 'Illegal Parking').y_pred, null);
  assert.equal(rows.find(r => r.borough === 'QUEENS' && r.complaint_type_group === 'OTHER').observed_count, 2);
  const zero = fixture();zero.forecasts[0].y_pred = 0;zero.forecasts[0].observed_count = 0;zero.forecasts[0].label_status = 'provisional';
  assert.deepEqual(completeRows(zero).find(r => r.borough === 'BRONX' && r.complaint_type_group === 'OTHER'),
    { borough: 'BRONX', complaint_type_group: 'OTHER', y_pred: 0, observed_count: 0, label_status: 'provisional' });
});
