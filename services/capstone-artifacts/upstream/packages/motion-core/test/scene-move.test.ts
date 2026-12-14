import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { moveSceneTo } from '../src/video-clips/move.ts';

const film = (indented = false): string => {
  const record = {
    prompt: '2',
    scenes: [
      { id: 'intro', dur: 2 },
      { id: 'video-a1b2c3', dur: 3, name: 'Clip' },
      { id: 'outro', dur: 4 },
    ],
  };
  return indented ? `${JSON.stringify(record, null, 2)}\n` : JSON.stringify(record);
};

describe('moving a video scene', () => {
  it('moves it one place earlier and says which scene it now plays before', () => {
    const move = moveSceneTo(film(), 'video-a1b2c3', 0);
    assert.ok(typeof move !== 'string');
    assert.deepEqual(
      JSON.parse(move.scenes).scenes.map((scene: { id: string }) => scene.id),
      ['video-a1b2c3', 'intro', 'outro'],
    );
    assert.equal(move.before, 'intro');
    assert.deepEqual(move.span, { start: 0, end: 5 });
  });

  it('moves it to the end, keeping the rest of the file and its layout', () => {
    const move = moveSceneTo(film(true), 'video-a1b2c3', 2);
    assert.ok(typeof move !== 'string');
    assert.equal(move.before, null);
    assert.ok(move.scenes.endsWith('\n') && move.scenes.includes('\n  "prompt": "2"'));
    assert.deepEqual(move.span, { start: 2, end: 9 });
  });

  it('refuses scenes that are not videos, places off the list, and files that do not read', () => {
    assert.equal(moveSceneTo(film(), 'intro', 1), 'video');
    assert.equal(moveSceneTo(film(), 'video-a1b2c3', 3), 'place');
    assert.equal(moveSceneTo(film(), 'video-a1b2c3', 1), 'place');
    assert.equal(moveSceneTo(film(), 'missing', 0), 'place');
    assert.equal(moveSceneTo('{', 'video-a1b2c3', 0), 'form');
  });
});
