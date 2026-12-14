import { AlertTriangle, Database, RefreshCw, Send, ShieldCheck } from 'lucide-react'
import type { ArtifactSourcesReport, ArtifactVerifiedSource } from './artifactStudioClient'

const KIND_LABELS: Record<ArtifactVerifiedSource['kind'], string> = {
  grid_authority: '电网权威结果',
  reviewed_retrieval: '受审数据检索',
  enterprise_resource: '企业大文件切片',
  product_ref: '关联产物引用',
}

function formatByteScale(totalBytes?: number): string {
  if (!totalBytes || totalBytes <= 0) return '0 B'
  const gib = totalBytes / (1024 * 1024 * 1024)
  if (gib >= 1) return `${gib.toFixed(2)} GiB`
  const mib = totalBytes / (1024 * 1024)
  if (mib >= 1) return `${mib.toFixed(1)} MiB`
  return `${Math.ceil(totalBytes / 1024)} KiB`
}

export function ArtifactSourcesDrawer({
  report,
  artifactTitle,
  readOnly = false,
  onRebind,
  onEscalateRecalculate,
}: {
  report: ArtifactSourcesReport
  artifactTitle: string
  readOnly?: boolean
  onRebind?: (source: ArtifactVerifiedSource) => void
  onEscalateRecalculate?: (draftInstruction: string) => void
}) {
  return (
    <aside className="wb-card capstone-artifact-sources-drawer" aria-label="制品权威数据来源">
      <div className="capstone-artifact-sources-head">
        <div>
          <h4>数据来源与权威溯源 · {artifactTitle}</h4>
          <div className="capstone-artifact-sources-trust-badges">
            <span className="sg-badge sg-badge--verified">
              <ShieldCheck size={12} aria-hidden="true" /> 上游权威只读 · 指纹不可篡改
            </span>
            <span className="sg-badge sg-badge--knowledge-only">展示与编排层可编辑 · 不回写 Authority</span>
          </div>
        </div>
        {report.has_stale_sources && (
          <span className="sg-badge sg-badge--gap" role="status">
            <AlertTriangle size={12} aria-hidden="true" /> 上游数据已更新（{report.stale_count} 项过期）
          </span>
        )}
      </div>

      {report.sources.length === 0 ? (
        <p className="wb-prod-status">当前制品暂未绑定上游权威结果或受审检索切片。</p>
      ) : (
        <ul className="wb-prod-list">
          {report.sources.map(src => {
            const totalBytes = src.bounded_slice?.total_bytes ?? 0
            const showSlice = Boolean(src.bounded_slice?.truncated || totalBytes >= 10 * 1024 * 1024)
            const refSummary = src.kind === 'grid_authority'
              ? `${src.model_id || 'model'} · ${src.model_revision || 'rev'} · result=${src.result_id || ''}`
              : `${src.resource_id || src.product_id || ''} · v${src.version ?? '-'}`
            return (
              <li key={src.source_id} className="wb-card" data-source-id={src.source_id}>
                <div className="capstone-artifact-source-row">
                  <strong>
                    <Database size={13} aria-hidden="true" /> {src.display_label}
                  </strong>
                  <span className="wb-badge is-slate">{KIND_LABELS[src.kind] ?? src.kind}</span>
                  <span className="sg-badge sg-badge--verified">verified · {src.immutable_fingerprint.slice(0, 12)}</span>
                </div>
                <div className="capstone-artifact-source-meta">
                  <span>{refSummary}</span>
                  {showSlice && src.bounded_slice && (
                    <span className="wb-badge is-slate">
                      已截取有界切片：{src.bounded_slice.slice_rows ?? 0} / {src.bounded_slice.total_rows ?? 0} 行
                      {totalBytes > 0 ? ` · 原文件 ${formatByteScale(totalBytes)} 不载入编辑器` : ''}
                    </span>
                  )}
                </div>
                {src.freshness === 'stale' && (
                  <div className="capstone-artifact-source-stale">
                    <span className="sg-badge sg-badge--gap">
                      上游数据已更新（当前引用版本已过期）
                      {src.stale_reason ? ` · ${src.stale_reason}` : ''}
                      {src.latest_ref ? ` · 最新=${src.latest_ref}` : ''}
                    </span>
                    <div className="capstone-artifact-outcome-actions">
                      {!readOnly && onRebind && (
                        <button type="button" className="wb-btn" onClick={() => onRebind(src)}>
                          <RefreshCw size={12} aria-hidden="true" /> 重绑最新数据
                        </button>
                      )}
                      {onEscalateRecalculate && (
                        <button
                          type="button"
                          className="wb-btn is-primary"
                          onClick={() => onEscalateRecalculate(
                            `制品《${artifactTitle}》引用的权威来源「${src.display_label}」(${refSummary}) 已过期${src.latest_ref ? `，最新为 ${src.latest_ref}` : ''}，请在主会话重新校验并计算后刷新切片。`,
                          )}
                        >
                          <Send size={12} aria-hidden="true" /> 发给主会话重算
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </aside>
  )
}
