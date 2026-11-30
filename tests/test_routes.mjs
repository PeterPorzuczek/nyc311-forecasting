import test from 'node:test';
import assert from 'node:assert/strict';
import { parseRoute, routePath } from '../nyc311/frontend/routes.mjs';

test('rolling Tomorrow and fixed-date links stay distinct and retain explicit view state', () => {
  assert.deepEqual(parseRoute('/tomorrow', ''), {mode:'tomorrow',date:null,borough:'',category:'',version:null,rootEntry:false});
  const state = {mode:'history',date:'2026-11-30',borough:'BRONX',category:'Illegal Parking',version:'run #2'};
  const path = routePath(state);
  assert.equal(path, '/forecast/2026-11-30?borough=BRONX&category=Illegal+Parking&run=run+%232');
  const url = new URL(path, 'http://example.test');
  assert.deepEqual(parseRoute(url.pathname,url.search), {...state,rootEntry:false});
  assert.equal(routePath({...state,mode:'tomorrow',version:null}),'/tomorrow?borough=BRONX&category=Illegal+Parking');
});
test('root preference entry and History alias are explicit; valid leap dates work', () => {
  assert.equal(parseRoute('/','').rootEntry,true);
  assert.equal(parseRoute('/history','').mode,'history');
  assert.equal(parseRoute('/history','').date,null);
  assert.equal(parseRoute('/forecast/2028-02-29','').date,'2028-02-29');
});
test('invalid dates, unknown paths and invalid filters never select another forecast', () => {
  for(const path of ['/forecast/2026-02-29','/forecast/2026-11-31','/forecast/2026-13-01','/forecast/2026-1-1','/unknown']) assert.ok(parseRoute(path,'').error,path);
  for(const search of ['?borough=INVALID','?category=INVALID','?borough=BRONX&borough=QUEENS','?run=']) assert.ok(parseRoute('/tomorrow',search).error,search);
});
