import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { mkdtempSync, rmSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { Duplex } from 'node:stream';
import { createServer, request as httpRequest } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { createCapstoneGatewayServer, isAllowedGatewayHost, rewriteEmbedResponseHeaders, stripSessionCookies } from '../src/gateway.ts';
import {
  buildZeroEgressCsp,
  createZeroCookieContentHandler,
  createZeroCookieUpgradeHandler,
  enforceContentCsp,
  parentPageOriginOf,
  resolveIsolationMode,
} from '../src/isolation.ts';
import {
  ALL_ARTIFACT_TYPES,
  CAPSTONE_EMBED_SCHEMA,
  createHostCommand,
  injectCapstoneEmbed,
  parseEmbedMessage,
} from '../src/embed-shell.ts';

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

test('all 9 artifact types are declared and embed bridge enforces origin, schema, and no Ask escalation', () => {
  assert.deepEqual([...ALL_ARTIFACT_TYPES], [
    'slides',
    'design',
    'design-system',
    'whiteboard',
    'sheets',
    'data',
    'docs',
    'motion',
    'page',
  ]);

  const valid = parseEmbedMessage(
    {
      schema: CAPSTONE_EMBED_SCHEMA,
      type: 'artifact:comment-dispatch',
      artifactId: 'art_1',
      anchorLabel: '第3页·母线越限表',
      selectionText: 'Bus 12 voltage 0.91 pu',
      workingRevision: 4,
    },
    'http://127.0.0.1:5174',
    'http://127.0.0.1:5174',
  );
  assert.ok(valid);
  assert.equal(valid.type, 'artifact:comment-dispatch');
  assert.equal(valid.anchorLabel, '第3页·母线越限表');
  assert.equal(valid.workingRevision, 4);

  assert.equal(
    parseEmbedMessage(
      { schema: CAPSTONE_EMBED_SCHEMA, type: 'artifact:saved', artifactId: 'art_1' },
      'https://evil.example',
      'http://127.0.0.1:5174',
    ),
    null,
  );
  assert.equal(
    parseEmbedMessage(
      { schema: CAPSTONE_EMBED_SCHEMA, type: 'artifact:selection', artifactId: 'art_1', action: 'ask' },
      'http://127.0.0.1:5174',
      'http://127.0.0.1:5174',
    ),
    null,
  );
  assert.equal(
    parseEmbedMessage(
      { schema: CAPSTONE_EMBED_SCHEMA, type: 'artifact:selection', artifactId: 'art_1', externalUrl: 'https://x.com' },
      'http://127.0.0.1:5174',
      'http://127.0.0.1:5174',
    ),
    null,
  );

  const cmd = createHostCommand('artifact:locate', { artifactId: 'art_1', anchorLabel: 'section-2' });
  assert.deepEqual(cmd, {
    schema: CAPSTONE_EMBED_SCHEMA,
    type: 'artifact:locate',
    artifactId: 'art_1',
    anchorLabel: 'section-2',
  });
});

test('multi-origin CAPSTONE_APP_ORIGIN splits primary appOrigin and emits space-separated frame-ancestors without commas', () => {
  const iso = resolveIsolationMode({
    CAPSTONE_APP_ORIGIN: 'http://127.0.0.1:5174, http://localhost:5174 , http://192.168.1.5:5174',
  });
  assert.equal(iso.mode, 'pure-ip');
  assert.equal(iso.appOrigin, 'http://127.0.0.1:5174');
  assert.deepEqual(iso.allowedOrigins, [
    'http://127.0.0.1:5174',
    'http://localhost:5174',
    'http://192.168.1.5:5174',
  ]);
  const csp = buildZeroEgressCsp({ appOrigin: iso.appOrigin, allowedOrigins: iso.allowedOrigins });
  assert.match(csp, /frame-ancestors 'self' http:\/\/127\.0\.0\.1:5174 http:\/\/localhost:5174 http:\/\/192\.168\.1\.5:5174/);
  assert.doesNotMatch(csp, /,/);
});

test('gateway host validation accepts allowedOrigins plus loopback proxy host and rejects stray hosts', () => {
  const allowed = ['http://localhost:5174', 'http://127.0.0.1:5174', 'http://192.168.100.161:5174'];
  assert.equal(isAllowedGatewayHost('localhost:5174', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('127.0.0.1:5174', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('192.168.100.161:5174', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('127.0.0.1:4900', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('artifacts:4900', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('artifacts-dev:4900', allowed, 4900), true);
  assert.equal(isAllowedGatewayHost('evil.example:5174', allowed, 4900), false);
  assert.equal(isAllowedGatewayHost(undefined, allowed, 4900), false);
});

test('rewriteEmbedResponseHeaders strips X-Frame-Options, widens frame-ancestors, and strips external img-src https:', () => {
  const headers = rewriteEmbedResponseHeaders(
    {
      'x-frame-options': 'DENY',
      'content-security-policy':
        "default-src 'self'; img-src 'self' data: blob: https: http://art_1.content.localhost:4901; frame-ancestors 'none'; base-uri 'none'",
      'content-type': 'text/html; charset=utf-8',
    },
    { allowedOrigins: ['http://localhost:5174', 'http://127.0.0.1:5174'] },
  );
  assert.equal(headers['x-frame-options'], undefined);
  const csp = String(headers['content-security-policy']);
  assert.match(csp, /frame-ancestors 'self' http:\/\/localhost:5174 http:\/\/127\.0\.0\.1:5174/);
  assert.doesNotMatch(csp, /img-src[^;]*\bhttps:/);
  assert.match(csp, /img-src 'self' data: blob: http:\/\/art_1\.content\.localhost:4901/);
});

test('stripSessionCookies removes oa_session and __Host-oa_session while keeping other cookies', () => {
  assert.equal(stripSessionCookies(undefined), undefined);
  assert.equal(stripSessionCookies('oa_session=abc; __Host-oa_session=def'), undefined);
  assert.equal(
    stripSessionCookies('capstone_theme=warm; oa_session=abc; __Host-oa_session=def; foo=bar'),
    'capstone_theme=warm; foo=bar',
  );
});

test('createCapstoneGatewayServer bumps access generation, strips oa_session on verified cap_token load, and injects embed shell', async () => {
  const secret = 'test-gateway-secret-32-chars-minimum!';
  const tmpRoot = mkdtempSync(join(tmpdir(), 'oa-gw-test-'));
  let bumpCalls = 0;
  let seenUpstreamHost = '';
  let seenUpstreamCookie: string | undefined;

  const upstream = createServer((req, res) => {
    seenUpstreamHost = String(req.headers.host || '');
    seenUpstreamCookie = req.headers.cookie;
    res.writeHead(200, {
      'Content-Type': 'text/html; charset=utf-8',
      'X-Frame-Options': 'DENY',
      'Content-Security-Policy': "default-src 'self'; img-src 'self' data: https:; frame-ancestors 'none'",
    });
    res.end('<!doctype html><html><head></head><body><div id="root"></div></body></html>');
  });
  await new Promise<void>((resolve) => upstream.listen(0, '127.0.0.1', resolve));
  const upstreamAddr = upstream.address();
  assert.ok(upstreamAddr && typeof upstreamAddr === 'object');

  const gateway = createCapstoneGatewayServer({
    host: {
      catalog: {
        getArtifact: async () => ({ id: 'art_1234567890' }),
        createArtifact: async () => ({ id: 'art_1234567890' }),
        bumpAccessGeneration: async () => {
          bumpCalls += 1;
        },
      },
      rooms: {
        rootOf: (id) => join(tmpRoot, id),
      },
    },
    appOrigin: 'http://localhost:5174',
    allowedOrigins: ['http://localhost:5174', 'http://127.0.0.1:5174'],
    internalPort: upstreamAddr.port,
    externalPort: 4900,
    tokenSecret: secret,
    controlToken: 'ctrl_secret',
  });
  await new Promise<void>((resolve) => gateway.listen(0, '127.0.0.1', resolve));
  const gwAddr = gateway.address();
  assert.ok(gwAddr && typeof gwAddr === 'object');

  try {
    const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
    const body = Buffer.from(
      JSON.stringify({
        sub: 'usr_1',
        workspace_id: 'enterprise',
        thread_id: 'thr_1',
        artifact_id: 'art_1234567890',
        role: 'owner',
        lane: 'default',
        exp: Math.floor(Date.now() / 1000) + 300,
        jti: 'jti_test',
      }),
    ).toString('base64url');
    const sig = createHmac('sha256', secret).update(`${header}.${body}`).digest('base64url');
    const token = `${header}.${body}.${sig}`;

    const res = await new Promise<{ status: number; headers: Record<string, string | string[] | undefined>; body: string }>((resolve, reject) => {
      const req = httpRequest(
        {
          hostname: '127.0.0.1',
          port: gwAddr.port,
          method: 'GET',
          path: `/a/art_1234567890?embed=capstone&cap_token=${token}`,
          headers: {
            Host: '127.0.0.1:5174',
            Cookie: 'capstone_theme=warm; oa_session=stale_cookie',
          },
        },
        (incoming) => {
          const chunks: Buffer[] = [];
          incoming.on('data', (chunk: Buffer) => chunks.push(chunk));
          incoming.on('end', () => {
            resolve({
              status: incoming.statusCode || 0,
              headers: incoming.headers,
              body: Buffer.concat(chunks).toString('utf8'),
            });
          });
        },
      );
      req.on('error', reject);
      req.end();
    });
    assert.equal(res.status, 200);
    assert.equal(res.headers['x-frame-options'], undefined);
    assert.match(String(res.headers['content-security-policy'] || ''), /frame-ancestors 'self' http:\/\/localhost:5174 http:\/\/127\.0\.0\.1:5174/);
    assert.match(res.body, /data-capstone-embed="true"/);
    assert.equal(bumpCalls, 1);
    assert.equal(seenUpstreamHost, 'localhost:5174');
    assert.equal(seenUpstreamCookie, 'capstone_theme=warm');
  } finally {
    await new Promise<void>((resolve) => gateway.close(() => resolve()));
    await new Promise<void>((resolve) => upstream.close(() => resolve()));
    rmSync(tmpRoot, { recursive: true, force: true });
  }
});

test('createZeroCookieContentHandler rewrites rooms writeHead single-origin CSP to multi-origin frame-ancestors and preserves zero Set-Cookie', () => {
  const headers: Record<string, string> = {};
  const fakeReq = {
    headers: { host: 'art-1.content.localhost:4901', origin: 'http://127.0.0.1:5174', cookie: 'secret=1' },
    url: '/design/v1.tok/',
  } as unknown as IncomingMessage;
  const fakeRes = Object.assign(new EventEmitter(), {
    getHeader(name: string) {
      return headers[name.toLowerCase()];
    },
    setHeader(name: string, value: string) {
      headers[name.toLowerCase()] = String(value);
      return this;
    },
    appendHeader(name: string, value: string) {
      headers[name.toLowerCase()] = String(value);
      return this;
    },
    removeHeader(name: string) {
      delete headers[name.toLowerCase()];
    },
    writeHead(_status: number, extra?: Record<string, string>) {
      if (extra) for (const [k, v] of Object.entries(extra)) headers[k.toLowerCase()] = String(v);
      return this;
    },
  }) as unknown as ServerResponse;

  const handler = createZeroCookieContentHandler(
    {
      handle(_req, res) {
        res.writeHead(200, {
          'Content-Type': 'text/html; charset=utf-8',
          'Content-Security-Policy': "frame-ancestors 'self' http://localhost:5174; object-src 'none'",
          'Access-Control-Allow-Origin': 'http://localhost:5174',
          'Set-Cookie': 'oa_session=leak',
        });
      },
    },
    {
      appOrigin: 'http://localhost:5174',
      allowedOrigins: ['http://localhost:5174', 'http://127.0.0.1:5174', 'http://192.168.100.161:5174'],
    },
  );
  handler(fakeReq, fakeRes);
  assert.equal(headers['set-cookie'], undefined);
  assert.equal(headers['access-control-allow-origin'], 'http://127.0.0.1:5174');
  assert.match(headers['content-security-policy'], /object-src 'none'/);
  assert.match(
    headers['content-security-policy'],
    /frame-ancestors 'self' http:\/\/localhost:5174 http:\/\/127\.0\.0\.1:5174 http:\/\/192\.168\.100\.161:5174/,
  );
});

test('content and upgrade handlers normalize allowlisted secondary Origin for upstream while reflecting CORS and leaving untrusted Origins untouched', () => {
  let seenHandleOrigin: string | undefined;
  const headers: Record<string, string> = {};
  const fakeRes = Object.assign(new EventEmitter(), {
    getHeader(name: string) {
      return headers[name.toLowerCase()];
    },
    setHeader(name: string, value: string) {
      headers[name.toLowerCase()] = String(value);
      return this;
    },
    appendHeader(name: string, value: string) {
      headers[name.toLowerCase()] = String(value);
      return this;
    },
    removeHeader(name: string) {
      delete headers[name.toLowerCase()];
    },
    writeHead(_status: number, extra?: Record<string, string>) {
      if (extra) for (const [k, v] of Object.entries(extra)) headers[k.toLowerCase()] = String(v);
      return this;
    },
  }) as unknown as ServerResponse;

  const opts = {
    appOrigin: 'http://localhost:5174',
    allowedOrigins: ['http://localhost:5174', 'http://127.0.0.1:5174'],
  };
  const contentHandler = createZeroCookieContentHandler(
    {
      handle(req, res) {
        seenHandleOrigin = req.headers.origin;
        res.writeHead(200, { 'Access-Control-Allow-Origin': String(req.headers.origin || '') });
      },
    },
    opts,
  );
  contentHandler({ headers: { origin: 'http://127.0.0.1:5174' }, url: '/design/v1/_api/presence' } as unknown as IncomingMessage, fakeRes);
  assert.equal(seenHandleOrigin, 'http://localhost:5174');
  assert.equal(headers['access-control-allow-origin'], 'http://127.0.0.1:5174');

  let seenUpgradeOrigin: string | undefined;
  let seenUpgradeCookie: string | undefined = 'still-set';
  const upgradeHandler = createZeroCookieUpgradeHandler(
    {
      upgrade(req) {
        seenUpgradeOrigin = req.headers.origin;
        seenUpgradeCookie = req.headers.cookie;
      },
    },
    opts,
  );
  upgradeHandler(
    { headers: { origin: 'http://127.0.0.1:5174', cookie: 'oa_session=secret' } } as unknown as IncomingMessage,
    {} as Duplex,
    Buffer.alloc(0),
  );
  assert.equal(seenUpgradeOrigin, 'http://localhost:5174');
  assert.equal(seenUpgradeCookie, undefined);

  upgradeHandler(
    { headers: { origin: 'https://evil.example', cookie: 'oa_session=secret' } } as unknown as IncomingMessage,
    {} as Duplex,
    Buffer.alloc(0),
  );
  assert.equal(seenUpgradeOrigin, 'https://evil.example');
  assert.equal(seenUpgradeCookie, undefined);
});

test('resolveIsolationMode picks non-localhost origin to enable pure-ip page runtime and enforces merged frame-ancestors', () => {
  const mixed = resolveIsolationMode({
    CAPSTONE_APP_ORIGIN: 'http://localhost:5174,http://127.0.0.1:5174',
  });
  assert.equal(mixed.appOrigin, 'http://127.0.0.1:5174');
  assert.equal(mixed.contentSameSite, false);

  const onlyLocalhost = resolveIsolationMode({
    CAPSTONE_APP_ORIGIN: 'http://localhost:5174',
  });
  assert.equal(onlyLocalhost.appOrigin, 'http://localhost:5174');
  assert.equal(onlyLocalhost.contentSameSite, true);

  const mergedCsp = enforceContentCsp(
    "default-src 'self'; frame-ancestors http://art-1.content.localhost:4901; object-src 'none'",
    "default-src 'none'",
    ['http://127.0.0.1:5174', 'http://localhost:5174'],
  );
  assert.match(mergedCsp, /frame-ancestors 'self' http:\/\/127\.0\.0\.1:5174 http:\/\/localhost:5174 http:\/\/art-1\.content\.localhost:4901/);
});

test('parentPageOriginOf derives immediate page parent origin without wildcards and preserves zero-cookie CSP on nested frames', () => {
  assert.equal(
    parentPageOriginOf('art-abc--7ae5gmdk.content.localhost:4901', 'http://127.0.0.1:5174'),
    'http://art-abc.content.localhost:4901',
  );
  assert.equal(parentPageOriginOf('art-abc.content.localhost:4901', 'http://127.0.0.1:5174'), null);

  const emitted: Record<string, string> = {};
  const handler = createZeroCookieContentHandler(
    {
      handle: (_req, res) => {
        res.writeHead(200, {
          'Content-Type': 'text/html',
          'Set-Cookie': 'oa_session=leak',
          'Content-Security-Policy': "default-src 'self'; frame-ancestors 'none'",
        });
        res.end('<p>nested</p>');
      },
    },
    {
      appOrigin: 'http://127.0.0.1:5174',
      allowedOrigins: ['http://127.0.0.1:5174', 'http://localhost:5174'],
    },
  );
  const req = {
    url: '/_f/74a1e31ccc8c/',
    headers: {
      host: 'art-abc--7ae5gmdk.content.localhost:4901',
      cookie: 'oa_session=secret',
    },
  } as unknown as IncomingMessage;
  const res = Object.assign(new EventEmitter(), {
    getHeader: (name: string) => emitted[name.toLowerCase()],
    setHeader(name: string, val: unknown) {
      emitted[name.toLowerCase()] = Array.isArray(val) ? val.join('; ') : String(val);
      return this;
    },
    appendHeader(name: string, val: unknown) {
      emitted[name.toLowerCase()] = Array.isArray(val) ? val.join('; ') : String(val);
      return this;
    },
    removeHeader(name: string) {
      delete emitted[name.toLowerCase()];
    },
    writeHead(_status: number, headers?: Record<string, unknown>) {
      if (headers) {
        for (const [k, v] of Object.entries(headers)) {
          emitted[k.toLowerCase()] = Array.isArray(v) ? v.join('; ') : String(v);
        }
      }
      return this;
    },
    end() {
      return this;
    },
  }) as unknown as ServerResponse;

  handler(req, res);
  assert.equal(emitted['set-cookie'], undefined);
  assert.doesNotMatch(emitted['content-security-policy'], /\*/);
  assert.match(
    emitted['content-security-policy'],
    /frame-ancestors 'self' http:\/\/127\.0\.0\.1:5174 http:\/\/localhost:5174 http:\/\/art-abc\.content\.localhost:4901/,
  );
});
