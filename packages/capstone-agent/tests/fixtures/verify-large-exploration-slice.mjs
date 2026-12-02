import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {
  publishObservationTable, readObservationTableProgress, stageObservationTable,
} from '../../src/capstone_agent/resources/observation-data.mjs';

// Explicit acceptance command. Regular component tests use smaller tables.
const pages = 256;
const rowsPerPage = 64;
const expectedRows = pages * rowsPerPage;
const partLimit = 64 * 1024 ** 2;
const header = Buffer.from('id,value\n');
const cwd = await mkdtemp(join(tmpdir(), 'capstone-large-slice-'));
const spec = {
  name: 'large', key: '/id', expected_rows: expectedRows,
  columns: ['id', 'value'].map(name => ({name, pointer: '/' + name, type: 'string'})),
};
const expected = createHash('sha256');
try {
  for (let page = 0; page < pages; page++) {
    const rows = Array.from({length: rowsPerPage}, (_, index) => {
      const id = String(page * rowsPerPage + index).padStart(6, '0');
      const value = id.repeat(Math.ceil(65536 / id.length)).slice(0, 65536);
      expected.update(id + ',' + value + '\n');
      return {id, value};
    });
    const saved = await stageObservationTable({
      cwd, spec: {...spec, source: {ref: String(page), pointer: '/data/rows'}},
      resolveRecord: async () => ({ok: true, value: {status: 'ok', data: {rows}}}),
    });
    assert.equal(saved.rows, (page + 1) * rowsPerPage);
  }
  const progress = await readObservationTableProgress({cwd, name: spec.name});
  assert.equal(progress.rows, expectedRows);
  const {parts} = await publishObservationTable({cwd, name: spec.name, maxFileBytes: partLimit});
  let totalBytes = 0;
  let totalRows = 0;
  const observed = createHash('sha256');
  for (const part of parts) {
    const digest = createHash('sha256');
    let bytes = 0;
    for await (const chunk of createReadStream(part.path)) {
      const prefix = Math.min(chunk.length, Math.max(0, header.length - bytes));
      if (prefix) assert.deepEqual(chunk.subarray(0, prefix), header.subarray(bytes, bytes + prefix));
      digest.update(chunk);
      observed.update(chunk.subarray(prefix));
      bytes += chunk.length;
    }
    assert.equal(bytes, part.size_bytes);
    assert.ok(bytes > header.length && bytes <= partLimit);
    assert.equal(digest.digest('hex'), part.sha256);
    totalBytes += bytes;
    totalRows += part.rows;
  }
  const bodyHash = observed.digest('hex');
  assert.equal(bodyHash, expected.digest('hex'));
  assert.equal(totalRows, expectedRows);
  assert.ok(totalBytes > 1024 ** 3);
  console.log(JSON.stringify({synthetic: true, pages, rows: totalRows, bytes: totalBytes,
    parts: parts.length, body_sha256: bodyHash, max_rss_kib: process.resourceUsage().maxRSS}));
} finally {
  await rm(cwd, {recursive: true, force: true});
}
