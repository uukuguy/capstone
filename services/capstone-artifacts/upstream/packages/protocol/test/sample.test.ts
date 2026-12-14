import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  harnessProviderRef,
  lookupSampleGrant,
  normalizeSampleCache,
  parseProviderRef,
  parseSampleJson,
  SAMPLE_CACHE_DEFAULT_MS,
  SAMPLE_CACHE_MAX_MS,
  sampleInputBytes,
  sampleInputProblem,
  sampleToolsProblem,
  TYPE_API_ROUTES,
  LIBRARY_ROUTES,
} from '../src/index.ts';

test('grant lookup: artifact, then type, then all; an artifact denial wins', () => {
  const at = '2026-01-01T00:00:00.000Z';
  const file = {
    all: { sample: { provider: 'everyone', at } },
    types: { slides: { sample: { provider: 'slides-src', at } } },
    artifacts: {
      own: { sample: { provider: 'own-src', images: false, at } },
      pic: { sample: { provider: 'pic-src', images: true, at } },
      no: { sample: { denied: true as const, at } },
    },
  };
  assert.deepEqual(lookupSampleGrant(file, 'own', 'page'), { state: 'granted', scope: 'artifact', grant: file.artifacts.own.sample });
  assert.deepEqual(lookupSampleGrant(file, 'pic', 'page', true), { state: 'granted', scope: 'artifact', grant: file.artifacts.pic.sample });
  // Allowed without images, the page now declares them: the type or all tier may still cover it.
  assert.equal(lookupSampleGrant(file, 'own', 'slides', true).state, 'granted');
  assert.deepEqual(lookupSampleGrant({ artifacts: file.artifacts }, 'own', 'page', true), { state: 'none', reask: 'images' });
  assert.deepEqual(lookupSampleGrant(file, 'no', 'slides'), { state: 'denied', at });
  assert.equal((lookupSampleGrant(file, 'other', 'slides') as { scope: string }).scope, 'type');
  assert.equal((lookupSampleGrant(file, 'other', 'page') as { scope: string }).scope, 'all');
  assert.deepEqual(lookupSampleGrant(null, 'x', 'page'), { state: 'none' });
});

test('provider refs', () => {
  assert.deepEqual(parseProviderRef('openai'), { kind: 'provider', name: 'openai' });
  assert.deepEqual(parseProviderRef(harnessProviderRef('claude-code')), { kind: 'harness', harness: 'claude-code' });
  assert.equal(parseProviderRef('harness:'), null);
  assert.equal(parseProviderRef(''), null);
});

test('input checks', () => {
  assert.equal(sampleInputProblem('hi'), null);
  assert.match(sampleInputProblem('  ')!, /empty/);
  assert.match(sampleInputProblem({ prompt: 'x' })!, /not \{prompt\}/);
  assert.match(sampleInputProblem([{ role: 'assistant', content: 'a' }, { role: 'user', content: 'b' }])!, /first turn/);
  assert.match(sampleInputProblem([{ role: 'user', content: 'a' }, { role: 'assistant', content: 'b' }])!, /last turn/);
  assert.match(sampleInputProblem([{ role: 'system', content: 'a' }])!, /role/);
  assert.equal(sampleInputBytes('é'), 2);
  assert.equal(sampleInputBytes([{ role: 'user', content: 'ab' }, { role: 'assistant', content: 'c' }]), 3);
});

test('tool checks', () => {
  assert.equal(sampleToolsProblem([{ name: 'a_b-1', description: 'd', inputSchema: { type: 'object' } }]), null);
  assert.match(sampleToolsProblem([{ name: 'bad name', description: 'd' }])!, /name/);
  assert.match(sampleToolsProblem([{ name: 'a', description: 'd' }, { name: 'a', description: 'd' }])!, /already/);
  assert.match(sampleToolsProblem([{ name: 'a', description: '' }])!, /description/);
  assert.match(sampleToolsProblem([{ name: 'a', description: 'd', inputSchema: { type: 'string' } }])!, /inputSchema/);
  assert.match(sampleToolsProblem(Array.from({ length: 17 }, (_, i) => ({ name: `t${i}`, description: 'd' })))!, /at most 16/);
});

test('cache option', () => {
  assert.deepEqual(normalizeSampleCache(undefined, false), { cache: { gcTime: SAMPLE_CACHE_DEFAULT_MS } });
  assert.deepEqual(normalizeSampleCache(false, false), { cache: false });
  assert.deepEqual(normalizeSampleCache({ gcTime: 1e12, refresh: true }, false), { cache: { gcTime: SAMPLE_CACHE_MAX_MS, refresh: true } });
  assert.ok('problem' in normalizeSampleCache({ ttl: 1 }, false));
  assert.deepEqual(normalizeSampleCache(undefined, true), { cache: false });
  assert.ok('problem' in normalizeSampleCache(true, true));
});

test('json reading', () => {
  assert.deepEqual(parseSampleJson(' {"a":1} '), { ok: true, value: { a: 1 } });
  assert.deepEqual(parseSampleJson('Here:\n```json\n[1,2]\n```\nDone.'), { ok: true, value: [1, 2] });
  assert.deepEqual(parseSampleJson('The answer is {"b":2}.'), { ok: true, value: { b: 2 } });
  assert.deepEqual(parseSampleJson('```\n{}\n```\n```\n{}\n```'), { ok: false });
  assert.deepEqual(parseSampleJson('{"a":1} and {"b":2}'), { ok: false });
  assert.deepEqual(parseSampleJson('no json'), { ok: false });
  assert.deepEqual(parseSampleJson(''), { ok: false });
});

test('routes are registered', () => {
  assert.equal(TYPE_API_ROUTES.sample, 'sample');
  assert.equal(TYPE_API_ROUTES.sampleTool, 'sample.tool');
  assert.equal(TYPE_API_ROUTES.sampleLimits, 'sample.limits');
  for (const route of ['models.list', 'models.set', 'models.remove', 'models.test', 'models.catalog', 'grants.list', 'grants.answer', 'grants.revoke', 'usage.summary']) {
    assert.ok((Object.values(LIBRARY_ROUTES) as string[]).includes(route), route);
  }
});
