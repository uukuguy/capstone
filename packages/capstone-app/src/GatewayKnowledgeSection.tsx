import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, Filter, Lock, RefreshCw } from 'lucide-react'
import { useGatewayConnections } from './gatewayConnectionsStore'
import type { GatewayConnectionEntry } from './gatewayConnectionTypes'
import type { GatewayKnowledgeCounts, HttpThreadTransport } from './threadHttpTransport'
import './GatewayKnowledgeSection.css'

export default function GatewayKnowledgeSection({
  transport,
  dossierOpen = false,
  threadLocked = false,
  filterConnectionId = null,
  onOpenDossier,
  onFilterConnection,
  onMultiGatewayChange,
}: {
  transport: HttpThreadTransport
  dossierOpen?: boolean
  threadLocked?: boolean
  filterConnectionId?: string | null
  onOpenDossier: (entry: GatewayConnectionEntry) => void
  onFilterConnection?: (connectionId: string | null) => void
  onMultiGatewayChange?: (multi: boolean, entries: readonly GatewayConnectionEntry[]) => void
}) {
  const instances = useGatewayConnections(transport)
  const entries = instances.data?.entries ?? []
  const multiGateway = entries.length > 1
  const [popoverOpen, setPopoverOpen] = useState(false)
  const [counts, setCounts] = useState<GatewayKnowledgeCounts | null>(null)
  const [selecting, setSelecting] = useState<string | null>(null)
  const popRef = useRef<HTMLDivElement>(null)

  const activeEntry = useMemo(() => {
    if (!entries.length) return undefined
    const targetId = instances.data?.selected_id ?? instances.data?.default_id
    return entries.find(item => item.id === targetId) ?? entries[0]
  }, [entries, instances.data?.selected_id, instances.data?.default_id])

  useEffect(() => {
    onMultiGatewayChange?.(multiGateway, entries)
  }, [multiGateway, entries, onMultiGatewayChange])

  useEffect(() => {
    if (!popoverOpen) return
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && popRef.current && !popRef.current.contains(event.target)) {
        setPopoverOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPopoverOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [popoverOpen])

  const loadSummary = useCallback(async (entry: GatewayConnectionEntry, signal?: AbortSignal) => {
    const instanceId = entry.identity?.instance_id || entry.id
    try {
      const res = await transport.gatewayKnowledgeSummary(entry.id, instanceId, signal)
      if (!signal?.aborted) setCounts(res.counts)
    } catch {
      if (!signal?.aborted) setCounts(null)
    }
  }, [transport])

  useEffect(() => {
    if (!activeEntry) {
      setCounts(null)
      return
    }
    const controller = new AbortController()
    void loadSummary(activeEntry, controller.signal)
    return () => controller.abort()
  }, [activeEntry, loadSummary])

  if (!activeEntry) return null

  const label = activeEntry.label || activeEntry.identity?.instance_name || activeEntry.url
  const filteredEntry = filterConnectionId ? entries.find(e => e.id === filterConnectionId) : undefined

  const pickDefault = async (entry: GatewayConnectionEntry) => {
    if (selecting) return
    setSelecting(entry.id)
    try {
      await instances.select(entry.id)
      setPopoverOpen(false)
    } finally {
      setSelecting(null)
    }
  }

  return (
    <section className="rail-zone rail-zone--knowledge" aria-label="数据认知">
      <div className="gks-body" ref={popRef}>
        <div className={`gks-strip${dossierOpen ? ' is-open' : ''}`}>
          <button
            type="button"
            className="gks-strip-main"
            onClick={() => onOpenDossier(activeEntry)}
            title={`打开「${label}」实例数据认知中心（数据导图 / 已验证配方 / 口径与特征 / 国调 Atlas 总览）`}
          >
            <span className="gks-strip-top">
              <span className={`gks-dot is-${activeEntry.status}`} aria-hidden="true" />
              <span className="gks-strip-kicker">数据认知</span>
              <span className="gks-strip-sep" aria-hidden="true">·</span>
              <span className="gks-card-name">{label}</span>
              {threadLocked && (
                <span className="gks-card-lock" title="当前会话已锁定该网关">
                  <Lock size={10} aria-hidden="true" />
                </span>
              )}
            </span>
            <span className="gks-card-stats">
              {counts
                ? `${counts.object_types} 域 · ${counts.objects} 对象 · ${counts.metrics} 指标 · ${counts.recipes} 配方`
                : '打开数据导图与国调 Atlas'}
            </span>
          </button>

          {multiGateway ? (
            <button
              type="button"
              className="gks-switch-btn"
              aria-expanded={popoverOpen}
              title="开发者多网关切换与筛选"
              onClick={event => { event.stopPropagation(); setPopoverOpen(v => !v) }}
            >
              <span>切换</span>
              <ChevronDown size={11} aria-hidden="true" />
            </button>
          ) : (
            <span className="gks-card-arrow" aria-hidden="true">→</span>
          )}
        </div>

        {multiGateway && popoverOpen && (
          <div className="gks-popover" role="dialog" aria-label="切换数据网关">
            <div className="gks-pop-head">
              <span>工作空间网关 ({entries.length})</span>
              <button
                type="button"
                className="gks-pop-refresh"
                title="刷新网关状态"
                onClick={() => void instances.refresh()}
              >
                <RefreshCw size={11} className={instances.data?.checking ? 'is-spinning' : ''} />
              </button>
            </div>
            <div className="gks-pop-list">
              {entries.map(item => {
                const itemLabel = item.label || item.identity?.instance_name || item.url
                const isCurrent = item.id === activeEntry.id
                const isFiltered = filterConnectionId === item.id
                return (
                  <div key={item.id} className={`gks-pop-item${isCurrent ? ' is-selected' : ''}`}>
                    <button
                      type="button"
                      className="gks-pop-pick"
                      disabled={Boolean(selecting)}
                      onClick={() => void pickDefault(item)}
                    >
                      <span className={`gks-dot is-${item.status}`} aria-hidden="true" />
                      <span className="gks-pop-name">{itemLabel}</span>
                    </button>
                    <div className="gks-pop-ops">
                      {onFilterConnection && (
                        <button
                          type="button"
                          className={`gks-pop-mini${isFiltered ? ' is-active' : ''}`}
                          title={isFiltered ? '清除网关筛选' : `仅看「${itemLabel}」的会话`}
                          onClick={() => {
                            onFilterConnection(isFiltered ? null : item.id)
                            setPopoverOpen(false)
                          }}
                        >
                          <Filter size={10} aria-hidden="true" />
                          <span>{isFiltered ? '已筛' : '筛选'}</span>
                        </button>
                      )}
                      <button
                        type="button"
                        className="gks-pop-mini"
                        onClick={() => {
                          setPopoverOpen(false)
                          onOpenDossier(item)
                        }}
                      >
                        认知
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {multiGateway && filteredEntry && onFilterConnection && (
          <div className="gks-filter-banner">
            <span>仅看：{filteredEntry.label || filteredEntry.identity?.instance_name}</span>
            <button type="button" onClick={() => onFilterConnection(null)}>清除</button>
          </div>
        )}
      </div>
    </section>
  )
}
