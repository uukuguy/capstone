import assert from 'node:assert/strict';
import { test } from 'node:test';
import { RAIL_HYSTERESIS, RAIL_MIN_WIDTH, railFits } from '../src/lib/narrow.ts';

test('the rail fits from 1024px on and hides at 1008px and under', () => {
  assert.equal(railFits(null, RAIL_MIN_WIDTH), true);
  assert.equal(railFits(false, 1400), true);
  assert.equal(railFits(true, RAIL_MIN_WIDTH - RAIL_HYSTERESIS), false);
  assert.equal(railFits(null, 600), false);
});

test('between the two lines the rail keeps its last answer', () => {
  assert.equal(railFits(true, 1015), true);
  assert.equal(railFits(false, 1015), false);
  assert.equal(railFits(null, 1015), false);
});
