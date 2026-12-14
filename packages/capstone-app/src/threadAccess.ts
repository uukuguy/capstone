import {applicationCapacity,initializeApplicationCapacity} from './applicationCapacity'
import { fetchWithReadRetry } from './httpRetry'
import { normalizeWorkspaceName } from './workspaceName'

export type ThreadAccessMode = 'open' | 'operator' | 'account'

export interface AuthUser {
  user_id: string
  username: string
  display_name: string
  role: 'admin' | 'member'
  auth_provider: string
  personal_workspace: string
  default_workspace: string
}

export interface AuthSessionInfo {
  mode: ThreadAccessMode
  authenticated: boolean
  bootstrapRequired: boolean
  authProviders: readonly string[]
  user: AuthUser | null
}

export interface CompanionLane {
  lane: string
  label: string
  origin: string
}

export interface ThreadLaneInfo {
  executionLane: string
  companionLanes: readonly CompanionLane[]
  defaultWorkspace?: string
  artifactsEnabled?: boolean
}

const defaultLaneInfo: ThreadLaneInfo = { executionLane: 'default', companionLanes: [], artifactsEnabled: false }
let currentLaneInfo: ThreadLaneInfo = defaultLaneInfo
const laneListeners = new Set<() => void>()

const defaultAuthSession: AuthSessionInfo = {
  mode: 'open',
  authenticated: false,
  bootstrapRequired: false,
  authProviders: [],
  user: null,
}
let currentAuthSession: AuthSessionInfo = defaultAuthSession
const authListeners = new Set<() => void>()

export function parseAuthUser(raw: unknown): AuthUser | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  if (
    typeof r.user_id !== 'string' || !r.user_id
    || typeof r.username !== 'string' || !r.username
    || typeof r.display_name !== 'string' || !r.display_name
    || (r.role !== 'admin' && r.role !== 'member')
    || typeof r.personal_workspace !== 'string' || !r.personal_workspace
  ) {
    return null
  }
  return {
    user_id: r.user_id,
    username: r.username,
    display_name: r.display_name,
    role: r.role,
    auth_provider: typeof r.auth_provider === 'string' ? r.auth_provider : 'local',
    personal_workspace: r.personal_workspace,
    default_workspace: typeof r.default_workspace === 'string' && r.default_workspace
      ? r.default_workspace
      : r.personal_workspace,
  }
}

export function setAuthSession(next: AuthSessionInfo) {
  currentAuthSession = next
  for (const listener of authListeners) listener()
}

export function getAuthSession(): AuthSessionInfo {
  return currentAuthSession
}

export function subscribeAuthSession(listener: () => void): () => void {
  authListeners.add(listener)
  return () => { authListeners.delete(listener) }
}

export function isAccountAuthMode(): boolean {
  return currentAuthSession.mode === 'account'
}

export function resetAuthSession() {
  setAuthSession(defaultAuthSession)
}

function validCompanionOrigin(value: unknown): string | null {
  if (typeof value !== 'string') return null
  try {
    const url = new URL(value)
    if ((url.protocol !== 'http:' && url.protocol !== 'https:') || url.username || url.password || url.search || url.hash) {
      return null
    }
    return url.origin
  } catch {
    return null
  }
}

function parseCompanionLanes(raw: unknown): CompanionLane[] {
  if (!Array.isArray(raw)) return []
  const lanes: CompanionLane[] = []
  const seen = new Set<string>()
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const record = item as Record<string, unknown>
    const origin = validCompanionOrigin(record.origin)
    if (typeof record.lane !== 'string' || !record.lane || seen.has(record.lane)
        || typeof record.label !== 'string' || !record.label.trim() || !origin) {
      continue
    }
    seen.add(record.lane)
    lanes.push({ lane: record.lane, label: record.label.trim(), origin })
  }
  return lanes
}

function updateLaneInfo(next: ThreadLaneInfo) {
  if (currentLaneInfo.executionLane === next.executionLane
      && currentLaneInfo.defaultWorkspace === next.defaultWorkspace
      && Boolean(currentLaneInfo.artifactsEnabled) === Boolean(next.artifactsEnabled)
      && currentLaneInfo.companionLanes.length === next.companionLanes.length
      && currentLaneInfo.companionLanes.every((item, idx) =>
        item.lane === next.companionLanes[idx].lane
        && item.label === next.companionLanes[idx].label
        && item.origin === next.companionLanes[idx].origin)) {
    return
  }
  currentLaneInfo = next
  for (const listener of laneListeners) listener()
}

export function getThreadLaneInfo(): ThreadLaneInfo {
  return currentLaneInfo
}

export function isArtifactsEnabled(): boolean {
  return currentLaneInfo.artifactsEnabled === true
}

export function subscribeThreadLaneInfo(listener: () => void): () => void {
  laneListeners.add(listener)
  return () => { laneListeners.delete(listener) }
}

export function resetThreadLaneInfo() {
  updateLaneInfo(defaultLaneInfo)
  resetAuthSession()
}

export function buildCompanionLaneUrl(origin: string, workspace: string, threadId?: string): string {
  const url = new URL(window.location.pathname, origin)
  url.searchParams.set('workspace', workspace)
  if (threadId && threadId !== 'new') {
    url.searchParams.set('thread', threadId)
  }
  return url.toString()
}

const inFlightSeamless = new Map<string, Promise<AuthUser | null>>()

async function trySeamlessWorkspaceLogin(
  apiOrigin: string,
  workspace: string,
  signal: AbortSignal,
): Promise<{ user: AuthUser; authProviders?: string[] } | null> {
  const base = apiOrigin.replace(/\/$/, '')
  const key = `${base}::${workspace}`
  let pending = inFlightSeamless.get(key)
  let providers: string[] | undefined
  if (!pending) {
    pending = (async () => {
      try {
        const res = await fetch(`${base}/api/v1/auth/seamless`, {
          method: 'POST',
          credentials: 'include',
          cache: 'no-store',
          headers: {
            'Content-Type': 'application/json',
            'X-Capstone-CSRF': '1',
          },
          body: JSON.stringify({ workspace }),
          signal,
        })
        if (!res.ok) return null
        const data = (await res.json()) as Record<string, unknown>
        if (Array.isArray(data?.auth_providers)) {
          providers = data.auth_providers.filter((item): item is string => typeof item === 'string')
        }
        return parseAuthUser(data?.user)
      } catch (err) {
        if (signal.aborted) throw err
        return null
      } finally {
        inFlightSeamless.delete(key)
      }
    })()
    inFlightSeamless.set(key, pending)
  }
  const user = await pending
  return user ? { user, ...(providers ? { authProviders: providers } : {}) } : null
}

export async function readThreadAccess(apiOrigin: string, signal: AbortSignal): Promise<ThreadAccessMode> {
  const response = await fetchWithReadRetry(`${apiOrigin.replace(/\/$/, '')}/api/v1/thread-access`, {
    signal, credentials: 'include', cache: 'no-store',
  }, fetch, applicationCapacity('ui_access_attempts'))
  // Earlier hosts expose only the operator-authenticated Thread API.
  if (response.status === 401 || response.status === 404) {
    setAuthSession({ mode: 'operator', authenticated: false, bootstrapRequired: false, authProviders: [], user: null })
    return 'operator'
  }
  if (!response.ok) throw new Error('工作台服务暂不可用，请重试。')
  const body: unknown = await response.json()
  if (!body || typeof body !== 'object' || !('schema' in body)
      || body.schema !== 'capstone-thread-access/1' || !('mode' in body)
      || (body.mode !== 'open' && body.mode !== 'operator' && body.mode !== 'account')) {
    throw new Error('工作台连接配置无效，请重试。')
  }
  signal.throwIfAborted()
  const record = body as Record<string, unknown>
  if ('capacity' in record) initializeApplicationCapacity(record.capacity)
  const executionLane = typeof record.execution_lane === 'string' && record.execution_lane
    ? record.execution_lane
    : 'default'
  const companionLanes = parseCompanionLanes(record.companion_lanes)
  let defaultWorkspace: string | undefined
  if (typeof record.default_workspace === 'string' && record.default_workspace.trim()) {
    try {
      defaultWorkspace = normalizeWorkspaceName(record.default_workspace)
    } catch {
      defaultWorkspace = undefined
    }
  }
  let user = parseAuthUser(record.user)
  let authenticated = body.mode === 'account' ? Boolean(record.authenticated) && user !== null : false
  let bootstrapRequired = body.mode === 'account' ? Boolean(record.bootstrap_required) : false
  let authProviders = Array.isArray(record.auth_providers)
    ? record.auth_providers.filter((item): item is string => typeof item === 'string')
    : []
  if (body.mode === 'account' && !authenticated && record.seamless_login_available === true && typeof window !== 'undefined') {
    const requestedWorkspace = new URLSearchParams(window.location.search).get('workspace')?.trim() || ''
    if (requestedWorkspace) {
      const seamless = await trySeamlessWorkspaceLogin(apiOrigin, requestedWorkspace, signal)
      signal.throwIfAborted()
      if (seamless) {
        user = seamless.user
        authenticated = true
        bootstrapRequired = false
        if (seamless.authProviders) authProviders = seamless.authProviders
      }
    }
  }
  setAuthSession({
    mode: body.mode,
    authenticated,
    bootstrapRequired,
    authProviders,
    user,
  })
  updateLaneInfo({
    executionLane,
    companionLanes,
    artifactsEnabled: record.artifacts_enabled === true,
    ...(defaultWorkspace ? { defaultWorkspace } : {}),
  })
  return body.mode
}
