/**
 * `src/testing-ws.ts` is a copy of the server SDK's WebSocket server: the copy, past its one-line header,
 * must match `packages/server-sdk/src/ws.ts` byte for byte.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const original = new URL('../../server-sdk/src/ws.ts', import.meta.url);
const copy = new URL('../src/testing-ws.ts', import.meta.url);

/** The copy without its leading `//` header line and the blank line after it. */
function body(text: string): string {
  const header = /^\/\/[^\n]*\n\n/.exec(text);
  return header ? text.slice(header[0].length) : text;
}

test('src/testing-ws.ts matches packages/server-sdk/src/ws.ts', () => {
  const expected = readFileSync(original, 'utf8');
  const actual = body(readFileSync(copy, 'utf8'));
  assert.ok(
    actual === expected,
    'packages/harness-kit/src/testing-ws.ts differs from packages/server-sdk/src/ws.ts. ' +
      'Copy packages/server-sdk/src/ws.ts over it, keeping its one-line header comment.',
  );
});
