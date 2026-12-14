/**
 * `pending.ts`: a table of calls waiting for their answer. Every way a call can end (answer, rejection, deadline,
 * abort, `rejectAll`) is checked to end it once, leave no timer armed and no listener on its signal, and run
 * `onSettled` once after that cleanup. Timers are `node:test` mock timers; signals count their listeners.
 */

import assert from 'node:assert/strict';
import { describe, it, type TestContext } from 'node:test';
import { PendingCalls, type PendingOptions } from '../src/pending.ts';

/** A real signal whose abort listeners are counted: `live()` is how many are on it now. */
function countedSignal(controller = new AbortController()): { controller: AbortController; signal: AbortSignal; live: () => number; added: () => number } {
  const { signal } = controller;
  const listeners = new Set<unknown>();
  let added = 0;
  const add = signal.addEventListener.bind(signal);
  const remove = signal.removeEventListener.bind(signal);
  signal.addEventListener = ((type: string, listener: EventListenerOrEventListenerObject, options?: boolean | AddEventListenerOptions) => {
    if (type === 'abort') {
      added++;
      listeners.add(listener);
    }
    add(type, listener, options);
  }) as typeof signal.addEventListener;
  signal.removeEventListener = ((type: string, listener: EventListenerOrEventListenerObject, options?: boolean | EventListenerOptions) => {
    if (type === 'abort') listeners.delete(listener);
    remove(type, listener, options);
  }) as typeof signal.removeEventListener;
  // A `once` listener leaves by itself when it fires.
  signal.addEventListener('abort', () => listeners.clear());
  added = 0;
  listeners.clear();
  return { controller, signal, live: () => listeners.size, added: () => added };
}

/** Counts the timers armed and cleared while `t` runs (mock timers on). */
function countTimers(t: TestContext): () => number {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const armed = new Set<unknown>();
  const realSet = globalThis.setTimeout;
  const realClear = globalThis.clearTimeout;
  globalThis.setTimeout = ((...args: Parameters<typeof setTimeout>) => {
    const [handler, ...rest] = args;
    const timer: ReturnType<typeof setTimeout> = realSet(
      (...a: unknown[]) => {
        armed.delete(timer);
        (handler as (...a: unknown[]) => void)(...a);
      },
      ...(rest as [number]),
    );
    armed.add(timer);
    return timer;
  }) as typeof setTimeout;
  globalThis.clearTimeout = ((timer: ReturnType<typeof setTimeout>) => {
    armed.delete(timer);
    realClear(timer);
  }) as typeof clearTimeout;
  t.after(() => {
    globalThis.setTimeout = realSet;
    globalThis.clearTimeout = realClear;
  });
  return () => armed.size;
}

/** The outcome of `promise`, once it settles. */
async function outcome<T>(promise: Promise<T>): Promise<{ value?: T; error?: unknown }> {
  try {
    return { value: await promise };
  } catch (error) {
    return { error };
  }
}

/** Every way a waiting call can end, each with its expected outcome. */
const endings: Array<{ name: string; end: (calls: PendingCalls<string, string>, controller: AbortController, t: TestContext) => void; expect: (o: { value?: string; error?: unknown }) => void }> = [
  { name: 'resolve', end: (calls) => assert.equal(calls.resolve('a', 'yes'), true), expect: (o) => assert.equal(o.value, 'yes') },
  { name: 'reject', end: (calls) => assert.equal(calls.reject('a', 'no'), true), expect: (o) => assert.equal(o.error, 'no') },
  { name: 'timeout', end: (_calls, _c, t) => t.mock.timers.tick(1000), expect: (o) => assert.match(String((o.error as Error).message), /timed out/) },
  { name: 'abort', end: (_calls, controller) => controller.abort('gone'), expect: (o) => assert.equal(o.error, 'gone') },
  { name: 'rejectAll', end: (calls) => calls.rejectAll('down'), expect: (o) => assert.equal(o.error, 'down') },
];

describe('PendingCalls', () => {
  for (const ending of endings) {
    it(`ends a call once by ${ending.name}, leaving no timer and no listener, then runs onSettled once`, async (t) => {
      const timers = countTimers(t);
      const { controller, signal, live } = countedSignal();
      const calls = new PendingCalls<string, string>();
      const order: string[] = [];
      const answer = calls.wait('a', {
        timeoutMs: 1000,
        signal,
        onSettled: () => order.push(`settled timers=${timers()} listeners=${live()} has=${calls.has('a')}`),
      });
      answer.then(
        () => order.push('promise'),
        () => order.push('promise'),
      );
      assert.equal(calls.has('a'), true);
      assert.equal(calls.size, 1);
      assert.equal(timers(), 1);
      assert.equal(live(), 1);
      ending.end(calls, controller, t);
      ending.expect(await outcome(answer));
      assert.deepEqual(order, ['settled timers=0 listeners=0 has=false', 'promise']);
      assert.equal(timers(), 0);
      assert.equal(live(), 0);
      assert.equal(calls.size, 0);
      // Every later way to end it is a no-op.
      assert.equal(calls.resolve('a', 'late'), false);
      assert.equal(calls.reject('a', 'late'), false);
      assert.equal(calls.extend('a', 10), false);
      calls.rejectAll('late');
      controller.abort('late');
      t.mock.timers.tick(5000);
      await Promise.resolve();
      assert.equal(order.length, 2);
    });
  }

  it('rejects at once for a signal aborted already: nothing registered, no timer, no listener, onSettled once', async (t) => {
    const timers = countTimers(t);
    const controller = new AbortController();
    controller.abort('before');
    const { signal, added } = countedSignal(controller);
    const calls = new PendingCalls<string>();
    let settled = 0;
    let aborted = 0;
    const answer = calls.wait('a', { signal, timeoutMs: 1000, onSettled: () => settled++, onAbort: () => aborted++ });
    assert.equal(calls.has('a'), false);
    assert.equal(calls.size, 0);
    assert.equal(timers(), 0);
    assert.equal(added(), 0);
    assert.equal(settled, 1);
    assert.deepEqual(await outcome(answer), { error: 'before' });
    assert.equal(aborted, 0);
  });

  it('rejects with what onTimeout and onAbort return, and with the defaults when they return nothing', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const calls = new PendingCalls<string>();
    const order: string[] = [];
    const timedOut = calls.wait('t', { timeoutMs: 10, onTimeout: () => (order.push('onTimeout'), new Error('custom timeout')), onSettled: () => order.push('settled') });
    t.mock.timers.tick(10);
    assert.equal(((await outcome(timedOut)).error as Error).message, 'custom timeout');
    assert.deepEqual(order, ['onTimeout', 'settled']);

    const controller = new AbortController();
    const aborted = calls.wait('a', { signal: controller.signal, onAbort: (reason) => (order.push(`onAbort ${String(reason)}`), new Error('cancelled')) });
    controller.abort('why');
    assert.equal(((await outcome(aborted)).error as Error).message, 'cancelled');
    assert.equal(order.at(-1), 'onAbort why');

    const plain = new AbortController();
    const reason = calls.wait('b', { signal: plain.signal, onAbort: () => undefined });
    plain.abort('own reason');
    assert.deepEqual(await outcome(reason), { error: 'own reason' });
  });

  it('lets onTimeout settle the call itself, and then rejects nothing', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const calls = new PendingCalls<string, string | null>();
    let settled = 0;
    const answer = calls.wait('a', { timeoutMs: 10, onTimeout: () => void calls.resolve('a', null), onSettled: () => settled++ });
    t.mock.timers.tick(10);
    assert.deepEqual(await outcome(answer), { value: null });
    assert.equal(settled, 1);
  });

  it('ends the call with what a hook throws', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const calls = new PendingCalls<string>();
    const boom = new Error('boom');
    const answer = calls.wait('a', {
      timeoutMs: 10,
      onTimeout: () => {
        throw boom;
      },
    });
    t.mock.timers.tick(10);
    assert.equal((await outcome(answer)).error, boom);
    assert.equal(calls.size, 0);
  });

  it('moves the deadline with extend, and can remove it', async (t) => {
    const timers = countTimers(t);
    const calls = new PendingCalls<string>();
    const answer = calls.wait('a', { timeoutMs: 100 });
    t.mock.timers.tick(90);
    assert.equal(calls.extend('a', 1000), true);
    assert.equal(timers(), 1);
    t.mock.timers.tick(500);
    assert.equal(calls.has('a'), true);
    t.mock.timers.tick(500);
    assert.match(String(((await outcome(answer)).error as Error).message), /timed out after 1000 ms/);
    assert.equal(timers(), 0);

    const forever = calls.wait('b', { timeoutMs: 100 });
    assert.equal(calls.extend('b', 0), true);
    assert.equal(timers(), 0);
    t.mock.timers.tick(10_000);
    assert.equal(calls.has('b'), true);
    calls.resolve('b', 'done');
    assert.deepEqual(await outcome(forever), { value: 'done' });
  });

  it('arms no timer for a deadline that is absent, 0, negative, NaN or Infinity', (t) => {
    const timers = countTimers(t);
    const calls = new PendingCalls<number>();
    const deadlines: Array<number | undefined> = [undefined, 0, -5, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY];
    deadlines.forEach((timeoutMs, key) => void calls.wait(key, { timeoutMs }).catch(() => undefined));
    assert.equal(timers(), 0);
    t.mock.timers.tick(1_000_000);
    assert.equal(calls.size, deadlines.length);
    calls.rejectAll('end');
  });

  it('throws for a key that is already waiting', () => {
    const calls = new PendingCalls<string>();
    void calls.wait('a').catch(() => undefined);
    assert.throws(() => calls.wait('a'), /already waiting/);
    calls.rejectAll('end');
  });

  it('carries meta, and entries() is a snapshot safe to settle from', async () => {
    const calls = new PendingCalls<string, unknown, { cap: string }>();
    const answers = ['a', 'b', 'c'].map((key) => outcome(calls.wait(key, { meta: { cap: key.toUpperCase() } })));
    assert.deepEqual(calls.meta('b'), { cap: 'B' });
    assert.equal(calls.meta('nope'), undefined);
    for (const [key, meta] of calls.entries()) {
      // Settling the next one too while iterating must not skip or repeat anything.
      if (key === 'a') calls.resolve('b', 'early');
      if (key === 'b') assert.equal(calls.resolve(key, 'again'), false);
      else calls.resolve(key, meta?.cap);
    }
    assert.deepEqual(await Promise.all(answers), [{ value: 'A' }, { value: 'early' }, { value: 'C' }]);
  });

  it('rejectAll rejects each call once, with an error per key, while settle handlers register new calls', async () => {
    const calls = new PendingCalls<string, unknown, number>();
    const later: Array<Promise<{ value?: unknown; error?: unknown }>> = [];
    const answers = ['a', 'b'].map((key, index) =>
      outcome(
        calls.wait(key, {
          meta: index,
          // A call that ends registers the next one under the same key and a new one.
          onSettled: () => {
            later.push(outcome(calls.wait(key)), outcome(calls.wait(`${key}2`)));
          },
        }),
      ),
    );
    calls.rejectAll((key: string, meta: number | undefined) => `${key}:${meta}`);
    assert.deepEqual(await Promise.all(answers), [{ error: 'a:0' }, { error: 'b:1' }]);
    // The new calls wait: rejectAll ends only what waited when it began.
    assert.deepEqual(calls.entries().map(([key]) => key).sort(), ['a', 'a2', 'b', 'b2']);
    calls.rejectAll('end');
    assert.equal((await Promise.all(later)).every((o) => o.error === 'end'), true);
  });

  it('runs onSettled once whatever ends the call, even when several endings race', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const controller = new AbortController();
    const calls = new PendingCalls<string>();
    let settled = 0;
    const options: PendingOptions<undefined> = { timeoutMs: 5, signal: controller.signal, onSettled: () => settled++, onAbort: () => void calls.resolve('a', 'from onAbort') };
    const answer = calls.wait('a', options);
    controller.abort();
    t.mock.timers.tick(5);
    calls.reject('a', 'late');
    calls.rejectAll('late');
    assert.deepEqual(await outcome(answer), { value: 'from onAbort' });
    assert.equal(settled, 1);
  });
});
