import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { jsonValueDepth } from '../src/json.ts';

const nested = (levels: number): unknown => {
  let value: unknown = 1;
  for (let i = 0; i < levels; i++) value = { child: value };
  return value;
};

describe('the nesting depth of a JSON value', () => {
  it('counts the levels of a value within the limit', () => {
    assert.equal(jsonValueDepth(1), 0);
    assert.equal(jsonValueDepth({}), 1);
    assert.equal(jsonValueDepth([[1], { a: [2] }]), 3);
    assert.equal(jsonValueDepth(nested(5), 5), 5);
  });

  // 2026-12-01: a value nested far past the limit ran out of stack inside the check meant to refuse it.
  it('answers one past the limit for a value nested deeper, however deep', () => {
    assert.equal(jsonValueDepth(nested(6), 5), 6);
    assert.equal(jsonValueDepth(nested(200_000), 64), 65);
    assert.equal(jsonValueDepth([1, nested(200_000)], 64), 65);
  });
});
