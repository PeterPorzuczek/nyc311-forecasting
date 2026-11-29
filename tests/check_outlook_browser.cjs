const fs = require('node:fs');
const assert = require('node:assert/strict');
const { chromium } = require(process.argv[2]);
const runs = require('./outlook_browser_fixture.cjs');
fs.mkdirSync('artifacts', { recursive: true });
const metadata = runs.filter(r => r.purpose === 'production').map(({ run_id, target_date, issued_at }) => ({ run_id, target_date, issued_at }))
  .sort((a, b) => b.target_date.localeCompare(a.target_date) || b.issued_at.localeCompare(a.issued_at) || a.run_id.localeCompare(b.run_id));
const runAt = date => runs.find(r => r.run_id === metadata.find(m => m.target_date === date)?.run_id);
const future = runAt('2026-11-30');
const reference = runAt('2026-11-23');
const fmt = value => value == null ? '—' : value.toLocaleString('en-US');

(async () => {
 const browser = await chromium.launch({ headless: true });
 const errors = [];
 const checks = [];
 async function open(options = {}) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, isMobile: true, hasTouch: true });
  page.setDefaultTimeout(7000);
  await page.addInitScript(now => {
   const realNow = Date.now;
   let offset = Date.parse(now) - realNow();
   window.setOutlookClock = value => { offset = Date.parse(value) - realNow(); };
   Date.now = () => realNow() + offset;
  }, options.now || '2026-11-29T12:00:00Z');
  page.on('pageerror', error => errors.push(error.message));
  const config = { calendar: { today: '2026-11-29', tomorrow: '2026-11-30', timezone: 'America/New_York', refresh_at: '2026-11-30T00:00:00-05:00', runs: metadata }, failed: new Set(), delays: {}, ...options };
  await page.route('http://nyc311.test/**', async route => {
   const url = new URL(route.request().url());
   if (url.pathname === '/api/forecast-calendar') {
    return route.fulfill(config.calendarError ? { status: 503, body: 'Unavailable' } : { json: config.calendar });
   }
   if (url.pathname === '/api/prediction-results') {
    const id = url.searchParams.get('run_id');
    if (config.delays[id]) await new Promise(resolve => setTimeout(resolve, config.delays[id]));
    return route.fulfill(config.failed.has(id) ? { status: 503, body: 'Unavailable' } : { json: config.overrides?.[id] || runs.filter(run => run.run_id === id) });
   }
   const file = { '/': 'index.html', '/styles.css': 'styles.css', '/app.js': 'app.js', '/outlook.mjs': 'outlook.mjs',
    '/map-model.mjs': 'map-model.mjs', '/forecast-map.mjs': 'forecast-map.mjs', '/boroughs.mjs': 'boroughs.mjs', '/map.css': 'map.css' }[url.pathname];
   if (!file) return route.fulfill({ status: 404, body: 'Not found' });
   return route.fulfill({ contentType: file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'text/javascript', body: fs.readFileSync('presentation/' + file, 'utf8') });
  });
  await page.goto('http://nyc311.test/');
  return { page, config };
 }
 async function ready(page) { await page.waitForFunction(() => document.querySelector('#forecast-app').getAttribute('aria-busy') === 'false' && !document.querySelector('.outlook-view').hidden); }
 try {
  const { page, config } = await open();await ready(page);
  assert.equal(await page.locator('#forecast-map').isVisible(), true, 'Tomorrow must display the geographic forecast');
  assert.equal(await page.locator('#forecast-map .at-total').innerText(), '3,440');
  await page.locator('.at-type-select').selectOption('Illegal Parking');
  assert.equal(await page.locator('.at-city-count').innerText(), '485');
  assert.equal(await page.locator('.at-map-label:visible').count(), 5);
  assert.deepEqual(await page.locator('.at-map-label strong').allTextContents(), ['157', '67', '127', '97', '37']);
  await page.locator('.at-map-label').filter({ hasText: 'Queens' }).click();await ready(page);
  assert.equal(await page.locator('#forecast-map .at-total').innerText(), '127');
  assert.equal(await page.locator('.at-city-count').innerText(), '485');
  assert.equal(await page.locator('.outlook-borough').inputValue(), 'QUEENS');
  assert.equal(await page.locator('.at-map-label:visible').count(), 5);
  assert.equal(await page.locator('.outlook-weekday-rows strong').last().textContent(), '127');
  await page.getByRole('button', { name: 'History', exact: true }).click();await ready(page);
  assert.equal(await page.locator('#forecast-map').isVisible(), false);
  await page.getByRole('button', { name: 'Tomorrow', exact: true }).click();await ready(page);
  assert.equal(await page.locator('.at-type-select').inputValue(), 'Illegal Parking');
  await page.locator('.at-type-select').selectOption('');
  await page.locator('.outlook-borough').selectOption('STATEN ISLAND');await ready(page);await page.waitForTimeout(550);
  await page.locator('.at-type-select').focus();
  const zoomLinks = [];
  for (let i = 0; i < 9; i++) {
   await page.keyboard.press('Tab');
   const link = await page.evaluate(() => document.activeElement?.namespaceURI === 'http://www.w3.org/2000/svg' && document.activeElement.localName === 'a' ? document.activeElement.getAttribute('aria-label') : null);
   if (link) zoomLinks.push(link);
  }
  assert.deepEqual(zoomLinks, ['Select Staten Island']);
  await page.locator('.at-type-select').selectOption('Illegal Parking');await ready(page);
  assert.equal(await page.locator('.at-map-layer a[href]').count(), 5);
  await page.locator('.at-type-select').selectOption('');
  await page.locator('.outlook-borough').selectOption('');await ready(page);
  for (const width of [320, 390, 736, 1280]) {
   await page.setViewportSize({ width, height: 900 });
   await page.waitForTimeout(50);
   const layout = await page.evaluate(() => {
    const rects = [...document.querySelectorAll('.at-map-label:not([hidden])')].map(n => n.getBoundingClientRect());
    const legend = document.querySelector('.at-map-legend').getBoundingClientRect();
    return { width: innerWidth, content: document.documentElement.scrollWidth,
     overlap: rects.some((a, i) => rects.slice(i + 1).some(b => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top)),
     legendOverlap: rects.some(r => r.bottom > legend.top) };
   });
   assert.equal(layout.content, layout.width);assert.equal(layout.overlap, false);assert.equal(layout.legendOverlap, false);
  }
  // SVG links have native keyboard activation; the filter stays selected.
  await page.locator('.at-type-select').selectOption('Illegal Parking');
  await page.locator('.at-map-layer a[aria-label="Select Bronx"]').focus();
  await page.keyboard.press('Enter');await ready(page);
  assert.equal(await page.locator('.outlook-borough').inputValue(), 'BRONX');
  assert.equal(await page.locator('.at-type-select').inputValue(), 'Illegal Parking');
  await page.locator('.at-type-select').selectOption('');
  await page.locator('.outlook-borough').selectOption('');await ready(page);
  checks.push({ geographicCategoryFilter: true, cityAndBoroughScopes: true, categorySurvivesHistory: true });
  assert.equal(await page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(future.forecast_total));
  assert.equal(await page.locator('#forecast-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(reference.observed_total));
  assert.equal(await page.locator('.at-category').count(), 6);
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), false);
  await page.screenshot({ path: 'artifacts/outlook-desktop.png', fullPage: true });
  for (const borough of ['', 'BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND', 'UNKNOWN']) {
   await page.locator('.outlook-borough').selectOption(borough);await ready(page);
   const selected = future.forecasts.filter(f => !borough || f.borough === borough);
   assert.equal(await page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(selected.reduce((sum, f) => sum + f.y_pred, 0)));
   assert.equal(await page.locator('.outlook-full-results .outlook-full-table tbody tr').count(), 36);
  }
  await page.locator('.outlook-borough').selectOption('QUEENS');await ready(page);
  await page.reload();await ready(page);assert.equal(await page.locator('.outlook-borough').inputValue(), 'QUEENS');
  await page.getByRole('button', { name: 'History', exact: true }).click();await ready(page);
  assert.equal(await page.locator('.outlook-borough').inputValue(), 'QUEENS');
  await page.locator('.outlook-borough').selectOption('');await ready(page);
  await page.locator('.outlook-date').selectOption('2026-11-26');await ready(page);
  await page.locator('.outlook-full-title').click();
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), true);
  assert.equal(await page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(runAt('2026-11-26').forecast_total));
  assert.equal(await page.locator('#forecast-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(runAt('2026-11-26').observed_total));
  await page.locator('.outlook-date').selectOption('2026-11-23');await ready(page);
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), false);
  await page.locator('.outlook-technical > summary').click();
  const older = metadata.filter(m => m.target_date === '2026-11-23')[1];
  await page.locator('.outlook-version select').selectOption(older.run_id);await ready(page);
  assert.ok((await page.locator('.outlook-model-info').innerText()).includes(older.run_id));
  assert.equal(await page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(runs.find(r => r.run_id === older.run_id).forecast_total));
  await page.locator('.outlook-full-title').click();
  await page.locator('.outlook-diagnostic-details summary').click();
  const dimensions = [];
  for (const width of [320, 375, 390, 700, 701, 768, 1280]) {
   await page.setViewportSize({ width, height: 900 });
   const content = await page.evaluate(() => document.documentElement.scrollWidth);
   assert.equal(content, width, 'Overflow with expanded results/diagnostics at ' + width);dimensions.push({ width, content });
  }
  await page.getByRole('button', { name: 'Tomorrow', exact: true }).click();await ready(page);
  await page.locator('.outlook-technical').evaluate(n => n.open = false);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: 'artifacts/outlook-mobile.png', fullPage: true });
  checks.push({ happyPath: true, boroughs: 7, versions: true, fullTable: 36, dimensions });

  // An older delayed response must never replace the newer date selection.
  await page.getByRole('button', { name: 'History', exact: true }).click();await ready(page);
  config.delays[runAt('2026-11-26').run_id] = 700;
  config.delays[runAt('2026-11-25').run_id] = 50;
  await page.reload();await ready(page);
  await page.getByRole('button', { name: 'History', exact: true }).click();await ready(page);
  await page.locator('.outlook-date').selectOption('2026-11-26');
  await page.locator('.outlook-date').selectOption('2026-11-25');await ready(page);
  await page.waitForTimeout(800);
  assert.equal(await page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(runAt('2026-11-25').forecast_total));
  checks.push({ racingDates: true });

  await page.getByRole('button', { name: 'Tomorrow', exact: true }).click();await ready(page);
  config.calendar = { ...config.calendar, today: '2026-11-30', tomorrow: '2026-12-01', refresh_at: '2026-12-01T00:00:00-05:00' };
  await page.evaluate(() => { const now = Date.now;Date.now = () => now() + 61000;window.dispatchEvent(new Event('focus')); });
  await page.getByText(/The forecast for tomorrow,.*Dec 1.*has not been published/).waitFor();
  assert.equal(await page.locator('.outlook-view').evaluate(n => n.hidden), true);
  assert.equal(await page.locator('#forecast-app').getAttribute('aria-busy'), 'false');
  checks.push({ midnightMissingTomorrow: true });await page.close();

  const expired = await open({ now: '2026-11-30T04:58:00Z' });await ready(expired.page);
  expired.config.calendarError = true;
  await expired.page.evaluate(() => { setOutlookClock('2026-11-30T05:00:05Z');window.dispatchEvent(new Event('focus')); });
  await expired.page.getByText('Unable to refresh forecasts. Try again.', { exact: true }).waitFor();
  await expired.page.locator('.outlook-borough').selectOption('BRONX');
  await expired.page.getByRole('button', { name: 'Tomorrow', exact: true }).click();
  assert.equal(await expired.page.locator('.outlook-view').evaluate(n => n.hidden), true);
  await expired.page.getByRole('button', { name: 'History', exact: true }).click();
  assert.equal(await expired.page.locator('.outlook-date').isDisabled(), true);
  checks.push({ failedMidnightCannotRedisplayOldTomorrow: true });await expired.page.close();

  for (const trigger of ['focus', 'timer']) {
   const rollover = await open({ now: trigger === 'focus' ? '2026-11-30T04:59:50Z' : '2026-11-30T04:59:58Z' });await ready(rollover.page);
   rollover.config.calendar = { ...rollover.config.calendar, today: '2026-11-30', tomorrow: '2026-12-01', refresh_at: '2026-12-01T00:00:00-05:00' };
   if (trigger === 'focus') await rollover.page.evaluate(() => { setOutlookClock('2026-11-30T05:00:05Z');window.dispatchEvent(new Event('focus')); });
   await rollover.page.getByText(/The forecast for tomorrow,.*Dec 1.*has not been published/).waitFor();
   assert.equal(await rollover.page.locator('.outlook-view').evaluate(n => n.hidden), true);
   checks.push({ midnightTrigger: trigger });await rollover.page.close();
  }

  const optional = await open({ failed: new Set([reference.run_id, runAt('2026-11-16').run_id, runAt('2026-11-09').run_id, runAt('2026-11-02').run_id]) });await ready(optional.page);
  assert.equal(await optional.page.locator('#forecast-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(future.forecast_total));
  assert.ok((await optional.page.locator('#forecast-map .at-reference-note:visible, .outlook-classic:visible .outlook-context-note').innerText()).includes('unavailable'));
  optional.config.failed.clear();await optional.page.locator('.outlook-retry').click();await ready(optional.page);
  assert.equal(await optional.page.locator('#forecast-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(reference.observed_total));
  checks.push({ comparisonFailureAndRecovery: true });await optional.page.close();

  for (const failedDate of ['2026-11-23', '2026-11-09']) {
   const partial = await open({ failed: new Set([runAt(failedDate).run_id]) });await ready(partial.page);
   const expected = runAt(failedDate === '2026-11-23' ? '2026-11-16' : '2026-11-23');
   assert.equal(await partial.page.locator('#forecast-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(expected.observed_total));
   assert.ok((await partial.page.locator('#forecast-map .at-reference-label:visible, .outlook-classic:visible .outlook-context-label').innerText()).includes('Available checked Monday'));
   assert.ok((await partial.page.locator('.outlook-weekday-title').innerText()).includes('3 checked Mondays'));
   assert.ok((await partial.page.locator('.outlook-weekday-note').textContent()).includes('Some comparison dates could not be loaded'));
   assert.equal(await partial.page.locator('.outlook-retry').isVisible(), true);
   checks.push({ partialHistoryPreserved: failedDate });await partial.page.close();
  }

  const unavailable = await open({ failed: new Set([future.run_id]) });
  await unavailable.page.getByText('Unable to load this forecast. Try again.', { exact: true }).waitFor();
  assert.equal(await unavailable.page.locator('.outlook-view').evaluate(n => n.hidden), true);
  unavailable.config.failed.clear();await unavailable.page.locator('.outlook-retry').click();await ready(unavailable.page);
  checks.push({ primaryFailureAndRecovery: true });await unavailable.page.close();

  const offline = await open({ calendarError: true });await offline.page.getByText('Unable to refresh forecasts. Try again.', { exact: true }).waitFor();
  offline.config.calendarError = false;await offline.page.locator('.outlook-retry').click();await ready(offline.page);
  checks.push({ calendarRecovery: true });await offline.page.close();

  const empty = await open({ calendar: { today: '2026-11-29', tomorrow: '2026-11-30', timezone: 'America/New_York', refresh_at: '2026-11-30T00:00:00-05:00', runs: [] } });
  await empty.page.getByText(/has not been published yet/).waitFor();
  await empty.page.getByRole('button', { name: 'History', exact: true }).click();
  await empty.page.getByText('No completed historical forecasts are available.', { exact: true }).waitFor();
  assert.equal(await empty.page.locator('.outlook-date').isDisabled(), true);
  checks.push({ emptyCalendar: true });await empty.page.close();
  const firstDay = await open({ calendar: { today: '2026-11-29', tomorrow: '2026-11-30', timezone: 'America/New_York', refresh_at: '2026-11-30T00:00:00-05:00', runs: [metadata[0]] }, delays: { [future.run_id]: 600 } });
  await firstDay.page.getByText('Loading forecast…', { exact: true }).waitFor();
  await firstDay.page.getByRole('button', { name: 'History', exact: true }).click();
  await firstDay.page.getByText('No completed historical forecasts are available.', { exact: true }).waitFor();
  assert.equal(await firstDay.page.locator('#forecast-app').getAttribute('aria-busy'), 'false');
  checks.push({ cancelLoadingIntoEmptyHistory: true });await firstDay.page.close();
  const delayedComparison = await open({ delays: { [reference.run_id]: 800 } });
  await delayedComparison.page.locator('#forecast-map').waitFor();
  await delayedComparison.page.locator('.at-type-select').selectOption('Illegal Parking');await ready(delayedComparison.page);
  assert.equal(await delayedComparison.page.locator('.at-city-count').innerText(), '485');
  assert.equal(await delayedComparison.page.locator('.at-reference-value').innerText(), '345');
  assert.equal(await delayedComparison.page.locator('.outlook-weekday-rows strong').last().textContent(), '485');
  checks.push({ categoryDuringPendingHistory: true, keyboardBoroughSelection: true, mapLabelsAndLegendFit: true });await delayedComparison.page.close();
  const partlyChecked = structuredClone(reference);
  partlyChecked.forecasts.find(r => r.complaint_type_group === 'OTHER').label_status = 'provisional';
  const scoped = await open({ overrides: { [reference.run_id]: [partlyChecked] } });await ready(scoped.page);
  await scoped.page.locator('.at-type-select').selectOption('Illegal Parking');await ready(scoped.page);
  assert.equal(await scoped.page.locator('.at-reference-value').innerText(), '345');
  assert.ok((await scoped.page.locator('.at-reference-label').innerText()).includes('Nov 23'));
  await scoped.page.locator('.at-type-select').selectOption('');await ready(scoped.page);
  assert.ok((await scoped.page.locator('.at-reference-label').innerText()).includes('Nov 16'));
  checks.push({ comparisonAdmissionScopedToCategory: true });await scoped.page.close();
  const corruptRun = structuredClone(future);
  corruptRun.forecasts.shift();corruptRun.forecasts[0].y_pred = 1.5;
  corruptRun.forecasts.push({ ...corruptRun.forecasts.find(r => r.borough === 'QUEENS' && r.complaint_type_group === 'OTHER') });
  const corrupt = await open({ overrides: { [future.run_id]: [corruptRun] } });await ready(corrupt.page);
  await corrupt.page.locator('.outlook-full-title').click();
  assert.equal(await corrupt.page.locator('.outlook-full-results tbody tr').count(), 36);
  for (const [borough, category] of [['BRONX', 'Blocked Driveway'], ['BRONX', 'Illegal Parking'], ['QUEENS', 'OTHER']]) {
   const row = corrupt.page.locator('.outlook-full-results tbody tr').filter({ hasText: borough }).filter({ hasText: category });
   assert.equal(await row.locator('td').nth(2).locator('.outlook-cell-value').textContent(), '—');
  }
  assert.equal(await corrupt.page.locator('#forecast-map .at-total').innerText(), '—');
  checks.push({ malformedRowsNeverRoundedOrDropped: true, zoomKeyboardLinksVisible: true });await corrupt.page.close();
  const unknownOnly = structuredClone(future);unknownOnly.forecasts.forEach(r => r.y_pred = r.borough === 'UNKNOWN' && r.complaint_type_group === 'OTHER' ? 9 : 0);
  const unknown = await open({ overrides: { [future.run_id]: [unknownOnly] } });await ready(unknown.page);
  assert.ok((await unknown.page.locator('.at-share').innerText()).includes('unknown borough'));
  assert.equal(await unknown.page.locator('.at-city-count').innerText(), '9');await unknown.page.close();
  const tied = structuredClone(future);tied.forecasts.forEach(r => r.y_pred = 1);
  const ties = await open({ overrides: { [future.run_id]: [tied] } });await ready(ties.page);
  assert.ok((await ties.page.locator('.at-share').innerText()).includes('5 boroughs share'));
  checks.push({ unknownOnlyAndTiedLeaders: true });await ties.page.close();
  assert.deepEqual(errors, []);
  fs.writeFileSync('artifacts/outlook-browser-check.json', JSON.stringify({ checks, errors }, null, 2));
  console.log(JSON.stringify({ checks, errors }));
 } finally { await browser.close(); }
})().catch(error => { console.error(error);process.exitCode = 1; });
