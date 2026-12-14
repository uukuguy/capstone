import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { dropLoadRetry, isTextEntry, noteLoadRetry, pickLandingFocus, takeLoadRetry, type FocusCandidate } from '../src/app/load-retry.ts';

function element(tagName: string, options: { type?: string; editable?: boolean; drawn?: boolean; inside?: string } = {}): FocusCandidate & { name: string } {
  return {
    name: `${tagName}${options.type ? `[${options.type}]` : ''}`,
    tagName: tagName.toUpperCase(),
    isContentEditable: options.editable === true,
    getAttribute: (name) => (name === 'type' ? (options.type ?? null) : null),
    closest: (selector) => (options.inside !== undefined && selector.includes(options.inside) ? {} : null),
    getClientRects: () => ({ length: options.drawn === false ? 0 : 1 }),
  };
}

describe('focus after a retried load', () => {
  it('tells text fields from other controls', () => {
    assert.equal(isTextEntry(element('input')), true);
    assert.equal(isTextEntry(element('input', { type: 'search' })), true);
    assert.equal(isTextEntry(element('input', { type: 'checkbox' })), false);
    assert.equal(isTextEntry(element('input', { type: 'RANGE' })), false);
    assert.equal(isTextEntry(element('textarea')), true);
    assert.equal(isTextEntry(element('select')), true);
    assert.equal(isTextEntry(element('div', { editable: true })), true);
    assert.equal(isTextEntry(element('button')), false);
    assert.equal(isTextEntry(element('a')), false);
  });

  it('lands on the first drawn control that is not a text field, outside inert and hidden parts', () => {
    const picked = pickLandingFocus([
      element('button', { drawn: false }),
      element('input'),
      element('button', { inside: 'inert' }),
      element('a', { inside: 'aria-hidden' }),
      element('select'),
      element('input', { type: 'radio' }),
      element('button'),
    ]);
    assert.equal(picked?.name, 'input[radio]');
    assert.equal(pickLandingFocus([element('textarea'), element('a', { drawn: false })]), null);
  });

  it('keeps one noted retry until it is taken or dropped', () => {
    assert.equal(takeLoadRetry(), null);
    noteLoadRetry(true);
    noteLoadRetry(false);
    assert.deepEqual(takeLoadRetry(), { hadFocus: true });
    assert.equal(takeLoadRetry(), null);
    noteLoadRetry(false);
    dropLoadRetry();
    assert.equal(takeLoadRetry(), null);
  });
});
