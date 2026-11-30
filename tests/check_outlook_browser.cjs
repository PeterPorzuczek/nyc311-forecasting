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
const fmt = value => value == null ? 'N/A' : value.toLocaleString('en-US');

(async () => {
 const browser = await chromium.launch({ headless: true });
 const errors = [];
 const checks = [];
 async function open(options = {}) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, isMobile: true, hasTouch: true });
  page.setDefaultTimeout(7000);
  if (options.savedBorough) await page.addInitScript(borough => localStorage.setItem('nyc311.borough', borough), options.savedBorough);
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
    if (config.calendarDelay) await new Promise(resolve => setTimeout(resolve, config.calendarDelay));
    return route.fulfill(config.calendarError ? { status: 503, body: 'Unavailable' } : { json: config.calendar });
   }
   if (url.pathname === '/api/prediction-results') {
    const id = url.searchParams.get('run_id');
    if (config.delays[id]) await new Promise(resolve => setTimeout(resolve, config.delays[id]));
    return route.fulfill(config.failed.has(id) ? { status: 503, body: 'Unavailable' } : { json: config.overrides?.[id] || runs.filter(run => run.run_id === id) });
   }
   if (url.pathname === '/api/forecast-accuracy') return route.fulfill({json:{days:0,pending_days:3,daily:[]}});
   if (url.pathname === '/forecast-context.mjs') return route.fulfill({contentType:'text/javascript',body:fs.readFileSync('nyc311/frontend/forecast-context.mjs','utf8')});
   const file = { '/': 'index.html', '/styles.css': 'styles.css', '/app.js': 'app.js', '/outlook.mjs': 'outlook.mjs',
    '/map-model.mjs': 'map-model.mjs', '/forecast-map.mjs': 'forecast-map.mjs', '/boroughs.mjs': 'boroughs.mjs', '/map.css': 'map.css', '/calendar.mjs': 'calendar.mjs', '/routes.mjs': 'routes.mjs', '/model-details.mjs':'model-details.mjs', '/category-icons.mjs':'category-icons.mjs' }[url.pathname]
    || (['/tomorrow','/history'].includes(url.pathname) || /^\/forecast\/\d{4}-\d{2}-\d{2}$/.test(url.pathname) ? 'index.html' : null);
   if (!file) return route.fulfill({ status: 404, body: 'Not found' });
   return route.fulfill({ contentType: file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'text/javascript', body: fs.readFileSync('nyc311/frontend/' + file, 'utf8') });
  });
  await page.goto('http://nyc311.test' + (options.path || '/'));
  return { page, config };
 }
 async function ready(page) { await page.waitForFunction(() => document.querySelector('#forecast-app').getAttribute('aria-busy') === 'false' && !document.querySelector('.outlook-view').hidden); }
 async function chooseDate(page, date) {
  await page.locator('.outlook-date').click();
  await page.locator(`.outlook-calendar-day[data-date="${date}"]`).click();
 }
 try {
  const waitingCalendar={today:'2026-11-30',tomorrow:'2026-12-01',timezone:'America/New_York',refresh_at:'2026-12-01T00:00:00-05:00',runs:metadata};
  const waiting=await open({path:'/tomorrow',now:'2026-11-30T12:00:00Z',calendar:waitingCalendar});
  await waiting.page.locator('.outlook-publication').waitFor();await ready(waiting.page);
  assert.match(await waiting.page.locator('.outlook-publication').innerText(),/Tuesday, December 1, 2026/);
  assert.match(await waiting.page.locator('.outlook-publication').innerText(),/10:00 a.m. New York time/);
  assert.equal(await waiting.page.locator('.outlook-retry').isVisible(),false);
  assert.equal(await waiting.page.locator('.at-date-label').getAttribute('datetime'),'2026-11-30');
  assert.match(await waiting.page.locator('.at-date').innerText(),/Today’s forecast/);
  assert.doesNotMatch(await waiting.page.locator('.at-date').innerText(),/FORECAST FOR TOMORROW|one day ahead/);
  assert.equal(await waiting.page.locator('.at-total').innerText(),fmt(future.forecast_total));
  await waiting.page.locator('.at-location-select').selectOption('QUEENS');await ready(waiting.page);
  await waiting.page.locator('.at-type-select').selectOption('Illegal Parking');await ready(waiting.page);
  assert.equal(new URL(waiting.page.url()).pathname,'/tomorrow');
  assert.equal(await waiting.page.locator('.at-total').innerText(),fmt(future.forecasts.find(r=>r.borough==='QUEENS'&&r.complaint_type_group==='Illegal Parking').y_pred));
  await waiting.page.reload();await ready(waiting.page);
  for(const width of [1280,390,320]) {
   await waiting.page.setViewportSize({width,height:900});
   assert.ok(await waiting.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await waiting.page.evaluate(()=>window.scrollTo(0,0));
   await waiting.page.screenshot({path:`artifacts/publication-wait-${width}.png`});
  }
  await waiting.page.getByRole('button',{name:'History',exact:true}).click();await ready(waiting.page);
  assert.equal(await waiting.page.locator('.outlook-publication').isVisible(),false);
  await waiting.page.getByRole('button',{name:'Tomorrow',exact:true}).click();await ready(waiting.page);
  assert.equal(await waiting.page.locator('.outlook-publication').isVisible(),true);
  await waiting.page.locator('.outlook-publication-timing summary').click();
  const checkResponse=waiting.page.waitForResponse(r=>new URL(r.url()).pathname==='/api/forecast-calendar');
  await waiting.page.getByRole('button',{name:'Check for update',exact:true}).click();await checkResponse;await ready(waiting.page);
  assert.equal(await waiting.page.locator('.at-date-label').getAttribute('datetime'),'2026-11-30');
  const nextRun={...structuredClone(future),run_id:'fixture-dec-1',target_date:'2026-12-01',issued_at:'2026-11-30 16:00:00+00:00'};
  waiting.config.overrides={[nextRun.run_id]:[nextRun]};
  waiting.config.calendar={...waitingCalendar,runs:[{run_id:nextRun.run_id,target_date:nextRun.target_date,issued_at:nextRun.issued_at},...metadata]};
  const upcomingResponse=waiting.page.waitForResponse(r=>new URL(r.url()).pathname==='/api/forecast-calendar');
  await waiting.page.evaluate(()=>{setOutlookClock('2026-11-30T16:02:00Z');window.dispatchEvent(new Event('focus'));});
  await upcomingResponse;await ready(waiting.page);
  assert.equal(await waiting.page.locator('.outlook-publication').isVisible(),false);
  assert.equal(await waiting.page.locator('.at-date-label').getAttribute('datetime'),'2026-12-01');
  assert.match(await waiting.page.locator('.at-date').innerText(),/Forecast for tomorrow/);
  assert.equal(await waiting.page.locator('.at-location-select').inputValue(),'QUEENS');
  assert.equal(await waiting.page.locator('.at-type-select').inputValue(),'Illegal Parking');
  checks.push({previousForecastWhileWaiting:true,scheduleVisible:true,newPublicationReplacesPrevious:true});await waiting.page.close();
  const olderWaiting=await open({path:'/',now:'2026-11-30T12:00:00Z',calendar:{...waitingCalendar,runs:metadata.filter(r=>r.target_date<='2026-11-28')}});await ready(olderWaiting.page);
  assert.equal(new URL(olderWaiting.page.url()).pathname,'/tomorrow');
  assert.equal(await olderWaiting.page.locator('.at-date-label').getAttribute('datetime'),'2026-11-28');
  assert.match(await olderWaiting.page.locator('.at-date').innerText(),/Previous forecast/);
  assert.doesNotMatch(await olderWaiting.page.locator('.at-date').innerText(),/Forecast for today|FORECAST FOR TOMORROW/);
  await olderWaiting.page.close();
  const locationClone=await open({path:'/tomorrow?borough=BRONX'});await ready(locationClone.page);
  const locationPage=locationClone.page;
  assert.equal(await locationPage.locator('.at-location-select').count(),1);
  assert.equal(await locationPage.locator('.at-location-select').inputValue(),'BRONX');
  assert.deepEqual(await locationPage.locator('.at-location-select option').evaluateAll(nodes=>nodes.map(n=>[n.value,n.textContent])),await locationPage.locator('.outlook-borough option').evaluateAll(nodes=>nodes.map(n=>[n.value,n.textContent])));
  await locationPage.getByRole('combobox',{name:'Map location',exact:true}).selectOption('QUEENS');await ready(locationPage);
  assert.equal(await locationPage.locator('.outlook-borough').inputValue(),'QUEENS');
  assert.equal(new URL(locationPage.url()).searchParams.get('borough'),'QUEENS');
  assert.equal(await locationPage.locator('.at-total').innerText(),fmt(future.forecasts.filter(r=>r.borough==='QUEENS').reduce((sum,r)=>sum+r.y_pred,0)));
  await locationPage.locator('.outlook-borough').selectOption('BRONX');await ready(locationPage);
  assert.equal(await locationPage.locator('.at-location-select').inputValue(),'BRONX');
  await locationPage.goBack();await ready(locationPage);assert.equal(await locationPage.locator('.at-location-select').inputValue(),'QUEENS');
  await locationPage.goForward();await ready(locationPage);assert.equal(await locationPage.locator('.at-location-select').inputValue(),'BRONX');
  await locationPage.locator('[data-mode="history"]').click();await ready(locationPage);
  assert.equal(await locationPage.locator('.outlook-history-map').evaluate(n=>n.open),true);
  assert.equal(await locationPage.locator('.outlook-history-map').evaluate(n=>n.nextElementSibling.classList.contains('outlook-section-head')),true);
  await locationPage.locator('.at-location-select').selectOption('UNKNOWN');await ready(locationPage);
  assert.equal(await locationPage.locator('.outlook-borough').inputValue(),'UNKNOWN');
  assert.equal(await locationPage.locator('.at-total').innerText(),fmt(runAt('2026-11-28').forecasts.filter(r=>r.borough==='UNKNOWN').reduce((sum,r)=>sum+r.y_pred,0)));
  for(const width of [1280,390,320]) {
   await locationPage.setViewportSize({width,height:900});
   assert.ok(await locationPage.evaluate(()=>document.querySelector('.at-location-select').getBoundingClientRect().bottom<document.querySelector('.at-type-select').getBoundingClientRect().top));
   assert.ok(await locationPage.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await locationPage.locator('.at-filter-row').screenshot({path:`artifacts/map-location-${width}.png`});
  }
  await locationPage.reload();await ready(locationPage);assert.equal(await locationPage.locator('.at-location-select').inputValue(),'UNKNOWN');
  assert.equal(await locationPage.locator('.outlook-history-map').evaluate(n=>n.open),true);
  await locationPage.locator('.outlook-history-map > summary').click();
  await locationPage.locator('[data-mode="tomorrow"]').click();await ready(locationPage);
  await locationPage.locator('[data-mode="history"]').click();await ready(locationPage);
  assert.equal(await locationPage.locator('.outlook-history-map').evaluate(n=>n.open),true);
  await locationPage.close();checks.push({mapLocationControlSynchronized:true,historyMapBeforeRequests:true,historyMapOpenByDefault:true});
  const provisionalBorough=structuredClone(runAt('2026-11-26'));
  provisionalBorough.forecasts.filter(r=>['BRONX','UNKNOWN'].includes(r.borough)).forEach(r=>r.label_status='provisional');
  const scopedMap=await open({path:'/forecast/2026-11-26?borough=BRONX',overrides:{[provisionalBorough.run_id]:[provisionalBorough]}});await ready(scopedMap.page);
  assert.deepEqual({heading:await scopedMap.page.locator('.at-mapbar h3').innerText(),
   svgClaimsChecked:/checked observed/.test(await scopedMap.page.locator('.at-map').getAttribute('aria-label')),
   legendVisible:await scopedMap.page.locator('.at-observed-legend').isVisible(),
   legendScoped:/Borough labels and category rows/.test(await scopedMap.page.locator('.at-observed-legend').textContent()),
   footerProvisional:/Provisional/.test(await scopedMap.page.locator('.at-reference-note').innerText())},
   {heading:'Forecast by borough',svgClaimsChecked:false,legendVisible:false,legendScoped:true,footerProvisional:true});
  await scopedMap.page.close();
  const unknownAccepted=structuredClone(provisionalBorough);unknownAccepted.forecasts.forEach(r=>r.label_status=r.borough==='UNKNOWN'?'admitted':'provisional');
  const unknownMap=await open({path:'/forecast/2026-11-26',overrides:{[unknownAccepted.run_id]:[unknownAccepted]}});await ready(unknownMap.page);
  assert.equal(await unknownMap.page.locator('.at-mapbar h3').innerText(),'Forecast by borough');
  assert.equal(await unknownMap.page.locator('.at-observed-legend').isVisible(),true);
  assert.match(await unknownMap.page.locator('.at-unknown').innerText(),/Observed.*checked/);await unknownMap.page.close();
  for(const width of [1280,390,320]) {
   const {page}=await open({path:'/forecast/2026-11-26'});await ready(page);await page.setViewportSize({width,height:900});
   assert.equal(await page.locator('.outlook-history-map').evaluate(n=>n.open),true);
   const approved=runAt('2026-11-26');
   const sum=(borough='',category='')=>approved.forecasts.filter(r=>(!borough||r.borough===borough)&&(!category||r.complaint_type_group===category)).reduce((n,r)=>n+r.observed_count,0);
   assert.equal(await page.locator('.at-map-observed:not([hidden])').count(),5);
   assert.match(await page.locator('.at-observed-total').innerText(),new RegExp(fmt(sum())));
   assert.equal(await page.locator('.at-category[data-category="OTHER"] .at-cat-observed').innerText(),`Observed ${fmt(sum('','OTHER'))}`);
   await page.locator('.at-type-select').selectOption('Illegal Parking');await ready(page);
   for(const [key,name] of [['BRONX','Bronx'],['BROOKLYN','Brooklyn'],['MANHATTAN','Manhattan'],['QUEENS','Queens'],['STATEN ISLAND','Staten Island']]) {
    const label=page.locator('.at-map-label').filter({has:page.locator('.at-map-name',{hasText:name})});
    assert.equal(await label.locator('.at-map-observed b').innerText(),fmt(sum(key,'Illegal Parking')));
    assert.match(await label.getAttribute('aria-label'),/checked observed/);
   }
   await page.locator('.outlook-borough').selectOption('QUEENS');await ready(page);
   assert.equal(await page.locator('.at-observed-total b').innerText(),fmt(sum('QUEENS','Illegal Parking')));
   assert.equal(await page.locator('.outlook-category-panel td:nth-child(3) .outlook-cell-value').innerText(),fmt(sum('QUEENS','Illegal Parking')));
   await page.locator('.outlook-borough').selectOption('');await ready(page);
   await page.screenshot({path:`artifacts/history-observed-${width}.png`,fullPage:true});
   const bounds=await page.locator('.at-map-label:visible').evaluateAll(nodes=>nodes.map(n=>{const r=n.getBoundingClientRect(),p=n.closest('.at-map-stage').getBoundingClientRect();return {left:r.left-p.left,right:r.right-p.left,top:r.top-p.top,bottom:r.bottom-p.top,width:p.width,height:p.height};}));
   assert.ok(bounds.every(r=>r.left>=0&&r.right<=r.width+1&&r.top>=0&&r.bottom<=r.height+1),'Observed labels stay inside the map');
   assert.ok(bounds.every((a,i)=>bounds.slice(i+1).every(b=>a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top)),'Observed labels do not overlap');
   assert.ok(await page.evaluate(()=>{const labels=[...document.querySelectorAll('.at-map-label:not([hidden])')].map(n=>n.getBoundingClientRect());return ['.at-north','.at-zoom-label'].every(selector=>{const b=document.querySelector(selector).getBoundingClientRect();return labels.every(a=>a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top);});}),'Observed labels leave map annotations readable');
   await page.locator('[data-mode="tomorrow"]').click();await ready(page);
   assert.equal(await page.locator('.at-map-observed:not([hidden])').count(),0);
   assert.equal(await page.locator('.at-cat-observed:not([hidden])').count(),0);
   assert.equal(await page.locator('.at-observed-total').isVisible(),false);await page.close();
  }
  const mixed=structuredClone(runAt('2026-11-26'));
  mixed.forecasts.find(r=>r.borough==='BRONX'&&r.complaint_type_group==='OTHER').label_status='provisional';
  mixed.forecasts.filter(r=>r.borough==='QUEENS').forEach(r=>r.observed_count=0);
  const mixedPage=await open({path:'/forecast/2026-11-26',overrides:{[mixed.run_id]:[mixed]}});await ready(mixedPage.page);
  assert.equal(await mixedPage.page.locator('.at-map-observed:not([hidden])').count(),4);
  assert.equal(await mixedPage.page.locator('.at-observed-total').isVisible(),false);
  assert.equal(await mixedPage.page.locator('.at-category[data-category="OTHER"] .at-cat-observed').isVisible(),false);
  await mixedPage.page.locator('.outlook-borough').selectOption('QUEENS');await ready(mixedPage.page);
  assert.equal(await mixedPage.page.locator('.at-observed-total b').innerText(),'0');
  await mixedPage.page.close();
  const categoryOnly=structuredClone(mixed);categoryOnly.forecasts.filter(r=>r.complaint_type_group==='OTHER').forEach(r=>r.label_status='provisional');
  const categoryOnlyPage=await open({path:'/forecast/2026-11-26',overrides:{[categoryOnly.run_id]:[categoryOnly]}});await ready(categoryOnlyPage.page);
  assert.equal(await categoryOnlyPage.page.locator('.at-map-observed:not([hidden])').count(),0);
  assert.equal(await categoryOnlyPage.page.locator('.at-cat-observed:not([hidden])').count(),5);
  assert.equal(await categoryOnlyPage.page.locator('.at-observed-legend').isVisible(),true);await categoryOnlyPage.page.close();
  const provisionalMap=await open({path:'/forecast/2026-11-28'});await ready(provisionalMap.page);
  assert.equal(await provisionalMap.page.locator('.at-map-observed:not([hidden])').count(),0);
  assert.equal(await provisionalMap.page.locator('.at-observed-total').isVisible(),false);
  await provisionalMap.page.close();checks.push({acceptedObservedOnHistoryMap:true,observedScopesAndZero:true,provisionalNotShownAsChecked:true});
  const partialDiagnostics=structuredClone(future);
  partialDiagnostics.diagnostics=[{borough:'BRONX',complaint_type_group:'OTHER',counts:{n:10}},
   {borough:'BRONX',counts:{n:7}}, {complaint_type_group:'Illegal Parking',counts:{n:5}}];
  const partialDiagnosticPage=await open({overrides:{[future.run_id]:[partialDiagnostics]}});await ready(partialDiagnosticPage.page);
  assert.equal(await partialDiagnosticPage.page.locator('.outlook-diagnostics tbody tr').count(),3);
  assert.match(await partialDiagnosticPage.page.locator('.outlook-diagnostics').textContent(),/Unknown category/);
  await partialDiagnosticPage.page.close();checks.push({partialDiagnosticsPreserveForecast:true});
  for (const width of [1280,390,320]) {
   const {page}=await open();await ready(page);await page.setViewportSize({width,height:900});
   async function categoryChecks() {
    assert.equal(await page.locator('.at-type-select option').last().getAttribute('value'),'OTHER');
    assert.equal(await page.locator('.at-category').last().getAttribute('data-category'),'OTHER');
    assert.equal(await page.locator('.outlook-category-panel tbody tr').last().locator('td').first().innerText(),'Other requests');
    for(const selector of ['.at-category:not([hidden]) .at-cat-name','.outlook-category-panel td:first-child']) {
     const icons=page.locator(selector+' svg.category-icon');assert.equal(await icons.count(),6);
     const paths=await icons.evaluateAll(nodes=>nodes.map(n=>n.innerHTML));assert.equal(new Set(paths).size,6);
     assert.ok(await icons.evaluateAll(nodes=>nodes.every(n=>n.getAttribute('aria-hidden')==='true'&&n.getAttribute('focusable')==='false')));
    }
    for(const selector of ['.outlook-full-results tbody','.outlook-diagnostics tbody']) {
     assert.equal(await page.locator(selector+' svg.category-icon').count(),36);
     const lastInBorough=await page.locator(selector+' tr').evaluateAll(rows=>rows.filter((row,i)=>i%6===5).map(row=>row.cells[1].textContent));
     assert.deepEqual(lastInBorough,Array(6).fill('OTHER'));
    }
   }
   await categoryChecks();
   await page.locator('.at-type-select').selectOption('Noise - Residential');await ready(page);
   assert.equal(await page.locator('.at-type-icon svg').getAttribute('data-category'),'Noise - Residential');
   assert.equal(await page.locator('.outlook-category-panel tbody tr').count(),1);
   await page.locator('.at-type-select').selectOption('');await ready(page);
   await page.screenshot({path:`artifacts/category-icons-${width}.png`,fullPage:true});
   await page.locator('[data-mode="history"]').click();await ready(page);
   await categoryChecks();
   await page.screenshot({path:`artifacts/category-icons-history-${width}.png`,fullPage:true});
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await page.close();
  }
  checks.push({categoryIcons:true,otherLast:true,categoryIconsMobile:true});
  const auditRun=structuredClone(future);
  auditRun.model_id='model-'.repeat(15);
  auditRun.selection={selected_model:'weekday_mean4',selection_reason:'lowest_selection_MAE',baseline:'weekday_mean4',baseline_mae:10,minimal_gain:0.02,holdout_used_for_selection:false,tie_break_rule:['seasonal_naive','weekday_mean4','catboost_mae']};
  auditRun.model_audit={selection_run_id:'fixture-original-selection',reused:true,model:{trained_from:'2026-05-25',trained_through:'2026-11-23'},validation:{fold_count:3,days:21,from:'2026-10-25',through:'2026-11-14'},holdout:{status:'ok',mae:12,days:7},candidates:[{candidate:'seasonal_naive',status:'ok',mae:11},{candidate:'weekday_mean4',status:'ok',mae:10},{candidate:'catboost_mae',status:'ok',mae:12}]};
  for (const width of [1280,390,320]) {
   const auditPage=await open({overrides:{[future.run_id]:[auditRun]}});await ready(auditPage.page);
   await auditPage.page.setViewportSize({width,height:900});
   assert.equal(await auditPage.page.locator('.outlook-technical').getAttribute('open'),null);
   await auditPage.page.locator('.outlook-technical > summary').click();
   assert.match(await auditPage.page.locator('.outlook-model-name').innerText(),/Weekday average/);
   assert.equal(await auditPage.page.locator('.outlook-model-comparison tbody tr').count(),3);
   assert.match(await auditPage.page.locator('.outlook-model-info').innerText(),/CatBoost · MAE loss/);
   assert.match(await auditPage.page.locator('.outlook-model-info').innerText(),/fixture-original-selection/);
   assert.match(await auditPage.page.locator('.outlook-model-info').innerText(),/not used to select/);
   const before=await auditPage.page.locator('.outlook-model-info').innerText();
   await auditPage.page.locator('.outlook-borough').selectOption('BRONX');await ready(auditPage.page);
   assert.equal(await auditPage.page.locator('.outlook-model-info').innerText(),before);
   assert.ok(await auditPage.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await auditPage.page.locator('.outlook-technical').screenshot({path:`artifacts/model-details-${width}.png`});
   await auditPage.page.close();
  }
  const missingAudit=await open({path:'/forecast/2026-11-26'});await ready(missingAudit.page);
  await missingAudit.page.locator('.outlook-technical > summary').click();
  assert.match(await missingAudit.page.locator('.outlook-model-info').innerText(),/Candidate comparison was not recorded/);
  await missingAudit.page.close();
  checks.push({savedModelSelection:true,baselineAndCatBoostDistinguished:true,originalSelectionReused:true,auditMobile:true});
  const utcAudit=await open({calendar:{today:'2026-11-29',tomorrow:'2026-11-30',timezone:'UTC',refresh_at:'2026-11-30T00:00:00Z',runs:metadata}});await ready(utcAudit.page);
  await utcAudit.page.locator('.outlook-technical > summary').click();
  assert.match(await utcAudit.page.locator('.outlook-model-info').innerText(),/Published:.*UTC/);
  await utcAudit.page.close();
  const reviewChecks={};
  for(const [key,path] of [['missingAlias','/history?run=missing'],['missingEncoded','/forecast/2026-11-26?run=missing&category=Illegal%20Parking']]) {
   const sample=await open({path});await sample.page.getByText(/requested forecast version/).waitFor();
   reviewChecks[key]=new URL(sample.page.url()).pathname+new URL(sample.page.url()).search;await sample.page.close();
  }
  const onlyRecent=await open({path:'/history',calendar:{today:'2026-11-29',tomorrow:'2026-11-30',timezone:'America/New_York',refresh_at:'2026-11-30T00:00:00-05:00',runs:metadata.filter(r=>r.target_date>='2026-11-29')}});await ready(onlyRecent.page);
  reviewChecks.historyDefault=await onlyRecent.page.locator('.outlook-date').getAttribute('data-date');await onlyRecent.page.close();
  const rollover=await open({path:'/forecast/2026-11-26'});await ready(rollover.page);
  await rollover.page.locator('.outlook-date').click();await rollover.page.getByRole('button',{name:'Previous month',exact:true}).click();
  rollover.config.calendar={...rollover.config.calendar,today:'2026-11-30',tomorrow:'2026-12-01',refresh_at:'2026-12-01T00:00:00-05:00'};
  rollover.config.calendarDelay=300;
  const startedRefresh=rollover.page.waitForRequest(r=>new URL(r.url()).pathname==='/api/forecast-calendar');
  const refreshedResponse=rollover.page.waitForResponse(r=>new URL(r.url()).pathname==='/api/forecast-calendar');
  await rollover.page.evaluate(()=>{window.setOutlookClock('2026-11-30T05:00:00.010Z');window.dispatchEvent(new Event('focus'));});
  await startedRefresh;
  reviewChecks.popupDuringRefresh=await rollover.page.locator('#history-calendar').isVisible();
  reviewChecks.monthDisabledDuringRefresh=await rollover.page.getByRole('button',{name:'Previous month',exact:true,includeHidden:true}).isDisabled();
  await refreshedResponse;await ready(rollover.page);
  reviewChecks.popupAfterRefresh=await rollover.page.locator('#history-calendar').isVisible();
  reviewChecks.monthAfterRefresh=await rollover.page.locator('.outlook-calendar-month').innerText();
  reviewChecks.focusAfterRefresh=await rollover.page.evaluate(()=>document.activeElement.getAttribute('aria-label'));
  await rollover.page.close();
  const failedRollover=await open({path:'/forecast/2026-11-26'});await ready(failedRollover.page);await failedRollover.page.locator('.outlook-date').click();
  failedRollover.config.calendarError=true;
  await failedRollover.page.evaluate(()=>{window.setOutlookClock('2026-11-30T05:00:00.010Z');window.dispatchEvent(new Event('focus'));});
  await failedRollover.page.getByText('Unable to refresh forecasts. Try again.',{exact:true}).waitFor();
  reviewChecks.failureFocus=await failedRollover.page.locator('.outlook-retry').evaluate(n=>n===document.activeElement);await failedRollover.page.close();
  assert.deepEqual(reviewChecks,{missingAlias:'/history?run=missing',missingEncoded:'/forecast/2026-11-26?run=missing&category=Illegal%20Parking',historyDefault:'2026-11-29',popupDuringRefresh:true,monthDisabledDuringRefresh:true,popupAfterRefresh:true,monthAfterRefresh:'October 2026',focusAfterRefresh:'Previous month',failureFocus:true});
  checks.push({unavailableAddressPreserved:true,historyPrefersToday:true,openCalendarMidnightRefresh:true});
  const linked = await open({path:'/forecast/2026-11-26?borough=BRONX&category=Illegal+Parking&run=fixture-26',savedBorough:'QUEENS'});
  const linkPage = linked.page;await ready(linkPage);
  assert.equal(await linkPage.getByRole('button',{name:'History',exact:true}).getAttribute('aria-pressed'),'true');
  assert.equal(await linkPage.locator('.outlook-borough').inputValue(),'BRONX');
  assert.equal(await linkPage.locator('.outlook-date').getAttribute('data-date'),'2026-11-26');
  assert.equal(await linkPage.locator('.outlook-total').innerText(),'33');
  assert.equal(await linkPage.locator('.outlook-category-panel tbody tr').count(),1);
  await linkPage.locator('.outlook-borough').selectOption('QUEENS');await ready(linkPage);
  assert.equal(new URL(linkPage.url()).searchParams.get('borough'),'QUEENS');
  await chooseDate(linkPage,'2026-11-25');await ready(linkPage);
  assert.equal(new URL(linkPage.url()).pathname,'/forecast/2026-11-25');
  assert.equal(new URL(linkPage.url()).searchParams.has('run'),false);
  await linkPage.goBack();await ready(linkPage);
  assert.equal(await linkPage.locator('.outlook-date').getAttribute('data-date'),'2026-11-26');
  assert.equal(new URL(linkPage.url()).searchParams.get('run'),'fixture-26');
  await linkPage.goBack();await ready(linkPage);
  assert.equal(await linkPage.locator('.outlook-borough').inputValue(),'BRONX');
  await linkPage.goForward();await ready(linkPage);await linkPage.reload();await ready(linkPage);
  assert.equal(await linkPage.locator('.outlook-borough').inputValue(),'QUEENS');
  assert.equal(await linkPage.locator('.outlook-total').innerText(),'123');
  await linkPage.locator('.outlook-date').click();
  await linkPage.locator('.outlook-calendar-tomorrow').click();await ready(linkPage);
  assert.equal(new URL(linkPage.url()).pathname,'/forecast/2026-11-30');
  assert.equal(await linkPage.locator('.outlook-period').innerText(),'Forecast for tomorrow');
  assert.equal(await linkPage.locator('.outlook-history-map').evaluate(n=>n.open),true);
  assert.equal(await linkPage.locator('.outlook-context-value').innerText(),'N/A');
  await linkPage.locator('.outlook-date').click();
  await linkPage.screenshot({path:'artifacts/routes-calendar-tomorrow.png'});
  await linkPage.keyboard.press('Escape');
  linked.config.calendar={...linked.config.calendar,today:'2026-11-30',tomorrow:'2026-12-01',refresh_at:'2026-12-01T00:00:00-05:00'};
  const refreshResponse=linkPage.waitForResponse(r=>new URL(r.url()).pathname==='/api/forecast-calendar');
  await linkPage.evaluate(()=>{const now=Date.now;Date.now=()=>now()+61000;window.dispatchEvent(new Event('focus'));});
  await refreshResponse;await ready(linkPage);
  assert.equal(new URL(linkPage.url()).pathname,'/forecast/2026-11-30');
  assert.equal(await linkPage.locator('.outlook-period').innerText(),'Today’s forecast');
  await linkPage.getByRole('button',{name:'Tomorrow',exact:true}).click();
  await linkPage.locator('.outlook-publication').waitFor();await ready(linkPage);
  assert.equal(new URL(linkPage.url()).pathname,'/tomorrow');
  await linkPage.goBack();await ready(linkPage);
  assert.equal(await linkPage.locator('.outlook-date').getAttribute('data-date'),'2026-11-30');
  await linkPage.locator('.outlook-date').click();
  assert.equal(await linkPage.locator('.outlook-calendar-tomorrow').isDisabled(),true);
  await linkPage.close();
  for(const [path, message] of [['/forecast/2026-11-01','No published forecast'],['/forecast/2026-02-31','invalid date'],['/forecast/2026-11-26?run=nonexistent','requested forecast version']]) {
   const absent=await open({path});await absent.page.getByText(new RegExp(message)).waitFor();
   assert.equal(await absent.page.locator('.outlook-view').isVisible(),false);
   assert.equal(new URL(absent.page.url()).pathname+new URL(absent.page.url()).search,path);
   await absent.page.close();
  }
  const pendingRoute=await open({path:'/forecast/2026-11-26',delays:{'fixture-25':700}});await ready(pendingRoute.page);
  await chooseDate(pendingRoute.page,'2026-11-25');await pendingRoute.page.goBack();await ready(pendingRoute.page);await pendingRoute.page.waitForTimeout(800);
  assert.equal(await pendingRoute.page.locator('.outlook-date').getAttribute('data-date'),'2026-11-26');
  assert.equal(await pendingRoute.page.locator('.outlook-total').innerText(),fmt(runAt('2026-11-26').forecast_total));
  await pendingRoute.page.close();
  const allCityLink=await open({path:'/tomorrow',savedBorough:'BRONX'});await ready(allCityLink.page);
  assert.equal(await allCityLink.page.locator('.outlook-borough').inputValue(),'');await allCityLink.page.close();
  const emptyVersion=await open({path:'/history?run=missing',calendar:{today:'2026-11-29',tomorrow:'2026-11-30',timezone:'America/New_York',refresh_at:'2026-11-30T00:00:00-05:00',runs:[]}});
  await emptyVersion.page.getByText(/requested forecast version/).waitFor();
  assert.equal(await emptyVersion.page.locator('.outlook-view').isVisible(),false);await emptyVersion.page.close();
  checks.push({sharedRoutesAndReload:true,backForwardAndCancellation:true,explicitUnavailableLinks:true,tomorrowInHistory:true,fixedDateSurvivesRollover:true});
  const refreshedPicker = await open();const pickerPage = refreshedPicker.page;await ready(pickerPage);
  await pickerPage.getByRole('button', {name:'History',exact:true}).click();await ready(pickerPage);
  await pickerPage.locator('.outlook-date').click();await pickerPage.keyboard.press('ArrowLeft');
  const refreshPicker = async () => {
   const response = pickerPage.waitForResponse(r => new URL(r.url()).pathname === '/api/forecast-calendar');
   await pickerPage.evaluate(() => { const now=Date.now;Date.now=()=>now()+61000;window.dispatchEvent(new Event('focus')); });
   await response;await ready(pickerPage);
  };
  await refreshPicker();
  const unchangedFocus = await pickerPage.evaluate(() => document.activeElement.dataset.date || null);
  // A newly published day also requires the grid to retain the user's focused day.
  refreshedPicker.config.calendar = {...refreshedPicker.config.calendar, runs:[...metadata, {run_id:'additional-day',target_date:'2026-11-22',issued_at:'2026-11-21T15:00:00Z'}]};
  await refreshPicker();
  const changedFocus = await pickerPage.evaluate(() => document.activeElement.dataset.date || null);
  await pickerPage.keyboard.press('Enter');await ready(pickerPage);
  assert.deepEqual({unchangedFocus,changedFocus,selected:await pickerPage.locator('.outlook-date').getAttribute('data-date'),
   namedDate:await pickerPage.getByRole('button',{name:'Historical forecast date: Friday, November 27, 2026',exact:true}).count()},
   {unchangedFocus:'2026-11-27',changedFocus:'2026-11-27',selected:'2026-11-27',namedDate:1});
  checks.push({calendarRefreshPreservesFocus:true,calendarSelectedDateAccessible:true});await pickerPage.close();
  const historyView = await open();const historyPage = historyView.page;await ready(historyPage);
  await historyPage.getByRole('button', { name: 'History', exact: true }).click();await ready(historyPage);
  assert.equal(await historyPage.locator('.outlook-date').evaluate(n => n.tagName), 'BUTTON');
  assert.equal(await historyPage.locator('.outlook-history-map').evaluate(n => n.open), true);
  assert.equal(await historyPage.locator('.outlook-history-map').evaluate(n => n.nextElementSibling.classList.contains('outlook-section-head')), true);
  await historyPage.locator('.outlook-date').click();
  assert.equal(await historyPage.locator('.outlook-calendar-month').innerText(), 'November 2026');
  const available = historyPage.locator('.outlook-calendar-day[data-date="2026-11-26"]');
  assert.equal(await available.isEnabled(), true);
  assert.equal(await available.evaluate(n => getComputedStyle(n).backgroundColor), 'rgb(255, 234, 209)');
  assert.equal(await historyPage.locator('.outlook-calendar-day[data-date="2026-11-22"]').isDisabled(), true);
  assert.equal(await historyPage.locator('.outlook-calendar-day[data-date="2026-11-30"]').isEnabled(), true);
  await historyPage.getByRole('button', { name: 'Next month', exact: true }).click();
  await historyPage.getByRole('button', { name: 'Next month', exact: true }).click();
  assert.equal(await historyPage.locator('.outlook-calendar-month').innerText(), 'January 2027');
  await historyPage.getByRole('button', { name: 'Previous month', exact: true }).click();
  assert.equal(await historyPage.locator('.outlook-calendar-month').innerText(), 'December 2026');
  await historyPage.keyboard.press('Escape');
  assert.equal(await historyPage.locator('#history-calendar').isVisible(), false);
  assert.equal(await historyPage.locator('.outlook-date').evaluate(n => n === document.activeElement), true);
  await chooseDate(historyPage, '2026-11-26');await ready(historyPage);
  assert.equal(await historyPage.locator('#forecast-map').isVisible(), true);
  assert.equal(await historyPage.locator('#forecast-map .at-date').isVisible(), false);
  await historyPage.locator('.at-type-select').selectOption('Illegal Parking');await ready(historyPage);
  const parking = runAt('2026-11-26').forecasts.filter(r => r.complaint_type_group === 'Illegal Parking');
  assert.equal(await historyPage.locator('.outlook-category-panel tbody tr').count(), 1);
  assert.equal(await historyPage.locator('.outlook-total').innerText(), fmt(parking.reduce((n, r) => n + r.y_pred, 0)));
  assert.equal(await historyPage.locator('.at-total').innerText(), await historyPage.locator('.outlook-total').innerText());
  assert.equal(await historyPage.locator('.at-reference-value').innerText(), fmt(parking.reduce((n, r) => n + r.observed_count, 0)));
  await historyPage.locator('.at-map-label').filter({hasText:'Queens'}).click();await ready(historyPage);
  assert.equal(await historyPage.locator('.outlook-category-panel td:nth-child(2) .outlook-cell-value').innerText(), fmt(parking.find(r => r.borough === 'QUEENS').y_pred));
  await chooseDate(historyPage, '2026-11-28');await ready(historyPage);
  assert.equal(await historyPage.locator('.outlook-history-map').evaluate(n => n.open), true);
  assert.ok((await historyPage.locator('.at-reference-note').innerText()).includes('Provisional'));
  assert.equal(await historyPage.locator('.at-reference-value').innerText(), fmt(runAt('2026-11-28').forecasts.find(r => r.borough === 'QUEENS' && r.complaint_type_group === 'Illegal Parking').observed_count));
  await historyPage.locator('.outlook-history-map > summary').click();
  await historyPage.locator('.outlook-category-reset').click();await ready(historyPage);
  assert.equal(await historyPage.locator('.outlook-category-panel tbody tr').count(), 6);
  assert.equal(await historyPage.locator('.outlook-history-map').evaluate(n=>n.open),false);
  await historyPage.locator('.outlook-history-map > summary').click();
  await historyPage.screenshot({path:'artifacts/history-map-desktop.png',fullPage:true});
  for (const width of [320, 390, 768, 1280]) {
   await historyPage.setViewportSize({width,height:900});
   assert.equal(await historyPage.evaluate(() => document.documentElement.scrollWidth), width);
   await historyPage.locator('.outlook-date').click();
   const bounds = await historyPage.locator('#history-calendar').boundingBox();
   assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
   if (width === 390) await historyPage.screenshot({path:'artifacts/history-calendar-mobile.png'});
   await historyPage.keyboard.press('Escape');
  }
  await historyPage.setViewportSize({width:390,height:844});
  await historyPage.screenshot({path:'artifacts/history-map-mobile.png',fullPage:true});
  await historyPage.emulateMedia({colorScheme:'dark'});
  await historyPage.locator('.outlook-date').click();
  assert.equal(await historyPage.locator('.outlook-calendar-day[data-date="2026-11-26"]').evaluate(n => getComputedStyle(n).backgroundColor), 'rgb(104, 64, 26)');
  await historyPage.screenshot({path:'artifacts/history-calendar-dark.png'});
  await historyPage.mouse.click(5, 5);
  assert.equal(await historyPage.locator('#history-calendar').isVisible(), false);
  await historyPage.emulateMedia({colorScheme:'light'});
  await chooseDate(historyPage, '2026-11-23');await ready(historyPage);
  await historyPage.locator('.outlook-technical > summary').click();
  const historicalVersion = runs.find(r => r.run_id === 'fixture-23-older');
  await historyPage.locator('.outlook-version select').selectOption(historicalVersion.run_id);await ready(historyPage);
  assert.equal(await historyPage.locator('.at-total').innerText(), fmt(historicalVersion.forecasts.filter(r => r.borough === 'QUEENS').reduce((n, r) => n + r.y_pred, 0)));
  assert.equal(await historyPage.locator('.at-total').innerText(), await historyPage.locator('.outlook-total').innerText());
  await chooseDate(historyPage, '2026-11-28');await ready(historyPage);
  await historyPage.locator('.outlook-date').click();
  await historyPage.keyboard.press('ArrowLeft');await historyPage.keyboard.press('Enter');await ready(historyPage);
  assert.equal(await historyPage.locator('.outlook-date').getAttribute('data-date'), '2026-11-27');
  await historyPage.getByRole('button', { name: 'Tomorrow', exact: true }).click();await ready(historyPage);
  assert.equal(await historyPage.locator('.at-date').isVisible(), true);
  assert.equal(await historyPage.locator('.outlook-history-map').isVisible(), false);
  checks.push({historyMapSharedFilters:true,calendarOrangeDates:true,calendarYearTransition:true,calendarKeyboardAndMobile:true});
  await historyPage.close();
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
  assert.equal(await page.locator('#forecast-map').isVisible(), true);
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
  assert.equal(await page.locator('.outlook-tomorrow-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(future.forecast_total));
  assert.equal(await page.locator('.outlook-tomorrow-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(reference.observed_total));
  assert.equal(await page.locator('.at-category:visible').count(), 6);
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), false);
  await page.screenshot({ path: 'artifacts/outlook-desktop.png', fullPage: true });
  for (const borough of ['', 'BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND', 'UNKNOWN']) {
   await page.locator('.outlook-borough').selectOption(borough);await ready(page);
   const selected = future.forecasts.filter(f => !borough || f.borough === borough);
   assert.equal(await page.locator('.outlook-tomorrow-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(selected.reduce((sum, f) => sum + f.y_pred, 0)));
   assert.equal(await page.locator('.outlook-full-results .outlook-full-table tbody tr').count(), 36);
  }
  await page.locator('.outlook-borough').selectOption('QUEENS');await ready(page);
  await page.reload();await ready(page);assert.equal(await page.locator('.outlook-borough').inputValue(), 'QUEENS');
  await page.getByRole('button', { name: 'History', exact: true }).click();await ready(page);
  assert.equal(await page.locator('.outlook-borough').inputValue(), 'QUEENS');
  await page.locator('.outlook-borough').selectOption('');await ready(page);
  await chooseDate(page, '2026-11-26');await ready(page);
  await page.locator('.outlook-full-title').click();
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), true);
  assert.equal(await page.locator('.outlook-tomorrow-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(runAt('2026-11-26').forecast_total));
  assert.equal(await page.locator('.outlook-tomorrow-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(runAt('2026-11-26').observed_total));
  await chooseDate(page, '2026-11-23');await ready(page);
  assert.equal(await page.locator('.outlook-full-results').evaluate(n => n.open), false);
  await page.locator('.outlook-technical > summary').click();
  const older = metadata.filter(m => m.target_date === '2026-11-23')[1];
  await page.locator('.outlook-version select').selectOption(older.run_id);await ready(page);
  assert.ok((await page.locator('.outlook-model-info').innerText()).includes(older.run_id));
  assert.equal(await page.locator('.outlook-tomorrow-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(runs.find(r => r.run_id === older.run_id).forecast_total));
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
  assert.equal(await page.locator('.outlook-history-map').evaluate(n=>n.open),true);
  await page.locator('.at-type-select').selectOption('Illegal Parking');await ready(page);
  await chooseDate(page, '2026-11-26');
  await chooseDate(page, '2026-11-25');await ready(page);
  await page.waitForTimeout(800);
  const latestParking = runAt('2026-11-25').forecasts.filter(r => r.complaint_type_group === 'Illegal Parking').reduce((n,r) => n + r.y_pred, 0);
  assert.equal(await page.locator('.outlook-total').innerText(), fmt(latestParking));
  assert.equal(await page.locator('.at-total').innerText(), fmt(latestParking));
  assert.equal(await page.locator('.outlook-category-panel tbody tr').count(), 1);
  checks.push({ racingDates: true, racingHistoryMapAndTable: true });

  await page.getByRole('button', { name: 'Tomorrow', exact: true }).click();await ready(page);
  config.calendar = { ...config.calendar, today: '2026-11-30', tomorrow: '2026-12-01', refresh_at: '2026-12-01T00:00:00-05:00' };
  await page.evaluate(() => { const now = Date.now;Date.now = () => now() + 61000;window.dispatchEvent(new Event('focus')); });
  await page.locator('.outlook-publication').waitFor();await ready(page);
  assert.equal(await page.locator('.outlook-next-date').getAttribute('datetime'),'2026-12-01');
  assert.equal(await page.locator('.at-date-label').getAttribute('datetime'),'2026-11-30');
  assert.match(await page.locator('.at-date').innerText(),/Today’s forecast|Previous forecast/);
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
   await rollover.page.locator('.outlook-publication').waitFor();await ready(rollover.page);
   assert.equal(await rollover.page.locator('.outlook-next-date').getAttribute('datetime'),'2026-12-01');
   assert.equal(await rollover.page.locator('.at-date-label').getAttribute('datetime'),'2026-11-30');
   assert.match(await rollover.page.locator('.at-date').innerText(),/Today’s forecast|Previous forecast/);
   checks.push({ midnightTrigger: trigger });await rollover.page.close();
  }

  const optional = await open({ failed: new Set([reference.run_id, runAt('2026-11-16').run_id, runAt('2026-11-09').run_id, runAt('2026-11-02').run_id]) });await ready(optional.page);
  assert.equal(await optional.page.locator('.outlook-tomorrow-map .at-total:visible, .outlook-classic:visible .outlook-total').innerText(), fmt(future.forecast_total));
  assert.ok((await optional.page.locator('.outlook-tomorrow-map .at-reference-note:visible, .outlook-classic:visible .outlook-context-note').innerText()).includes('unavailable'));
  optional.config.failed.clear();await optional.page.locator('.outlook-retry').click();await ready(optional.page);
  assert.equal(await optional.page.locator('.outlook-tomorrow-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(reference.observed_total));
  checks.push({ comparisonFailureAndRecovery: true });await optional.page.close();

  for (const failedDate of ['2026-11-23', '2026-11-09']) {
   const partial = await open({ failed: new Set([runAt(failedDate).run_id]) });await ready(partial.page);
   const expected = runAt(failedDate === '2026-11-23' ? '2026-11-16' : '2026-11-23');
   assert.equal(await partial.page.locator('.outlook-tomorrow-map .at-reference-value:visible, .outlook-classic:visible .outlook-context-value').innerText(), fmt(expected.observed_total));
   assert.ok((await partial.page.locator('.outlook-tomorrow-map .at-reference-label:visible, .outlook-classic:visible .outlook-context-label').innerText()).includes('Available checked Monday'));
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
  await empty.page.locator('.outlook-publication').waitFor();
  assert.equal(await empty.page.locator('.outlook-retry').isVisible(),false);
  assert.equal(await empty.page.locator('.outlook-view').isVisible(),false);
  await empty.page.getByRole('button', { name: 'History', exact: true }).click();
  await empty.page.getByText('No published forecasts are available.', { exact: true }).waitFor();
  assert.equal(await empty.page.locator('.outlook-date').isDisabled(), true);
  checks.push({ emptyCalendar: true });await empty.page.close();
  const firstDay = await open({ calendar: { today: '2026-11-29', tomorrow: '2026-11-30', timezone: 'America/New_York', refresh_at: '2026-11-30T00:00:00-05:00', runs: [metadata[0]] }, delays: { [future.run_id]: 600 } });
  await firstDay.page.getByText('Loading forecast…', { exact: true }).waitFor();
  await firstDay.page.getByRole('button', { name: 'History', exact: true }).click();
  await ready(firstDay.page);
  assert.equal(await firstDay.page.locator('.outlook-period').innerText(), 'Forecast for tomorrow');
  assert.equal(new URL(firstDay.page.url()).pathname, '/forecast/2026-11-30');
  assert.equal(await firstDay.page.locator('#forecast-app').getAttribute('aria-busy'), 'false');
  checks.push({ tomorrowOnlyHistoryDuringPendingLoad: true });await firstDay.page.close();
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
   assert.equal(await row.locator('td').nth(2).locator('.outlook-cell-value').textContent(), 'N/A');
  }
  assert.equal(await corrupt.page.locator('#forecast-map .at-total').innerText(), 'N/A');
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
