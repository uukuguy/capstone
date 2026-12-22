import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Command, CornerDownLeft, FolderCheck, Layers, ListChecks, Network, PanelLeft, Search, Sparkles, X } from 'lucide-react'
import { navigateSession, sessionName, type SessionNavItem } from './sessionNavigationState'
import './wave4Workbench.css'

export type WorkbenchJumpAction = {
  id: string
  label: string
  view: string
  hint: string
}

const DEFAULT_ACTIONS: readonly WorkbenchJumpAction[] = [
  { id: 'jump-products', label: '打开制品目录', view: 'products', hint: '右侧工作台' },
  { id: 'jump-task-plan', label: '打开任务计划', view: 'task-plan', hint: '右侧工作台' },
  { id: 'jump-context', label: '打开上下文', view: 'instruction-context', hint: '右侧工作台' },
  { id: 'jump-source-topology', label: '打开电网图 / 真实电网算例', view: 'source-topology', hint: '右侧工作台' },
]

/** Keyboard-accessible Cmd+K quick palette for switching sessions, workbench tabs, and shell actions. */
export default function WorkspaceQuickPalette({
  open,
  onClose,
  sessions,
  currentId,
  onSelectSession = navigateSession,
  onJumpWorkbench = view => window.dispatchEvent(new CustomEvent('capstone-workbench-jump', { detail: { view } })),
  onToggleCopilot,
  copilotOpen = false,
  onToggleRailCompact,
  railCompact = false,
}: {
  open: boolean
  onClose: () => void
  sessions: readonly SessionNavItem[]
  currentId?: string
  onSelectSession?: (threadId: string) => void
  onJumpWorkbench?: (view: string) => void
  onToggleCopilot?: () => void
  copilotOpen?: boolean
  onToggleRailCompact?: () => void
  railCompact?: boolean
}) {
  const listboxId = useId()
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const returnFocusRef = useRef<HTMLElement | null>(null)

  const handleClose = () => {
    onClose()
    const target = returnFocusRef.current
    returnFocusRef.current = null
    if (target && target.isConnected) target.focus({ preventScroll: true })
  }

  useEffect(() => {
    if (!open) return
    if (!returnFocusRef.current && document.activeElement instanceof HTMLElement) {
      returnFocusRef.current = document.activeElement
    }
    setQuery('')
    setActiveIndex(0)
    queueMicrotask(() => inputRef.current?.focus({ preventScroll: true }))
  }, [open])

  const entries = useMemo(() => {
    const q = query.trim().toLowerCase()
    const matchedSessions = sessions
      .filter(item => {
        if (!q) return true
        return `${sessionName(item)} ${item.threadId} ${item.modelId ?? ''}`.toLowerCase().includes(q)
      })
      .slice(0, 12)
      .map(item => ({
        key: `session:${item.threadId}`,
        kind: 'session' as const,
        label: sessionName(item),
        meta: item.threadId === currentId ? '当前会话' : item.modelId || item.threadId,
        run: () => {
          onSelectSession(item.threadId)
          handleClose()
        },
      }))

    const shellCommands = [
      ...(onToggleCopilot
        ? [{
            key: 'cmd:copilot',
            kind: 'copilot' as const,
            label: copilotOpen ? '收起副驾' : '唤起副驾',
            keywords: 'copilot 副驾 问副驾 alt+j',
            meta: 'Alt + J',
            run: () => {
              onClose()
              returnFocusRef.current = null
              onToggleCopilot()
            },
          }]
        : []),
      ...(onToggleRailCompact
        ? [{
            key: 'cmd:rail-compact',
            kind: 'rail' as const,
            label: railCompact ? '展开导航栏' : '切换紧凑图标栏',
            keywords: 'sidebar rail 导航 侧栏 紧凑 展开 56px',
            meta: '左侧栏',
            run: () => {
              onToggleRailCompact()
              handleClose()
            },
          }]
        : []),
    ].filter(cmd => !q || `${cmd.label} ${cmd.keywords}`.toLowerCase().includes(q))

    const matchedActions = DEFAULT_ACTIONS
      .filter(action => !q || `${action.label} ${action.view}`.toLowerCase().includes(q))
      .map(action => ({
        key: `action:${action.id}`,
        kind: 'action' as const,
        view: action.view,
        label: action.label,
        meta: action.hint,
        run: () => {
          onJumpWorkbench(action.view)
          handleClose()
        },
      }))

    return [...matchedSessions, ...shellCommands, ...matchedActions]
  }, [sessions, currentId, query, onSelectSession, onJumpWorkbench, onToggleCopilot, copilotOpen, onToggleRailCompact, railCompact, onClose])

  if (!open) return null

  const boundedIndex = entries.length > 0 ? Math.min(activeIndex, entries.length - 1) : 0
  const activeOptionId = entries.length > 0 ? `${listboxId}-opt-${boundedIndex}` : undefined

  const renderIcon = (item: (typeof entries)[number]) => {
    if (item.kind === 'session') return <Command size={13} aria-hidden="true" />
    if (item.kind === 'copilot') return <Sparkles size={13} aria-hidden="true" />
    if (item.kind === 'rail') return <PanelLeft size={13} aria-hidden="true" />
    if (item.view === 'task-plan') return <ListChecks size={13} aria-hidden="true" />
    if (item.view === 'instruction-context') return <Layers size={13} aria-hidden="true" />
    if (item.view === 'products') return <FolderCheck size={13} aria-hidden="true" />
    return <Network size={13} aria-hidden="true" />
  }

  return createPortal(
    <div
      className="wb-palette-backdrop"
      onPointerDown={event => {
        if (event.target === event.currentTarget) handleClose()
      }}
    >
      <section
        className="wb-palette-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="工作空间快捷面板"
        onKeyDown={event => {
          if (event.key === 'Escape') {
            event.preventDefault()
            event.stopPropagation()
            handleClose()
          }
        }}
      >
        <div className="wb-palette-search-row">
          <Search size={15} aria-hidden="true" />
          <input
            ref={inputRef}
            type="search"
            aria-label="搜索会话或工作台功能"
            aria-controls={listboxId}
            aria-activedescendant={activeOptionId}
            placeholder="搜索会话标题、ID、副驾或工作台标签（如：任务计划、副驾）…"
            value={query}
            onChange={event => {
              setQuery(event.target.value)
              setActiveIndex(0)
            }}
            onKeyDown={event => {
              if (event.key === 'Escape') {
                event.preventDefault()
                event.stopPropagation()
                handleClose()
              } else if (event.key === 'ArrowDown' && entries.length > 0) {
                event.preventDefault()
                setActiveIndex(idx => (idx + 1) % entries.length)
              } else if (event.key === 'ArrowUp' && entries.length > 0) {
                event.preventDefault()
                setActiveIndex(idx => (idx - 1 + entries.length) % entries.length)
              } else if (event.key === 'Enter' && entries[boundedIndex]) {
                event.preventDefault()
                entries[boundedIndex].run()
              }
            }}
          />
          <button type="button" className="wb-icon-btn" aria-label="关闭快捷面板" onClick={handleClose}>
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <div id={listboxId} className="wb-palette-list" role="listbox" aria-label="快捷跳转结果">
          {entries.length === 0 ? (
            <p className="wb-palette-empty">未找到匹配的会话或工作台页面。</p>
          ) : (
            entries.map((item, idx) => (
              <div
                key={item.key}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={idx === boundedIndex}
              >
                <button
                  type="button"
                  className={`wb-palette-item${idx === boundedIndex ? ' is-active' : ''}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => item.run()}
                >
                  <span className="wb-palette-item-main">
                    {renderIcon(item)}
                    <span>{item.label}</span>
                  </span>
                  <span className="wb-palette-item-meta">{item.meta}</span>
                </button>
              </div>
            ))
          )}
        </div>

        <footer className="wb-palette-foot">
          <span>
            <CornerDownLeft size={11} aria-hidden="true" style={{ marginRight: 4, verticalAlign: '-1px' }} />
            Enter 跳转 · ↑/↓ 选择
          </span>
          <span>Esc 关闭并恢复焦点</span>
        </footer>
      </section>
    </div>,
    document.body,
  )
}
