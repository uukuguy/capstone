import type { IncomingMessage, ServerResponse } from 'node:http';
import type { Duplex } from 'node:stream';
import { handleContent, upgradeContent, withoutCookies } from '../../upstream/packages/host/src/node/content.ts';

export interface IsolationConfig {
  mode: 'pure-ip' | 'dual-domain';
  appOrigin: string;
  allowedOrigins: string[];
  contentOrigin: string;
  contentPort: number;
  contentSameSite: boolean;
}

function hostnameOf(origin: string): string {
  try {
    return new URL(origin).hostname.toLowerCase();
  } catch {
    return '';
  }
}

export function isSameRegistrableSite(originA: string, originB: string): boolean {
  const hostA = hostnameOf(originA);
  const hostB = hostnameOf(originB);
  if (!hostA || !hostB) return false;
  const site = (host: string): string => (host === 'localhost' || host.endsWith('.localhost') ? 'localhost' : host);
  return site(hostA) === site(hostB);
}

function parseAllowedOrigins(raw: string | undefined): string[] {
  const parts = (raw || '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
  return parts.length > 0 ? Array.from(new Set(parts)) : ['http://127.0.0.1:5174'];
}

export function resolveIsolationMode(env: Record<string, string | undefined>): IsolationConfig {
  const allowedOrigins = parseAllowedOrigins(env.CAPSTONE_APP_ORIGIN);
  const explicitContentOrigin = env.CAPSTONE_ARTIFACTS_CONTENT_ORIGIN?.trim() || '';
  const contentPort = Number.parseInt(env.CAPSTONE_ARTIFACTS_CONTENT_PORT || '4901', 10) || 4901;

  if (explicitContentOrigin) {
    const appOrigin = allowedOrigins[0];
    const sampleContent = explicitContentOrigin.replace('{id}', 'art-0000000000');
    return {
      mode: 'dual-domain',
      appOrigin,
      allowedOrigins,
      contentOrigin: explicitContentOrigin,
      contentPort,
      contentSameSite: isSameRegistrableSite(appOrigin, sampleContent),
    };
  }
  const contentOrigin = `http://{id}.content.localhost:${contentPort}`;
  const sampleContent = contentOrigin.replace('{id}', 'art-0000000000');
  const preferred =
    allowedOrigins.find((origin) => !isSameRegistrableSite(origin, sampleContent)) || allowedOrigins[0];
  return {
    mode: 'pure-ip',
    appOrigin: preferred,
    allowedOrigins,
    contentOrigin,
    contentPort,
    contentSameSite: isSameRegistrableSite(preferred, sampleContent),
  };
}

export function buildZeroEgressCsp(options: {
  appOrigin: string;
  allowedOrigins?: readonly string[];
  allowInlinePageScript?: boolean;
}): string {
  const scriptSrc = options.allowInlinePageScript ? "'self' 'unsafe-inline'" : "'self'";
  const origins = Array.from(
    new Set(
      (options.allowedOrigins && options.allowedOrigins.length > 0
        ? options.allowedOrigins
        : options.appOrigin.split(',')
      )
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  );
  const frameAncestors = ["'self'", ...origins].join(' ');
  return [
    "default-src 'self' data: blob:",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "style-src 'self' 'unsafe-inline'",
    `script-src ${scriptSrc}`,
    "connect-src 'self'",
    `frame-ancestors ${frameAncestors}`,
  ].join('; ');
}

/** Derive the immediate artifact page origin for a `--<opaque>` sandboxed inner frame host. */
export function parentPageOriginOf(hostHeader: string | undefined, appOrigin: string): string | null {
  const host = (hostHeader || '').trim().toLowerCase();
  const match = /^([a-z0-9-]+)--[a-z0-9]+\.([a-z0-9.-]+(?::\d+)?)$/.exec(host);
  if (!match) return null;
  let protocol = 'http:';
  try {
    const parsedProtocol = new URL(appOrigin).protocol;
    if (parsedProtocol === 'https:' || parsedProtocol === 'http:') {
      protocol = parsedProtocol;
    }
  } catch {
    // Keep http: fallback.
  }
  return `${protocol}//${match[1]}.${match[2]}`;
}

export function enforceContentCsp(
  rawCsp: string | undefined,
  fallbackCsp: string,
  allowedOrigins: readonly string[],
): string {
  const trimmedRaw = (rawCsp || '').trim();
  if (!trimmedRaw) return fallbackCsp;
  const baseAncestors = [
    "'self'",
    ...Array.from(new Set(allowedOrigins.map((item) => item.trim()).filter(Boolean))),
  ];
  let sawFrameAncestors = false;
  const directives = trimmedRaw
    .split(';')
    .map((directive) => {
      const part = directive.trim();
      if (!part) return '';
      if (/^frame-ancestors\b/i.test(part)) {
        sawFrameAncestors = true;
        const existingTokens = part
          .split(/\s+/)
          .slice(1)
          .filter((token) => token && token.toLowerCase() !== "'none'");
        const merged = Array.from(new Set([...baseAncestors, ...existingTokens]));
        return `frame-ancestors ${merged.join(' ')}`;
      }
      if (/^img-src\b/i.test(part)) {
        return part
          .split(/\s+/)
          .filter((token) => token !== 'https:' && token !== 'http:')
          .join(' ');
      }
      return part;
    })
    .filter(Boolean);
  if (!sawFrameAncestors) {
    directives.push(`frame-ancestors ${baseAncestors.join(' ')}`);
  }
  return directives.join('; ');
}

export function createZeroCookieContentHandler(
  rooms: { handle: (req: IncomingMessage, res: ServerResponse) => void },
  options: { appOrigin: string; allowedOrigins?: readonly string[]; allowInlinePageScript?: boolean },
): (req: IncomingMessage, res: ServerResponse) => void {
  const csp = buildZeroEgressCsp(options);
  const allowedList =
    options.allowedOrigins && options.allowedOrigins.length > 0
      ? options.allowedOrigins
      : [options.appOrigin];
  const allowedOriginSet = new Set(allowedList.map((item) => item.trim().toLowerCase()).filter(Boolean));
  return (req, res) => {
    delete req.headers.cookie;
    withoutCookies(res);
    const parentOrigin = parentPageOriginOf(req.headers.host, options.appOrigin);
    const requestAllowedOrigins = parentOrigin ? [...allowedList, parentOrigin] : allowedList;
    const requestFallbackCsp = parentOrigin
      ? buildZeroEgressCsp({ ...options, allowedOrigins: requestAllowedOrigins })
      : csp;
    const reqOrigin = typeof req.headers.origin === 'string' ? req.headers.origin.trim() : '';
    const reflectedOrigin = reqOrigin && allowedOriginSet.has(reqOrigin.toLowerCase()) ? reqOrigin : '';
    if (reflectedOrigin) {
      req.headers.origin = options.appOrigin;
    }

    const origSetHeader = res.setHeader.bind(res);
    res.setHeader = ((name: string, value: number | string | readonly string[]) => {
      const lower = name.toLowerCase();
      if (lower === 'content-security-policy') {
        const text = Array.isArray(value) ? value.join('; ') : String(value);
        return origSetHeader(name, enforceContentCsp(text, requestFallbackCsp, requestAllowedOrigins));
      }
      if (reflectedOrigin && lower === 'access-control-allow-origin') {
        return origSetHeader(name, reflectedOrigin);
      }
      return origSetHeader(name, value);
    }) as ServerResponse['setHeader'];

    const origWriteHead = res.writeHead.bind(res) as (status: number, ...rest: unknown[]) => ServerResponse;
    res.writeHead = ((status: number, ...rest: unknown[]) => {
      const currentCsp = typeof res.getHeader === 'function' ? res.getHeader('content-security-policy') : undefined;
      origSetHeader(
        'Content-Security-Policy',
        enforceContentCsp(
          Array.isArray(currentCsp) ? currentCsp.join('; ') : currentCsp ? String(currentCsp) : undefined,
          requestFallbackCsp,
          requestAllowedOrigins,
        ),
      );
      if (reflectedOrigin) {
        origSetHeader('Access-Control-Allow-Origin', reflectedOrigin);
        origSetHeader('Vary', 'Origin');
      }
      const last = rest.length - 1;
      if (last >= 0 && rest[last] && typeof rest[last] === 'object' && !Array.isArray(rest[last])) {
        const obj = { ...(rest[last] as Record<string, unknown>) };
        for (const k of Object.keys(obj)) {
          const lower = k.toLowerCase();
          if (lower === 'content-security-policy') {
            const v = obj[k];
            obj[k] = enforceContentCsp(
              Array.isArray(v) ? v.join('; ') : String(v),
              requestFallbackCsp,
              requestAllowedOrigins,
            );
          } else if (reflectedOrigin && lower === 'access-control-allow-origin') {
            obj[k] = reflectedOrigin;
          }
        }
        rest[last] = obj;
      }
      return origWriteHead(status, ...rest);
    }) as ServerResponse['writeHead'];

    res.setHeader('Content-Security-Policy', requestFallbackCsp);
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    handleContent(rooms, req, res, false);
  };
}

export function createZeroCookieUpgradeHandler(
  rooms: { upgrade: (req: IncomingMessage, socket: Duplex, head: Buffer) => void },
  options: { appOrigin: string; allowedOrigins?: readonly string[] },
): (req: IncomingMessage, socket: Duplex, head: Buffer) => void {
  const allowedList =
    options.allowedOrigins && options.allowedOrigins.length > 0
      ? options.allowedOrigins
      : [options.appOrigin];
  const allowedOriginSet = new Set(allowedList.map((item) => item.trim().toLowerCase()).filter(Boolean));
  return (req, socket, head) => {
    delete req.headers.cookie;
    const reqOrigin = typeof req.headers.origin === 'string' ? req.headers.origin.trim() : '';
    if (reqOrigin && allowedOriginSet.has(reqOrigin.toLowerCase())) {
      req.headers.origin = options.appOrigin;
    }
    upgradeContent(rooms, req, socket, head);
  };
}
