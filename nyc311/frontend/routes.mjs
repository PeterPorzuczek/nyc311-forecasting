import { boroughNames, categories } from './map-model.mjs';

export function parseRoute(pathname, search = '') {
  const rootEntry = pathname === '/' || pathname === '/index.html';
  const match = /^\/forecast\/(\d{4}-\d{2}-\d{2})$/.exec(pathname);
  const date = match?.[1] || null;
  if (!rootEntry && !['/tomorrow', '/history'].includes(pathname) && !match) return {error:'This forecast link is not valid.'};
  if (date) {
    const parsed = new Date(`${date}T12:00:00Z`);
    if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) return {error:'This forecast link contains an invalid date.'};
  }
  const params = new URLSearchParams(search);
  if (['borough', 'category', 'run'].some(key => params.getAll(key).length > 1)) return {error:'This forecast link contains conflicting filters.'};
  const borough = params.get('borough') || '', category = params.get('category') || '', version = params.get('run');
  if (!Object.hasOwn(boroughNames, borough) || (category && !categories.some(item => item.key === category))
      || (version !== null && (!version.trim() || version.length > 200))) return {error:'This forecast link contains an invalid filter or version.'};
  return {mode:date || pathname === '/history' ? 'history' : 'tomorrow', date, borough, category, version, rootEntry};
}

export function routePath({mode, date, borough = '', category = '', version = null}) {
  const path = mode === 'tomorrow' ? '/tomorrow' : date ? `/forecast/${date}` : '/history';
  const params = new URLSearchParams();
  if (borough) params.set('borough', borough);
  if (category) params.set('category', category);
  if (version) params.set('run', version);
  return path + (params.size ? `?${params}` : '');
}
