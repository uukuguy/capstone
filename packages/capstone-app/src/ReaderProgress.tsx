import {useEffect, useRef, useState} from 'react'
import type {ReaderUpdate} from './readerUpdates'
import './ReaderProgress.css'

type Props = {
  rows: readonly ReaderUpdate[]
  state: 'running' | 'stopped' | 'complete'
  connected: boolean
  silentThrough: number
}

const labels = {intent:'核对方向', progress:'读取进展', applied:'已调整范围', limit:'资料限制'}

function formatTimestamp(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function paragraph(row: ReaderUpdate) {
  const stamp = formatTimestamp(row.occurredAt)
  return <div className="reader-update" data-kind={row.kind} key={row.id}>
    {stamp && <time className="reader-update-time" dateTime={row.occurredAt}>{stamp}</time>}
    <span className="reader-update-label">{labels[row.kind]}</span>
    <span>{row.text}</span>
  </div>
}

export default function ReaderProgress({rows, state, connected, silentThrough}: Props) {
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
  // Keep every update of the current scope visible (never fade or fold away on
  // completion). Earlier superseded revisions stay neatly grouped above.
  const current = rows.filter(row => row.revision === latest.revision)
  const priorRevisions = rows.filter(row => row.revision !== latest.revision)
  return <section className="reader-progress" aria-label="关键进展" data-state={state}>
    {priorRevisions.length > 0 && <details>
      <summary>较早范围进展 · {priorRevisions.length}</summary>
      {priorRevisions.map(paragraph)}
    </details>}
    {current.map(paragraph)}
    {running && !connected && <span className="reader-progress-sync" role="status">连接中断，正在同步进展…</span>}
    <span className="reader-progress-live" aria-live="polite" aria-atomic="true">{announcement}</span>
  </section>
}
