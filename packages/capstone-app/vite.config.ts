import { defineConfig } from 'vitest/config'
import { loadEnv, type ProxyOptions } from 'vite'
import react from '@vitejs/plugin-react'
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { parseEnv } from 'node:util'
import { isLocalContextRead } from './src/dev/localContextAccess'
import { localBuildIdentity, sourceIdentity } from './src/dev/localBuildIdentity'
import { formatWorkspaceTitle, type AppEnvironment } from './src/appBuild'

// Release archives carry a non-secret source receipt. Local development reads Git.
function buildRevision() {
  if (existsSync('build-revision.txt')) {
    const revision = readFileSync('build-revision.txt', 'utf8').trim()
    if (revision !== 'development') {
      if (!/^[a-f0-9]{40}$/.test(revision)) throw new Error('Invalid App build revision')
      return revision
    }
  }
  try { return localBuildIdentity('../..').revision }
  catch { return '' }
}

function publicOrigin(value: unknown): string {
  if (typeof value !== 'string') throw new Error('Invalid App API origin')
  const origin = value.replace(/\/$/, '')
  let url: URL
  try { url = new URL(origin) }
  catch { throw new Error('Invalid App API origin') }
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.origin !== origin) {
    throw new Error('Invalid App API origin')
  }
  return origin
}

function buildEnvironment(env: Record<string, string>, revision: string, development: boolean): AppEnvironment | null {
  if (existsSync('build-environment.json')) {
    const receipt = JSON.parse(readFileSync('build-environment.json', 'utf8'))
    if (!receipt || typeof receipt !== 'object' || Object.keys(receipt).sort().join(',') !== 'api_origin,environment,schema,source_revision' ||
        receipt.schema !== 'capstone-app-environment/1' ||
        !/^[a-f0-9]{40}$/.test(receipt.source_revision) || receipt.source_revision !== revision ||
        development) {
      throw new Error('App environment receipt does not match its selected deployment')
    }
    if (receipt.environment === 'local-dev' || receipt.environment === 'intranet-dev' || receipt.environment === 'dky3-dev' || receipt.environment === 'dky3-stable' || receipt.environment === 'dky3-canary') {
      if (receipt.api_origin !== '' || (env.VITE_API_ORIGIN || '') !== '') {
        throw new Error('Local trial App requires a same-origin API')
      }
      return receipt.environment
    }
    if (!['cloud-dev', 'cloud-demo'].includes(receipt.environment) ||
        publicOrigin(receipt.api_origin) !== publicOrigin(env.VITE_API_ORIGIN)) {
      throw new Error('App environment receipt does not match its selected deployment')
    }
    return receipt.environment
  }
  if (development) {
    const environment = env.CAPSTONE_APP_ENVIRONMENT || null
    if (environment !== null && environment !== 'local-dev' && environment !== 'local-demo') {
      throw new Error('Invalid local App environment')
    }
    return environment
  }
  if (env.VITE_API_ORIGIN) throw new Error('Hosted App environment receipt is required')
  return null
}

function buildIdentity(env: Record<string, string>, development = false) {
  let local: { dirty: boolean; repositoryRevision?: string; sourceId?: string } = { dirty: false }
  if (development) {
    try {
      const current = localBuildIdentity('../..')
      local = { ...current, ...sourceIdentity('../..', current.repositoryRevision) }
    }
    catch { /* A source-only checkout has no Git worktree. */ }
  }
  const revision = buildRevision()
  if (!development && existsSync('src/dev/source-receipt.json')) {
    const receipt = JSON.parse(readFileSync('src/dev/source-receipt.json', 'utf8'))
    if (receipt.revision !== revision || !/^[0-9a-f]{64}$/.test(receipt.sourceId)) throw Error('Invalid source identity')
    local.sourceId = receipt.sourceId
  }
  return { version: JSON.parse(readFileSync('package.json', 'utf8')).version, revision, ...local,
    environment: buildEnvironment(env, revision, development) }
}

export default defineConfig(({ mode }) => {
  // Keep the API behind Vite's same-origin proxy. This lets a phone on the LAN
  // use the local UI without exposing the local operator API or requiring CORS
  // changes for every temporary LAN address.
  const env = loadEnv(mode, '.', '')
  const apiProxyTarget = env.CAPSTONE_API_PROXY_TARGET || 'http://127.0.0.1:8767'
  // The local API allowlist contains the App origin, not the API's own
  // loopback address. Keep the proxy same-origin for desktop and LAN clients;
  // hosted deployments override both values explicitly at startup.
  const apiProxyOrigin = env.CAPSTONE_API_PROXY_ORIGIN || 'http://127.0.0.1:5174'
  const localEnvironmentFile=resolve(env.CAPSTONE_LOCAL_ENV_FILE||'../../deploy/local.env')
  const localApiProxy:ProxyOptions = {
    target: apiProxyTarget,
    changeOrigin: true,
    headers: { Origin: apiProxyOrigin },
    configure(proxy) {
      if(mode!=='development'||env.CAPSTONE_APP_ENVIRONMENT!=='local-dev')return
      proxy.on('proxyReq',(destination,request)=>{
        if(!isLocalContextRead(request,apiProxyTarget))return
        try{
          const token=process.env.CAPSTONE_OPERATOR_TOKEN||
            parseEnv(readFileSync(localEnvironmentFile,'utf8')).CAPSTONE_OPERATOR_TOKEN
          if(token&&!/[\x00-\x1f\x7f]/.test(token))destination.setHeader('Authorization',`Bearer ${token}`)
        }catch{/* The API returns its normal permission response when local setup is unavailable. */}
      })
    },
  }
  const identity = buildIdentity(env, mode === 'development')
  return {
    define: { __CAPSTONE_BUILD__: JSON.stringify(identity) },
    plugins: [react(), {
      name: 'capstone-local-build-identity',
      transformIndexHtml(html) {
        return html.replace(/<title>[^<]*<\/title>/, `<title>${formatWorkspaceTitle(identity, { isProd: mode === 'production' })}</title>`)
      },
      configureServer(server) {
        server.middlewares.use('/__capstone-build', (_request, response) => {
          response.setHeader('Content-Type', 'application/json')
          response.setHeader('Cache-Control', 'no-store')
          response.end(JSON.stringify(buildIdentity(env, true)))
        })
      },
    }],
    test: { environment: 'jsdom', setupFiles: ['./src/testSetup.ts'] },
    server: {
      port: 5174,
      strictPort: true,
      fs: { deny:['.env','.env.*','*.{crt,pem}','**/.git/**','**/*.env',localEnvironmentFile] },
      proxy: (() => {
        const artifactsProxyTarget = env.CAPSTONE_ARTIFACTS_PROXY_TARGET || 'http://127.0.0.1:4900'
        return {
          '^/api/open-artifacts\\.': {
            target: artifactsProxyTarget,
            changeOrigin: false,
            ws: true,
          },
          '/_open-artifacts': {
            target: artifactsProxyTarget,
            changeOrigin: false,
          },
          '/__open-artifacts': {
            target: artifactsProxyTarget,
            changeOrigin: false,
          },
          '/artifacts-ui': {
            target: artifactsProxyTarget,
            changeOrigin: false,
            ws: true,
            rewrite: path => path.replace(/^\/artifacts-ui/, ''),
          },
          '/api': localApiProxy,
          '/health': localApiProxy,
        }
      })(),
    },
  }
})
