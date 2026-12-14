import { useMemo, useState } from 'react'
import { Folder, LayoutGrid, List, MessageSquare } from 'lucide-react'
import type { ArtifactFolderRecord, InteractiveArtifactRecord } from './artifactStudioClient'

export function ArtifactDirectoryView({
  artifacts,
  folders,
  selectedId,
  onSelect,
}: {
  artifacts: readonly InteractiveArtifactRecord[]
  folders: readonly ArtifactFolderRecord[]
  selectedId: string | null
  onSelect: (artifact: InteractiveArtifactRecord) => void
}) {
  const [mode, setMode] = useState<'compact' | 'full'>('compact')
  const [search, setSearch] = useState('')
  const [showIntermediateMd, setShowIntermediateMd] = useState(false)

  const { primary, intermediateMd } = useMemo(() => {
    const q = search.trim().toLowerCase()
    const filtered = artifacts.filter(item => !q || item.title.toLowerCase().includes(q) || (item.source_file_name || '').toLowerCase().includes(q))
    const main: InteractiveArtifactRecord[] = []
    const md: InteractiveArtifactRecord[] = []
    for (const item of filtered) {
      if (mode === 'compact' && item.source_file_name?.toLowerCase().endsWith('.md') && item.latest_published_rev === 0) {
        md.push(item)
      } else {
        main.push(item)
      }
    }
    return { primary: main, intermediateMd: md }
  }, [artifacts, mode, search])

  return (
    <section className="wb-prod-directory" aria-label="制品目录">
      <div className="wb-prod-controls">
        <input
          type="search"
          className="wb-prod-search"
          aria-label="搜索制品"
          placeholder="检索制品标题或文件名…"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
        <button
          type="button"
          className="wb-btn"
          onClick={() => setMode(current => current === 'compact' ? 'full' : 'compact')}
        >
          {mode === 'compact' ? <><LayoutGrid size={13} aria-hidden="true" /> 完整管理</> : <><List size={13} aria-hidden="true" /> 简洁版</>}
        </button>
      </div>

      {mode === 'full' && folders.length > 0 && (
        <div className="wb-prod-groups" aria-label="逻辑文件夹">
          {folders.map(folder => (
            <div key={folder.folder_id} className="wb-prod-row">
              <Folder size={13} aria-hidden="true" />
              <span>{folder.name}</span>
            </div>
          ))}
        </div>
      )}

      <ul className="wb-prod-list">
        {primary.map(item => (
          <li key={item.artifact_id} className="wb-prod-row">
            <button
              type="button"
              className="wb-prod-item"
              aria-pressed={item.artifact_id === selectedId}
              onClick={() => onSelect(item)}
            >
              <span className="wb-prod-item-title">{item.title}</span>
              <span className="wb-prod-item-meta">
                <span className="wb-badge is-slate">{item.artifact_type}</span>
                <span>{item.latest_published_rev > 0 ? `v${item.latest_published_rev}` : '草稿'}</span>
                {item.pending_comment_count > 0 && (
                  <span><MessageSquare size={11} aria-hidden="true" /> {item.pending_comment_count}</span>
                )}
              </span>
            </button>
          </li>
        ))}
      </ul>

      {mode === 'compact' && intermediateMd.length > 0 && (
        <details open={showIntermediateMd} onToggle={event => setShowIntermediateMd(event.currentTarget.open)}>
          <summary>过程与中间文件 ({intermediateMd.length})</summary>
          <ul className="wb-prod-list">
            {intermediateMd.map(item => (
              <li key={item.artifact_id} className="wb-prod-row">
                <button type="button" className="wb-prod-item" onClick={() => onSelect(item)}>
                  <span className="wb-prod-item-title">{item.title}</span>
                  <span className="wb-badge is-slate">MD 草稿</span>
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
