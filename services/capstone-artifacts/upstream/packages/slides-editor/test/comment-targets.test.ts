import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { targetInstructions, targetKeyDown, targetKeyUp, targetPoint, type TargetKey } from '../src/lib/comment-targets.ts';

const key = (k: string, more: Partial<TargetKey> = {}): TargetKey => ({
  key: k,
  code: k === ' ' ? 'Space' : k,
  altKey: false,
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  repeat: false,
  defaultPrevented: false,
  composing: false,
  own: true,
  ...more,
});

describe('comment-mode keyboard targets', () => {
  it('comment on Enter as it goes down, and on Space as it comes up where it went down', () => {
    assert.equal(targetKeyDown(key('Enter')), 'comment');
    assert.equal(targetKeyDown(key(' ')), 'space');
    assert.equal(targetKeyUp(key(' '), true), true);
    assert.equal(targetKeyUp(key(' '), false), false);
  });

  it('let repeats, chords, composing keys, handled keys and keys from inside go by', () => {
    assert.equal(targetKeyDown(key(' ', { repeat: true })), 'repeat');
    assert.equal(targetKeyDown(key('Enter', { metaKey: true })), null);
    assert.equal(targetKeyDown(key('Enter', { composing: true })), null);
    assert.equal(targetKeyDown(key('Enter', { own: false })), null);
    assert.equal(targetKeyDown(key('a')), null);
    // A Space whose release went to dragging the stage comments on nothing.
    assert.equal(targetKeyUp(key(' ', { defaultPrevented: true }), true), false);
  });

  it('place the comment at the top-right corner, inside small boxes too', () => {
    assert.deepEqual(targetPoint({ x: 10, y: 20, w: 200, h: 100 }), { x: 194, y: 36 });
    assert.deepEqual(targetPoint({ x: 0, y: 0, w: 20, h: 40 }), { x: 15, y: 5 });
  });

  it('say how to comment and where Tab goes', () => {
    assert.equal(targetInstructions('element', false), 'Enter or Space comments on this; Escape leaves comment mode');
    assert.match(targetInstructions('slide', true), /Tab moves to the things on it/);
    assert.doesNotMatch(targetInstructions('slide', false), /Tab/);
  });
});
