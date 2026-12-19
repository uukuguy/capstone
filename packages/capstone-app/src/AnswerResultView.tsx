import './AnswerResultView.css'

export type AnswerViewMetric = {
  label: string
  value: string
  note?: string
  primary?: boolean
}

export type AnswerViewTable = {
  title?: string
  columns: readonly string[]
  rows: readonly (readonly string[])[]
}

export type AnswerViewItems = {
  title?: string
  entries: readonly string[]
}

export type AnswerViewBasisItem = {
  label: string
  value: string
}

export type AnswerView = {
  schema: 'capstone-answer-view/1'
  verdict: string
  summaryPoints?: readonly string[]
  metrics: readonly AnswerViewMetric[]
  table?: AnswerViewTable
  items?: AnswerViewItems
  findings: readonly string[]
  limits: readonly string[]
  basis: readonly AnswerViewBasisItem[]
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  Boolean(v && typeof v === 'object' && !Array.isArray(v))

const nonEmpty = (v: unknown, max: number): v is string =>
  typeof v === 'string' && v.trim().length > 0 && v.length <= max

export function parseAnswerView(raw: unknown): AnswerView | undefined {
  if (!isRecord(raw) || raw.schema !== 'capstone-answer-view/1' || !nonEmpty(raw.verdict, 360)) return
  const summaryPoints = Array.isArray(raw.summary_points)
    ? raw.summary_points.slice(0, 4).filter((item): item is string => nonEmpty(item, 180)).map(item => item.trim())
    : []
  const metrics: AnswerViewMetric[] = []
  if (Array.isArray(raw.metrics)) {
    for (const item of raw.metrics.slice(0, 16)) {
      if (!isRecord(item) || !nonEmpty(item.label, 80) || !nonEmpty(item.value, 120)) continue
      metrics.push({
        label: item.label.trim(),
        value: item.value.trim(),
        ...(nonEmpty(item.note, 140) ? { note: item.note.trim() } : {}),
        ...(typeof item.primary === 'boolean' ? { primary: item.primary } : {}),
      })
    }
  }
  let table: AnswerViewTable | undefined
  if (isRecord(raw.table) && Array.isArray(raw.table.columns) && Array.isArray(raw.table.rows)) {
    const columns = raw.table.columns.slice(0, 6).filter((c): c is string => nonEmpty(c, 64)).map(c => c.trim())
    if (columns.length > 0 && columns.length === raw.table.columns.length) {
      const rows = raw.table.rows.slice(0, 20)
        .filter((r): r is unknown[] => Array.isArray(r) && r.length === columns.length)
        .map(r => r.map(cell => (typeof cell === 'string' && cell.trim()) ? cell.trim().slice(0, 120) : '—'))
      if (rows.length > 0) {
        table = {
          ...(nonEmpty(raw.table.title, 80) ? { title: raw.table.title.trim() } : {}),
          columns,
          rows,
        }
      }
    }
  }
  let items: AnswerViewItems | undefined
  if (isRecord(raw.items) && Array.isArray(raw.items.entries)) {
    const entries = raw.items.entries.slice(0, 12).filter((e): e is string => nonEmpty(e, 260)).map(e => e.trim())
    if (entries.length > 0) {
      items = {
        ...(nonEmpty(raw.items.title, 80) ? { title: raw.items.title.trim() } : {}),
        entries,
      }
    }
  }
  const findings = Array.isArray(raw.findings)
    ? raw.findings.slice(0, 12).filter((item): item is string => nonEmpty(item, 260)).map(item => item.trim())
    : []
  const limits = Array.isArray(raw.limits)
    ? raw.limits.slice(0, 12).filter((item): item is string => nonEmpty(item, 260)).map(item => item.trim())
    : []
  const basis: AnswerViewBasisItem[] = []
  if (Array.isArray(raw.basis)) {
    for (const item of raw.basis.slice(0, 12)) {
      if (!isRecord(item) || !nonEmpty(item.label, 64) || !nonEmpty(item.value, 360)) continue
      basis.push({ label: item.label.trim(), value: item.value.trim() })
    }
  }
  return {
    schema: 'capstone-answer-view/1',
    verdict: raw.verdict.trim(),
    ...(summaryPoints.length > 0 ? { summaryPoints } : {}),
    metrics,
    ...(table ? { table } : {}),
    ...(items ? { items } : {}),
    findings,
    limits,
    basis,
  }
}

export function parseAnswerViewFromText(text: unknown): AnswerView | undefined {
  if (typeof text !== 'string') return
  let candidate = text.trim()
  if (candidate.startsWith('```')) {
    candidate = candidate.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '').trim()
  }
  if (!candidate.startsWith('{') || !candidate.includes('capstone-answer-view/1')) return
  let depth = 0
  let inString = false
  let escaped = false
  let end = -1
  for (let i = 0; i < candidate.length; i++) {
    const ch = candidate[i]
    if (inString) {
      if (escaped) { escaped = false }
      else if (ch === '\\') { escaped = true }
      else if (ch === '"') { inString = false }
      continue
    }
    if (ch === '"') { inString = true; continue }
    if (ch === '{') { depth++ }
    else if (ch === '}') {
      depth--
      if (depth === 0) { end = i + 1; break }
    }
  }
  if (end <= 0) return
  try {
    return parseAnswerView(JSON.parse(candidate.slice(0, end)))
  } catch {
    return undefined
  }
}

export default function AnswerResultView({ view, folded }: { view: AnswerView; folded: boolean }) {
  const isZh = /[\u3400-\u9fff]/.test(view.verdict)
  const primaryMetrics = view.metrics.filter(metric => metric.primary === true)
  const visibleMetrics = folded
    ? (primaryMetrics.length > 0 ? primaryMetrics : view.metrics.slice(0, 4))
    : view.metrics

  return <div className={`answer-result-view${folded ? ' is-folded' : ' is-expanded'}`} data-answer-view="capstone-answer-view/1">
    <p className="answer-view-verdict">{view.verdict}</p>
    {visibleMetrics.length > 0 && (
      <div className={`answer-view-metrics${folded ? ' is-compact' : ''}`} role="list" aria-label={isZh ? '核心指标' : 'Key metrics'}>
        {visibleMetrics.map((metric, index) => {
          const highlight = metric.primary === true || (primaryMetrics.length === 0 && index === 0)
          return <div className={`answer-view-metric${highlight ? ' is-primary' : ''}`} role="listitem" key={`${metric.label}-${index}`}>
            <span className="answer-view-metric-label">{metric.label}</span>
            <span className="answer-view-metric-value">{metric.value}</span>
            {metric.note && <span className="answer-view-metric-note">{metric.note}</span>}
          </div>
        })}
      </div>
    )}
    {folded && view.summaryPoints && view.summaryPoints.length > 0 && (
      <ul className="answer-view-list answer-view-summary-points">
        {view.summaryPoints.map((point, index) => <li key={index}>{point}</li>)}
      </ul>
    )}
    {!folded && view.table && (
      <section className="answer-view-section" aria-label={view.table.title || (isZh ? '明细表' : 'Details table')}>
        {view.table.title && <h4 className="answer-view-heading">{view.table.title}</h4>}
        <div className="answer-view-table-wrap">
          <table className="answer-view-table">
            <thead>
              <tr>{view.table.columns.map((col, idx) => <th key={idx}>{col}</th>)}</tr>
            </thead>
            <tbody>
              {view.table.rows.map((row, rIdx) => (
                <tr key={rIdx}>{row.map((cell, cIdx) => <td key={cIdx}>{cell}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    )}
    {!folded && view.items && (
      <section className="answer-view-section" aria-label={view.items.title || (isZh ? '核心要点' : 'Key points')}>
        <h4 className="answer-view-heading">{view.items.title || (isZh ? '核心要点' : 'Key Points')}</h4>
        <ul className="answer-view-list">
          {view.items.entries.map((entry, index) => <li key={index}>{entry}</li>)}
        </ul>
      </section>
    )}
    {!folded && view.findings.length > 0 && (
      <section className="answer-view-section" aria-label={isZh ? '补充发现' : 'Key findings'}>
        <h4 className="answer-view-heading">{isZh ? '补充发现' : 'Key Findings'}</h4>
        <ul className="answer-view-list">
          {view.findings.map((item, index) => <li key={index}>{item}</li>)}
        </ul>
      </section>
    )}
    {view.limits.length > 0 && (
      <aside className={`answer-view-limits${folded ? ' is-compact' : ''}`} aria-label={isZh ? '边界与限制' : 'Limits'}>
        {folded ? (
          <p className="answer-view-limit-line">{view.limits[0]}</p>
        ) : (
          <>
            <h4 className="answer-view-heading is-limit">{isZh ? '边界与限制' : 'Limits'}</h4>
            <ul className="answer-view-list">
              {view.limits.map((item, index) => <li key={index}>{item}</li>)}
            </ul>
          </>
        )}
      </aside>
    )}
    {!folded && view.basis.length > 0 && (
      <section className="answer-view-section answer-view-basis" aria-label={isZh ? '口径与依据' : 'Scope and basis'}>
        <h4 className="answer-view-heading">{isZh ? '口径与依据' : 'Scope & Basis'}</h4>
        <dl className="answer-view-dl">
          {view.basis.map((item, index) => (
            <div className="answer-view-dl-row" key={`${item.label}-${index}`}>
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      </section>
    )}
  </div>
}
