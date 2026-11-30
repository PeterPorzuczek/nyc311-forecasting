import { measure, completeRows } from './map-model.mjs';

export function forecastHeading(target, calendar) {
  return target === calendar.tomorrow ? 'Forecast for tomorrow'
    : target === calendar.today ? 'Today’s forecast' : 'Previous forecast';
}

export function errorBand(run, borough = '', category = '') {
  const evidence = run?.model_audit?.error_range;
  const total = measure(run, borough, category);
  const publishedDay = String(run?.issued_at || '').slice(0,10);
  if (total == null || evidence?.method !== 'holdout_absolute_error_p80' || evidence.days < 20
      || !/^\d{4}-\d{2}-\d{2}$/.test(evidence.through) || evidence.through >= publishedDay
      || evidence.through > run.data_through_date || !Array.isArray(evidence.scopes)) return null;
  const matches = evidence.scopes.filter(s => s.borough === borough && s.category === category);
  if (matches.length !== 1 || !Number.isSafeInteger(matches[0].radius) || matches[0].radius < 0) return null;
  return {lower:Math.max(0,total-matches[0].radius),upper:total+matches[0].radius,days:evidence.days,
    from:evidence.from,through:evidence.through,horizon:evidence.horizon_days};
}

export function checkedError(run, borough = '', category = '') {
  const forecast=measure(run,borough,category), observed=measure(run,borough,category,'observed_count');
  if (forecast == null || observed == null) return null;
  const rows=completeRows(run).filter(r=>(!borough||r.borough===borough)&&(!category||r.complaint_type_group===category));
  const absolute=rows.reduce((sum,r)=>sum+Math.abs(r.y_pred-r.observed_count),0);
  return {forecast,observed,delta:forecast-observed,fraction:observed?(forecast-observed)/observed:null,
    wape:observed?absolute/observed:null,mae:absolute/rows.length};
}
