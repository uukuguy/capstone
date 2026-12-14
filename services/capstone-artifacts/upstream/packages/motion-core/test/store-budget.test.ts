import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  MAX_COLLECTION_BYTES,
  MAX_VERSION_MODULE_COUNT,
  readFilmVersions,
  storeBytes,
  storeWriteRefusal,
  versionCreateBlock,
  versionWriteRefusal,
  videoWritesProblem,
  type JsonObject,
} from '../src/index.ts';

/** A document of about `bytes` bytes in the store's measure. */
const sized = (bytes: number): JsonObject => ({ note: 'x'.repeat(bytes - storeBytes({ note: '' })) });

/** `count` documents of `bytes` each in `collection`. */
function fill(collection: string, count: number, bytes: number): Map<string, JsonObject> {
  const out = new Map<string, JsonObject>();
  for (let i = 0; i < count; i++) out.set(`${collection}/d${i}`, sized(bytes));
  return out;
}

describe('store budgets', () => {
  it('refuses a page change that grows a collection past its budget, and lets it shrink back', () => {
    // 11 × 190 000 bytes is under the 2 MiB a plain collection holds; a twelfth passes it.
    const documents = fill('assets', 11, 190_000);
    assert.equal(storeWriteRefusal(documents, new Map([['assets/new', sized(150_000)]])), 'the assets collection would pass its 2 MiB budget');
    assert.equal(storeWriteRefusal(documents, new Map([['assets/new', sized(5_000)]])), null);
    // Already over (written by hand): a delete or a smaller document is still let through.
    const over = new Map([...documents, ['assets/big', sized(200_000)]]);
    assert.ok([...over.values()].reduce((sum, data) => sum + storeBytes(data), 0) > MAX_COLLECTION_BYTES);
    assert.equal(storeWriteRefusal(over, new Map([['assets/d0', null]])), null);
    assert.equal(storeWriteRefusal(over, new Map([['assets/d1', sized(100)]])), null);
    // Modules have their own, larger budget.
    assert.equal(storeWriteRefusal(fill('modules', 11, 190_000), new Map([['modules/new', sized(150_000)]])), null);
  });

  it('refuses a document grown past 200 KiB', () => {
    assert.equal(storeWriteRefusal(new Map(), new Map([['modules/huge', sized(210_000)]])), 'modules/huge would pass 200 KiB');
    assert.equal(versionWriteRefusal(new Map(), new Map([['version-modules/v1.scenes', sized(210_000)]])), 'version-modules/v1.scenes would pass 200 KiB');
  });

  it('refuses an agent batch that grows a collection past its budget, naming it', () => {
    // 86 modules of 195 000 bytes are under the 16 MiB modules budget; one more of 190 000 passes it.
    const text = (bytes: number): JsonObject => ({ kind: 'text', text: 'x'.repeat(bytes - storeBytes({ kind: 'text', text: '' })) });
    const documents = new Map<string, JsonObject>();
    for (let i = 0; i < 86; i++) documents.set(`modules/m${i}`, text(195_000));
    const read = (path: string): unknown => documents.get(path) ?? null;
    const list = (collection: string): readonly unknown[] => [...documents].filter(([path]) => path.startsWith(`${collection}/`)).map(([, data]) => data);
    const writes = [{ op: 'set', path: 'modules/notes', data: text(190_000) }];
    const refusal = videoWritesProblem(writes, read, {}, list);
    assert.equal(refusal?.code, 'REFUSED');
    assert.match(refusal?.message ?? '', /^modules would hold 16\.\d+ MiB; the store refuses a modules collection over 16 MiB\./);
    // Without the lister the batch is checked as before.
    assert.equal(videoWritesProblem(writes, read), null);
    // A batch that deletes as much as it adds is let through.
    assert.equal(videoWritesProblem([...writes, { op: 'delete', path: 'modules/m0' }], read, {}, list), null);
  });

  it('counts the film’s modules with the versions’ when a version is made', () => {
    const documents = new Map([...fill('modules', 500, 100), ...fill('version-modules', MAX_VERSION_MODULE_COUNT - 450, 100)]);
    assert.equal(versionCreateBlock(documents, readFilmVersions(documents), 100), 'size');
    const fewer = new Map([...fill('modules', 400, 100), ...fill('version-modules', MAX_VERSION_MODULE_COUNT - 450, 100)]);
    assert.equal(versionCreateBlock(fewer, readFilmVersions(fewer), 100), null);
  });
});
