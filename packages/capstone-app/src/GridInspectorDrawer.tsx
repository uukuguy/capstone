import { useState, type ReactNode, type RefObject } from 'react'
import { MessageSquarePlus, Send } from 'lucide-react'
import WorkbenchInspectorDrawer, { type InspectorDrawerTab } from './WorkbenchInspectorDrawer'
import './wave4Workbench.css'

/** Shared 3-tab inspector drawer for GridSourceWorkspace and ElectricalModelWorkspace. */
export default function GridInspectorDrawer({
  open,
  title = '检视与提问',
  onClose,
  returnFocusTo,
  elementContent,
  sourceContent,
  gapCount,
  question,
  onQuestionChange,
  onDraftQuestion,
  onSubmitQuestion,
  asking = false,
  askHint = '保存当前来源摘要并打开问题草稿，由你确认发送。现有会话的计算模型保持原选择。',
}: {
  open: boolean
  title?: string
  onClose: () => void
  returnFocusTo?: RefObject<HTMLElement | null>
  elementContent?: ReactNode
  sourceContent: ReactNode
  gapCount?: number
  question?: string
  onQuestionChange?: (next: string) => void
  onDraftQuestion?: (text: string) => void
  onSubmitQuestion?: (text: string) => void
  asking?: boolean
  askHint?: string
}) {
  const showAsk = Boolean(onSubmitQuestion || onDraftQuestion)
  const [tab, setTab] = useState<'element' | 'sources' | 'ask'>(elementContent ? 'element' : 'sources')

  const tabs: InspectorDrawerTab[] = [
    ...(elementContent ? [{ id: 'element', label: '选中元件' }] : []),
    { id: 'sources', label: '来源与缺口', badge: gapCount || undefined },
    ...(showAsk ? [{ id: 'ask', label: '视图提问' }] : []),
  ]
  const resolvedTab = tabs.some(item => item.id === tab) ? tab : tabs[0]?.id ?? 'sources'
  const trimmedQuestion = (question ?? '').trim()

  return (
    <WorkbenchInspectorDrawer
      open={open}
      title={title}
      onClose={onClose}
      returnFocusTo={returnFocusTo}
      tabs={tabs}
      selectedTab={resolvedTab}
      onSelectTab={id => setTab(id as 'element' | 'sources' | 'ask')}
    >
      {resolvedTab === 'element' && elementContent}
      {resolvedTab === 'sources' && sourceContent}
      {resolvedTab === 'ask' && showAsk && (
        <section className="wb-card" aria-label="基于当前源视图提问">
          <div className="wb-card-title">
            <span>基于此源视图提问</span>
          </div>
          <div className="tp-settings-form">
            <label>
              <span>问题内容</span>
              <textarea
                rows={4}
                aria-label="基于此源视图提问"
                value={question ?? ''}
                onChange={event => onQuestionChange?.(event.target.value)}
                style={{
                  width: '100%',
                  padding: '7px 9px',
                  borderRadius: 6,
                  border: '1px solid var(--wb-line, #d6dcd0)',
                  background: '#fff',
                  font: 'inherit',
                  fontSize: 12,
                  color: 'var(--wb-ink-strong, #15251e)',
                }}
              />
            </label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {onDraftQuestion && (
                <button
                  type="button"
                  className="wb-btn"
                  disabled={!trimmedQuestion}
                  onClick={() => trimmedQuestion && onDraftQuestion(trimmedQuestion)}
                >
                  <MessageSquarePlus size={12} aria-hidden="true" />
                  带入对话输入框
                </button>
              )}
              {onSubmitQuestion && (
                <button
                  type="button"
                  className="wb-btn is-primary"
                  disabled={asking || !trimmedQuestion}
                  onClick={() => trimmedQuestion && onSubmitQuestion(trimmedQuestion)}
                >
                  <Send size={12} aria-hidden="true" />
                  {asking ? '正在准备资料…' : '在独立源拓扑会话中提问'}
                </button>
              )}
            </div>
            <p className="wb-muted-note" style={{ margin: 0, fontSize: 11.5, color: 'var(--wb-muted, #55645c)' }}>
              {askHint}
            </p>
          </div>
        </section>
      )}
    </WorkbenchInspectorDrawer>
  )
}
