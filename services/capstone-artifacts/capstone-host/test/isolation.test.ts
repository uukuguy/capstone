import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import type { IncomingMessage, ServerResponse } from 'node:http';
import test from 'node:test';
import { isAllowedGatewayHost, rewriteEmbedResponseHeaders, stripSessionCookies } from '../src/gateway.ts';
import { buildZeroEgressCsp, createZeroCookieContentHandler, resolveIsolationMode } from '../src/isolation.ts';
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
