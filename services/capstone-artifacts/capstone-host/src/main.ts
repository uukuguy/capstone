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

  const upstreamRoot = join(import.meta.dirname, '../../upstream');
  const env = {
    ...process.env,
    CAPSTONE_ARTIFACTS_TOKEN_SECRET: tokenSecret,
    OA_UI_DIR: process.env.OA_UI_DIR || join(upstreamRoot, 'dist/daemon'),
    OA_ASSETS_DIR: process.env.OA_ASSETS_DIR || join(upstreamRoot, 'dist/server'),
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
    plugins: [{ entry: { use: pluginPath, config: { tokenSecret: { env: 'CAPSTONE_ARTIFACTS_TOKEN_SECRET' }, expectedLane } }, plugin: pluginMod.default }],
    pluginEnv: env,
  });

  if (isolation.mode === 'pure-ip') {
    const contentServer = createServer(
      createZeroCookieContentHandler(host.rooms, {
        appOrigin: isolation.appOrigin,
        allowedOrigins: isolation.allowedOrigins,
        allowInlinePageScript: true,
      }),
    );
    await new Promise<void>((resolve) => contentServer.listen(isolation.contentPort, nodeEnv.bind, resolve));
    console.log(`capstone-artifacts pure-ip zero-cookie content port listening on ${nodeEnv.bind}:${isolation.contentPort}`);
  }
  console.log(`capstone-artifacts host (${isolation.mode}) listening on ${host.listening}`);
}

void run();
