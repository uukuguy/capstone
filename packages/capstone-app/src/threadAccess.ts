import {applicationCapacity,initializeApplicationCapacity} from './applicationCapacity'
import { fetchWithReadRetry } from './httpRetry'
import { normalizeWorkspaceName } from './workspaceName'

export type ThreadAccessMode = 'open' | 'operator'

export interface CompanionLane {
  lane: string
  label: string
  origin: string
}

export interface ThreadLaneInfo {
  executionLane: string
  companionLanes: readonly CompanionLane[]
  defaultWorkspace?: string
}

const defaultLaneInfo: ThreadLaneInfo = { executionLane: 'default', companionLanes: [] }
let currentLaneInfo: ThreadLaneInfo = defaultLaneInfo
const laneListeners = new Set<() => void>()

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

export function subscribeThreadLaneInfo(listener: () => void): () => void {
  laneListeners.add(listener)
  return () => { laneListeners.delete(listener) }
}

export function resetThreadLaneInfo() {
  updateLaneInfo(defaultLaneInfo)
}

export function buildCompanionLaneUrl(origin: string, workspace: string, threadId?: string): string {
  const url = new URL(window.location.pathname, origin)
  url.searchParams.set('workspace', workspace)
  if (threadId && threadId !== 'new') {
    url.searchParams.set('thread', threadId)
  }
  return url.toString()
}

export async function readThreadAccess(apiOrigin: string, signal: AbortSignal): Promise<ThreadAccessMode> {
  const response = await fetchWithReadRetry(`${apiOrigin.replace(/\/$/, '')}/api/v1/thread-access`, {
    signal, credentials: 'omit', cache: 'no-store',
  }, fetch, applicationCapacity('ui_access_attempts'))
  // Earlier hosts expose only the operator-authenticated Thread API.
  if (response.status === 401 || response.status === 404) return 'operator'
  if (!response.ok) throw new Error('工作台服务暂不可用，请重试。')
  const body: unknown = await response.json()
  if (!body || typeof body !== 'object' || !('schema' in body)
      || body.schema !== 'capstone-thread-access/1' || !('mode' in body)
      || (body.mode !== 'open' && body.mode !== 'operator')) {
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
  updateLaneInfo({ executionLane, companionLanes, ...(defaultWorkspace ? { defaultWorkspace } : {}) })
  return body.mode
}
