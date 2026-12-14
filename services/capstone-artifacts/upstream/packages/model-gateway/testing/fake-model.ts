/**
 * A fake model server for tests (Node only): one HTTP server that speaks the OpenAI Chat Completions, Anthropic
 * Messages and Gemini `streamGenerateContent` streaming protocols, answering each request from a script.
 *
 * - Point a source at {@link FakeModelServer.baseUrls}`[kind]`.
 * - Queue replies with {@link FakeModelServer.script} (one per request, in order), or answer from a function with
 *   {@link FakeModelServer.handle}; with neither, every request is answered `ok`.
 * - Every request is recorded (headers and body), with whether the client went away before the answer ended.
 * - CORS preflights are answered permissively, so a browser page can use it too (and a private-network preflight is
 *   allowed); `cors: false`, or `cors: {origins}` without the page's origin, answers without CORS headers, as an
 *   endpoint that refuses browsers does. Preflights are recorded apart ({@link FakeModelServer.preflights}).
 */

import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';

/** A protocol the fake speaks. */
export type FakeProtocol = 'openai' | 'anthropic' | 'gemini';

/** One scripted answer. */
export interface FakeReply {
  /** The text, as one chunk or as the chunks to send. */
  text?: string | string[];
  /** Wait before each chunk, ms. */
  chunkDelayMs?: number;
  /** Tool calls the model makes (the round then ends with a tool stop). */
  toolCalls?: Array<{ id?: string; name: string; input?: Record<string, unknown> }>;
  /** How the round ends without tool calls: `end` (default), `length` (the output cap) or `refusal`. */
  stop?: 'end' | 'length' | 'refusal';
  usage?: { input: number; output: number };
  /** The model the answer names; default: the requested one. */
  model?: string;
  /** Answer with this HTTP error status instead of a stream. */
  status?: number;
  /** The error message (with `status`). */
  error?: string;
  /** Destroy the connection after this many text chunks, before the stream ends. */
  dropAfterChunks?: number;
  /** Send the stream's headers, then nothing (until the client goes away). */
  hang?: boolean;
}

/** One request the fake received. */
export interface FakeRequest {
  protocol: FakeProtocol | 'models';
  method: string;
  path: string;
  /** The model the request named (from the body, or the Gemini path). */
  model: string;
  headers: IncomingMessage['headers'];
  body: any;
  /** The client went away before the answer ended. */
  aborted: boolean;
}

/** The running fake. */
export interface FakeModelServer {
  /** `http://127.0.0.1:<port>` */
  url: string;
  /** The base URL a source of each kind takes. */
  baseUrls: Record<FakeProtocol, string>;
  /** Every request so far, in order. */
  requests: FakeRequest[];
  /** Queues replies, one per request. */
  script(...replies: FakeReply[]): void;
  /** Answers requests the queue does not (null: back to `ok`). */
  handle(handler: ((request: FakeRequest) => FakeReply) | null): void;
  /** Model ids the model-list endpoints answer with. */
  models: string[];
  /** Every CORS preflight (`OPTIONS`) so far, in order: what a browser asked before its request. */
  preflights: FakeRequest[];
  close(): Promise<void>;
}

/** {@link startFakeModel}'s options. */
export interface FakeModelOptions {
  models?: string[];
  /** Which browser origins get CORS headers: every one (default), none (`false`), or these. */
  cors?: false | { origins: string[] };
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

function cors(req: IncomingMessage, res: ServerResponse, allowed: FakeModelOptions['cors']): void {
  const origin = typeof req.headers.origin === 'string' ? req.headers.origin : '';
  if (allowed === false || (allowed && !allowed.origins.includes(origin))) return;
  res.setHeader('access-control-allow-origin', '*');
  if (req.headers['access-control-request-private-network'] === 'true') res.setHeader('access-control-allow-private-network', 'true');
  res.setHeader('access-control-allow-methods', 'GET, POST, OPTIONS');
  res.setHeader('access-control-allow-headers', req.headers['access-control-request-headers'] ?? '*');
  res.setHeader('access-control-max-age', '600');
}

function protocolOf(path: string): FakeProtocol | 'models' | null {
  if (path.endsWith('/chat/completions')) return 'openai';
  if (path.endsWith('/messages')) return 'anthropic';
  if (path.includes(':streamGenerateContent') || path.includes(':generateContent')) return 'gemini';
  if (/\/models\/?$/.test(path)) return 'models';
  return null;
}

async function readBody(req: IncomingMessage): Promise<any> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  const text = Buffer.concat(chunks).toString('utf8');
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** The error body each protocol answers with. */
function errorBody(protocol: FakeProtocol, status: number, message: string): unknown {
  if (protocol === 'anthropic') {
    const type = status === 401 ? 'authentication_error' : status === 429 ? 'rate_limit_error' : status === 404 ? 'not_found_error' : status >= 500 ? 'api_error' : 'invalid_request_error';
    return { type: 'error', error: { type, message } };
  }
  if (protocol === 'gemini') {
    const statusName = status === 401 ? 'UNAUTHENTICATED' : status === 429 ? 'RESOURCE_EXHAUSTED' : status === 404 ? 'NOT_FOUND' : status >= 500 ? 'INTERNAL' : 'INVALID_ARGUMENT';
    return { error: { code: status, message, status: statusName } };
  }
  return { error: { message, type: status === 401 ? 'invalid_request_error' : 'error', code: null } };
}

const defaultMessage = (status: number): string =>
  status === 401 ? 'Incorrect API key provided.' : status === 429 ? 'Rate limit reached.' : status === 404 ? 'The model does not exist.' : status >= 500 ? 'Internal server error.' : 'Bad request.';

/** The stream events of a reply, in a protocol's wire form, as `[chunkIndex | null, frame]` (text chunks are numbered). */
function frames(protocol: FakeProtocol, reply: FakeReply, model: string): Array<[number | null, string]> {
  const chunks = reply.text === undefined ? [] : Array.isArray(reply.text) ? reply.text : [reply.text];
  const calls = (reply.toolCalls ?? []).map((call, i) => ({ id: call.id ?? `call_fake_${i + 1}`, name: call.name, input: call.input ?? {} }));
  const usage = reply.usage ?? { input: 10, output: 5 };
  const name = reply.model ?? model;
  const out: Array<[number | null, string]> = [];
  const sse = (data: unknown, event?: string): string => `${event ? `event: ${event}\n` : ''}data: ${JSON.stringify(data)}\n\n`;
  if (protocol === 'openai') {
    out.push([null, sse({ id: 'chatcmpl-fake', object: 'chat.completion.chunk', model: name, choices: [{ index: 0, delta: { role: 'assistant', content: '' }, finish_reason: null }] })]);
    if (reply.stop === 'refusal') out.push([null, sse({ model: name, choices: [{ index: 0, delta: { refusal: chunks.join('') || 'I cannot help with that.' }, finish_reason: null }] })]);
    else chunks.forEach((text, i) => out.push([i, sse({ model: name, choices: [{ index: 0, delta: { content: text }, finish_reason: null }] })]));
    calls.forEach((call, index) => {
      out.push([null, sse({ model: name, choices: [{ index: 0, delta: { tool_calls: [{ index, id: call.id, type: 'function', function: { name: call.name, arguments: '' } }] }, finish_reason: null }] })]);
      out.push([null, sse({ model: name, choices: [{ index: 0, delta: { tool_calls: [{ index, function: { arguments: JSON.stringify(call.input) } }] }, finish_reason: null }] })]);
    });
    const finish = calls.length ? 'tool_calls' : reply.stop === 'length' ? 'length' : 'stop';
    out.push([null, sse({ model: name, choices: [{ index: 0, delta: {}, finish_reason: finish }] })]);
    out.push([null, sse({ model: name, choices: [], usage: { prompt_tokens: usage.input, completion_tokens: usage.output, total_tokens: usage.input + usage.output } })]);
    out.push([null, 'data: [DONE]\n\n']);
    return out;
  }
  if (protocol === 'anthropic') {
    out.push([
      null,
      sse(
        { type: 'message_start', message: { id: 'msg_fake', type: 'message', role: 'assistant', model: name, content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: usage.input, output_tokens: 0 } } },
        'message_start',
      ),
    ]);
    let index = 0;
    // (A refusal may stream some text first.)
    if (chunks.length) {
      out.push([null, sse({ type: 'content_block_start', index, content_block: { type: 'text', text: '' } }, 'content_block_start')]);
      chunks.forEach((text, i) => out.push([i, sse({ type: 'content_block_delta', index, delta: { type: 'text_delta', text } }, 'content_block_delta')]));
      out.push([null, sse({ type: 'content_block_stop', index }, 'content_block_stop')]);
      index++;
    }
    for (const call of calls) {
      out.push([null, sse({ type: 'content_block_start', index, content_block: { type: 'tool_use', id: call.id, name: call.name, input: {} } }, 'content_block_start')]);
      out.push([null, sse({ type: 'content_block_delta', index, delta: { type: 'input_json_delta', partial_json: JSON.stringify(call.input) } }, 'content_block_delta')]);
      out.push([null, sse({ type: 'content_block_stop', index }, 'content_block_stop')]);
      index++;
    }
    const stop = calls.length ? 'tool_use' : reply.stop === 'length' ? 'max_tokens' : reply.stop === 'refusal' ? 'refusal' : 'end_turn';
    out.push([null, sse({ type: 'message_delta', delta: { stop_reason: stop, stop_sequence: null }, usage: { output_tokens: usage.output } }, 'message_delta')]);
    out.push([null, sse({ type: 'message_stop' }, 'message_stop')]);
    return out;
  }
  // gemini
  chunks.forEach((text, i) => out.push([i, sse({ candidates: [{ content: { role: 'model', parts: [{ text }] }, index: 0 }], modelVersion: name })]));
  if (calls.length) {
    out.push([null, sse({ candidates: [{ content: { role: 'model', parts: calls.map((call) => ({ functionCall: { name: call.name, args: call.input } })) }, index: 0 }], modelVersion: name })]);
  }
  const finish = reply.stop === 'length' ? 'MAX_TOKENS' : reply.stop === 'refusal' ? 'SAFETY' : 'STOP';
  out.push([
    null,
    sse({
      candidates: [{ content: { role: 'model', parts: [] }, finishReason: finish, index: 0 }],
      usageMetadata: { promptTokenCount: usage.input, candidatesTokenCount: usage.output, totalTokenCount: usage.input + usage.output },
      modelVersion: name,
    }),
  ]);
  return out;
}

/** Starts the fake on a free local port. */
export async function startFakeModel(options: FakeModelOptions = {}): Promise<FakeModelServer> {
  const queue: FakeReply[] = [];
  let handler: ((request: FakeRequest) => FakeReply) | null = null;
  const requests: FakeRequest[] = [];
  const preflights: FakeRequest[] = [];
  const server = createServer((req, res) => {
    void serve(req, res).catch(() => {
      if (!res.headersSent) res.writeHead(500);
      res.end();
    });
  });
  const fake: FakeModelServer = {
    url: '',
    baseUrls: { openai: '', anthropic: '', gemini: '' },
    requests,
    preflights,
    models: options.models ?? ['fake-quick', 'fake-default', 'fake-complex'],
    script: (...replies) => queue.push(...replies),
    handle: (next) => {
      handler = next;
    },
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections();
        server.close(() => resolve());
      }),
  };

  async function serve(req: IncomingMessage, res: ServerResponse): Promise<void> {
    cors(req, res, options.cors);
    if (req.method === 'OPTIONS') {
      const at = new URL(req.url ?? '/', 'http://fake');
      preflights.push({ protocol: protocolOf(at.pathname) ?? 'models', method: 'OPTIONS', path: at.pathname + at.search, model: '', headers: req.headers, body: null, aborted: false });
      res.writeHead(204);
      res.end();
      return;
    }
    const url = new URL(req.url ?? '/', 'http://fake');
    const protocol = protocolOf(url.pathname);
    const body = await readBody(req);
    const geminiModel = /\/models\/([^/:]+):/.exec(url.pathname)?.[1];
    const record: FakeRequest = {
      protocol: protocol ?? 'models',
      method: req.method ?? 'GET',
      path: url.pathname + url.search,
      model: geminiModel ? decodeURIComponent(geminiModel) : typeof body?.model === 'string' ? body.model : '',
      headers: req.headers,
      body,
      aborted: false,
    };
    if (!protocol) {
      res.writeHead(404, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: { message: 'Not found.' } }));
      return;
    }
    requests.push(record);
    if (protocol === 'models') {
      res.writeHead(200, { 'content-type': 'application/json' });
      const list = url.pathname.includes('/v1beta/')
        ? { models: fake.models.map((id) => ({ name: `models/${id}` })) }
        : { data: fake.models.map((id) => ({ id, type: 'model', object: 'model' })) };
      res.end(JSON.stringify(list));
      return;
    }
    const reply = queue.shift() ?? handler?.(record) ?? { text: 'ok' };
    let ended = false;
    res.on('close', () => {
      if (!ended) record.aborted = true;
    });
    if (reply.status) {
      res.writeHead(reply.status, { 'content-type': 'application/json' });
      res.end(JSON.stringify(errorBody(protocol, reply.status, reply.error ?? defaultMessage(reply.status))));
      ended = true;
      return;
    }
    res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache', connection: 'keep-alive' });
    res.flushHeaders();
    if (reply.hang) return; // until the client goes away
    for (const [chunk, frame] of frames(protocol, reply, record.model)) {
      if (res.destroyed) return;
      if (chunk !== null) {
        if (reply.dropAfterChunks !== undefined && chunk >= reply.dropAfterChunks) {
          ended = true;
          await sleep(20); // let what was written reach the client first
          res.socket?.destroy();
          return;
        }
        if (reply.chunkDelayMs) await sleep(reply.chunkDelayMs);
        if (res.destroyed) return;
      }
      res.write(frame);
    }
    ended = true;
    res.end();
  }

  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as AddressInfo;
  fake.url = `http://127.0.0.1:${port}`;
  fake.baseUrls = { openai: `${fake.url}/v1`, anthropic: fake.url, gemini: fake.url };
  return fake;
}
