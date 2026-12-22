import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { ArrowDownToLine, ArrowLeftRight, ArrowUpRight, ChevronDown, Layers, LocateFixed, PanelLeftClose, PanelLeftOpen, Pencil, Sparkles, ZoomIn, ZoomOut } from 'lucide-react'
import { applicationCapacity } from './applicationCapacity'
import { ResultProjectionCard } from './CapstoneAssistantThread'
import { NativeFileContent } from './NativeArtifactsWorkspace'
import { formatProductBytes, productBadgeLabel, ProductFormatIcon } from './ProductDirectoryRail'
import type { ConvertTargetOption } from './ProductPrintExport'
import type { RowClient } from './resultRowSelection'
import type { LocalProductSelection, ProductEntry, ProductResolution, ResultRowSelection } from './threadProducts'
import type { ResultProjection } from './threadProtocol'
import './ProductInlineEditor.css'

export type MarkdownHeading = { level: number; text: string; lineIndex: number }

export function extractMarkdownHeadings(markdown: string): MarkdownHeading[] {
  const headings: MarkdownHeading[] = []
  let inFence = false
  const lines = markdown.split(/\r?\n/)
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    if (/^\s*```/.test(line)) {
      inFence = !inFence
      continue
    }
    if (inFence) continue
    const match = line.match(/^(#{1,3})\s+(.+?)\s*#*\s*$/)
    if (match) headings.push({ level: match[1].length, text: match[2], lineIndex: i })
  }
  return headings
}

export function productSelectionReason(reason: string | null): string {
  return reason === 'record_only'
    ? '此项是执行记录，没有可引用的文件或分析结果。'
    : reason === 'input_capacity'
      ? '此项超过本轮引用容量。'
      : reason === 'product_context_unsupported'
        ? '当前执行链尚不支持此制品引用。'
        : reason === 'unsupported_media'
          ? '当前执行链尚不能读取此文件格式。'
          : '此项暂不可引用。'
}

export function ProductPreviewHeader({
  entry,
  statusLabel,
  railOpen,
  onToggleRail,
  inspectorOpen,
  onToggleInspector,
  inspectorCount,
  drawerButtonRef,
  url,
  onReference,
  onLocate,
  canEdit = false,
  editing = false,
  loadingEdit = false,
  onToggleEdit,
  convertTargets = [],
  convertingFormat = null,
  onConvert,
  onAgentRevise,
  actionNotice = null,
  actionError = null,
}: {
  entry: ProductEntry
  statusLabel: string
  railOpen: boolean
  onToggleRail: () => void
  inspectorOpen: boolean
  onToggleInspector: () => void
  inspectorCount?: number
  drawerButtonRef?: RefObject<HTMLButtonElement | null>
  url?: string
  onReference?: (entry: ProductEntry, excerpt?: { max_bytes: number }) => void
  onLocate?: (attemptId: string) => void
  canEdit?: boolean
  editing?: boolean
  loadingEdit?: boolean
  onToggleEdit?: () => void
  convertTargets?: readonly ConvertTargetOption[]
  convertingFormat?: string | null
  onConvert?: (target: ConvertTargetOption, saveAsProduct: boolean) => void
  onAgentRevise?: (entry: ProductEntry) => void
  actionNotice?: string | null
  actionError?: string | null
}) {
  const [convertMenuOpen, setConvertMenuOpen] = useState(false)
  const [saveConverted, setSaveConverted] = useState(false)
  const convertWrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!convertMenuOpen) return
    const onOutside = (event: MouseEvent) => {
      if (convertWrapRef.current && !convertWrapRef.current.contains(event.target as Node)) {
        setConvertMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', onOutside)
    return () => document.removeEventListener('mousedown', onOutside)
  }, [convertMenuOpen])

  const downloadHref = url || undefined
  const downloadName = typeof entry.source.file_name === 'string' && entry.source.file_name ? entry.source.file_name : entry.title
  const sizeText = formatProductBytes(entry.byte_size)
  const generatorTag = entry.source.generator === 'user-inline-edit/1'
    ? '人工修订'
    : entry.source.generator === 'deterministic-format-convert/1'
      ? '格式转换'
      : null
  const limitations = Array.isArray(entry.source.delivery_limitations)
    ? entry.source.delivery_limitations.filter((item): item is string => typeof item === 'string').join('\n')
    : undefined

  return (
    <>
    <div className="wb-prod-dochead">
      <div className="wb-prod-dochead-left">
        <button
          type="button"
          className="wb-icon-btn wb-rail-toggle"
          aria-label={railOpen ? '收起制品目录' : '展开制品目录'}
          title={railOpen ? '收起制品目录' : '展开制品目录'}
          aria-pressed={railOpen}
          onClick={onToggleRail}
        >
          {railOpen ? <PanelLeftClose size={15} aria-hidden="true" /> : <PanelLeftOpen size={15} aria-hidden="true" />}
        </button>
        <span className="wb-prod-docicon"><ProductFormatIcon entry={entry} size={15} /></span>
        <div className="wb-prod-doctitle-wrap">
          <h3 className="wb-prod-doctitle" title={entry.title}>{entry.title}</h3>
          <div className="wb-prod-docmeta" title={limitations}>
            <span className="wb-badge is-slate">{productBadgeLabel(entry)}</span>
            {sizeText ? <span className="wb-badge is-slate">{sizeText}</span> : null}
            {entry.ref.revision ? <span className="wb-badge">v{entry.ref.revision}</span> : null}
            {generatorTag ? <span className="wb-badge">{generatorTag}</span> : null}
            <span className={`wb-badge${entry.source_status === 'failed' ? ' is-danger' : entry.source_status === 'partial' ? ' is-brass' : ''}`}>{statusLabel}</span>
          </div>
        </div>
      </div>
      <div className="wb-prod-dochead-actions">
        {canEdit && onToggleEdit && (
          <button
            type="button"
            className={`wb-btn wb-doc-btn${editing ? ' is-primary' : ''}`}
            aria-label={editing ? '退出编辑' : '就地编辑'}
            aria-pressed={editing}
            title={editing ? '退出轻量编辑模式' : '轻量就地编辑，保存为新版本'}
            disabled={loadingEdit}
            onClick={onToggleEdit}
          >
            <Pencil size={13} aria-hidden="true" />
            <span className="wb-btn-label">{loadingEdit ? '读取中…' : editing ? '退出编辑' : '编辑'}</span>
          </button>
        )}
        {onConvert && convertTargets.length > 0 && (
          <div className="wb-convert-menu-wrap" ref={convertWrapRef}>
            <button
              type="button"
              className="wb-btn wb-doc-btn"
              aria-haspopup="menu"
              aria-expanded={convertMenuOpen}
              aria-label="格式转换与导出"
              title="转换为 Word、PPT、Excel、PDF 等常用格式"
              disabled={Boolean(convertingFormat)}
              onClick={() => setConvertMenuOpen(open => !open)}
            >
              <ArrowLeftRight size={13} aria-hidden="true" />
              <span className="wb-btn-label">{convertingFormat ? `转换 ${convertingFormat.toUpperCase()}…` : '转换'}</span>
              <ChevronDown size={12} aria-hidden="true" />
            </button>
            {convertMenuOpen && (
              <div className="wb-convert-popover" role="menu" aria-label="目标格式选择">
                <div className="wb-convert-popover-head">
                  <span>常用格式转换</span>
                </div>
                <label className="wb-convert-save-toggle">
                  <input
                    type="checkbox"
                    checked={saveConverted}
                    onChange={e => setSaveConverted(e.target.checked)}
                  />
                  <span>同时存入本会话制品目录</span>
                </label>
                {convertTargets.map(target => (
                  <button
                    key={target.format}
                    type="button"
                    role="menuitem"
                    className="wb-convert-item"
                    disabled={Boolean(convertingFormat)}
                    onClick={() => {
                      setConvertMenuOpen(false)
                      onConvert(target, saveConverted)
                    }}
                  >
                    <span className="wb-convert-item-title">{target.label}</span>
                    <span className="wb-convert-item-desc">{target.description}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {onAgentRevise && (entry.ref.origin === 'native_file' || entry.ref.origin === 'task_delivery') && (
          <button
            type="button"
            className="wb-btn wb-doc-btn"
            aria-label="让智能体修订"
            title="绑定当前制品到主会话输入框，由智能体按指令修订"
            onClick={() => onAgentRevise(entry)}
          >
            <Sparkles size={13} aria-hidden="true" />
            <span className="wb-btn-label">智能体修订</span>
          </button>
        )}
        {onReference && entry.capabilities.select && (
          <button
            type="button"
            className="wb-btn wb-doc-btn is-primary"
            aria-label="引用到下一轮"
            title="引用到下一轮"
            onClick={() => onReference(entry)}
          >
            <ArrowUpRight size={13} aria-hidden="true" />
            <span className="wb-btn-label">引用</span>
          </button>
        )}
        {onReference && !entry.capabilities.select && entry.capabilities.select_excerpt && (
          <button
            type="button"
            className="wb-btn wb-doc-btn"
            aria-label={`引用开头摘录（最多${Math.ceil(applicationCapacity('product_excerpt_bytes') / 1024)}KiB）`}
            title={`引用开头摘录（最多${Math.ceil(applicationCapacity('product_excerpt_bytes') / 1024)}KiB）`}
            onClick={() => onReference(entry, { max_bytes: applicationCapacity('product_excerpt_bytes') })}
          >
            <ArrowUpRight size={13} aria-hidden="true" />
            <span className="wb-btn-label">摘录</span>
          </button>
        )}
        {downloadHref && (
          <a
            className="wb-btn wb-doc-btn"
            aria-label="下载文件"
            title="下载文件"
            href={downloadHref}
            download={downloadName}
          >
            <ArrowDownToLine size={13} aria-hidden="true" />
            <span className="wb-btn-label">下载</span>
          </a>
        )}
        {entry.ref.attempt_id && onLocate && (
          <button
            type="button"
            className="wb-btn wb-doc-btn"
            aria-label="定位指令"
            title="定位指令"
            onClick={() => onLocate(entry.ref.attempt_id!)}
          >
            <LocateFixed size={13} aria-hidden="true" />
            <span className="wb-btn-label">定位</span>
          </button>
        )}
        <button
          ref={drawerButtonRef}
          type="button"
          className="wb-btn wb-doc-btn"
          aria-expanded={inspectorOpen}
          aria-pressed={inspectorOpen}
          aria-label="版本与来源"
          title="查看版本对照、来源依据与局部引用"
          onClick={onToggleInspector}
        >
          <Layers size={13} aria-hidden="true" />
          <span className="wb-btn-label">版本与来源</span>
          {inspectorCount ? <span className="wb-badge is-slate">{inspectorCount}</span> : null}
        </button>
      </div>
    </div>
    {actionNotice ? (
      <p className="wb-prod-status" role="status" style={{ margin: '6px 0 0', color: 'var(--wb-accent, #0f766e)' }}>
        {actionNotice}
      </p>
    ) : null}
    {actionError ? (
      <p className="wb-prod-status" role="alert" style={{ margin: '6px 0 0', color: 'var(--wb-danger, #b42318)' }}>
        {actionError}
      </p>
    ) : null}
    </>
  )
}

export function ProductPreviewBody({
  entry,
  fileName,
  previewMedia,
  text,
  textUnavailable,
  url,
  bytes,
  projection,
  record,
  viewKey = '',
  rowSelection,
  onFocusElement,
  localImageUrls,
}: {
  entry: ProductEntry
  fileName: string
  previewMedia: string
  text?: string
  textUnavailable: boolean
  url?: string
  bytes?: Uint8Array | null
  projection?: ProductResolution['projection']
  record?: ProductResolution['record']
  viewKey?: string
  rowSelection?: { client: RowClient; ref: ProductEntry['ref']; onSelect: (row: ResultRowSelection) => void }
  onFocusElement?: (projection: ResultProjection, elementId: string) => boolean | void
  localImageUrls?: Readonly<Record<string, string>>
}) {
  const proseHostRef = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(100)
  const isMarkdown = previewMedia === 'text/markdown' && typeof text === 'string' && !textUnavailable
  const isImage = previewMedia.startsWith('image/') && !!bytes
  const headings = useMemo(() => (isMarkdown && text ? extractMarkdownHeadings(text) : []), [isMarkdown, text])

  const jumpToHeading = (headingText: string) => {
    const nodes = proseHostRef.current?.querySelectorAll('h1, h2, h3') ?? []
    const target = Array.from(nodes).find(el => el.textContent?.trim() === headingText.trim())
    target?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }

  return (
    <div className="wb-prod-preview-body">
      {projection && (
        <ResultProjectionCard
          key={`result:${viewKey}`}
          projection={projection}
          onFocusElement={onFocusElement}
          rowSelection={rowSelection}
        />
      )}
      {bytes && isImage && (
        <div className="wb-prod-image-stage">
          <div className="wb-prod-zoom-bar" role="group" aria-label="图表缩放">
            <button type="button" className="wb-icon-btn" aria-label="缩小图表" title="缩小图表" onClick={() => setZoom(z => Math.max(50, z - 20))}>
              <ZoomOut size={14} aria-hidden="true" />
            </button>
            <span className="wb-prod-zoom-label">{zoom}%</span>
            <button type="button" className="wb-icon-btn" aria-label="放大图表" title="放大图表" onClick={() => setZoom(z => Math.min(200, z + 20))}>
              <ZoomIn size={14} aria-hidden="true" />
            </button>
            <button type="button" className="wb-btn" aria-label="重置缩放" onClick={() => setZoom(100)}>适应</button>
          </div>
          <div className="wb-prod-zoom-frame" style={{ width: `${zoom}%`, margin: '0 auto' }}>
            <NativeFileContent previewSize={bytes.byteLength} name={fileName} media={previewMedia} url={url} text={text} textUnavailable={textUnavailable} localImageUrls={localImageUrls} />
          </div>
        </div>
      )}
      {bytes && !isImage && isMarkdown && (
        <div className="wb-prose-frame" ref={proseHostRef}>
          {headings.length >= 3 && (
            <details className="wb-toc">
              <summary>文档大纲 ({headings.length})</summary>
              <nav aria-label="文档大纲">
                <ol className="wb-toc-list">
                  {headings.map((h, idx) => (
                    <li key={`${h.lineIndex}-${idx}`} style={{ paddingLeft: `${(h.level - 1) * 12}px` }}>
                      <button type="button" className="wb-toc-link" onClick={() => jumpToHeading(h.text)}>
                        {h.text}
                      </button>
                    </li>
                  ))}
                </ol>
              </nav>
            </details>
          )}
          <NativeFileContent previewSize={bytes.byteLength} name={fileName} media={previewMedia} url={url} text={text} textUnavailable={textUnavailable} localImageUrls={localImageUrls} />
        </div>
      )}
      {bytes && !isImage && !isMarkdown && (
        <NativeFileContent previewSize={bytes.byteLength} name={fileName} media={previewMedia} url={url} text={text} textUnavailable={textUnavailable} />
      )}
      {record && (
        <div className="wb-card">
          <p>此项是执行记录，没有文件内容。</p>
          {typeof record.instruction === 'string' && <p>{record.instruction}</p>}
          {typeof record.failure_code === 'string' && <p>记录尚未提供可读的原因说明，可查看原指令和执行详情。</p>}
        </div>
      )}
    </div>
  )
}

export type { LocalProductSelection }
