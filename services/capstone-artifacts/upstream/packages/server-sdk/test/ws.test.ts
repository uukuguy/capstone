/**
 * `acceptWebSocket` and `WebSocketConnection` (src/ws.ts): handshake validation, fragmented messages,
 * interleaved control frames, total-size caps across fragments, and stopping delivery after `close()`.
 */
import assert from 'node:assert/strict';
import type { IncomingMessage } from 'node:http';
import { Duplex } from 'node:stream';
import { describe, it } from 'node:test';
import { acceptWebSocket, WebSocketConnection } from '../src/ws.ts';

function clientFrame(op: number, payload: Buffer, options: { fin?: boolean; mask?: boolean } = {}): Buffer {
  const fin = options.fin ?? true;
  const mask = options.mask ?? false;
  const len = payload.length;
  const first = (fin ? 0x80 : 0) | (op & 0x0f);
  const maskBit = mask ? 0x80 : 0;
  let header: Buffer;
  if (len < 126) {
    header = Buffer.from([first, maskBit | len]);
  } else if (len < 65536) {
    header = Buffer.alloc(4);
    header[0] = first;
    header[1] = maskBit | 126;
    header.writeUInt16BE(len, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = first;
    header[1] = maskBit | 127;
    header.writeBigUInt64BE(BigInt(len), 2);
  }
  if (!mask) return Buffer.concat([header, payload]);
  const key = Buffer.from([0x12, 0x34, 0x56, 0x78]);
  const masked = Buffer.from(payload);
  for (let i = 0; i < masked.length; i++) masked[i] = masked[i]! ^ key[i & 3]!;
  return Buffer.concat([header, key, masked]);
}

function makeSocket(): { socket: Duplex; sent: Buffer[] } {
  const sent: Buffer[] = [];
  const socket = new Duplex({
    read() {},
    write(chunk, _encoding, callback) {
      sent.push(Buffer.isBuffer(chunk) ? Buffer.from(chunk) : Buffer.from(String(chunk)));
      callback();
    },
  });
  return { socket, sent };
}

function closeCodeFrom(sent: Buffer[]): number | null {
  const raw = Buffer.concat(sent);
  if (raw.length < 4 || raw[0] !== 0x88 || raw[1] !== 2) return null;
  return raw.readUInt16BE(2);
}

describe('acceptWebSocket', () => {
  it('refuses a blank Sec-WebSocket-Key with 400', () => {
    const { socket, sent } = makeSocket();
    const req = { headers: { upgrade: 'websocket', 'sec-websocket-key': '   ' } } as unknown as IncomingMessage;
    const ws = acceptWebSocket(req, socket, Buffer.alloc(0));
    assert.equal(ws, null);
    assert.match(Buffer.concat(sent).toString('utf8'), /^HTTP\/1\.1 400 Bad Request/);
  });
});

describe('WebSocketConnection', () => {
  it('reassembles fragmented text messages with an interleaved ping', () => {
    const { socket, sent } = makeSocket();
    const ws = new WebSocketConnection(socket);
    const messages: string[] = [];
    ws.handlers.message = (text) => messages.push(text);

    socket.emit('data', clientFrame(0x1, Buffer.from('hello '), { fin: false, mask: true }));
    socket.emit('data', clientFrame(0x9, Buffer.from('hb'), { fin: true, mask: true }));
    socket.emit('data', clientFrame(0x0, Buffer.from('world'), { fin: true, mask: true }));

    assert.deepEqual(messages, ['hello world']);
    const pong = Buffer.concat(sent);
    assert.equal(pong[0], 0x8a);
    assert.equal(pong.subarray(2).toString('utf8'), 'hb');
    ws.close();
  });

  it('closes with 1009 when fragmented frames exceed the 16 MiB cap in total', () => {
    const { socket, sent } = makeSocket();
    const ws = new WebSocketConnection(socket);
    const messages: string[] = [];
    ws.handlers.message = (text) => messages.push(text);

    const nineMiB = Buffer.alloc(9 * 1024 * 1024);
    socket.emit('data', clientFrame(0x1, nineMiB, { fin: false }));
    assert.equal(ws.closed, false);

    socket.emit('data', clientFrame(0x0, nineMiB, { fin: true }));
    assert.equal(ws.closed, true);
    assert.equal(closeCodeFrom(sent), 1009);
    assert.deepEqual(messages, []);
  });

  it('closes with 1002 on an unexpected continuation frame or interleaved data frame', () => {
    {
      const { socket, sent } = makeSocket();
      const ws = new WebSocketConnection(socket);
      socket.emit('data', clientFrame(0x0, Buffer.from('orphan'), { fin: true }));
      assert.equal(ws.closed, true);
      assert.equal(closeCodeFrom(sent), 1002);
    }
    {
      const { socket, sent } = makeSocket();
      const ws = new WebSocketConnection(socket);
      socket.emit('data', clientFrame(0x1, Buffer.from('part1'), { fin: false }));
      socket.emit('data', clientFrame(0x1, Buffer.from('interleaved'), { fin: true }));
      assert.equal(ws.closed, true);
      assert.equal(closeCodeFrom(sent), 1002);
    }
  });

  it('closes with 1002 on fragmented or oversized control frames', () => {
    {
      const { socket, sent } = makeSocket();
      const ws = new WebSocketConnection(socket);
      socket.emit('data', clientFrame(0x9, Buffer.from('ping'), { fin: false }));
      assert.equal(ws.closed, true);
      assert.equal(closeCodeFrom(sent), 1002);
    }
    {
      const { socket, sent } = makeSocket();
      const ws = new WebSocketConnection(socket);
      socket.emit('data', clientFrame(0x9, Buffer.alloc(126), { fin: true }));
      assert.equal(ws.closed, true);
      assert.equal(closeCodeFrom(sent), 1002);
    }
  });

  it('stops delivering buffered frames once the message handler calls close()', () => {
    const { socket } = makeSocket();
    const ws = new WebSocketConnection(socket);
    const messages: string[] = [];
    ws.handlers.message = (text) => {
      messages.push(text);
      ws.close();
    };

    const twoFrames = Buffer.concat([
      clientFrame(0x1, Buffer.from('first'), { fin: true }),
      clientFrame(0x1, Buffer.from('second'), { fin: true }),
    ]);
    socket.emit('data', twoFrames);
    socket.emit('data', clientFrame(0x1, Buffer.from('third'), { fin: true }));

    assert.equal(ws.closed, true);
    assert.deepEqual(messages, ['first']);
  });
});
