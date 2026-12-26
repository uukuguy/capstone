import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, BookOpen, Check, ChevronDown, Copy, Download, Pin, RefreshCw, ShieldAlert, Sparkles, Trash2 } from 'lucide-react'
import GatewayMap from './GatewayMap'
import type {
  GatewayDossierQuirk,
  GatewayDossierRecipe,
  GatewayInstanceDossierResponse,
  HttpThreadTransport,
} from './threadHttpTransport'
import type { GatewayConnectionEntry } from './gatewayConnectionTypes'
import './GatewayInstanceDossier.css'

type DossierTab = 'atlas' | 'recipes' | 'quirks' | 'profile'

function formatTime(value?: string): string {
  if (!value) return '暂无记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function quirkTypeLabel(kind: string): string {
  switch (kind) {
    case 'table_mismatch': return '目录表不一致'
    case 'binding_resolution': return '绑定解析特征'
    case 'unit_convention': return '量纲约定'
    case 'time_grain': return '采样与窗口'
    case 'pitfall': return '避坑记录'
    default: return '数据特征'
  }
}

export default function GatewayInstanceDossier({
  transport,
  entry,
  sessionTitles,
  readOnly = false,
  onClose,
  onOpenSession,
}: {
  transport: HttpThreadTransport
  entry: GatewayConnectionEntry
  sessionTitles?: ReadonlyMap<string, string>
  readOnly?: boolean
  onClose: () => void
  onOpenSession?: (threadId: string) => void
}) {
  const connectionId = entry.id
  const instanceId = entry.identity?.instance_id || entry.id
  const catalogRevision = entry.contract?.revision
  const label = entry.label || entry.identity?.instance_name || entry.url

  const [tab, setTab] = useState<DossierTab>('atlas')
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [atlasFilter, setAtlasFilter] = useState('')
  const [atlasExploredOnly, setAtlasExploredOnly] = useState(false)
  const [showWorkspaceTypes, setShowWorkspaceTypes] = useState(false)
  const [dossier, setDossier] = useState<GatewayInstanceDossierResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [editingNote, setEditingNote] = useState<{ kind: 'recipe' | 'quirk'; id: string; text: string } | null>(null)
  const [proposalBanner, setProposalBanner] = useState<{ title: string; json: string } | null>(null)
  const [copiedProposal, setCopiedProposal] = useState(false)

  const loadDossier = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setError('')
    try {
      const data = await transport.gatewayKnowledgeDossier(connectionId, instanceId, catalogRevision, signal)
      if (!signal?.aborted) setDossier(data)
    } catch {
      if (!signal?.aborted) setError('暂时无法读取实例数据认知档案，请稍后重试。')
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [transport, connectionId, instanceId, catalogRevision])

  useEffect(() => {
    const controller = new AbortController()
    void loadDossier(controller.signal)
    return () => controller.abort()
  }, [loadDossier])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !editingNote) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, editingNote])

  const togglePin = async (kind: 'recipe' | 'quirk', item: GatewayDossierRecipe | GatewayDossierQuirk) => {
    if (readOnly || busyId) return
    setBusyId(item.id)
    try {
      await transport.patchGatewayDossierItem(kind, item.id, connectionId, instanceId, { pinned: !item.pinned })
      await loadDossier()
    } catch {
      setError('置顶状态更新失败。')
    } finally {
      setBusyId(null)
    }
  }

  const saveNote = async () => {
    if (!editingNote || readOnly || busyId) return
    setBusyId(editingNote.id)
    try {
      await transport.patchGatewayDossierItem(
        editingNote.kind,
        editingNote.id,
        connectionId,
        instanceId,
        { user_note: editingNote.text.trim() || null },
      )
      setEditingNote(null)
      await loadDossier()
    } catch {
      setError('备注保存失败。')
    } finally {
      setBusyId(null)
    }
  }

  const removeItem = async (kind: 'recipe' | 'quirk', id: string) => {
    if (readOnly || busyId) return
    setBusyId(id)
    try {
      await transport.deleteGatewayDossierItem(kind, id, connectionId, instanceId)
      await loadDossier()
    } catch {
      setError('删除失败，请重试。')
    } finally {
      setBusyId(null)
    }
  }

  const removeCard = async (cardId: string) => {
    if (readOnly || busyId) return
    setBusyId(cardId)
    try {
      await transport.deleteWorkspaceAlignmentCard(cardId, connectionId, instanceId)
      await loadDossier()
    } catch {
      setError('口径卡删除失败，请重试。')
    } finally {
      setBusyId(null)
    }
  }

  const exportProposal = async (recipe: GatewayDossierRecipe) => {
    if (busyId) return
    setBusyId(recipe.id)
    setError('')
    try {
      const proposal = await transport.exportRecipeSliceViewProposal(recipe.id, connectionId, instanceId, catalogRevision)
      setProposalBanner({ title: recipe.title, json: JSON.stringify(proposal, null, 2) })
      setCopiedProposal(false)
    } catch {
      setError('切片视图提案导出失败。')
    } finally {
      setBusyId(null)
    }
  }

  const downloadProposal = () => {
    if (!proposalBanner) return
    const blob = new Blob([proposalBanner.json], { type: 'application/json;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `slice-view-proposal-${instanceId}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const copyProposal = async () => {
    if (!proposalBanner) return
    try {
      await navigator.clipboard.writeText(proposalBanner.json)
      setCopiedProposal(true)
    } catch {
      setError('剪贴板写入失败，请改用下载 JSON。')
    }
  }

  const summary = dossier?.summary
  const directoryAvailable = dossier?.atlas?.directory_available === true
  const recipes = dossier?.recipes ?? []
  const quirks = dossier?.quirks ?? []
  const cards = dossier?.cards ?? []

  return (
    <section className="gid-root" aria-label={`实例数据认知中心：${label}`}>
      <header className="gid-topbar">
        <div className="gid-topbar-left">
          <button type="button" className="gid-back-btn" onClick={onClose}>
            <ArrowLeft size={14} aria-hidden="true" />
            <span>返回会话</span>
          </button>
          <span className="gid-topbar-badge">实例数据认知中心</span>
          <h1 className="gid-topbar-title">{label}</h1>
          <span className={`gid-status-dot is-${entry.status}`} title={entry.status === 'connected' ? '已连接' : '未连通（本地缓存）'} />
          <span className="gid-topbar-stats" aria-label="认知统计">
            {summary?.objects ?? 0} 对象 · {summary?.metrics ?? 0} 指标 · {summary?.recipes ?? 0} 配方 · {(summary?.cards ?? 0) + (summary?.quirks ?? 0)} 口径与特征
          </span>
        </div>
        <div className="gid-topbar-actions">
          <button
            type="button"
            className={`gid-action-btn${detailsOpen ? ' is-active' : ''}`}
            aria-expanded={detailsOpen}
            aria-label={detailsOpen ? '收起实例详情' : '展开实例详情'}
            onClick={() => setDetailsOpen(prev => !prev)}
          >
            <span>详情</span>
            <ChevronDown size={13} className={detailsOpen ? 'is-rotated' : ''} aria-hidden="true" />
          </button>
          <button type="button" className="gid-action-btn" disabled={loading} onClick={() => void loadDossier()}>
            <RefreshCw size={13} className={loading ? 'is-spinning' : ''} aria-hidden="true" />
            <span>刷新</span>
          </button>
        </div>
      </header>

      {detailsOpen && (
        <section className="gid-details-drawer" aria-label="网关实例详情">
          <div className="gid-details-meta">
            <span className={`gid-pill ${entry.status === 'connected' ? 'is-verified' : 'is-gap'}`}>
              {entry.status === 'connected' ? '已连接' : '未连通（本地缓存）'}
            </span>
            {dossier?.instance_profile?.active_source && (
              <span className="gid-pill is-knowledge">单源 · {dossier.instance_profile.active_source}</span>
            )}
            <span>{entry.url}</span>
            {(dossier?.catalog_revision || catalogRevision) && (
              <span>· 工具发布版本 {dossier?.catalog_revision || catalogRevision}</span>
            )}
            <span>· 实例标识 {instanceId}</span>
          </div>
          <p className="gid-details-note">
            使用已授权网关时按需读取本工作区的历史经验。待复核的配方和数据特征不会自动加载。当前结论仍需本轮网关回执支持。
          </p>
        </section>
      )}

      <div className="gid-body">
        {error && <p className="gid-error" role="alert">{error}</p>}

        {proposalBanner && (
          <section className="gid-proposal-box" aria-label="切片视图候选提案">
            <header className="gid-proposal-head">
              <strong>切片视图候选提案（gateway-slice-view-proposal/1）· {proposalBanner.title}</strong>
              <div className="gid-proposal-actions">
                <button type="button" className="gid-mini-btn" onClick={() => void copyProposal()}>
                  {copiedProposal ? <Check size={12} /> : <Copy size={12} />}
                  <span>{copiedProposal ? '已复制' : '复制 JSON'}</span>
                </button>
                <button type="button" className="gid-mini-btn" onClick={downloadProposal}>
                  <Download size={12} />
                  <span>下载 JSON</span>
                </button>
                <button type="button" className="gid-mini-btn" onClick={() => setProposalBanner(null)}>关闭</button>
              </div>
            </header>
            <pre className="gid-proposal-pre">{proposalBanner.json}</pre>
          </section>
        )}

        <div className="gid-tabs" role="tablist" aria-label="实例认知视图">
          <button type="button" role="tab" aria-selected={tab === 'atlas'} className={`gid-tab${tab === 'atlas' ? ' is-active' : ''}`} onClick={() => setTab('atlas')}>
            数据导图 ({(summary?.objects ?? 0) + (summary?.metrics ?? 0)})
          </button>
          <button type="button" role="tab" aria-selected={tab === 'recipes'} className={`gid-tab${tab === 'recipes' ? ' is-active' : ''}`} onClick={() => setTab('recipes')}>
            已验证配方 ({recipes.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === 'quirks'} className={`gid-tab${tab === 'quirks' ? ' is-active' : ''}`} onClick={() => setTab('quirks')}>
            口径与特征 ({cards.length + quirks.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === 'profile'} className={`gid-tab${tab === 'profile' ? ' is-active' : ''}`} onClick={() => setTab('profile')}>
            国调 Atlas 总览 ({directoryAvailable ? dossier?.atlas?.total_object_types : '—'})
          </button>
        </div>

        {/* TAB 1: ATLAS */}
        {tab === 'atlas' && (
          <div className="gid-atlas-host" role="tabpanel">
            <GatewayMap
              transport={transport}
              thread=""
              binding={{ connectionId, instanceId }}
              gateway={label}
              gatewayInfo={{
                instanceName: label,
                instanceId,
                environmentLabel: entry.identity?.environment_label,
                dataSourceLabel: entry.identity?.data_source_label,
                serverName: entry.identity?.server_name,
                serverVersion: entry.identity?.server_version,
                endpoint: entry.url,
                offline: entry.identity?.offline,
              }}
              sessionTitles={sessionTitles}
              onOpenSession={onOpenSession ? (tid) => { onClose(); onOpenSession(tid) } : undefined}
            />
          </div>
        )}

        {/* TAB 2: VERIFIED RECIPES */}
        {tab === 'recipes' && (
          <div className="gid-panel" role="tabpanel">
            {recipes.length === 0 ? (
              <div className="gid-empty">
                <Sparkles size={18} aria-hidden="true" />
                <p>尚未沉淀已验证取数配方。在任意会话中成功查询该网关数据后，系统将自动提取可复用参数模板并累计复用次数。</p>
              </div>
            ) : (
              <div className="gid-card-list">
                {recipes.map(recipe => {
                  const isEditing = editingNote?.kind === 'recipe' && editingNote.id === recipe.id
                  const paramsText = Object.entries(recipe.parameter_template || {})
                    .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
                    .join(' · ')
                  return (
                    <article key={recipe.id} className={`gid-item-card${recipe.status === 'needs_revalidation' ? ' is-stale' : ''}`}>
                      <div className="gid-item-top">
                        <div className="gid-item-title">
                          <strong>{recipe.title}</strong>
                          <span className={`gid-pill ${recipe.status === 'needs_revalidation' ? 'is-gap' : 'is-verified'}`}>
                            {recipe.status === 'needs_revalidation' ? '待复核 · 暂停自动加载' : `有效 · 复用 ${recipe.hit_count} 次`}
                          </span>
                          {recipe.pinned && <span className="gid-pill is-knowledge">{recipe.status === 'needs_revalidation' ? '已置顶' : '已置顶优先召回'}</span>}
                        </div>
                        <span className="gid-item-time">最近验证：{formatTime(recipe.last_verified_at)}</span>
                      </div>

                      <div className="gid-code-line">
                        tool={recipe.tool}
                        {recipe.entity_anchors.length > 0 && ` · 对象=[${recipe.entity_anchors.map(a => `${a.label}:${a.object_id}`).join(', ')}]`}
                        {recipe.metric_bindings.length > 0 && ` · 指标=[${recipe.metric_bindings.map(m => `${m.measurement_id}:${m.label}`).join(', ')}]`}
                        {paramsText && ` · ${paramsText}`}
                      </div>

                      {recipe.user_note && !isEditing && (
                        <p className="gid-user-note">人工补充：{recipe.user_note}</p>
                      )}

                      {isEditing && (
                        <div className="gid-note-editor">
                          <input
                            type="text"
                            maxLength={300}
                            value={editingNote.text}
                            placeholder="补充该配方的使用条件或口径说明…"
                            onChange={e => setEditingNote({ ...editingNote, text: e.target.value })}
                          />
                          <button type="button" className="gid-mini-btn is-primary" disabled={busyId === recipe.id} onClick={() => void saveNote()}>保存</button>
                          <button type="button" className="gid-mini-btn" onClick={() => setEditingNote(null)}>取消</button>
                        </div>
                      )}

                      <div className="gid-item-foot">
                        <span>工具发布版本 {recipe.catalog_revision || '未声明'}</span>
                        {recipe.data_catalog_revision && <span>业务目录版本 {recipe.data_catalog_revision}</span>}
                        <div className="gid-item-actions">
                          {!readOnly && (
                            <>
                              <button type="button" className="gid-mini-btn" disabled={busyId === recipe.id} onClick={() => void togglePin('recipe', recipe)}>
                                <Pin size={12} />
                                <span>{recipe.pinned ? '取消置顶' : '置顶优先'}</span>
                              </button>
                              <button type="button" className="gid-mini-btn" onClick={() => setEditingNote({ kind: 'recipe', id: recipe.id, text: recipe.user_note ?? '' })}>
                                补充说明
                              </button>
                            </>
                          )}
                          <button type="button" className="gid-mini-btn" disabled={busyId === recipe.id} onClick={() => void exportProposal(recipe)}>
                            <Download size={12} />
                            <span>导出视图提案</span>
                          </button>
                          {!readOnly && (
                            <button type="button" className="gid-mini-btn is-danger" disabled={busyId === recipe.id} onClick={() => void removeItem('recipe', recipe.id)}>
                              <Trash2 size={12} />
                              <span>移除</span>
                            </button>
                          )}
                        </div>
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {/* TAB 3: ALIGNMENT CARDS & DATA QUIRKS */}
        {tab === 'quirks' && (
          <div className="gid-panel" role="tabpanel">
            <h2 className="gid-subhead"><BookOpen size={14} aria-hidden="true" /><span>用户确认口径卡 ({cards.length})</span></h2>
            {cards.length === 0 ? (
              <p className="gid-empty-inline">暂无已保存的口径卡。在协作对齐中确认口径并保存后，将在此跨会话生效。</p>
            ) : (
              <div className="gid-card-list">
                {cards.map(card => (
                  <article key={card.card_id} className="gid-item-card">
                    <div className="gid-item-top">
                      <div className="gid-item-title">
                        <strong>{card.intent_summary}</strong>
                        <span className="gid-pill is-knowledge">口径卡 · 命中 {card.hit_count} 次</span>
                      </div>
                      {!readOnly && (
                        <button type="button" className="gid-mini-btn is-danger" disabled={busyId === card.card_id} onClick={() => void removeCard(card.card_id)}>
                          <Trash2 size={12} />
                          <span>删除</span>
                        </button>
                      )}
                    </div>
                    <div className="gid-code-line">
                      {card.decisions.map(d => `${d.title}：${d.choice_labels.join('、')}`).join(' ｜ ')}
                    </div>
                    {card.note && <p className="gid-user-note">备注：{card.note}</p>}
                  </article>
                ))}
              </div>
            )}

            <h2 className="gid-subhead" style={{ marginTop: 18 }}><ShieldAlert size={14} aria-hidden="true" /><span>自动沉淀的数据特征与避坑 ({quirks.length})</span></h2>
            {quirks.length === 0 ? (
              <p className="gid-empty-inline">暂无自动记录的表结构特征、量纲约定或避坑项。</p>
            ) : (
              <div className="gid-card-list">
                {quirks.map(q => {
                  const isEditing = editingNote?.kind === 'quirk' && editingNote.id === q.id
                  return (
                    <article key={q.id} className={`gid-item-card${q.status === 'needs_revalidation' ? ' is-stale' : ''}`}>
                      <div className="gid-item-top">
                        <div className="gid-item-title">
                          <strong>{q.title}</strong>
                          <span className={`gid-pill ${q.quirk_type === 'pitfall' ? 'is-gap' : 'is-knowledge'}`}>{quirkTypeLabel(q.quirk_type)}</span>
                          {q.status === 'needs_revalidation' && <span className="gid-pill is-gap">待复核 · 暂停自动加载</span>}
                          {q.pinned && <span className="gid-pill is-knowledge">已置顶</span>}
                        </div>
                        <span className="gid-item-time">观测 {q.observed_count} 次 · {formatTime(q.last_observed_at)}</span>
                      </div>
                      <p className="gid-quirk-summary">{q.summary}</p>
                      {q.user_note && !isEditing && <p className="gid-user-note">人工补充：{q.user_note}</p>}
                      {isEditing && (
                        <div className="gid-note-editor">
                          <input
                            type="text"
                            maxLength={300}
                            value={editingNote.text}
                            placeholder="补充行业量纲或使用说明…"
                            onChange={e => setEditingNote({ ...editingNote, text: e.target.value })}
                          />
                          <button type="button" className="gid-mini-btn is-primary" disabled={busyId === q.id} onClick={() => void saveNote()}>保存</button>
                          <button type="button" className="gid-mini-btn" onClick={() => setEditingNote(null)}>取消</button>
                        </div>
                      )}
                      {!readOnly && (
                        <div className="gid-item-foot">
                          <span>目标：{q.target}</span>
                          <div className="gid-item-actions">
                            <button type="button" className="gid-mini-btn" disabled={busyId === q.id} onClick={() => void togglePin('quirk', q)}>
                              <Pin size={12} /><span>{q.pinned ? '取消置顶' : '置顶'}</span>
                            </button>
                            <button type="button" className="gid-mini-btn" onClick={() => setEditingNote({ kind: 'quirk', id: q.id, text: q.user_note ?? '' })}>
                              补充说明
                            </button>
                            <button type="button" className="gid-mini-btn is-danger" disabled={busyId === q.id} onClick={() => void removeItem('quirk', q.id)}>
                              <Trash2 size={12} /><span>移除</span>
                            </button>
                          </div>
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {/* TAB 4: GATEWAY ATLAS OVERVIEW & PROFILE */}
        {tab === 'profile' && (() => {
          const atlas = dossier?.atlas
          const profile = dossier?.instance_profile ?? null
          const q = atlasFilter.trim().toLowerCase()
          const workspaceCount = atlas?.workspace_only_count ?? atlas?.total_object_types ?? 0
          const workspaceView = !directoryAvailable || (showWorkspaceTypes && workspaceCount > 0)
          const domains = workspaceView ? atlas?.workspace_only_types ?? atlas?.object_types : atlas?.object_types
          const filteredDomains = (domains ?? []).filter(d => {
            if (atlasExploredOnly && d.objects_count === 0 && d.metrics_count === 0 && d.recipes_count === 0) return false
            if (!q) return true
            return `${d.label} ${d.object_type} ${d.source_table} ${d.description}`.toLowerCase().includes(q)
          })
          const tc = profile?.time_coverage
          const coverageText = tc?.earliest || tc?.latest
            ? `${(tc.earliest || '未知').slice(0, 10)} ~ ${(tc.latest || '至今').slice(0, 10)}${tc.default_timezone ? ` · ${tc.default_timezone}` : ''}`
            : null
          const sampleText = tc?.common_sample_seconds?.length
            ? tc.common_sample_seconds.map(s => (s >= 3600 ? `${s / 3600}h` : s >= 60 ? `${s / 60}m` : `${s}s`)).join(' / ')
            : null
          const vvs = profile?.verified_view_summary
          const profileDomainMap = new Map(
            (profile?.entity_domains ?? []).map(d => [d.object_type, d] as const),
          )
          const formatApproxCount = (n: number): string =>
            n >= 10000 ? `约 ${(n / 10000).toFixed(1)} 万条` : `约 ${n.toLocaleString()} 条`
          return (
            <div className="gid-panel" role="tabpanel">
              <article className="gid-item-card">
                <div className="gid-item-top">
                  <strong>网关实例与国调 Atlas 底座</strong>
                  <span className="gid-pill is-verified">
                    {profile?.active_source ? `单源 · ${profile.active_source}` : directoryAvailable ? '网关目录' : '本空间记录'}
                  </span>
                </div>
                <dl className="gid-kv-list">
                  <div><dt>实例名称</dt><dd>{profile?.instance_name || label}</dd></div>
                  <div><dt>数据源</dt><dd>{profile?.data_source_summary || entry.identity?.data_source_label || '未声明'}</dd></div>
                  <div><dt>MCP 服务</dt><dd>{[entry.identity?.server_name, entry.identity?.server_version].filter(Boolean).join(' ') || '未声明'}</dd></div>
                  <div><dt>工具发布版本</dt><dd>{dossier?.catalog_revision || catalogRevision || '尚未同步'}</dd></div>
                  <div><dt>业务目录版本</dt><dd>{profile?.catalog_revision || '尚未同步'}</dd></div>
                  <div><dt>网关当前目录</dt><dd>{directoryAvailable
                    ? `${atlas?.total_object_types} 个对象域 · ${atlas?.total_type_relations} 条表级关系 · 本空间已探索 ${atlas?.explored_object_types} 个域`
                    : `暂不可用，仅显示本空间记录的 ${workspaceCount} 个对象域`}</dd></div>
                  {coverageText && <div><dt>数据时间覆盖</dt><dd>{coverageText}{sampleText ? `（${sampleText}）` : ''}</dd></div>}
                  {vvs?.total_views !== undefined && (
                    <div>
                      <dt>已发布切片视图</dt>
                      <dd>
                        {vvs.total_views} 项
                        {vvs.coverage_by_entity?.length
                          ? `（${vvs.coverage_by_entity.map(c => `${c.entity_type}×${c.count ?? 1}`).join('、')}）`
                          : ''}
                      </dd>
                    </div>
                  )}
                  <div><dt>最近检测</dt><dd>{formatTime(entry.checked_at)}</dd></div>
                </dl>
                {profile?.unit_conventions && profile.unit_conventions.length > 0 && (
                  <div className="gid-profile-units" aria-label="默认量纲约定">
                    <span className="gid-profile-units-label">默认量纲约定</span>
                    <div className="gid-domain-rels">
                      {profile.unit_conventions.map((u, idx) => (
                        <span key={`${u.domain}-${idx}`} className="gid-rel-chip" title={u.note || undefined}>
                          {u.domain}: {u.default_unit}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </article>

              <div className="gid-atlas-toolbar">
                <input
                  type="search"
                  className="gid-atlas-search"
                  placeholder="筛选 Atlas 对象域、表名（如 SG_CON_PWRGRID_B / 变电站）…"
                  value={atlasFilter}
                  onChange={e => setAtlasFilter(e.target.value)}
                />
                {directoryAvailable && workspaceCount > 0 && (
                  <label className="gid-atlas-toggle">
                    <input type="checkbox" checked={workspaceView} onChange={e => setShowWorkspaceTypes(e.target.checked)} />
                    <span>查看本空间额外发现 ({workspaceCount})</span>
                  </label>
                )}
                <label className="gid-atlas-toggle">
                  <input type="checkbox" checked={atlasExploredOnly} onChange={e => setAtlasExploredOnly(e.target.checked)} />
                  <span>仅看本空间已探索域</span>
                </label>
              </div>

              {workspaceView && directoryAvailable && <p className="gid-empty-inline">以下对象域来自本空间的历史记录，未列入网关当前目录。</p>}
              {domains && domains.length < workspaceCount && workspaceView && <p className="gid-empty-inline">当前列出前 {domains.length} 项，筛选仅适用于这些记录。</p>}
              {filteredDomains.length === 0 ? (
                <p className="gid-empty-inline">
                  {domains?.length ? '当前筛选条件下无匹配的对象域。' : '暂无对象域记录。'}
                </p>
              ) : (
                <div className="gid-domain-grid">
                  {filteredDomains.map(domain => {
                    const isExplored = domain.objects_count > 0 || domain.metrics_count > 0 || domain.recipes_count > 0
                    const profDomain = profileDomainMap.get(domain.object_type)
                    return (
                      <article key={domain.object_type} className={`gid-domain-card${isExplored ? ' is-explored' : ''}`}>
                        <div className="gid-domain-top">
                          <div>
                            <strong className="gid-domain-label">{domain.label}</strong>
                            <span className="gid-domain-code">{domain.object_type}</span>
                          </div>
                          <span className={`gid-pill ${isExplored ? 'is-verified' : 'is-knowledge'}`}>
                            {isExplored
                              ? `${domain.objects_count}对象 · ${domain.metrics_count}指标${domain.recipes_count ? ` · ${domain.recipes_count}配方` : ''}`
                              : profDomain?.approx_count !== undefined
                                ? formatApproxCount(profDomain.approx_count)
                                : workspaceView ? '本空间记录' : '网关目录'}
                          </span>
                        </div>
                        {(domain.source_table || profDomain?.approx_count !== undefined) && (
                          <div className="gid-domain-table">
                            {domain.source_table ? `基表：${domain.source_table}` : ''}
                            {isExplored && profDomain?.approx_count !== undefined ? ` · 全量${formatApproxCount(profDomain.approx_count)}` : ''}
                          </div>
                        )}
                        {(domain.description || profDomain?.primary_capabilities?.length) && (
                          <p className="gid-domain-desc">
                            {profDomain?.primary_capabilities?.length
                              ? profDomain.primary_capabilities.join('；')
                              : domain.description}
                          </p>
                        )}
                        {domain.relations.length > 0 && (
                          <div className="gid-domain-rels">
                            {domain.relations.map((rel, idx) => (
                              <span key={`${rel.relation}-${rel.target_type}-${idx}`} className="gid-rel-chip" title={`${rel.field ? rel.field + ' -> ' : ''}${rel.target_type}`}>
                                {rel.field ? `${rel.field} ` : ''}{rel.relation} → {rel.target_label}
                              </span>
                            ))}
                          </div>
                        )}
                      </article>
                    )
                  })}
                </div>
              )}
            </div>
          )
        })()}
      </div>
    </section>
  )
}
