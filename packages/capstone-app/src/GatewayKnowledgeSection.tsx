import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronDown, Lock, RefreshCw } from 'lucide-react'
import { useGatewayConnections } from './gatewayConnectionsStore'
import type { GatewayConnectionEntry } from './gatewayConnectionTypes'
import type { GatewayKnowledgeCounts, HttpThreadTransport } from './threadHttpTransport'
import './GatewayKnowledgeSection.css'

const noTransport = {}
export function useSessionGatewayScope(transport?: HttpThreadTransport) {
  const instances = useGatewayConnections(transport ?? noTransport)
  const entries = instances.data?.entries ?? []
  const target = instances.data?.selected_id ?? instances.data?.default_id
  const activeEntry = target ? entries.find(entry => entry.id === target) : undefined
  const [scopedId, setScopedId] = useState<string>()
  useEffect(() => { setScopedId(undefined) }, [transport])
  const filter = scopedId ? entries.find(entry => entry.id === scopedId) : undefined
  const setAllFor = (id?: string) => setScopedId(id ? undefined : activeEntry?.id)
  return { instances, entries, activeEntry, filter, setAllFor }
}

export default function GatewayKnowledgeSection({
  transport, scope, dossierOpen = false, threadLocked, threadLabel, onOpenDossier,
}: {
  transport: HttpThreadTransport
  scope: ReturnType<typeof useSessionGatewayScope>
  dossierOpen?: boolean
  threadLocked?: boolean
  threadLabel?: string
  onOpenDossier: (entry: GatewayConnectionEntry) => void
}) {
  const { instances, entries, activeEntry, filter, setAllFor } = scope
  const multiGateway = entries.length > 1
  const [popoverOpen, setPopoverOpen] = useState(false)
  const [counts, setCounts] = useState<GatewayKnowledgeCounts | null>(null)
  const [selecting, setSelecting] = useState<string | null>(null)
  const popRef = useRef<HTMLDivElement>(null)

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

  const pickDefault = async (entry: GatewayConnectionEntry) => {
    if (selecting) return
    setSelecting(entry.id)
    try {
      await instances.select(entry.id)
      setAllFor(undefined)
      setPopoverOpen(false)
    } catch {
      // The store reports the error and keeps the last confirmed selection.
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
              title="切换数据网关并筛选会话"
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

        {instances.error && <span role="status">{instances.error}</span>}
        <div className="gks-filter-banner">
          <span>{filter ? '仅看当前网关' : '全部网关会话'}</span>
          <button type="button" onClick={() => setAllFor(filter ? activeEntry.id : undefined)}>
            {filter ? '查看全部' : '仅看当前网关'}
          </button>
        </div>
        {threadLabel && <div className="gks-thread-binding" title={threadLabel}>
          {threadLocked && <Lock size={11} aria-label="已锁定" />} 当前会话网关 · {threadLabel}
        </div>}
      </div>
    </section>
  )
}
