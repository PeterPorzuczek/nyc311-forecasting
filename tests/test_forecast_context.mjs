import test from 'node:test';
import assert from 'node:assert/strict';
import { forecastHeading, errorBand, checkedError } from '../nyc311/frontend/forecast-context.mjs';
import { categoriesForRun, measure } from '../nyc311/frontend/map-model.mjs';
import { createRequire } from 'node:module';
const runs = createRequire(import.meta.url)('./outlook_browser_fixture.cjs');

test('fallback uses New York calendar and distinguishes today from an older date', () => {
  const calendar = { today:'2026-11-30', tomorrow:'2026-12-01' };
  assert.equal(forecastHeading('2026-11-30',calendar),'Today’s forecast');
  assert.equal(forecastHeading('2026-12-01',calendar),'Forecast for tomorrow');
  assert.equal(forecastHeading('2026-11-29',calendar),'Previous forecast');
});
test('range requires scoped historical evidence and never derives from WAPE', () => {
  const run = {...runs[0], model_audit:{error_range:{method:'holdout_absolute_error_p80',days:28,through:'2026-11-20',
    horizon_days:3,scopes:[{borough:'',category:'',radius:100}]}}};
  assert.equal(errorBand(run).lower, run.forecast_total-100);
  assert.equal(errorBand(run,'QUEENS'),null);
  assert.equal(errorBand({...run,model_audit:{}}),null);
  run.model_audit.error_range.through='2026-12-01';
  assert.equal(errorBand(run),null);
});
test('heating is versioned without making legacy forecasts incomplete', () => {
  const old = runs[0];
  assert.equal(categoriesForRun(old).length,6);
  assert.equal(measure(old),old.forecast_total);
  assert.equal(measure(old,'','HEAT/HOT WATER'),null);
  const current = {...old,category_keys:[...categoriesForRun(old).map(c=>c.key),'HEAT/HOT WATER'],
    forecasts:[...old.forecasts,...['BRONX','BROOKLYN','MANHATTAN','QUEENS','STATEN ISLAND','UNKNOWN'].map(borough=>({borough,complaint_type_group:'HEAT/HOT WATER',y_pred:10}))]};
  assert.equal(measure(current),old.forecast_total+60);
  assert.equal(measure(current,'','HEAT/HOT WATER'),60);
  current.forecasts.pop();assert.equal(measure(current),null);
});
test('selected error distinguishes net total error and sum of absolute group errors',()=>{
  const run=structuredClone(runs.find(r=>r.target_date==='2026-11-26'));
  const result=checkedError(run);
  assert.equal(result.forecast,run.forecast_total);
  assert.ok(result.wape>=Math.abs(result.fraction));
  run.forecasts[0].label_status='provisional';assert.equal(checkedError(run),null);
});
