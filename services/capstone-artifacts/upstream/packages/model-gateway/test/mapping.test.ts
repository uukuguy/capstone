import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cancelled, errorMessageOf, failureFromStatus, KEY_REFUSED_MESSAGE, framingPrompt, inputTurns, limitsFor, resolveTierModel, SampleFailure, tierOfModel, toSampleFailure, toolNameOf } from '../src/index.ts';

test('failureFromStatus maps provider answers to page codes', () => {
  const cases: Array<[number, string, string, boolean?]> = [
    [401, 'Incorrect API key', 'session_expired'],
    [403, 'forbidden', 'session_expired'],
    [429, 'slow down', 'rate_limited'],
    [413, 'too big', 'prompt_too_large'],
    [404, 'not found', 'upstream_error', true],
    [400, 'API key not valid. Please pass a valid API key. (API_KEY_INVALID)', 'session_expired'],
    [400, "This model's maximum context length is 128000 tokens", 'prompt_too_large'],
    [400, 'prompt is too long: 250000 tokens > 200000 maximum', 'prompt_too_large'],
    [400, 'The model `gpt-9` does not exist', 'upstream_error', true],
    [400, 'messages.0.content: field required', 'invalid_request'],
    [422, 'unprocessable', 'invalid_request'],
    [500, 'boom', 'upstream_error'],
    [503, 'overloaded', 'upstream_error'],
  ];
  for (const [status, message, code, notFound] of cases) {
    const failure = failureFromStatus(status, message, 'Src');
    assert.equal(failure.code, code, `${status} ${message}`);
    assert.equal(failure.status, status);
    assert.equal(failure.modelNotFound === true, notFound === true, `${status} ${message} modelNotFound`);
    // A refused key is said in fixed words (the endpoint's own may repeat the key): its words are the detail.
    if (code === 'session_expired') {
      assert.equal(failure.message, `Src ${KEY_REFUSED_MESSAGE}`);
      assert.equal(failure.detail, message || undefined);
    } else assert.match(failure.message, /^Src: /);
  }
  assert.match(failureFromStatus(502, '', 'Src').message, /HTTP 502/);
});

test('errorMessageOf reads the common error bodies', () => {
  assert.equal(errorMessageOf('{"error":{"message":"bad key","type":"x"}}'), 'bad key');
  assert.equal(errorMessageOf('[{"error":{"code":400,"message":"API key not valid.","status":"INVALID_ARGUMENT","details":[{"reason":"API_KEY_INVALID"}]}}]'), 'API key not valid. (API_KEY_INVALID)');
  assert.equal(errorMessageOf('{"type":"error","error":{"type":"rate_limit_error","message":"slow"}}'), 'slow');
  assert.equal(errorMessageOf('{"error":"plain"}'), 'plain');
  assert.equal(errorMessageOf('{"message":"top"}'), 'top');
  assert.equal(errorMessageOf(' gateway timeout '), 'gateway timeout');
});

test('SampleFailure serializes to the wire shape', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(cancelled('so far'))), { code: 'cancelled', message: 'The call was cancelled.', text: 'so far' });
  assert.deepEqual(new SampleFailure('refused', 'no').toJSON(), { code: 'refused', message: 'no' });
  const wrapped = toSampleFailure(new Error('socket hang up'));
  assert.equal(wrapped.code, 'upstream_error');
  assert.equal(wrapped.message, 'socket hang up');
});

test('tier resolution', () => {
  const models = { default: 'mid', quick: 'small', complex: 'big' };
  assert.deepEqual(resolveTierModel({ modelTier: 'quick' }, { models }), { model: 'small', tierApplied: 'quick' });
  // A tier without a model answers with default.
  assert.deepEqual(resolveTierModel({ modelTier: 'complex' }, { models: { default: 'mid' } }), { model: 'mid', tierApplied: 'default' });
  // A named model only when allowed; it counts as its own tier when higher.
  assert.deepEqual(resolveTierModel({ modelTier: 'quick', model: 'big' }, { models, allowModels: ['big'] }), { model: 'big', tierApplied: 'complex', modelApplied: 'big' });
  assert.deepEqual(resolveTierModel({ modelTier: 'complex', model: 'small' }, { models, allowModels: ['small'] }), { model: 'small', tierApplied: 'complex', modelApplied: 'small' });
  assert.deepEqual(resolveTierModel({ modelTier: 'default', model: 'claude-opus-x' }, { models, allowModels: ['claude-opus-x'] }), { model: 'claude-opus-x', tierApplied: 'complex', modelApplied: 'claude-opus-x' });
  assert.deepEqual(resolveTierModel({ modelTier: 'quick', model: 'other' }, { models }), { model: 'small', tierApplied: 'quick' });
  assert.deepEqual(resolveTierModel({ modelTier: 'quick', model: 'other' }, { models, allowModels: ['x'] }), { model: 'small', tierApplied: 'quick' });
  // inherit: the host's model, else default; a named model is ignored.
  assert.deepEqual(resolveTierModel({ modelTier: 'inherit', model: 'big' }, { models, allowModels: ['big'], inheritModel: 'host-model' }), { model: 'host-model', tierApplied: 'default' });
  assert.deepEqual(resolveTierModel({ modelTier: 'inherit' }, { models }), { model: 'mid', tierApplied: 'default' });
  assert.equal(tierOfModel('claude-haiku-5-5', { default: 'x' }), 'quick');
  assert.equal(tierOfModel('nothing', { default: 'x' }), null);
});

test('limits come from the description', () => {
  assert.deepEqual(limitsFor(null, true), { maxPromptBytes: 262_144 });
  const description = { label: 'S', host: 'h', tiers: ['default', 'complex'] as const, images: true, tools: true, stream: true };
  const withImages = limitsFor({ ...description, tiers: [...description.tiers] }, true);
  assert.deepEqual(withImages.modelTiers, ['default', 'complex']);
  assert.equal(withImages.images?.maxCount, 4);
  assert.deepEqual(withImages.tools, { maxCount: 16 });
  const plain = limitsFor({ ...description, tiers: ['default'], images: true, tools: false, inherit: true }, false);
  assert.equal(plain.images, undefined);
  assert.equal(plain.tools, undefined);
  assert.deepEqual(plain.modelTiers, ['default', 'inherit']);
});

test('input turns: consecutive roles merge, images on the final user turn', () => {
  const image = { mediaType: 'image/png' as const, data: 'AA==' };
  assert.deepEqual(inputTurns('hi', [image]), [{ role: 'user', content: 'hi', images: [image] }]);
  const turns = inputTurns(
    [
      { role: 'user', content: 'a' },
      { role: 'user', content: 'b' },
      { role: 'assistant', content: 'c' },
      { role: 'user', content: 'd' },
    ],
    [image],
  );
  assert.deepEqual(turns, [
    { role: 'user', content: 'a\n\nb' },
    { role: 'assistant', content: 'c' },
    { role: 'user', content: 'd', images: [image] },
  ]);
  assert.equal(toolNameOf([{ role: 'assistant', content: '', toolCalls: [{ id: 'x', name: 'find', input: {} }] }], 'x'), 'find');
});

test('the framing says what the call is', () => {
  assert.match(framingPrompt(), /no tools/);
  assert.match(framingPrompt({ tools: true }), /functions of this page/);
  assert.match(framingPrompt({ json: true }), /one JSON value only/);
  assert.match(framingPrompt({ json: true, tools: true }), /final message/);
});
