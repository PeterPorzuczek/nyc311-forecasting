export const boroughNames = { '': 'New York City', BRONX: 'Bronx', BROOKLYN: 'Brooklyn', MANHATTAN: 'Manhattan',
  QUEENS: 'Queens', 'STATEN ISLAND': 'Staten Island', UNKNOWN: 'Unknown borough' };
export const categories = [
  { key: 'Illegal Parking', name: 'Illegal parking', color: 'parking' },
  { key: 'Noise - Residential', name: 'Residential noise', color: 'residential' },
  { key: 'Blocked Driveway', name: 'Blocked driveway', color: 'driveway' },
  { key: 'Noise - Street/Sidewalk', name: 'Street / sidewalk noise', color: 'street' },
  { key: 'Noise - Commercial', name: 'Commercial noise', color: 'commercial' },
  { key: 'HEAT/HOT WATER', name: 'Heat / hot water', color: 'heat' },
  { key: 'OTHER', name: 'Other requests', color: 'other' },
];

export const otherLast = (a, b) => Number(a === 'OTHER') - Number(b === 'OTHER');

export function categoriesForRun(run) {
  const keys = run?.category_keys || categories.filter(c => c.key !== 'HEAT/HOT WATER').map(c => c.key);
  return categories.filter(c => keys.includes(c.key));
}

// A partial or duplicated group set must never look like a complete total.
export function measure(run, borough = '', category = '', field = 'y_pred') {
  if (!Object.hasOwn(boroughNames, borough) || (category && !categories.some(c => c.key === category))) return null;
  const expectedBoroughs = borough ? [borough] : Object.keys(boroughNames).filter(Boolean);
  const available = categoriesForRun(run).map(c => c.key);
  if (category && !available.includes(category)) return null;
  const expectedCategories = category ? [category] : available;
  const rows = (run?.forecasts || []).filter(r => (!borough || r.borough === borough)
    && (!category || r.complaint_type_group === category));
  if (rows.length !== expectedBoroughs.length * expectedCategories.length) return null;
  const seen = new Set();
  let total = 0;
  for (const row of rows) {
    const key = JSON.stringify([row.borough, row.complaint_type_group]);
    if (!expectedBoroughs.includes(row.borough) || !expectedCategories.includes(row.complaint_type_group)
        || seen.has(key) || !Number.isSafeInteger(row[field]) || row[field] < 0
        || (field === 'observed_count' && row.label_status !== 'admitted')) return null;
    seen.add(key);total += row[field];
  }
  return Number.isSafeInteger(total) ? total : null;
}

export function completeRows(run) {
  const valid = value => Number.isSafeInteger(value) && value >= 0;
  return Object.keys(boroughNames).filter(Boolean).flatMap(borough => categoriesForRun(run).map(category => {
    const matches = (run?.forecasts || []).filter(row => row.borough === borough && row.complaint_type_group === category.key);
    const row = matches.length === 1 ? matches[0] : null;
    const observed = valid(row?.observed_count) && ['admitted', 'provisional'].includes(row?.label_status);
    return { borough, complaint_type_group: category.key, y_pred: valid(row?.y_pred) ? row.y_pred : null,
      observed_count: observed ? row.observed_count : null, label_status: observed ? row.label_status : 'unavailable' };
  }));
}
