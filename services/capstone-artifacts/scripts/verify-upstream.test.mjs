import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

const ROOT = new URL('../upstream/', import.meta.url).pathname;
const EXPECTED_TYPES = [
  'slides',
  'design',
  'design-system',
  'whiteboard',
  'sheets',
  'data',
  'docs',
  'motion',
  'page',
];
const EXPECTED_WASM = [
  'wasm-data-rules',
  'wasm-sheets',
  'wasm-wb-geom',
];

test('upstream provenance and Apache-2.0 notices exist with pinned commit', () => {
  assert.equal(existsSync(join(ROOT, 'LICENSE')), true, 'LICENSE missing');
  assert.equal(existsSync(join(ROOT, 'NOTICE')), true, 'NOTICE missing');
  const upstreamDoc = readFileSync(join(ROOT, 'UPSTREAM.md'), 'utf8');
  assert.match(upstreamDoc, /44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8/);
  assert.match(upstreamDoc, /Apache-2\.0/);
});

test('all 9 artifact types and required prebuilt WASM packages are vendored', () => {
  for (const type of EXPECTED_TYPES) {
    const manifestPath = join(ROOT, 'artifact-types', type, 'artifact-type.json');
    assert.equal(existsSync(manifestPath), true, `missing ${manifestPath}`);
    const parsed = JSON.parse(readFileSync(manifestPath, 'utf8'));
    assert.equal(typeof parsed.name, 'string');
  }
  for (const pkg of EXPECTED_WASM) {
    assert.equal(existsSync(join(ROOT, 'packages', pkg, 'generated')), true, `missing wasm generated dir for ${pkg}`);
  }
});
