import { useState, type ReactNode } from 'react'
import {
  Box,
  Compass,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  FolderKanban,
  Layers,
  Server,
  Trash2,
  X,
} from 'lucide-react'
import WorkbenchShell from './WorkbenchShell'
import type { ContextChoice, InputCatalog, InputDraft } from './threadInput'
import type { AlignmentCard } from './alignmentCheckpoint'
import { productRefKey, type ContextProductRef, type ProductRef } from './threadProducts'
import './instructionContext.css'

export type ContextLens = 'task' | 'model'
export type ContextEntrySource = 'tab' | 'composer_indicator' | 'trace_icon'

/** Maps UI click origins to the default Context Workbench lens. */
export function resolveContextEntryLens(entry: ContextEntrySource): ContextLens {
  return entry === 'tab' ? 'task' : 'model'
}

function formatBytes(size?: number): string | null {
  if (typeof size !== 'number' || !Number.isFinite(size) || size < 0) return null
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function productOriginLabel(origin: ProductRef['origin']): string {
  switch (origin) {
    case 'native_file':
      return '工作区文件'
    case 'task_delivery':
      return '任务交付物'
    case 'domain_result':
      return '仿真/专业结果'
    case 'process_record':
      return '过程记录'
  }
}

function productSelectionSummary(item: ContextProductRef): string {
  if (item.local_selection) return `片段 ${item.local_selection.block_id}`
  if (item.row_selection) return `${item.row_selection.row_ids.length} 行记录`
  if (item.excerpt) return `摘要 ≤ ${item.excerpt.max_bytes} B`
  return '整份引用'
}

function runtimeModeLabel(mode?: InputDraft['mode']): string {
  if (!mode) return '未设置'
  if (mode === 'pi_reference') return '通用工作区 (Pi)'
  if (mode === 'capstone') return '规范域分析'
  return String(mode)
}

/** Dual-lens Context Workbench hosting Task Context (business & composer state) and Model Request Context. */
export default function ContextWorkbench({
  lens,
  onLensChange,
  catalog,
  draft,
  onDraftChange,
  onRemoveMaterial,
  onOpenProductRef,
  composerDisabled = false,
  taskContext,
  modelContext,
  topbarExtra,
  alignmentCards,
}: {
  lens: ContextLens
  onLensChange: (lens: ContextLens) => void
  catalog?: InputCatalog
  draft?: InputDraft
  onDraftChange?: (next: InputDraft) => void
  onRemoveMaterial?: (materialId: string) => void
  onOpenProductRef?: (ref: ProductRef) => void
  composerDisabled?: boolean
  taskContext: ReactNode
  modelContext: ReactNode
  topbarExtra?: ReactNode
  alignmentCards?: {
    enabled: boolean
    list: () => Promise<AlignmentCard[]>
    remove: (cardId: string) => Promise<void>
  }
}) {
  const [cardsOpen, setCardsOpen] = useState(false)
  const [cards, setCards] = useState<AlignmentCard[]>([])
  const [cardsLoading, setCardsLoading] = useState(false)
  const [cardsError, setCardsError] = useState<string | null>(null)
  const [deletingCardId, setDeletingCardId] = useState<string | null>(null)

  const loadCards = async () => {
    if (!alignmentCards?.enabled) return
    setCardsLoading(true)
    setCardsError(null)
    try {
      setCards(await alignmentCards.list())
    } catch (error) {
      setCardsError(error instanceof Error && error.message ? error.message : '无法读取口径记忆。')
    } finally {
      setCardsLoading(false)
    }
  }

  const deleteCard = async (cardId: string) => {
    if (!alignmentCards?.enabled) return
    setDeletingCardId(cardId)
    setCardsError(null)
    try {
      await alignmentCards.remove(cardId)
      setCards(current => current.filter(item => item.card_id !== cardId))
    } catch (error) {
      setCardsError(error instanceof Error && error.message ? error.message : '删除口径卡失败。')
    } finally {
      setDeletingCardId(null)
    }
  }
  const canEditDraft = Boolean(draft && onDraftChange && !composerDisabled)
  const materials = catalog?.materials ?? []
  const effectiveMaterialRefs = draft?.material_refs ?? materials.map(item => item.material_id)
  const selectedMaterials = new Set(effectiveMaterialRefs)
  const includedObjects = new Set(draft?.context.include_refs ?? [])
  const excludedObjects = new Set(draft?.context.exclude_refs ?? [])
  const productRefs = draft?.context_product_refs ?? []
  const objects = catalog?.objects ?? []
  const gateway = catalog?.data_gateway
  const activeProfileId = draft?.llm_profile_id ?? catalog?.llm_profiles?.default_profile_id
  const activeProfile = catalog?.llm_profiles?.profiles.find(p => p.id === activeProfileId)

  const toggleMaterial = (materialId: string, checked: boolean) => {
    if (!draft || !onDraftChange || composerDisabled) return
    const nextRefs = checked
      ? [...new Set([...effectiveMaterialRefs, materialId])]
      : effectiveMaterialRefs.filter(id => id !== materialId)
    onDraftChange({ ...draft, material_refs: nextRefs })
  }

  const setObjectState = (objectId: string, mode: 'auto' | 'include' | 'exclude') => {
    if (!draft || !onDraftChange || composerDisabled) return
    const include_refs = draft.context.include_refs.filter(id => id !== objectId)
    const exclude_refs = draft.context.exclude_refs.filter(id => id !== objectId)
    const nextContext: ContextChoice = {
      include_refs: mode === 'include' ? [...include_refs, objectId] : include_refs,
      exclude_refs: mode === 'exclude' ? [...exclude_refs, objectId] : exclude_refs,
    }
    onDraftChange({ ...draft, context: nextContext })
  }

  const removeProductRef = (target: ContextProductRef) => {
    if (!draft || !onDraftChange || composerDisabled) return
    const key = productRefKey(target.ref)
    const remaining = (draft.context_product_refs ?? []).filter(item => productRefKey(item.ref) !== key)
    onDraftChange({
      ...draft,
      context_product_refs: remaining.length ? remaining : undefined,
    })
  }

  return (
    <WorkbenchShell
      ariaLabel="上下文双视角工作台"
      topbar={
        <>
          <div className="ctx-seg-switch" role="tablist" aria-label="上下文观察视角">
            <button
              type="button"
              role="tab"
              aria-selected={lens === 'task'}
              className="ctx-seg-btn"
              onClick={() => onLensChange('task')}
            >
              <FolderKanban size={13} aria-hidden="true" style={{ marginRight: 5, verticalAlign: '-2px' }} />
              任务上下文
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={lens === 'model'}
              className="ctx-seg-btn"
              onClick={() => onLensChange('model')}
            >
              <Layers size={13} aria-hidden="true" style={{ marginRight: 5, verticalAlign: '-2px' }} />
              模型请求
            </button>
          </div>
          {topbarExtra}
        </>
      }
    >
      <div className="wb-inspector-body">
        <div className="ctx-workbench-stack">
          {lens === 'task' ? (
            <>
              <section className="wb-card" aria-label="当前组装输入">
                <div className="wb-card-title">
                  <span>当前组装输入（下轮发送生效）</span>
                  <span className="wb-badge is-slate">
                    {materials.length} 资料 · {productRefs.length} 引用成果
                  </span>
                </div>

                <div className="ctx-input-section-grid">
                  <div>
                    <div className="wb-card-title" style={{ marginBottom: 4 }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                        <FileText size={13} aria-hidden="true" />
                        已挂载资料
                      </span>
                    </div>
                    {materials.length === 0 ? (
                      <p style={{ margin: 0, color: 'var(--wb-muted)' }}>当前会话尚未挂载上传资料。</p>
                    ) : (
                      materials.map(item => {
                        const checked = selectedMaterials.has(item.material_id)
                        const sizeLabel = formatBytes(item.size_bytes)
                        return (
                          <div className="ctx-material-row" key={item.material_id}>
                            <label>
                              <input
                                type="checkbox"
                                checked={checked}
                                disabled={!canEditDraft}
                                aria-label={`读取资料 ${item.display_name}`}
                                onChange={event => toggleMaterial(item.material_id, event.target.checked)}
                              />
                              <span style={{ overflowWrap: 'anywhere' }}>{item.display_name}</span>
                              {sizeLabel && <span className="wb-badge is-slate">{sizeLabel}</span>}
                            </label>
                            {onRemoveMaterial && (
                              <button
                                type="button"
                                className="wb-btn"
                                disabled={composerDisabled}
                                aria-label={`移除资料 ${item.display_name}`}
                                onClick={() => onRemoveMaterial(item.material_id)}
                              >
                                <Trash2 size={12} aria-hidden="true" />
                                移除
                              </button>
                            )}
                          </div>
                        )
                      })
                    )}
                  </div>

                  <div>
                    <div className="wb-card-title" style={{ marginBottom: 4 }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                        <Box size={13} aria-hidden="true" />
                        模型对象范围
                      </span>
                    </div>
                    {objects.length === 0 ? (
                      <p style={{ margin: 0, color: 'var(--wb-muted)' }}>当前会话无可切换的模型对象。</p>
                    ) : (
                      objects.map(obj => {
                        const state: 'auto' | 'include' | 'exclude' = includedObjects.has(obj.object_id)
                          ? 'include'
                          : excludedObjects.has(obj.object_id)
                            ? 'exclude'
                            : 'auto'
                        return (
                          <div className="ctx-object-row" key={obj.object_id}>
                            <div style={{ minWidth: 0 }}>
                              <strong>{obj.model_id}</strong>{' '}
                              <span className="wb-badge is-slate">{obj.implementation_family}</span>
                            </div>
                            <div style={{ display: 'inline-flex', gap: 4 }}>
                              <button
                                type="button"
                                className="wb-btn"
                                disabled={!canEditDraft}
                                aria-pressed={state === 'auto'}
                                aria-label={`自动选择模型对象 ${obj.model_id}`}
                                onClick={() => setObjectState(obj.object_id, 'auto')}
                              >
                                自动
                              </button>
                              <button
                                type="button"
                                className="wb-btn"
                                disabled={!canEditDraft}
                                aria-pressed={state === 'include'}
                                aria-label={`包含模型对象 ${obj.model_id}`}
                                onClick={() => setObjectState(obj.object_id, 'include')}
                              >
                                包含
                              </button>
                              <button
                                type="button"
                                className="wb-btn"
                                disabled={!canEditDraft}
                                aria-pressed={state === 'exclude'}
                                aria-label={`排除模型对象 ${obj.model_id}`}
                                onClick={() => setObjectState(obj.object_id, 'exclude')}
                              >
                                排除
                              </button>
                            </div>
                          </div>
                        )
                      })
                    )}
                  </div>

                  <div>
                    <div className="wb-card-title" style={{ marginBottom: 4 }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                        <Database size={13} aria-hidden="true" />
                        引用的历史成果
                      </span>
                    </div>
                    {productRefs.length === 0 ? (
                      <p style={{ margin: 0, color: 'var(--wb-muted)' }}>当前未引用任何历史成果片段或表格行。</p>
                    ) : (
                      productRefs.map(item => (
                        <div className="ctx-material-row" key={productRefKey(item.ref)}>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <strong style={{ overflowWrap: 'anywhere' }}>{item.ref.product_id}</strong>{' '}
                            <span className="wb-badge is-slate">{productOriginLabel(item.ref.origin)}</span>{' '}
                            <span className="wb-badge is-brass">{productSelectionSummary(item)}</span>
                          </div>
                          <div style={{ display: 'inline-flex', gap: 4 }}>
                            {onOpenProductRef && (
                              <button
                                type="button"
                                className="wb-btn"
                                aria-label={`查看引用成果 ${item.ref.product_id}`}
                                onClick={() => onOpenProductRef(item.ref)}
                              >
                                <ExternalLink size={12} aria-hidden="true" />
                                在成果栏打开
                              </button>
                            )}
                            {canEditDraft && (
                              <button
                                type="button"
                                className="wb-btn"
                                aria-label={`取消引用 ${item.ref.product_id}`}
                                onClick={() => removeProductRef(item)}
                              >
                                <X size={12} aria-hidden="true" />
                                移除
                              </button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </section>

              <section className="wb-card" aria-label="运行环境摘要">
                <div className="wb-card-title">
                  <span>运行环境摘要（只读）</span>
                  <span className={`wb-badge${gateway?.available ? '' : ' is-slate'}`}>
                    {gateway ? (gateway.available ? '网关已连接' : '网关未连接') : '未配置网关'}
                  </span>
                </div>
                <dl className="ctx-env-dl">
                  <div>
                    <dt>
                      <Server size={11} aria-hidden="true" style={{ marginRight: 4, verticalAlign: '-1px' }} />
                      数据网关
                    </dt>
                    <dd>
                      {gateway
                        ? `${gateway.connection_name || gateway.instance_name || '已配置实例'}${gateway.data_source_label ? ` · ${gateway.data_source_label}` : ''}`
                        : '当前工作区未挂载外部数据网关'}
                    </dd>
                  </div>
                  <div>
                    <dt>
                      <Cpu size={11} aria-hidden="true" style={{ marginRight: 4, verticalAlign: '-1px' }} />
                      模型配置
                    </dt>
                    <dd>
                      {activeProfile
                        ? `${activeProfile.label} (${activeProfile.model})`
                        : activeProfileId || '默认服务端配置'}
                    </dd>
                  </div>
                  <div>
                    <dt>执行模式</dt>
                    <dd>
                      {runtimeModeLabel(draft?.mode)}
                      {draft?.skill ? ` · 技能 ${draft.skill.id}` : ''}
                    </dd>
                  </div>
                </dl>
              </section>

              {alignmentCards?.enabled && (
                <details
                  className="ctx-alignment-section"
                  open={cardsOpen}
                  onToggle={event => {
                    const nextOpen = event.currentTarget.open
                    setCardsOpen(nextOpen)
                    if (nextOpen) void loadCards()
                  }}
                >
                  <summary className="ctx-alignment-summary">
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <Compass size={14} aria-hidden="true" />
                      <span>工作空间口径记忆</span>
                    </span>
                    <span className="wb-badge is-slate">{cards.length ? `${cards.length} 项` : '展开查看'}</span>
                  </summary>
                  <div className="ctx-alignment-cards">
                    {cardsLoading && <p style={{ margin: 0, fontSize: 12, color: 'var(--wb-muted)' }}>正在加载口径卡…</p>}
                    {cardsError && <p role="alert" style={{ margin: 0, fontSize: 12, color: '#8f2d24' }}>{cardsError}</p>}
                    {!cardsLoading && !cardsError && cards.length === 0 && (
                      <p style={{ margin: 0, fontSize: 12, color: 'var(--wb-muted)' }}>
                        暂无已保存的口径卡。在「协作对齐」确认卡勾选记住口径后将显示在此处。
                      </p>
                    )}
                    {cards.map(card => (
                      <div className="ctx-alignment-card-row" key={card.card_id}>
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ fontWeight: 600 }}>{card.intent_summary}</div>
                          <div className="ctx-alignment-card-meta">
                            {card.decisions.map(d => `${d.title}=${d.choice_labels.join('、')}`).join(' · ')}
                            {` · 命中 ${card.hit_count} 次`}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="ctx-alignment-card-delete"
                          aria-label="删除口径卡"
                          title="删除口径卡"
                          disabled={deletingCardId === card.card_id}
                          onClick={() => void deleteCard(card.card_id)}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                        </button>
                      </div>
                    ))}
                  </div>
                </details>
              )}

              {taskContext}
            </>
          ) : (
            modelContext
          )}
        </div>
      </div>
    </WorkbenchShell>
  )
}
