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
