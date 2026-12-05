import type { ReactNode } from 'react'
import { AlertCircle, AlertTriangle, Info } from 'lucide-react'
import './wave4Workbench.css'

export type BannerTone = 'info' | 'warning' | 'error'

/** Warm-paper unified top conversation banner replacing scattered raw status paragraphs. */
export default function WorkspaceStatusBanner({
  id,
  tone = 'info',
  summary,
  detail,
  actions,
}: {
  id?: string
  tone?: BannerTone
  summary: ReactNode
  detail?: ReactNode
  actions?: ReactNode
}) {
  const Icon = tone === 'error' ? AlertCircle : tone === 'warning' ? AlertTriangle : Info
  return (
    <div
      id={id}
      role={tone === 'error' ? 'alert' : 'status'}
      className={`ws-banner${tone === 'warning' ? ' is-warning' : tone === 'error' ? ' is-error' : ''}`}
    >
      <div className="ws-banner-row">
        <div className="ws-banner-main">
          <Icon size={14} aria-hidden="true" />
          <span>{summary}</span>
        </div>
        {actions && <div className="ws-banner-actions">{actions}</div>}
      </div>
      {detail && <div className="ws-banner-detail">{detail}</div>}
    </div>
  )
}
