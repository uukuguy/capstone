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

function paragraph(row: ReaderUpdate) {
  return <div className="reader-update" data-kind={row.kind} key={row.id}>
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
  // A stopped run retains the last known scope. Earlier revisions remain
  // available for review and never displace the applied instruction.
  const current = rows.filter(row => row.revision === latest.revision)
  const shown = new Set(state === 'complete' ? [] : current.slice(-2))
  if (state !== 'complete') for (const row of current) if (row.kind === 'limit') shown.add(row)
  const history = rows.filter(row => !shown.has(row))
  return <section className="reader-progress" aria-label="关键进展" data-state={state}>
    {history.length > 0 && <details key={state === 'complete' ? 'closed' : 'active'}>
      <summary>{state === 'complete' ? '查看关键进展' : '较早进展'} · {history.length}</summary>
      {history.map(paragraph)}
    </details>}
    {current.filter(row => shown.has(row)).map(paragraph)}
    {running && !connected && <span className="reader-progress-sync" role="status">连接中断，正在同步进展…</span>}
    <span className="reader-progress-live" aria-live="polite" aria-atomic="true">{announcement}</span>
  </section>
}
