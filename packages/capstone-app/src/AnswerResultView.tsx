import './AnswerResultView.css'

// Structured fields are plain text with optional strong emphasis. Keep URLs,
// HTML, code spans and unmatched markers inert, including in compact cards.
function field(text: string) {
  if (!text.includes('**')) return text
  const parts = []
  let start = 0
  for (const match of text.matchAll(/\x60+[^\x60\n]*\x60+|(?<![\\*])\*\*(?!\s)([^*\n\x60]+)(?<![\s\\])\*\*(?!\*)/gu)) {
    if (!match[1]) continue
    parts.push(text.slice(start, match.index), <strong key={match.index}>{match[1]}</strong>)
    start = match.index + match[0].length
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
  typeof v === 'string' && v.trim().length > 0 && v.length <= max

const clipText = (v: unknown, max: number): string | undefined => {
  if (typeof v !== 'string') return undefined
  const t = v.trim()
  if (!t) return undefined
  return t.length <= max ? t : `${t.slice(0, max - 1).trimEnd()}…`
}

const CONTAINER_OWNED_KEYS: Record<string, ReadonlySet<string>> = {
  table: new Set(['title', 'columns', 'rows']),
  items: new Set(['title', 'entries']),
  report: new Set(['worthy', 'title', 'formats', 'reason']),
}
const HOISTABLE_TOP_KEYS = new Set(['summary_points', 'metrics', 'table', 'items', 'findings', 'limits', 'basis', 'report'])

function hoistMisnestedSections(raw: Record<string, unknown>): Record<string, unknown> {
  if (raw.schema !== 'capstone-answer-view/1') return raw
  const out: Record<string, unknown> = { ...raw }
  for (let pass = 0; pass < 3; pass++) {
    let moved = false
    for (const [containerKey, owned] of Object.entries(CONTAINER_OWNED_KEYS)) {
      const sub = out[containerKey]
      if (!isRecord(sub)) continue
      const stray = Object.keys(sub).filter(k => !owned.has(k) && HOISTABLE_TOP_KEYS.has(k))
      if (stray.length === 0) continue
      const cleanedSub: Record<string, unknown> = { ...sub }
      for (const k of stray) {
        const val = cleanedSub[k]
        delete cleanedSub[k]
        if (!(k in out)) out[k] = val
        moved = true
      }
      out[containerKey] = cleanedSub
    }
    if (!moved) break
  }
  return out
}

function repairUnclosedAnswerJson(candidate: string): string | undefined {
  if (!candidate.startsWith('{') || !candidate.includes('capstone-answer-view/1')) return undefined
  const stack: string[] = []
  let inString = false
  let escaped = false
  for (let i = 0; i < candidate.length; i++) {
    const ch = candidate[i]
    if (inString) {
      if (escaped) { escaped = false }
      else if (ch === '\\') { escaped = true }
      else if (ch === '"') { inString = false }
      continue
    }
    if (ch === '"') { inString = true; continue }
    if (ch === '{') { stack.push('}') }
    else if (ch === '[') { stack.push(']') }
    else if (ch === '}' || ch === ']') {
      if (stack.length > 0 && stack[stack.length - 1] === ch) {
        stack.pop()
      } else {
        return undefined
      }
    }
  }
  if (stack.length === 0 && !inString) return undefined
  let repaired = candidate
  if (inString) {
    if (escaped) repaired = repaired.slice(0, -1)
    repaired += '"'
  }
  repaired = repaired.replace(/[,:\s]+$/, '')
  return repaired + stack.reverse().join('')
}

export function parseAnswerView(rawInput: unknown): AnswerView | undefined {
  if (!isRecord(rawInput) || rawInput.schema !== 'capstone-answer-view/1') return
  const raw = hoistMisnestedSections(rawInput)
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
  const slice = end > 0 ? candidate.slice(0, end) : repairUnclosedAnswerJson(candidate)
  if (!slice) return
  try {
    return parseAnswerView(JSON.parse(slice))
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
