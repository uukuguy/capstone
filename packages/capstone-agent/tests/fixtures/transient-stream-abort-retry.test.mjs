import test from 'node:test';
import assert from 'node:assert/strict';
import {
  normalizeRetryableProviderError,
  normalizeTransientProviderStream,
  observeModelContext,
  rpcEvent,
} from '../../src/capstone_agent/resources/general-sdk.mjs';

test('normalizes transient provider abort and empty incomplete turns for bounded retry', () => {
  const finishAbort = normalizeRetryableProviderError({
    role: 'assistant',
    stopReason: 'error',
    errorMessage: 'Provider finish_reason: abort',
    content: [],
    usage: { input: 100, output: 0 },
  });
  assert.match(finishAbort.errorMessage, /provider returned error/i);
  assert.equal(rpcEvent({ type: 'message_end', message: finishAbort }).message.errorCode, 'model_stream_aborted');

  const emptyTurn = normalizeRetryableProviderError({
    role: 'assistant',
    stopReason: 'error',
    errorMessage: '',
    content: [],
    usage: { input: 100, output: 0 },
  });
  assert.equal(emptyTurn.errorMessage, 'Provider returned error: empty incomplete turn');
  assert.equal(rpcEvent({ type: 'message_end', message: emptyTurn }).message.errorCode, 'model_stream_aborted');

  const sglangAbort = normalizeRetryableProviderError({
    role: 'assistant',
    stopReason: 'error',
    errorMessage: 'Request aborted by engine',
    content: [],
    usage: { input: 100, output: 0 },
  });
  assert.match(sglangAbort.errorMessage, /provider returned error/i);
});

test('does not rewrite deterministic non-retryable errors, fixture errors, or user aborts', () => {
  const cases = [
    { stopReason: 'error', errorMessage: '400 Bad Request: invalid parameter', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: '401 Unauthorized', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'maximum context length exceeded', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'Provider finish_reason: content_filter', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'insufficient_quota', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'Invalid JSON in tool argument', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'Injected summary service failure', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: 'Stream ended without finish_reason', content: [], usage: { output: 0 } },
    { stopReason: 'error', errorMessage: '', content: [{ type: 'text', text: 'partial' }], usage: { output: 5 } },
  ];
  for (const msg of cases) {
    assert.equal(normalizeRetryableProviderError(msg), msg);
  }
  const aborted = { stopReason: 'error', errorMessage: 'Provider finish_reason: abort', content: [] };
  assert.equal(normalizeRetryableProviderError(aborted, { aborted: true }), aborted);
});

test('normalizeTransientProviderStream wraps sync and promised streams while preserving dispatch id', async () => {
  const reqId = Symbol.for('capstone.modelRequestId');
  const makeStream = (id = 'request-42') => {
    const events = [
      { type: 'start', partial: {} },
      { type: 'error', reason: 'error', error: { role: 'assistant', stopReason: 'error', errorMessage: 'Provider finish_reason: abort', content: [] } },
    ];
    const s = {
      [reqId]: id,
      async *[Symbol.asyncIterator]() {
        yield* events;
      },
      async result() {
        return events[1].error;
      },
    };
    return s;
  };

  const syncWrapped = normalizeTransientProviderStream(makeStream('request-42'));
  assert.equal(syncWrapped[reqId], 'request-42');
  const seen = [];
  for await (const ev of syncWrapped) seen.push(ev);
  assert.match(seen[1].error.errorMessage, /provider returned error/i);
  assert.match((await syncWrapped.result()).errorMessage, /provider returned error/i);

  const promisedRaw = Promise.resolve(makeStream('request-43'));
  promisedRaw[reqId] = 'request-43';
  const pendingWrapped = normalizeTransientProviderStream(promisedRaw);
  assert.equal(pendingWrapped[reqId], 'request-43');
  const promisedWrapped = await pendingWrapped;
  assert.equal(promisedWrapped[reqId], 'request-43');
  assert.match((await promisedWrapped.result()).errorMessage, /provider returned error/i);

  const observed = observeModelContext(
    { streamSimple: () => makeStream() },
    () => 'main',
    () => 'ctx-1',
    () => {},
  );
  const obsStream = observed.streamSimple({ contextWindow: 8192, maxTokens: 512 }, { messages: [] });
  assert.equal(obsStream[reqId], 'request-42');
  const finalMsg = await obsStream.result();
  assert.match(finalMsg.errorMessage, /provider returned error/i);
});
