import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { normalizeElement } from '../src/normalize.ts';
import { shownTurn } from '../src/schema.ts';

describe('shownTurn', () => {
  it("adds a note's tilt to its turn", () => {
    const note = normalizeElement({ type: 'note', id: 'n1', x: 0, y: 0, text: 'Hi', tilt: 2, turn: 10 });
    assert.equal(shownTurn(note), 12);
  });

  it('is the turn alone for other elements, and 0 for those that do not turn', () => {
    assert.equal(shownTurn(normalizeElement({ type: 'shape', id: 's1', x: 0, y: 0, w: 100, h: 60, turn: -15 })), -15);
    assert.equal(shownTurn(normalizeElement({ type: 'section', id: 'a1', x: 0, y: 0, w: 400, h: 300, turn: 30 })), 0);
    assert.equal(shownTurn(undefined), 0);
  });
});
