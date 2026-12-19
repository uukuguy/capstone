import {useEffect, useRef, useState} from 'react'
import type {ReaderUpdate} from './readerUpdates'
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

function StatusGlyph({phase, kind}: {phase: 'active' | 'done' | 'limited' | 'applied'; kind: ReaderUpdate['kind']}) {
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

function coalesceRepeatedLimits(rows: readonly ReaderUpdate[]): DisplayRow[] {
  const out: DisplayRow[] = []
  for (const row of rows) {
    const prev = out.at(-1)
    if (
      prev &&
      row.kind === 'step' &&
      prev.kind === 'step' &&
      row.phase === 'limited' &&
      prev.phase === 'limited' &&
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

function renderRow(row: DisplayRow, baseIso: string | undefined, running: boolean) {
  const elapsed = formatElapsed(row.occurredAt, baseIso)
  const tooltip = stepTooltip(row)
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
  // Keep every step of the current scope visible (never fade or fold away on
  // completion). Earlier superseded revisions stay neatly grouped above.
  const current = coalesceRepeatedLimits(rows.filter(row => row.revision === latest.revision))
  const priorRevisions = coalesceRepeatedLimits(rows.filter(row => row.revision !== latest.revision))
  return <section className="reader-progress" aria-label="关键进展" data-state={state}>
    {priorRevisions.length > 0 && <details className="reader-progress-prior">
      <summary>较早范围进展 · {priorRevisions.length}</summary>
      <div className="reader-progress-list">
        {priorRevisions.map(row => renderRow(row, baseIso, false))}
      </div>
    </details>}
    {current.map(row => renderRow(row, baseIso, running))}
    {running && !connected && <span className="reader-progress-sync" role="status">连接中断，正在同步进展…</span>}
    <span className="reader-progress-live" aria-live="polite" aria-atomic="true">{announcement}</span>
  </section>
}
