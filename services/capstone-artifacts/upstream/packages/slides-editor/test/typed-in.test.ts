import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { keepsOwnUndo, takesTyping } from '../src/lib/typed-in.ts';

const input = (type?: string) => ({ tagName: 'INPUT', type });

describe('fields that keep their own undo', () => {
  it('counts text areas, editable text and text-like inputs as typing', () => {
    assert.equal(takesTyping({ tagName: 'TEXTAREA' }), true);
    assert.equal(takesTyping({ tagName: 'DIV', isContentEditable: true }), true);
    for (const type of [undefined, 'text', 'number', 'search', 'email', 'url', 'password', 'TEXT']) assert.equal(takesTyping(input(type)), true, String(type));
  });

  it('leaves controls without text to the deck', () => {
    for (const type of ['range', 'checkbox', 'radio', 'button', 'submit', 'reset', 'color', 'file', 'image', 'Checkbox']) {
      assert.equal(takesTyping(input(type)), false, type);
      assert.equal(keepsOwnUndo(input(type)), false, type);
    }
    assert.equal(keepsOwnUndo({ tagName: 'BUTTON' }), false);
    assert.equal(keepsOwnUndo(null), false);
  });

  it('keeps undo in a select without calling it typing', () => {
    assert.equal(takesTyping({ tagName: 'SELECT' }), false);
    assert.equal(keepsOwnUndo({ tagName: 'SELECT' }), true);
  });
});
