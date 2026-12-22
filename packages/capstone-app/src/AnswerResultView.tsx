import {readableField, readerLabels} from './readerAdmission'
import './AnswerResultView.css'

// Structured fields are plain text with optional strong emphasis. Keep URLs,
// HTML, code spans and unmatched markers inert, including in compact cards.
function field(text: string) {
  if (!text.includes('**')) return text
  const parts = []
  let start = 0
  for (const {index, end, label} of readerLabels(text, 'field')) {
    parts.push(text.slice(start, index), <strong key={index}>{label}</strong>)
    start = end
  }
  return start ? [...parts, text.slice(start)] : text
}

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
  typeof v === 'string' && v.trim().length > 0 && v.length <= max && readableField(v)

const clipText = (v: unknown, max: number): string | undefined => {
  if (typeof v !== 'string') return undefined
  const t = v.trim()
  return t && t.length <= max && readableField(t) ? t : undefined
}

// The server owns decoding and repair. Render only a typed projection it returned.
export function parseAnswerView(raw: unknown): AnswerView | undefined {
  if (!isRecord(raw) || raw.schema !== 'capstone-answer-view/1') return
  const verdict = clipText(raw.verdict, 600)
  if (!verdict) return
  const summaryPoints = Array.isArray(raw.summary_points)
    ? raw.summary_points.slice(0, 4).map(item => clipText(item, 280)).filter((item): item is string => Boolean(item))
    : []
  const metrics: AnswerViewMetric[] = []
  if (Array.isArray(raw.metrics)) {
    for (const item of raw.metrics.slice(0, 16)) {
      if (!isRecord(item) || !nonEmpty(item.label, 80) || !nonEmpty(item.value, 120)) continue
      const note = clipText(item.note, 180)
      metrics.push({
        label: item.label.trim(),
        value: item.value.trim(),
        ...(note ? { note } : {}),
        ...(typeof item.primary === 'boolean' ? { primary: item.primary } : {}),
      })
    }
  }
  let table: AnswerViewTable | undefined
  if (isRecord(raw.table) && Array.isArray(raw.table.columns) && Array.isArray(raw.table.rows)) {
    const columns = raw.table.columns.slice(0, 8).map(c => clipText(c, 64)).filter((c): c is string => Boolean(c))
    if (columns.length > 0 && columns.length === raw.table.columns.length) {
      const rows = raw.table.rows.slice(0, 24)
        .filter((r): r is unknown[] => Array.isArray(r) && r.length === columns.length)
        .map(r => r.map(cell => (typeof cell === 'string' && cell.trim()) ? clipText(cell, 200) ?? '—' : '—'))
      if (rows.length > 0) {
        const title = clipText(raw.table.title, 100)
        table = {
          ...(title ? { title } : {}),
          columns,
          rows,
        }
      }
    }
  }
  let items: AnswerViewItems | undefined
  if (isRecord(raw.items) && Array.isArray(raw.items.entries)) {
    const entries = raw.items.entries.slice(0, 12).map(e => clipText(e, 360)).filter((e): e is string => Boolean(e))
    if (entries.length > 0) {
      const title = clipText(raw.items.title, 100)
      items = {
        ...(title ? { title } : {}),
        entries,
      }
    }
  }
  const findings = Array.isArray(raw.findings)
    ? raw.findings.slice(0, 12).map(item => clipText(item, 360)).filter((item): item is string => Boolean(item))
    : []
  const limits = Array.isArray(raw.limits)
    ? raw.limits.slice(0, 12).map(item => clipText(item, 360)).filter((item): item is string => Boolean(item))
    : []
  const basis: AnswerViewBasisItem[] = []
  if (Array.isArray(raw.basis)) {
    for (const item of raw.basis.slice(0, 12)) {
      if (!isRecord(item)) continue
      const label = clipText(item.label, 80)
      const value = clipText(item.value, 480)
      if (label && value) basis.push({ label, value })
    }
  }
  return {
    schema: 'capstone-answer-view/1',
    verdict,
    ...(summaryPoints.length > 0 ? { summaryPoints } : {}),
    metrics,
    ...(table ? { table } : {}),
    ...(items ? { items } : {}),
    findings,
    limits,
    basis,
  }
}

// Passed via the public event contract, independently of the downloadable files.

export default function AnswerResultView({ view, folded }: { view: AnswerView; folded: boolean }) {
  const isZh = /[\u3400-\u9fff]/.test(view.verdict)
  const primaryMetrics = view.metrics.filter(metric => metric.primary === true)
  const visibleMetrics = folded
    ? (primaryMetrics.length > 0 ? primaryMetrics : view.metrics.slice(0, 4))
    : view.metrics

  return <div className={`answer-result-view${folded ? ' is-folded' : ' is-expanded'}`} data-answer-view="capstone-answer-view/1">
    <p className="answer-view-verdict">{field(view.verdict)}</p>
    {visibleMetrics.length > 0 && (
      <div className={`answer-view-metrics${folded ? ' is-compact' : ''}`} role="list" aria-label={isZh ? '核心指标' : 'Key metrics'}>
        {visibleMetrics.map((metric, index) => {
          const highlight = metric.primary === true || (primaryMetrics.length === 0 && index === 0)
          return <div className={`answer-view-metric${highlight ? ' is-primary' : ''}`} role="listitem" key={`${metric.label}-${index}`}>
            <span className="answer-view-metric-label">{field(metric.label)}</span>
            <span className="answer-view-metric-value">{field(metric.value)}</span>
            {metric.note && <span className="answer-view-metric-note">{field(metric.note)}</span>}
          </div>
        })}
      </div>
    )}
    {folded && view.summaryPoints && view.summaryPoints.length > 0 && (
      <ul className="answer-view-list answer-view-summary-points">
        {view.summaryPoints.map((point, index) => <li key={index}>{field(point)}</li>)}
      </ul>
    )}
    {!folded && view.table && (
      <section className="answer-view-section" aria-label={view.table.title || (isZh ? '明细表' : 'Details table')}>
        {view.table.title && <h4 className="answer-view-heading">{field(view.table.title)}</h4>}
        <div className="answer-view-table-wrap">
          <table className="answer-view-table">
            <thead>
              <tr>{view.table.columns.map((col, idx) => <th key={idx}>{field(col)}</th>)}</tr>
            </thead>
            <tbody>
              {view.table.rows.map((row, rIdx) => (
                <tr key={rIdx}>{row.map((cell, cIdx) => <td key={cIdx}>{field(cell)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    )}
    {!folded && view.items && (
      <section className="answer-view-section" aria-label={view.items.title || (isZh ? '核心要点' : 'Key points')}>
        <h4 className="answer-view-heading">{field(view.items.title || (isZh ? '核心要点' : 'Key Points'))}</h4>
        <ul className="answer-view-list">
          {view.items.entries.map((entry, index) => <li key={index}>{field(entry)}</li>)}
        </ul>
      </section>
    )}
    {!folded && view.findings.length > 0 && (
      <section className="answer-view-section" aria-label={isZh ? '补充发现' : 'Key findings'}>
        <h4 className="answer-view-heading">{isZh ? '补充发现' : 'Key Findings'}</h4>
        <ul className="answer-view-list">
          {view.findings.map((item, index) => <li key={index}>{field(item)}</li>)}
        </ul>
      </section>
    )}
    {!folded && view.limits.length > 0 && (
      <aside className="answer-view-limits" aria-label={isZh ? '边界与限制' : 'Limits'}>
        <h4 className="answer-view-heading is-limit">{isZh ? '边界与限制' : 'Limits'}</h4>
        <ul className="answer-view-list">
          {view.limits.map((item, index) => <li key={index}>{field(item)}</li>)}
        </ul>
      </aside>
    )}
    {!folded && view.basis.length > 0 && (
      <section className="answer-view-section answer-view-basis" aria-label={isZh ? '口径与依据' : 'Scope and basis'}>
        <h4 className="answer-view-heading">{isZh ? '口径与依据' : 'Scope & Basis'}</h4>
        <dl className="answer-view-dl">
          {view.basis.map((item, index) => (
            <div className="answer-view-dl-row" key={`${item.label}-${index}`}>
              <dt>{field(item.label)}</dt>
              <dd>{field(item.value)}</dd>
            </div>
          ))}
        </dl>
      </section>
    )}
  </div>
}
