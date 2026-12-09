import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { ChevronDown, Settings2, Sparkles } from 'lucide-react'
import { useSkillCatalogAction } from './ThreadCommandMenu'
import {SessionCacheSetting} from './workspaceSessionCache'
import {AlignmentAutoContinueSetting} from './AlignmentCheckpointCard'

const CloseSettingsContext = createContext<() => void>(() => {})
export const useCloseThreadSettings = () => useContext(CloseSettingsContext)

/** One presentation entry shared by the real App and isolated Thread views. */
export default function ThreadSettingsMenu({ children, triggerRef }: { children: ReactNode; triggerRef?: RefObject<HTMLButtonElement | null> }) {
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  const [availableHeight, setAvailableHeight] = useState<number>()
  const panelId = useId()
  const skillCatalog = useSkillCatalogAction()
  function close() { setOpen(false); trigger.current?.focus({ preventScroll: true }) }
  useLayoutEffect(() => {
    if (!open) return
    const measure = () => {
      const rect = trigger.current?.getBoundingClientRect()
      if (!rect?.height) return
      const boundary = root.current?.closest('.capstone-assistant-thread')?.getBoundingClientRect().top || 0
      setAvailableHeight(Math.max(0, rect.top - Math.max(8, boundary + 8) - 8))
    }
    measure()
    window.addEventListener('resize', measure)
    document.addEventListener('scroll', measure, true)
    return () => { window.removeEventListener('resize', measure); document.removeEventListener('scroll', measure, true) }
  }, [open])
  useEffect(() => {
    if (!open) return
    const outside = (event: Event) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false)
    }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') close() }
    document.addEventListener('click', outside, true)
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('click', outside, true); document.removeEventListener('pointerdown', outside, true); document.removeEventListener('keydown', escape) }
  }, [open])
  return <div ref={root} className={`thread-settings-menu${open ? ' is-open' : ''}`} onBlur={(event) => {
    if (event.relatedTarget instanceof Node && !event.currentTarget.contains(event.relatedTarget)) setOpen(false)
  }}>
    <button ref={node=>{trigger.current=node;if(triggerRef)triggerRef.current=node}} type="button" className="thread-settings-trigger" aria-label="对话设置" title="对话设置" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}><Settings2 aria-hidden="true" /><span>设置</span><ChevronDown aria-hidden="true" /></button>
    {open && <CloseSettingsContext.Provider value={close}><div id={panelId} className="thread-settings-popover" role="group" aria-label="对话设置" style={{ maxHeight: availableHeight }}>{children}{skillCatalog && <button type="button" className="thread-settings-item" aria-label="技能目录" title="查看已安装技能" aria-expanded={skillCatalog.isOpen} disabled={skillCatalog.disabled} onClick={() => { close(); skillCatalog.open() }}><Sparkles aria-hidden="true" /><span>技能目录</span></button>}<SessionCacheSetting/><AlignmentAutoContinueSetting/></div></CloseSettingsContext.Provider>}
  </div>
}
