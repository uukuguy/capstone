import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { cellAfterChange, clampCell } from '../src/lib/cell-reentry.ts';

describe('the cell typing goes back to after a row or column command', () => {
  it('follows the text down after a row inserted above, and right after a column inserted left', () => {
    assert.deepEqual(cellAfterChange([1, 1], 'addRow', 1, { rows: 4, columns: 3 }), [2, 1]);
    assert.deepEqual(cellAfterChange([1, 1], 'addColumn', 1, { rows: 3, columns: 4 }), [1, 2]);
  });

  it('stays after a row inserted below or a column inserted right', () => {
    assert.deepEqual(cellAfterChange([1, 1], 'addRow', 2, { rows: 4, columns: 3 }), [1, 1]);
    assert.deepEqual(cellAfterChange([1, 1], 'addColumn', 2, { rows: 3, columns: 4 }), [1, 1]);
    assert.deepEqual(cellAfterChange([1, 1], 'addRow', undefined, { rows: 4, columns: 3 }), [1, 1]);
  });

  it('moves up or left when an earlier row or column goes, and keeps inside the table when its own goes', () => {
    assert.deepEqual(cellAfterChange([2, 2], 'removeRow', 0, { rows: 2, columns: 3 }), [1, 2]);
    assert.deepEqual(cellAfterChange([2, 2], 'removeColumn', 1, { rows: 3, columns: 2 }), [2, 1]);
    assert.deepEqual(cellAfterChange([2, 2], 'removeRow', 2, { rows: 2, columns: 3 }), [1, 2]);
    assert.deepEqual(cellAfterChange([1, 0], 'removeRow', 1, { rows: 3, columns: 3 }), [1, 0]);
    assert.deepEqual(cellAfterChange([2, 2], 'removeColumn', undefined, { rows: 3, columns: 2 }), [2, 1]);
  });

  it('clamps to the table', () => {
    assert.deepEqual(clampCell([5, -1], { rows: 3, columns: 2 }), [2, 0]);
  });
});
