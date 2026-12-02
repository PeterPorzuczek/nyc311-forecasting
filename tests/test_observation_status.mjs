import test from 'node:test';
import assert from 'node:assert/strict';
import { observationStatus } from '../nyc311/frontend/observation-status.mjs';

const schedule = { previous_cycle_at:'2026-12-02T10:00:00-05:00', next_cycle_at:'2026-12-03T10:00:00-05:00', timezone:'America/New_York' };
const row = (quality, at='2026-12-02 15:04:20.051000+00:00') => ({label_status:'provisional', observed_count:48, source_observed_at:at, label_quality:quality});

test('citywide revisions remain citywide when viewing one category and duplicate reasons are collapsed', () => {
  const entry = row({reasons:['daily_count_still_changing'], observed_count:9411, previous_observed_count:679});
  const result = observationStatus([entry, entry], schedule);
  assert.equal(result.reasons.length,1);
  assert.match(result.reasons[0],/citywide.*679.*9,411/i);
  assert.match(result.shortReason,/changed/i);
  assert.match(result.lastChecked,/Dec 2, 2026.*10:04.*New York/);
  assert.match(result.nextCheck,/Dec 3, 2026.*10:00.*New York/);
  assert.equal(result.pendingCycle,false);
});

test('all blocking checks are shown together and empty source data is not described as zero demand', () => {
  const result = observationStatus([row({reasons:['minimum_age_not_reached','awaiting_separated_reread','source_day_has_missing_hours'],active_hours:0, latest_hour:null, observed_count:0})],schedule);
  assert.equal(result.reasons.length,3);
  assert.match(result.reasons.join(' '),/too recent.*spaced.*0 of 24/i);
  assert.match(result.reasons.join(' '),/does not mean.*no requests/i);
});

test('a late source day explains missing evening coverage even with many active hours', () => {
  const result = observationStatus([row({reasons:['source_day_has_missing_hours'],active_hours:22,latest_hour:21})],schedule);
  assert.match(result.reasons[0],/22 of 24.*21:00/);
});

test('an outstanding scheduled cycle does not claim that a job is running or that acceptance is guaranteed', () => {
  const result = observationStatus([row({reasons:['awaiting_separated_reread']},'2026-12-01T15:04:00Z')],schedule);
  assert.equal(result.pendingCycle,true);
  assert.match(result.previousCheck,/Dec 2, 2026.*10:00/);
  assert.match(result.nextCheck,/Dec 3, 2026/);
  assert.equal(observationStatus([{label_status:'admitted'}],schedule),null);
  assert.equal(observationStatus([{label_status:'unavailable'}],schedule),null);
});

test('legacy and unknown reasons and missing timestamps stay explicit without invented evidence', () => {
  const result = observationStatus([row(null,null),row({reasons:['new_policy_check']},'bad date')],null);
  assert.match(result.reasons.join(' '),/reason.*not.*available/i);
  assert.equal(result.lastChecked,null);
  assert.equal(result.nextCheck,null);
  assert.equal(result.pendingCycle,false);
});

test('legacy Other reads saved component checks after heat category reaggregation', () => {
  const quality = {status:'provisional', reasons:['daily_count_still_changing'], observed_count:9411, previous_observed_count:679};
  const combined = row({category_reaggregation:['HEAT/HOT WATER','OTHER'],components:[quality,quality]});
  const result = observationStatus([combined],schedule);
  assert.equal(result.reasons.length,1);
  assert.match(result.reasons[0],/citywide.*679.*9,411/);
  assert.doesNotMatch(result.shortReason,/unavailable/);
  combined.label_quality.components[1] = {status:'admitted',reasons:[]};
  assert.equal(observationStatus([combined],schedule).reasons.length,1);
});
