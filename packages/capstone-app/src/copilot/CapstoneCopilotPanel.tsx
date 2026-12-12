import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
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
  labels?: Partial<CopilotLabels>
  headerActions?: ReactNode
  emptyState?: ReactNode
  renderMessageContent?: (message: Readonly<CopilotMessage>) => ReactNode
  onHostEvent?: CopilotHostListener
  threadId: string | null
  title?: string
  placeholder?: string
  clientConfig?: CapstoneCopilotClientConfig
  appContext?: CapstoneAppContext | null
  workMode?: 'standard' | 'aligned'
  quickActions?: CopilotQuickAction[]
  onApplyProposal?: (proposal: CapstoneActionProposal, operationId: string) => void | Promise<void>
  onDismissProposal?: (proposal: CapstoneActionProposal) => void | Promise<void>
  onDistill?: (traces: VerifiedGatewayCallTrace[]) => void | Promise<void>
  distillLabel?: string
}

export function CapstoneCopilotPanel({
  className, labels, headerActions, emptyState, renderMessageContent, onHostEvent,
  threadId,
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
  useEffect(() => {
    traceEpoch.current += 1
    setDraft('')
    setDraftMode(undefined)
    setAttemptId('')
    setSelectedCalls([])
    setSelectedIds([])
    setTraceError('')
  }, [threadId, clientConfig?.workTargetId, clientConfig?.apiBaseUrl])

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    if (!draft.trim() || !threadId || streaming) {
      return
    }
    const text = draft
    setDraft('')
    setDraftMode(undefined)
    void sendMessage(text, draftMode)
  }

  return (
    <aside className={['capstone-copilot', className].filter(Boolean).join(' ')} aria-label={title}>
      <div className="capstone-copilot__header">
        <span className="capstone-copilot__title">{title}</span>
        {headerActions}
        {streaming && (
          <button type="button" className="capstone-copilot__btn" onClick={abort}>
            {labels?.stop ?? 'Stop'}
          </button>
        )}
      </div>

      {quickActions.length > 0 && (
        <div className="capstone-copilot__quick-actions">
          {quickActions.map((action) => (
            <button
              key={action.id}
              type="button"
              className="capstone-copilot__quick-btn"
              disabled={!threadId || streaming}
              onClick={() => {
                if (action.behavior !== 'draft') return void sendMessage(action.prompt, action.workMode)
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
            <div>{renderMessageContent ? renderMessageContent(msg) : msg.content || (msg.status === 'streaming' ? '...' : '')}</div>
            {msg.errorMessage && <div role="alert">{msg.errorMessage}</div>}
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

      {error && (
        <div role="alert" style={{ padding: '4px 12px', color: '#9c2b2e' }}>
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
          disabled={!threadId}
          placeholder={placeholder}
          onChange={(e) => {
            setDraft(e.target.value)
            if (!e.target.value.trim()) setDraftMode(undefined)
          }}
        />
        <button
          type="submit"
          className="capstone-copilot__btn capstone-copilot__btn--primary"
          disabled={!threadId || streaming || !draft.trim()}
        >
          {labels?.send ?? 'Send'}
        </button>
      </form>
    </aside>
  )
}
