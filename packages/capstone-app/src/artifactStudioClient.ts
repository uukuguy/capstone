export type ArtifactType = 'slides' | 'design' | 'design-system' | 'whiteboard' | 'sheets' | 'data' | 'docs' | 'motion' | 'page'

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

export interface ArtifactStudioClient {
  listArtifacts: (threadId: string, signal?: AbortSignal) => Promise<InteractiveArtifactRecord[]>
  listFolders: (workspaceId: string, signal?: AbortSignal) => Promise<ArtifactFolderRecord[]>
  createArtifact: (threadId: string, input: { artifact_type: ArtifactType; title: string; origin_channel: 'human' | 'copilot' }) => Promise<InteractiveArtifactRecord>
  issueSessionToken: (threadId: string, artifactId: string, signal?: AbortSignal) => Promise<ArtifactSessionToken>
}

export function createHttpArtifactStudioClient(baseOrigin = '', workspaceId = 'enterprise'): ArtifactStudioClient {
  const headers = (extra?: Record<string, string>) => ({
    'Content-Type': 'application/json',
    'X-Capstone-Workspace': workspaceId,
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
  }
}
