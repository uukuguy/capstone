import { useId, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'
import './workbenchChrome.css'

/** Full-height container-query workbench shell shared across right-panel tabs. */
export default function WorkbenchShell({
  className = '',
  ariaLabel,
  topbar,
  documentHeader,
  railHeader,
  railContent,
  railFooter,
  railOpen = true,
  narrowSummary,
  narrowOpen = false,
  onNarrowOpenChange,
  inspector,
  inspectorOpen = false,
  footer,
  children,
}: {
  className?: string
  ariaLabel: string
  topbar?: ReactNode
  documentHeader?: ReactNode
  railHeader?: ReactNode
  railContent?: ReactNode
  railFooter?: ReactNode
  railOpen?: boolean
  narrowSummary?: ReactNode
  narrowOpen?: boolean
  onNarrowOpenChange?: (open: boolean) => void
  inspector?: ReactNode
  inspectorOpen?: boolean
  footer?: ReactNode
  children: ReactNode
}) {
  const narrowId = useId()
  return (
    <section className={`wb-root${className ? ` ${className}` : ''}`} aria-label={ariaLabel}>
      {narrowSummary && (
        <div className="wb-narrow-picker">
          <button
            type="button"
            className="wb-narrow-trigger"
            aria-expanded={narrowOpen}
            aria-controls={narrowId}
            onClick={() => onNarrowOpenChange?.(!narrowOpen)}
          >
            <span style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: 6, flex: 1 }}>
              {narrowSummary}
            </span>
            <ChevronDown size={14} aria-hidden="true" />
          </button>
          {narrowOpen && (
            <div id={narrowId} className="wb-narrow-popover">
              {railHeader && <div className="wb-rail-head">{railHeader}</div>}
              <div className="wb-rail-scroll">{railContent}</div>
              {railFooter && <div className="wb-rail-foot">{railFooter}</div>}
            </div>
          )}
        </div>
      )}
      {topbar && <header className="wb-topbar">{topbar}</header>}
      {documentHeader && <header className="wb-doc-head">{documentHeader}</header>}
      <div className="wb-body">
        {railOpen && railContent !== undefined && (
          <aside className="wb-rail" aria-label={`${ariaLabel}目录`}>
            {railHeader && <div className="wb-rail-head">{railHeader}</div>}
            <div className="wb-rail-scroll">{railContent}</div>
            {railFooter && <footer className="wb-rail-foot">{railFooter}</footer>}
          </aside>
        )}
        <div className="wb-stage-col">
          <div className={`wb-stage${inspectorOpen ? ' is-drawer-open' : ''}`}>
            {children}
          </div>
          {footer && <div className="wb-footer">{footer}</div>}
        </div>
        {inspectorOpen && inspector}
      </div>
    </section>
  )
}
