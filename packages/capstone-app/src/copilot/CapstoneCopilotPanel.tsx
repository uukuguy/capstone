import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useCapstoneCopilot } from './useCapstoneCopilot'
import type {
  CapstoneActionProposal,
  CapstoneAppContext,
  CapstoneCopilotClientConfig,
  CopilotQuickAction,
  CopilotMessage,
  CopilotHostListener,
  VerifiedGatewayCallTrace,
} from './types'
import './CapstoneCopilotPanel.css'

export interface CopilotLabels {
  send: string
  stop: string
  apply: string
  dismiss: string
  attempt: string
  selectAttempt: string
}

export interface CapstoneCopilotPanelProps {
  className?: string
  hideHeader?: boolean
  labels?: Partial<CopilotLabels>
  headerActions?: ReactNode
  emptyState?: ReactNode
  renderMessageContent?: (message: Readonly<CopilotMessage>) => ReactNode
  onHostEvent?: CopilotHostListener
  threadId: string | null
  /** For a new, keyed panel, allocate its private Thread only on first send. */
  createThread?: () => Promise<string>
  sendDisabled?: boolean
  title?: string
  placeholder?: string
  clientConfig?: CapstoneCopilotClientConfig
  appContext?: CapstoneAppContext | null
  workMode?: 'standard' | 'aligned' | 'answer_only'
  quickActions?: CopilotQuickAction[]
  onApplyProposal?: (proposal: CapstoneActionProposal, operationId: string) => void | Promise<void>
  onDismissProposal?: (proposal: CapstoneActionProposal) => void | Promise<void>
  onDistill?: (traces: VerifiedGatewayCallTrace[]) => void | Promise<void>
  distillLabel?: string
}

export function CapstoneCopilotPanel({
  className, hideHeader = false, labels, headerActions, emptyState, renderMessageContent, onHostEvent,
  threadId: suppliedThread, createThread, sendDisabled,
  title = 'Capstone Copilot',
  placeholder = 'Ask Copilot to inspect data or prepare a structured proposal...',
  clientConfig,
  appContext = null,
  workMode = 'aligned',
  quickActions = [],
  onApplyProposal,
  onDismissProposal,
  onDistill,
  distillLabel = 'Solidify Verified Calls',
}: CapstoneCopilotPanelProps) {
  const [ownedThread, setOwnedThread] = useState<string>()
  const threadId = suppliedThread ?? ownedThread ?? null
  const [creating, setCreating] = useState(false)
  const [creationError, setCreationError] = useState('')
  const firstTurn = useRef<{prompt:string; workMode?: CopilotQuickAction['workMode']; context:CapstoneAppContext|null} | undefined>(undefined)
  const disabled = (!threadId && !createThread) || creating
  const [draft, setDraft] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const [draftMode, setDraftMode] = useState<CopilotQuickAction['workMode']>()
  const [attemptId, setAttemptId] = useState('')
  const [selectedCalls, setSelectedCalls] = useState<VerifiedGatewayCallTrace[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [traceError, setTraceError] = useState('')
  const traceEpoch = useRef(0)
  const {
    messages,
    proposals,
    verifiedGatewayCalls,
    streaming,
    error,
    sendMessage,
    abort,
    applyProposal,
    dismissProposal,
    loadAttemptCalls,
  } = useCapstoneCopilot({
    onHostEvent,
    threadId,
    clientConfig,
    appContext,
    workMode,
    onApplyProposal,
    onDismissProposal,
  })

  const pendingProposals = proposals.filter((item) => item.status === 'pending' || item.status === 'applying')
  const attemptIds = [...new Set(verifiedGatewayCalls.map(call => call.attempt_id).filter((id): id is string => !!id))]
  useLayoutEffect(() => {
    traceEpoch.current += 1
    setDraft('')
    setDraftMode(undefined)
    setAttemptId('')
    setSelectedCalls([])
    setSelectedIds([])
    setTraceError('')
  }, [threadId, clientConfig?.workTargetId, clientConfig?.apiBaseUrl, clientConfig?.workspace, clientConfig?.authMode])

  useEffect(() => {
    if (suppliedThread || !ownedThread || !firstTurn.current) return
    const turn = firstTurn.current
    firstTurn.current = undefined
    void sendMessage(turn.prompt, turn.workMode, turn.context)
  }, [ownedThread, suppliedThread, sendMessage])

  const submit = async (text: string, mode?: CopilotQuickAction['workMode']) => {
    if (!text.trim() || disabled || sendDisabled || streaming || firstTurn.current) return
    if (!threadId && createThread) {
      setCreating(true)
      setCreationError('')
      firstTurn.current = {prompt:text, workMode:mode, context:appContext}
      try {
        const id = await createThread()
        if (!id) throw new Error('Missing thread')
        setOwnedThread(id)
      } catch {
        firstTurn.current = undefined
        setCreationError('无法确认会话是否已创建。请先检查会话列表。')
      } finally {
        setCreating(false)
      }
      return
    }
    if (text === draft) {
      setDraft('')
      setDraftMode(undefined)
    }
    void sendMessage(text, mode)
  }
  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    void submit(draft, draftMode)
  }

  return (
    <aside className={['capstone-copilot', className].filter(Boolean).join(' ')} aria-label={title}>
      {!hideHeader && (
        <div className="capstone-copilot__header">
          <span className="capstone-copilot__title">{title}</span>
          {headerActions}
          {streaming && (
            <button type="button" className="capstone-copilot__btn" onClick={abort}>
              {labels?.stop ?? 'Stop'}
            </button>
          )}
        </div>
      )}

      {quickActions.length > 0 && (
        <div className="capstone-copilot__quick-actions">
          {quickActions.map((action) => (
            <button
              key={action.id}
              type="button"
              className="capstone-copilot__quick-btn"
              disabled={disabled || streaming}
              onClick={() => {
                if (action.behavior !== 'draft') return void submit(action.prompt, action.workMode)
                setDraft(action.prompt)
                setDraftMode(action.workMode)
                input.current?.focus()
              }}
            >
              {action.label}
            </button>
          ))}
        </div>
      )}

      <div className="capstone-copilot__messages" role="log" aria-live="polite">
        {!messages.length && !pendingProposals.length && !error && emptyState}
        {messages.map((msg) => (
          <div key={msg.id} className={`capstone-copilot__msg capstone-copilot__msg--${msg.role}`}>
            <div>
              {renderMessageContent
                ? renderMessageContent(msg)
                : msg.content || (msg.status === 'streaming' ? (
                  <span className="capstone-copilot__streaming">
                    <span className="capstone-copilot__streaming-dot" aria-hidden="true" />
                    正在处理…
                  </span>
                ) : '')}
            </div>
            {msg.errorMessage && <div className="capstone-copilot__error" role="alert">{msg.errorMessage}</div>}
          </div>
        ))}

        {pendingProposals.map((proposal) => (
          <div key={proposal.proposal_id} className="capstone-copilot__proposal">
            <strong>{proposal.title}</strong>
            {proposal.summary && <div>{proposal.summary}</div>}
            <div className="capstone-copilot__proposal-actions">
              <button
                type="button"
                className="capstone-copilot__btn capstone-copilot__btn--primary"
                onClick={() => void applyProposal(proposal)}
              >
                {labels?.apply ?? 'Apply'}
              </button>
              <button
                type="button"
                className="capstone-copilot__btn"
                disabled={proposal.status === 'applying'}
                onClick={() => void dismissProposal(proposal)}
              >
                {labels?.dismiss ?? 'Dismiss'}
              </button>
            </div>
          </div>
        ))}
      </div>

      {creationError && <div className="capstone-copilot__error" role="alert">{creationError}</div>}
      {error && (
        <div className="capstone-copilot__error" role="alert">
          {error}
        </div>
      )}


      {verifiedGatewayCalls.length > 0 && onDistill && (
        <div className="capstone-copilot__distill">
          <label>{labels?.attempt ?? 'Attempt'}
            <select value={attemptId} onChange={(event) => {
              const id = event.target.value
              const epoch = ++traceEpoch.current
              setAttemptId(id); setSelectedCalls([]); setSelectedIds([]); setTraceError('')
              if (id) void loadAttemptCalls(id).then(calls => {
                if (traceEpoch.current === epoch) setSelectedCalls(calls)
              }).catch(error => {
                if (traceEpoch.current === epoch) setTraceError(error instanceof Error ? error.message : String(error))
              })
            }}>
              <option value="">{labels?.selectAttempt ?? 'Select an attempt'}</option>
              {attemptIds.map(id => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
          {traceError && <div role="alert">{traceError}</div>}
          {selectedCalls.map(call => <label key={call.tool_call_id}>
            <input type="checkbox" checked={selectedIds.includes(call.tool_call_id)} onChange={event =>
              setSelectedIds(ids => event.target.checked ? [...ids, call.tool_call_id] : ids.filter(id => id !== call.tool_call_id))} />
            {call.tool_name} ({call.tool_call_id})
          </label>)}
          <button type="button" className="capstone-copilot__btn" disabled={!selectedIds.length}
            onClick={() => void onDistill(selectedCalls.filter(call => selectedIds.includes(call.tool_call_id)))}>
            {distillLabel}
          </button>
        </div>
      )}
      <form className="capstone-copilot__composer" onSubmit={handleSubmit}>
        <textarea
          ref={input}
          aria-label={placeholder}
          className="capstone-copilot__input"
          rows={2}
          value={draft}
          disabled={disabled}
          placeholder={placeholder}
          onChange={(e) => {
            setDraft(e.target.value)
            if (!e.target.value.trim()) setDraftMode(undefined)
          }}
          onKeyDown={(e) => {
            if (
              e.key === 'Enter' &&
              !e.shiftKey &&
              !e.ctrlKey &&
              !e.metaKey &&
              !e.altKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault()
              void submit(draft, draftMode)
            }
          }}
        />
        {hideHeader && streaming && (
          <button type="button" className="capstone-copilot__btn" onClick={abort}>
            {labels?.stop ?? 'Stop'}
          </button>
        )}
        <button
          type="submit"
          className="capstone-copilot__btn capstone-copilot__btn--primary"
          disabled={disabled || sendDisabled || streaming || !draft.trim()}
        >
          {labels?.send ?? 'Send'}
        </button>
      </form>
    </aside>
  )
}
