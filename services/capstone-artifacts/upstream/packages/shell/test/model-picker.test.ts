/**
 * The model picker's logic: one list of suggested and listed models, what a search keeps and in which order, a typed
 * name the list lacks, and the draft and summary of an agent app's command-line choice.
 */

import assert from 'node:assert/strict';
import { test } from 'node:test';
import { draftOfView, emptyDraft, providerConfigOf } from '../src/lib/model-sources.ts';
import { translate, type MessageKey } from '../src/lib/i18n.ts';
import {
  filterModels,
  harnessChoiceOf,
  harnessChoiceSummary,
  harnessDraftOf,
  pickerModels,
  pickerRows,
  tierModelOf,
  typedModelOk,
} from '../src/lib/model-picker.ts';

const say = (key: MessageKey, params?: Record<string, string | number>): string => translate('en', key, params);

const LIST = [
  { id: 'auto', label: 'Auto' },
  { id: 'claude-sonnet-5.5', label: 'Claude Sonnet 5.5' },
  { id: 'claude-sonnet-5.5-thinking', label: 'Claude Sonnet 5.5 Thinking' },
  { id: 'gpt-6', label: 'GPT-6' },
  { id: 'sonnet' },
];

test('the suggested names come first, each model once', () => {
  assert.deepEqual(pickerModels(LIST, ['sonnet', 'opus']).map((m) => m.id), ['sonnet', 'opus', 'auto', 'claude-sonnet-5.5', 'claude-sonnet-5.5-thinking', 'gpt-6']);
  assert.deepEqual(pickerModels([], []), []);
});

test('a search keeps the models with every word in the id or the name, the closest first', () => {
  assert.deepEqual(filterModels(LIST, 'sonnet').map((m) => m.id), ['sonnet', 'claude-sonnet-5.5', 'claude-sonnet-5.5-thinking']);
  assert.deepEqual(filterModels(LIST, 'Sonnet think').map((m) => m.id), ['claude-sonnet-5.5-thinking']);
  assert.deepEqual(filterModels(LIST, 'gpt').map((m) => m.id), ['gpt-6']);
  assert.deepEqual(filterModels(LIST, '  ').length, LIST.length);
  assert.deepEqual(filterModels(LIST, 'nothing-here'), []);
});

test('a search of hundreds of models stays quick', () => {
  const many = Array.from({ length: 2000 }, (_, i) => ({ id: `model-${i}`, label: `Model ${i}` }));
  const started = performance.now();
  const found = filterModels(many, 'model 19');
  assert.equal(found[0]!.id, 'model-19', 'the exact name first');
  assert.ok(found.every((m) => m.id.includes('19')));
  assert.ok(performance.now() - started < 200);
});

test('the rows: the default while nothing is typed, then a typed name the list lacks', () => {
  assert.equal(pickerRows(LIST, '', { allowDefault: true })[0]!.kind, 'default');
  assert.equal(pickerRows(LIST, '', { allowDefault: false })[0]!.kind, 'model');
  const typed = pickerRows(LIST, 'claude-sonnet-6', { allowDefault: true });
  assert.deepEqual(typed, [{ kind: 'typed', key: 'typed:claude-sonnet-6', id: 'claude-sonnet-6' }], 'nothing matches: the typed name first');
  const matched = pickerRows(LIST, 'sonnet 5.5', { allowDefault: true });
  assert.deepEqual(matched.map((r) => r.kind), ['model', 'model', 'typed'], 'Enter picks the closest match, not the words typed');
  assert.equal(matched[0]!.kind === 'model' && matched[0]!.id, 'claude-sonnet-5.5');
  assert.equal(pickerRows(LIST, 'gpt-6', { allowDefault: true }).filter((r) => r.kind === 'typed').length, 0, 'a listed id is not offered twice');
  assert.equal(pickerRows(LIST, '-x', { allowDefault: true }).filter((r) => r.kind === 'typed').length, 0, 'an option is never a model');
  assert.ok(typedModelOk('gpt-6 mini'));
  assert.ok(!typedModelOk('--yolo'));
  assert.ok(!typedModelOk(''));
});

test("an app's choice: the draft, what is saved, and the summary", () => {
  const choice = { models: { default: 'claude-sonnet-5.5' }, effort: 'xhigh' as const };
  const draft = harnessDraftOf(choice);
  assert.deepEqual(draft, { default: 'claude-sonnet-5.5', quick: '', complex: '', effort: 'xhigh' });
  assert.deepEqual(harnessChoiceOf(draft), choice);
  assert.deepEqual(harnessChoiceOf({ default: ' ', quick: '', complex: '', effort: '' }), {}, 'nothing chosen: the choice is forgotten');
  const cli = { model: true, efforts: ['low', 'medium', 'high', 'xhigh', 'max'] as const, defaults: { quick: 'haiku' }, choice };
  assert.equal(harnessChoiceSummary({ ...cli, efforts: [...cli.efforts] }, say), 'Model claude-sonnet-5.5 · Effort Extra high');
  assert.equal(harnessChoiceSummary({ model: true, efforts: ['low'], defaults: {}, choice: {} }, say), 'Model the app’s default · Effort the app’s default');
  assert.equal(harnessChoiceSummary({ model: true, efforts: [], defaults: {}, choice: {} }, say), 'Model the app’s default');
  assert.equal(tierModelOf(cli, 'quick'), 'haiku', "the profile's own quick model");
  assert.equal(tierModelOf(cli, 'complex'), 'claude-sonnet-5.5', 'else the chosen default');
});

test("a key source's effort: kept in the draft and saved only when chosen", () => {
  assert.equal(providerConfigOf(emptyDraft('openai')).effort, undefined);
  const draft = { ...emptyDraft('openai'), name: 'x', models: { default: 'gpt', quick: '', complex: '' }, effort: 'high' as const };
  assert.equal(providerConfigOf(draft).effort, 'high');
  assert.equal(draftOfView({ kind: 'openai', name: 'x', label: 'x', baseUrl: '', models: { default: 'gpt' }, effort: 'low' }).effort, 'low');
  assert.equal(draftOfView({ kind: 'openai', name: 'x', label: 'x', baseUrl: '', models: { default: 'gpt' } }).effort, undefined);
});
