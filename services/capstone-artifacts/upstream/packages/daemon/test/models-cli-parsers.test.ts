/**
 * The output readers of command-line sources (`models/cli/parsers/`): the captured output of Claude Code and Copilot
 * (one real run each, identifiers redacted), Cursor and Codex from their documented formats, and the edge cases: a
 * chunk that ends mid-line or mid-character, an in-band error, no usage. Also the argument builder and the prompt.
 */

import './helpers.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { buildArgs, parseOutput, renderPrompt, stderrTail, takesSystem, type CliEvent } from '../src/models/cli/index.ts';
import { cliError } from '../src/models/cli/parsers/index.ts';

const FIXTURES = join(import.meta.dirname, 'fixtures', 'cli-output');
const utf8 = new TextEncoder();
const bytes = (text: string): Uint8Array => utf8.encode(text);

/** `text` in pieces of `size` bytes (cutting lines and characters anywhere). */
function pieces(text: string, size: number): Uint8Array[] {
  const all = bytes(text);
  const out: Uint8Array[] = [];
  for (let at = 0; at < all.length; at += size) out.push(all.slice(at, at + size));
  return out;
}

/** What a list of events adds up to. */
function sum(events: CliEvent[]) {
  const deltas = events.filter((e) => e.type === 'delta').map((e) => (e as { text: string }).text);
  return {
    streamed: deltas.join(''),
    deltas: deltas.length,
    final: events.filter((e) => e.type === 'final').map((e) => (e as { text: string }).text).pop(),
    model: events.filter((e) => e.type === 'model').map((e) => (e as { model: string }).model).pop(),
    usage: events.filter((e) => e.type === 'usage').map(({ type: _t, ...u }) => u).pop(),
    stop: events.filter((e) => e.type === 'stop').map((e) => (e as { stop: string }).stop).pop(),
    errors: events.filter((e) => e.type === 'error'),
  };
}

const lines = (...values: unknown[]): string => values.map((v) => JSON.stringify(v)).join('\n') + '\n';

// ---- Claude Code ---------------------------------------------------------------------------------------------------

test('claude-stream-json: the captured run streams "ok", names the model and reports exact usage', () => {
  const raw = readFileSync(join(FIXTURES, 'claude-stream-json.jsonl'), 'utf8');
  for (const size of [raw.length, 7, 1]) {
    const got = sum(parseOutput('claude-stream-json', pieces(raw, size)));
    assert.equal(got.streamed, 'ok');
    assert.equal(got.final, 'ok');
    assert.equal(got.model, 'claude-haiku-5-5');
    // input_tokens + cache_creation_input_tokens + cache_read_input_tokens
    assert.deepEqual(got.usage, { input: 658, output: 4 });
    assert.equal(got.errors.length, 0);
  }
});

test('claude-stream-json: a character split across chunks, max_tokens, and a subagent ignored', () => {
  const stream = lines(
    { type: 'stream_event', event: { type: 'content_block_delta', delta: { type: 'text_delta', text: 'héllo 世界' } }, parent_tool_use_id: null },
    { type: 'stream_event', event: { type: 'content_block_delta', delta: { type: 'text_delta', text: 'NOT' } }, parent_tool_use_id: 'toolu_1' },
    { type: 'stream_event', event: { type: 'message_delta', delta: { stop_reason: 'max_tokens' } } },
    { type: 'result', subtype: 'success', is_error: false, result: 'héllo 世界' },
  );
  const got = sum(parseOutput('claude-stream-json', pieces(stream, 3)));
  assert.equal(got.streamed, 'héllo 世界');
  assert.equal(got.stop, 'length');
  assert.equal(got.usage, undefined);
});

test('claude-stream-json: not signed in, a usage limit, and an unknown model are failures in its words', () => {
  const notSignedIn = sum(parseOutput('claude-stream-json', [bytes(lines({ type: 'result', subtype: 'success', is_error: true, result: 'Not logged in · Please run /login' }))]));
  assert.deepEqual(notSignedIn.errors, [{ type: 'error', code: 'session_expired', message: 'Not logged in · Please run /login' }]);
  const limited = sum(parseOutput('claude-stream-json', [bytes(lines({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', rateLimitType: 'five_hour' } }))]));
  assert.equal(limited.errors[0]?.type === 'error' && limited.errors[0].code, 'rate_limited');
  const allowed = sum(parseOutput('claude-stream-json', [bytes(lines({ type: 'rate_limit_event', rate_limit_info: { status: 'allowed' } }))]));
  assert.equal(allowed.errors.length, 0);
  const model = sum(parseOutput('claude-stream-json', [bytes(lines({ type: 'result', is_error: true, result: "There's an issue with the selected model (nope). It may not exist or you may not have access to it." }))]));
  assert.equal(model.errors[0]?.type === 'error' && model.errors[0].code, 'upstream_error');
  const assistant = sum(parseOutput('claude-stream-json', [bytes(lines({ type: 'assistant', error: 'authentication_failed', message: { content: [{ type: 'text', text: 'Invalid API key · Please run /login' }] } }))]));
  assert.equal(assistant.errors[0]?.type === 'error' && assistant.errors[0].code, 'session_expired');
});

// ---- Copilot -------------------------------------------------------------------------------------------------------

test('copilot-jsonl: the captured run streams "ok", names the model and reports exact usage', () => {
  const raw = readFileSync(join(FIXTURES, 'copilot-jsonl.jsonl'), 'utf8');
  for (const size of [raw.length, 13, 1]) {
    const got = sum(parseOutput('copilot-jsonl', pieces(raw, size)));
    assert.equal(got.streamed, 'ok');
    assert.equal(got.final, 'ok');
    assert.equal(got.model, 'claude-sonnet-5.5');
    assert.deepEqual(got.usage, { input: 3855, output: 4 });
    assert.equal(got.errors.length, 0);
  }
});

test('copilot-jsonl: errors, a failed model call, a non-zero result, and a subagent ignored', () => {
  const stream = lines(
    { type: 'assistant.message_delta', data: { deltaContent: 'sub', parentToolCallId: 'call_1' } },
    { type: 'session.error', data: { errorType: 'quota', message: 'You have no premium requests left this month.' } },
    { type: 'model.call_finished', data: { outcome: 'error' } },
    { type: 'result', exitCode: 1 },
  );
  const got = sum(parseOutput('copilot-jsonl', [bytes(stream)]));
  assert.equal(got.streamed, '');
  assert.deepEqual(
    got.errors.map((e) => e.type === 'error' && e.code),
    ['rate_limited', 'upstream_error', 'upstream_error'],
  );
  const auth = sum(parseOutput('copilot-jsonl', [bytes(lines({ type: 'session.error', data: { message: 'Not authenticated. Please run copilot login.' } }))]));
  assert.equal(auth.errors[0]?.type === 'error' && auth.errors[0].code, 'session_expired');
});

// ---- Cursor --------------------------------------------------------------------------------------------------------

test('cursor-stream-json: deltas count, flushes and the final repeat do not; no usage', () => {
  const stream = lines(
    { type: 'system', subtype: 'init', model: 'Claude 4 Sonnet', session_id: 's' },
    { type: 'user', message: { role: 'user', content: [{ type: 'text', text: 'hi' }] } },
    { type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Hel' }] }, timestamp_ms: 1 },
    { type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'lo' }] }, timestamp_ms: 2 },
    { type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Hello' }] }, timestamp_ms: 3, model_call_id: 'm' },
    { type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: 'Hello' }] } },
    { type: 'result', subtype: 'success', is_error: false, result: 'Hello', duration_ms: 10 },
  );
  const got = sum(parseOutput('cursor-stream-json', pieces(stream, 5)));
  assert.equal(got.streamed, 'Hello');
  assert.equal(got.final, 'Hello');
  assert.equal(got.model, 'Claude 4 Sonnet');
  assert.equal(got.usage, undefined);
  // Without partial output: whole messages only, the final text from them when no result came.
  const whole = sum(parseOutput('cursor-stream-json', [bytes(lines({ type: 'assistant', message: { content: [{ type: 'text', text: 'All of it' }] } }))]));
  assert.equal(whole.streamed, '');
  assert.equal(whole.final, 'All of it');
  const failed = sum(parseOutput('cursor-stream-json', [bytes(lines({ type: 'result', subtype: 'error', is_error: true, result: 'Rate limit exceeded' }))]));
  assert.equal(failed.errors[0]?.type === 'error' && failed.errors[0].code, 'rate_limited');
});

test('cursor-stream-json: the captured run streams "ok", skips the reasoning and reports usage', () => {
  const raw = readFileSync(join(FIXTURES, 'cursor-stream-json.jsonl'), 'utf8');
  for (const size of [raw.length, 7, 1]) {
    const got = sum(parseOutput('cursor-stream-json', pieces(raw, size)));
    assert.equal(got.streamed, 'ok');
    assert.equal(got.final, 'ok');
    assert.equal(got.model, 'Auto');
    assert.deepEqual(got.usage, { input: 15255, output: 29 });
    assert.equal(got.errors.length, 0);
  }
});

test('the captured Cursor refusal to run in an untrusted folder reads as a plain failure', () => {
  const tail = stderrTail(readFileSync(join(FIXTURES, 'cursor-trust-required.stderr.txt'), 'utf8'));
  assert.match(tail, /Workspace Trust Required/);
  assert.match(tail, /--trust/);
  assert.equal(cliError(tail).code, 'upstream_error');
});

// ---- Codex ---------------------------------------------------------------------------------------------------------

test('codex-jsonl: the captured run answers "ok" and reports exact usage', () => {
  const raw = readFileSync(join(FIXTURES, 'codex-jsonl.jsonl'), 'utf8');
  for (const size of [raw.length, 7, 1]) {
    const got = sum(parseOutput('codex-jsonl', pieces(raw, size)));
    assert.equal(got.streamed, '');
    assert.equal(got.final, 'ok');
    assert.deepEqual(got.usage, { input: 16778, output: 5 });
    assert.equal(got.errors.length, 0);
  }
});

test('codex-jsonl: the last agent message is the answer, usage from turn.completed, failures', () => {
  const stream = lines(
    { type: 'thread.started', thread_id: 't' },
    { type: 'turn.started' },
    { type: 'item.completed', item: { id: 'item_0', type: 'reasoning', text: 'thinking' } },
    { type: 'error', message: 'Reconnecting... 1/5' },
    { type: 'item.completed', item: { id: 'item_1', type: 'agent_message', text: 'First.' } },
    { type: 'item.completed', item: { id: 'item_2', type: 'agent_message', text: 'The answer.' } },
    { type: 'turn.completed', usage: { input_tokens: 100, cached_input_tokens: 80, output_tokens: 7 } },
  );
  const got = sum(parseOutput('codex-jsonl', pieces(stream, 9)));
  assert.equal(got.streamed, '');
  assert.equal(got.final, 'The answer.');
  assert.deepEqual(got.usage, { input: 100, output: 7 });
  assert.equal(got.errors.length, 0);
  const failed = sum(parseOutput('codex-jsonl', [bytes(lines({ type: 'turn.failed', error: { message: "You've hit your usage limit." } }))]));
  assert.equal(failed.errors[0]?.type === 'error' && failed.errors[0].code, 'rate_limited');
  const onlyError = sum(parseOutput('codex-jsonl', [bytes(lines({ type: 'error', message: 'Not logged in. Run codex login.' }))]));
  assert.equal(onlyError.errors[0]?.type === 'error' && onlyError.errors[0].code, 'session_expired');
});

// ---- text, and lines that are not events -----------------------------------------------------------------------------

test('text: every byte is the answer, split characters joined; JSON readers skip what is not an object', () => {
  const got = sum(parseOutput('text', pieces('naïve — ok\n', 1)));
  assert.equal(got.streamed, 'naïve — ok\n');
  assert.equal(got.usage, undefined);
  const noise = sum(parseOutput('claude-stream-json', [bytes('Warning: something\n[1,2]\n{broken\n'), bytes(lines({ type: 'result', result: 'fine' }).trimEnd())]));
  assert.equal(noise.final, 'fine');
});

// ---- arguments and prompt ------------------------------------------------------------------------------------------

test('buildArgs: groups are passed whole or left out whole; filled in once; images repeat their group', () => {
  const args = ['-p', '--system-prompt', '${system}', ['--model', '${model}'], ['--effort', '${effort}'], ['--attach', '${image}'], '--', '${prompt}'];
  assert.deepEqual(buildArgs(args, { system: 'S', prompt: 'say ${model}', model: 'haiku', effort: 'low', images: ['/a.png', '/b.png'] }), [
    '-p', '--system-prompt', 'S', '--model', 'haiku', '--effort', 'low', '--attach', '/a.png', '--attach', '/b.png', '--', 'say ${model}',
  ]);
  assert.deepEqual(buildArgs(args, { system: 'S', prompt: 'P' }), ['-p', '--system-prompt', 'S', '--', 'P']);
  assert.deepEqual(buildArgs(args, { system: 'S', prompt: 'P', model: '' }), ['-p', '--system-prompt', 'S', '--', 'P']);
  assert.deepEqual(buildArgs(['-c', ['-c', 'effort="${effort}"']], { system: '', prompt: '', effort: 'high' }), ['-c', '-c', 'effort="high"']);
  assert.equal(takesSystem(args), true);
  assert.equal(takesSystem(['-p', ['--model', '${model}']]), false);
});

test('renderPrompt: one user turn as is; a conversation with role markers; instructions first when asked', () => {
  assert.equal(renderPrompt([{ role: 'user', content: 'Hello' }]), 'Hello');
  assert.equal(renderPrompt([{ role: 'user', content: 'Hello' }], 'Be brief.'), '<instructions>\nBe brief.\n</instructions>\n\nHello');
  const conversation = renderPrompt([
    { role: 'user', content: 'A' },
    { role: 'assistant', content: 'B' },
    { role: 'user', content: 'C' },
  ]);
  assert.match(conversation, /^<conversation>\n\n\[User\]\nA\n\n\[Assistant\]\nB\n\n\[User\]\nC\n\n<\/conversation>\n\nWrite the next reply of the Assistant/);
  // Never taken for an option.
  assert.equal(renderPrompt([{ role: 'user', content: '--help' }]), '\n--help');
});
