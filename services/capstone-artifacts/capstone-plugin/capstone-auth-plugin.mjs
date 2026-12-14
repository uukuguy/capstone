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
  name: 'Capstone Workspace RBAC Auth',
  version: '0.1.0',
  config: {
    tokenSecret: { type: 'secret', required: true },
    expectedLane: { type: 'string', required: false },
  },
  auth: {
    recheck: false,
    async authenticate({ request }, ctx) {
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
  },
  authz: {
    async role({ principal, artifact }, _ctx) {
      if (!principal || principal.kind !== 'user') return null;
      const boundArtifact = parseGroupValue(principal.groups, 'artifact:');
      if (boundArtifact && boundArtifact !== '*' && boundArtifact !== artifact.id) return null;
      const role = parseGroupValue(principal.groups, 'role:');
      return VALID_ROLES.has(role) ? role : null;
    },
  },
  async guard({ action, principal, detail }, _ctx) {
    if (BLOCKED_ACTIONS.has(action)) {
      return { deny: `Intranet zero-egress policy blocks ${action}.` };
    }
    if (action === 'artifact.import') {
      const sourceUrl = typeof detail?.url === 'string' ? detail.url : '';
      if (/^https?:\/\//i.test(sourceUrl)) {
        return { deny: 'External URL import is forbidden in intranet mode.' };
      }
    }
    if (WRITE_ACTIONS.has(action)) {
      const role = principal?.kind === 'user' ? parseGroupValue(principal.groups, 'role:') : null;
      if (role !== 'owner' && role !== 'editor') {
        return { deny: 'Write actions require owner or editor workspace role.' };
      }
    }
    return undefined;
  },
  on: {
    'artifact.created': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.created', actor: event.by?.id, artifactId: event.artifact?.id, type: event.artifact?.type })),
    'artifact.changed': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.changed', actor: event.by?.id, artifactId: event.artifact?.id, type: event.artifact?.type })),
    'artifact.deleted': (event, ctx) => ctx.log(JSON.stringify({ event: 'artifact.deleted', actor: event.by?.id, artifactId: event.artifact?.id })),
  },
};
