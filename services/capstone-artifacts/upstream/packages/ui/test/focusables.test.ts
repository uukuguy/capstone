import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { fullyInView } from '../src/focusables.ts';

describe('fullyInView', () => {
  const box = { top: 100, bottom: 400 };

  it('takes an element wholly inside the box', () => {
    assert.equal(fullyInView({ top: 120, bottom: 150 }, box), true);
    assert.equal(fullyInView({ top: 100, bottom: 400 }, box), true);
  });

  it('allows half a pixel of rounding at either edge', () => {
    assert.equal(fullyInView({ top: 99.6, bottom: 130 }, box), true);
    assert.equal(fullyInView({ top: 370, bottom: 400.5 }, box), true);
  });

  it('refuses an element cut off at the top or the bottom', () => {
    assert.equal(fullyInView({ top: 99.4, bottom: 130 }, box), false);
    assert.equal(fullyInView({ top: 380, bottom: 401 }, box), false);
    assert.equal(fullyInView({ top: 500, bottom: 530 }, box), false);
  });
});
