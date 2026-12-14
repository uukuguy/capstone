import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captionClock, captionKeyStep, captionWords, findCaption, inSource, nearestCaption, onTimeline, placedCaptions, tenths } from '../src/captions/timing.ts';
import { lineStartFor, startValue } from '../src/voiceover/lines.ts';
import { isPhotoFileLike, localVideoNames } from '../src/clips/media-kinds.ts';

test('a clip scene maps its video seconds onto the timeline, its length set by hand included', () => {
  const clock = captionClock({ from: 10, speed: 1 }, { playStart: 5, playDur: 8, filmDur: 4 })!;
  assert.deepEqual(clock.span, { from: 10, to: 14 });
  assert.equal(onTimeline(clock, 12), 9);
  assert.equal(inSource(clock, 9), 12);
  assert.equal(captionClock({ from: 0, speed: 1 }, { playStart: 0, playDur: 0, filmDur: 2 }), null);
});

test('places only what a scene shows of its captions, cut to its stretch', () => {
  const clock = captionClock({ from: 2, speed: 2 }, { playStart: 10, playDur: 2, filmDur: 2 })!;
  const placed = placedCaptions(
    [
      { at: 0, dur: 1, text: 'before' },
      { at: 1.5, dur: 1, text: 'across' },
      { at: 4, dur: 1, text: 'inside' },
      { at: 9, dur: 1, text: 'after' },
    ],
    clock,
    'en',
  );
  assert.deepEqual(placed, [
    { at: 10, dur: 0.25, text: 'across', lang: 'en' },
    { at: 11, dur: 0.5, text: 'inside', lang: 'en' },
  ]);
});

test('the lane starts at the caption playing, else the next, and keys move along it', () => {
  const lines = [
    { at: 1, dur: 1 },
    { at: 3, dur: 1 },
  ];
  assert.equal(nearestCaption(lines, 1.5), 0);
  assert.equal(nearestCaption(lines, 2.5), 1);
  assert.equal(nearestCaption(lines, 9), 1);
  assert.equal(nearestCaption([], 0), -1);
  assert.equal(captionKeyStep('ArrowRight', 1, 2), 1);
  assert.equal(captionKeyStep('ArrowLeft', 1, 2), 0);
  assert.equal(captionKeyStep('End', 0, 5), 4);
  assert.equal(captionKeyStep('Home', 3, 5), 0);
  assert.equal(captionKeyStep('a', 0, 5), null);
});

test('finds a caption again after the film changed under it', () => {
  const lines = [
    { at: 0, dur: 1, text: 'a' },
    { at: 2.2, dur: 1, text: 'b' },
  ];
  assert.equal(findCaption(lines, { at: 2, text: 'b' }), 1);
  assert.equal(findCaption(lines, { at: 0, text: 'gone' }), -1);
  assert.equal(captionWords('  two​  words '), 'two words');
  assert.equal(tenths(1.26), 1.3);
});

test('a voiceover line moved to the playhead stays within its room', () => {
  assert.equal(lineStartFor([1, 4], 9), 4);
  assert.equal(lineStartFor([1, 4], 2.345), 2.35);
  assert.equal(startValue(1.004), 1);
});

test('names the videos kept on another computer, and tells photos by type or name', () => {
  const documents = new Map<string, unknown>([
    ['assets/b.mp4', { ref: `local:v1-2-${'b'.repeat(32)}`, mime: 'video/mp4' }],
    ['assets/a.mp4', { ref: `local:v1-1-${'c'.repeat(32)}`, mime: 'video/mp4' }],
    ['assets/c.mp4', { ref: `/_blob/${'a'.repeat(32)}`, mime: 'video/mp4' }],
    ['modules/x.js', { kind: 'js', text: '' }],
  ]);
  assert.deepEqual(localVideoNames(documents), ['a.mp4', 'b.mp4']);
  assert.equal(isPhotoFileLike({ name: 'x.bin', type: 'image/png' }), true);
  assert.equal(isPhotoFileLike({ name: 'IMG_1.HEIC', type: '' }), true);
  assert.equal(isPhotoFileLike({ name: 'clip.mp4', type: 'video/mp4' }), false);
});
