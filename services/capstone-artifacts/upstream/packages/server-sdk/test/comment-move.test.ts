/**
 * A pin dragged in the page moves its thread only if nobody changed the thread first (`from`, still open) and only for
 * the person who started it or the artifact's owner. A move without a check (content that moved) works as before.
 */

import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, describe, it } from 'node:test';
import { CommentStore } from '../src/frame/comments.ts';

const ana = { kind: 'user' as const, name: 'Ana' };
const bo = { kind: 'user' as const, name: 'Bo' };

describe('moving a comment by its pin', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'oa-comment-move-'));
  after(() => rm(dir, { recursive: true, force: true }));

  it('moves it for its starter or the owner, from where they saw it', () => {
    const store = new CommentStore(dir);
    const thread = store.create({ anchor: 'a', label: 'Intro', text: 'Here', author: ana });
    assert.equal(store.move(thread.id, 'b', undefined, { from: 'a', by: ana, owner: false }).anchor, 'b');
    assert.equal(store.move(thread.id, 'c', undefined, { from: 'b', by: bo, owner: true }).anchor, 'c');
  });

  it('refuses someone else, a stale anchor, and a thread no longer open', () => {
    const store = new CommentStore(dir);
    const thread = store.create({ anchor: 'a', label: 'Intro', text: 'Here', author: ana });
    assert.throws(() => store.move(thread.id, 'b', undefined, { from: 'a', by: bo, owner: false }), { code: 'forbidden', status: 403 });
    assert.throws(() => store.move(thread.id, 'b', undefined, { from: 'z', by: ana, owner: false }), { code: 'comment_changed', status: 409, message: 'This comment changed before it could be moved.' });
    store.setResolved(thread.id, true, ana);
    assert.throws(() => store.move(thread.id, 'b', undefined, { from: 'a', by: ana, owner: false }), { code: 'comment_changed' });
    assert.equal(store.find(store.load(), thread.id).anchor, 'a');
  });

  it('moves it unchecked, as before, when no check is given', () => {
    const store = new CommentStore(dir);
    const thread = store.create({ anchor: 'a', label: 'Intro', text: 'Here', author: ana });
    store.setResolved(thread.id, true, ana);
    assert.equal(store.move(thread.id, 'b').anchor, 'b');
  });
});
