import { useEffect, useState } from 'react'
import { ArtifactDirectoryView } from './ArtifactDirectoryView'
import type { ArtifactFolderRecord, ArtifactSessionToken, ArtifactStudioClient, InteractiveArtifactRecord } from './artifactStudioClient'

export default function ArtifactStudioWorkspace({
  client,
  workspaceId,
  threadId,
  active,
  draggingSplitter = false,
}: {
  client: ArtifactStudioClient
  workspaceId: string
  threadId: string
  active: boolean
  draggingSplitter?: boolean
}) {
  const [artifacts, setArtifacts] = useState<InteractiveArtifactRecord[]>([])
  const [folders, setFolders] = useState<ArtifactFolderRecord[]>([])
  const [selected, setSelected] = useState<InteractiveArtifactRecord | null>(null)
  const [session, setSession] = useState<ArtifactSessionToken | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setArtifacts([])
    setSelected(null)
    setSession(null)
    setError(null)
    if (!active || !threadId || threadId === 'new') return

    const controller = new AbortController()
    void Promise.all([
      client.listArtifacts(threadId, controller.signal),
      client.listFolders(workspaceId, controller.signal),
    ]).then(([items, folderList]) => {
      if (controller.signal.aborted) return
      setArtifacts(items)
      setFolders(folderList)
      if (items.length > 0) setSelected(items[0])
    }).catch((err: unknown) => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取制品列表失败')
    })

    return () => controller.abort()
  }, [active, client, threadId, workspaceId])

  useEffect(() => {
    if (!active || !selected) {
      setSession(null)
      return
    }
    const controller = new AbortController()
    void client.issueSessionToken(threadId, selected.artifact_id, controller.signal)
      .then(tok => { if (!controller.signal.aborted) setSession(tok) })
      .catch(() => { if (!controller.signal.aborted) setSession(null) })
    return () => controller.abort()
  }, [active, client, selected, threadId])

  if (!active) return null

  return (
    <div className="capstone-artifacts-studio" data-testid="capstone-artifacts-studio">
      <header className="wb-prod-dochead">
        <strong>{selected ? selected.title : '制品工坊'}</strong>
        {session && <span className="sg-badge sg-badge--verified">{session.role === 'viewer' ? '只读预览' : '可编辑工作副本'}</span>}
      </header>
      {error && <p role="alert">{error}</p>}
      <ArtifactDirectoryView
        artifacts={artifacts}
        folders={folders}
        selectedId={selected?.artifact_id ?? null}
        onSelect={setSelected}
      />
      {session && (
        <iframe
          title={selected?.title || '制品编辑器'}
          src={session.embed_url}
          sandbox="allow-scripts allow-forms allow-downloads"
          style={{ width: '100%', height: '100%', border: 0, pointerEvents: draggingSplitter ? 'none' : 'auto' }}
        />
      )}
    </div>
  )
}
