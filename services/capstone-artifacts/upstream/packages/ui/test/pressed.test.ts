import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { ariaPressed } from '../src/pressed.ts';

describe('aria-pressed', () => {
  it('leaves it out on a popup button that is not pressed', () => {
    assert.equal(ariaPressed(false, 'menu'), undefined);
    assert.equal(ariaPressed(false, true), undefined);
    assert.equal(ariaPressed(false, 'dialog'), undefined);
  });
  it('keeps it on a toggle, and on a popup button that is pressed', () => {
    assert.equal(ariaPressed(false, undefined), false);
    assert.equal(ariaPressed(false, 'false'), false);
    assert.equal(ariaPressed(false, false), false);
    assert.equal(ariaPressed(true, 'menu'), true);
    assert.equal(ariaPressed(undefined, 'menu'), undefined);
  });
});
