import type { IncomingMessage, ServerResponse } from 'node:http';
import { handleContent, withoutCookies } from '../../upstream/packages/host/src/node/content.ts';

export interface IsolationConfig {
  mode: 'pure-ip' | 'dual-domain';
  appOrigin: string;
  allowedOrigins: string[];
  contentOrigin: string;
  contentPort: number;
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
  const appOrigin = allowedOrigins[0];
  const explicitContentOrigin = env.CAPSTONE_ARTIFACTS_CONTENT_ORIGIN?.trim() || '';
  const contentPort = Number.parseInt(env.CAPSTONE_ARTIFACTS_CONTENT_PORT || '4901', 10) || 4901;

  if (explicitContentOrigin) {
    return {
      mode: 'dual-domain',
      appOrigin,
      allowedOrigins,
      contentOrigin: explicitContentOrigin,
      contentPort,
    };
  }
  return {
    mode: 'pure-ip',
    appOrigin,
    allowedOrigins,
    contentOrigin: 'http://{id}.content.localhost:4901',
    contentPort,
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

export function createZeroCookieContentHandler(
  rooms: { handle: (req: IncomingMessage, res: ServerResponse) => void },
  options: { appOrigin: string; allowedOrigins?: readonly string[]; allowInlinePageScript?: boolean },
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
