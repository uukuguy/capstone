import { useEffect, useId, type ReactNode, type RefObject } from 'react'
import { X } from 'lucide-react'

export type InspectorDrawerTab = {
  id: string
  label: string
  badge?: string | number
}

/** Responsive inspector drawer with Escape dismissal and focus return. */
export default function WorkbenchInspectorDrawer({
  open,
  title,
  onClose,
  returnFocusTo,
  tabs,
  selectedTab,
  onSelectTab,
  children,
}: {
  open: boolean
  title: string
  onClose: () => void
  returnFocusTo?: RefObject<HTMLElement | null>
  tabs?: readonly InspectorDrawerTab[]
  selectedTab?: string
  onSelectTab?: (id: string) => void
  children: ReactNode
}) {
  const headingId = useId()
  useEffect(() => {
    if (!open) return
    const handleKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      event.stopPropagation()
      onClose()
      returnFocusTo?.current?.focus({ preventScroll: true })
    }
    document.addEventListener('keydown', handleKey, true)
    return () => document.removeEventListener('keydown', handleKey, true)
  }, [open, onClose, returnFocusTo])

  if (!open) return null
  return (
    <aside className="wb-inspector" aria-labelledby={headingId}>
      <header className="wb-inspector-head">
        <strong id={headingId} style={{ fontSize: 12.5 }}>{title}</strong>
        <button
          type="button"
          className="wb-icon-btn"
          aria-label={`关闭${title}`}
          title="关闭 (Esc)"
          onClick={() => {
            onClose()
            returnFocusTo?.current?.focus({ preventScroll: true })
          }}
        >
          <X size={15} aria-hidden="true" />
        </button>
      </header>
      {tabs && tabs.length > 0 && (
        <div className="wb-inspector-tabs" role="tablist" aria-label={`${title}分栏`}>
          {tabs.map(tab => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              className="wb-inspector-tab"
              aria-selected={tab.id === selectedTab}
              onClick={() => onSelectTab?.(tab.id)}
            >
              <span>{tab.label}</span>
              {tab.badge !== undefined && <span className="wb-badge is-slate">{tab.badge}</span>}
            </button>
          ))}
        </div>
      )}
      <div className="wb-inspector-body">{children}</div>
    </aside>
  )
}
