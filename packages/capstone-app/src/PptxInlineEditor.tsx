import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Check, Redo2, Sparkles, Trash2, Undo2, X } from 'lucide-react'
import PptxPreview from './PptxPreview'
import type { PptxOutline, PptxPatch, PptxSlideOutline } from './threadProducts'
import { useUndoHistory } from './useUndoHistory'
import './ProductInlineEditor.css'

export type PptxInlineEditorProps = {
  fileName: string
  blobUrl?: string
  outline: PptxOutline
  saving: boolean
  error?: string | null
  onSave: (patch: PptxPatch, editSummary: string) => void | Promise<void>
  onCancel: () => void
  onAgentRevise?: (slideHint?: string) => void
}

export default function PptxInlineEditor({
  fileName,
  blobUrl,
  outline,
  saving,
  error,
  onSave,
  onCancel,
  onAgentRevise,
}: PptxInlineEditorProps) {
  const history = useUndoHistory<PptxSlideOutline[]>(() => structuredClone(outline.slides))
  const [selectedPos, setSelectedPos] = useState(0)
  const [summary, setSummary] = useState('')

  useEffect(() => {
    history.reset(structuredClone(outline.slides))
    setSelectedPos(0)
  }, [outline])

  const slides = history.value
  const safeSelectedPos = Math.max(0, Math.min(selectedPos, Math.max(0, slides.length - 1)))
  const activeSlide = slides[safeSelectedPos] ?? slides[0]

  const updateActiveSlide = (updater: (slide: PptxSlideOutline) => PptxSlideOutline) => {
    history.set(prev => prev.map((sl, idx) => (idx === safeSelectedPos ? updater(sl) : sl)))
  }

  const selectSlide = (pos: number) => {
    setSelectedPos(pos)
  }

  const moveSlide = (pos: number, delta: -1 | 1) => {
    const target = pos + delta
    if (target < 0 || target >= slides.length) return
    history.commit(prev => {
      const next = [...prev]
      const [moved] = next.splice(pos, 1)
      next.splice(target, 0, moved)
      return next
    })
    setSelectedPos(target)
  }

  const deleteSlide = (pos: number) => {
    if (slides.length <= 1) return
    history.commit(prev => prev.filter((_, idx) => idx !== pos))
    setSelectedPos(prev => Math.max(0, Math.min(prev, slides.length - 2)))
  }

  const handleSave = () => {
    const patch: PptxPatch = {
      slides: slides.map(sl => ({
        index: sl.index,
        title_shape_idx: sl.title_shape_idx,
        title: sl.title,
        texts: sl.texts.map(t => ({ shape_idx: t.shape_idx, paragraphs: t.paragraphs })),
        tables: sl.tables.map(tbl => ({ shape_idx: tbl.shape_idx, rows: tbl.rows })),
        notes: sl.notes,
      })),
      slide_order: slides.map(sl => sl.index),
    }
    void onSave(patch, summary.trim() || `就地修订演示文稿 ${fileName}`)
  }

  return (
    <section
      className="wb-inline-editor"
      aria-label={`轻量编辑演示文稿：${fileName}`}
      onKeyDown={event => {
        if (event.target instanceof HTMLInputElement && event.target.classList.contains('wb-inline-summary-input')) {
          return
        }
        history.handleKeyDown(event)
      }}
    >
      <div className="wb-inline-editor-bar">
        <div className="wb-inline-editor-tools">
          <button
            type="button"
            className="wb-inline-tool-btn"
            aria-label="撤销"
            title="撤销 (⌘Z / Ctrl+Z)"
            disabled={!history.canUndo}
            onClick={history.undo}
          >
            <Undo2 size={13} aria-hidden="true" />撤销
          </button>
          <button
            type="button"
            className="wb-inline-tool-btn"
            aria-label="重做"
            title="重做 (⌘⇧Z / Ctrl+Y)"
            disabled={!history.canRedo}
            onClick={history.redo}
          >
            <Redo2 size={13} aria-hidden="true" />重做
          </button>
          <span className="wb-inline-divider" aria-hidden="true" />
          <span className="wb-badge">共 {slides.length} 页</span>
          <span className="wb-inline-foot-hint">原母版、配色、字体、图表与插图将无损保留</span>
        </div>
        {onAgentRevise && activeSlide && (
          <button
            type="button"
            className="wb-inline-tool-btn"
            onClick={() => onAgentRevise(`第 ${safeSelectedPos + 1} 页「${activeSlide.title || '无标题'}」`)}
          >
            <Sparkles size={12} />让智能体修订此页
          </button>
        )}
      </div>

      <div className="wb-pptx-editor">
        <div className="wb-pptx-editor-left">
          {blobUrl && activeSlide && (
            <div className="wb-pptx-preview-box">
              <PptxPreview name={fileName} url={blobUrl} controlledPage={activeSlide.index} />
            </div>
          )}
          <ul className="wb-pptx-slide-list" aria-label="幻灯片页面列表">
            {slides.map((sl, pos) => (
              <li
                key={sl.index}
                className={`wb-pptx-slide-item${pos === safeSelectedPos ? ' is-selected' : ''}`}
                onClick={() => selectSlide(pos)}
              >
                <span className="wb-pptx-slide-num">{pos + 1}</span>
                <span className="wb-pptx-slide-title" title={sl.title || `第 ${pos + 1} 页`}>
                  {sl.title || `第 ${pos + 1} 页`}
                </span>
                <div className="wb-pptx-slide-ops" onClick={e => e.stopPropagation()}>
                  <button
                    type="button"
                    aria-label={`上移第 ${pos + 1} 页`}
                    title="上移此页"
                    disabled={pos === 0}
                    onClick={() => moveSlide(pos, -1)}
                  >
                    <ArrowUp size={12} />
                  </button>
                  <button
                    type="button"
                    aria-label={`下移第 ${pos + 1} 页`}
                    title="下移此页"
                    disabled={pos === slides.length - 1}
                    onClick={() => moveSlide(pos, 1)}
                  >
                    <ArrowDown size={12} />
                  </button>
                  <button
                    type="button"
                    aria-label={`删除第 ${pos + 1} 页`}
                    title="删除此页"
                    disabled={slides.length <= 1}
                    onClick={() => deleteSlide(pos)}
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="wb-pptx-editor-right">
          {activeSlide ? (
            <>
              <div className="wb-pptx-preserve-note">
                正在编辑第 {safeSelectedPos + 1} 页（原第 {activeSlide.index + 1} 页）。保存后将在原 PPTX 上按节点原位替换文字、表格与备注，生成新版本。
              </div>

              <div className="wb-pptx-field">
                <label htmlFor={`pptx-title-${activeSlide.index}`}>页面标题</label>
                <input
                  id={`pptx-title-${activeSlide.index}`}
                  type="text"
                  value={activeSlide.title}
                  onChange={e => {
                    const val = e.target.value
                    updateActiveSlide(sl => ({ ...sl, title: val }))
                  }}
                />
              </div>

              {activeSlide.texts.map((txt, tIdx) => (
                <div className="wb-pptx-field" key={txt.shape_idx}>
                  <label htmlFor={`pptx-text-${activeSlide.index}-${txt.shape_idx}`}>
                    {txt.name || `正文区域 ${tIdx + 1}`}（每行对应一个要点段落）
                  </label>
                  <textarea
                    id={`pptx-text-${activeSlide.index}-${txt.shape_idx}`}
                    rows={Math.max(3, Math.min(10, txt.paragraphs.length + 1))}
                    value={txt.paragraphs.join('\n')}
                    onChange={e => {
                      const nextParas = e.target.value.split('\n')
                      updateActiveSlide(sl => ({
                        ...sl,
                        texts: sl.texts.map((item, i) => (i === tIdx ? { ...item, paragraphs: nextParas } : item)),
                      }))
                    }}
                  />
                </div>
              ))}

              {activeSlide.tables.map((tbl, tblIdx) => (
                <div className="wb-pptx-field" key={tbl.shape_idx}>
                  <label>{tbl.name || `表格 ${tblIdx + 1}`}</label>
                  <div className="wb-csv-editor-wrap" style={{ padding: 0 }}>
                    <table className="wb-csv-table">
                      <tbody>
                        {tbl.rows.map((row, ri) => (
                          <tr key={ri}>
                            {row.map((cell, ci) => (
                              ri === 0 ? (
                                <th key={ci}>
                                  <input
                                    aria-label={`表格第 ${ri + 1} 行第 ${ci + 1} 列`}
                                    value={cell}
                                    onChange={e => {
                                      const val = e.target.value
                                      updateActiveSlide(sl => ({
                                        ...sl,
                                        tables: sl.tables.map((t, ti) => ti !== tblIdx ? t : {
                                          ...t,
                                          rows: t.rows.map((r, rIdx) => rIdx !== ri ? r : r.map((c, cIdx) => (cIdx === ci ? val : c))),
                                        }),
                                      }))
                                    }}
                                  />
                                </th>
                              ) : (
                                <td key={ci}>
                                  <input
                                    aria-label={`表格第 ${ri + 1} 行第 ${ci + 1} 列`}
                                    value={cell}
                                    onChange={e => {
                                      const val = e.target.value
                                      updateActiveSlide(sl => ({
                                        ...sl,
                                        tables: sl.tables.map((t, ti) => ti !== tblIdx ? t : {
                                          ...t,
                                          rows: t.rows.map((r, rIdx) => rIdx !== ri ? r : r.map((c, cIdx) => (cIdx === ci ? val : c))),
                                        }),
                                      }))
                                    }}
                                  />
                                </td>
                              )
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}

              <div className="wb-pptx-field">
                <label htmlFor={`pptx-notes-${activeSlide.index}`}>演讲者备注</label>
                <textarea
                  id={`pptx-notes-${activeSlide.index}`}
                  rows={3}
                  placeholder="补充口头讲解要点或数据口径提示…"
                  value={activeSlide.notes}
                  onChange={e => {
                    const val = e.target.value
                    updateActiveSlide(sl => ({ ...sl, notes: val }))
                  }}
                />
              </div>
            </>
          ) : (
            <p className="wb-inline-foot-hint">当前演示文稿没有可编辑页面。</p>
          )}
        </div>
      </div>

      {error && <p className="wb-inline-error" role="alert">{error}</p>}

      <div className="wb-inline-editor-foot">
        <input
          type="text"
          className="wb-inline-summary-input"
          placeholder="修订说明（选填，例如：更新第 2 页结论标题）"
          aria-label="修订说明"
          value={summary}
          onChange={e => setSummary(e.target.value)}
        />
        <span className="wb-inline-foot-hint">原版自动保留，保存后生成新版本</span>
        <div className="wb-inline-foot-actions">
          <button type="button" className="wb-btn" disabled={saving} onClick={onCancel}>
            <X size={13} />取消
          </button>
          <button type="button" className="wb-btn is-primary" disabled={saving} onClick={handleSave}>
            <Check size={13} />{saving ? '正在保存…' : '保存为新版本'}
          </button>
        </div>
      </div>
    </section>
  )
}
