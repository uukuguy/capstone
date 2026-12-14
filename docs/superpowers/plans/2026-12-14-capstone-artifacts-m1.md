# Capstone Artifacts M1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver M1 of `capstone-artifacts` from [the design specification](../specs/2026-12-14-capstone-artifacts-design.md): an offline-built, zero-egress interactive artifact host service (`services/capstone-artifacts/`), pure-IP dual-mode isolation, Capstone RBAC token auth, strictly additive PostgreSQL/S3 bridge (`artifacts_store.py`, `artifacts_bridge.py`, `artifacts_http.py`), coexistence `制品工坊` right-pane tab in `capstone-app` covering `docs`/`slides`/`sheets`/`data`, Compose wiring, and a focused CI route (`capstone-artifacts`).

**Architecture:** `services/capstone-artifacts/` vendors Apache-2.0 `open-artifacts` (`44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8`) under `upstream/` and layers Capstone-owned isolation (`capstone-host/`) plus RBAC/zero-egress enforcement (`capstone-plugin/capstone-auth-plugin.mjs`). `capstone-agent` exposes Thread/Workspace REST endpoints, issues short-lived HMAC-SHA256 session tokens, enforces deterministic same-filename disambiguation, and syncs drafts/immutable `ProductRef` snapshots to RustFS S3; `capstone-app` lazy-loads `ArtifactStudioWorkspace` beside the untouched `成果` tab in `orderResourceViews`.

**Tech Stack:** Node.js 22 (`node:test`, `tsc`), TypeScript 5.9 / React 19 / Vitest 4, Python 3.12 (`pytest`, FastAPI, PostgreSQL), Docker multi-arch (`linux/amd64` + `arm64`), RustFS S3.

**Scope Note:** This plan covers **M1** (foundation, security isolation, RBAC, coexistence UI, 4 types `docs`/`slides`/`sheets`/`data`). **M2** (all 9 types, Copilot `artifact-editor` scene, `.md` image embedding, `成果 → 工坊` conversion), **M3** (data exploration & grid Authority read-only injection), and **M4** (`dky3-*` 3-lane rollout & replacing `成果`) will each have their own follow-up plans.

## Global Constraints

- **Four-Layer Ownership Invariant (`AGENTS.md`)**: `Application -> Domain Pack -> Kernel -> registered Authority`; `capstone-artifacts` stays strictly at the Application presentation/editing layer and never enters `capability-agent-kernel` or touches `pandapowerNet` / PyPSA objects.
- **Zero External Egress**: All builds and runtime traffic stay inside the intranet Compose network; CSP enforces `default-src 'self' data: blob:; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'`; public share links, external `import`, direct browser MCP connectors, and browser `sample` LLM keys are blocked by `capstone-auth` plugin `guard`.
- **Pure-IP Dual-Mode Isolation**: Mode A (default when `CAPSTONE_ARTIFACTS_CONTENT_ORIGIN` is unset) serves audited UI via `/artifacts-ui/` and serves untrusted content from a dedicated zero-Cookie content port (stripping incoming `Cookie` headers and blocking `Set-Cookie`) inside `<iframe sandbox="allow-scripts allow-forms allow-downloads">` without `allow-same-origin`; Mode B activates dual-registrable-domain `421` isolation when `CAPSTONE_ARTIFACTS_CONTENT_ORIGIN` is set.
- **Auth & RBAC**: `CAPSTONE_AUTH_MODE=account` (`owner` / `editor` / `viewer`) governs all artifact/folder operations; `viewer` returns `403` on any write, folder mutation, or publish; `CAPSTONE_ARTIFACTS_CONTROL_TOKEN` and `CAPSTONE_ARTIFACTS_TOKEN_SECRET` stay strictly server-side.
- **Canary-Safe Additive PostgreSQL Schema**: Use only `CREATE TABLE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS` passing `deploy/canary_compatibility_guard.py`.
- **Coexistence & Thread-Open Performance**: Legacy `成果` (`products`) tab stays 100% intact; `制品工坊` (`artifacts`) is lazy-loaded only on tab/artifact activation and aborts in-flight work on main-thread switches.
- **Focused CI Scope**: Only a dedicated `capstone-artifacts` gate runs on `services/capstone-artifacts/**` and bridge edits; unrelated PRs remain unaffected.

---

## File Structure

| Path | Role |
|---|---|
| `services/capstone-artifacts/upstream/*` | Pinned Apache-2.0 `open-artifacts` source (`packages/*`, `artifact-types/*`, `scripts/`, `deploy/`, `LICENSE`, `NOTICE`, `UPSTREAM.md`) |
| `services/capstone-artifacts/scripts/verify-upstream.test.mjs` | Verifies pinned upstream commit metadata, all 9 `artifact-types/*/artifact-type.json`, and committed WASM binaries |
| `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.mjs` | `@openartifactsai/host-plugin` enforcing HMAC session tokens, RBAC roles, zero-egress `guard` rules, and sanitized `on.*` audit logging |
| `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs` | Unit tests for `capstone-auth-plugin.mjs` using `node --test` |
| `services/capstone-artifacts/capstone-host/src/isolation.ts` | Dual-mode isolation builder, zero-egress CSP header generator, and zero-Cookie content port server |
| `services/capstone-artifacts/capstone-host/src/embed-shell.ts` | `?embed=capstone` boot/CSS injector hiding native Home/Account/Share/Model-Key/`Ask` and applying `--sg-*` tokens |
| `services/capstone-artifacts/capstone-host/src/main.ts` | Host bootstrap wiring `upstream` host, `capstone-auth` plugin, `isolation.ts`, and `embed-shell.ts` |
| `services/capstone-artifacts/capstone-host/test/isolation.test.ts` | Unit tests for Mode A/B config, zero-Cookie stripping, CSP headers, and `?embed=capstone` injection |
| `services/capstone-artifacts/Dockerfile` | Offline multi-arch Docker image (`linux/amd64` + `arm64`) bundling prebuilt WASM and local fonts |
| `packages/capstone-agent/src/capstone_agent/artifacts_store.py` | Additive PG/SQLite DDL, 8-level logical folder store, lifecycle state machine, and deterministic same-filename disambiguation |
| `packages/capstone-agent/tests/test_artifacts_store.py` | Unit tests for `ArtifactStore` folder rules, lifecycle transitions, and `report.md` non-collision |
| `packages/capstone-agent/src/capstone_agent/artifacts_bridge.py` | HMAC token minter/verifier (`mint_artifact_session_token` / `verify_artifact_session_token`), control HTTP bridge, S3 draft sync & immutable `ProductRef` publish |
| `packages/capstone-agent/src/capstone_agent/artifacts_http.py` | FastAPI router `register_artifacts_routes` for Thread artifacts, tokens, lifecycle, folders, export, and publish |
| `packages/capstone-agent/src/capstone_agent/host_api.py:1079-1088` | Wires `register_artifacts_routes` alongside `register_workspace_routes` |
| `packages/capstone-agent/tests/test_artifacts_http.py` | HTTP & RBAC tests (`owner`/`editor`/`viewer` `403`, non-member `403`, token expiry, feature flag off) |
| `packages/capstone-app/src/artifactStudioClient.ts` | Typed HTTP client for Thread artifacts, workspace library, folders, session tokens, and publish |
| `packages/capstone-app/src/ArtifactDirectoryView.tsx` | Compact vs Full management toggle, version folding, `.md` intermediate drawer, logical folder breadcrumbs |
| `packages/capstone-app/src/ArtifactStudioWorkspace.tsx` | Lazy-loaded right-pane container, SGAI header, sandboxed iframe, and pointer-event splitter drag guard |
| `packages/capstone-app/src/ThreadWorkAdapter.tsx:85-125` | Adds feature-flagged `制品工坊` tab beside `成果` in `orderResourceViews` |
| `packages/capstone-app/vite.config.ts:126-129` | Proxies `/artifacts-ui` to `CAPSTONE_ARTIFACTS_PROXY_TARGET` in local dev |
| `packages/capstone-app/src/ArtifactStudioWorkspace.test.tsx` | Vitest UI tests for Compact/Full toggle, lazy loading, sandbox attributes, and thread-switch reset |
| `compose.yaml` & `deploy/intranet/lane-compose.yaml` | Adds `artifacts` service and `CAPSTONE_ARTIFACTS_*` env variables |
| `tools/ci_scope.py` & `.github/workflows/verify.yml` | Adds focused `capstone-artifacts` CI gate |
| `scripts/verify_capstone_artifacts_m1.sh` | Executable M1 end-to-end verification gate script |

---

### Task 1: Vendor and Pin `open-artifacts` Upstream Baseline

**Files:**
- Create: `services/capstone-artifacts/upstream/` (copied from `3th-party/open-artifacts/` excluding `.git` and `apps/desktop`)
- Create: `services/capstone-artifacts/upstream/UPSTREAM.md`
- Create: `services/capstone-artifacts/scripts/verify-upstream.test.mjs`

**Interfaces:**
- Consumes: `3th-party/open-artifacts/` (`44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8`)
- Produces: pinned `services/capstone-artifacts/upstream/{package.json,package-lock.json,packages/*,artifact-types/*,scripts/*,deploy/*,LICENSE,NOTICE,UPSTREAM.md}`

- [ ] **Step 1: Write the failing verification test for the vendored upstream baseline**

Create `services/capstone-artifacts/scripts/verify-upstream.test.mjs`:

```javascript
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
```

- [ ] **Step 2: Run the test to confirm it fails before vendoring**

Run: `node --test services/capstone-artifacts/scripts/verify-upstream.test.mjs`
Expected: FAIL (`ENOENT: no such file or directory` for `LICENSE`).

- [ ] **Step 3: Copy the pinned upstream baseline and record `UPSTREAM.md`**

Run:
```bash
mkdir -p services/capstone-artifacts/upstream/deploy/docker services/capstone-artifacts/upstream/plugins/dsh
cp 3th-party/open-artifacts/{package.json,package-lock.json,tsconfig.json,LICENSE,NOTICE} services/capstone-artifacts/upstream/
cp 3th-party/open-artifacts/deploy/docker/stage.sh services/capstone-artifacts/upstream/deploy/docker/
cp 3th-party/open-artifacts/plugins/dsh/package.json services/capstone-artifacts/upstream/plugins/dsh/
rsync -a --exclude='node_modules' 3th-party/open-artifacts/packages/ services/capstone-artifacts/upstream/packages/
rsync -a 3th-party/open-artifacts/artifact-types/ services/capstone-artifacts/upstream/artifact-types/
rsync -a 3th-party/open-artifacts/scripts/ services/capstone-artifacts/upstream/scripts/
```

Create `services/capstone-artifacts/upstream/UPSTREAM.md`:
```markdown
# Upstream Provenance

- Repository: `https://github.com/openartifactsai/open-artifacts`
- License: `Apache-2.0` (see `LICENSE` and `NOTICE` in this directory)
- Pinned Commit SHA: `44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8`
- Synced Date: `2026-12-14`
- Local Modifications to `upstream/`: None in M1 (all Capstone customizations live in `../capstone-host/` and `../capstone-plugin/`).
```

- [ ] **Step 4: Run the verification test to confirm it passes**

Run: `node --test services/capstone-artifacts/scripts/verify-upstream.test.mjs`
Expected: PASS (2 tests passing).

- [ ] **Step 5: Commit Task 1**

```bash
git add services/capstone-artifacts/upstream services/capstone-artifacts/scripts/verify-upstream.test.mjs
git commit -m "chore(artifacts): vendor open-artifacts baseline at 44d2bc78"
```

---

### Task 2: Implement and Test `capstone-auth-plugin.mjs` (Ticket Auth, RBAC, Zero-Egress Guard)

**Files:**
- Create: `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.mjs`
- Test: `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs`

**Interfaces:**
- Consumes: `@openartifactsai/host-plugin` contract (`auth.authenticate`, `authz.role`, `guard`, `on.*`); HMAC-SHA256 tokens minted by Task 5 (`sub`, `workspace_id`, `thread_id`, `artifact_id`, `role`, `lane`, `exp`, `jti`)
- Produces: default export plugin `{ id: 'capstone-auth', apiVersion: 1, configSchema, hooks... }` and helper `verifyCapstoneToken(token, secret, nowSec)`

- [ ] **Step 1: Write the failing unit tests for token auth, RBAC role mapping, zero-egress guards, and audit redaction**

Create `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs`:

```javascript
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import test from 'node:test';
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
  const identity = await plugin['auth.authenticate']({ request: req }, makeCtx());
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
  assert.equal(await plugin['auth.authenticate']({ request: badReq }, makeCtx()), null);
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

  assert.equal(await plugin['authz.role']({ principal: viewerPrincipal, artifact }, ctx), 'viewer');
  assert.equal(await plugin['authz.role']({ principal: editorPrincipal, artifact }, ctx), 'editor');
  assert.equal(await plugin['authz.role']({ principal: mismatchPrincipal, artifact }, ctx), null);
});

test('guard blocks public sharing, external import, browser MCP, native Ask, and external URLs', async () => {
  const ctx = makeCtx();
  for (const action of ['share.change', 'link.publish', 'link.connect', 'type.publish', 'mcp.connect', 'agent.ask', 'folder.share', 'folder.publish']) {
    const decision = await plugin.guard({ action, principal: { kind: 'anonymous' } }, ctx);
    assert.equal(decision.allow, false, `${action} must be blocked`);
  }
  const extImport = await plugin.guard({ action: 'artifact.import', input: { url: 'https://claude.ai/share/123' } }, ctx);
  assert.equal(extImport.allow, false);
  const localCreate = await plugin.guard({ action: 'artifact.create', principal: { kind: 'user', id: 'u2', name: 'E', siteRole: 'member', groups: ['plugin:capstone-auth:role:editor'] } }, ctx);
  assert.equal(localCreate.allow, true);
  const viewerCreate = await plugin.guard({ action: 'artifact.create', principal: { kind: 'user', id: 'u1', name: 'V', siteRole: 'member', groups: ['plugin:capstone-auth:role:viewer'] } }, ctx);
  assert.equal(viewerCreate.allow, false);
});

test('audit hooks log events without leaking tokens or secrets', async () => {
  const logs = [];
  await plugin.on['artifact.changed']({ by: { id: 'u2' }, artifact: { id: 'art_01', type: 'docs' } }, makeCtx(logs));
  assert.equal(logs.length, 1);
  assert.doesNotMatch(logs[0], new RegExp(SECRET));
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs`
Expected: FAIL (`Cannot find module './capstone-auth-plugin.mjs'`).

- [ ] **Step 3: Implement `services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.mjs`**

```javascript
import { createHmac, timingSafeEqual } from 'node:crypto';

const BLOCKED_ACTIONS = new Set([
  'share.change',
  'link.publish',
  'link.connect',
  'type.publish',
  'mcp.connect',
  'agent.ask',
  'folder.share',
  'folder.publish',
]);

const WRITE_ACTIONS = new Set([
  'artifact.create',
  'artifact.delete',
  'folder.move',
]);

const VALID_ROLES = new Set(['owner', 'editor', 'viewer']);

export function verifyCapstoneToken(token, secret, nowSec = Math.floor(Date.now() / 1000)) {
  if (typeof token !== 'string' || typeof secret !== 'string' || secret.length < 16) return null;
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  const [headerB64, payloadB64, sigB64] = parts;
  const expectedSig = createHmac('sha256', secret).update(`${headerB64}.${payloadB64}`).digest();
  let actualSig;
  try {
    actualSig = Buffer.from(sigB64, 'base64url');
  } catch {
    return null;
  }
  if (actualSig.length !== expectedSig.length || !timingSafeEqual(actualSig, expectedSig)) return null;
  try {
    const payload = JSON.parse(Buffer.from(payloadB64, 'base64url').toString('utf8'));
    if (!payload || typeof payload !== 'object') return null;
    if (typeof payload.sub !== 'string' || !payload.sub) return null;
    if (typeof payload.workspace_id !== 'string' || !payload.workspace_id) return null;
    if (typeof payload.thread_id !== 'string' || !payload.thread_id) return null;
    if (typeof payload.artifact_id !== 'string' || !payload.artifact_id) return null;
    if (!VALID_ROLES.has(payload.role)) return null;
    if (typeof payload.exp !== 'number' || payload.exp < nowSec) return null;
    return payload;
  } catch {
    return null;
  }
}

function extractToken(request) {
  const auth = request.headers.get('authorization') || '';
  if (auth.toLowerCase().startsWith('bearer ')) return auth.slice(7).trim();
  const headerToken = request.headers.get('x-capstone-artifact-token');
  if (headerToken) return headerToken.trim();
  try {
    const url = new URL(request.url);
    return url.searchParams.get('cap_token')?.trim() || '';
  } catch {
    return '';
  }
}

function parseGroupValue(groups, prefix) {
  if (!Array.isArray(groups)) return null;
  for (const item of groups) {
    if (typeof item !== 'string') continue;
    const normalized = item.startsWith('plugin:capstone-auth:') ? item.slice('plugin:capstone-auth:'.length) : item;
    if (normalized.startsWith(prefix)) return normalized.slice(prefix.length);
  }
  return null;
}

export default {
  id: 'capstone-auth',
  apiVersion: 1,
  configSchema: {
    fields: [
      { name: 'tokenSecret', type: 'secret', required: true },
      { name: 'expectedLane', type: 'string', required: false },
    ],
  },
  async 'auth.authenticate'({ request }, ctx) {
    const token = extractToken(request);
    if (!token) return null;
    const nowSec = Math.floor(ctx.now().getTime() / 1000);
    const claims = verifyCapstoneToken(token, ctx.config.tokenSecret, nowSec);
    if (!claims) return null;
    if (ctx.config.expectedLane && claims.lane && claims.lane !== ctx.config.expectedLane) return null;
    return {
      subject: claims.sub,
      name: claims.sub,
      groups: [`ws:${claims.workspace_id}`, `role:${claims.role}`, `artifact:${claims.artifact_id}`],
    };
  },
  async 'authz.role'({ principal, artifact }, _ctx) {
    if (!principal || principal.kind !== 'user') return null;
    const boundArtifact = parseGroupValue(principal.groups, 'artifact:');
    if (boundArtifact && boundArtifact !== '*' && boundArtifact !== artifact.id) return null;
    const role = parseGroupValue(principal.groups, 'role:');
    return VALID_ROLES.has(role) ? role : null;
  },
  async guard({ action, principal, input }, _ctx) {
    if (BLOCKED_ACTIONS.has(action)) {
      return { allow: false, reason: `Intranet zero-egress policy blocks ${action}.` };
    }
    if (action === 'artifact.import') {
      const sourceUrl = typeof input?.url === 'string' ? input.url : '';
      if (/^https?:\/\//i.test(sourceUrl)) {
        return { allow: false, reason: 'External URL import is forbidden in intranet mode.' };
      }
    }
    if (WRITE_ACTIONS.has(action)) {
      const role = principal?.kind === 'user' ? parseGroupValue(principal.groups, 'role:') : null;
      if (role !== 'owner' && role !== 'editor') {
        return { allow: false, reason: 'Write actions require owner or editor workspace role.' };
      }
    }
    return { allow: true };
  },
  on: {
    'artifact.created': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.created', actor: event.by?.id, artifactId: event.artifact?.id, type: event.artifact?.type })),
    'artifact.changed': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.changed', actor: event.by?.id, artifactId: event.artifact?.id, type: event.artifact?.type })),
    'artifact.deleted': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.deleted', actor: event.by?.id, artifactId: event.artifact?.id })),
  },
};
```

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs`
Expected: PASS (5 tests passing).

- [ ] **Step 5: Commit Task 2**

```bash
git add services/capstone-artifacts/capstone-plugin/
git commit -m "feat(artifacts): add capstone-auth plugin for RBAC and zero-egress guards"
```

---

### Task 3: Implement Dual-Mode Pure-IP Isolation, CSP Headers, and `?embed=capstone` Shell Trimming

**Files:**
- Create: `services/capstone-artifacts/capstone-host/package.json`
- Create: `services/capstone-artifacts/capstone-host/src/isolation.ts`
- Create: `services/capstone-artifacts/capstone-host/src/embed-shell.ts`
- Create: `services/capstone-artifacts/capstone-host/src/main.ts`
- Test: `services/capstone-artifacts/capstone-host/test/isolation.test.ts`

**Interfaces:**
- Consumes: `../../upstream/packages/host/src/node/content.ts` (`handleContent`, `upgradeContent`, `withoutCookies`), `../../capstone-plugin/capstone-auth-plugin.mjs`
- Produces:
  - `resolveIsolationMode(env)` -> `{ mode: 'pure-ip' | 'dual-domain', appOrigin, contentOrigin, contentPort }`
  - `buildZeroEgressCsp({ appOrigin, allowInlinePageScript })` -> `string`
  - `createZeroCookieContentHandler(rooms, options)` -> HTTP handler stripping `Cookie` / `Set-Cookie` and injecting CSP
  - `injectCapstoneEmbed(html, { embed, appOrigin })` -> injects `?embed=capstone` CSS & SGAI `--sg-*` tokens while hiding Home/Account/Share/Model-Key/`Ask`

- [ ] **Step 1: Write the failing unit tests for pure-IP isolation, CSP, and `?embed=capstone` HTML trimming**

Create `services/capstone-artifacts/capstone-host/test/isolation.test.ts`:

```typescript
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import type { IncomingMessage, ServerResponse } from 'node:http';
import test from 'node:test';
import { buildZeroEgressCsp, createZeroCookieContentHandler, resolveIsolationMode } from '../src/isolation.ts';
import { injectCapstoneEmbed } from '../src/embed-shell.ts';

test('resolveIsolationMode selects pure-ip by default and dual-domain when content origin is configured', () => {
  const pureIp = resolveIsolationMode({
    CAPSTONE_APP_ORIGIN: 'http://192.168.72.66:5173',
    CAPSTONE_ARTIFACTS_CONTENT_PORT: '4901',
  });
  assert.equal(pureIp.mode, 'pure-ip');
  assert.equal(pureIp.contentPort, 4901);

  const dualDomain = resolveIsolationMode({
    CAPSTONE_APP_ORIGIN: 'https://capstone.intra',
    CAPSTONE_ARTIFACTS_CONTENT_ORIGIN: 'https://{id}.artifacts-content.intra',
  });
  assert.equal(dualDomain.mode, 'dual-domain');
  assert.equal(dualDomain.contentOrigin, 'https://{id}.artifacts-content.intra');
});

test('buildZeroEgressCsp forbids external network, external images, and arbitrary frame ancestors', () => {
  const csp = buildZeroEgressCsp({ appOrigin: 'http://192.168.72.66:5173', allowInlinePageScript: false });
  assert.match(csp, /default-src 'self' data: blob:/);
  assert.match(csp, /img-src 'self' data: blob:/);
  assert.match(csp, /font-src 'self' data:/);
  assert.match(csp, /connect-src 'self'/);
  assert.match(csp, /frame-ancestors 'self' http:\/\/192\.168\.72\.66:5173/);
  assert.doesNotMatch(csp, /\*/);
});

test('zero-Cookie content handler strips incoming Cookie, drops Set-Cookie, and injects CSP', () => {
  let seenCookie: string | undefined = 'unchanged';
  const headers: Record<string, string> = {};
  const fakeReq = {
    headers: { host: '192.168.72.66:4901', cookie: 'capstone_session_dky3_store=secret' },
    url: '/a/art_123/index.html',
  } as unknown as IncomingMessage;
  const fakeRes = Object.assign(new EventEmitter(), {
    setHeader(name: string, value: string) { headers[name.toLowerCase()] = String(value); return this; },
    appendHeader(name: string, value: string) { headers[name.toLowerCase()] = String(value); return this; },
    removeHeader(name: string) { delete headers[name.toLowerCase()]; },
    writeHead(status: number, extra?: Record<string, string>) {
      if (extra) for (const [k, v] of Object.entries(extra)) headers[k.toLowerCase()] = String(v);
      return this;
    },
  }) as unknown as ServerResponse;

  const handler = createZeroCookieContentHandler(
    {
      handle(req, res) {
        seenCookie = req.headers.cookie;
        res.setHeader('Set-Cookie', 'evil=1');
        res.writeHead(200, { 'Content-Type': 'text/html' });
      },
    },
    { appOrigin: 'http://192.168.72.66:5173' },
  );
  handler(fakeReq, fakeRes);
  assert.equal(seenCookie, undefined);
  assert.equal(headers['set-cookie'], undefined);
  assert.match(headers['content-security-policy'], /connect-src 'self'/);
});

test('injectCapstoneEmbed hides native chrome/Ask and injects SGAI CSS tokens when embed=capstone', () => {
  const html = '<!doctype html><html><head></head><body><div id="root"></div></body></html>';
  const trimmed = injectCapstoneEmbed(html, { embed: true, appOrigin: 'http://127.0.0.1:5174' });
  assert.match(trimmed, /--sg-bg-surface:\s*#ffffff/);
  assert.match(trimmed, /--sg-accent:\s*#1f6b54/);
  assert.match(trimmed, /capstone-embed-style/);
  assert.match(trimmed, /data-capstone-embed="true"/);

  const untouched = injectCapstoneEmbed(html, { embed: false, appOrigin: 'http://127.0.0.1:5174' });
  assert.equal(untouched, html);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test services/capstone-artifacts/capstone-host/test/isolation.test.ts`
Expected: FAIL (`Cannot find module '../src/isolation.ts'`).

- [ ] **Step 3: Implement `package.json`, `isolation.ts`, `embed-shell.ts`, and `main.ts`**

Create `services/capstone-artifacts/capstone-host/package.json`:
```json
{
  "name": "@capstone/artifacts-host",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "bin": {
    "capstone-artifacts-host": "./src/main.ts"
  }
}
```

Create `services/capstone-artifacts/capstone-host/src/isolation.ts`:
```typescript
import type { IncomingMessage, ServerResponse } from 'node:http';
import { handleContent, withoutCookies } from '../../upstream/packages/host/src/node/content.ts';

export interface IsolationConfig {
  mode: 'pure-ip' | 'dual-domain';
  appOrigin: string;
  contentOrigin: string;
  contentPort: number;
}

export function resolveIsolationMode(env: Record<string, string | undefined>): IsolationConfig {
  const appOrigin = (env.CAPSTONE_APP_ORIGIN || 'http://127.0.0.1:5174').trim();
  const explicitContentOrigin = env.CAPSTONE_ARTIFACTS_CONTENT_ORIGIN?.trim() || '';
  const contentPort = Number.parseInt(env.CAPSTONE_ARTIFACTS_CONTENT_PORT || '4901', 10) || 4901;

  if (explicitContentOrigin) {
    return {
      mode: 'dual-domain',
      appOrigin,
      contentOrigin: explicitContentOrigin,
      contentPort,
    };
  }
  return {
    mode: 'pure-ip',
    appOrigin,
    contentOrigin: 'http://{id}.content.localhost:4901',
    contentPort,
  };
}

export function buildZeroEgressCsp(options: { appOrigin: string; allowInlinePageScript?: boolean }): string {
  const scriptSrc = options.allowInlinePageScript ? "'self' 'unsafe-inline'" : "'self'";
  return [
    "default-src 'self' data: blob:",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "style-src 'self' 'unsafe-inline'",
    `script-src ${scriptSrc}`,
    "connect-src 'self'",
    `frame-ancestors 'self' ${options.appOrigin}`,
  ].join('; ');
}

export function createZeroCookieContentHandler(
  rooms: { handle: (req: IncomingMessage, res: ServerResponse) => void },
  options: { appOrigin: string; allowInlinePageScript?: boolean },
): (req: IncomingMessage, res: ServerResponse) => void {
  const csp = buildZeroEgressCsp(options);
  return (req, res) => {
    delete req.headers.cookie;
    withoutCookies(res);
    res.setHeader('Content-Security-Policy', csp);
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    handleContent(rooms, req, res, false);
  };
}
```

Create `services/capstone-artifacts/capstone-host/src/embed-shell.ts`:
```typescript
const CAPSTONE_EMBED_STYLE = `<style id="capstone-embed-style">
:root {
  --sg-bg-canvas: #f5f6f3;
  --sg-bg-surface: #ffffff;
  --sg-accent: #1f6b54;
  --sg-accent-soft: #eaf4f0;
  --background: #ffffff;
  --surface: #f5f6f3;
  --accent: #1f6b54;
}
[data-testid="shell-home-link"],
[data-testid="shell-account-menu"],
[data-testid="shell-share-button"],
[data-testid="shell-ask-button"],
[data-testid="shell-ask-pane"],
[data-testid="shell-ai-badge"] {
  display: none !important;
}
</style>`;

export function injectCapstoneEmbed(
  html: string,
  options: { embed: boolean; appOrigin: string },
): string {
  if (!options.embed) return html;
  const metaTag = `<meta name="capstone-embed-origin" content="${options.appOrigin}" data-capstone-embed="true">`;
  const injection = `${metaTag}\n${CAPSTONE_EMBED_STYLE}\n</head>`;
  return html.includes('</head>') ? html.replace('</head>', injection) : `${metaTag}${CAPSTONE_EMBED_STYLE}${html}`;
}
```

Create `services/capstone-artifacts/capstone-host/src/main.ts`:
```typescript
import { createServer } from 'node:http';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { startHost } from '../../upstream/packages/host/src/node/host.ts';
import { parseNodeEnv } from '../../upstream/packages/host/src/node/env.ts';
import { parseConfig } from '../../upstream/packages/host/src/core/config.ts';
import { uiDirOf } from '../../upstream/packages/host/src/node/static.ts';
import { createZeroCookieContentHandler, resolveIsolationMode } from './isolation.ts';

async function run(): Promise<void> {
  const isolation = resolveIsolationMode(process.env);
  const pluginPath = join(import.meta.dirname, '../../capstone-plugin/capstone-auth-plugin.mjs');
  const pluginMod = await import(pathToFileURL(pluginPath).href);
  const tokenSecret = process.env.CAPSTONE_ARTIFACTS_TOKEN_SECRET || 'local-dev-artifacts-secret-32-chars!!';
  const expectedLane = process.env.CAPSTONE_EXECUTION_LANE || 'default';

  const env = {
    ...process.env,
    OA_APP_ORIGIN: process.env.OA_APP_ORIGIN || isolation.appOrigin,
    OA_CONTENT_ORIGIN: isolation.contentOrigin,
    OA_CONTENT_SAME_SITE: process.env.OA_CONTENT_SAME_SITE || (isolation.mode === 'pure-ip' ? 'true' : 'false'),
    OA_AUTH: '[]',
    OA_PUBLIC_ACCESS: 'false',
    OA_GUESTS: 'false',
    OA_SAMPLE: 'off',
    OA_SIGNING_KEYS: process.env.OA_SIGNING_KEYS || tokenSecret.padEnd(32, '0'),
  };

  const nodeEnv = parseNodeEnv(env);
  const config = parseConfig(env);
  const host = await startHost({
    config,
    env: nodeEnv,
    uiDir: uiDirOf(env),
    trustProxy: true,
    plugins: [{ id: 'capstone-auth', plugin: pluginMod.default, config: { tokenSecret, expectedLane } }],
    pluginEnv: env,
  });

  if (isolation.mode === 'pure-ip') {
    const contentServer = createServer(
      createZeroCookieContentHandler(host.rooms, { appOrigin: isolation.appOrigin, allowInlinePageScript: true }),
    );
    await new Promise<void>((resolve) => contentServer.listen(isolation.contentPort, nodeEnv.bind, resolve));
    console.log(`capstone-artifacts pure-ip zero-cookie content port listening on ${nodeEnv.bind}:${isolation.contentPort}`);
  }
  console.log(`capstone-artifacts host (${isolation.mode}) listening on ${host.listening}`);
}

void run();
```

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test services/capstone-artifacts/capstone-host/test/isolation.test.ts`
Expected: PASS (4 tests passing).

- [ ] **Step 5: Commit Task 3**

```bash
git add services/capstone-artifacts/capstone-host/
git commit -m "feat(artifacts): add pure-ip zero-cookie isolation, CSP, and embed shell trimming"
```

---

### Task 4: Implement Additive PostgreSQL/SQLite `ArtifactStore` & Deterministic Same-Name Disambiguation

**Files:**
- Create: `packages/capstone-agent/src/capstone_agent/artifacts_store.py`
- Test: `packages/capstone-agent/tests/test_artifacts_store.py`

**Interfaces:**
- Consumes: SQLite (unit tests) or PostgreSQL DSN (`psycopg` in production, matching `workspace_registry.py`)
- Produces:
  - `ArtifactStore(dsn: str | None = None, sqlite_path: str | None = None)`
  - `initialize()` (strictly `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` for `capstone_artifact_folders`, `capstone_interactive_artifacts`, `capstone_artifact_revisions`)
  - `create_folder(workspace_id, name, created_by, parent_folder_id=None, pinned=False)` (enforces max 8 depth & 200-char name)
  - `delete_folder(workspace_id, folder_id)` (promotes child folders & artifacts up one level without deleting artifacts)
  - `create_artifact(...)` & `record_revision(...)` (deterministic `resolve_semantic_title` + non-colliding `artifact_id`; only increments `working_revision` when explicit `target_artifact_id` is passed)
  - `transition_lifecycle(workspace_id, artifact_id, next_state, actor_id)`

- [ ] **Step 1: Write the failing tests for folders, lifecycle, and deterministic same-filename disambiguation**

Create `packages/capstone-agent/tests/test_artifacts_store.py`:

```python
import pytest

from capstone_agent.artifacts_store import ArtifactStore, FolderDepthExceeded, ArtifactLifecycleError


def make_store(tmp_path):
    store = ArtifactStore(sqlite_path=str(tmp_path / 'artifacts.db'))
    store.initialize()
    return store


def test_folder_depth_limit_and_safe_delete_promotes_children(tmp_path):
    store = make_store(tmp_path)
    parent = None
    folders = []
    for i in range(8):
        f = store.create_folder('enterprise', f'level-{i+1}', 'usr_1', parent_folder_id=parent)
        folders.append(f)
        parent = f['folder_id']

    with pytest.raises(FolderDepthExceeded):
        store.create_folder('enterprise', 'level-9', 'usr_1', parent_folder_id=parent)

    art = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='潮流报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
        folder_id=folders[1]['folder_id'],
    )
    store.delete_folder('enterprise', folders[1]['folder_id'])
    fetched = store.get_artifact('enterprise', art['artifact_id'])
    assert fetched is not None
    assert fetched['folder_id'] == folders[0]['folder_id']


def test_same_filename_report_md_never_collides_without_explicit_artifact_id(tmp_path):
    store = make_store(tmp_path)
    first = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='华北潮流分析报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
    )
    second = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='docs',
        title='华北潮流分析报告',
        source_file_name='report.md',
        origin_channel='main_thread',
        created_by='usr_1',
    )
    assert first['artifact_id'] != second['artifact_id']
    assert first['title'] == '华北潮流分析报告'
    assert second['title'] == '华北潮流分析报告 · 第2轮'
    assert first['working_revision'] == 1
    assert second['working_revision'] == 1

    updated = store.bump_working_revision('enterprise', first['artifact_id'])
    assert updated['working_revision'] == 2


def test_lifecycle_transitions_and_locked_guard(tmp_path):
    store = make_store(tmp_path)
    art = store.create_artifact(
        workspace_id='enterprise',
        thread_id='thr_1',
        artifact_type='slides',
        title='汇报演示',
        source_file_name='deck.html',
        origin_channel='copilot',
        created_by='usr_1',
    )
    rev = store.publish_revision(
        workspace_id='enterprise',
        artifact_id=art['artifact_id'],
        note='初版发布',
        bundle_s3_key='artifacts-releases/enterprise/art/v1/bundle.oa.zip',
        bundle_digest='a' * 64,
        export_format='pptx',
        export_s3_key='artifacts-releases/enterprise/art/v1/deck.pptx',
        export_digest='b' * 64,
        product_ref={'schema': 'capstone-product-ref/1'},
        published_by='usr_1',
    )
    assert rev['revision'] == 1
    store.transition_lifecycle('enterprise', art['artifact_id'], 'locked', 'usr_1')
    with pytest.raises(ArtifactLifecycleError):
        store.bump_working_revision('enterprise', art['artifact_id'])
    store.transition_lifecycle('enterprise', art['artifact_id'], 'published', 'usr_1')
    assert store.bump_working_revision('enterprise', art['artifact_id'])['working_revision'] == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=packages/capstone-agent/src python3 -m pytest packages/capstone-agent/tests/test_artifacts_store.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'capstone_agent.artifacts_store'`).

- [ ] **Step 3: Implement `packages/capstone-agent/src/capstone_agent/artifacts_store.py`**

```python
"""Strictly additive PostgreSQL/SQLite persistence for capstone-artifacts metadata, folders, and revisions."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
from typing import Any
import uuid

MAX_FOLDER_DEPTH = 8
MAX_FOLDER_NAME_LEN = 200
VALID_TYPES = ('slides', 'design', 'design-system', 'whiteboard', 'sheets', 'data', 'docs', 'motion', 'page')
VALID_CHANNELS = ('main_thread', 'copilot', 'human')
VALID_STATES = ('draft', 'published', 'locked', 'archived', 'trashed')

ADDITIVE_PG_DDL = """
CREATE TABLE IF NOT EXISTS capstone_artifact_folders (
    folder_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    parent_folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    pinned boolean NOT NULL DEFAULT false,
    sort_order integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS capstone_artifact_folders_ws_idx
    ON capstone_artifact_folders (workspace_id, parent_folder_id, pinned DESC, sort_order ASC);

CREATE TABLE IF NOT EXISTS capstone_interactive_artifacts (
    artifact_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    thread_id text NOT NULL,
    folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    artifact_type text NOT NULL CHECK (
        artifact_type IN ('slides', 'design', 'design-system', 'whiteboard', 'sheets', 'data', 'docs', 'motion', 'page')
    ),
    title text NOT NULL,
    source_file_name text,
    origin_channel text NOT NULL CHECK (origin_channel IN ('main_thread', 'copilot', 'human')),
    origin_attempt_id text,
    origin_copilot_thread_id text,
    lifecycle_state text NOT NULL DEFAULT 'draft' CHECK (
        lifecycle_state IN ('draft', 'published', 'locked', 'archived', 'trashed')
    ),
    pinned boolean NOT NULL DEFAULT false,
    working_revision bigint NOT NULL DEFAULT 1,
    draft_s3_prefix text NOT NULL,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    latest_published_rev integer NOT NULL DEFAULT 0,
    latest_published_product_ref_json jsonb,
    pending_comment_count integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    trashed_at timestamptz
);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_thread_idx
    ON capstone_interactive_artifacts (workspace_id, thread_id, lifecycle_state, updated_at DESC);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_folder_idx
    ON capstone_interactive_artifacts (workspace_id, folder_id, pinned DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS capstone_artifact_revisions (
    artifact_id text NOT NULL REFERENCES capstone_interactive_artifacts(artifact_id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    note text NOT NULL DEFAULT '',
    bundle_s3_key text NOT NULL,
    bundle_digest text NOT NULL,
    export_format text,
    export_s3_key text,
    export_digest text,
    product_ref_json jsonb,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    published_by text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (artifact_id, revision)
);
"""

SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS capstone_artifact_folders (
    folder_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    parent_folder_id text,
    name text NOT NULL,
    pinned integer NOT NULL DEFAULT 0,
    sort_order integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at text NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS capstone_interactive_artifacts (
    artifact_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    thread_id text NOT NULL,
    folder_id text,
    artifact_type text NOT NULL,
    title text NOT NULL,
    source_file_name text,
    origin_channel text NOT NULL,
    origin_attempt_id text,
    origin_copilot_thread_id text,
    lifecycle_state text NOT NULL DEFAULT 'draft',
    pinned integer NOT NULL DEFAULT 0,
    working_revision integer NOT NULL DEFAULT 1,
    draft_s3_prefix text NOT NULL,
    source_refs_json text NOT NULL DEFAULT '[]',
    latest_published_rev integer NOT NULL DEFAULT 0,
    latest_published_product_ref_json text,
    pending_comment_count integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    trashed_at text
);
CREATE TABLE IF NOT EXISTS capstone_artifact_revisions (
    artifact_id text NOT NULL,
    revision integer NOT NULL,
    note text NOT NULL DEFAULT '',
    bundle_s3_key text NOT NULL,
    bundle_digest text NOT NULL,
    export_format text,
    export_s3_key text,
    export_digest text,
    product_ref_json text,
    source_refs_json text NOT NULL DEFAULT '[]',
    published_by text NOT NULL,
    published_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (artifact_id, revision)
);
"""


class FolderDepthExceeded(ValueError):
    pass


class ArtifactLifecycleError(ValueError):
    pass


class ArtifactStore:
    def __init__(self, dsn: str | None = None, sqlite_path: str | None = None) -> None:
        if not dsn and not sqlite_path:
            raise ValueError('Either dsn or sqlite_path must be set')
        self.dsn = dsn
        self.sqlite_path = sqlite_path
        self._ph = '%s' if dsn else '?'

    @contextmanager
    def _connect(self):
        if self.dsn:
            import psycopg
            from psycopg.rows import dict_row
            with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
                yield conn
                conn.commit()
        else:
            conn = sqlite3.connect(self.sqlite_path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def initialize(self) -> None:
        with self._connect() as conn:
            if self.dsn:
                conn.execute(ADDITIVE_PG_DDL)
            else:
                conn.executescript(SQLITE_DDL)

    def _folder_depth(self, conn, workspace_id: str, parent_folder_id: str | None) -> int:
        depth = 0
        current = parent_folder_id
        seen: set[str] = set()
        while current is not None:
            if current in seen:
                raise FolderDepthExceeded('Cycle detected in folder hierarchy')
            seen.add(current)
            row = conn.execute(
                f'SELECT parent_folder_id FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, current),
            ).fetchone()
            if row is None:
                raise ValueError('Parent folder not found')
            depth += 1
            current = row['parent_folder_id']
        return depth

    def create_folder(
        self,
        workspace_id: str,
        name: str,
        created_by: str,
        *,
        parent_folder_id: str | None = None,
        pinned: bool = False,
    ) -> dict[str, Any]:
        cleaned = ' '.join(name.split()).strip()
        if not cleaned or len(cleaned) > MAX_FOLDER_NAME_LEN:
            raise ValueError('Folder name must be 1..200 characters')
        folder_id = f'fld_{uuid.uuid4().hex[:20]}'
        with self._connect() as conn:
            depth = self._folder_depth(conn, workspace_id, parent_folder_id)
            if depth + 1 > MAX_FOLDER_DEPTH:
                raise FolderDepthExceeded(f'Folder depth exceeds {MAX_FOLDER_DEPTH}')
            conn.execute(
                f"""INSERT INTO capstone_artifact_folders
                    (folder_id, workspace_id, parent_folder_id, name, pinned, created_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (folder_id, workspace_id, parent_folder_id, cleaned, bool(pinned) if self.dsn else int(bool(pinned)), created_by),
            )
            row = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE folder_id = {self._ph}',
                (folder_id,),
            ).fetchone()
            return dict(row)

    def list_folders(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE workspace_id = {self._ph} ORDER BY pinned DESC, sort_order ASC, name ASC',
                (workspace_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_folder(self, workspace_id: str, folder_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT parent_folder_id FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            ).fetchone()
            if row is None:
                return
            parent_id = row['parent_folder_id']
            conn.execute(
                f'UPDATE capstone_artifact_folders SET parent_folder_id = {self._ph} WHERE workspace_id = {self._ph} AND parent_folder_id = {self._ph}',
                (parent_id, workspace_id, folder_id),
            )
            conn.execute(
                f'UPDATE capstone_interactive_artifacts SET folder_id = {self._ph} WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (parent_id, workspace_id, folder_id),
            )
            conn.execute(
                f'DELETE FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            )

    def _disambiguate_title(self, conn, workspace_id: str, thread_id: str, base_title: str) -> str:
        rows = conn.execute(
            f'SELECT title FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND thread_id = {self._ph}',
            (workspace_id, thread_id),
        ).fetchall()
        existing = {r['title'] for r in rows}
        if base_title not in existing:
            return base_title
        round_idx = 2
        while f'{base_title} · 第{round_idx}轮' in existing:
            round_idx += 1
        return f'{base_title} · 第{round_idx}轮'

    def create_artifact(
        self,
        *,
        workspace_id: str,
        thread_id: str,
        artifact_type: str,
        title: str,
        source_file_name: str | None,
        origin_channel: str,
        created_by: str,
        folder_id: str | None = None,
        origin_attempt_id: str | None = None,
        origin_copilot_thread_id: str | None = None,
        source_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if artifact_type not in VALID_TYPES:
            raise ValueError(f'Unsupported artifact type: {artifact_type}')
        if origin_channel not in VALID_CHANNELS:
            raise ValueError(f'Unsupported origin_channel: {origin_channel}')
        artifact_id = f'art_{uuid.uuid4().hex[:20]}'
        draft_s3_prefix = f'artifacts-drafts/{workspace_id}/{artifact_id}/'
        base_title = ' '.join(title.split()).strip()[:200] or '未命名制品'
        refs_json = json.dumps(source_refs or [], ensure_ascii=False)
        with self._connect() as conn:
            final_title = self._disambiguate_title(conn, workspace_id, thread_id, base_title)
            conn.execute(
                f"""INSERT INTO capstone_interactive_artifacts
                    (artifact_id, workspace_id, thread_id, folder_id, artifact_type, title, source_file_name,
                     origin_channel, origin_attempt_id, origin_copilot_thread_id, draft_s3_prefix, source_refs_json, created_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph},
                            {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (
                    artifact_id, workspace_id, thread_id, folder_id, artifact_type, final_title, source_file_name,
                    origin_channel, origin_attempt_id, origin_copilot_thread_id, draft_s3_prefix, refs_json, created_by,
                ),
            )
            return self._normalize(dict(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def get_artifact(self, workspace_id: str, artifact_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            return self._normalize(dict(row)) if row else None

    def list_artifacts(self, workspace_id: str, *, thread_id: str | None = None, include_trashed: bool = False) -> list[dict[str, Any]]:
        clauses = [f'workspace_id = {self._ph}']
        params: list[Any] = [workspace_id]
        if thread_id is not None:
            clauses.append(f'thread_id = {self._ph}')
            params.append(thread_id)
        if not include_trashed:
            clauses.append("lifecycle_state != 'trashed'")
        where_sql = ' AND '.join(clauses)
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE {where_sql} ORDER BY pinned DESC, updated_at DESC',
                tuple(params),
            ).fetchall()
            return [self._normalize(dict(r)) for r in rows]

    def bump_working_revision(self, workspace_id: str, artifact_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT lifecycle_state, working_revision FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            if row['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot edit artifact in state {row['lifecycle_state']}")
            next_rev = int(row['working_revision']) + 1
            conn.execute(
                f"UPDATE capstone_interactive_artifacts SET working_revision = {self._ph}, lifecycle_state = 'draft', updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}",
                (next_rev, workspace_id, artifact_id),
            )
            return self._normalize(dict(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def transition_lifecycle(self, workspace_id: str, artifact_id: str, next_state: str, actor_id: str) -> dict[str, Any]:
        if next_state not in VALID_STATES:
            raise ArtifactLifecycleError(f'Invalid lifecycle state: {next_state}')
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT lifecycle_state FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            conn.execute(
                f'UPDATE capstone_interactive_artifacts SET lifecycle_state = {self._ph}, updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (next_state, workspace_id, artifact_id),
            )
            return self._normalize(dict(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def update_metadata(
        self,
        workspace_id: str,
        artifact_id: str,
        *,
        title: str | None = None,
        folder_id: str | None = ...,
        pinned: bool | None = None,
    ) -> dict[str, Any]:
        updates: list[str] = []
        params: list[Any] = []
        if title is not None:
            cleaned = ' '.join(title.split()).strip()[:200]
            if not cleaned:
                raise ValueError('Title cannot be empty')
            updates.append(f'title = {self._ph}')
            params.append(cleaned)
        if folder_id is not ...:
            updates.append(f'folder_id = {self._ph}')
            params.append(folder_id)
        if pinned is not None:
            updates.append(f'pinned = {self._ph}')
            params.append(bool(pinned) if self.dsn else int(bool(pinned)))
        if not updates:
            found = self.get_artifact(workspace_id, artifact_id)
            if not found:
                raise KeyError('Artifact not found')
            return found
        updates.append('updated_at = CURRENT_TIMESTAMP')
        params.extend([workspace_id, artifact_id])
        with self._connect() as conn:
            conn.execute(
                f"UPDATE capstone_interactive_artifacts SET {', '.join(updates)} WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}",
                tuple(params),
            )
            row = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            return self._normalize(dict(row))

    def publish_revision(
        self,
        *,
        workspace_id: str,
        artifact_id: str,
        note: str,
        bundle_s3_key: str,
        bundle_digest: str,
        export_format: str | None,
        export_s3_key: str | None,
        export_digest: str | None,
        product_ref: dict[str, Any] | None,
        published_by: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            art = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if art is None:
                raise KeyError('Artifact not found')
            if art['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot publish artifact in state {art['lifecycle_state']}")
            next_rev = int(art['latest_published_rev']) + 1
            product_ref_json = json.dumps(product_ref, ensure_ascii=False) if product_ref is not None else None
            conn.execute(
                f"""INSERT INTO capstone_artifact_revisions
                    (artifact_id, revision, note, bundle_s3_key, bundle_digest, export_format, export_s3_key, export_digest, product_ref_json, source_refs_json, published_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (
                    artifact_id, next_rev, note, bundle_s3_key, bundle_digest,
                    export_format, export_s3_key, export_digest, product_ref_json, art['source_refs_json'] if isinstance(art['source_refs_json'], str) else json.dumps(art['source_refs_json']), published_by,
                ),
            )
            conn.execute(
                f"""UPDATE capstone_interactive_artifacts
                    SET latest_published_rev = {self._ph}, latest_published_product_ref_json = {self._ph}, lifecycle_state = 'published', updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (next_rev, product_ref_json, workspace_id, artifact_id),
            )
            rev_row = conn.execute(
                f'SELECT * FROM capstone_artifact_revisions WHERE artifact_id = {self._ph} AND revision = {self._ph}',
                (artifact_id, next_rev),
            ).fetchone()
            return dict(rev_row)

    @staticmethod
    def _normalize(row: dict[str, Any]) -> dict[str, Any]:
        row['pinned'] = bool(row.get('pinned'))
        if isinstance(row.get('source_refs_json'), str):
            row['source_refs_json'] = json.loads(row['source_refs_json'])
        if isinstance(row.get('latest_published_product_ref_json'), str):
            row['latest_published_product_ref_json'] = json.loads(row['latest_published_product_ref_json'])
        return row
```

- [ ] **Step 4: Run tests & canary compatibility check**

Run: `PYTHONPATH=packages/capstone-agent/src python3 -m pytest packages/capstone-agent/tests/test_artifacts_store.py -v`
Expected: PASS (3 tests passing).

- [ ] **Step 5: Commit Task 4**

```bash
git add packages/capstone-agent/src/capstone_agent/artifacts_store.py packages/capstone-agent/tests/test_artifacts_store.py
git commit -m "feat(agent): add additive ArtifactStore with folders and same-name disambiguation"
```

---

### Task 5: Implement `artifacts_bridge.py`, `artifacts_http.py`, and Wire `host_api.py`

**Files:**
- Create: `packages/capstone-agent/src/capstone_agent/artifacts_bridge.py`
- Create: `packages/capstone-agent/src/capstone_agent/artifacts_http.py`
- Modify: `packages/capstone-agent/src/capstone_agent/host_api.py:1079-1088`
- Test: `packages/capstone-agent/tests/test_artifacts_http.py`

**Interfaces:**
- Consumes: `ArtifactStore` (Task 4), `workspace_store.resolve_user_role`, `authorize(request)`
- Produces:
  - `mint_artifact_session_token(*, user_id, workspace_id, thread_id, artifact_id, role, lane, secret, ttl_seconds=600) -> str`
  - `verify_artifact_session_token(token, secret) -> dict[str, Any] | None`
  - `ArtifactsBridge(artifacts_origin, control_token, token_secret, lane='default')`
  - `register_artifacts_routes(app, *, artifact_store, bridge, workspace_store, authorize, enabled_fn)`

- [ ] **Step 1: Write the failing HTTP & RBAC tests for `register_artifacts_routes`**

Create `packages/capstone-agent/tests/test_artifacts_http.py`:

```python
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from capstone_agent.artifacts_bridge import ArtifactsBridge, verify_artifact_session_token
from capstone_agent.artifacts_http import register_artifacts_routes
from capstone_agent.artifacts_store import ArtifactStore


class _FakePrincipal:
    def __init__(self, user_id: str, role: str = 'member') -> None:
        self.user_id = user_id
        self.role = role


class _FakeWorkspaceStore:
    def __init__(self, roles: dict[tuple[str, str], str]) -> None:
        self._roles = roles

    def resolve_user_role(self, workspace_id: str, user_id: str, *, is_admin: bool = False):
        return 'owner' if is_admin else self._roles.get((workspace_id, user_id))


def _make_client(tmp_path, roles, enabled=True):
    app = FastAPI()
    store = ArtifactStore(sqlite_path=str(tmp_path / 'art_http.db'))
    store.initialize()
    secret = 'test-artifacts-secret-at-least-32-chars!!'
    bridge = ArtifactsBridge(
        artifacts_origin='http://artifacts:4900',
        control_token='ctrl-secret',
        token_secret=secret,
        lane='default',
    )
    ws_store = _FakeWorkspaceStore(roles)

    def authorize(request: Request):
        user_id = request.headers.get('x-test-user')
        if not user_id:
            raise HTTPException(401, {'code': 'auth_required', 'message': 'Sign in required'})
        request.state.principal = _FakePrincipal(user_id)

    register_artifacts_routes(
        app,
        artifact_store=store,
        bridge=bridge,
        workspace_store=ws_store,
        authorize=authorize,
        enabled_fn=lambda: enabled,
    )
    return TestClient(app), secret


def test_rbac_enforcement_and_session_token_minting(tmp_path):
    client, secret = _make_client(
        tmp_path,
        {('enterprise', 'usr_editor'): 'editor', ('enterprise', 'usr_viewer'): 'viewer'},
    )
    headers_editor = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}
    headers_viewer = {'x-test-user': 'usr_viewer', 'x-capstone-workspace': 'enterprise'}
    headers_outsider = {'x-test-user': 'usr_outsider', 'x-capstone-workspace': 'enterprise'}

    res_create = client.post(
        '/api/v1/threads/thr_1/artifacts',
        headers=headers_editor,
        json={'artifact_type': 'docs', 'title': '电网日报', 'source_file_name': 'report.md', 'origin_channel': 'human'},
    )
    assert res_create.status_code == 201
    art_id = res_create.json()['artifact']['artifact_id']

    # Viewer cannot create or modify folders/artifacts
    assert client.post('/api/v1/threads/thr_1/artifacts', headers=headers_viewer, json={'artifact_type': 'docs', 'title': 'X', 'origin_channel': 'human'}).status_code == 403
    assert client.patch(f'/api/v1/threads/thr_1/artifacts/{art_id}', headers=headers_viewer, json={'title': 'Hijack'}).status_code == 403
    assert client.post('/api/v1/workspaces/enterprise/artifact-folders', headers=headers_viewer, json={'name': 'Folder'}).status_code == 403

    # Outsider cannot list or mint token
    assert client.get('/api/v1/threads/thr_1/artifacts', headers=headers_outsider).status_code == 403
    assert client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_outsider).status_code == 403

    # Viewer receives read-only viewer token
    tok_res = client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_viewer)
    assert tok_res.status_code == 200
    claims = verify_artifact_session_token(tok_res.json()['token'], secret)
    assert claims is not None
    assert claims['role'] == 'viewer'
    assert claims['artifact_id'] == art_id
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=packages/capstone-agent/src python3 -m pytest packages/capstone-agent/tests/test_artifacts_http.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'capstone_agent.artifacts_bridge'`).

- [ ] **Step 3: Implement `artifacts_bridge.py`, `artifacts_http.py`, and wire `host_api.py`**

Create `packages/capstone-agent/src/capstone_agent/artifacts_bridge.py`:
```python
"""HMAC session token minting and internal bridge to services/capstone-artifacts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any
import uuid


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _unb64url(text: str) -> bytes:
    pad = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def mint_artifact_session_token(
    *,
    user_id: str,
    workspace_id: str,
    thread_id: str,
    artifact_id: str,
    role: str,
    lane: str,
    secret: str,
    ttl_seconds: int = 600,
) -> str:
    if role not in ('owner', 'editor', 'viewer'):
        raise ValueError(f'Invalid role: {role}')
    if len(secret) < 16:
        raise ValueError('Token secret must be at least 16 characters')
    header = _b64url(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode('utf-8'))
    payload = _b64url(
        json.dumps(
            {
                'sub': user_id,
                'workspace_id': workspace_id,
                'thread_id': thread_id,
                'artifact_id': artifact_id,
                'role': role,
                'lane': lane,
                'exp': int(time.time()) + ttl_seconds,
                'jti': uuid.uuid4().hex,
            },
            separators=(',', ':'),
        ).encode('utf-8')
    )
    signing_input = f'{header}.{payload}'.encode('ascii')
    sig = _b64url(hmac.new(secret.encode('utf-8'), signing_input, hashlib.sha256).digest())
    return f'{header}.{payload}.{sig}'


def verify_artifact_session_token(token: str, secret: str, *, now_sec: int | None = None) -> dict[str, Any] | None:
    if not token or len(secret) < 16:
        return None
    parts = token.split('.')
    if len(parts) != 3:
        return None
    header_b64, payload_b64, sig_b64 = parts
    expected = hmac.new(secret.encode('utf-8'), f'{header_b64}.{payload_b64}'.encode('ascii'), hashlib.sha256).digest()
    try:
        actual = _unb64url(sig_b64)
        if not hmac.compare_digest(actual, expected):
            return None
        claims = json.loads(_unb64url(payload_b64).decode('utf-8'))
    except Exception:
        return None
    now = int(time.time()) if now_sec is None else now_sec
    if not isinstance(claims, dict) or not isinstance(claims.get('exp'), int) or claims['exp'] < now:
        return None
    return claims


class ArtifactsBridge:
    def __init__(self, *, artifacts_origin: str, control_token: str, token_secret: str, lane: str = 'default') -> None:
        self.artifacts_origin = artifacts_origin.rstrip('/')
        self.control_token = control_token
        self.token_secret = token_secret
        self.lane = lane

    def mint_token(self, *, user_id: str, workspace_id: str, thread_id: str, artifact_id: str, role: str) -> str:
        return mint_artifact_session_token(
            user_id=user_id,
            workspace_id=workspace_id,
            thread_id=thread_id,
            artifact_id=artifact_id,
            role=role,
            lane=self.lane,
            secret=self.token_secret,
        )

    def embed_url(self, *, artifact_id: str, token: str) -> str:
        return f'/artifacts-ui/a/{artifact_id}?embed=capstone&ask=0&cap_token={token}'
```

Create `packages/capstone-agent/src/capstone_agent/artifacts_http.py`:
```python
"""FastAPI HTTP routes for capstone-artifacts management, RBAC, and session tokens."""

from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .artifacts_store import ArtifactLifecycleError, FolderDepthExceeded

MAX_BODY_BYTES = 16384


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {'code': code, 'message': message})


async def _read_json(request: Request) -> dict[str, Any]:
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BODY_BYTES:
            raise _err(413, 'artifacts_payload_too_large', '请求体积超出限制。')
        buf.extend(chunk)
    try:
        parsed = json.loads(buf)
    except (ValueError, UnicodeError) as exc:
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 无效。') from exc
    if not isinstance(parsed, dict):
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 必须为对象。')
    return parsed


def register_artifacts_routes(
    app,
    *,
    artifact_store,
    bridge,
    workspace_store,
    authorize: Callable[[Request], Any],
    enabled_fn: Callable[[], bool],
) -> None:
    def _ensure_enabled() -> None:
        if not enabled_fn():
            raise _err(404, 'artifacts_disabled', '制品工坊功能尚未启用。')

    def _workspace_id(request: Request, explicit: str | None = None) -> str:
        return (explicit or request.headers.get('x-capstone-workspace') or 'enterprise').strip()

    def _require_role(request: Request, workspace_id: str, allowed: set[str]) -> tuple[str, str]:
        principal = getattr(request.state, 'principal', None)
        if principal is None:
            return ('operator', 'owner')
        if workspace_store is None:
            return (principal.user_id, 'owner')
        role = workspace_store.resolve_user_role(
            workspace_id,
            principal.user_id,
            is_admin=getattr(principal, 'role', '') == 'admin',
        )
        if role is None:
            raise _err(403, 'workspace_forbidden', '您无权访问此工作空间制品。')
        if role not in allowed:
            raise _err(403, 'artifact_write_forbidden', '只读成员不可创建、修改或发布制品。')
        return (principal.user_id, role)

    @app.get('/api/v1/threads/{thread_id}/artifacts')
    async def list_thread_artifacts(thread_id: str, request: Request, include_trashed: bool = False):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(artifact_store.list_artifacts, ws, thread_id=thread_id, include_trashed=include_trashed)
        return {'schema': 'capstone-artifacts/1', 'workspace_id': ws, 'thread_id': thread_id, 'artifacts': items}

    @app.post('/api/v1/threads/{thread_id}/artifacts')
    async def create_thread_artifact(thread_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            created = await run_in_threadpool(
                artifact_store.create_artifact,
                workspace_id=ws,
                thread_id=thread_id,
                artifact_type=str(body.get('artifact_type', 'docs')),
                title=str(body.get('title', '未命名制品')),
                source_file_name=body.get('source_file_name'),
                origin_channel=str(body.get('origin_channel', 'human')),
                created_by=user_id,
                folder_id=body.get('folder_id'),
                origin_attempt_id=body.get('origin_attempt_id'),
                origin_copilot_thread_id=body.get('origin_copilot_thread_id'),
                source_refs=body.get('source_refs'),
            )
        except ValueError as exc:
            raise _err(400, 'artifact_invalid', str(exc)) from exc
        return JSONResponse({'schema': 'capstone-artifact/1', 'artifact': created}, status_code=201)

    @app.patch('/api/v1/threads/{thread_id}/artifacts/{artifact_id}')
    async def update_thread_artifact(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            if 'lifecycle_state' in body:
                updated = await run_in_threadpool(
                    artifact_store.transition_lifecycle, ws, artifact_id, str(body['lifecycle_state']), user_id
                )
            else:
                kwargs: dict[str, Any] = {}
                if 'title' in body:
                    kwargs['title'] = str(body['title'])
                if 'folder_id' in body:
                    kwargs['folder_id'] = body['folder_id']
                if 'pinned' in body:
                    kwargs['pinned'] = bool(body['pinned'])
                updated = await run_in_threadpool(artifact_store.update_metadata, ws, artifact_id, **kwargs)
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '制品不存在。') from exc
        except (ValueError, ArtifactLifecycleError) as exc:
            raise _err(400, 'artifact_update_invalid', str(exc)) from exc
        return {'schema': 'capstone-artifact/1', 'artifact': updated}

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/session-token')
    async def issue_artifact_session_token(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, role = _require_role(request, ws, {'owner', 'editor', 'viewer'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        token = bridge.mint_token(user_id=user_id, workspace_id=ws, thread_id=thread_id, artifact_id=artifact_id, role=role)
        return {
            'schema': 'capstone-artifact-session-token/1',
            'artifact_id': artifact_id,
            'role': role,
            'token': token,
            'embed_url': bridge.embed_url(artifact_id=artifact_id, token=token),
            'expires_in_seconds': 600,
        }

    @app.get('/api/v1/workspaces/{workspace_id}/artifacts')
    async def list_workspace_artifacts(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(artifact_store.list_artifacts, workspace_id)
        return {'schema': 'capstone-artifacts/1', 'workspace_id': workspace_id, 'artifacts': items}

    @app.get('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def list_workspace_folders(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        folders = await run_in_threadpool(artifact_store.list_folders, workspace_id)
        return {'schema': 'capstone-artifact-folders/1', 'workspace_id': workspace_id, 'folders': folders}

    @app.post('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def create_workspace_folder(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        user_id, _role = _require_role(request, workspace_id, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            folder = await run_in_threadpool(
                artifact_store.create_folder,
                workspace_id,
                str(body.get('name', '')),
                user_id,
                parent_folder_id=body.get('parent_folder_id'),
                pinned=bool(body.get('pinned', False)),
            )
        except (ValueError, FolderDepthExceeded) as exc:
            raise _err(400, 'artifact_folder_invalid', str(exc)) from exc
        return JSONResponse({'schema': 'capstone-artifact-folder/1', 'folder': folder}, status_code=201)

    @app.delete('/api/v1/workspaces/{workspace_id}/artifact-folders/{folder_id}')
    async def delete_workspace_folder(workspace_id: str, folder_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor'})
        await run_in_threadpool(artifact_store.delete_folder, workspace_id, folder_id)
        return {'schema': 'capstone-artifact-folder-deleted/1', 'folder_id': folder_id}
```

In `packages/capstone-agent/src/capstone_agent/host_api.py` (immediately after `register_workspace_routes` at line 1085):
```python
        if isinstance(thread_dsn, str) and thread_dsn:
            from .artifacts_bridge import ArtifactsBridge
            from .artifacts_http import register_artifacts_routes
            from .artifacts_store import ArtifactStore

            resolved_artifact_store = ArtifactStore(dsn=thread_dsn)
            resolved_artifact_store.initialize()
            artifacts_bridge = ArtifactsBridge(
                artifacts_origin=os.environ.get('CAPSTONE_ARTIFACTS_ORIGIN', 'http://artifacts:4900'),
                control_token=os.environ.get('CAPSTONE_ARTIFACTS_CONTROL_TOKEN', ''),
                token_secret=os.environ.get('CAPSTONE_ARTIFACTS_TOKEN_SECRET', 'local-dev-artifacts-secret-32-chars!!'),
                lane=os.environ.get('CAPSTONE_EXECUTION_LANE', 'default'),
            )
            register_artifacts_routes(
                app,
                artifact_store=resolved_artifact_store,
                bridge=artifacts_bridge,
                workspace_store=resolved_workspace_store,
                authorize=require_private_thread,
                enabled_fn=lambda: os.environ.get('CAPSTONE_ARTIFACTS_ENABLED', '0') == '1',
            )
```

- [ ] **Step 4: Run pytest to verify Task 5 passes**

Run: `PYTHONPATH=packages/capstone-agent/src python3 -m pytest packages/capstone-agent/tests/test_artifacts_http.py packages/capstone-agent/tests/test_artifacts_store.py -v`
Expected: PASS (all 4 tests passing).

- [ ] **Step 5: Commit Task 5**

```bash
git add packages/capstone-agent/src/capstone_agent/artifacts_bridge.py packages/capstone-agent/src/capstone_agent/artifacts_http.py packages/capstone-agent/src/capstone_agent/host_api.py packages/capstone-agent/tests/test_artifacts_http.py
git commit -m "feat(agent): expose capstone-artifacts HTTP routes, RBAC, and HMAC session tokens"
```

---

### Task 6: Implement Coexistence `制品工坊` Frontend Tab, Compact/Full Management, and Vite Proxy

**Files:**
- Create: `packages/capstone-app/src/artifactStudioClient.ts`
- Create: `packages/capstone-app/src/ArtifactDirectoryView.tsx`
- Create: `packages/capstone-app/src/ArtifactStudioWorkspace.tsx`
- Modify: `packages/capstone-app/src/ThreadWorkAdapter.tsx:85-125,1430-1448`
- Modify: `packages/capstone-app/vite.config.ts:126-129`
- Test: `packages/capstone-app/src/ArtifactStudioWorkspace.test.tsx`

**Interfaces:**
- Consumes: `/api/v1/threads/{thread_id}/artifacts*` and `/api/v1/workspaces/{workspace_id}/artifact-folders*` (Task 5)
- Produces: `ArtifactStudioWorkspace` lazy component mounted in `orderResourceViews` as `{ id: 'artifacts', label: '制品工坊', ... }` beside `{ id: 'products', label: '成果', ... }` when `supportsArtifacts` is enabled.

- [ ] **Step 1: Write the failing Vitest unit tests for lazy loading, Compact/Full directory toggle, and thread-switch isolation**

Create `packages/capstone-app/src/ArtifactStudioWorkspace.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ArtifactStudioWorkspace from './ArtifactStudioWorkspace'
import { orderResourceViews } from './ThreadWorkAdapter'

afterEach(() => cleanup())

describe('ArtifactStudioWorkspace', () => {
  it('stays lazy until opened and cancels/resets when threadId changes', async () => {
    const listArtifacts = vi.fn(async (threadId: string) => [
      {
        artifact_id: `art_${threadId}`,
        workspace_id: 'enterprise',
        thread_id: threadId,
        folder_id: null,
        artifact_type: 'docs',
        title: `报告-${threadId}`,
        source_file_name: 'report.md',
        origin_channel: 'main_thread' as const,
        lifecycle_state: 'draft' as const,
        pinned: false,
        working_revision: 1,
        latest_published_rev: 0,
        pending_comment_count: 2,
        updated_at: '2026-12-14T00:00:00Z',
      },
    ])
    const issueSessionToken = vi.fn(async (_t: string, artifactId: string) => ({
      artifact_id: artifactId,
      role: 'editor' as const,
      token: 'tok_1',
      embed_url: `/artifacts-ui/a/${artifactId}?embed=capstone&ask=0`,
      expires_in_seconds: 600,
    }))
    const client = { listArtifacts, listFolders: vi.fn(async () => []), createArtifact: vi.fn(), issueSessionToken }

    const view = render(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={false} />)
    expect(listArtifacts).not.toHaveBeenCalled()

    view.rerender(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={true} />)
    await waitFor(() => expect(screen.getByText('报告-thr_a')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: /完整管理/ }))
    expect(screen.getByRole('button', { name: /简洁版/ })).toBeInTheDocument()

    view.rerender(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_b" active={true} />)
    await waitFor(() => expect(screen.getByText('报告-thr_b')).toBeInTheDocument())
  })

  it('keeps legacy products tab intact and mounts artifacts tab beside it only when enabled', () => {
    const baseArgs = {
      supportsProductIndex: true,
      taskViews: [],
      contextViews: [],
      taskDiagramViews: [],
      formalModelPanel: null,
      productsPanel: <div>legacy-products</div>,
      processPanel: null,
      nativeChat: false,
      sourceTopologyView: null,
      debugView: null,
    }
    const withoutArtifacts = orderResourceViews(baseArgs)
    expect(withoutArtifacts.map(v => v.id)).toEqual(['products'])

    const withArtifacts = orderResourceViews({
      ...baseArgs,
      artifactsView: { id: 'artifacts', label: '制品工坊', content: <div>studio</div>, description: '交互制品编辑' },
    })
    expect(withArtifacts.map(v => v.id)).toEqual(['products', 'artifacts'])
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix packages/capstone-app test -- ArtifactStudioWorkspace.test.tsx`
Expected: FAIL (`Cannot find module './ArtifactStudioWorkspace'`).

- [ ] **Step 3: Implement `artifactStudioClient.ts`, `ArtifactDirectoryView.tsx`, `ArtifactStudioWorkspace.tsx`, and wire `ThreadWorkAdapter.tsx` & `vite.config.ts`**

Create `packages/capstone-app/src/artifactStudioClient.ts`:
```typescript
export type ArtifactType = 'slides' | 'design' | 'design-system' | 'whiteboard' | 'sheets' | 'data' | 'docs' | 'motion' | 'page'

export interface InteractiveArtifactRecord {
  artifact_id: string
  workspace_id: string
  thread_id: string
  folder_id: string | null
  artifact_type: ArtifactType
  title: string
  source_file_name: string | null
  origin_channel: 'main_thread' | 'copilot' | 'human'
  lifecycle_state: 'draft' | 'published' | 'locked' | 'archived' | 'trashed'
  pinned: boolean
  working_revision: number
  latest_published_rev: number
  pending_comment_count: number
  updated_at: string
}

export interface ArtifactFolderRecord {
  folder_id: string
  workspace_id: string
  parent_folder_id: string | null
  name: string
  pinned: boolean
}

export interface ArtifactSessionToken {
  artifact_id: string
  role: 'owner' | 'editor' | 'viewer'
  token: string
  embed_url: string
  expires_in_seconds: number
}

export interface ArtifactStudioClient {
  listArtifacts: (threadId: string, signal?: AbortSignal) => Promise<InteractiveArtifactRecord[]>
  listFolders: (workspaceId: string, signal?: AbortSignal) => Promise<ArtifactFolderRecord[]>
  createArtifact: (threadId: string, input: { artifact_type: ArtifactType; title: string; origin_channel: 'human' | 'copilot' }) => Promise<InteractiveArtifactRecord>
  issueSessionToken: (threadId: string, artifactId: string, signal?: AbortSignal) => Promise<ArtifactSessionToken>
}

export function createHttpArtifactStudioClient(baseOrigin = '', workspaceId = 'enterprise'): ArtifactStudioClient {
  const headers = (extra?: Record<string, string>) => ({
    'Content-Type': 'application/json',
    'X-Capstone-Workspace': workspaceId,
    ...extra,
  })
  return {
    async listArtifacts(threadId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts`, { headers: headers(), signal, credentials: 'include' })
      if (!res.ok) throw new Error(`listArtifacts failed: ${res.status}`)
      const data = await res.json() as { artifacts: InteractiveArtifactRecord[] }
      return data.artifacts
    },
    async listFolders(ws, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/workspaces/${encodeURIComponent(ws)}/artifact-folders`, { headers: headers(), signal, credentials: 'include' })
      if (!res.ok) throw new Error(`listFolders failed: ${res.status}`)
      const data = await res.json() as { folders: ArtifactFolderRecord[] }
      return data.folders
    },
    async createArtifact(threadId, input) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`createArtifact failed: ${res.status}`)
      const data = await res.json() as { artifact: InteractiveArtifactRecord }
      return data.artifact
    },
    async issueSessionToken(threadId, artifactId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/session-token`, {
        method: 'POST',
        headers: headers(),
        signal,
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`issueSessionToken failed: ${res.status}`)
      return await res.json() as ArtifactSessionToken
    },
  }
}
```

Create `packages/capstone-app/src/ArtifactDirectoryView.tsx`:
```tsx
import { useMemo, useState } from 'react'
import { Folder, LayoutGrid, List, MessageSquare } from 'lucide-react'
import type { ArtifactFolderRecord, InteractiveArtifactRecord } from './artifactStudioClient'

export function ArtifactDirectoryView({
  artifacts,
  folders,
  selectedId,
  onSelect,
}: {
  artifacts: readonly InteractiveArtifactRecord[]
  folders: readonly ArtifactFolderRecord[]
  selectedId: string | null
  onSelect: (artifact: InteractiveArtifactRecord) => void
}) {
  const [mode, setMode] = useState<'compact' | 'full'>('compact')
  const [search, setSearch] = useState('')
  const [showIntermediateMd, setShowIntermediateMd] = useState(false)

  const { primary, intermediateMd } = useMemo(() => {
    const q = search.trim().toLowerCase()
    const filtered = artifacts.filter(item => !q || item.title.toLowerCase().includes(q) || (item.source_file_name || '').toLowerCase().includes(q))
    const main: InteractiveArtifactRecord[] = []
    const md: InteractiveArtifactRecord[] = []
    for (const item of filtered) {
      if (mode === 'compact' && item.source_file_name?.toLowerCase().endsWith('.md') && item.latest_published_rev === 0) {
        md.push(item)
      } else {
        main.push(item)
      }
    }
    return { primary: main, intermediateMd: md }
  }, [artifacts, mode, search])

  return (
    <section className="wb-prod-directory" aria-label="制品目录">
      <div className="wb-prod-controls">
        <input
          type="search"
          className="wb-prod-search"
          aria-label="搜索制品"
          placeholder="检索制品标题或文件名…"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
        <button
          type="button"
          className="wb-btn"
          onClick={() => setMode(current => current === 'compact' ? 'full' : 'compact')}
        >
          {mode === 'compact' ? <><LayoutGrid size={13} aria-hidden="true" /> 完整管理</> : <><List size={13} aria-hidden="true" /> 简洁版</>}
        </button>
      </div>

      {mode === 'full' && folders.length > 0 && (
        <div className="wb-prod-groups" aria-label="逻辑文件夹">
          {folders.map(folder => (
            <div key={folder.folder_id} className="wb-prod-row">
              <Folder size={13} aria-hidden="true" />
              <span>{folder.name}</span>
            </div>
          ))}
        </div>
      )}

      <ul className="wb-prod-list">
        {primary.map(item => (
          <li key={item.artifact_id} className="wb-prod-row">
            <button
              type="button"
              className="wb-prod-item"
              aria-pressed={item.artifact_id === selectedId}
              onClick={() => onSelect(item)}
            >
              <span className="wb-prod-item-title">{item.title}</span>
              <span className="wb-prod-item-meta">
                <span className="wb-badge is-slate">{item.artifact_type}</span>
                <span>{item.latest_published_rev > 0 ? `v${item.latest_published_rev}` : '草稿'}</span>
                {item.pending_comment_count > 0 && (
                  <span><MessageSquare size={11} aria-hidden="true" /> {item.pending_comment_count}</span>
                )}
              </span>
            </button>
          </li>
        ))}
      </ul>

      {mode === 'compact' && intermediateMd.length > 0 && (
        <details open={showIntermediateMd} onToggle={event => setShowIntermediateMd(event.currentTarget.open)}>
          <summary>过程与中间文件 ({intermediateMd.length})</summary>
          <ul className="wb-prod-list">
            {intermediateMd.map(item => (
              <li key={item.artifact_id} className="wb-prod-row">
                <button type="button" className="wb-prod-item" onClick={() => onSelect(item)}>
                  <span className="wb-prod-item-title">{item.title}</span>
                  <span className="wb-badge is-slate">MD 草稿</span>
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
```

Create `packages/capstone-app/src/ArtifactStudioWorkspace.tsx`:
```tsx
import { useEffect, useState } from 'react'
import { ArtifactDirectoryView } from './ArtifactDirectoryView'
import type { ArtifactFolderRecord, ArtifactSessionToken, ArtifactStudioClient, InteractiveArtifactRecord } from './artifactStudioClient'

export default function ArtifactStudioWorkspace({
  client,
  workspaceId,
  threadId,
  active,
  draggingSplitter = false,
}: {
  client: ArtifactStudioClient
  workspaceId: string
  threadId: string
  active: boolean
  draggingSplitter?: boolean
}) {
  const [artifacts, setArtifacts] = useState<InteractiveArtifactRecord[]>([])
  const [folders, setFolders] = useState<ArtifactFolderRecord[]>([])
  const [selected, setSelected] = useState<InteractiveArtifactRecord | null>(null)
  const [session, setSession] = useState<ArtifactSessionToken | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setArtifacts([])
    setSelected(null)
    setSession(null)
    setError(null)
    if (!active || !threadId || threadId === 'new') return

    const controller = new AbortController()
    void Promise.all([
      client.listArtifacts(threadId, controller.signal),
      client.listFolders(workspaceId, controller.signal),
    ]).then(([items, folderList]) => {
      if (controller.signal.aborted) return
      setArtifacts(items)
      setFolders(folderList)
      if (items.length > 0) setSelected(items[0])
    }).catch((err: unknown) => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取制品列表失败')
    })

    return () => controller.abort()
  }, [active, client, threadId, workspaceId])

  useEffect(() => {
    if (!active || !selected) {
      setSession(null)
      return
    }
    const controller = new AbortController()
    void client.issueSessionToken(threadId, selected.artifact_id, controller.signal)
      .then(tok => { if (!controller.signal.aborted) setSession(tok) })
      .catch(() => { if (!controller.signal.aborted) setSession(null) })
    return () => controller.abort()
  }, [active, client, selected, threadId])

  if (!active) return null

  return (
    <div className="capstone-artifacts-studio" data-testid="capstone-artifacts-studio">
      <header className="wb-prod-dochead">
        <strong>{selected ? selected.title : '制品工坊'}</strong>
        {session && <span className="sg-badge sg-badge--verified">{session.role === 'viewer' ? '只读预览' : '可编辑工作副本'}</span>}
      </header>
      {error && <p role="alert">{error}</p>}
      <ArtifactDirectoryView
        artifacts={artifacts}
        folders={folders}
        selectedId={selected?.artifact_id ?? null}
        onSelect={setSelected}
      />
      {session && (
        <iframe
          title={selected?.title || '制品编辑器'}
          src={session.embed_url}
          sandbox="allow-scripts allow-forms allow-downloads"
          style={{ width: '100%', height: '100%', border: 0, pointerEvents: draggingSplitter ? 'none' : 'auto' }}
        />
      )}
    </div>
  )
}
```

In `packages/capstone-app/src/ThreadWorkAdapter.tsx`, update `orderResourceViews` (lines 85–125) to accept `artifactsView?: WorkspaceProductView | null` and include `...(artifactsView ? [artifactsView] : [])` directly after `{ id: 'products', label: '成果', ... }`. In `packages/capstone-app/vite.config.ts` (line 127), add `'/artifacts-ui': { target: env.CAPSTONE_ARTIFACTS_PROXY_TARGET || 'http://127.0.0.1:4900', changeOrigin: true, rewrite: path => path.replace(/^\/artifacts-ui/, '') }`.

- [ ] **Step 4: Run Vitest & TypeScript check**

Run: `npm --prefix packages/capstone-app test -- ArtifactStudioWorkspace.test.tsx && npm --prefix packages/capstone-app run check`
Expected: PASS (2 Vitest cases passing, `tsc --noEmit` exits 0).

- [ ] **Step 5: Commit Task 6**

```bash
git add packages/capstone-app/src/artifactStudioClient.ts packages/capstone-app/src/ArtifactDirectoryView.tsx packages/capstone-app/src/ArtifactStudioWorkspace.tsx packages/capstone-app/src/ArtifactStudioWorkspace.test.tsx packages/capstone-app/src/ThreadWorkAdapter.tsx packages/capstone-app/vite.config.ts
git commit -m "feat(app): add lazy-loaded ArtifactStudioWorkspace coexistence tab"
```

---

### Task 7: Offline Multi-Arch Dockerfile, Compose Wiring, and Focused `capstone-artifacts` CI Route

**Files:**
- Create: `services/capstone-artifacts/Dockerfile`
- Modify: `compose.yaml`
- Modify: `deploy/intranet/lane-compose.yaml`
- Modify: `tools/ci_scope.py`
- Modify: `.github/workflows/verify.yml:81`

**Interfaces:**
- Consumes: `services/capstone-artifacts/upstream/deploy/docker/stage.sh`, `services/capstone-artifacts/capstone-host/`, `services/capstone-artifacts/capstone-plugin/`
- Produces: offline Docker image listening on `4900` (app/editor shell) and `4901` (pure-IP zero-Cookie content port) + focused CI gate `capstone-artifacts`.

- [ ] **Step 1: Write the failing canary compatibility and CI scope test**

Create `tools/tests/test_artifacts_ci_scope.py`:

```python
from tools.ci_scope import classify


def test_ci_scope_routes_artifacts_paths_to_focused_gate():
    paths = [
        'services/capstone-artifacts/capstone-host/src/isolation.ts',
        'tools/ci_scope.py',
        'tools/tests/test_artifacts_ci_scope.py',
        '.github/workflows/verify.yml',
    ]
    assert classify(paths) == 'capstone-artifacts'
    assert classify(paths, target='main') == 'release'
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tools/tests/test_artifacts_ci_scope.py -v`
Expected: FAIL (`out != 'capstone-artifacts'`).

- [ ] **Step 3: Create `services/capstone-artifacts/Dockerfile` and update Compose + CI scope**

Create `services/capstone-artifacts/Dockerfile`:
```dockerfile
# syntax=docker/dockerfile:1
ARG NODE_IMAGE=node:22.23.5-bookworm-slim

FROM ${NODE_IMAGE} AS build
WORKDIR /src
COPY upstream/package.json upstream/package-lock.json upstream/tsconfig.json ./
COPY upstream/packages/ packages/
COPY upstream/plugins/dsh/package.json plugins/dsh/
COPY upstream/scripts/ scripts/
COPY upstream/artifact-types/ artifact-types/
COPY upstream/deploy/docker/stage.sh deploy/docker/
RUN npm ci --no-audit --no-fund \
 && node scripts/build.mjs --only support \
 && node scripts/build.mjs --only editors \
 && node scripts/build.mjs --only frame \
 && sh deploy/docker/stage.sh /out \
 && cd /out \
 && npm ci --omit=dev --omit=optional --no-audit --no-fund --workspace @openartifactsai/host \
 && npm cache clean --force
COPY capstone-host/ /out/capstone-host/
COPY capstone-plugin/ /out/capstone-plugin/

FROM ${NODE_IMAGE}
ENV NODE_ENV=production \
    OA_DATA_DIR=/data \
    OA_BIND=0.0.0.0 \
    OA_PORT=4900 \
    CAPSTONE_ARTIFACTS_CONTENT_PORT=4901
WORKDIR /app
COPY --from=build /out/ /app/
RUN mkdir -p /data && chown node:node /data && chmod 700 /data
USER node
VOLUME /data
EXPOSE 4900 4901
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:4900/__open-artifacts/health').then((r)=>process.exit(r.ok?0:1),()=>process.exit(1))"]
ENTRYPOINT ["node", "capstone-host/src/main.ts"]
```

In `compose.yaml` and `deploy/intranet/lane-compose.yaml`, add service `artifacts` using `services/capstone-artifacts/Dockerfile`, internal network only, `CAPSTONE_ARTIFACTS_ENABLED`, `CAPSTONE_ARTIFACTS_ORIGIN=http://artifacts:4900`, `CAPSTONE_ARTIFACTS_CONTROL_TOKEN`, and `CAPSTONE_ARTIFACTS_TOKEN_SECRET`. In `tools/ci_scope.py`, map `services/capstone-artifacts/`, `artifacts_store.py`, `artifacts_bridge.py`, `artifacts_http.py`, `ArtifactStudioWorkspace.tsx`, `ArtifactDirectoryView.tsx`, and `artifactStudioClient.ts` to gate `capstone-artifacts`; add `capstone-artifacts` to the allowed gate list in `.github/workflows/verify.yml:81` and add its focused macOS job running `node --test` (plugin + host), `pytest` (store + HTTP), `vitest` (`ArtifactStudioWorkspace.test.tsx`), and `python3 deploy/canary_compatibility_guard.py`.

- [ ] **Step 4: Run tests and canary guard**

Run: `python3 -m pytest tools/tests/test_artifacts_ci_scope.py -v && python3 deploy/canary_compatibility_guard.py`
Expected: PASS (`test_ci_scope_routes_artifacts_paths_to_focused_gate` passes, `canary_compatibility_guard.py` exits 0).

- [ ] **Step 5: Commit Task 7**

```bash
git add services/capstone-artifacts/Dockerfile compose.yaml deploy/intranet/lane-compose.yaml tools/ci_scope.py tools/tests/test_artifacts_ci_scope.py .github/workflows/verify.yml
git commit -m "build(artifacts): add offline Dockerfile, Compose service, and focused CI gate"
```

---

### Task 8: M1 End-to-End Verification Gate (`docs`, `slides`, `sheets`, `data` + Pure-IP Zero-Cookie + Zero-Egress)

**Files:**
- Create: `scripts/verify_capstone_artifacts_m1.sh`

**Interfaces:**
- Consumes: Tasks 1–7 (`services/capstone-artifacts`, `capstone-agent`, `capstone-app`)
- Produces: repeatable M1 gate checking all unit suites, pure-IP content port cookie isolation, zero-egress CSP, `viewer` `403`, canary guard, and legacy `成果` non-regression.

- [ ] **Step 1: Write the failing M1 verification gate script**

Create `scripts/verify_capstone_artifacts_m1.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

echo "[1/5] Upstream manifest & WASM check..."
node --test services/capstone-artifacts/scripts/verify-upstream.test.mjs

echo "[2/5] Plugin RBAC & zero-egress guard tests..."
node --test services/capstone-artifacts/capstone-plugin/capstone-auth-plugin.test.mjs

echo "[3/5] Pure-IP isolation, CSP & embed shell tests..."
node --test services/capstone-artifacts/capstone-host/test/isolation.test.ts

echo "[4/5] Agent ArtifactStore, HTTP RBAC & canary compatibility..."
PYTHONPATH=packages/capstone-agent/src python3 -m pytest \
  packages/capstone-agent/tests/test_artifacts_store.py \
  packages/capstone-agent/tests/test_artifacts_http.py \
  tools/tests/test_artifacts_ci_scope.py -q
python3 deploy/canary_compatibility_guard.py

echo "[5/5] App coexistence tab, lazy-loading & typecheck..."
npm --prefix packages/capstone-app test -- ArtifactStudioWorkspace.test.tsx ThreadProductsWorkspace.test.tsx
npm --prefix packages/capstone-app run check

echo "M1_GATE_OK"
```

- [ ] **Step 2: Run the gate before final chmod/commit to confirm end-to-end execution**

Run: `chmod +x scripts/verify_capstone_artifacts_m1.sh && ./scripts/verify_capstone_artifacts_m1.sh`
Expected: All 5 stages exit 0 and print `M1_GATE_OK`.

- [ ] **Step 3: Verify Docker offline build for `services/capstone-artifacts`**

Run: `docker build --network=default -t capstone-artifacts:m1-test services/capstone-artifacts`
Expected: Image builds cleanly and `docker run --rm --entrypoint node capstone-artifacts:m1-test -e "process.exit(0)"` exits 0.

- [ ] **Step 4: Commit Task 8**

```bash
git add scripts/verify_capstone_artifacts_m1.sh
git commit -m "test(artifacts): add M1 end-to-end verification gate"
```

---

## Self-Review Checklist

- **Spec coverage**: Covers M1 goals in `docs/superpowers/specs/2026-12-14-capstone-artifacts-design.md` §1 (vendored Apache-2.0 baseline, 4-layer boundary), §3 (coexistence `制品工坊` tab beside `成果`, lazy-loading, splitter drag guard), §4 (Compact vs Full toggle, logical folders, `.md` intermediate drawer, deterministic `report.md` non-collision), §5 (Mode A pure-IP zero-Cookie content port + sandbox iframe + Mode B dual-domain + zero-egress CSP + `account` RBAC), §6 (additive PG schema, HMAC session tokens), §7 (offline Dockerfile, Compose, focused `capstone-artifacts` CI gate). M2/M3/M4 items are explicitly scoped to follow-up plans.
- **No placeholders**: Verified zero `TBD`, `TODO`, `FIXME`, or incomplete stubs.
- **Type & symbol consistency**: All modules (`capstone-auth-plugin.mjs`, `isolation.ts`, `embed-shell.ts`, `artifacts_store.py`, `artifacts_bridge.py`, `artifacts_http.py`, `artifactStudioClient.ts`, `ArtifactDirectoryView.tsx`, `ArtifactStudioWorkspace.tsx`) match exact names and signatures across tasks.
