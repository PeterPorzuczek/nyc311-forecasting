// Synthetic aggregate counts only; no production database or network needed.
const boroughs = ['BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND', 'UNKNOWN'];
const categories = ['Blocked Driveway', 'Illegal Parking', 'Noise - Commercial', 'Noise - Residential', 'Noise - Street/Sidewalk', 'OTHER'];
function publication(day, version = 0) {
 const status = day <= 26 ? 'admitted' : day <= 28 ? 'provisional' : 'unavailable';
 const forecasts = boroughs.flatMap((borough, b) => categories.map((complaint_type_group, c) => ({
  borough, complaint_type_group,
  y_pred: borough === 'UNKNOWN' && c < 5 ? 0 : day + b * 30 + c * 7 + version,
  observed_count: status === 'unavailable' ? null : borough === 'UNKNOWN' && c < 5 ? 0 : day + b * 20 + c * 6,
  label_status: status,
 })));
 return { run_id: `fixture-${day}${version ? '-older' : ''}`, target_date: `2026-11-${String(day).padStart(2, '0')}`,
  issued_at: `2026-11-${String(day - 1).padStart(2, '0')} ${version ? '14' : '15'}:00:00+00:00`, purpose: 'production',
  forecast_total: forecasts.reduce((sum, f) => sum + f.y_pred, 0),
  observed_total: status === 'unavailable' ? null : forecasts.reduce((sum, f) => sum + f.observed_count, 0),
  actual_status: status, actual_metrics: {}, selection: { selected_model: 'weekday_mean4' },
  data_through_date: '2026-11-20', effective_horizon_days: day - 20, forecasts,
  diagnostics: forecasts.map(f => ({ borough: f.borough, complaint_type_group: f.complaint_type_group,
    counts: { n: 184, zero_days: f.borough === 'UNKNOWN' ? 100 : 0 }, stability: { recent_mean: 12.5, mean_shift: -0.75 } })),
 };
}
module.exports = [30, 29, 28, 27, 26, 25, 24, 23, 16, 9, 2].map(day => publication(day)).concat(publication(23, 1));
