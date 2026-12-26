import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { ChevronDown, History, MessageCircle, Settings2, Sparkles } from 'lucide-react'
import { useExecutionModeAction, useSkillCatalogAction } from './ThreadCommandMenu'
import {SessionCacheSetting} from './workspaceSessionCache'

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
  const executionMode = useExecutionModeAction()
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
    {open && <CloseSettingsContext.Provider value={close}><div id={panelId} className="thread-settings-popover" role="group" aria-label="对话设置" style={{ maxHeight: availableHeight }}>{children}{skillCatalog && <button type="button" className="thread-settings-item" aria-label="技能目录" title="查看已安装技能" aria-expanded={skillCatalog.isOpen} disabled={skillCatalog.disabled} onClick={() => { close(); skillCatalog.open() }}><Sparkles aria-hidden="true" /><span>技能目录</span></button>}
      {executionMode?.canAnswerOnly && <button type="button"
        className={'thread-settings-item' + (executionMode.isAnswerOnly ? ' is-active' : '')}
        aria-label="仅回答" aria-pressed={executionMode.isAnswerOnly}
        title="仅使用对话内容，关闭查数、工具和文件操作。选项保存在当前会话。"
        disabled={executionMode.disabled}
        onClick={() => { executionMode.selectMode(executionMode.isAnswerOnly ? undefined : 'answer_only'); close() }}>
        <MessageCircle aria-hidden="true" /><span>仅回答</span>
        <small className="thread-settings-item-state">{executionMode.isAnswerOnly ? '已启用' : '不调用工具'}</small>
      </button>}
      {executionMode?.enabled && <button type="button" className={`thread-settings-item${executionMode.isClassicFallback ? ' is-active' : ''}`} aria-label="经典执行模式（回退）" aria-pressed={executionMode.isClassicFallback} title="默认按任务状态执行，排障或对比时可以切回经典模式" disabled={executionMode.disabled} onClick={() => { executionMode.selectMode(executionMode.isClassicFallback ? undefined : 'standard'); close() }}><History aria-hidden="true" /><span>经典模式（回退）</span><small className="thread-settings-item-state">{executionMode.isClassicFallback ? '已启用' : '关闭'}</small></button>}<SessionCacheSetting/></div></CloseSettingsContext.Provider>}
  </div>
}
