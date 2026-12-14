import { createServer } from 'node:http';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { startHost } from '../../upstream/packages/host/src/node/host.ts';
import { scaffoldArtifact } from '../../upstream/packages/host/src/node/mcp.ts';
import { parseNodeEnv } from '../../upstream/packages/host/src/node/env.ts';
import { parseConfig } from '../../upstream/packages/host/src/core/config.ts';
import { uiDirOf } from '../../upstream/packages/host/src/node/static.ts';
import { createCapstoneGatewayServer } from './gateway.ts';
import { createZeroCookieContentHandler, createZeroCookieUpgradeHandler, resolveIsolationMode } from './isolation.ts';

async function run(): Promise<void> {
  const isolation = resolveIsolationMode(process.env);
  const pluginPath = join(import.meta.dirname, '../../capstone-plugin/capstone-auth-plugin.mjs');
  const pluginMod = await import(pathToFileURL(pluginPath).href);
  const tokenSecret = process.env.CAPSTONE_ARTIFACTS_TOKEN_SECRET || 'local-dev-artifacts-secret-32-chars!!';
  const controlToken = process.env.CAPSTONE_ARTIFACTS_CONTROL_TOKEN || '';
  const expectedLane = process.env.CAPSTONE_EXECUTION_LANE || 'default';
  const externalBind = process.env.OA_BIND?.trim() || '127.0.0.1';
  const externalPort = Number.parseInt(process.env.OA_PORT || '4900', 10) || 4900;
  const internalPort = Number.parseInt(process.env.CAPSTONE_ARTIFACTS_INTERNAL_PORT || '4902', 10) || 4902;

  const upstreamRoot = join(import.meta.dirname, '../../upstream');
  const env = {
    ...process.env,
    CAPSTONE_ARTIFACTS_TOKEN_SECRET: tokenSecret,
    OA_BIND: '127.0.0.1',
    OA_PORT: String(internalPort),
    OA_UI_DIR: process.env.OA_UI_DIR || join(upstreamRoot, 'dist/daemon'),
    OA_ASSETS_DIR: process.env.OA_ASSETS_DIR || join(upstreamRoot, 'dist/server'),
    OA_APP_ORIGIN: isolation.appOrigin,
    OA_CONTENT_ORIGIN: isolation.contentOrigin,
    OA_CONTENT_SAME_SITE: process.env.OA_CONTENT_SAME_SITE || (isolation.mode === 'pure-ip' ? 'true' : 'false'),
    OA_AUTH: '[]',
    OA_SIGNUP: process.env.OA_SIGNUP || 'open',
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

  const gatewayServer = createCapstoneGatewayServer({
    host: {
      catalog: host.catalog,
      rooms: host.rooms,
      scaffold: scaffoldArtifact,
    },
    appOrigin: isolation.appOrigin,
    allowedOrigins: isolation.allowedOrigins,
    internalPort,
    externalPort,
    tokenSecret,
    controlToken,
  });
  await new Promise<void>((resolve) => gatewayServer.listen(externalPort, externalBind, resolve));

  if (isolation.mode === 'pure-ip') {
    const contentServer = createServer(
      createZeroCookieContentHandler(host.rooms, {
        appOrigin: isolation.appOrigin,
        allowedOrigins: isolation.allowedOrigins,
        allowInlinePageScript: true,
      }),
    );
    contentServer.on(
      'upgrade',
      createZeroCookieUpgradeHandler(host.rooms, {
        appOrigin: isolation.appOrigin,
        allowedOrigins: isolation.allowedOrigins,
      }),
    );
    await new Promise<void>((resolve) => contentServer.listen(isolation.contentPort, externalBind, resolve));
    console.log(`capstone-artifacts pure-ip zero-cookie content port listening on ${externalBind}:${isolation.contentPort}`);
  }
  console.log(`capstone-artifacts host (${isolation.mode}) listening on http://${externalBind}:${externalPort}`);
}

void run();
