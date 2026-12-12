import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useCapstoneCopilot } from './useCapstoneCopilot'
import type {
  CapstoneActionProposal,
  CapstoneAppContext,
  CapstoneCopilotClientConfig,
  CopilotQuickAction,
  VerifiedGatewayCallTrace,
} from './types'
import './CapstoneCopilotPanel.css'

export interface CapstoneCopilotPanelProps {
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
    void sendMessage(text)
  }

  return (
    <aside className="capstone-copilot" aria-label={title}>
      <div className="capstone-copilot__header">
        <span className="capstone-copilot__title">{title}</span>
        {streaming && (
          <button type="button" className="capstone-copilot__btn" onClick={abort}>
            Stop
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
              onClick={() => void sendMessage(action.prompt, action.workMode)}
            >
              {action.label}
            </button>
          ))}
        </div>
      )}

      <div className="capstone-copilot__messages" role="log" aria-live="polite">
        {messages.map((msg) => (
          <div key={msg.id} className={`capstone-copilot__msg capstone-copilot__msg--${msg.role}`}>
            <div>{msg.content || (msg.status === 'streaming' ? '...' : '')}</div>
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
                Apply
              </button>
              <button
                type="button"
                className="capstone-copilot__btn"
                disabled={proposal.status === 'applying'}
                onClick={() => void dismissProposal(proposal)}
              >
                Dismiss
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
          <label>Attempt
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
              <option value="">Select an attempt</option>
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
          className="capstone-copilot__input"
          rows={2}
          value={draft}
          disabled={!threadId}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button
          type="submit"
          className="capstone-copilot__btn capstone-copilot__btn--primary"
          disabled={!threadId || streaming || !draft.trim()}
        >
          Send
        </button>
      </form>
    </aside>
  )
}
