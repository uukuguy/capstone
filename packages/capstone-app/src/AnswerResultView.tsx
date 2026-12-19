import './AnswerResultView.css'

export type AnswerViewMetric = {
  label: string
  value: string
  note?: string
}

export type AnswerViewBasisItem = {
  label: string
  value: string
}

export type AnswerView = {
  schema: 'capstone-answer-view/1'
  verdict: string
  metrics: readonly AnswerViewMetric[]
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
  const metrics: AnswerViewMetric[] = []
  if (Array.isArray(raw.metrics)) {
    for (const item of raw.metrics.slice(0, 16)) {
      if (!isRecord(item) || !nonEmpty(item.label, 80) || !nonEmpty(item.value, 120)) continue
      metrics.push({
        label: item.label.trim(),
        value: item.value.trim(),
        ...(nonEmpty(item.note, 140) ? { note: item.note.trim() } : {}),
      })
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
    metrics,
    findings,
    limits,
    basis,
  }
}

export default function AnswerResultView({ view, folded }: { view: AnswerView; folded: boolean }) {
  const isZh = /[\u3400-\u9fff]/.test(view.verdict)
  const visibleMetrics = folded ? view.metrics.slice(0, 4) : view.metrics

  return <div className={`answer-result-view${folded ? ' is-folded' : ' is-expanded'}`} data-answer-view="capstone-answer-view/1">
    <p className="answer-view-verdict">{view.verdict}</p>
    {visibleMetrics.length > 0 && (
      <div className={`answer-view-metrics${folded ? ' is-compact' : ''}`} role="list" aria-label={isZh ? '核心指标' : 'Key metrics'}>
        {visibleMetrics.map((metric, index) => (
          <div className={`answer-view-metric${index === 0 ? ' is-primary' : ''}`} role="listitem" key={`${metric.label}-${index}`}>
            <span className="answer-view-metric-label">{metric.label}</span>
            <span className="answer-view-metric-value">{metric.value}</span>
            {metric.note && <span className="answer-view-metric-note">{metric.note}</span>}
          </div>
        ))}
      </div>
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
          <p className="answer-view-limit-line">{view.limits.slice(0, 2).join(isZh ? '；' : '; ')}</p>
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
