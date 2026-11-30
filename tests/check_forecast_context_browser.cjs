const fs=require('node:fs');
const assert=require('node:assert/strict');
const engines=require(process.argv[2]);
const fixtures=require('./outlook_browser_fixture.cjs');
const categories=[...new Set(fixtures[0].forecasts.map(r=>r.complaint_type_group))];
const fmt=n=>n.toLocaleString('en-US');

(async()=>{
 const evidence=[];
 for(const engine of ['chromium','webkit']) {
  const browser=await engines[engine].launch({headless:true});
  try {
   for(const width of [320,390,1280]) {
    const page=await browser.newPage({viewport:{width,height:width===320?568:800}});
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    const current=structuredClone(fixtures[0]);
    current.model_audit={error_range:{method:'holdout_absolute_error_p80',days:28,from:'2026-10-24',through:'2026-11-20',horizon_days:3,
      scopes:[{borough:'',category:'',radius:450},{borough:'QUEENS',category:'HEAT/HOT WATER',radius:12}]}};
    const historical=structuredClone(fixtures.find(r=>r.target_date==='2026-11-26'));
    let accuracyFailed=false;
    await page.addInitScript(()=>{Date.now=()=>Date.parse('2026-11-30T12:00:00Z');});
    await page.route('http://nyc311.test/**',async route=>{
     const url=new URL(route.request().url());
     if(url.pathname==='/api/forecast-calendar') return route.fulfill({json:{today:'2026-11-30',tomorrow:'2026-12-01',timezone:'America/New_York',refresh_at:'2026-12-01T00:00:00-05:00',runs:[current,historical].map(({run_id,target_date,issued_at})=>({run_id,target_date,issued_at}))}});
     if(url.pathname==='/api/prediction-results') return route.fulfill({json:[current,historical].filter(r=>r.run_id===url.searchParams.get('run_id'))});
     if(url.pathname==='/api/forecast-accuracy') {
      if(url.searchParams.get('borough')==='BRONX') await new Promise(resolve=>setTimeout(resolve,450));
      if(accuracyFailed) return route.fulfill({status:503,body:'Unavailable'});
      const scoped=url.searchParams.get('borough')==='QUEENS';
      return route.fulfill({json:{days:4,pending_days:3,excluded_days:0,from:'2026-11-23',through:'2026-11-26',mae:scoped?5:20,wape:scoped?.1:.2,
       daily:[{date:'2026-11-26',run_id:historical.run_id,total_error:scoped?30:180}]}});
     }
     const file=url.pathname.endsWith('.mjs')||url.pathname.endsWith('.js')||url.pathname.endsWith('.css')?url.pathname.slice(1):'index.html';
     assert.match(file,/^[a-z-]+\.(mjs|js|css|html)$/);
     return route.fulfill({contentType:file.endsWith('.css')?'text/css':file.endsWith('.html')?'text/html':'text/javascript',body:fs.readFileSync('nyc311/frontend/'+file,'utf8')});
    });
    const ready=()=>page.waitForFunction(()=>document.querySelector('#forecast-app').getAttribute('aria-busy')==='false'&&!document.querySelector('.outlook-view').hidden);
    await page.goto('http://nyc311.test/tomorrow');await ready();
    assert.equal(await page.locator('.at-headline-count').innerText(),fmt(current.forecast_total));
    assert.match(await page.locator('.at-date>span').innerText(),/Today’s forecast/);
    const box=await page.locator('.at-headline-count').boundingBox();
    assert.ok(box.y>=0&&box.y+box.height<=page.viewportSize().height,`Count below fold: ${engine} ${width} ${JSON.stringify(box)}`);
    assert.match(await page.locator('.at-headline-range').innerText(),/Indicative range:/);
    assert.equal(await page.locator('.at-category[data-category="HEAT/HOT WATER"]').isVisible(),false);
    await page.screenshot({path:`artifacts/context-${engine}-${width}.png`});
    await page.locator('[data-mode="history"]').click();await ready();
    assert.match(await page.locator('.outlook-accuracy-summary').innerText(),/20.0%/);
    assert.match(await page.locator('.outlook-selected-error').innerText(),/Group WAPE:/);
    await page.locator('.at-location-select').selectOption('QUEENS');await ready();
    assert.match(await page.locator('.outlook-accuracy-summary').innerText(),/10.0%/);
    await page.locator('.outlook-accuracy-day').click();await ready();
    assert.equal(new URL(page.url()).searchParams.get('run'),historical.run_id);
    await page.screenshot({path:`artifacts/accuracy-${engine}-${width}.png`,fullPage:true});
    const delayed=page.waitForRequest(r=>r.url().includes('/api/forecast-accuracy?borough=BRONX'));
    await page.locator('.at-location-select').selectOption('BRONX');await delayed;
    await page.locator('.at-location-select').selectOption('MANHATTAN');await ready();
    await page.waitForTimeout(500);
    assert.match(await page.locator('.outlook-accuracy-scope').innerText(),/Manhattan/);
    assert.match(await page.locator('.outlook-accuracy-summary').innerText(),/20.0%/);
    const leaving=page.waitForRequest(r=>r.url().includes('/api/forecast-accuracy?borough=BRONX'));
    await page.locator('.at-location-select').selectOption('BRONX');await leaving;
    await page.locator('[data-mode="tomorrow"]').click();await ready();await page.waitForTimeout(500);
    assert.equal(await page.locator('.outlook-accuracy').isVisible(),false);
    assert.match(await page.locator('.at-date>span').innerText(),/Today’s forecast/);
    // The next normal cycle produces the extended category coverage.
    current.target_date='2026-12-01';current.issued_at='2026-11-30T16:00:00Z';
    current.category_keys=[...categories,'HEAT/HOT WATER'];
    current.forecasts.push(...['BRONX','BROOKLYN','MANHATTAN','QUEENS','STATEN ISLAND','UNKNOWN'].map(borough=>({borough,complaint_type_group:'HEAT/HOT WATER',y_pred:30,label_status:'unavailable'})));
    await page.goto('http://nyc311.test/tomorrow?borough=QUEENS&category=HEAT%2FHOT+WATER');await ready();
    assert.equal(await page.locator('.at-headline-count').innerText(),'30');
    assert.equal(await page.locator('.at-headline-range').innerText(),'Indicative range: 18 to 42');
    assert.equal(await page.locator('.at-category[data-category="HEAT/HOT WATER"]').isVisible(),true);
    const gap=await page.evaluate(()=>document.querySelector('.at-type-select').getBoundingClientRect().left-document.querySelector('.at-type-icon').getBoundingClientRect().right);
    assert.ok(gap>=8);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.goto('http://nyc311.test/forecast/2026-11-26?category=HEAT%2FHOT+WATER');await ready();
    assert.equal(await page.locator('.outlook-total').innerText(),'N/A');
    assert.match(await page.locator('.at-category-note').innerText(),/no separate forecast/);
    accuracyFailed=true;
    await page.goto('http://nyc311.test/forecast/2026-11-26');await ready();
    assert.match(await page.locator('.outlook-accuracy-summary').innerText(),/could not be loaded/);
    assert.equal(await page.locator('.outlook-total').innerText(),fmt(historical.forecast_total));
    assert.deepEqual(errors,[]);
    evidence.push({engine,width,headlineBottom:box.y+box.height,selectGap:gap});await page.close();
   }
  } finally {await browser.close();}
 }
 console.log(JSON.stringify(evidence,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
