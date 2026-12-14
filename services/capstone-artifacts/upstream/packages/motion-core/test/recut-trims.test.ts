import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  EMPTY_RECUT_RECORD,
  buildClock,
  filmSeconds,
  freeSplitId,
  goneSceneIds,
  joinRecutParts,
  joinsPrevious,
  parseRecutRecord,
  partRecut,
  playSeconds,
  pruneRecutRecord,
  recutShownOnParts,
  serializeRecutRecord,
  setRecutScene,
  setSceneTrim,
  splitRecutPart,
  splitGoesOn,
  splitScenes,
  trimLimits,
  trimSpan,
  trimmedLength,
  type RecutPart,
  type RecutRecord,
} from '../src/index.ts';

const parts: RecutPart[] = [
  { key: 'dawn', own: 'Dawn', filmDur: filmSeconds(4) },
  { key: 'noon', own: 'Noon', filmDur: filmSeconds(6), enter: 'fade' },
];
const listed = [
  { id: 'dawn', dur: 4, name: 'Dawn' },
  { id: 'noon', dur: 6, name: 'Noon' },
];
const read = (text: string | null): RecutRecord => parseRecutRecord(text === null ? null : JSON.parse(text));

describe('recut trims', () => {
  it('keeps a trim only on the length it was made on, at least 1 s, and not all of the scene', () => {
    assert.deepEqual(trimSpan({ was: filmSeconds(6), from: filmSeconds(1), to: filmSeconds(4) }, 6), [1, 4]);
    assert.equal(trimSpan({ was: filmSeconds(5), from: filmSeconds(1), to: filmSeconds(4) }, 6), null);
    assert.equal(trimSpan({ was: filmSeconds(6), from: filmSeconds(2), to: filmSeconds(2.5) }, 6), null);
    assert.equal(trimSpan({ was: filmSeconds(6), from: filmSeconds(0.0005), to: filmSeconds(5.9995) }, 6), null);
    assert.deepEqual(trimSpan({ was: filmSeconds(6), from: filmSeconds(0.0005), to: filmSeconds(3) }, 6), [0, 3]);
    assert.equal(trimmedLength(null, 6), 6);
  });

  it('writes a trim in the entry, and a length set before it keeps its pace on the new stretch', () => {
    const slower = setRecutScene(EMPTY_RECUT_RECORD, parts, 1, { kind: 'dur', dur: playSeconds(12) });
    const trimmed = setSceneTrim(slower, parts, 1, 1, 4);
    assert.deepEqual(partRecut(trimmed, parts, 1).trim, { was: 6, from: 1, to: 4 });
    assert.deepEqual(partRecut(trimmed, parts, 1).dur, { was: 3, v: 6 });
    const text = serializeRecutRecord(trimmed);
    assert.match(text ?? '', /"scenes":\[\{"id":"noon","trim":\{"was":6,"from":1,"to":4\},"dur":\{"was":3,"v":6\}\}\]/);
    assert.deepEqual(read(text).scenes, trimmed.scenes);
    // Back to all of it: the trim goes, the pace stays.
    const shown: RecutPart[] = parts.map((part, index) => (index === 1 ? { ...part, filmDur: filmSeconds(3), whole: filmSeconds(6), trimFrom: filmSeconds(1) } : part));
    const whole = setSceneTrim(trimmed, shown, 1, 0, 6);
    assert.equal(partRecut(whole, shown, 1).trim, null);
    assert.deepEqual(partRecut(whole, shown, 1).dur, { was: 6, v: 12 });
  });

  it('refuses a trim that keeps under a second, and a part that is not a scene', () => {
    assert.equal(setSceneTrim(EMPTY_RECUT_RECORD, parts, 1, 2, 2.5), EMPTY_RECUT_RECORD);
    const chapters: RecutPart[] = [{ key: null, own: 'One', filmDur: filmSeconds(5) }];
    assert.equal(setSceneTrim(EMPTY_RECUT_RECORD, chapters, 0, 1, 3), EMPTY_RECUT_RECORD);
  });

  it('plays the clock over the trimmed stretch, at the length set on it', () => {
    const record = setRecutScene(setSceneTrim(EMPTY_RECUT_RECORD, parts, 1, 1, 4), [parts[0]!, { ...parts[1]!, filmDur: filmSeconds(3), whole: filmSeconds(6), trimFrom: filmSeconds(1) }], 1, {
      kind: 'dur',
      dur: playSeconds(6),
    });
    const clock = buildClock(
      [
        { key: 'dawn', name: 'Dawn', dur: filmSeconds(4) },
        { key: 'noon', name: 'Noon', dur: filmSeconds(3), start: filmSeconds(5), whole: filmSeconds(6), trimFrom: filmSeconds(1) },
      ],
      record,
    );
    assert.equal(clock.playTotal, 10);
    assert.equal(clock.parts[1]!.playDur, 6);
    assert.equal(clock.parts[1]!.trimFrom, 1);
    assert.equal(clock.toPlay(filmSeconds(5.5)), 5);
  });

  it('lets each end go as far as 1 s of play and the film limit allow, and keeps voice lines whole', () => {
    const trimmed = [parts[0]!, { ...parts[1]!, filmDur: filmSeconds(3), whole: filmSeconds(6), trimFrom: filmSeconds(1) }].map((part) => ({ ...part, playDur: part.filmDur }));
    assert.deepEqual(trimLimits(trimmed, 1, 5), { start: [0, 3], end: [2, 6] });
    // A line from second 2.5 to 3.5 of the scene (film seconds 6.5 to 7.5) holds both ends back.
    assert.deepEqual(trimLimits(trimmed, 1, 5, [{ at: 6.5, dur: 1 }]), { start: [0, 2.5], end: [3.5, 6] });
    // Played twice as slow, a second of play is half a second of the scene, so at least a second of the scene stays.
    const slow = trimmed.map((part, index) => (index === 1 ? { ...part, playDur: 6 } : part));
    assert.deepEqual(trimLimits(slow, 1, 5)?.start, [0, 3]);
  });
});

describe('recut splits', () => {
  it('names a new piece after its scene, past the ids taken', () => {
    assert.equal(freeSplitId('noon', ['noon', 'noon-part2']), 'noon-part3');
    assert.equal(freeSplitId('a'.repeat(32), []), `${'a'.repeat(25)}-part2`);
  });

  it('splits a scene into two pieces of the same name, the second cutting in', () => {
    const result = splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 2.5, 'noon-part2', listed);
    assert.ok('record' in result);
    assert.equal(serializeRecutRecord(result.record)?.includes('"scenes":[{"id":"noon-part2","split":{"of":"noon","was":6,"at":2.5}}]'), true);
    const pieces = splitScenes(listed, result.record);
    assert.deepEqual(
      pieces.map((scene) => [scene.id, scene.dur, scene.piece?.from ?? null, scene.name]),
      [
        ['dawn', 4, null, 'Dawn'],
        ['noon', 2.5, 0, 'Noon'],
        ['noon-part2', 3.5, 2.5, 'Noon'],
      ],
    );
    // The split lapses when the agent gives the scene another length.
    assert.equal(splitScenes([listed[0]!, { ...listed[1]!, dur: 7 }], result.record).length, 2);
  });

  it('refuses a piece under a second, a taken id, and a film that has its most scenes', () => {
    assert.deepEqual(splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 0.5, 'noon-part2', listed), { why: 'place' });
    assert.deepEqual(splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 3, 'dawn', listed), { why: 'other' });
    assert.deepEqual(splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 3, 'noon-part2', listed, 2), { why: 'other' });
  });

  it('shares the trim and the length set by hand between the pieces', () => {
    const shown: RecutPart[] = [parts[0]!, { ...parts[1]!, filmDur: filmSeconds(4), whole: filmSeconds(6), trimFrom: filmSeconds(1) }];
    let record = setSceneTrim(EMPTY_RECUT_RECORD, parts, 1, 1, 5);
    record = setRecutScene(record, shown, 1, { kind: 'dur', dur: playSeconds(8) });
    record = setRecutScene(record, shown, 1, { kind: 'enter', enter: 'wipe' });
    const result = splitRecutPart(record, shown, 1, 3, 'noon-part2', listed);
    assert.ok('record' in result);
    const pieces: RecutPart[] = [
      parts[0]!,
      { key: 'noon', own: 'Noon', filmDur: filmSeconds(2), whole: filmSeconds(3), trimFrom: filmSeconds(1), enter: 'fade', piece: { of: 'noon', from: filmSeconds(0), was: filmSeconds(6) } },
      { key: 'noon-part2', own: 'Noon', filmDur: filmSeconds(2), whole: filmSeconds(3), piece: { of: 'noon', from: filmSeconds(3), was: filmSeconds(6) } },
    ];
    const first = partRecut(result.record, pieces, 1);
    const second = partRecut(result.record, pieces, 2);
    assert.deepEqual([first.trim, first.dur, first.enter], [{ was: 3, from: 1, to: 3 }, { was: 2, v: 4 }, { was: 'fade', v: 'wipe' }]);
    assert.deepEqual([second.trim, second.dur, second.enter ?? null], [{ was: 3, from: 0, to: 2 }, { was: 2, v: 4 }, null]);
    assert.ok(recutShownOnParts(result.record, splitScenes(listed, result.record), pieces));
  });

  it('joins two pieces back into the scene, and only pieces next to each other', () => {
    const split = splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 2.5, 'noon-part2', listed);
    assert.ok('record' in split);
    const pieces: RecutPart[] = [
      parts[0]!,
      { key: 'noon', own: 'Noon', filmDur: filmSeconds(2.5), enter: 'fade', piece: { of: 'noon', from: filmSeconds(0), was: filmSeconds(6) } },
      { key: 'noon-part2', own: 'Noon', filmDur: filmSeconds(3.5), piece: { of: 'noon', from: filmSeconds(2.5), was: filmSeconds(6) } },
    ];
    assert.equal(joinsPrevious(pieces, 2), true);
    assert.equal(joinsPrevious(pieces, 1), false);
    const joined = joinRecutParts(split.record, pieces, 2);
    assert.deepEqual(joined?.scenes, []);
    assert.equal(joinRecutParts(split.record, pieces, 1), null);
  });

  it('keeps a length on joined pieces only when both played at the same pace', () => {
    const pieces: RecutPart[] = [
      { key: 'noon', own: 'Noon', filmDur: filmSeconds(2), piece: { of: 'noon', from: filmSeconds(0), was: filmSeconds(6) } },
      { key: 'noon-part2', own: 'Noon', filmDur: filmSeconds(4), piece: { of: 'noon', from: filmSeconds(2), was: filmSeconds(6) } },
    ];
    const base = parseRecutRecord({ v: 1, scenes: [{ id: 'noon-part2', split: { of: 'noon', was: 6, at: 2 } }] });
    const both = setRecutScene(setRecutScene(base, pieces, 0, { kind: 'dur', dur: playSeconds(4) }), pieces, 1, { kind: 'dur', dur: playSeconds(8) });
    assert.deepEqual(partRecut(joinRecutParts(both, pieces, 1)!, [{ key: 'noon', own: 'Noon', filmDur: filmSeconds(6) }], 0).dur, { was: 6, v: 12 });
    const one = setRecutScene(base, pieces, 0, { kind: 'dur', dur: playSeconds(4) });
    assert.equal(partRecut(joinRecutParts(one, pieces, 1)!, [{ key: 'noon', own: 'Noon', filmDur: filmSeconds(6) }], 0).dur, null);
  });

  it('hides a piece on its own, and keeps the hidden piece through a prune', () => {
    const split = splitRecutPart(EMPTY_RECUT_RECORD, parts, 1, 2.5, 'noon-part2', listed);
    assert.ok('record' in split);
    const pieces = splitScenes(listed, split.record);
    const entries = split.record.scenes.map((entry) => ({ ...entry, gone: { was: filmSeconds(3.5) } }));
    const hidden: RecutRecord = { scenes: entries };
    assert.deepEqual([...goneSceneIds(hidden, pieces)], ['noon-part2']);
    const shown: RecutPart[] = [parts[0]!, { key: 'noon', own: 'Noon', filmDur: filmSeconds(2.5), piece: { of: 'noon', from: filmSeconds(0), was: filmSeconds(6) } }];
    assert.deepEqual(pruneRecutRecord(hidden, shown, new Set(['noon-part2'])).scenes, entries);
  });

  it('says a split scene goes on after each of its pieces but the last', () => {
    const pieces: RecutPart[] = [
      { key: 'dawn', own: 'Dawn', filmDur: filmSeconds(4) },
      { key: 'noon', own: 'Noon', filmDur: filmSeconds(2), piece: { of: 'noon', from: filmSeconds(0), was: filmSeconds(6) } },
      { key: 'noon-part2', own: 'Noon', filmDur: filmSeconds(4), piece: { of: 'noon', from: filmSeconds(2), was: filmSeconds(6) } },
      { key: 'dusk', own: 'Dusk', filmDur: filmSeconds(3) },
    ];
    assert.deepEqual([0, 1, 2, 3, 4].map((index) => splitGoesOn(pieces, index)), [false, true, false, false, false]);
  });
});
