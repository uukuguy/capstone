import React from 'react'

const labels = {understanding:'我的理解', finding:'核对进展', change:'调整方向', limit:'当前限制',
  queued:'已收到补充', applied:'已调整范围'}

export default function Progress({rows, running}) {
  if (!rows?.length) return null
  const history = running ? rows.slice(0,-2) : rows
  const line = row => <div className="update-line" key={row.id} data-kind={row.kind}>
    <span>{labels[row.kind]}</span>
    <div>{row.text}</div>
  </div>
  return <section className="reader-updates" aria-label="关键进展">
    {history.length > 0 && <details key={running ? 'working' : 'done'}>
      <summary>{running ? '较早进展' : '查看关键进展'} · {history.length}</summary>
      {history.map(line)}
    </details>}
    {running && <div role="log" aria-live="polite" aria-relevant="additions">{rows.slice(-2).map(line)}</div>}
  </section>
}
