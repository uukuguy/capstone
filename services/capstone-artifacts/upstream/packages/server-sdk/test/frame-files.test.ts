/**
 * FileStore's hash cache on a filesystem with a coarse clock. ext4 stamps files at the kernel tick (a few ms), so two
 * writes of equally long content inside one tick share mtime and size there; a fine-grained filesystem never does.
 * Here every stat reports its mtime rounded down to the second, which makes that the case on any machine.
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs, { mkdtempSync, rmSync } from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, describe, it } from 'node:test';
import { FileStore } from '../src/frame/files.ts';

/** `node:fs` as a writable object: its typings mark the exports read-only. */
const writableFs = fs as { statSync: typeof fs.statSync };
const sha = (text: string): string => createHash('sha256').update(text).digest('hex');

describe('FileStore on a coarse clock', () => {
  const realStat = fs.statSync;
  let root = '';

  before(() => {
    root = mkdtempSync(join(tmpdir(), 'oa-files-'));
    writableFs.statSync = ((...args: Parameters<typeof realStat>) => {
      const st = realStat(...args);
      if (st && typeof st.mtimeMs === 'number') Object.defineProperty(st, 'mtimeMs', { value: Math.floor(st.mtimeMs / 1000) * 1000 });
      return st;
    }) as typeof realStat;
    syncBuiltinESMExports();
  });

  after(() => {
    writableFs.statSync = realStat;
    syncBuiltinESMExports();
    rmSync(root, { recursive: true, force: true });
  });

  it('a page that publishes twice within one tick sees its own second write and can publish again', () => {
    const store = new FileStore(root);
    const first = store.publish({ 'a.txt': { data: Buffer.from('one'), ifMatch: null } });
    const second = store.publish({ 'a.txt': { data: Buffer.from('two'), ifMatch: first.shas['a.txt'] } });
    assert.equal(store.manifest().files['a.txt']?.sha256, sha('two'));
    assert.notEqual(second.version, first.version);
    const third = store.publish({ 'a.txt': { data: Buffer.from('six'), ifMatch: second.shas['a.txt'] } });
    assert.equal(third.changed[0]?.sha256, sha('six'));
  });
});
