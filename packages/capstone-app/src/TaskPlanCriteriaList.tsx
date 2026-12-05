import { CheckCircle2, Download, ExternalLink, FileCheck2, HelpCircle, XCircle } from 'lucide-react'
import type { NativeArtifact } from './nativeArtifacts'
import './taskPlanWorkbench.css'

export type CriterionVerdict = 'met' | 'unmet' | 'unknown'

export type TaskPlanCriterionItem = {
  label: string
  verdict?: CriterionVerdict
  explanation?: string
  references?: readonly string[]
  products?: readonly NativeArtifact[]
}

const VERDICT_COPY: Record<CriterionVerdict, { label: string; badgeClass: string }> = {
  met: { label: '已满足', badgeClass: 'wb-badge' },
  unmet: { label: '未满足', badgeClass: 'wb-badge is-danger' },
  unknown: { label: '待核实', badgeClass: 'wb-badge is-slate' },
}

function VerdictIcon({ verdict }: { verdict: CriterionVerdict }) {
  if (verdict === 'met') return <CheckCircle2 size={15} aria-hidden="true" style={{ color: 'var(--wb-emerald, #245b47)' }} />
  if (verdict === 'unmet') return <XCircle size={15} aria-hidden="true" style={{ color: 'var(--wb-danger, #9e3628)' }} />
  return <HelpCircle size={15} aria-hidden="true" style={{ color: 'var(--wb-muted, #55645c)' }} />
}

/** Displays acceptance criteria with Lucide vector status icons, explanations, and clickable evidence links. */
export default function TaskPlanCriteriaList({
  ariaLabel = '完成条件',
  title = '完成条件核对',
  items,
  onOpenProduct,
  onDownloadProduct,
  downloadingArtifactId,
}: {
  ariaLabel?: string
  title?: string
  items: readonly TaskPlanCriterionItem[]
  onOpenProduct?: (file: NativeArtifact) => void
  onDownloadProduct?: (file: NativeArtifact) => void
  downloadingArtifactId?: string
}) {
  if (items.length === 0) return null
  const metCount = items.filter(item => item.verdict === 'met').length

  return (
    <section className="wb-card tp-criteria-card" aria-label={ariaLabel}>
      <div className="wb-card-title">
        <span>{title}</span>
        <span className="wb-badge is-slate">{metCount}/{items.length} 已满足</span>
      </div>
      <ul className="tp-criteria-list">
        {items.map((item, index) => {
          const verdict: CriterionVerdict = item.verdict ?? 'unknown'
          const copy = VERDICT_COPY[verdict]
          return (
            <li key={index} className="tp-criterion-row">
              <div className="tp-criterion-head">
                <span className="tp-criterion-title">
                  <VerdictIcon verdict={verdict} />
                  <span>{item.label}</span>
                </span>
                <span className={copy.badgeClass}>{copy.label}</span>
              </div>
              {item.explanation && <p className="tp-criterion-note">{item.explanation}</p>}
              {((item.products && item.products.length > 0) || (item.references && item.references.length > 0)) && (
                <div className="tp-criterion-evidence">
                  {item.products?.map(file => (
                    <span key={file.artifact_id} className="tp-evidence-pair">
                      {onOpenProduct && (
                        <button
                          type="button"
                          className="wb-btn"
                          aria-label={`查看成果 ${file.file_name}`}
                          onClick={() => onOpenProduct(file)}
                        >
                          <ExternalLink size={12} aria-hidden="true" />
                          <span>{file.file_name}</span>
                        </button>
                      )}
                      {onDownloadProduct && (
                        <button
                          type="button"
                          className="wb-btn"
                          aria-label={`下载 ${file.file_name}`}
                          disabled={Boolean(downloadingArtifactId)}
                          onClick={() => onDownloadProduct(file)}
                        >
                          <Download size={12} aria-hidden="true" />
                          <span>{downloadingArtifactId === file.artifact_id ? '下载中…' : '下载'}</span>
                        </button>
                      )}
                    </span>
                  ))}
                  {item.references?.map((refText, refIndex) => (
                    <span key={refIndex} className="wb-badge is-slate">
                      <FileCheck2 size={11} aria-hidden="true" />
                      <span>{refText}</span>
                    </span>
                  ))}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
