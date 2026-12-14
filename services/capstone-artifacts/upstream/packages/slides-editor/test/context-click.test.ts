import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { isContextMenuKey, isMacControlClick } from '../src/lib/context-click.ts';

const key = (k: string, mods: { shift?: boolean; meta?: boolean; ctrl?: boolean; alt?: boolean } = {}) => ({
  key: k,
  shiftKey: Boolean(mods.shift),
  metaKey: Boolean(mods.meta),
  ctrlKey: Boolean(mods.ctrl),
  altKey: Boolean(mods.alt),
});

describe('keys that open a context menu', () => {
  it('takes the menu key and Shift+F10 only', () => {
    assert.equal(isContextMenuKey(key('ContextMenu')), true);
    assert.equal(isContextMenuKey(key('F10', { shift: true })), true);
    assert.equal(isContextMenuKey(key('F10')), false);
    assert.equal(isContextMenuKey(key('F10', { shift: true, ctrl: true })), false);
  });
});

describe('a Control-click on a Mac', () => {
  const press = (pointerType: string, ctrlKey = true, button = 0) => ({ pointerType, ctrlKey, button });

  it('counts for a mouse, and a pen without touch points', () => {
    assert.equal(isMacControlClick(press('mouse'), true, 5), true);
    assert.equal(isMacControlClick(press('pen'), true, 0), true);
    assert.equal(isMacControlClick(press('pen'), true, 5), false);
    assert.equal(isMacControlClick(press('touch'), true, 0), false);
  });

  it('is an ordinary click elsewhere, without Control, or with another button', () => {
    assert.equal(isMacControlClick(press('mouse'), false, 0), false);
    assert.equal(isMacControlClick(press('mouse', false), true, 0), false);
    assert.equal(isMacControlClick(press('mouse', true, 2), true, 0), false);
  });
});
