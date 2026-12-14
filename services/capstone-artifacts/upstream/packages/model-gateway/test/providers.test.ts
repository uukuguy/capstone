import assert from 'node:assert/strict';
import { after, before, describe, test } from 'node:test';
import { AnthropicProvider, createKeyProvider, GeminiProvider, OpenAIProvider, runRounds, SampleFailure, type ModelProvider, type RoundRequest } from '../src/index.ts';
import { startFakeModel, type FakeModelServer, type FakeProtocol } from '../testing/fake-model.ts';

let fake: FakeModelServer;
before(async () => {
  fake = await startFakeModel();
});
after(async () => {
  await fake.close();
});

const models = { default: 'fake-default', quick: 'fake-quick' };

function source(kind: FakeProtocol, apiKey = 'test-key'): ModelProvider {
  return createKeyProvider(kind, { baseUrl: fake.baseUrls[kind], apiKey, models });
}

const request = (extra: Partial<RoundRequest> = {}): RoundRequest => ({
  system: 'framing',
  turns: [{ role: 'user', content: 'Say hello.' }],
  model: 'fake-default',
  maxOutputTokens: 1000,
  ...extra,
});

async function failureOf(promise: Promise<unknown>): Promise<SampleFailure> {
  try {
    await promise;
  } catch (error) {
    assert.ok(error instanceof SampleFailure, `expected a SampleFailure, got ${String(error)}`);
    return error;
  }
  assert.fail('expected the call to fail');
}

const kinds: FakeProtocol[] = ['openai', 'anthropic', 'gemini'];

test('createKeyProvider picks the class of each kind', () => {
  assert.ok(createKeyProvider('openai', { models }) instanceof OpenAIProvider);
  assert.ok(createKeyProvider('anthropic', { models }) instanceof AnthropicProvider);
  assert.ok(createKeyProvider('gemini', { models }) instanceof GeminiProvider);
  const described = createKeyProvider('openai', { models, baseUrl: 'https://example.test/v1' }).describe();
  assert.deepEqual(described, { label: 'OpenAI', host: 'example.test', tiers: ['quick', 'default'], images: true, tools: true, stream: true });
});

for (const kind of kinds) {
  describe(`${kind} source`, () => {
    test('streams text and reports usage', async () => {
      fake.script({ text: ['Hel', 'lo', ' there'], chunkDelayMs: 5, usage: { input: 12, output: 3 } });
      const deltas: string[] = [];
      const result = await source(kind).round(request(), (d) => deltas.push(d), new AbortController().signal);
      assert.deepEqual(deltas, ['Hel', 'lo', ' there']);
      assert.equal(result.text, 'Hello there');
      assert.equal(result.stop, 'end');
      assert.deepEqual(result.usage, { input: 12, output: 3 });
      assert.equal(result.model, 'fake-default');
      const sent = fake.requests.at(-1)!;
      assert.equal(sent.protocol, kind);
      assert.equal(sent.model, 'fake-default');
      if (kind === 'openai') {
        assert.equal(sent.headers.authorization, 'Bearer test-key');
        assert.equal(sent.body.messages[0].role, 'system');
        assert.equal(sent.body.max_completion_tokens, 1000);
        assert.equal(sent.body.stream, true);
      } else if (kind === 'gemini') {
        assert.equal(sent.headers['x-goog-api-key'], 'test-key');
        assert.match(sent.path, /:streamGenerateContent\?alt=sse$/);
        assert.equal(sent.body.systemInstruction.parts[0].text, 'framing');
      } else {
        assert.equal(sent.body.system, 'framing');
        assert.equal(sent.body.max_tokens, 1000);
        assert.equal(sent.body.thinking, undefined);
        assert.ok(String(sent.headers.authorization ?? sent.headers['x-api-key']).includes('test-key'));
      }
    });

    test('two rounds with a page tool', async () => {
      fake.script({ text: 'Let me look.', toolCalls: [{ id: 'call_a', name: 'lookup', input: { q: 'x' } }, { id: 'call_b', name: 'lookup', input: { q: 'y' } }] }, { text: 'Found both.' });
      const seen: unknown[] = [];
      const deltas: string[] = [];
      const result = await runRounds({
        provider: source(kind),
        system: 'framing',
        turns: [{ role: 'user', content: 'Look up x and y.' }],
        model: 'fake-default',
        maxOutputTokens: 1000,
        tools: [{ name: 'lookup', description: 'Looks a thing up.', inputSchema: { type: 'object', properties: { q: { type: 'string' } } } }],
        runTools: async (calls, round) => {
          seen.push({ round, calls: calls.map((c) => [c.name, c.input]) });
          return calls.map((call) => ({ id: call.id, content: `result of ${String(call.input.q)}` }));
        },
        onDelta: (d) => deltas.push(d),
        signal: new AbortController().signal,
      });
      assert.deepEqual(seen, [{ round: 1, calls: [['lookup', { q: 'x' }], ['lookup', { q: 'y' }]] }]);
      assert.equal(result.text, 'Let me look.\n\nFound both.');
      assert.equal(deltas.join(''), result.text);
      assert.equal(result.rounds, 2);
      const second = fake.requests.at(-1)!.body;
      if (kind === 'openai') {
        assert.equal(second.tool_choice, 'auto');
        const tools = second.messages.filter((m: { role: string }) => m.role === 'tool');
        assert.deepEqual(tools.map((m: { tool_call_id: string }) => m.tool_call_id), ['call_a', 'call_b']);
        assert.equal(second.messages.find((m: { role: string }) => m.role === 'assistant').tool_calls.length, 2);
      } else if (kind === 'anthropic') {
        assert.deepEqual(second.tool_choice, { type: 'auto' });
        const last = second.messages.at(-1);
        assert.equal(last.role, 'user');
        // Both results in ONE user message.
        assert.deepEqual(last.content.map((b: { type: string; tool_use_id: string }) => [b.type, b.tool_use_id]), [['tool_result', 'call_a'], ['tool_result', 'call_b']]);
        assert.equal(second.messages.at(-2).role, 'assistant');
      } else {
        const last = second.contents.at(-1);
        assert.deepEqual(last.parts.map((p: { functionResponse: { name: string } }) => p.functionResponse.name), ['lookup', 'lookup']);
        assert.equal(second.contents.at(-2).role, 'model');
        assert.equal(second.toolConfig.functionCallingConfig.mode, 'AUTO');
      }
    });

    test('the last round forbids tool calls', async () => {
      fake.script({ text: 'Final.' });
      await source(kind).round(request({ tools: [{ name: 't', description: 'A tool.' }], lastRound: true }), () => {}, new AbortController().signal);
      const body = fake.requests.at(-1)!.body;
      if (kind === 'openai') assert.equal(body.tool_choice, 'none');
      else if (kind === 'anthropic') assert.deepEqual(body.tool_choice, { type: 'none' });
      else assert.equal(body.toolConfig.functionCallingConfig.mode, 'NONE');
    });

    test('truncation', async () => {
      fake.script({ text: ['Half of it'], stop: 'length' });
      const result = await source(kind).round(request(), () => {}, new AbortController().signal);
      assert.equal(result.stop, 'length');
      assert.equal(result.text, 'Half of it');
    });

    test('refusal', async () => {
      fake.script({ stop: 'refusal' });
      const result = await source(kind).round(request(), () => {}, new AbortController().signal);
      assert.equal(result.stop, 'refusal');
    });

    test('401 is session_expired', async () => {
      fake.script({ status: 401 });
      const failure = await failureOf(source(kind, 'bad-key').round(request(), () => {}, new AbortController().signal));
      assert.equal(failure.code, 'session_expired');
      assert.equal(failure.status, 401);
    });

    test('429 is rate_limited, not retried', async () => {
      const before = fake.requests.length;
      fake.script({ status: 429 });
      const failure = await failureOf(source(kind).round(request(), () => {}, new AbortController().signal));
      assert.equal(failure.code, 'rate_limited');
      assert.equal(fake.requests.length, before + 1);
    });

    test('500 is upstream_error', async () => {
      fake.script({ status: 500 });
      const failure = await failureOf(source(kind).round(request(), () => {}, new AbortController().signal));
      assert.equal(failure.code, 'upstream_error');
    });

    test('a stream that drops midway is upstream_error', async () => {
      fake.script({ text: ['one ', 'two ', 'three'], dropAfterChunks: 1 });
      const deltas: string[] = [];
      const failure = await failureOf(source(kind).round(request(), (d) => deltas.push(d), new AbortController().signal));
      assert.equal(failure.code, 'upstream_error');
      assert.deepEqual(deltas, ['one ']);
    });

    test('cancel mid-stream aborts the request', async () => {
      fake.script({ text: ['a', 'b', 'c', 'd', 'e'], chunkDelayMs: 60 });
      const controller = new AbortController();
      const deltas: string[] = [];
      const pending = source(kind).round(request(), (d) => {
        deltas.push(d);
        if (deltas.length === 1) controller.abort();
      }, controller.signal);
      const failure = await failureOf(pending);
      assert.equal(failure.code, 'cancelled');
      const sent = fake.requests.at(-1)!;
      for (let i = 0; i < 50 && !sent.aborted; i++) await new Promise((r) => setTimeout(r, 10));
      assert.equal(sent.aborted, true);
    });

    test('images go with the final user turn', async () => {
      fake.script({ text: 'A dot.' });
      const image = { mediaType: 'image/png' as const, data: 'iVBORw0KGgo=' };
      await source(kind).round(request({ turns: [{ role: 'user', content: 'What is this?', images: [image] }] }), () => {}, new AbortController().signal);
      const body = fake.requests.at(-1)!.body;
      const text = JSON.stringify(body);
      assert.ok(text.includes('iVBORw0KGgo='));
      if (kind === 'openai') assert.equal(body.messages[1].content[1].image_url.url, 'data:image/png;base64,iVBORw0KGgo=');
      else if (kind === 'anthropic') assert.deepEqual(body.messages[0].content[1].source, { type: 'base64', media_type: 'image/png', data: 'iVBORw0KGgo=' });
      else assert.deepEqual(body.contents[0].parts[1], { inlineData: { mimeType: 'image/png', data: 'iVBORw0KGgo=' } });
    });
  });
}

describe('compatibility retries', () => {
  test('openai: max_completion_tokens refused → max_tokens, once', async () => {
    fake.script({ status: 400, error: "Unsupported parameter: 'max_completion_tokens'. Use 'max_tokens' instead." }, { text: 'ok' });
    const result = await source('openai').round(request(), () => {}, new AbortController().signal);
    assert.equal(result.text, 'ok');
    const [first, second] = fake.requests.slice(-2);
    assert.equal(first!.body.max_completion_tokens, 1000);
    assert.equal(second!.body.max_tokens, 1000);
    assert.equal(second!.body.max_completion_tokens, undefined);
  });

  test('openai: reasoning_effort refused → dropped', async () => {
    fake.script({ status: 400, error: 'Unrecognized request argument supplied: reasoning_effort' }, { text: 'ok' });
    await source('openai').round(request({ effort: 'low' }), () => {}, new AbortController().signal);
    const [first, second] = fake.requests.slice(-2);
    assert.equal(first!.body.reasoning_effort, 'low');
    assert.equal(second!.body.reasoning_effort, undefined);
  });

  test('openai: a 400 that names nothing it can fix is invalid_request', async () => {
    const before = fake.requests.length;
    fake.script({ status: 400, error: 'messages: something is wrong' });
    const failure = await failureOf(source('openai').round(request(), () => {}, new AbortController().signal));
    assert.equal(failure.code, 'invalid_request');
    assert.equal(fake.requests.length, before + 1);
  });

  test('anthropic: effort goes in output_config, never thinking', async () => {
    fake.script({ text: 'ok' });
    await source('anthropic').round(request({ effort: 'high' }), () => {}, new AbortController().signal);
    const body = fake.requests.at(-1)!.body;
    assert.deepEqual(body.output_config, { effort: 'high' });
    assert.equal(body.thinking, undefined);
  });

  test('anthropic: a compatible host also gets the key as x-api-key', async () => {
    fake.script({ text: 'ok' });
    await source('anthropic').round(request(), () => {}, new AbortController().signal);
    assert.equal(fake.requests.at(-1)!.headers['x-api-key'], 'test-key');
  });

  test('gemini: thinking settings refused → retried without them', async () => {
    fake.script({ status: 400, error: 'thinking_level is not supported for this model.' }, { text: 'ok' });
    await source('gemini').round(request({ effort: 'medium' }), () => {}, new AbortController().signal);
    const [first, second] = fake.requests.slice(-2);
    assert.deepEqual(first!.body.generationConfig.thinkingConfig, { thinkingLevel: 'medium' });
    assert.equal(second!.body.generationConfig.thinkingConfig, undefined);
  });

  test('a 404 for the model is flagged modelNotFound', async () => {
    fake.script({ status: 404 });
    const failure = await failureOf(source('openai').round(request(), () => {}, new AbortController().signal));
    assert.equal(failure.code, 'upstream_error');
    assert.equal(failure.modelNotFound, true);
  });

  test('an unreachable endpoint is upstream_error', async () => {
    const dead = createKeyProvider('openai', { baseUrl: 'http://127.0.0.1:1/v1', models });
    const failure = await failureOf(dead.round(request(), () => {}, new AbortController().signal));
    assert.equal(failure.code, 'upstream_error');
  });
});

test('the fake answers CORS preflights and model lists', async () => {
  const preflight = await fetch(`${fake.url}/v1/chat/completions`, { method: 'OPTIONS', headers: { origin: 'http://page.test', 'access-control-request-headers': 'authorization,content-type' } });
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get('access-control-allow-origin'), '*');
  assert.equal(preflight.headers.get('access-control-allow-headers'), 'authorization,content-type');
  const list = (await (await fetch(`${fake.url}/v1/models`)).json()) as { data: Array<{ id: string }> };
  assert.deepEqual(list.data.map((m) => m.id), fake.models);
});
