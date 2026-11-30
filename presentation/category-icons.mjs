import { categories } from './map-model.mjs';

// Local, decorative SVGs: the adjacent text always supplies the accessible name.
const paths = {
  'HEAT/HOT WATER': 'M9 3v11a4 4 0 1 0 6 0V3a3 3 0 0 0-6 0ZM12 9v8m6-12h3m-3 4h2M4 5c-2 2 2 3 0 5',
  'Illegal Parking': 'M5 10l2-5h10l2 5M5 10h14a2 2 0 0 1 2 2v6H3v-6a2 2 0 0 1 2-2ZM5 18v2m14-2v2M7 14h1m8 0h1',
  'Blocked Driveway': 'M3 10V6l9-4 9 4v4M6 10V7h12v3M3 14h18v5H3zM5 14l4 5m2-5 4 5m2-5 4 5M6 19v3m12-3v3',
  'Noise - Residential': 'M2 11l7-6 7 6M4 10v10h10V10M7 20v-6h4v6M18 10a6 6 0 0 1 0 6m3-9a10 10 0 0 1 0 12',
  'Noise - Street/Sidewalk': 'M3 9h4l8-4v14l-8-4H3zM7 15l2 6h3l-2-5M18 9a5 5 0 0 1 0 6m3-9a10 10 0 0 1 0 12',
  'Noise - Commercial': 'M2 9l2-5h10l2 5M2 9v2a2 2 0 0 0 4 0 2 2 0 0 0 4 0 2 2 0 0 0 4 0h2V9M4 13v7h10v-7M7 20v-5h4v5M18 9a6 6 0 0 1 0 6m3-9a10 10 0 0 1 0 12',
  OTHER: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
};

export function categoryIcon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [name, value] of Object.entries({ viewBox: '0 0 24 24', width: 24, height: 24,
    fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'round',
    'stroke-linejoin': 'round', 'aria-hidden': 'true', focusable: 'false', class: 'category-icon' })) svg.setAttribute(name, value);
  svg.dataset.category = key;
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', Object.hasOwn(paths, key) ? paths[key] : paths.OTHER);
  svg.append(path);
  return svg;
}

export function categoryLabel(key, text = categories.find(item => item.key === key)?.name || key || 'Unknown category') {
  const label = document.createElement('span');label.className = 'category-label';
  const name = document.createElement('span');name.textContent = text;
  label.append(categoryIcon(key), name);
  return label;
}
