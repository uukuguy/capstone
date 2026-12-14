/**
 * `stream.ts`: reading server-sent events and lines from bytes as they arrive. The event-stream rules are checked one
 * by one, then a mixed corpus is fed split at every byte offset (and one byte at a time) and must read the same as fed
 * whole. Last, `readSse` / `readLines` over a `ReadableStream`: the body is cancelled when the consumer stops early.
 */

import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { lineDecoder, readLines, readSse, sseDecoder, type SseDecoderOptions, type SseEvent } from '../src/stream.ts';

const utf8 = new TextEncoder();

/** The events of `chunks`, fed one after the other, then the end. */
function events(chunks: Array<string | Uint8Array>, options?: SseDecoderOptions): SseEvent[] {
  const decoder = sseDecoder(options);
  const out: SseEvent[] = [];
  for (const chunk of chunks) out.push(...decoder.push(typeof chunk === 'string' ? utf8.encode(chunk) : chunk));
  out.push(...decoder.end());
  return out;
}

function lines(chunks: Array<string | Uint8Array>): string[] {
  const decoder = lineDecoder();
  const out: string[] = [];
  for (const chunk of chunks) out.push(...decoder.push(typeof chunk === 'string' ? utf8.encode(chunk) : chunk));
  out.push(...decoder.end());
  return out;
}

/** A body of `chunks`; `cancelled` counts its cancels. `fail` errors it after the chunks instead of closing. */
function bodyOf(chunks: string[], fail?: Error): { body: ReadableStream<Uint8Array>; cancelled: () => number } {
  let index = 0;
  let cancels = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index < chunks.length) controller.enqueue(utf8.encode(chunks[index++]!));
      else if (fail) controller.error(fail);
      else controller.close();
    },
    cancel() {
      cancels++;
    },
  });
  return { body, cancelled: () => cancels };
}

describe('sseDecoder: the event-stream rules', () => {
  it('drops a leading BOM, and only a leading one', () => {
    assert.deepEqual(events(['\uFEFFdata: a\n\n']), [{ data: 'a' }]);
    assert.deepEqual(events(['data: a\n\n\uFEFFdata: b\n\n']), [{ data: 'a' }]);
  });

  it('ends a line with LF, CRLF or a bare CR', () => {
    assert.deepEqual(events(['data: a\n\n']), [{ data: 'a' }]);
    assert.deepEqual(events(['data: a\r\n\r\n']), [{ data: 'a' }]);
    assert.deepEqual(events(['data: a\r\r']), [{ data: 'a' }]);
    assert.deepEqual(events(['data: a\rdata: b\ndata: c\r\n\n']), [{ data: 'a\nb\nc' }]);
  });

  it('takes a CR ending one chunk and an LF starting the next as one line end', () => {
    assert.deepEqual(events(['data: a\r', '\ndata: b\r', '\n\r', '\n']), [{ data: 'a\nb' }]);
    // An empty chunk between the CR and the LF does not part them.
    assert.deepEqual(events(['data: a\r', new Uint8Array(0), '\n\n']), [{ data: 'a' }]);
  });

  it('skips a comment line', () => {
    assert.deepEqual(events([': hello\ndata: a\n:\n\n']), [{ data: 'a' }]);
  });

  it('splits a field at its first colon and takes one leading space off the value', () => {
    assert.deepEqual(events(['data:x\n\n']), [{ data: 'x' }]);
    assert.deepEqual(events(['data:  x\n\n']), [{ data: ' x' }]);
    assert.deepEqual(events(['data: a:b: c\n\n']), [{ data: 'a:b: c' }]);
  });

  it('reads a line with no colon as a field with an empty value', () => {
    assert.deepEqual(events(['data\n\n']), [{ data: '' }]);
    assert.deepEqual(events(['data\ndata\n\n']), [{ data: '\n' }]);
  });

  it('joins data lines with LF', () => {
    assert.deepEqual(events(['data: one\ndata: two\ndata: three\n\n']), [{ data: 'one\ntwo\nthree' }]);
  });

  it('takes event and id from the block, the last of each, and ignores an id containing NUL', () => {
    assert.deepEqual(events(['event: a\nevent: b\nid: 1\nid: 2\ndata: x\n\n']), [{ event: 'b', id: '2', data: 'x' }]);
    assert.deepEqual(events(['id: 1\0\ndata: x\n\n']), [{ data: 'x' }]);
    assert.deepEqual(events(['event:\ndata: x\n\n']), [{ event: '', data: 'x' }]);
  });

  it('ignores retry and unknown fields', () => {
    assert.deepEqual(events(['retry: 1000\nfoo: bar\nDATA: no\ndata: x\n\n']), [{ data: 'x' }]);
  });

  it('dispatches on a blank line only with data, and resets the block either way', () => {
    assert.deepEqual(events(['event: lonely\nid: 9\n\ndata: y\n\n']), [{ data: 'y' }]);
    assert.deepEqual(events(['\n\n\n']), []);
  });

  it('reports an id only on the event whose block carried it', () => {
    assert.deepEqual(events(['id: 1\ndata: a\n\ndata: b\n\n']), [{ id: '1', data: 'a' }, { data: 'b' }]);
  });

  it('decodes a character split across chunks as one character', () => {
    const bytes = utf8.encode('data: 你😀\n\n');
    assert.deepEqual(events([bytes.subarray(0, 8), bytes.subarray(8, 11), bytes.subarray(11)]), [{ data: '你😀' }]);
  });
});

describe('sseDecoder: chunk boundaries', () => {
  const CORPUS =
    '\uFEFF: a comment\n' +
    'event: greet\r\nid: 1\r\ndata: 你好\r\ndata:  two spaces\r\n\r\n' +
    'data: 😀 emoji\rdata\r\r' +
    'id: 2\nevent:\ndata:x\n\n' +
    'retry: 10\nunknown: y\ndata: last\n\n' +
    ': only a comment\n\n' +
    'data: 末尾 ✓\r\n\r\n';
  const EXPECTED: SseEvent[] = [
    { event: 'greet', id: '1', data: '你好\n two spaces' },
    { data: '😀 emoji\n' },
    { id: '2', event: '', data: 'x' },
    { data: 'last' },
    { data: '末尾 ✓' },
  ];
  const bytes = utf8.encode(CORPUS);

  it('reads the corpus whole', () => {
    assert.deepEqual(events([bytes]), EXPECTED);
  });

  it('reads the same split into two chunks at every byte offset', () => {
    for (let at = 0; at <= bytes.length; at++) {
      assert.deepEqual(events([bytes.subarray(0, at), bytes.subarray(at)]), EXPECTED, `split at ${at}`);
    }
  });

  it('reads the same one byte at a time', () => {
    const one = Array.from({ length: bytes.length }, (_, i) => bytes.subarray(i, i + 1));
    assert.deepEqual(events(one), EXPECTED);
  });

  it('reads the same at every split in each end mode', () => {
    for (const atEnd of ['discard', 'complete', 'all'] as const) {
      for (let at = 0; at <= bytes.length; at++) assert.deepEqual(events([bytes.subarray(0, at), bytes.subarray(at)], { atEnd }), EXPECTED, `${atEnd}, split at ${at}`);
    }
  });
});

describe('sseDecoder: an event the stream ends inside of', () => {
  const cases: Array<[string, string, Record<'discard' | 'complete' | 'all', SseEvent[]>]> = [
    ['after a blank line', 'data: a\n\n', { discard: [{ data: 'a' }], complete: [{ data: 'a' }], all: [{ data: 'a' }] }],
    ['after a complete line, no blank line', 'data: a\ndata: b\n', { discard: [], complete: [{ data: 'a\nb' }], all: [{ data: 'a\nb' }] }],
    ['after a CR, no blank line', 'data: a\r', { discard: [], complete: [{ data: 'a' }], all: [{ data: 'a' }] }],
    ['after a complete line and blank space', 'data: a\n  ', { discard: [], complete: [{ data: 'a' }], all: [{ data: 'a' }] }],
    ['in the middle of a line', 'data: a\ndata: b', { discard: [], complete: [], all: [{ data: 'a\nb' }] }],
    ['in the middle of a character', 'data: a\n\xff', { discard: [], complete: [], all: [{ data: 'a' }] }],
  ];
  for (const [name, text, want] of cases) {
    it(name, () => {
      const bytes = text.includes('\xff') ? new Uint8Array([...utf8.encode(text.replace('\xff', '')), 0xe2, 0x82]) : utf8.encode(text);
      for (const atEnd of ['discard', 'complete', 'all'] as const) assert.deepEqual(events([bytes], { atEnd }), want[atEnd], atEnd);
      assert.deepEqual(events([bytes]), want.discard, 'discard is the default');
    });
  }
});

describe('lineDecoder', () => {
  it('splits on LF and takes one CR off each line, keeping blank lines', () => {
    assert.deepEqual(lines(['a\r\nb\n\r\n\nc\r\r\n']), ['a', 'b', '', '', 'c\r']);
  });

  it('does not trim', () => {
    assert.deepEqual(lines(['  a  \n']), ['  a  ']);
  });

  it('decodes a character split across chunks as one character', () => {
    const bytes = utf8.encode('{"t":"你好😀"}\n');
    for (let at = 0; at <= bytes.length; at++) assert.deepEqual(lines([bytes.subarray(0, at), bytes.subarray(at)]), ['{"t":"你好😀"}'], `split at ${at}`);
  });

  it('gives an unterminated last line at the end, and nothing for an empty one', () => {
    assert.deepEqual(lines(['a\nb']), ['a', 'b']);
    assert.deepEqual(lines(['a\nb\r']), ['a', 'b']);
    assert.deepEqual(lines(['a\n']), ['a']);
    assert.deepEqual(lines(['a\n\r']), ['a']);
  });

  it('flushes the UTF-8 decoder at the end', () => {
    assert.deepEqual(lines([new Uint8Array([0x61, 0x0a, 0xe2, 0x82])]), ['a', '\uFFFD']);
  });
});

describe('readSse and readLines over a body', () => {
  it('reads every event and does not cancel a body that ends', async () => {
    const { body, cancelled } = bodyOf(['data: a\r', '\n\r\ndata: b\n\n']);
    let chunks = 0;
    const got: SseEvent[] = [];
    for await (const event of readSse(body, { onChunk: () => chunks++ })) got.push(event);
    assert.deepEqual(got, [{ data: 'a' }, { data: 'b' }]);
    assert.equal(chunks, 2);
    assert.equal(cancelled(), 0);
    assert.equal(body.locked, false);
  });

  it('passes the end mode on', async () => {
    const got: SseEvent[] = [];
    for await (const event of readSse(bodyOf(['data: a']).body, { atEnd: 'all' })) got.push(event);
    assert.deepEqual(got, [{ data: 'a' }]);
  });

  it('cancels the body when the consumer breaks out early', async () => {
    const sse = bodyOf(['data: a\n\ndata: b\n\n', 'data: c\n\n']);
    for await (const event of readSse(sse.body)) if (event.data === 'a') break;
    assert.equal(sse.cancelled(), 1);
    assert.equal(sse.body.locked, false);

    const ndjson = bodyOf(['1\n2\n', '3\n']);
    for await (const line of readLines(ndjson.body)) if (line === '1') break;
    assert.equal(ndjson.cancelled(), 1);
    assert.equal(ndjson.body.locked, false);
  });

  it('cancels the body when the consumer throws', async () => {
    const sse = bodyOf(['data: a\n\n', 'data: b\n\n']);
    await assert.rejects(async () => {
      for await (const _ of readSse(sse.body)) throw new Error('stop');
    }, /stop/);
    assert.equal(sse.cancelled(), 1);

    const ndjson = bodyOf(['1\n', '2\n']);
    await assert.rejects(async () => {
      for await (const _ of readLines(ndjson.body)) throw new Error('stop');
    }, /stop/);
    assert.equal(ndjson.cancelled(), 1);
  });

  it('throws a read error as it is, after what came before it', async () => {
    const broke = new Error('the connection broke');
    const got: string[] = [];
    await assert.rejects(async () => {
      for await (const event of readSse(bodyOf(['data: a\n\ndata: b'], broke).body, { atEnd: 'all' })) got.push(event.data);
    }, (error) => error === broke);
    assert.deepEqual(got, ['a']);

    const lineGot: string[] = [];
    await assert.rejects(async () => {
      for await (const line of readLines(bodyOf(['1\n2'], broke).body)) lineGot.push(line);
    }, (error) => error === broke);
    assert.deepEqual(lineGot, ['1']);
  });

  it('reads lines with the leftover at the end', async () => {
    const got: string[] = [];
    let chunks = 0;
    for await (const line of readLines(bodyOf(['{"a":1}\r\n\n{"b"', ':2}']).body, { onChunk: () => chunks++ })) got.push(line);
    assert.deepEqual(got, ['{"a":1}', '', '{"b":2}']);
    assert.equal(chunks, 2);
  });
});
