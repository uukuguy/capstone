import { useMemo, useState } from 'react'
import { ArrowUpRight, Folder, FolderPlus, LayoutGrid, List, Lock, MessageSquare, Pin, Search, Trash2, Unlock } from 'lucide-react'
import type { ArtifactFolderRecord, ArtifactType, InteractiveArtifactRecord } from './artifactStudioClient'

const CHANNEL_LABELS: Record<InteractiveArtifactRecord['origin_channel'], string> = {
  main_thread: '主会话',
  copilot: '副驾',
  human: '人工',
}

const ALL_TYPES: readonly ArtifactType[] = [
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

export function ArtifactDirectoryView({
  artifacts,
  folders,
  selectedId,
  readOnly = false,
  onSelect,
  onPromoteMarkdown,
  onCreateFolder,
  onDeleteFolder,
  onTogglePin,
  onToggleLock,
  onTrash,
}: {
  artifacts: readonly InteractiveArtifactRecord[]
  folders: readonly ArtifactFolderRecord[]
  selectedId: string | null
  readOnly?: boolean
  onSelect: (artifact: InteractiveArtifactRecord) => void
  onPromoteMarkdown?: (artifact: InteractiveArtifactRecord) => void
  onCreateFolder?: (name: string, parentFolderId: string | null) => void
  onDeleteFolder?: (folderId: string) => void
  onTogglePin?: (artifact: InteractiveArtifactRecord) => void
  onToggleLock?: (artifact: InteractiveArtifactRecord) => void
  onTrash?: (artifact: InteractiveArtifactRecord) => void
}) {
  const [mode, setMode] = useState<'compact' | 'full'>('compact')
  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState<'all' | ArtifactType>('all')
  const [channelFilter, setChannelFilter] = useState<'all' | InteractiveArtifactRecord['origin_channel']>('all')
  const [activeFolderId, setActiveFolderId] = useState<string | null>(null)
  const [newFolderName, setNewFolderName] = useState('')
  const [showIntermediateMd, setShowIntermediateMd] = useState(false)

  const folderById = useMemo(() => {
    const map = new Map<string, ArtifactFolderRecord>()
    for (const folder of folders) map.set(folder.folder_id, folder)
    return map
  }, [folders])

  const breadcrumbs = useMemo(() => {
    const trail: ArtifactFolderRecord[] = []
    let current = activeFolderId ? folderById.get(activeFolderId) : undefined
    const seen = new Set<string>()
    while (current && !seen.has(current.folder_id)) {
      seen.add(current.folder_id)
      trail.unshift(current)
      current = current.parent_folder_id ? folderById.get(current.parent_folder_id) : undefined
    }
    return trail
  }, [activeFolderId, folderById])

  const visibleFolders = useMemo(() => {
    if (search.trim()) return []
    return folders.filter(folder => folder.parent_folder_id === activeFolderId)
  }, [folders, activeFolderId, search])

  const { primary, intermediateMd } = useMemo(() => {
    const q = search.trim().toLowerCase()
    const filtered = artifacts.filter(item => {
      if (q) {
        const hit = item.title.toLowerCase().includes(q) || (item.source_file_name || '').toLowerCase().includes(q)
        if (!hit) return false
      } else if (mode === 'full' && activeFolderId !== null && item.folder_id !== activeFolderId) {
        return false
      }
      if (typeFilter !== 'all' && item.artifact_type !== typeFilter) return false
      if (channelFilter !== 'all' && item.origin_channel !== channelFilter) return false
      return true
    })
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
  }, [artifacts, mode, search, typeFilter, channelFilter, activeFolderId])

  const folderPathLabel = (folderId: string | null) => {
    if (!folderId) return null
    return folderById.get(folderId)?.name ?? null
  }

  return (
    <section className="wb-prod-directory capstone-artifacts-directory" aria-label="制品目录">
      <div className="wb-prod-controls">
        <div className="wb-prod-search-row">
          <div className="wb-prod-search-wrap">
            <Search size={13} aria-hidden="true" />
            <input
              type="search"
              className="wb-prod-search"
              aria-label="搜索制品"
              placeholder="检索制品标题或文件名…"
              value={search}
              onChange={event => setSearch(event.target.value)}
            />
          </div>
          <button
            type="button"
            className="wb-btn capstone-artifacts-mode-btn"
            onClick={() => setMode(current => current === 'compact' ? 'full' : 'compact')}
          >
            {mode === 'compact' ? <><LayoutGrid size={13} aria-hidden="true" /> 完整管理</> : <><List size={13} aria-hidden="true" /> 简洁版</>}
          </button>
        </div>
      </div>

      {mode === 'full' && (
        <div className="capstone-artifacts-full-controls">
          <div className="capstone-artifacts-filters">
            <select
              className="capstone-artifacts-select"
              aria-label="按制品类型筛选"
              value={typeFilter}
              onChange={event => setTypeFilter(event.target.value as 'all' | ArtifactType)}
            >
              <option value="all">全部类型 (9)</option>
              {ALL_TYPES.map(t => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
            <select
              className="capstone-artifacts-select"
              aria-label="按来源通道筛选"
              value={channelFilter}
              onChange={event => setChannelFilter(event.target.value as 'all' | InteractiveArtifactRecord['origin_channel'])}
            >
              <option value="all">全部通道</option>
              <option value="main_thread">主会话</option>
              <option value="copilot">副驾</option>
              <option value="human">人工</option>
            </select>
          </div>

          <nav className="capstone-artifacts-breadcrumbs" aria-label="逻辑目录路径">
            <button type="button" className="wb-pill-btn" onClick={() => setActiveFolderId(null)}>根目录</button>
            {breadcrumbs.map(crumb => (
              <button key={crumb.folder_id} type="button" className="wb-pill-btn" onClick={() => setActiveFolderId(crumb.folder_id)}>
                / {crumb.name}
              </button>
            ))}
          </nav>

          {!readOnly && onCreateFolder && (
            <div className="capstone-artifacts-folder-create">
              <input
                type="text"
                className="capstone-artifacts-input"
                aria-label="新建目录名称"
                placeholder="新建逻辑文件夹…"
                value={newFolderName}
                onChange={event => setNewFolderName(event.target.value)}
              />
              <button
                type="button"
                className="wb-btn"
                disabled={!newFolderName.trim()}
                onClick={() => {
                  onCreateFolder(newFolderName.trim(), activeFolderId)
                  setNewFolderName('')
                }}
              >
                <FolderPlus size={13} aria-hidden="true" /> 新建目录
              </button>
            </div>
          )}

          {visibleFolders.length > 0 && (
            <div className="wb-prod-groups" aria-label="逻辑文件夹">
              {visibleFolders.map(folder => (
                <div key={folder.folder_id} className="wb-prod-row">
                  <button type="button" className="wb-prod-item" onClick={() => setActiveFolderId(folder.folder_id)}>
                    <span className="wb-prod-item-icon"><Folder size={13} aria-hidden="true" /></span>
                    <span className="wb-prod-item-main">
                      <span className="wb-prod-item-title">{folder.name}</span>
                    </span>
                  </button>
                  {!readOnly && onDeleteFolder && (
                    <button
                      type="button"
                      className="wb-icon-btn"
                      aria-label={`解散目录 ${folder.name}`}
                      title="解散目录（内部制品上移保留）"
                      onClick={() => onDeleteFolder(folder.folder_id)}
                    >
                      <Trash2 size={12} aria-hidden="true" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {primary.length === 0 ? (
        <p className="wb-prod-empty">暂无匹配的制品条目。</p>
      ) : (
        <ul className="wb-prod-list">
          {primary.map(item => {
            const folderLabel = search.trim() ? folderPathLabel(item.folder_id) : null
            const locked = item.lifecycle_state === 'locked'
            const isSelected = item.artifact_id === selectedId
            return (
              <li key={item.artifact_id} className="wb-prod-row">
                <button
                  type="button"
                  className="wb-prod-item"
                  aria-pressed={isSelected}
                  aria-current={isSelected ? 'true' : undefined}
                  onClick={() => onSelect(item)}
                >
                  <span className="wb-prod-item-main">
                    <span className="wb-prod-item-title">{item.pinned ? '📌 ' : ''}{item.title}</span>
                    <span className="wb-prod-item-meta capstone-artifacts-item-meta">
                      <span className="wb-badge is-slate">{item.artifact_type}</span>
                      <span className="wb-badge is-slate">{CHANNEL_LABELS[item.origin_channel]}</span>
                      {folderLabel && <span className="wb-badge is-slate">{folderLabel}</span>}
                      <span>
                        {item.latest_published_rev > 0
                          ? `已发布 v${item.latest_published_rev}`
                          : `v${item.working_revision} · 草稿`}
                      </span>
                      {locked && <span className="wb-badge is-brass">已锁定</span>}
                      {item.pending_comment_count > 0 && (
                        <span><MessageSquare size={11} aria-hidden="true" /> {item.pending_comment_count}</span>
                      )}
                    </span>
                  </span>
                </button>
                {mode === 'full' && !readOnly && (
                  <div className="capstone-artifacts-item-actions">
                    {onTogglePin && (
                      <button type="button" className="wb-icon-btn" aria-label={`置顶 ${item.title}`} onClick={() => onTogglePin(item)}>
                        <Pin size={12} aria-hidden="true" />
                      </button>
                    )}
                    {onToggleLock && (
                      <button type="button" className="wb-icon-btn" aria-label={`${locked ? '解锁' : '锁定'} ${item.title}`} onClick={() => onToggleLock(item)}>
                        {locked ? <Unlock size={12} aria-hidden="true" /> : <Lock size={12} aria-hidden="true" />}
                      </button>
                    )}
                    {onTrash && (
                      <button type="button" className="wb-icon-btn" aria-label={`移入回收站 ${item.title}`} onClick={() => onTrash(item)}>
                        <Trash2 size={12} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}

      {mode === 'compact' && intermediateMd.length > 0 && (
        <details
          className="capstone-artifacts-md-fold"
          open={showIntermediateMd}
          onToggle={event => setShowIntermediateMd(event.currentTarget.open)}
        >
          <summary>过程与中间文件 ({intermediateMd.length})</summary>
          <ul className="wb-prod-list">
            {intermediateMd.map(item => (
              <li key={item.artifact_id} className="wb-prod-row">
                <button
                  type="button"
                  className="wb-prod-item"
                  aria-pressed={item.artifact_id === selectedId}
                  onClick={() => onSelect(item)}
                >
                  <span className="wb-prod-item-main">
                    <span className="wb-prod-item-title">{item.title}</span>
                    <span className="wb-prod-item-meta">
                      <span className="wb-badge is-slate">MD 草稿</span>
                    </span>
                  </span>
                </button>
                {!readOnly && onPromoteMarkdown && (
                  <button
                    type="button"
                    className="wb-btn capstone-artifacts-promote-btn"
                    onClick={() => onPromoteMarkdown(item)}
                  >
                    <ArrowUpRight size={12} aria-hidden="true" /> 转为正式制品
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
