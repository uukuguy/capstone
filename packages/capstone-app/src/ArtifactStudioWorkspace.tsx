import { useContext, useEffect, useRef, useState } from 'react'
import { ArrowDownToLine, Check, Database, History, Plus, RotateCcw, Send, Sparkles } from 'lucide-react'
import { ArtifactDirectoryView } from './ArtifactDirectoryView'
import { ARTIFACT_TYPE_LABELS, useArtifactCopilotScene } from './ArtifactCopilotScene'
import { ArtifactSourcesDrawer } from './ArtifactSourcesDrawer'
import type {
  ArtifactFolderRecord,
  ArtifactRevisionRecord,
  ArtifactSessionToken,
  ArtifactSourcesReport,
  ArtifactStudioClient,
  ArtifactType,
  InteractiveArtifactRecord,
} from './artifactStudioClient'
import { SplitterDraggingContext } from './splitterDraggingContext'

const ALL_ARTIFACT_TYPES: readonly ArtifactType[] = [
  'docs',
  'slides',
  'sheets',
  'data',
  'whiteboard',
  'design',
  'design-system',
  'motion',
  'page',
]

export default function ArtifactStudioWorkspace({
  client,
  workspaceId,
  threadId,
  active,
  draggingSplitter,
  selectArtifactId,
  onSendToCopilot,
  onSendToMainThread,
}: {
  client: ArtifactStudioClient
  workspaceId: string
  threadId: string
  active: boolean
  draggingSplitter?: boolean
  selectArtifactId?: string | null
  onSendToCopilot?: (quoteText: string) => void
  onSendToMainThread?: (draftText: string) => void
}) {
  const ctxDragging = useContext(SplitterDraggingContext)
  const isSplitterDragging = draggingSplitter ?? ctxDragging

  const [artifacts, setArtifacts] = useState<InteractiveArtifactRecord[]>([])
  const [folders, setFolders] = useState<ArtifactFolderRecord[]>([])
  const [selected, setSelected] = useState<InteractiveArtifactRecord | null>(null)
  const [session, setSession] = useState<ArtifactSessionToken | null>(null)
  const [revisions, setRevisions] = useState<ArtifactRevisionRecord[]>([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [sourcesReport, setSourcesReport] = useState<ArtifactSourcesReport | null>(null)
  const [sourcesOpen, setSourcesOpen] = useState(false)
  const [newType, setNewType] = useState<ArtifactType>('page')
  const [activeAnchor, setActiveAnchor] = useState<string | undefined>(undefined)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [undoTrashId, setUndoTrashId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const iframeRef = useRef<HTMLIFrameElement>(null)
  const undoTimerRef = useRef<number | undefined>(undefined)

  const refreshPool = async (preferredId?: string | null, signal?: AbortSignal) => {
    const [items, folderList] = await Promise.all([
      client.listArtifacts(threadId, signal),
      client.listFolders(workspaceId, signal),
    ])
    if (signal?.aborted) return
    setArtifacts(items)
    setFolders(folderList)
    const targetId = preferredId ?? selected?.artifact_id
    const nextSelected = (targetId ? items.find(item => item.artifact_id === targetId) : undefined) ?? items[0] ?? null
    setSelected(nextSelected)
  }

  useEffect(() => {
    setArtifacts([])
    setSelected(null)
    setSession(null)
    setRevisions([])
    setHistoryOpen(false)
    setSourcesReport(null)
    setSourcesOpen(false)
    setActiveAnchor(undefined)
    setError(null)
    if (!active || !threadId || threadId === 'new') return

    const controller = new AbortController()
    void refreshPool(selectArtifactId, controller.signal).catch((err: unknown) => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取制品列表失败')
    })

    return () => controller.abort()
  }, [active, client, threadId, workspaceId])

  useEffect(() => {
    if (!active || !selectArtifactId) return
    const existing = artifacts.find(item => item.artifact_id === selectArtifactId)
    if (existing) {
      setSelected(existing)
      return
    }
    if (threadId && threadId !== 'new') {
      void refreshPool(selectArtifactId).catch(() => {})
    }
  }, [selectArtifactId, active])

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
  }, [active, client, selected?.artifact_id, selected?.working_revision, threadId])

  useEffect(() => {
    if (!active || !selected || !client.listSources) {
      setSourcesReport(null)
      return
    }
    const controller = new AbortController()
    void client.listSources(threadId, selected.artifact_id, controller.signal)
      .then(report => { if (!controller.signal.aborted) setSourcesReport(report) })
      .catch(() => { if (!controller.signal.aborted) setSourcesReport(null) })
    return () => controller.abort()
  }, [active, client, selected?.artifact_id, selected?.working_revision, threadId])

  useEffect(() => {
    if (!active || typeof window === 'undefined') return
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return
      const payload = event.data as Record<string, unknown> | null
      if (!payload || typeof payload !== 'object' || payload.schema !== 'capstone-artifact-embed/1') return
      if (typeof payload.artifactId !== 'string') return
      if (payload.type === 'artifact:selection') {
        setActiveAnchor(typeof payload.anchorLabel === 'string' ? payload.anchorLabel : undefined)
      } else if (payload.type === 'artifact:saved') {
        void refreshPool(payload.artifactId).catch(() => {})
      } else if (payload.type === 'artifact:comment-dispatch' && selected) {
        const label = typeof payload.anchorLabel === 'string' ? payload.anchorLabel : undefined
        const quote = typeof payload.selectionText === 'string' ? payload.selectionText : ''
        onSendToCopilot?.(`制品《${selected.title}》${label ? ` [${label}]` : ''}${quote ? `：${quote}` : ''}`)
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [active, selected?.artifact_id, selected?.title])

  useEffect(() => () => {
    if (undoTimerRef.current !== undefined) window.clearTimeout(undoTimerRef.current)
  }, [])

  const role: 'owner' | 'editor' | 'viewer' = session?.role ?? 'editor'
  const readOnly = role === 'viewer'

  const handleCreateArtifact = async (type: ArtifactType) => {
    const created = await client.createArtifact(threadId, {
      artifact_type: type,
      title: `新建${ARTIFACT_TYPE_LABELS[type] ?? type}`,
      origin_channel: 'human',
    })
    await refreshPool(created.artifact_id)
    setStatusMessage(`已新建「${created.title}」`)
    return created
  }

  const handlePublishSelected = async () => {
    if (!selected || !client.publishArtifact) return
    const res = await client.publishArtifact(threadId, selected.artifact_id, { note: '工坊发布快照' })
    await refreshPool(selected.artifact_id)
    setStatusMessage(`已保存发布 v${res.revision.revision}`)
    return res.revision.revision
  }

  useArtifactCopilotScene({
    active,
    artifacts,
    selected,
    role,
    anchorLabel: activeAnchor,
    hasStaleSources: sourcesReport?.has_stale_sources,
    verifiedSourceCount: sourcesReport?.sources.length,
    onSelectArtifact: setSelected,
    onCreateArtifact: handleCreateArtifact,
    onPublishSelected: handlePublishSelected,
    onEscalateToMainThread: onSendToMainThread,
  })

  if (!active) return null

  const exportUrl = selected && client.exportArtifactUrl
    ? client.exportArtifactUrl(threadId, selected.artifact_id, selected.artifact_type === 'page' ? 'html' : 'oa.zip')
    : undefined

  return (
    <div className="capstone-artifacts-studio" data-testid="capstone-artifacts-studio">
      <header className="wb-prod-dochead">
        <div className="wb-prod-dochead-left">
          <strong>{selected ? selected.title : '制品工坊'}</strong>
          {session && (
            <span className="sg-badge sg-badge--verified">
              {session.role === 'viewer' ? '只读预览' : '可编辑工作副本'}
            </span>
          )}
        </div>
        <div className="wb-prod-dochead-actions">
          {!readOnly && (
            <>
              <select
                aria-label="选择新建制品类型"
                value={newType}
                onChange={event => setNewType(event.target.value as ArtifactType)}
              >
                {ALL_ARTIFACT_TYPES.map(t => (
                  <option key={t} value={t}>{ARTIFACT_TYPE_LABELS[t]} ({t})</option>
                ))}
              </select>
              <button type="button" className="wb-btn" onClick={() => void handleCreateArtifact(newType)}>
                <Plus size={13} aria-hidden="true" /> 新建制品
              </button>
            </>
          )}
          {selected && !readOnly && client.publishArtifact && (
            <button type="button" className="wb-btn" onClick={() => void handlePublishSelected()}>
              <Check size={13} aria-hidden="true" /> 保存发布
            </button>
          )}
          {selected && client.listSources && (
            <button
              type="button"
              className="wb-btn"
              aria-expanded={sourcesOpen}
              onClick={() => setSourcesOpen(open => !open)}
            >
              <Database size={13} aria-hidden="true" /> 数据来源
              {sourcesReport ? ` (${sourcesReport.sources.length})` : ''}
              {sourcesReport?.has_stale_sources && (
                <span className="sg-badge sg-badge--gap">上游数据已更新</span>
              )}
            </button>
          )}
          {selected && client.listRevisions && (
            <button
              type="button"
              className="wb-btn"
              aria-expanded={historyOpen}
              onClick={async () => {
                const next = !historyOpen
                setHistoryOpen(next)
                if (next && client.listRevisions) {
                  setRevisions(await client.listRevisions(threadId, selected.artifact_id))
                }
              }}
            >
              <History size={13} aria-hidden="true" /> 版本历史
            </button>
          )}
          {exportUrl && (
            <a className="wb-btn" href={exportUrl} download>
              <ArrowDownToLine size={13} aria-hidden="true" /> 导出
            </a>
          )}
          {selected && onSendToCopilot && (
            <button
              type="button"
              className="wb-btn is-primary"
              onClick={() => {
                if (client.dispatchComments) {
                  void client.dispatchComments(threadId, selected.artifact_id, {
                    target: 'copilot',
                    anchors: activeAnchor ? [activeAnchor] : [],
                    instruction: '请协助优化当前聚焦制品',
                  }).then(receipt => onSendToCopilot(receipt.draft_prompt)).catch(() => onSendToCopilot(`聚焦制品《${selected.title}》`))
                } else {
                  onSendToCopilot(`聚焦制品《${selected.title}》${activeAnchor ? ` (${activeAnchor})` : ''}`)
                }
              }}
            >
              <Sparkles size={13} aria-hidden="true" /> 发给副驾
            </button>
          )}
          {selected && onSendToMainThread && (
            <button
              type="button"
              className="wb-btn"
              onClick={() => onSendToMainThread(`基于制品《${selected.title}》[${selected.artifact_type} · ${selected.artifact_id}] 请主会话核对并重算相关数据。`)}
            >
              <Send size={13} aria-hidden="true" /> 发给主会话
            </button>
          )}
        </div>
      </header>

      {error && <p role="alert">{error}</p>}
      {statusMessage && <p role="status" className="wb-prod-status">{statusMessage}</p>}
      {undoTrashId && client.updateArtifact && (
        <div role="status" className="wb-card">
          <span>已移入回收站（30 天保留）。</span>
          <button
            type="button"
            className="wb-btn"
            onClick={async () => {
              await client.updateArtifact!(threadId, undoTrashId, { restore: true })
              setUndoTrashId(null)
              await refreshPool(undoTrashId)
            }}
          >
            <RotateCcw size={12} aria-hidden="true" /> 撤销删除
          </button>
        </div>
      )}

      <ArtifactDirectoryView
        artifacts={artifacts}
        folders={folders}
        selectedId={selected?.artifact_id ?? null}
        readOnly={readOnly}
        onSelect={setSelected}
        onPromoteMarkdown={async item => {
          const promoted = await client.createArtifact(threadId, {
            artifact_type: 'page',
            title: `${item.title}（正式版）`,
            source_file_name: (item.source_file_name || 'report.md').replace(/\.md$/i, '.html'),
            origin_channel: 'human',
          })
          await refreshPool(promoted.artifact_id)
          setStatusMessage(`已将「${item.title}」转为正式制品`)
        }}
        onCreateFolder={client.createFolder ? async (name, parentId) => {
          await client.createFolder!(workspaceId, { name, parent_folder_id: parentId })
          await refreshPool()
        } : undefined}
        onDeleteFolder={client.deleteFolder ? async folderId => {
          await client.deleteFolder!(workspaceId, folderId)
          await refreshPool()
        } : undefined}
        onTogglePin={client.updateArtifact ? async item => {
          await client.updateArtifact!(threadId, item.artifact_id, { pinned: !item.pinned })
          await refreshPool(item.artifact_id)
        } : undefined}
        onToggleLock={client.updateArtifact ? async item => {
          const nextState = item.lifecycle_state === 'locked' ? (item.latest_published_rev > 0 ? 'published' : 'draft') : 'locked'
          await client.updateArtifact!(threadId, item.artifact_id, { lifecycle_state: nextState })
          await refreshPool(item.artifact_id)
        } : undefined}
        onTrash={client.updateArtifact ? async item => {
          await client.updateArtifact!(threadId, item.artifact_id, { lifecycle_state: 'trashed' })
          setUndoTrashId(item.artifact_id)
          if (undoTimerRef.current !== undefined) window.clearTimeout(undoTimerRef.current)
          undoTimerRef.current = window.setTimeout(() => setUndoTrashId(null), 10000)
          await refreshPool()
        } : undefined}
      />

      {sourcesOpen && selected && sourcesReport && (
        <ArtifactSourcesDrawer
          report={sourcesReport}
          artifactTitle={selected.title}
          readOnly={readOnly}
          onRebind={client.rebindSource ? async src => {
            await client.rebindSource!(threadId, selected.artifact_id, {
              previous_source_id: src.source_id,
              kind: src.kind,
              source: {
                ...(src.model_id ? { schema: 'capstone-result-projection/1.0', model_id: src.model_id, model_revision: src.latest_ref || src.model_revision, result_id: src.result_id, evidence_refs: src.evidence_refs || [] } : {}),
                ...(src.resource_id ? { resource_id: src.resource_id, version: src.latest_ref || src.version, digest: src.digest, display_label: src.display_label } : {}),
              },
            })
            await refreshPool(selected.artifact_id)
            if (client.listSources) setSourcesReport(await client.listSources(threadId, selected.artifact_id))
            setStatusMessage(`已重绑来源「${src.display_label}」`)
          } : undefined}
          onEscalateRecalculate={onSendToMainThread}
        />
      )}

      {historyOpen && selected && (
        <aside className="wb-card" aria-label="制品发布版本历史">
          <h4>发布版本历史 · {selected.title}</h4>
          {revisions.length === 0 ? <p>尚无已发布版本。</p> : (
            <ul>
              {revisions.map(rev => (
                <li key={rev.revision}>
                  <strong>v{rev.revision}</strong> · {rev.note || '无说明'} · {rev.export_format || 'oa.zip'}
                </li>
              ))}
            </ul>
          )}
        </aside>
      )}

      {/* Trusted Open Artifacts Shell needs allow-same-origin for ES modules/cookies; untrusted artifact HTML stays isolated inside the nested zero-Cookie :4901 frame. */}
      {session && (
        <iframe
          ref={iframeRef}
          title={selected?.title || '制品编辑器'}
          src={session.embed_url}
          sandbox="allow-scripts allow-same-origin allow-forms allow-downloads"
          style={{ width: '100%', height: '100%', border: 0, pointerEvents: isSplitterDragging ? 'none' : 'auto' }}
        />
      )}
    </div>
  )
}
