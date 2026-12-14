import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { popoverTabTarget } from '../src/lib/popover-focus.ts';

describe('popover tab target', () => {
  it('wraps from the last to the first', () => {
    assert.equal(popoverTabTarget(3, 2, false), 0);
    assert.equal(popoverTabTarget(1, 0, false), 0);
  });

  it('wraps from the first, or from the popover itself, back to the last', () => {
    assert.equal(popoverTabTarget(3, 0, true), 2);
    assert.equal(popoverTabTarget(3, -1, true), 2);
  });

  it('leaves the steps in between to the browser', () => {
    assert.equal(popoverTabTarget(3, 0, false), null);
    assert.equal(popoverTabTarget(3, 1, true), null);
    assert.equal(popoverTabTarget(3, 1, false), null);
    assert.equal(popoverTabTarget(3, -1, false), null);
  });

  it('does nothing with nothing to focus', () => {
    assert.equal(popoverTabTarget(0, -1, false), null);
    assert.equal(popoverTabTarget(0, -1, true), null);
  });
});
