import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { findMenuShortcut, MENU_TREE_ATTRIBUTE, pressMenuShortcut, type MenuShortcutEvent } from '../src/menu-shortcuts.ts';

type Listener = (event: { type: string; code: string; key: string; repeat: boolean; preventDefault(): void; stopImmediatePropagation(): void }) => void;

function fakeWindow() {
  const listeners = new Set<Listener>();
  return {
    listeners,
    addEventListener: (_type: string, listener: Listener) => listeners.add(listener),
    removeEventListener: (_type: string, listener: Listener) => listeners.delete(listener),
  };
}

/** A menu tree: each popup is a list of rows `{ keys, disabled? }`; the target is the first popup's first row. */
function fakeMenu(popups: { tree: string; open?: boolean; rows: { keys: string; disabled?: boolean; hidden?: boolean; field?: 'input' | 'editable' }[] }[], selection = '') {
  const view = fakeWindow();
  const log: string[] = [];
  const doc = { defaultView: view, getSelection: () => ({ isCollapsed: selection === '' }) };
  const popupNodes = popups.map((popup, p) => {
    const rows = popup.rows.map((row, r) => ({
      name: `${p}.${r}`,
      field: row.field,
      ownerDocument: doc,
      getAttribute: (name: string) => (name === 'aria-keyshortcuts' ? row.keys : null),
      matches: (selector: string) => selector.includes('contenteditable') && row.field === 'editable',
      checkVisibility: () => row.hidden !== true,
      focus: () => log.push(`focus ${p}.${r}`),
      click: () => log.push(`click ${p}.${r}`),
      disabled: row.disabled === true,
    }));
    const node = {
      open: popup.open !== false,
      getAttribute: (name: string) => (name === MENU_TREE_ATTRIBUTE ? popup.tree : null),
      contains: (other: unknown) => rows.includes(other as (typeof rows)[number]),
      getRootNode: () => root,
      querySelectorAll: () => rows.filter((row) => !row.disabled),
    };
    return { node, rows };
  });
  const root = { querySelectorAll: (): unknown[] => popupNodes.map(({ node }) => node).filter((node) => node.open) };
  const target = (p: number, r: number) => {
    const row = popupNodes[p]!.rows[r]!;
    return {
      ...row,
      ownerDocument: doc,
      closest: (selector: string) => {
        if (selector === `[${MENU_TREE_ATTRIBUTE}]`) return popupNodes[p]!.node;
        if (selector.startsWith('input') && row.field !== undefined) return row;
        return null;
      },
    };
  };
  return { view, log, target, rows: (p: number) => popupNodes[p]!.rows };
}

function keydown(target: unknown, key: string, extra: Partial<MenuShortcutEvent> = {}) {
  const calls: string[] = [];
  const event: MenuShortcutEvent = {
    key,
    code: /^[a-z]$/i.test(key) ? `Key${key.toUpperCase()}` : undefined,
    keyCode: /^[a-z]$/i.test(key) ? key.toUpperCase().charCodeAt(0) : 0,
    metaKey: false,
    ctrlKey: false,
    altKey: false,
    shiftKey: false,
    target: target as EventTarget,
    repeat: false,
    defaultPrevented: false,
    nativeEvent: {},
    isPropagationStopped: () => false,
    preventDefault: () => calls.push('preventDefault'),
    stopPropagation: () => calls.push('stopPropagation'),
    preventBaseUIHandler: () => calls.push('preventBaseUIHandler'),
    ...extra,
  };
  return { event, calls };
}

const runNow = (focus: () => void) => focus();

describe('menu shortcuts', () => {
  it('focuses, then clicks the row whose chord is pressed, and keeps the menu from handling the key', () => {
    const menu = fakeMenu([{ tree: 't', rows: [{ keys: 'Meta+D' }, { keys: 'Shift+Meta+K' }] }]);
    const { event, calls } = keydown(menu.target(0, 0), 'K', { metaKey: true, shiftKey: true });
    pressMenuShortcut(event, runNow);
    assert.deepEqual(menu.log, ['focus 0.1', 'click 0.1']);
    assert.deepEqual(calls, ['preventDefault', 'stopPropagation', 'preventBaseUIHandler']);
    assert.equal(menu.view.listeners.size, 1);
  });

  it('presses once while the key is held, and stops listening when it is released', () => {
    const menu = fakeMenu([{ tree: 't', rows: [{ keys: 'Meta+D' }] }]);
    pressMenuShortcut(keydown(menu.target(0, 0), 'd', { metaKey: true }).event, runNow);
    const held = keydown(menu.target(0, 0), 'd', { metaKey: true, repeat: true });
    pressMenuShortcut(held.event, runNow);
    assert.deepEqual(menu.log, ['focus 0.0', 'click 0.0']);
    assert.ok(held.calls.includes('preventDefault'));
    const listener = [...menu.view.listeners][0]!;
    let swallowed = false;
    listener({ type: 'keydown', code: 'KeyD', key: 'd', repeat: true, preventDefault: () => (swallowed = true), stopImmediatePropagation: () => {} });
    assert.equal(swallowed, true);
    listener({ type: 'keyup', code: 'KeyD', key: 'd', repeat: false, preventDefault: () => {}, stopImmediatePropagation: () => {} });
    assert.equal(menu.view.listeners.size, 0);
  });

  it('looks in the newest open popup of the same tree first, and skips other trees, closed popups, disabled and hidden rows', () => {
    const menu = fakeMenu([
      { tree: 't', rows: [{ keys: 'Meta+D' }, { keys: 'Meta+E', disabled: true }, { keys: 'Meta+F', hidden: true }] },
      { tree: 'other', rows: [{ keys: 'Meta+G' }] },
      { tree: 't', open: false, rows: [{ keys: 'Meta+H' }] },
      { tree: 't', rows: [{ keys: 'Meta+D' }] },
    ]);
    const find = (key: string) => (findMenuShortcut(keydown(menu.target(0, 0), key, { metaKey: true }).event) as { name?: string } | null)?.name ?? null;
    assert.equal(find('d'), '3.0');
    assert.equal(find('e'), null);
    assert.equal(find('f'), null);
    assert.equal(find('g'), null);
    assert.equal(find('h'), null);
  });

  it('leaves keys alone that were handled, compose, edit a field in the menu, or copy a selection', () => {
    const menu = fakeMenu([{ tree: 't', rows: [{ keys: 'Meta+A' }, { keys: 'Meta+D', field: 'input' }, { keys: 'Meta+C', field: 'editable' }] }]);
    const find = (p: number, r: number, key: string, extra: Partial<MenuShortcutEvent> = {}) =>
      findMenuShortcut(keydown(menu.target(p, r), key, { metaKey: true, ...extra }).event) !== null;
    assert.equal(find(0, 0, 'a'), true);
    assert.equal(find(0, 0, 'a', { defaultPrevented: true }), false);
    assert.equal(find(0, 0, 'a', { nativeEvent: { isComposing: true } }), false);
    assert.equal(find(0, 0, 'a', { keyCode: 229 }), false);
    assert.equal(find(0, 1, 'a'), false, '⌘A selects the text of a field in the menu');
    assert.equal(find(0, 1, 'd'), true, '⌘D is not a text key');
    assert.equal(find(0, 2, 'd'), false, 'an editable region keeps every key');
    const selected = fakeMenu([{ tree: 't', rows: [{ keys: 'Meta+C' }] }], 'text');
    assert.equal(findMenuShortcut(keydown(selected.target(0, 0), 'c', { metaKey: true }).event), null);
  });

  it('does nothing when the key is not in a menu or another handler stopped it', () => {
    const outside = keydown({ closest: () => null }, 'd', { metaKey: true });
    pressMenuShortcut(outside.event, runNow);
    assert.deepEqual(outside.calls, []);
    const menu = fakeMenu([{ tree: 't', rows: [{ keys: 'Meta+D' }] }]);
    pressMenuShortcut(keydown(menu.target(0, 0), 'd', { metaKey: true, isPropagationStopped: () => true }).event, runNow);
    assert.deepEqual(menu.log, []);
  });
});
