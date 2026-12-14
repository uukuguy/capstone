import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import test from 'node:test';
import { checkPlugin } from '../upstream/packages/host-plugin/src/contract.ts';
import plugin, { verifyCapstoneToken } from './capstone-auth-plugin.mjs';

const SECRET = 'test-artifacts-secret-at-least-32-chars!!';

function signTestToken(payload, secret = SECRET) {
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
  const body = Buffer.from(JSON.stringify(payload)).toString('base64url');
  const sig = createHmac('sha256', secret).update(`${header}.${body}`).digest('base64url');
  return `${header}.${body}.${sig}`;
}

function makeCtx(logs = []) {
  return {
    config: { tokenSecret: SECRET, expectedLane: 'default' },
    log: (line) => logs.push(line),
    now: () => new Date('2026-12-14T16:00:00Z'),
  };
}

test('plugin passes upstream @openartifactsai/host-plugin/contract checkPlugin', () => {
  const checked = checkPlugin(plugin, 'capstone-auth-plugin.mjs');
  assert.deepEqual(checked.errors, []);
  assert.notEqual(checked.plugin, null);
  assert.equal(plugin.auth.recheck, false);
});

test('verifyCapstoneToken accepts valid HMAC token and rejects tampered or expired tokens', () => {
  const nowSec = Math.floor(Date.parse('2026-12-14T16:00:00Z') / 1000);
  const valid = signTestToken({
    sub: 'usr_alice',
    workspace_id: 'enterprise',
    thread_id: 'thr_123',
    artifact_id: 'art_456',
    role: 'editor',
    lane: 'default',
    exp: nowSec + 600,
    jti: 'jti_1',
  });
  const claims = verifyCapstoneToken(valid, SECRET, nowSec);
  assert.equal(claims?.sub, 'usr_alice');
  assert.equal(claims?.role, 'editor');

  const expired = signTestToken({
    sub: 'usr_alice',
    workspace_id: 'enterprise',
    thread_id: 'thr_123',
    artifact_id: 'art_456',
    role: 'editor',
    lane: 'default',
    exp: nowSec - 1,
    jti: 'jti_2',
  });
  assert.equal(verifyCapstoneToken(expired, SECRET, nowSec), null);
  assert.equal(verifyCapstoneToken(`${valid}tamper`, SECRET, nowSec), null);
});

test('auth.authenticate extracts token from Authorization Bearer or X-Capstone-Artifact-Token', async () => {
  const nowSec = Math.floor(Date.parse('2026-12-14T16:00:00Z') / 1000);
  const token = signTestToken({
    sub: 'usr_bob',
    workspace_id: 'ws_grid',
    thread_id: 'thr_99',
    artifact_id: 'art_01',
    role: 'viewer',
    lane: 'default',
    exp: nowSec + 300,
    jti: 'jti_3',
  });
  const req = new Request('http://artifacts.internal/api/open', {
    headers: { Authorization: `Bearer ${token}` },
  });
  const identity = await plugin.auth.authenticate({ request: req }, makeCtx());
  assert.equal(identity?.subject, 'usr_bob');
  assert.deepEqual(identity?.groups, ['ws:ws_grid', 'role:viewer', 'artifact:art_01']);

  const wrongLane = signTestToken({
    sub: 'usr_bob',
    workspace_id: 'ws_grid',
    thread_id: 'thr_99',
    artifact_id: 'art_01',
    role: 'viewer',
    lane: 'canary',
    exp: nowSec + 300,
    jti: 'jti_4',
  });
  const badReq = new Request('http://artifacts.internal/api/open', {
    headers: { 'X-Capstone-Artifact-Token': wrongLane },
  });
  assert.equal(await plugin.auth.authenticate({ request: badReq }, makeCtx()), null);
});

test('authz.role maps workspace role strictly and denies viewer writes', async () => {
  const ctx = makeCtx();
  const artifact = { id: 'art_01', type: 'docs', title: 'Report', owner: 'usr_owner', generalAccess: 'restricted', createdAt: '', updatedAt: '', trashedAt: null };
  const viewerPrincipal = {
    kind: 'user',
    id: 'u1',
    name: 'Viewer',
    siteRole: 'member',
    groups: ['plugin:capstone-auth:role:viewer', 'plugin:capstone-auth:artifact:art_01'],
  };
  const editorPrincipal = {
    kind: 'user',
    id: 'u2',
    name: 'Editor',
    siteRole: 'member',
    groups: ['plugin:capstone-auth:role:editor', 'plugin:capstone-auth:artifact:art_01'],
  };
  const mismatchPrincipal = {
    kind: 'user',
    id: 'u3',
    name: 'Other',
    siteRole: 'member',
    groups: ['plugin:capstone-auth:role:owner', 'plugin:capstone-auth:artifact:art_OTHER'],
  };

  assert.equal(await plugin.authz.role({ principal: viewerPrincipal, artifact }, ctx), 'viewer');
  assert.equal(await plugin.authz.role({ principal: editorPrincipal, artifact }, ctx), 'editor');
  assert.equal(await plugin.authz.role({ principal: mismatchPrincipal, artifact }, ctx), null);
});

test('guard blocks public sharing, external import, browser MCP, native Ask, and external URLs', async () => {
  const ctx = makeCtx();
  for (const action of ['share.change', 'link.publish', 'link.connect', 'type.publish', 'mcp.connect', 'agent.ask', 'folder.share', 'folder.publish']) {
    const decision = await plugin.guard({ action, principal: { kind: 'anonymous' } }, ctx);
    assert.equal(typeof decision?.deny, 'string', `${action} must be denied`);
  }
  const extImport = await plugin.guard({ action: 'artifact.import', detail: { url: 'https://claude.ai/share/123' } }, ctx);
  assert.equal(typeof extImport?.deny, 'string');
  const localCreate = await plugin.guard({ action: 'artifact.create', principal: { kind: 'user', id: 'u2', name: 'E', siteRole: 'member', groups: ['plugin:capstone-auth:role:editor'] } }, ctx);
  assert.equal(localCreate, undefined);
  const viewerCreate = await plugin.guard({ action: 'artifact.create', principal: { kind: 'user', id: 'u1', name: 'V', siteRole: 'member', groups: ['plugin:capstone-auth:role:viewer'] } }, ctx);
  assert.equal(typeof viewerCreate?.deny, 'string');
});

test('audit hooks log events without leaking tokens or secrets', async () => {
  const logs = [];
  await plugin.on['artifact.changed']({ by: { id: 'u2' }, artifact: { id: 'art_01', type: 'docs' } }, makeCtx(logs));
  assert.equal(logs.length, 1);
  assert.doesNotMatch(logs[0], new RegExp(SECRET));
});
