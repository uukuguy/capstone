import {useEffect, useRef, useState} from 'react'
import type {PriorAtlasItem, PriorExperienceItem, ReaderPriorDetail, ReaderUpdate} from './readerUpdates'
import './ReaderProgress.css'

type Props = {
  rows: readonly ReaderUpdate[]
  state: 'running' | 'stopped' | 'complete'
  connected: boolean
  silentThrough: number
  startedAt?: string
}

function formatClock(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function formatDurationShort(ms: number): string {
  const clamped = Math.max(0, ms)
  const seconds = clamped / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const mins = Math.floor(seconds / 60)
  const rem = Math.floor(seconds % 60)
  return `${mins}m ${String(rem).padStart(2, '0')}s`
}

function formatElapsed(iso: string, baseIso?: string): string {
  const at = Date.parse(iso)
  const base = baseIso ? Date.parse(baseIso) : Number.NaN
  if (!Number.isNaN(at) && !Number.isNaN(base)) {
    return `+${formatDurationShort(at - base)}`
  }
  return formatClock(iso)
}

function stepTooltip(row: ReaderUpdate): string {
  const clock = formatClock(row.occurredAt)
  if (!clock) return ''
  if (row.startedAt && row.startedAt !== row.occurredAt) {
    const startMs = Date.parse(row.startedAt)
    const endMs = Date.parse(row.occurredAt)
    if (!Number.isNaN(startMs) && !Number.isNaN(endMs) && endMs >= startMs) {
      return `${clock} · 本步 ${formatDurationShort(endMs - startMs)}`
    }
  }
  return clock
}

function StatusGlyph({phase, kind}: {phase: 'active' | 'done' | 'limited' | 'applied' | 'prior'; kind: ReaderUpdate['kind']}) {
  if (phase === 'prior' || kind === 'prior') {
    return <span className="reader-step-node is-prior" aria-hidden="true">
      <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
        <path d="M2.5 3.2c0-.5.4-.9.9-.9h5.2c.5 0 .9.4.9.9v6.6L6 7.9 2.5 9.8V3.2Z" />
      </svg>
    </span>
  }
  if (phase === 'active') {
    return <span className="reader-step-node is-active" aria-hidden="true"><span className="reader-step-dot" /></span>
  }
  if (phase === 'limited' || kind === 'limit') {
    return <span className="reader-step-node is-limited" aria-hidden="true">
      <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        <path d="M6 3.2v3.3" /><circle cx="6" cy="8.9" r="0.6" fill="currentColor" stroke="none" />
      </svg>
    </span>
  }
  if (phase === 'applied' || kind === 'applied') {
    return <span className="reader-step-node is-applied" aria-hidden="true"><span className="reader-step-ring" /></span>
  }
  return <span className="reader-step-node is-done" aria-hidden="true">
    <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2.6 6.3 5 8.6 9.4 3.6" />
    </svg>
  </span>
}

type DisplayRow = ReaderUpdate & { repeatCount?: number }

function coalesceRepeatedSteps(rows: readonly ReaderUpdate[]): DisplayRow[] {
  const out: DisplayRow[] = []
  for (const row of rows) {
    const prev = out.at(-1)
    if (
      prev &&
      row.kind === 'step' &&
      prev.kind === 'step' &&
      row.revision === prev.revision &&
      (row.phase === 'limited' || row.phase === 'done') &&
      row.phase === prev.phase &&
      row.outcome === prev.outcome &&
      row.action &&
      row.action === prev.action
    ) {
      out[out.length - 1] = {
        ...row,
        startedAt: prev.startedAt ?? prev.occurredAt,
        repeatCount: (prev.repeatCount ?? 1) + 1,
      }
      continue
    }
    out.push(row)
  }
  return out
}

const PRIOR_EXP_LABELS: Record<PriorExperienceItem['kind'], string> = {
  recipe: '配方',
  card: '口径卡',
  quirk: '特征',
}

const PRIOR_ATLAS_LABELS: Record<PriorAtlasItem['kind'], string> = {
  object: '对象',
  metric: '指标',
  object_type: '对象域',
  relation: '关系',
}

function priorCountSummary(prior: ReaderPriorDetail): string {
  const parts: string[] = []
  if (prior.counts.recipes > 0) parts.push(`${prior.counts.recipes} 配方`)
  if (prior.counts.cards > 0) parts.push(`${prior.counts.cards} 口径`)
  if (prior.counts.quirks > 0) parts.push(`${prior.counts.quirks} 特征`)
  if (prior.counts.atlas > 0) parts.push(`${prior.counts.atlas} Atlas 锚点`)
  return parts.join(' · ')
}

function renderRow(
  row: DisplayRow,
  baseIso: string | undefined,
  running: boolean,
  expandedPriors: Record<string, boolean>,
  togglePrior: (id: string) => void,
) {
  const elapsed = formatElapsed(row.occurredAt, baseIso)
  const tooltip = stepTooltip(row)
  if (row.kind === 'prior' && row.prior) {
    const prior = row.prior
    const open = Boolean(expandedPriors[row.id])
    const summary = priorCountSummary(prior)
    return <div className="reader-update is-prior-row" data-kind="prior" data-phase="prior" key={row.id}>
      {elapsed && <time className="reader-update-time" dateTime={row.occurredAt} title={tooltip || undefined}>{elapsed}</time>}
      <span className="reader-step-rail" aria-hidden="true">
        <StatusGlyph phase="prior" kind="prior" />
      </span>
      <span className="reader-step-body is-prior-body">
        <span className="reader-prior-head">
          <span className="reader-step-action">
            载入实例先验
            {prior.gateway && <span className="reader-prior-gateway">{prior.gateway}</span>}
          </span>
          <button
            type="button"
            className={`reader-prior-toggle${open ? ' is-open' : ''}`}
            aria-expanded={open}
            aria-label={open ? '收起实例先验详情' : '展开实例先验详情'}
            onClick={() => togglePrior(row.id)}
          >
            {summary && <span className="reader-prior-summary">{summary}</span>}
            <span className="reader-prior-caret">{open ? '收起 ▴' : '详情 ▾'}</span>
          </button>
        </span>
        {open && <div className="reader-prior-panel" role="region" aria-label="本轮载入的实例先验详情">
          {prior.experience.length > 0 && <div className="reader-prior-group">
            <div className="reader-prior-group-title">本空间已验证经验</div>
            <ul className="reader-prior-list">
              {prior.experience.map((item, idx) => <li key={`${item.kind}-${idx}`} className="reader-prior-item">
                <div className="reader-prior-item-head">
                  <span className={`reader-prior-tag is-${item.kind}`}>{PRIOR_EXP_LABELS[item.kind]}</span>
                  <span className="reader-prior-item-title">{item.title}</span>
                  {item.status === 'stale' && <span className="reader-prior-stale">待重验</span>}
                  {item.hit_count && item.hit_count > 1 && <span className="reader-prior-hits">复用 {item.hit_count} 次</span>}
                </div>
                <div className="reader-prior-item-detail">{item.detail}</div>
              </li>)}
            </ul>
          </div>}
          {prior.atlas.length > 0 && <div className="reader-prior-group">
            <div className="reader-prior-group-title">国调 Atlas 目录底座</div>
            <ul className="reader-prior-list">
              {prior.atlas.map((item, idx) => <li key={`${item.kind}-${idx}`} className="reader-prior-item">
                <div className="reader-prior-item-head">
                  <span className={`reader-prior-tag is-atlas-${item.kind}`}>{PRIOR_ATLAS_LABELS[item.kind]}</span>
                  <span className="reader-prior-item-title">{item.title}</span>
                </div>
                <div className="reader-prior-item-detail">{item.detail}</div>
              </li>)}
            </ul>
          </div>}
          <div className="reader-prior-note">参考先验 · 非本轮权威证据（本轮数值仍由数据网关实时核验）</div>
        </div>}
      </span>
    </div>
  }

  const rawPhase = row.kind === 'step' ? (row.phase ?? 'done') : row.kind === 'limit' ? 'limited' : row.kind === 'applied' ? 'applied' : 'done'
  const effectivePhase = rawPhase === 'active' && !running ? 'done' : rawPhase
  const primaryText = row.kind === 'step' && row.action ? row.action : row.text
  const baseOutcome = row.kind === 'step'
    ? (row.outcome ?? (effectivePhase === 'active' ? '执行中…' : undefined))
    : undefined
  const outcomeText = baseOutcome && row.repeatCount && row.repeatCount > 1
    ? `${baseOutcome} ×${row.repeatCount}`
    : baseOutcome

  return <div className="reader-update" data-kind={row.kind} data-phase={effectivePhase} key={row.kind === 'step' && row.step !== undefined ? `${row.revision}-step-${row.step}` : row.id}>
    {elapsed && <time className="reader-update-time" dateTime={row.occurredAt} title={tooltip || undefined}>{elapsed}</time>}
    <span className="reader-step-rail" aria-hidden="true">
      <StatusGlyph phase={effectivePhase} kind={row.kind} />
    </span>
    <span className="reader-step-body">
      <span className="reader-step-action">{primaryText}</span>
      {outcomeText && <span className={`reader-step-outcome is-${effectivePhase}`}>{outcomeText}</span>}
    </span>
  </div>
}

export default function ReaderProgress({rows, state, connected, silentThrough, startedAt}: Props) {
  const running = state === 'running'
  const latest = rows.at(-1)
  const cursor = useRef({through:latest?.eventSeq ?? 0, connected})
  const [announcement, announce] = useState('')
  const [collapsed, setCollapsed] = useState(false)
  const [expandedPriors, setExpandedPriors] = useState<Record<string, boolean>>({})
  const togglePrior = (id: string) => setExpandedPriors(prev => ({...prev, [id]: !prev[id]}))
  useEffect(() => {
    const previous = cursor.current
    const through = latest?.eventSeq ?? 0
    cursor.current = {through: Math.max(previous.through, through, silentThrough), connected}
    if (!connected || !previous.connected || !running) announce('')
    else if (through > previous.through) {
      announce(rows.filter(row => row.eventSeq > Math.max(previous.through, silentThrough) && row.revision === latest?.revision)
        .map(row => row.text).join(' '))
    }
  }, [rows, latest, connected, running, silentThrough])
  if (!latest) return null
  const baseIso = startedAt || rows[0]?.startedAt || rows[0]?.occurredAt
  // Keep every step of the current scope visible by default (never fade away on
  // completion), while allowing the user to fold/unfold the timeline on demand.
  const current = coalesceRepeatedSteps(rows.filter(row => row.revision === latest.revision))
  const priorRevisions = coalesceRepeatedSteps(rows.filter(row => row.revision !== latest.revision))
  const totalElapsed = formatElapsed(latest.occurredAt, baseIso)
  const latestLabel = latest.kind === 'step' && latest.action ? latest.action : latest.text
  return <section className={`reader-progress${collapsed ? ' is-collapsed' : ''}`} aria-label="关键进展" data-state={state} data-collapsed={collapsed ? 'true' : 'false'}>
    <div className="reader-progress-bar">
      <button
        type="button"
        className="reader-progress-toggle"
        aria-expanded={!collapsed}
        aria-label={collapsed ? '展开执行进展' : '收起执行进展'}
        onClick={() => setCollapsed(prev => !prev)}
      >
        <span className="reader-progress-toggle-meta">
          <span className="reader-progress-toggle-title">执行进展</span>
          <span className="reader-progress-toggle-count">{current.length} 步</span>
          {totalElapsed && <span className="reader-progress-toggle-elapsed">{totalElapsed}</span>}
          {collapsed && latestLabel && <span className="reader-progress-toggle-preview">{latestLabel}</span>}
        </span>
        <span className="reader-progress-toggle-action">
          <span>{collapsed ? '展开' : '收起'}</span>
          <svg viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {collapsed ? <path d="M3 4.5 6 7.5 9 4.5" /> : <path d="M3 7.5 6 4.5 9 7.5" />}
          </svg>
        </span>
      </button>
    </div>
    {!collapsed && priorRevisions.length > 0 && <details className="reader-progress-prior">
      <summary>较早范围进展 · {priorRevisions.length}</summary>
      <div className="reader-progress-list">
        {priorRevisions.map(row => renderRow(row, baseIso, false, expandedPriors, togglePrior))}
      </div>
    </details>}
    {!collapsed && current.map(row => renderRow(row, baseIso, running, expandedPriors, togglePrior))}
    {running && !connected && <span className="reader-progress-sync" role="status">连接中断，正在同步进展…</span>}
    <span className="reader-progress-live" aria-live="polite" aria-atomic="true">{announcement}</span>
  </section>
}
