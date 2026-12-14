import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { askStatusFromRequest, asksAfterIdle, asksAfterRequests, type AgentRequestView, type AskAgentState } from '../src/collab/ask-status.ts';

/**
 * Plays the host's lists of requests over this page's the way `startAsks` does: each list after the one before.
 * Returns the requests as they end.
 */
function play(asks: AskAgentState[], lists: AgentRequestView[][], claimed = new Set<string>()): Map<string, AskAgentState> {
  const now = new Map(asks.map((ask) => [ask.key, { ...ask }]));
  for (const list of lists) for (const [key, patch] of asksAfterRequests(now.values(), list, claimed)) now.set(key, { ...now.get(key)!, ...patch });
  return now;
}

// 2026-12-03, issue #120: a request that waited in the inbox stayed "Queued" after the session took it, did the work
// without claiming ground and went idle. The page then worked "taken" out from how many requests still waited, which
// went wrong whenever that number moved for another reason; now the host says where each request stands, by its id.
describe('a request the host follows by its id', () => {
  const ask: AskAgentState = { key: 'k', status: 'queued', at: 500, requestId: 'r1' };

  it('is queued while it waits, sent once the agent took it, done when the turn that took it ended', () => {
    assert.equal(play([ask], [[{ id: 'r1', state: 'waiting' }]]).get('k')!.status, 'queued');
    assert.equal(play([ask], [[{ id: 'r1', state: 'waiting' }], [{ id: 'r1', state: 'taken' }]]).get('k')!.status, 'delivered');
    assert.equal(play([ask], [[{ id: 'r1', state: 'waiting' }], [{ id: 'r1', state: 'taken' }], [{ id: 'r1', state: 'done' }]]).get('k')!.status, 'done');
    // Told of the take and the turn's end at once.
    assert.equal(play([ask], [[{ id: 'r1', state: 'done' }]]).get('k')!.status, 'done');
  });

  it('is not moved by what happens to other requests', () => {
    // Another request of the board is taken, the count of what waits goes to 0 and back: this one still waits.
    const lists: AgentRequestView[][] = [
      [{ id: 'r1', state: 'waiting' }, { id: 'other', state: 'waiting' }],
      [{ id: 'r1', state: 'waiting' }, { id: 'other', state: 'taken' }],
      [{ id: 'r1', state: 'waiting' }, { id: 'other', state: 'done' }],
      [{ id: 'r1', state: 'waiting' }],
    ];
    assert.equal(play([ask], lists).get('k')!.status, 'queued');
    // The host does not name it (not heard of yet, or settled long ago): it keeps what it had.
    assert.equal(play([ask], [[], [{ id: 'other', state: 'done' }]]).get('k')!.status, 'queued');
    assert.equal(play([{ ...ask, requestId: undefined }], [[{ id: 'r1', state: 'done' }]]).get('k')!.status, 'queued', 'a send that answered no id');
  });

  it('waits again when it is put back, and says so when it failed, stopped or was drafted', () => {
    assert.equal(play([{ ...ask, status: 'delivered' }], [[{ id: 'r1', state: 'waiting' }]]).get('k')!.status, 'queued');
    assert.equal(play([ask], [[{ id: 'r1', state: 'failed' }]]).get('k')!.status, 'failed');
    assert.equal(play([ask], [[{ id: 'r1', state: 'taken' }], [{ id: 'r1', state: 'stopped' }]]).get('k')!.status, 'stopped');
    const drafted = play([ask], [[{ id: 'r1', state: 'drafted' }]]).get('k')!;
    assert.deepEqual([drafted.status, drafted.drafted], ['delivered', true]);
  });

  it('follows its claim while the board has one: the agent is at work on it here', () => {
    const claimed = new Set(['k']);
    assert.equal(play([{ ...ask, status: 'working' }], [[{ id: 'r1', state: 'done' }]], claimed).get('k')!.status, 'working');
    assert.equal(play([ask], [[{ id: 'r1', state: 'taken' }]], claimed).get('k')!.status, 'queued', 'the claims move it, not the list');
    assert.equal(askStatusFromRequest('working', 'done', false), 'working', 'the claim going ends it');
  });

  it('stays settled, and a request still being sent waits for its answer', () => {
    assert.equal(askStatusFromRequest('done', 'waiting', false), 'done');
    assert.equal(askStatusFromRequest('failed', 'taken', false), 'failed');
    assert.equal(askStatusFromRequest('sending', 'taken', false), 'sending');
  });

  it('leaves a request sent from a comment to its thread', () => {
    assert.equal(play([{ ...ask, thread: 't1' }], [[{ id: 'r1', state: 'done' }]]).get('k')!.status, 'queued');
  });
});

describe('a host that does not say where requests stand', () => {
  it('settles what the agent had in hand before its turn started, when it goes idle', () => {
    const before: AskAgentState = { key: 'a', status: 'delivered', at: 500 };
    const during: AskAgentState = { key: 'b', status: 'delivered', at: 2_500 };
    const queued: AskAgentState = { key: 'c', status: 'queued', at: 400 };
    const patches = asksAfterIdle([before, during, queued], 2_000, new Set());
    assert.deepEqual([...patches], [['a', { status: 'done' }]], 'one sent during the turn, and one that only waits, are left');
    assert.equal(asksAfterIdle([before], 2_000, new Set(['a'])).size, 0, 'a claim keeps it');
  });
});
