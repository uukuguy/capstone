export type ArtifactType =
  | 'slides'
  | 'design'
  | 'design-system'
  | 'whiteboard'
  | 'sheets'
  | 'data'
  | 'docs'
  | 'motion'
  | 'page'

export interface InteractiveArtifactRecord {
  artifact_id: string
  workspace_id: string
  thread_id: string
  folder_id: string | null
  artifact_type: ArtifactType
  title: string
  source_file_name: string | null
  origin_channel: 'main_thread' | 'copilot' | 'human'
  lifecycle_state: 'draft' | 'published' | 'locked' | 'archived' | 'trashed'
  pinned: boolean
  working_revision: number
  latest_published_rev: number
  pending_comment_count: number
  updated_at: string
  revised?: boolean
}

export interface ArtifactFolderRecord {
  folder_id: string
  workspace_id: string
  parent_folder_id: string | null
  name: string
  pinned: boolean
}

export interface ArtifactSessionToken {
  artifact_id: string
  role: 'owner' | 'editor' | 'viewer'
  token: string
  embed_url: string
  expires_in_seconds: number
}

export interface ArtifactRevisionRecord {
  artifact_id: string
  revision: number
  note: string
  bundle_s3_key: string
  bundle_digest: string
  export_format: string | null
  export_s3_key: string | null
  export_digest: string | null
  product_ref_json: Record<string, unknown> | null
  published_by: string
  published_at: string
}

export interface FromProductRequest {
  file_name?: string
  artifact_type?: ArtifactType
  title?: string
  content?: string
  product_ref?: Record<string, unknown>
}

export interface CommentDispatchPayload {
  target: 'copilot' | 'main_thread'
  anchors: string[]
  instruction: string
}

export interface CommentDispatchReceipt {
  schema: string
  target: 'copilot' | 'main_thread'
  artifact_id: string
  working_revision: number
  anchors: string[]
  draft_prompt: string
}

export interface ArtifactBoundedSlice {
  total_bytes?: number
  slice_bytes?: number
  total_rows?: number
  slice_rows?: number
  truncated?: boolean
  pointer_only?: boolean
  columns?: string[]
  summary?: unknown
}

export interface ArtifactVerifiedSource {
  source_id: string
  kind: 'reviewed_retrieval' | 'grid_authority' | 'enterprise_resource' | 'product_ref'
  trust: 'verified'
  editable: false
  immutable_fingerprint: string
  display_label: string
  model_id?: string
  model_revision?: string
  result_id?: string
  evidence_refs?: string[]
  resource_id?: string | null
  version?: string | number | null
  digest?: string | null
  product_id?: string | null
  bounded_slice?: ArtifactBoundedSlice
  freshness?: 'current' | 'stale' | 'unknown'
  stale_reason?: string
  latest_ref?: string
  supersedes_source_id?: string
  previous_fingerprint?: string
  captured_at?: string
}

export interface ArtifactSourcesReport {
  schema: string
  artifact_id: string
  edit_layer_trust: 'human_or_copilot_edited'
  has_stale_sources: boolean
  stale_count: number
  sources: ArtifactVerifiedSource[]
}

export interface InjectSourcePayload {
  kind: 'reviewed_retrieval' | 'grid_authority' | 'enterprise_resource' | 'product_ref'
  source: Record<string, unknown>
}

export interface RebindSourcePayload {
  previous_source_id: string
  kind: 'reviewed_retrieval' | 'grid_authority' | 'enterprise_resource' | 'product_ref'
  source: Record<string, unknown>
}

export interface ArtifactStudioClient {
  listArtifacts: (threadId: string, signal?: AbortSignal) => Promise<InteractiveArtifactRecord[]>
  listFolders: (workspaceId: string, signal?: AbortSignal) => Promise<ArtifactFolderRecord[]>
  createArtifact: (
    threadId: string,
    input: {
      artifact_type: ArtifactType
      title?: string
      source_file_name?: string
      origin_channel: 'human' | 'copilot'
      folder_id?: string | null
      explicit_artifact_id?: string
      content?: string
    },
  ) => Promise<InteractiveArtifactRecord>
  issueSessionToken: (threadId: string, artifactId: string, signal?: AbortSignal) => Promise<ArtifactSessionToken>
  updateArtifact?: (
    threadId: string,
    artifactId: string,
    patch: {
      title?: string
      folder_id?: string | null
      pinned?: boolean
      lifecycle_state?: InteractiveArtifactRecord['lifecycle_state']
      restore?: boolean
    },
  ) => Promise<InteractiveArtifactRecord>
  publishArtifact?: (
    threadId: string,
    artifactId: string,
    input?: { note?: string; export_format?: 'oa.zip' | 'html' | 'md'; content?: string },
  ) => Promise<{ revision: ArtifactRevisionRecord; product_ref: Record<string, unknown> }>
  listRevisions?: (threadId: string, artifactId: string, signal?: AbortSignal) => Promise<ArtifactRevisionRecord[]>
  exportArtifactUrl?: (threadId: string, artifactId: string, format?: 'oa.zip' | 'html' | 'md') => string
  createFromProduct?: (
    threadId: string,
    input: FromProductRequest,
  ) => Promise<{ artifact: InteractiveArtifactRecord; self_contained_check?: { self_contained: boolean; blocked_external_refs: string[] } | null }>
  dispatchComments?: (
    threadId: string,
    artifactId: string,
    payload: CommentDispatchPayload,
  ) => Promise<CommentDispatchReceipt>
  createFolder?: (workspaceId: string, input: { name: string; parent_folder_id?: string | null; pinned?: boolean }) => Promise<ArtifactFolderRecord>
  updateFolder?: (workspaceId: string, folderId: string, input: { name?: string; parent_folder_id?: string | null; pinned?: boolean }) => Promise<ArtifactFolderRecord>
  deleteFolder?: (workspaceId: string, folderId: string) => Promise<void>
  listSources?: (threadId: string, artifactId: string, signal?: AbortSignal) => Promise<ArtifactSourcesReport>
  injectSource?: (threadId: string, artifactId: string, payload: InjectSourcePayload) => Promise<{ artifact: InteractiveArtifactRecord; source: ArtifactVerifiedSource }>
  rebindSource?: (threadId: string, artifactId: string, payload: RebindSourcePayload) => Promise<{ artifact: InteractiveArtifactRecord; source: ArtifactVerifiedSource }>
}

export function createHttpArtifactStudioClient(baseOrigin = '', workspaceId = 'enterprise'): ArtifactStudioClient {
  const headers = (extra?: Record<string, string>) => ({
    'Content-Type': 'application/json',
    'Capstone-Thread-Version': '2',
    'Capstone-Workspace': workspaceId,
    'X-Capstone-Workspace': workspaceId,
    'X-Capstone-CSRF': '1',
    ...extra,
  })
  return {
    async listArtifacts(threadId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts`, { headers: headers(), signal, credentials: 'include' })
      if (!res.ok) throw new Error(`listArtifacts failed: ${res.status}`)
      const data = await res.json() as { artifacts: InteractiveArtifactRecord[] }
      return data.artifacts
    },
    async listFolders(ws, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/workspaces/${encodeURIComponent(ws)}/artifact-folders`, { headers: headers(), signal, credentials: 'include' })
      if (!res.ok) throw new Error(`listFolders failed: ${res.status}`)
      const data = await res.json() as { folders: ArtifactFolderRecord[] }
      return data.folders
    },
    async createArtifact(threadId, input) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`createArtifact failed: ${res.status}`)
      const data = await res.json() as { artifact: InteractiveArtifactRecord }
      return data.artifact
    },
    async updateArtifact(threadId, artifactId, patch) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}`, {
        method: 'PATCH',
        headers: headers(),
        body: JSON.stringify(patch),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`updateArtifact failed: ${res.status}`)
      const data = await res.json() as { artifact: InteractiveArtifactRecord }
      return data.artifact
    },
    async issueSessionToken(threadId, artifactId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/session-token`, {
        method: 'POST',
        headers: headers(),
        signal,
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`issueSessionToken failed: ${res.status}`)
      return await res.json() as ArtifactSessionToken
    },
    async publishArtifact(threadId, artifactId, input = {}) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/publish`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`publishArtifact failed: ${res.status}`)
      return await res.json() as { revision: ArtifactRevisionRecord; product_ref: Record<string, unknown> }
    },
    async listRevisions(threadId, artifactId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/revisions`, {
        headers: headers(),
        signal,
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`listRevisions failed: ${res.status}`)
      const data = await res.json() as { revisions: ArtifactRevisionRecord[] }
      return data.revisions
    },
    exportArtifactUrl(threadId, artifactId, format = 'oa.zip') {
      return `${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/export?format=${encodeURIComponent(format)}`
    },
    async createFromProduct(threadId, input) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/from-product`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`createFromProduct failed: ${res.status}`)
      return await res.json() as {
        artifact: InteractiveArtifactRecord
        self_contained_check?: { self_contained: boolean; blocked_external_refs: string[] } | null
      }
    },
    async dispatchComments(threadId, artifactId, payload) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/dispatch-comments`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(payload),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`dispatchComments failed: ${res.status}`)
      return await res.json() as CommentDispatchReceipt
    },
    async createFolder(ws, input) {
      const res = await fetch(`${baseOrigin}/api/v1/workspaces/${encodeURIComponent(ws)}/artifact-folders`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`createFolder failed: ${res.status}`)
      const data = await res.json() as { folder: ArtifactFolderRecord }
      return data.folder
    },
    async updateFolder(ws, folderId, input) {
      const res = await fetch(`${baseOrigin}/api/v1/workspaces/${encodeURIComponent(ws)}/artifact-folders/${encodeURIComponent(folderId)}`, {
        method: 'PATCH',
        headers: headers(),
        body: JSON.stringify(input),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`updateFolder failed: ${res.status}`)
      const data = await res.json() as { folder: ArtifactFolderRecord }
      return data.folder
    },
    async deleteFolder(ws, folderId) {
      const res = await fetch(`${baseOrigin}/api/v1/workspaces/${encodeURIComponent(ws)}/artifact-folders/${encodeURIComponent(folderId)}`, {
        method: 'DELETE',
        headers: headers(),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`deleteFolder failed: ${res.status}`)
    },
    async listSources(threadId, artifactId, signal) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/sources`, {
        headers: headers(),
        signal,
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`listSources failed: ${res.status}`)
      return await res.json() as ArtifactSourcesReport
    },
    async injectSource(threadId, artifactId, payload) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/sources/inject`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(payload),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`injectSource failed: ${res.status}`)
      return await res.json() as { artifact: InteractiveArtifactRecord; source: ArtifactVerifiedSource }
    },
    async rebindSource(threadId, artifactId, payload) {
      const res = await fetch(`${baseOrigin}/api/v1/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}/sources/rebind`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify(payload),
        credentials: 'include',
      })
      if (!res.ok) throw new Error(`rebindSource failed: ${res.status}`)
      return await res.json() as { artifact: InteractiveArtifactRecord; source: ArtifactVerifiedSource }
    },
  }
}
