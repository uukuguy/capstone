import { timingSafeEqual } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { createServer, request as httpRequest, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import { connect as netConnect } from 'node:net';
import { join } from 'node:path';
import { ALL_ARTIFACT_TYPES, injectCapstoneEmbed } from './embed-shell.ts';
import { importProductIntoArtifact } from './importer.ts';
import { verifyCapstoneToken } from '../../capstone-plugin/capstone-auth-plugin.mjs';

const ARTIFACT_ID = /^art_[0-9a-z]{10,40}$/;

const VALID_TYPE_SET = new Set<string>(ALL_ARTIFACT_TYPES);
const MAX_ENSURE_BODY_BYTES = 64 * 1024 * 1024;
const DEFAULT_TITLE = '未命名制品';

export interface GatewayHostAdapter {
  catalog: {
    getArtifact: (id: string) => Promise<unknown>;
    createArtifact: (input: { id?: string; type: string; title: string; ownerUser: string }) => Promise<unknown>;
    bumpAccessGeneration?: () => Promise<void>;
  };
  rooms: {
    rootOf: (id: string) => string;
    internal?: (route: string, init?: { method?: string; query?: Record<string, string>; body?: unknown }) => Promise<Response>;
  };
  scaffold?: (root: string, input: { id: string; type: string; title: string }) => Promise<void>;
}

export interface EnsureArtifactInput {
  id: string;
  type: string;
  title: string;
  ownerUser: string;
  fileName?: string;
  content?: string;
  contentBase64?: string;
  overwriteIfEmpty?: boolean;
}

export interface GatewayOptions {
  host: GatewayHostAdapter;
  appOrigin: string;
  allowedOrigins: readonly string[];
  internalPort: number;
  externalPort: number;
  tokenSecret: string;
  controlToken: string;
}

function rawHeaderValue(raw: string | string[] | undefined): string {
  const val = Array.isArray(raw) ? raw[0] : raw;
  return val?.trim() || '';
}

function firstHeaderValue(raw: string | string[] | undefined): string {
  const val = Array.isArray(raw) ? raw[0] : raw;
  return (val || '').split(',')[0]?.trim().toLowerCase() || '';
}

function safeTokenEquals(actual: string, expected: string): boolean {
  if (!actual || !expected) return false;
  const a = Buffer.from(actual, 'utf8');
  const b = Buffer.from(expected, 'utf8');
  if (a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

function normalizeArtifactType(rawType: string | null | undefined): string {
  const normalized = (rawType || '').trim();
  return VALID_TYPE_SET.has(normalized) ? normalized : 'docs';
}

export function stripSessionCookies(cookieHeader: string | undefined): string | undefined {
  if (!cookieHeader) return undefined;
  const kept = cookieHeader
    .split(';')
    .map((part) => part.trim())
    .filter((part) => {
      if (!part) return false;
      const eq = part.indexOf('=');
      const name = (eq === -1 ? part : part.slice(0, eq)).trim();
      return name !== 'oa_session' && name !== '__Host-oa_session';
    });
  return kept.length > 0 ? kept.join('; ') : undefined;
}

export function isAllowedGatewayHost(
  hostHeader: string | undefined,
  allowedOrigins: readonly string[],
  externalPort: number,
): boolean {
  const normalized = firstHeaderValue(hostHeader);
  if (!normalized) return false;

  for (const origin of allowedOrigins) {
    try {
      const host = new URL(origin).host.toLowerCase();
      if (normalized === host) return true;
    } catch {
      // Ignore invalid origin entries.
    }
  }

  if (normalized === `127.0.0.1:${externalPort}` || normalized === `localhost:${externalPort}`) {
    return true;
  }
  if (normalized === `artifacts:${externalPort}`) {
    return true;
  }
  return new RegExp(`^artifacts-[a-z0-9-]+:${externalPort}$`).test(normalized);
}

export function rewriteEmbedResponseHeaders(
  headers: Record<string, string | string[] | undefined>,
  options: { allowedOrigins: readonly string[] },
): Record<string, string | string[]> {
  const out: Record<string, string | string[]> = {};
  const frameAncestors = ["'self'", ...options.allowedOrigins.map((item) => item.trim()).filter(Boolean)].join(' ');

  for (const [rawKey, value] of Object.entries(headers)) {
    if (value === undefined) continue;
    const key = rawKey.toLowerCase();
    if (key === 'x-frame-options') continue;
    if (key === 'content-security-policy') {
      const cspText = Array.isArray(value) ? value.join('; ') : value;
      const rewritten = cspText
        .split(';')
        .map((directive) => {
          const trimmed = directive.trim();
          if (!trimmed) return '';
          if (/^frame-ancestors\b/i.test(trimmed)) {
            return `frame-ancestors ${frameAncestors}`;
          }
          if (/^img-src\b/i.test(trimmed)) {
            const tokens = trimmed
              .split(/\s+/)
              .filter((token) => token !== 'https:' && token !== 'http:');
            return tokens.join(' ');
          }
          return trimmed;
        })
        .filter(Boolean)
        .join('; ');
      out[key] = rewritten;
      continue;
    }
    out[key] = value;
  }
  return out;
}

export async function ensureArtifactInCatalog(
  host: GatewayHostAdapter,
  input: EnsureArtifactInput,
): Promise<{ imported: boolean }> {
  if (!ARTIFACT_ID.test(input.id)) {
    throw new Error(`Invalid artifact_id: ${input.id}`);
  }
  const type = normalizeArtifactType(input.type);
  const title = (input.title || '').trim().slice(0, 200) || DEFAULT_TITLE;
  const ownerUser = (input.ownerUser || '').trim() || 'capstone-operator';
  const root = host.rooms.rootOf(input.id);
  const alreadyExisted = existsSync(root);

  if (!alreadyExisted) {
    try {
      if (host.scaffold) {
        await host.scaffold(root, { id: input.id, type, title });
      } else {
        await mkdir(root, { recursive: true, mode: 0o700 });
        await writeFile(join(root, '.artifact.json'), `${JSON.stringify({ type, id: input.id, title, release: null }, null, 2)}\n`, { flag: 'wx' });
      }
    } catch (err) {
      if ((err as NodeJS.ErrnoException)?.code !== 'EEXIST') throw err;
    }
  }

  let contentBytes: Uint8Array | undefined;
  if (typeof input.contentBase64 === 'string' && input.contentBase64.length > 0) {
    contentBytes = Buffer.from(input.contentBase64, 'base64');
  }
  const hasPayload = Boolean((contentBytes && contentBytes.byteLength > 0) || (typeof input.content === 'string' && input.content.trim()));

  let imported = false;
  if (hasPayload) {
    if (alreadyExisted) {
      await host.rooms.internal?.('close', { method: 'POST', body: { id: input.id } }).catch(() => {});
    }
    const res = await importProductIntoArtifact(root, {
      id: input.id,
      type,
      title,
      fileName: input.fileName,
      content: input.content,
      contentBytes,
      overwriteIfEmpty: input.overwriteIfEmpty,
    });
    imported = res.imported;
  } else if (type === 'page') {
    const htmlPath = join(root, 'index.html');
    if (!existsSync(htmlPath)) {
      await mkdir(root, { recursive: true, mode: 0o700 });
      const safeTitle = title.replace(/[<>&"]/g, (ch) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[ch] || ch));
      const starterHtml = `<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${safeTitle}</title><style>body{margin:0;padding:32px;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;background:#f5f6f3;color:#1f332b}.card{max-width:760px;margin:0 auto;padding:24px 28px;background:#fff;border:1px solid #d5ded8;border-radius:10px}h1{margin:0 0 10px;font-size:20px;color:#13231d}p{margin:0;color:#55665e;line-height:1.6}</style></head><body><main class="card"><h1>${safeTitle}</h1><p>空白 HTML 交互页已就绪。可在右侧副驾或主会话中基于此制品继续生成与编辑内容。</p></main></body></html>\n`;
      await writeFile(htmlPath, starterHtml, 'utf8');
    }
  }

  const existing = await host.catalog.getArtifact(input.id);
  if (!existing) {
    await host.catalog.createArtifact({
      id: input.id,
      type,
      title,
      ownerUser,
    });
  }
  return { imported };
}

async function readJsonBody(req: IncomingMessage, maxBytes: number): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of req) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    total += buf.length;
    if (total > maxBytes) {
      throw new Error('payload_too_large');
    }
    chunks.push(buf);
  }
  const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('invalid_json');
  }
  return parsed as Record<string, unknown>;
}

function writeJson(res: ServerResponse, status: number, payload: Record<string, unknown>): void {
  const body = Buffer.from(JSON.stringify(payload), 'utf8');
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': String(body.length),
    'cache-control': 'no-store',
  });
  res.end(body);
}

export function createCapstoneGatewayServer(options: GatewayOptions): Server {
  const canonicalAppHost = new URL(options.appOrigin).host;
  const allowedOriginSet = new Set(options.allowedOrigins.map((item) => item.trim().toLowerCase()).filter(Boolean));

  const forwardRequest = async (req: IncomingMessage, res: ServerResponse): Promise<void> => {
    const rawUrl = req.url || '/';
    const parsedUrl = new URL(rawUrl, options.appOrigin);
    const isHealth = req.method === 'GET' || req.method === 'HEAD' ? parsedUrl.pathname === '/__open-artifacts/health' : false;

    if (req.method === 'POST' && parsedUrl.pathname === '/__capstone/artifacts/ensure') {
      const provided = rawHeaderValue(req.headers['x-capstone-artifacts-control-token']);
      if (!safeTokenEquals(provided, options.controlToken)) {
        writeJson(res, 401, { code: 'unauthorized', message: 'Invalid control token.' });
        return;
      }
      try {
        const body = await readJsonBody(req, MAX_ENSURE_BODY_BYTES);
        const ensureResult = await ensureArtifactInCatalog(options.host, {
          id: String(body.artifact_id || '').trim(),
          type: String(body.artifact_type || 'docs').trim(),
          title: String(body.title || DEFAULT_TITLE),
          ownerUser: String(body.owner_user || 'capstone-operator'),
          fileName: typeof body.file_name === 'string' ? body.file_name : undefined,
          content: typeof body.content === 'string' ? body.content : undefined,
          contentBase64: typeof body.content_base64 === 'string' ? body.content_base64 : undefined,
          overwriteIfEmpty: body.overwrite_if_empty === true,
        });
        writeJson(res, 200, { ok: true, imported: ensureResult.imported });
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'ensure_failed';
        writeJson(res, msg === 'payload_too_large' ? 413 : 400, { code: 'bad_request', message: msg });
      }
      return;
    }

    const effectiveHost = firstHeaderValue(req.headers['x-forwarded-host']) || firstHeaderValue(req.headers.host);
    if (!isHealth && !isAllowedGatewayHost(effectiveHost, options.allowedOrigins, options.externalPort)) {
      const body = Buffer.from(`${effectiveHost || 'missing-host'} is not an allowed Capstone artifacts gateway host.\n`, 'utf8');
      res.writeHead(421, {
        'content-type': 'text/plain; charset=utf-8',
        'content-length': String(body.length),
        'cache-control': 'no-store',
      });
      res.end(body);
      return;
    }

    // Lazily ensure the Capstone artifact exists in the local Open Artifacts catalog on /a/:id load.
    let hasVerifiedCapToken = false;
    const artMatch = /^\/a\/([^/]+)$/.exec(parsedUrl.pathname);
    if (req.method === 'GET' && artMatch) {
      const artifactId = decodeURIComponent(artMatch[1]);
      const capToken = parsedUrl.searchParams.get('cap_token')?.trim() || '';
      const claims = capToken ? verifyCapstoneToken(capToken, options.tokenSecret) : null;
      if (claims && claims.artifact_id === artifactId) {
        hasVerifiedCapToken = true;
        try {
          await ensureArtifactInCatalog(options.host, {
            id: artifactId,
            type: normalizeArtifactType(parsedUrl.searchParams.get('type')),
            title: parsedUrl.searchParams.get('title') || DEFAULT_TITLE,
            ownerUser: claims.sub,
          });
          await options.host.catalog.bumpAccessGeneration?.();
        } catch {
          // Upstream still handles unauthorized/invalid IDs safely.
        }
      }
    }

    const isEmbedHtmlCandidate = req.method === 'GET' && parsedUrl.searchParams.get('embed') === 'capstone';
    const upstreamHeaders: Record<string, string | string[] | undefined> = { ...req.headers };
    upstreamHeaders.host = canonicalAppHost;
    upstreamHeaders['x-forwarded-host'] = canonicalAppHost;
    if (hasVerifiedCapToken) {
      const rawCookie = Array.isArray(req.headers.cookie) ? req.headers.cookie.join('; ') : req.headers.cookie;
      const cleanedCookie = stripSessionCookies(rawCookie);
      if (cleanedCookie) {
        upstreamHeaders.cookie = cleanedCookie;
      } else {
        delete upstreamHeaders.cookie;
      }
    }
    const incomingOrigin = firstHeaderValue(req.headers.origin);
    if (incomingOrigin && allowedOriginSet.has(incomingOrigin)) {
      upstreamHeaders.origin = options.appOrigin;
    }
    if (isEmbedHtmlCandidate) {
      delete upstreamHeaders['accept-encoding'];
    }

    const proxyReq = httpRequest(
      {
        hostname: '127.0.0.1',
        port: options.internalPort,
        method: req.method,
        path: rawUrl,
        headers: upstreamHeaders,
      },
      (proxyRes) => {
        const rewrittenHeaders = rewriteEmbedResponseHeaders(proxyRes.headers, {
          allowedOrigins: options.allowedOrigins,
        });
        const contentType = String(rewrittenHeaders['content-type'] || '').toLowerCase();
        if (isEmbedHtmlCandidate && (proxyRes.statusCode || 500) === 200 && contentType.includes('text/html')) {
          const chunks: Buffer[] = [];
          proxyRes.on('data', (chunk: Buffer) => chunks.push(chunk));
          proxyRes.on('end', () => {
            const rawHtml = Buffer.concat(chunks).toString('utf8');
            const embeddedHtml = injectCapstoneEmbed(rawHtml, {
              embed: true,
              appOrigin: options.appOrigin,
            });
            const body = Buffer.from(embeddedHtml, 'utf8');
            delete rewrittenHeaders['transfer-encoding'];
            rewrittenHeaders['content-length'] = String(body.length);
            res.writeHead(200, rewrittenHeaders);
            res.end(body);
          });
          return;
        }
        res.writeHead(proxyRes.statusCode || 502, proxyRes.statusMessage, rewrittenHeaders);
        proxyRes.pipe(res);
      },
    );

    proxyReq.on('error', () => {
      if (!res.headersSent) {
        writeJson(res, 502, { code: 'bad_gateway', message: 'Upstream Open Artifacts host unreachable.' });
      } else {
        res.destroy();
      }
    });

    req.pipe(proxyReq);
  };

  const server = createServer((req, res) => {
    void forwardRequest(req, res);
  });

  server.on('upgrade', (req, socket, head) => {
    const effectiveHost = firstHeaderValue(req.headers['x-forwarded-host']) || firstHeaderValue(req.headers.host);
    if (!isAllowedGatewayHost(effectiveHost, options.allowedOrigins, options.externalPort)) {
      socket.end('HTTP/1.1 421 Misdirected Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
      return;
    }

    const upstreamSocket = netConnect(options.internalPort, '127.0.0.1', () => {
      const headerLines: string[] = [`${req.method || 'GET'} ${req.url || '/'} HTTP/${req.httpVersion || '1.1'}`];
      let hasHost = false;
      const incomingOrigin = firstHeaderValue(req.headers.origin);
      const rewriteOrigin = incomingOrigin && allowedOriginSet.has(incomingOrigin);

      for (let i = 0; i < req.rawHeaders.length; i += 2) {
        const name = req.rawHeaders[i];
        const value = req.rawHeaders[i + 1];
        const lower = name.toLowerCase();
        if (lower === 'host') {
          headerLines.push(`${name}: ${canonicalAppHost}`);
          hasHost = true;
        } else if (lower === 'x-forwarded-host') {
          headerLines.push(`${name}: ${canonicalAppHost}`);
        } else if (lower === 'origin' && rewriteOrigin) {
          headerLines.push(`${name}: ${options.appOrigin}`);
        } else {
          headerLines.push(`${name}: ${value}`);
        }
      }
      if (!hasHost) headerLines.push(`Host: ${canonicalAppHost}`);
      upstreamSocket.write(`${headerLines.join('\r\n')}\r\n\r\n`);
      if (head.length > 0) upstreamSocket.write(head);
      socket.pipe(upstreamSocket);
      upstreamSocket.pipe(socket);
    });

    upstreamSocket.on('error', () => socket.destroy());
    socket.on('error', () => upstreamSocket.destroy());
  });

  return server;
}
