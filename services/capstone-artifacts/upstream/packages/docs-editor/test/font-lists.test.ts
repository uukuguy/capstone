import assert from 'node:assert/strict';
import { test } from 'node:test';
import { displayOf } from '../src/app/store.ts';
import { fontLists, fontName, isSearchable, matchFonts } from '../src/page/font-lists.ts';

test('the lists offer Sans and Serif, then the computer fonts; Mono only once chosen', () => {
  const lists = fontLists('serif');
  assert.deepEqual(lists[0]!.map(font => font.name), ['Sans', 'Serif']);
  assert.deepEqual(lists[1]!.map(font => font.name), ['Arial', 'Courier New', 'Georgia', 'Helvetica', 'Times New Roman', 'Verdana']);
  assert.ok(lists[1]!.every(font => font.stack));
  assert.deepEqual(fontLists('mono')[0]!.map(font => font.font), ['sans', 'serif', 'mono']);
  assert.equal(isSearchable(lists), true);
  assert.equal(isSearchable([lists[0]!]), false);
});

test('search finds a font by name or keyword, those starting with it first', () => {
  const lists = fontLists('sans');
  assert.deepEqual(matchFonts(lists, 'ti').map(font => font.name), ['Times New Roman', 'Helvetica']);
  assert.deepEqual(matchFonts(lists, 'ser').map(font => font.font), ['serif']);
  assert.deepEqual(matchFonts(lists, 'a').map(font => font.name).slice(0, 1), ['Arial']);
  assert.deepEqual(matchFonts(lists, 'zzz'), []);
});

test('the display record keeps any of the nine fonts and drops anything else', () => {
  assert.equal(displayOf({ headingFont: 'georgia', textFont: 'mono' }).headingFont, 'georgia');
  assert.equal(displayOf({ headingFont: 'georgia', textFont: 'mono' }).textFont, 'mono');
  assert.equal(displayOf({ headingFont: 'comic' }).headingFont, 'serif');
  assert.equal(fontName('helvetica'), 'Helvetica');
});
