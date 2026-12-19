import { useEffect, useMemo, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Check, Code2, Columns2, Eye, Plus, Redo2, Sparkles, Trash2, Undo2, Wand2, X } from 'lucide-react'
import type { EditableProductFormat } from './ProductPrintExport'
import { isRedoShortcut, isUndoShortcut, useUndoHistory } from './useUndoHistory'
import './ProductInlineEditor.css'

export type ProductInlineEditorProps = {
  fileName: string
  format: Exclude<EditableProductFormat, 'pptx'>
  initialText: string
  saving: boolean
  error?: string | null
  onSave: (contentText: string, editSummary: string) => void | Promise<void>
  onCancel: () => void
  onAgentRevise?: () => void
}

function parseCsvRows(raw: string, delimiter: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let inQuotes = false
  const text = raw.replace(/^\uFEFF/, '')
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i]
    if (inQuotes) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"'
        i += 1
      } else if (ch === '"') {
        inQuotes = false
      } else {
        cell += ch
      }
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === delimiter) {
      row.push(cell)
      cell = ''
    } else if (ch === '\r') {
      if (text[i + 1] === '\n') i += 1
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else if (ch === '\n') {
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else {
      cell += ch
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell)
    rows.push(row)
  }
  const nonEmpty = rows.filter(r => r.some(c => c.trim().length > 0))
  if (!nonEmpty.length) return [['列 1', '列 2'], ['', '']]
  const maxCols = Math.max(...nonEmpty.map(r => r.length), 1)
  return nonEmpty.map(r => [...r, ...Array(maxCols - r.length).fill('')])
}

function serializeCsvRows(rows: string[][], delimiter: string): string {
  const quoteCell = (val: string) => {
    if (val.includes(delimiter) || val.includes('"') || val.includes('\n') || val.includes('\r')) {
      return `"${val.replace(/"/g, '""')}"`
    }
    return val
  }
  return rows.map(r => r.map(quoteCell).join(delimiter)).join('\n') + '\n'
}

function buildEditableHtmlDoc(rawHtml: string): string {
  const helperScript = `
<style data-capstone-inline-edit="1">
  [data-ce-editable="1"]:hover { outline: 1px dashed rgba(15, 118, 110, 0.45); outline-offset: 2px; cursor: text; }
  [data-ce-editable="1"]:focus { outline: 2px solid #0f766e; outline-offset: 2px; background: rgba(235, 248, 243, 0.35); border-radius: 3px; }
</style>`
  if (/<\/head>/i.test(rawHtml)) {
    return rawHtml.replace(/<\/head>/i, `${helperScript}\n</head>`)
  }
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">${helperScript}</head><body>${rawHtml}</body></html>`
}

function extractCleanHtmlFromIframe(frame: HTMLIFrameElement | null, fallbackHtml: string): string {
  const doc = frame?.contentDocument
  if (!doc || !doc.documentElement) return fallbackHtml
  const clone = doc.documentElement.cloneNode(true) as HTMLElement
  clone.querySelectorAll('style[data-capstone-inline-edit="1"]').forEach(el => el.remove())
  clone.querySelectorAll('[data-ce-editable]').forEach(el => {
    el.removeAttribute('data-ce-editable')
    el.removeAttribute('contenteditable')
  })
  return `<!doctype html>\n${clone.outerHTML}`
}

export default function ProductInlineEditor({
  fileName,
  format,
  initialText,
  saving,
  error,
  onSave,
  onCancel,
  onAgentRevise,
}: ProductInlineEditorProps) {
  const isTabular = format === 'csv' || format === 'tsv'
  const textHistory = useUndoHistory<string>(initialText)
  const csvHistory = useUndoHistory<string[][]>(() =>
    isTabular ? parseCsvRows(initialText, format === 'tsv' ? '\t' : ',') : [],
  )

  const text = textHistory.value
  const csvRows = csvHistory.value
  const canUndo = isTabular ? csvHistory.canUndo : textHistory.canUndo
  const canRedo = isTabular ? csvHistory.canRedo : textHistory.canRedo

  const [summary, setSummary] = useState('')
  const [mdMode, setMdMode] = useState<'edit' | 'split'>('split')
  const [htmlMode, setHtmlMode] = useState<'visual' | 'source'>('visual')
  // Visual HTML iframe renders from this snapshot so typing in the iframe never reloads srcDoc.
  const [visualHtmlSnapshot, setVisualHtmlSnapshot] = useState(initialText)
  const [visualSyncPending, setVisualSyncPending] = useState(false)
  const [localError, setLocalError] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const htmlFrameRef = useRef<HTMLIFrameElement>(null)
  const iframeCleanupRef = useRef<(() => void) | null>(null)
  const textRef = useRef(text)
  textRef.current = text

  useEffect(() => {
    textHistory.reset(initialText)
    setVisualHtmlSnapshot(initialText)
    setLocalError('')
    if (isTabular) {
      csvHistory.reset(parseCsvRows(initialText, format === 'tsv' ? '\t' : ','))
    }
  }, [initialText, format])

  useEffect(() => () => {
    iframeCleanupRef.current?.()
    iframeCleanupRef.current = null
  }, [])

  // When undo/redo ran while in HTML visual mode, push the restored text back into the iframe snapshot.
  useEffect(() => {
    if (!visualSyncPending) return
    setVisualSyncPending(false)
    if (format === 'html' && htmlMode === 'visual') {
      setVisualHtmlSnapshot(text)
    }
  }, [visualSyncPending, text, format, htmlMode])

  const triggerUndo = () => {
    if (isTabular) {
      csvHistory.undo()
      return
    }
    textHistory.undo()
    if (format === 'html' && htmlMode === 'visual') {
      setVisualSyncPending(true)
    }
  }

  const triggerRedo = () => {
    if (isTabular) {
      csvHistory.redo()
      return
    }
    textHistory.redo()
    if (format === 'html' && htmlMode === 'visual') {
      setVisualSyncPending(true)
    }
  }

  const triggerUndoRef = useRef(triggerUndo)
  const triggerRedoRef = useRef(triggerRedo)
  triggerUndoRef.current = triggerUndo
  triggerRedoRef.current = triggerRedo

  const jsonValidation = useMemo(() => {
    if (format !== 'json') return { ok: true, message: '' }
    try {
      JSON.parse(text)
      return { ok: true, message: 'JSON 语法有效' }
    } catch (err) {
      return { ok: false, message: err instanceof Error ? err.message : 'JSON 语法错误' }
    }
  }, [format, text])

  const insertMarkdownSnippet = (prefix: string, suffix = '', placeholder = '') => {
    const el = textareaRef.current
    if (!el) {
      textHistory.commit(prev => `${prev}${prefix}${placeholder}${suffix}`)
      return
    }
    const start = el.selectionStart ?? text.length
    const end = el.selectionEnd ?? text.length
    const selected = text.slice(start, end) || placeholder
    const next = `${text.slice(0, start)}${prefix}${selected}${suffix}${text.slice(end)}`
    textHistory.commit(next)
    requestAnimationFrame(() => {
      el.focus()
      const cursor = start + prefix.length + selected.length
      el.setSelectionRange(cursor, cursor)
    })
  }

  const handleHtmlIframeLoad = () => {
    iframeCleanupRef.current?.()
    iframeCleanupRef.current = null
    const doc = htmlFrameRef.current?.contentDocument
    if (!doc) return
    const selectors = 'h1, h2, h3, h4, p, li, th, td, figcaption, blockquote'
    doc.querySelectorAll<HTMLElement>(selectors).forEach(el => {
      if (el.children.length === 0 || !el.querySelector('table, ul, ol, div, section')) {
        el.setAttribute('contenteditable', 'true')
        el.setAttribute('data-ce-editable', '1')
      }
    })
    const onInput = () => {
      const cleaned = extractCleanHtmlFromIframe(htmlFrameRef.current, textRef.current)
      textHistory.set(cleaned)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (isUndoShortcut(event)) {
        event.preventDefault()
        triggerUndoRef.current()
      } else if (isRedoShortcut(event)) {
        event.preventDefault()
        triggerRedoRef.current()
      }
    }
    doc.addEventListener('input', onInput)
    doc.addEventListener('keydown', onKeyDown)
    iframeCleanupRef.current = () => {
      doc.removeEventListener('input', onInput)
      doc.removeEventListener('keydown', onKeyDown)
    }
  }

  const switchHtmlMode = (nextMode: 'visual' | 'source') => {
    if (nextMode === htmlMode) return
    if (htmlMode === 'visual' && nextMode === 'source') {
      const latest = extractCleanHtmlFromIframe(htmlFrameRef.current, text)
      textHistory.commit(latest)
    } else if (htmlMode === 'source' && nextMode === 'visual') {
      setVisualHtmlSnapshot(text)
    }
    setHtmlMode(nextMode)
  }

  const handleFormatJson = () => {
    try {
      const parsed = JSON.parse(text)
      textHistory.commit(JSON.stringify(parsed, null, 2) + '\n')
      setLocalError('')
    } catch {
      setLocalError('当前 JSON 存在语法错误，请修正后再格式化。')
    }
  }

  const handleSaveClick = () => {
    setLocalError('')
    if (format === 'json' && !jsonValidation.ok) {
      setLocalError(`无法保存：${jsonValidation.message}`)
      return
    }
    let outputText = text
    if (format === 'html' && htmlMode === 'visual') {
      outputText = extractCleanHtmlFromIframe(htmlFrameRef.current, text)
    } else if (isTabular) {
      outputText = serializeCsvRows(csvRows, format === 'tsv' ? '\t' : ',')
    }
    void onSave(outputText, summary.trim() || `就地编辑 ${fileName}`)
  }

  const visualHtmlDoc = useMemo(
    () => (format === 'html' ? buildEditableHtmlDoc(visualHtmlSnapshot) : ''),
    [format, visualHtmlSnapshot],
  )

  return (
    <section
      className="wb-inline-editor"
      aria-label={`轻量编辑：${fileName}`}
      onKeyDown={event => {
        if (event.target instanceof HTMLInputElement && event.target.classList.contains('wb-inline-summary-input')) {
          return
        }
        if (isUndoShortcut(event)) {
          event.preventDefault()
          triggerUndo()
        } else if (isRedoShortcut(event)) {
          event.preventDefault()
          triggerRedo()
        }
      }}
    >
      <div className="wb-inline-editor-bar">
        <div className="wb-inline-editor-tools">
          <button
            type="button"
            className="wb-inline-tool-btn"
            aria-label="撤销"
            title="撤销 (⌘Z / Ctrl+Z)"
            disabled={!canUndo}
            onClick={triggerUndo}
          >
            <Undo2 size={13} aria-hidden="true" />撤销
          </button>
          <button
            type="button"
            className="wb-inline-tool-btn"
            aria-label="重做"
            title="重做 (⌘⇧Z / Ctrl+Y)"
            disabled={!canRedo}
            onClick={triggerRedo}
          >
            <Redo2 size={13} aria-hidden="true" />重做
          </button>
          <span className="wb-inline-divider" aria-hidden="true" />
          {format === 'md' && (
            <>
              <button type="button" className="wb-inline-tool-btn" onClick={() => insertMarkdownSnippet('\n# ', '', '一级标题')}>H1</button>
              <button type="button" className="wb-inline-tool-btn" onClick={() => insertMarkdownSnippet('\n## ', '', '二级标题')}>H2</button>
              <button type="button" className="wb-inline-tool-btn" onClick={() => insertMarkdownSnippet('**', '**', '加粗文本')}>加粗</button>
              <button type="button" className="wb-inline-tool-btn" onClick={() => insertMarkdownSnippet('\n- ', '', '要点内容')}>列表</button>
              <button
                type="button"
                className="wb-inline-tool-btn"
                onClick={() => insertMarkdownSnippet('\n| 指标 | 数值 | 单位 |\n| --- | --- | --- |\n| 示例 | 0 | MW |\n')}
              >
                表格
              </button>
              <div className="wb-inline-seg" role="group" aria-label="Markdown 编辑视图">
                <button type="button" className={mdMode === 'edit' ? 'is-active' : ''} onClick={() => setMdMode('edit')}>
                  <Code2 size={12} style={{ marginRight: 3, verticalAlign: -2 }} />纯编辑
                </button>
                <button type="button" className={mdMode === 'split' ? 'is-active' : ''} onClick={() => setMdMode('split')}>
                  <Columns2 size={12} style={{ marginRight: 3, verticalAlign: -2 }} />分栏预览
                </button>
              </div>
            </>
          )}
          {format === 'html' && (
            <>
              <div className="wb-inline-seg" role="group" aria-label="HTML 编辑模式">
                <button type="button" className={htmlMode === 'visual' ? 'is-active' : ''} onClick={() => switchHtmlMode('visual')}>
                  <Eye size={12} style={{ marginRight: 3, verticalAlign: -2 }} />直接改文字
                </button>
                <button type="button" className={htmlMode === 'source' ? 'is-active' : ''} onClick={() => switchHtmlMode('source')}>
                  <Code2 size={12} style={{ marginRight: 3, verticalAlign: -2 }} />源码微调
                </button>
              </div>
              {htmlMode === 'visual' && (
                <span className="wb-inline-foot-hint">点击页面中的标题、段落或表格单元格即可直接改字，保留全部排版样式</span>
              )}
            </>
          )}
          {isTabular && (
            <button
              type="button"
              className="wb-inline-tool-btn"
              onClick={() => csvHistory.commit(prev => [...prev, Array(prev[0]?.length || 2).fill('')])}
            >
              <Plus size={13} />新增行
            </button>
          )}
          {format === 'json' && (
            <>
              <button type="button" className="wb-inline-tool-btn" onClick={handleFormatJson}>
                <Wand2 size={12} />格式化
              </button>
              <span className="wb-inline-foot-hint" style={{ color: jsonValidation.ok ? '#156a52' : '#b42318' }}>
                {jsonValidation.message}
              </span>
            </>
          )}
          {format === 'txt' && (
            <span className="wb-inline-foot-hint">纯文本轻量编辑</span>
          )}
        </div>
        {onAgentRevise && (
          <button type="button" className="wb-inline-tool-btn" onClick={onAgentRevise} title="交给主会话智能体进行结构化重写或深化">
            <Sparkles size={12} />让智能体修订
          </button>
        )}
      </div>

      <div className="wb-inline-editor-body">
        {format === 'md' && (
          mdMode === 'split' ? (
            <div className="wb-inline-split">
              <textarea
                ref={textareaRef}
                className="wb-inline-textarea"
                aria-label="Markdown 编辑器"
                value={text}
                onChange={e => textHistory.set(e.target.value)}
              />
              <div className="wb-inline-md-preview" aria-label="Markdown 实时预览">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
              </div>
            </div>
          ) : (
            <textarea
              ref={textareaRef}
              className="wb-inline-textarea"
              aria-label="Markdown 编辑器"
              value={text}
              onChange={e => textHistory.set(e.target.value)}
            />
          )
        )}

        {format === 'html' && (
          htmlMode === 'visual' ? (
            <iframe
              ref={htmlFrameRef}
              className="wb-inline-html-frame"
              title={`直接编辑：${fileName}`}
              sandbox="allow-same-origin"
              srcDoc={visualHtmlDoc}
              onLoad={handleHtmlIframeLoad}
            />
          ) : (
            <textarea
              className="wb-inline-textarea"
              aria-label="HTML 源码编辑器"
              value={text}
              onChange={e => textHistory.set(e.target.value)}
            />
          )
        )}

        {isTabular && (
          <div className="wb-csv-editor-wrap">
            <table className="wb-csv-table" aria-label="表格数据编辑器">
              <thead>
                <tr>
                  {(csvRows[0] || []).map((col, ci) => (
                    <th key={ci}>
                      <input
                        aria-label={`表头第 ${ci + 1} 列`}
                        value={col}
                        onChange={e => {
                          const val = e.target.value
                          csvHistory.set(prev => prev.map((r, ri) => (ri === 0 ? r.map((c, idx) => (idx === ci ? val : c)) : r)))
                        }}
                      />
                    </th>
                  ))}
                  <th className="wb-csv-row-act" aria-label="操作" />
                </tr>
              </thead>
              <tbody>
                {csvRows.slice(1).map((row, rOffset) => {
                  const ri = rOffset + 1
                  return (
                    <tr key={ri}>
                      {row.map((cell, ci) => (
                        <td key={ci}>
                          <input
                            aria-label={`第 ${ri} 行第 ${ci + 1} 列`}
                            value={cell}
                            onChange={e => {
                              const val = e.target.value
                              csvHistory.set(prev => prev.map((r, rowIdx) => (rowIdx === ri ? r.map((c, colIdx) => (colIdx === ci ? val : c)) : r)))
                            }}
                          />
                        </td>
                      ))}
                      <td className="wb-csv-row-act">
                        <button
                          type="button"
                          className="wb-icon-btn"
                          aria-label={`删除第 ${ri} 行`}
                          title="删除此行"
                          onClick={() => csvHistory.commit(prev => (prev.length > 2 ? prev.filter((_, idx) => idx !== ri) : prev))}
                        >
                          <Trash2 size={13} />
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {(format === 'json' || format === 'txt') && (
          <textarea
            className="wb-inline-textarea"
            aria-label={format === 'json' ? 'JSON 编辑器' : '文本编辑器'}
            value={text}
            onChange={e => textHistory.set(e.target.value)}
          />
        )}
      </div>

      {(localError || error) && (
        <p className="wb-inline-error" role="alert">{localError || error}</p>
      )}

      <div className="wb-inline-editor-foot">
        <input
          type="text"
          className="wb-inline-summary-input"
          placeholder="修订说明（选填，例如：修正结论措辞）"
          aria-label="修订说明"
          value={summary}
          onChange={e => setSummary(e.target.value)}
        />
        <span className="wb-inline-foot-hint">原版自动保留，保存后生成新版本</span>
        <div className="wb-inline-foot-actions">
          <button type="button" className="wb-btn" disabled={saving} onClick={onCancel}>
            <X size={13} />取消
          </button>
          <button type="button" className="wb-btn is-primary" disabled={saving || (format === 'json' && !jsonValidation.ok)} onClick={handleSaveClick}>
            <Check size={13} />{saving ? '正在保存…' : '保存为新版本'}
          </button>
        </div>
      </div>
    </section>
  )
}
