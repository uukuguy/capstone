import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  EMPTY_RECUT_RECORD,
  RECUT_ABOUT,
  buildClock,
  filmSeconds,
  goneSceneIds,
  goneScenes,
  parseRecutRecord,
  partRecut,
  playSeconds,
  pruneRecutRecord,
  recutEntrancesText,
  scaledSceneDuration,
  sceneSpeed,
  sceneLengthAtSpeed,
  sceneSpeedRange,
  shownSceneSpeed,
  serializeRecutRecord,
  setRecutScene,
  setSceneGone,
  type RecutPart,
} from '../src/index.ts';

const parts: RecutPart[] = [
  { key: 'dawn', own: 'Dawn', filmDur: filmSeconds(3) },
  { key: 'noon', own: 'Noon', filmDur: filmSeconds(3), enter: 'fade' },
  { key: 'dusk', own: 'Dusk', filmDur: filmSeconds(3), enter: 'wipe' },
];
const listed = [
  { id: 'dawn', dur: 3, name: 'Dawn' },
  { id: 'noon', dur: 3, name: 'Noon' },
  { id: 'dusk', dur: 3, name: 'Dusk' },
];

describe('recut entrances', () => {
  it('records a picked entrance with the one it replaces, without the note for lengths', () => {
    const record = setRecutScene(EMPTY_RECUT_RECORD, parts, 1, { kind: 'enter', enter: 'wipe' });
    assert.equal(serializeRecutRecord(record), '{"v":1,"scenes":[{"id":"noon","enter":{"was":"fade","v":"wipe"}}]}');
    assert.deepEqual(partRecut(record, parts, 1).enter, { was: 'fade', v: 'wipe' });
  });

  it('writes the note once a length is set too, in the entry order id, enter, dur', () => {
    let record = setRecutScene(EMPTY_RECUT_RECORD, parts, 1, { kind: 'enter', enter: 'wipe' });
    record = setRecutScene(record, parts, 1, { kind: 'dur', dur: playSeconds(1.5) });
    const json = JSON.parse(serializeRecutRecord(record)!) as { about: string; scenes: unknown[] };
    assert.equal(json.about, RECUT_ABOUT);
    assert.deepEqual(json.scenes, [{ id: 'noon', enter: { was: 'fade', v: 'wipe' }, dur: { was: 3, v: 1.5 } }]);
  });

  it('takes the pick back when the film’s own entrance is picked, or nothing', () => {
    const record = setRecutScene(EMPTY_RECUT_RECORD, parts, 1, { kind: 'enter', enter: 'iris' });
    assert.equal(setRecutScene(record, parts, 1, { kind: 'enter', enter: 'fade' }).scenes.length, 0);
    assert.equal(setRecutScene(record, parts, 1, { kind: 'enter', enter: null }).scenes.length, 0);
  });

  it('changes nothing for the first scene, which has no entrance', () => {
    assert.equal(setRecutScene(EMPTY_RECUT_RECORD, parts, 0, { kind: 'enter', enter: 'push' }), EMPTY_RECUT_RECORD);
  });

  it('lets a pick lapse once the film brings the scene on another way', () => {
    const record = parseRecutRecord({ v: 1, scenes: [{ id: 'noon', enter: { was: 'push', v: 'iris' } }] });
    assert.equal(partRecut(record, parts, 1).enter, null);
    assert.equal(pruneRecutRecord(record, parts).scenes.length, 0);
  });

  it('reads only known kinds, different from each other, on a scene id', () => {
    const record = parseRecutRecord({
      v: 1,
      scenes: [
        { id: 'noon', enter: { was: 'fade', v: 'fade' } },
        { id: 'dusk', enter: { was: 'wipe', v: 'spin' } },
        { part: 0, enter: { was: 'cut', v: 'fade' }, name: { was: 'Dawn', v: 'Early' } },
      ],
    });
    assert.ok(record.scenes.every((entry) => entry.enter === undefined));
  });
});

describe('hidden scenes', () => {
  it('hides a scene while the film still gives it the same length, never every scene', () => {
    let record = setSceneGone(EMPTY_RECUT_RECORD, listed, 'noon', true);
    assert.equal(serializeRecutRecord(record), '{"v":1,"scenes":[{"id":"noon","gone":{"was":3}}]}');
    assert.deepEqual([...goneSceneIds(record, listed)], ['noon']);
    assert.deepEqual(goneScenes(record, listed), [{ id: 'noon', name: 'Noon', n: 2, before: 'dusk' }]);
    assert.equal(goneSceneIds(record, [listed[0]!, { id: 'noon', dur: 4 }, listed[2]!]).size, 0, 'the agent changed its length');
    record = setSceneGone(record, listed, 'dawn', true);
    assert.equal(setSceneGone(record, listed, 'dusk', true), record, 'the last scene shown stays');
  });

  it('keeps a hidden scene’s other changes, and shows it again without losing them', () => {
    let record = setRecutScene(EMPTY_RECUT_RECORD, parts, 1, { kind: 'name', name: 'Midday' });
    record = setSceneGone(record, listed, 'noon', true);
    assert.deepEqual(goneScenes(record, listed)[0]?.name, 'Midday');
    const shownParts = parts.filter((part) => part.key !== 'noon');
    const afterEdit = setRecutScene(record, shownParts, 1, { kind: 'dur', dur: playSeconds(6) });
    assert.ok(afterEdit.scenes.some((entry) => entry.target.by === 'id' && entry.target.id === 'noon' && entry.gone !== undefined), 'an edit elsewhere keeps it');
    const kept = pruneRecutRecord(record, shownParts, goneSceneIds(record, listed));
    assert.equal(kept.scenes.length, 1);
    const shown = setSceneGone(record, listed, 'noon', false);
    assert.deepEqual(shown.scenes, [{ target: { by: 'id', id: 'noon' }, name: { was: 'Noon', v: 'Midday' } }]);
    assert.equal(setSceneGone(EMPTY_RECUT_RECORD, listed, 'noon', false), EMPTY_RECUT_RECORD);
  });

  it('plays the film past a hidden stretch', () => {
    const clock = buildClock([
      { key: 'dawn', name: 'Dawn', dur: filmSeconds(3), start: filmSeconds(0) },
      { key: 'dusk', name: 'Dusk', dur: filmSeconds(3), start: filmSeconds(6) },
    ]);
    assert.equal(clock.playTotal, 6);
    assert.equal(clock.parts[1]?.filmStart, 6);
    assert.equal(clock.toFilm(playSeconds(4)), 7);
    assert.equal(clock.toPlay(filmSeconds(4.5)), 3, 'a moment of the hidden scene is where the one before ends');
  });
});

describe('scene speed', () => {
  it('names the speed of a length, and the length of a speed within bounds', () => {
    assert.equal(sceneSpeed(3, 1.5), 2);
    assert.equal(sceneSpeed(3, 6), 0.5);
    assert.equal(sceneSpeed(3, 3), 1);
    assert.equal(sceneSpeed(3, 4), null);
    assert.equal(scaledSceneDuration(3, 2), 1.5);
    assert.equal(scaledSceneDuration(1.5, 2), null, 'shorter than a second');
    assert.equal(scaledSceneDuration(0.8, 1), 0.8);
  });
});

describe('a typed scene speed', () => {
  it('shows the shortest speed that gives the length, and never 1× for a scene off its pace', () => {
    assert.equal(shownSceneSpeed(3, 1.5), 2);
    assert.equal(shownSceneSpeed(3, 4), 0.75);
    assert.equal(shownSceneSpeed(3, 2.5), 1.2);
    assert.equal(shownSceneSpeed(3, 3.03), 0.99);
    assert.equal(shownSceneSpeed(3, 2.97), 1.01);
  });

  it('holds a speed past the scene’s bounds at its longest or shortest length', () => {
    const lengths = { min: 1, max: 12 };
    assert.deepEqual(sceneSpeedRange(3, lengths), { min: 0.25, max: 3 });
    assert.equal(sceneLengthAtSpeed(3, lengths, 0.1), 12);
    assert.equal(sceneLengthAtSpeed(3, lengths, 5), 1);
    assert.equal(sceneLengthAtSpeed(3, lengths, 1.5), 2);
  });
});

describe('the entrances of a recut', () => {
  it('keeps only the entrances picked by hand and the splits they may be picked for', () => {
    const text = JSON.stringify({
      v: 1,
      scenes: [
        { id: 'dawn', dur: { was: 3, v: 4 }, name: { was: 'Dawn', v: 'Sunrise' }, trim: { was: 3, from: 0.5, to: 3 } },
        { id: 'noon', enter: { was: 'fade', v: 'wipe' }, dur: { was: 3, v: 2 } },
        { id: 'noon-2', split: { of: 'noon', was: 3, at: 1.5 }, enter: { was: 'cut', v: 'fade' } },
        { id: 'dusk-2', split: { of: 'dusk', was: 3, at: 1 } },
        { part: 3, name: { was: 'Credits', v: 'End' } },
      ],
    });
    assert.deepEqual(JSON.parse(recutEntrancesText(text) ?? 'null'), {
      v: 1,
      scenes: [
        { id: 'noon', enter: { was: 'fade', v: 'wipe' } },
        { id: 'noon-2', split: { of: 'noon', was: 3, at: 1.5 }, enter: { was: 'cut', v: 'fade' } },
        { id: 'dusk-2', split: { of: 'dusk', was: 3, at: 1 } },
      ],
    });
  });

  it('is nothing when no entrance is picked', () => {
    assert.equal(recutEntrancesText(null), null);
    assert.equal(recutEntrancesText('not json'), null);
    assert.equal(recutEntrancesText(JSON.stringify({ v: 1, scenes: [{ id: 'dawn', dur: { was: 3, v: 4 } }, { id: 'dawn-2', split: { of: 'dawn', was: 3, at: 1 } }] })), null);
  });
});
