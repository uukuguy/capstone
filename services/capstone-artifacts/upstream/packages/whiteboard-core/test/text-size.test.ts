import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { checkBoardDocuments } from '../src/check.ts';
import { normalizeElement } from '../src/normalize.ts';
import { normalizeBoardTextSize, textStyleForSize, type BoardElement } from '../src/schema.ts';
import { tableFontSize, type TableData } from '../src/table.ts';

const sizeOf = (element: BoardElement | undefined): unknown => (element !== undefined && 'size' in element ? element.size : 'no size');

const docs = (element: Record<string, unknown>) =>
  new Map<string, Record<string, unknown>>([
    ['board/meta', { v: 1, title: 'Board', order: [element.id] }],
    [`elements/${String(element.id)}`, element],
  ]);

const sizeErrors = (element: Record<string, unknown>) =>
  checkBoardDocuments(docs(element))
    .filter((finding) => finding.level === 'error' && finding.message.includes('"size"'))
    .map((finding) => finding.message);

describe('pixel text sizes', () => {
  it('rounds a pixel size and keeps it from 8 to 400', () => {
    assert.equal(normalizeBoardTextSize(31), 31);
    assert.equal(normalizeBoardTextSize(30.6), 31);
    assert.equal(normalizeBoardTextSize(8), 8);
    assert.equal(normalizeBoardTextSize(400), 400);
    assert.equal(normalizeBoardTextSize(7.4), undefined);
    assert.equal(normalizeBoardTextSize(401), undefined);
    assert.equal(normalizeBoardTextSize(Number.NaN), undefined);
    assert.equal(normalizeBoardTextSize(Number.POSITIVE_INFINITY), undefined);
  });

  it('stores a pixel size that matches a named size by its name', () => {
    assert.equal(normalizeBoardTextSize(16), 'body');
    assert.equal(normalizeBoardTextSize(48), 'title');
    assert.equal(normalizeBoardTextSize('large'), 'large');
    assert.equal(normalizeBoardTextSize('medium'), undefined);
    assert.equal(normalizeBoardTextSize('16'), undefined);
  });

  it('takes the weight of the largest named size at or below it', () => {
    assert.deepEqual(textStyleForSize(31), { px: 31, weight: 500, bold: 700 });
    assert.deepEqual(textStyleForSize(60), { px: 60, weight: 500, bold: 600 });
    assert.deepEqual(textStyleForSize(10), { px: 10, weight: 400, bold: 700 }, 'below small: small');
    assert.equal(textStyleForSize('huge').px, 96);
  });

  it('keeps a pixel size on texts, notes, shapes and tables', () => {
    assert.equal(sizeOf(normalizeElement({ type: 'text', id: 't1', x: 0, y: 0, text: 'Hi', size: 31 })), 31);
    assert.equal(sizeOf(normalizeElement({ type: 'text', id: 't1', x: 0, y: 0, text: 'Hi', size: 500 })), 'body', 'out of range: the default');
    assert.equal(sizeOf(normalizeElement({ type: 'note', id: 'n1', x: 0, y: 0, text: 'Hi', size: 22 })), 22);
    assert.equal(sizeOf(normalizeElement({ type: 'shape', id: 's1', x: 0, y: 0, w: 100, h: 60, size: 3 })), 'no size', 'out of range: dropped');
    const table: TableData = { rows: {}, cols: {}, size: 20 };
    assert.equal(tableFontSize(table), 20);
  });

  it('checks a size: a name, or a pixel size from 8 to 400 on items with text', () => {
    assert.deepEqual(sizeErrors({ type: 'text', id: 't1', x: 0, y: 0, text: 'Hi', size: 31 }), []);
    assert.deepEqual(sizeErrors({ type: 'note', id: 'n1', x: 0, y: 0, text: 'Hi', size: 'title' }), []);
    const [message] = sizeErrors({ type: 'text', id: 't1', x: 0, y: 0, text: 'Hi', size: 7 });
    assert.match(message ?? '', /size is one of small, body, large, title, huge, or a pixel size from 8 to 400/);
    assert.equal(sizeErrors({ type: 'shape', id: 's1', x: 0, y: 0, w: 100, h: 60, size: 'giant' }).length, 1);
  });
});
