import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { lineHeightPx, textAreaFit, typedDirection } from '../src/text-area.ts';

describe('typed text direction', () => {
  it('follows the first letter', () => {
    assert.equal(typedDirection('שלום world'), 'rtl');
    assert.equal(typedDirection('مرحبا'), 'rtl');
    assert.equal(typedDirection('hello שלום'), 'ltr');
    assert.equal(typedDirection('  12, (Ünder)'), 'ltr');
  });

  it('leaves the page direction while there is no letter', () => {
    assert.equal(typedDirection(''), undefined);
    assert.equal(typedDirection('123 - 456!'), undefined);
  });

  it('takes a direction mark met before any letter', () => {
    assert.equal(typedDirection('‏abc'), 'rtl');
    assert.equal(typedDirection('؜12 abc'), 'rtl');
    assert.equal(typedDirection('‎שלום'), 'ltr');
    assert.equal(typedDirection('abc‏'), 'ltr');
  });

  it('reads letters beyond the basic plane', () => {
    assert.equal(typedDirection('\u{10900}'), 'rtl');
    assert.equal(typedDirection('\u{1D400}'), 'ltr');
  });
});

describe('growing text field height', () => {
  const base = { lineHeight: 16, padding: 8, border: 2, borderBox: true, maxHeight: 128 };

  it('keeps at least its rows', () => {
    assert.deepEqual(textAreaFit({ ...base, scrollHeight: 24 }, 3), { height: 16 * 3 + 8 + 2, scrolls: false });
    assert.deepEqual(textAreaFit({ ...base, scrollHeight: 24 }, 0), { height: 16 + 8 + 2, scrolls: false });
  });

  it('grows with its text', () => {
    assert.deepEqual(textAreaFit({ ...base, scrollHeight: 6 * 16 + 8 }, 3), { height: 6 * 16 + 8 + 2, scrolls: false });
  });

  it('stops at its max-height and lets the text scroll', () => {
    assert.deepEqual(textAreaFit({ ...base, scrollHeight: 20 * 16 + 8 }, 3), { height: 128, scrolls: true });
    assert.deepEqual(textAreaFit({ ...base, scrollHeight: 400, maxHeight: Infinity }, 3), { height: 402, scrolls: false });
  });

  it('counts the content box alone when the height does', () => {
    const content = { ...base, borderBox: false, maxHeight: 96 };
    assert.deepEqual(textAreaFit({ ...content, scrollHeight: 24 }, 2), { height: 32, scrolls: false });
    assert.deepEqual(textAreaFit({ ...content, scrollHeight: 5 * 16 + 8 }, 2), { height: 80, scrolls: false });
    assert.deepEqual(textAreaFit({ ...content, scrollHeight: 9 * 16 + 8 }, 2), { height: 96, scrolls: true });
  });

  it('reads a computed line height, with normal as 1.2 em', () => {
    assert.equal(lineHeightPx('18px', '12px'), 18);
    assert.equal(lineHeightPx('normal', '10px'), 12);
    assert.equal(lineHeightPx('normal', ''), 19.2);
  });
});
