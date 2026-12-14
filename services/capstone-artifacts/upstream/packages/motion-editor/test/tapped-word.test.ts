import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isPlainTabKey, isWordTypingKey, tappedWord } from '../src/text/text-store.ts';

const key = (k: string, mods: Partial<Record<'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey', boolean>> = {}) => ({
  key: k,
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  shiftKey: false,
  ...mods,
});

test('a word tapped on the picture stays marked; one clicked is focused instead', () => {
  assert.equal(tappedWord({ asked: { id: 'w1', seq: 1, quiet: true } }), 'w1');
  assert.equal(tappedWord({ asked: { id: 'w1', seq: 2 } }), null);
  assert.equal(tappedWord({ asked: null }), null);
});

test('typing or moving the caret on a tapped word goes to its field; shortcuts and Space do not', () => {
  for (const k of ['a', 'Z', '7', 'é', 'Backspace', 'Delete', 'ArrowLeft', 'Home', 'End']) assert.equal(isWordTypingKey(key(k)), true, k);
  for (const k of [' ', 'Enter', 'Escape', 'Tab', 'Shift']) assert.equal(isWordTypingKey(key(k)), false, k);
  assert.equal(isWordTypingKey(key('c', { metaKey: true })), false);
  assert.equal(isWordTypingKey(key('c', { ctrlKey: true })), false);
  // AltGr comes as Ctrl+Alt and types a character.
  assert.equal(isWordTypingKey(key('@', { ctrlKey: true, altKey: true })), true);
  assert.equal(isPlainTabKey(key('Tab')), true);
  assert.equal(isPlainTabKey(key('Tab', { shiftKey: true })), false);
});
