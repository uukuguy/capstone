/**
 * `files` given to `Artifact publish` as a list, `[{path, content, encoding}]`: read only when every item is whole,
 * so a guessed shape is refused instead of being read as a deletion.
 */

import assert from 'node:assert/strict';
import { test } from 'node:test';
import { publishFilesOfList } from '../src/tools.ts';

test('a whole list reads as path and file pairs; content null deletes', () => {
  assert.deepEqual(
    publishFilesOfList([
      { path: 'index.html', content: '<p>hi</p>' },
      { path: 'img/a.bin', content: 'AAEC', encoding: 'base64' },
      { path: 'notes.txt', content: 'n', encoding: 'utf8' },
      { path: 'old.txt', content: null },
    ]),
    {
      entries: [
        ['index.html', '<p>hi</p>'],
        ['img/a.bin', { content: 'AAEC', encoding: 'base64' }],
        ['notes.txt', { content: 'n', encoding: 'utf8' }],
        ['old.txt', null],
      ],
    },
  );
  assert.deepEqual(publishFilesOfList([]), { entries: [] });
});

// 2026-11-30: a misnamed or missing content was read as null and deleted the file; a missing path wrote "undefined".
test('a guessed shape is refused, naming the item', () => {
  const problem = (list: unknown[]): string => {
    const read = publishFilesOfList(list);
    assert.ok('problem' in read, JSON.stringify(list));
    return read.problem;
  };
  assert.match(problem([{ path: 'a.md', text: 'new' }]), /^files\[0\]: unknown key text/);
  assert.match(problem([{ path: 'a.md', content: 'x' }, { path: 'b.md' }]), /^files\[1\] \(b\.md\): content is the file's text, or null/);
  assert.match(problem([{ content: 'x' }]), /^files\[0\]: path is/);
  assert.match(problem([{ path: '  ', content: 'x' }]), /^files\[0\]: path is/);
  assert.match(problem(['index.html']), /^files\[0\]: give \{path, content\}/);
  assert.match(problem([null]), /^files\[0\]: give \{path, content\}/);
  assert.match(problem([{ path: 'a.md', content: 'x', encoding: 'hex' }]), /encoding is utf8 or base64/);
  assert.match(problem([{ path: 'a.md', content: { text: 'x' } }]), /content is the file's text/);
});
