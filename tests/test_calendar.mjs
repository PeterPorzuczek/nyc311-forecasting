import test from 'node:test';
import assert from 'node:assert/strict';
import { monthGrid, shiftMonth } from '../nyc311/frontend/calendar.mjs';

test('month navigation crosses years in both directions without day overflow', () => {
  assert.equal(shiftMonth('2026-12', 1), '2027-01');
  assert.equal(shiftMonth('2027-01', -1), '2026-12');
  assert.equal(shiftMonth('2026-11', 14), '2028-01');
});
test('Monday-first calendar includes leap day and complete week padding', () => {
  const days = monthGrid('2028-02');
  assert.equal(days[0], null);
  assert.equal(days[1], '2028-02-01');
  assert.equal(days.filter(Boolean).length, 29);
  assert.equal(days[29], '2028-02-29');
  assert.equal(days.length, 35);
  assert.equal(days.at(-1), null);
  assert.equal(monthGrid('2027-02').filter(Boolean).length, 28);
});
test('Sunday-start month uses six leading blanks and a six-week grid when needed', () => {
  const days = monthGrid('2026-11');
  assert.deepEqual(days.slice(0, 6), Array(6).fill(null));
  assert.equal(days[6], '2026-11-01');
  assert.equal(days[35], '2026-11-30');
  assert.equal(days.length, 42);
});
