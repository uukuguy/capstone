import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { readSse } from '../src/sse.ts';

function streamOf(chunks: Uint8Array[], onCancel?: () => void): ReadableStream<Uint8Array> {
  let index = 0;
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index < chunks.length) {
        controller.enqueue(chunks[index++]!);
      } else {
        controller.close();
      }
    },
    cancel() {
      onCancel?.();
    },
  });
}

describe('readSse', () => {
  it('cancels the underlying stream when the consumer breaks early', async () => {
    const encoder = new TextEncoder();
    let cancelled = false;
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: first\n\ndata: [DONE]\n\n'));
      },
      cancel() {
        cancelled = true;
      },
    });

    const received: string[] = [];
    for await (const message of readSse(body)) {
      if (message.data === '[DONE]') break;
      received.push(message.data);
    }

    assert.deepEqual(received, ['first']);
    assert.equal(cancelled, true);
  });

  it('cancels the underlying stream when the consumer throws', async () => {
    const encoder = new TextEncoder();
    let cancelled = false;
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: boom\n\n'));
      },
      cancel() {
        cancelled = true;
      },
    });

    await assert.rejects(async () => {
      for await (const _message of readSse(body)) {
        throw new Error('stop');
      }
    }, /stop/);

    assert.equal(cancelled, true);
  });

  it('does not cancel a stream that ends cleanly and keeps a trailing complete event without a blank line', async () => {
    const encoder = new TextEncoder();
    let cancelled = false;
    let chunks = 0;
    const body = streamOf(
      [
        encoder.encode(': keepalive\r\nevent: delta\r\ndata: hello\r'),
        encoder.encode('\ndata: world\r\n\r\ndata: final\n'),
      ],
      () => {
        cancelled = true;
      },
    );

    const messages = [];
    for await (const message of readSse(body, () => {
      chunks++;
    })) {
      messages.push(message);
    }

    assert.equal(chunks, 2);
    assert.equal(cancelled, false);
    assert.deepEqual(messages, [
      { event: 'delta', data: 'hello\nworld' },
      { data: 'final' },
    ]);
  });

  it('flushes trailing incomplete UTF-8 bytes at EOF so truncated events are not emitted', async () => {
    const encoder = new TextEncoder();
    // Complete first data line followed by the leading two bytes of a 3-byte UTF-8 character (`€` = E2 82 AC).
    const prefix = encoder.encode('data: part1\n');
    const truncated = new Uint8Array(prefix.length + 2);
    truncated.set(prefix);
    truncated.set([0xe2, 0x82], prefix.length);

    const messages = [];
    for await (const message of readSse(streamOf([truncated]))) {
      messages.push(message);
    }

    assert.deepEqual(messages, []);
  });
});
