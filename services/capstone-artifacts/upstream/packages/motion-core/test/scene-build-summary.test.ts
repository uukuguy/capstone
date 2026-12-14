import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { FILM_SCHEMA_VERSION, parseScenesFile, sceneBuildSummary } from '../src/index.ts';

describe('the working bar over scenes hidden by hand', () => {
  const read = parseScenesFile(
    JSON.stringify({
      v: FILM_SCHEMA_VERSION,
      stage: 'rough',
      scenes: [
        { id: 'a', dur: 2 },
        { id: 'b', dur: 2 },
        { id: 'c', dur: 2 },
      ],
    }),
  );
  if (!read.ok) throw new Error('scenes.json');
  const builds = [
    { id: 'a', state: 'final' as const },
    { id: 'b', state: 'todo' as const },
    { id: 'c', state: 'final' as const },
  ];

  it('leaves a hidden scene out of what is left and of the count', () => {
    const all = sceneBuildSummary(read.file, builds, false);
    assert.deepEqual(all?.left, [2]);
    assert.equal(all?.button, 'continue');
    const shown = sceneBuildSummary(read.file, builds, false, false, new Set(['a', 'c']));
    assert.deepEqual(shown?.left, []);
    assert.equal(shown?.closing, true);
    assert.equal(sceneBuildSummary(read.file, builds, true, false, new Set(['a', 'c']))?.count, null);
  });

  it('numbers the scenes as played', () => {
    const summary = sceneBuildSummary(read.file, [{ id: 'a', state: 'final' }, { id: 'b', state: 'final' }, { id: 'c', state: 'todo' }], false, false, new Set(['b', 'c']));
    assert.deepEqual(summary?.left, [2]);
  });
});
