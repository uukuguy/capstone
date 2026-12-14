/** Tests of the "Scroll to zoom" choice the canvases share. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, describe, it } from 'node:test';
import { onWheelZoomsChange, setWheelZooms, wheelZooms } from '../src/wheel-zoom.ts';

/** A Storage kept in a Map, or one whose every call throws. */
function storage(broken = false): Storage {
  const items = new Map<string, string>();
  const check = (): void => {
    if (broken) throw new Error('storage is unavailable');
  };
  return {
    get length() {
      return items.size;
    },
    key: (index) => [...items.keys()][index] ?? null,
    getItem: (key) => (check(), items.get(key) ?? null),
    setItem: (key, value) => (check(), void items.set(key, value)),
    removeItem: (key) => (check(), void items.delete(key)),
    clear: () => items.clear(),
  };
}

const saved = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
const useStorage = (value: Storage): void => void Object.defineProperty(globalThis, 'localStorage', { value, configurable: true });

describe('wheelZooms', () => {
  beforeEach(() => useStorage(storage()));
  afterEach(() => {
    if (saved) Object.defineProperty(globalThis, 'localStorage', saved);
    else delete (globalThis as { localStorage?: Storage }).localStorage;
  });

  it('is off until it is turned on, and off again after', () => {
    assert.equal(wheelZooms(), false);
    setWheelZooms(true);
    assert.equal(wheelZooms(), true);
    setWheelZooms(false);
    assert.equal(wheelZooms(), false);
    assert.equal(localStorage.length, 0, 'off leaves nothing behind');
  });

  it('tells listeners of a change until they stop listening', () => {
    const heard: boolean[] = [];
    const stop = onWheelZoomsChange(() => heard.push(wheelZooms()));
    setWheelZooms(true);
    setWheelZooms(false);
    stop();
    setWheelZooms(true);
    assert.deepEqual(heard, [true, false]);
  });

  it('stays off when storage cannot be used', () => {
    useStorage(storage(true));
    assert.doesNotThrow(() => setWheelZooms(true));
    assert.equal(wheelZooms(), false);
  });
});
