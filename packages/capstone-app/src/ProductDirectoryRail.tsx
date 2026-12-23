import { useEffect, useMemo, useState } from 'react'
import { Archive, BarChart3, Code, FileSpreadsheet, FileText, FileType2, FolderCheck, Globe, Image, Search, Table } from 'lucide-react'
import { latestProductVersions, productRefKey, type ProductEntry } from './threadProducts'
import { nativePreviewMedia } from './NativeArtifactsWorkspace'
import { officeDocumentMedia } from './officeDocumentMedia'

export type ProductCategoryFilter = 'all' | 'delivery' | 'doc' | 'table' | 'chart' | 'code' | 'record'

const FILTER_OPTIONS: readonly { id: ProductCategoryFilter; label: string }[] = [
  { id: 'all', label: '全部' },
  { id: 'delivery', label: '交付' },
  { id: 'doc', label: '文档' },
  { id: 'table', label: '表格' },
  { id: 'chart', label: '图表' },
  { id: 'code', label: '代码' },
  { id: 'record', label: '记录' },
]

export function formatProductBytes(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes) || bytes < 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) {
    const kb = bytes / 1024
    return `${Number.isInteger(kb) ? kb : kb.toFixed(1).replace(/\.0$/, '')} KB`
  }
  const mb = bytes / (1024 * 1024)
  return `${Number.isInteger(mb) ? mb : mb.toFixed(1).replace(/\.0$/, '')} MB`
}

function entryFileName(entry: ProductEntry): string {
  return typeof entry.source.file_name === 'string' && entry.source.file_name ? entry.source.file_name : entry.title
}

export function productCategoryFilter(entry: ProductEntry): Exclude<ProductCategoryFilter, 'all'> {
  if (entry.ref.origin === 'process_record') return 'record'
  if (entry.ref.origin === 'task_delivery') return 'delivery'
  if (entry.ref.origin === 'domain_result') return 'table'
  const name = entryFileName(entry).toLowerCase()
  const media = nativePreviewMedia(name, entry.media_type)
  if (media === 'text/csv' || media === 'text/tab-separated-values' || media.includes('spreadsheet') || /\.(csv|tsv|xlsx)$/i.test(name)) return 'table'
  if (media.startsWith('image/') || /\.(svg|png|jpe?g|webp)$/i.test(name)) return 'chart'
  if (/\.(py|ts|tsx|js|jsx|json|yaml|yml|sh|sql)$/i.test(name) || media === 'application/json') return 'code'
  return 'doc'
}

export function productBadgeLabel(entry: ProductEntry): string {
  if (entry.ref.origin === 'process_record') return '记录'
  if (entry.ref.origin === 'domain_result') return '计算表'
  const name = entryFileName(entry).toLowerCase()
  const extMatch = name.match(/\.([a-z0-9]{1,8})$/)
  if (extMatch) return extMatch[1].toUpperCase()
  const media = nativePreviewMedia(name, entry.media_type)
  if (media === 'text/markdown') return 'MD'
  if (media === 'text/html') return 'HTML'
  if (media === 'application/pdf') return 'PDF'
  if (officeDocumentMedia.has(media)) return 'DOCX'
  if (entry.ref.origin === 'task_delivery') return '交付'
  return 'FILE'
}

export function ProductFormatIcon({ entry, size = 14 }: { entry: ProductEntry; size?: number }) {
  const cat = productCategoryFilter(entry)
  const media = nativePreviewMedia(entryFileName(entry), entry.media_type)
  if (cat === 'delivery') return <FolderCheck size={size} aria-hidden="true" />
  if (media === 'text/html') return <Globe size={size} aria-hidden="true" />
  if (media.includes('spreadsheet')) return <FileSpreadsheet size={size} aria-hidden="true" />
  if (cat === 'table') return <Table size={size} aria-hidden="true" />
  if (cat === 'chart') return media.startsWith('image/svg') ? <BarChart3 size={size} aria-hidden="true" /> : <Image size={size} aria-hidden="true" />
  if (cat === 'code') return <Code size={size} aria-hidden="true" />
  if (cat === 'record') return <FileType2 size={size} aria-hidden="true" />
  return <FileText size={size} aria-hidden="true" />
}

export function isBundleEligible(entry: ProductEntry): boolean {
  return (entry.ref.origin === 'native_file' || entry.ref.origin === 'task_delivery') && entry.capabilities.read
}

export function filterProductEntries(
  items: readonly ProductEntry[],
  search: string,
  filter: ProductCategoryFilter,
): ProductEntry[] {
  const q = search.trim().toLowerCase()
  return items.filter(entry => {
    if (filter !== 'all' && productCategoryFilter(entry) !== filter) return false
    if (!q) return true
    const haystack = `${entry.title} ${entryFileName(entry)} ${entry.media_type} ${entry.ref.origin}`.toLowerCase()
    return haystack.includes(q)
  })
}

export function ProductDirectoryControls({
  totalCount,
  search,
  onSearchChange,
  filter,
  onFilterChange,
  multiSelect,
  onMultiSelectChange,
  bundleSupported = false,
}: {
  totalCount: number
  search: string
  onSearchChange: (next: string) => void
  filter: ProductCategoryFilter
  onFilterChange: (next: ProductCategoryFilter) => void
  multiSelect: boolean
  onMultiSelectChange: (next: boolean) => void
  bundleSupported?: boolean
}) {
  return (
    <div className="wb-prod-controls">
      <div className="wb-prod-search-row">
        <div className="wb-prod-search-wrap">
          <Search size={13} aria-hidden="true" />
          <input
            type="search"
            className="wb-prod-search"
            aria-label="搜索制品"
            placeholder="检索制品文件名…"
            value={search}
            onChange={event => onSearchChange(event.target.value)}
          />
        </div>
        {bundleSupported && (
          <button
            type="button"
            className="wb-btn"
            aria-pressed={multiSelect}
            title="选择多份文件制品打包为 ZIP 下载"
            onClick={() => onMultiSelectChange(!multiSelect)}
          >
            {multiSelect ? '完成选择' : '多选打包'}
          </button>
        )}
      </div>
      <div className="wb-prod-filter-pills" role="group" aria-label={`筛选制品 (${totalCount})`}>
        {FILTER_OPTIONS.map(opt => (
          <button
            key={opt.id}
            type="button"
            className="wb-pill-btn"
            aria-pressed={filter === opt.id}
            onClick={() => onFilterChange(opt.id)}
          >
            {opt.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export function ProductDirectoryList({
  items,
  selectedKey,
  multiSelect,
  checkedKeys,
  onToggleCheck,
  onSelect,
  emptyMessage = '没有符合当前筛选条件的制品。',
}: {
  items: readonly ProductEntry[]
  selectedKey: string
  multiSelect: boolean
  checkedKeys: ReadonlySet<string>
  onToggleCheck: (entry: ProductEntry) => void
  onSelect: (entry: ProductEntry) => void
  emptyMessage?: string
}) {
  const groups = useMemo(() => {
    const { latest } = latestProductVersions([...items])
    const latestKeys = new Set(latest.map(item => productRefKey(item.ref)))
    const deliveries: ProductEntry[] = []
    const primary: ProductEntry[] = []
    const support: ProductEntry[] = []
    const records: ProductEntry[] = []
    const history: ProductEntry[] = []

    for (const entry of items) {
      const key = productRefKey(entry.ref)
      if (!latestKeys.has(key) || entry.lineage?.is_current === false) {
        history.push(entry)
      } else if (entry.ref.origin === 'process_record') {
        records.push(entry)
      } else if (entry.ref.origin === 'task_delivery') {
        deliveries.push(entry)
      } else if (entry.source.presentation_role === 'primary') {
        primary.push(entry)
      } else {
        support.push(entry)
      }
    }

    primary.sort((a, b) => {
      const currentDiff = Number(b.lineage?.is_current === true) - Number(a.lineage?.is_current === true)
      if (currentDiff !== 0) return currentDiff
      return (b.lineage?.version_ordinal ?? 0) - (a.lineage?.version_ordinal ?? 0)
    })
    history.sort((a, b) =>
      (b.lineage?.version_ordinal ?? 0) - (a.lineage?.version_ordinal ?? 0)
      || b.ref.event_seq - a.ref.event_seq,
    )

    return [
      { id: 'primary', title: '主要制品', items: primary },
      { id: 'deliveries', title: '任务交付', items: deliveries },
      { id: 'support', title: '支撑图表与数据', items: support },
      { id: 'records', title: '过程制品与记录', items: records },
      { id: 'history', title: '历史版本', items: history },
    ].filter(group => group.items.length > 0)
  }, [items])

  const onlyHistory = groups.length === 1 && groups[0].id === 'history'
  const selectedInHistory = Boolean(
    selectedKey && groups.find(g => g.id === 'history')?.items.some(e => productRefKey(e.ref) === selectedKey),
  )
  const [historyOpen, setHistoryOpen] = useState(() => onlyHistory || selectedInHistory)

  useEffect(() => {
    if (onlyHistory || selectedInHistory) {
      setHistoryOpen(true)
    }
  }, [onlyHistory, selectedInHistory])

  if (!items.length) {
    return <p className="wb-prod-empty" role="status">{emptyMessage}</p>
  }

  const renderGroupList = (groupItems: readonly ProductEntry[], isHistory: boolean) => (
    <ul className="wb-prod-list">
      {groupItems.map(entry => {
        const key = productRefKey(entry.ref)
        const sizeText = formatProductBytes(entry.byte_size)
        const badge = productBadgeLabel(entry)
        const eligible = isBundleEligible(entry)
        const showCurrent = Boolean(entry.lineage?.is_current) && !isHistory
        const versionBadge = entry.lineage
          ? `v${entry.lineage.version_ordinal} · ${showCurrent ? '当前' : '历史'}`
          : null
        return (
          <li key={key} className="wb-prod-row">
            {multiSelect && (
              <input
                type="checkbox"
                className="wb-prod-check"
                aria-label={`选择 ${entry.title}`}
                disabled={!eligible}
                checked={checkedKeys.has(key)}
                onChange={() => onToggleCheck(entry)}
              />
            )}
            <button
              type="button"
              className="wb-prod-item"
              aria-label={`查看：${entry.title}`}
              aria-current={key === selectedKey ? 'true' : undefined}
              aria-pressed={key === selectedKey}
              onClick={() => onSelect(entry)}
            >
              <span className="wb-prod-item-icon"><ProductFormatIcon entry={entry} size={14} /></span>
              <span className="wb-prod-item-main">
                <span className="wb-prod-item-title">{entry.title}</span>
                <span className="wb-prod-item-meta">
                  <span className="wb-badge is-slate">{badge}</span>
                  {versionBadge ? (
                    <span className={showCurrent ? 'wb-badge' : 'wb-badge is-slate'}>{versionBadge}</span>
                  ) : entry.ref.revision ? (
                    <span>v{entry.ref.revision}</span>
                  ) : null}
                  {sizeText ? <span>{sizeText}</span> : null}
                </span>
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )

  return (
    <div className="wb-prod-groups">
      {groups.map(group => (
        group.id === 'history' ? (
          <details key={group.id} className="wb-prod-group wb-prod-history" open={historyOpen}>
            <summary
              className="wb-prod-group-title wb-prod-history-summary"
              onClick={event => {
                event.preventDefault()
                setHistoryOpen(open => !open)
              }}
            >
              {group.title} ({group.items.length})
            </summary>
            {historyOpen ? renderGroupList(group.items, group.id === 'history') : null}
          </details>
        ) : (
          <section key={group.id} className="wb-prod-group" aria-label={group.title}>
            <h4 className="wb-prod-group-title">{group.title} ({group.items.length})</h4>
            {renderGroupList(group.items, group.id === 'history')}
          </section>
        )
      ))}
    </div>
  )
}

export function ProductDirectoryBundleBar({
  count,
  totalBytes,
  busy,
  onBundle,
  onClear,
}: {
  count: number
  totalBytes: number
  busy: boolean
  onBundle: () => void
  onClear?: () => void
}) {
  return (
    <div className="wb-prod-bundle-bar">
      <div className="wb-prod-bundle-summary">
        <span>已选 {count} 项</span>
        {totalBytes > 0 ? <small>{formatProductBytes(totalBytes)}</small> : null}
        {onClear && count > 0 && (
          <button type="button" className="wb-prod-clear-link" onClick={onClear}>清空</button>
        )}
      </div>
      <button
        type="button"
        className="wb-btn is-primary"
        disabled={count < 1 || busy}
        onClick={onBundle}
      >
        <Archive size={13} aria-hidden="true" />
        <span>{busy ? '打包中…' : `打包下载 (${count})`}</span>
      </button>
    </div>
  )
}
