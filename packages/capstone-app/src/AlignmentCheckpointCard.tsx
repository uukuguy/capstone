import { createContext, useContext, useRef, useState, type KeyboardEvent } from 'react'
import { Check, CheckCircle2, ChevronDown, ChevronUp, Compass, CornerDownLeft, Loader2, MessageSquarePlus } from 'lucide-react'
import {
  type AlignmentCheckpointPayload,
  type AlignmentDecision,
  type AlignmentResponseDecision,
} from './alignmentCheckpoint'
import './AlignmentCheckpointCard.css'

export type AlignmentInteractionContextValue = {
  activeCheckpointId?: string
  respond?: (
    payload: AlignmentCheckpointPayload,
    decisions: AlignmentResponseDecision[],
    note: string | undefined,
    remember: boolean,
  ) => Promise<void>
  disabled?: boolean
  sourceAttemptId?: string
  receipts?: ReadonlyMap<string, ReadonlyMap<string, string[]>>
}

export const AlignmentInteractionContext = createContext<AlignmentInteractionContextValue>({})

const REASON_LABELS: Record<AlignmentCheckpointPayload['reason'], string> = {
  ambiguity: '需要确认方向',
  cost_scope: '确认查询范围',
  gap_fallback: '目录缺口确认',
}

export default function AlignmentCheckpointCard({ payload }: { payload: AlignmentCheckpointPayload }) {
  // Never carry a choice from one checkpoint into a new question at the same position.
  return <CheckpointBody key={payload.source_attempt_id+'-'+payload.checkpoint_id} payload={payload} />
}

function CheckpointBody({payload}: {payload: AlignmentCheckpointPayload}) {
  const {activeCheckpointId, sourceAttemptId, respond, disabled, receipts} = useContext(AlignmentInteractionContext)
  const receipt = receipts?.get(payload.source_attempt_id+'-'+payload.checkpoint_id)
  const isActive = !receipt && activeCheckpointId === payload.checkpoint_id &&
    (!sourceAttemptId || sourceAttemptId === payload.source_attempt_id) && typeof respond === 'function'
  const [selections, setSelections] = useState<Record<string,string[]>>(
    () => Object.fromEntries(payload.decisions.map(d => [d.id, []])))
  const [remember, setRemember] = useState(false)
  const [noteOpen, setNoteOpen] = useState(false)
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [expandedHistory, setExpandedHistory] = useState(false)
  const locked = useRef(false)
  const [sent, setSent] = useState(false)
  const ready = payload.decisions.every(decision => Boolean(selections[decision.id]?.length))
  const busy = submitting || disabled || sent

  const toggleOption = (decision: AlignmentDecision, optionId: string) => {
    if (!isActive || busy) return
    setSubmitError(null)
    setSelections(current => {
      const prev = current[decision.id] ?? []
      if (!decision.multi_select) {
        return { ...current, [decision.id]: [optionId] }
      }
      const exists = prev.includes(optionId)
      const next = exists ? prev.filter(id => id !== optionId) : [...prev, optionId]
      return { ...current, [decision.id]: next }
    })
  }

  const handleRadioKeyDown = (event: KeyboardEvent<HTMLDivElement>, decision: AlignmentDecision) => {
    if (!isActive || busy || decision.multi_select) return
    const keys = ['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp']
    if (!keys.includes(event.key)) return
    event.preventDefault()
    const currentId = (selections[decision.id] ?? [])[0]
    const index = Math.max(0, decision.options.findIndex(opt => opt.id === currentId))
    const delta = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1
    const nextOption = decision.options[(index + delta + decision.options.length) % decision.options.length]
    toggleOption(decision, nextOption.id)
    const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="radio"]')
    const nextButton = buttons[(index + delta + decision.options.length) % decision.options.length]
    nextButton?.focus()
  }

  const submit = async () => {
    if (!isActive || !respond || busy || !ready || locked.current) return
    locked.current = true
    const chosen: AlignmentResponseDecision[] = payload.decisions.map(decision => {
      const ids = selections[decision.id]
      const orderedIds = decision.options.filter(opt => ids.includes(opt.id)).map(opt => opt.id)
      const labels = orderedIds.map(id => decision.options.find(opt => opt.id === id)!.label)
      return {
        decision_id: decision.id,
        title: decision.title,
        option_ids: orderedIds,
        option_labels: labels,
      }
    })
    setSubmitting(true)
    setSubmitError(null)
    try {
      const trimmedNote = note.trim() ? note.trim().slice(0, 300) : undefined
      await respond(payload, chosen, trimmedNote, remember)
      setSent(true)
    } catch (error) {
      locked.current = false
      setSubmitError(error instanceof Error && error.message ? error.message : '提交确认失败，可重试或直接在下方回复。')
    } finally {
      setSubmitting(false)
    }
  }

  const handleCardKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (isActive && !event.nativeEvent.isComposing && !event.repeat && (event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault()
      void submit()
    }
  }

  if (!isActive) {
    const primaryTitle = payload.decisions[0]?.title ?? '方向确认'
    return (
      <section className="alignment-card-collapsed" aria-label={`历史确认点 · ${primaryTitle}`}>
        <button
          type="button"
          className="alignment-card-collapsed-trigger"
          aria-expanded={expandedHistory}
          onClick={() => setExpandedHistory(open => !open)}
        >
          <span className="alignment-card-collapsed-main">
            {receipt ? <CheckCircle2 aria-hidden="true" /> : <Compass aria-hidden="true" />}
            <span className="alignment-card-collapsed-title">确认点 · {primaryTitle}</span>
            <span className="alignment-card-collapsed-status">{receipt ? receipt.size ? '已确认' : '已补充说明' : '历史记录'}</span>
          </span>
          {expandedHistory ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
        </button>
        {expandedHistory && (
          <div className="alignment-card-collapsed-body">
            <p className="alignment-card-summary" style={{ marginTop: 8 }}>{payload.summary}</p>
            <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: 12.5, lineHeight: 1.55 }}>
              {payload.decisions.map(decision => {
                const labels = (receipt?.get(decision.id) ?? [])
                  .map(id => decision.options.find(opt => opt.id === id)?.label)
                  .filter(Boolean)
                return (
                  <li key={decision.id}>
                    {decision.title} · {labels.length ? '已选择「'+labels.join('、')+'」' : '未记录所选项'}
                  </li>
                )
              })}
            </ul>
          </div>
        )}
      </section>
    )
  }

  return (
    <section
      className="alignment-card"
      aria-label={REASON_LABELS[payload.reason]}
      onKeyDown={handleCardKeyDown}
    >
      <header className="alignment-card-header">
        <span className="alignment-card-title">
          <Compass aria-hidden="true" />
          <span>{REASON_LABELS[payload.reason]}</span>
        </span>
        {payload.estimated_scope && (
          <span className="alignment-card-scope">预计：{payload.estimated_scope}</span>
        )}
      </header>

      <p className="alignment-card-summary">{payload.summary}</p>

      {Boolean(payload.confirmed_anchors?.length) && (
        <div className="alignment-card-anchors" aria-label="已锚定事实">
          {payload.confirmed_anchors!.map((anchor, idx) => (
            <span className="alignment-anchor-chip" key={`${anchor.label}-${idx}`}>
              <strong>{anchor.label}</strong>
              <span>{anchor.value}</span>
            </span>
          ))}
        </div>
      )}

      <div className="alignment-decisions">
        {payload.decisions.map(decision => {
          const picked = selections[decision.id] ?? []
          const isMulti = decision.multi_select === true
          return (
            <div key={decision.id}>
              <div className="alignment-decision-label">
                <span id={`dec-label-${payload.checkpoint_id}-${decision.id}`}>{decision.title}</span>
                <span className="alignment-decision-kind">{isMulti ? '可多选' : '单选'}</span>
              </div>
              <div
                className="alignment-options-grid"
                role={isMulti ? 'group' : 'radiogroup'}
                aria-labelledby={`dec-label-${payload.checkpoint_id}-${decision.id}`}
                onKeyDown={event => handleRadioKeyDown(event, decision)}
              >
                {decision.options.map(option => {
                  const selected = picked.includes(option.id)
                  const isRecommended = decision.recommended.includes(option.id)
                  return (
                    <button
                      key={option.id}
                      type="button"
                      role={isMulti ? 'checkbox' : 'radio'}
                      aria-checked={selected}
                      tabIndex={isMulti || selected || (!picked.length && option === decision.options[0]) ? 0 : -1}
                      className={`alignment-option-btn${selected ? ' is-selected' : ''}`}
                      disabled={busy}
                      onClick={() => toggleOption(decision, option.id)}
                    >
                      <span className={`alignment-option-indicator${isMulti ? ' is-multi' : ''}`} aria-hidden="true">
                        {selected && (isMulti ? <Check size={11} strokeWidth={3} /> : <span className="alignment-option-indicator-dot" />)}
                      </span>
                      <span className="alignment-option-body">
                        <span className="alignment-option-head">
                          <span className="alignment-option-label">{option.label}</span>
                          {isRecommended && <span className="alignment-option-recommended">推荐</span>}
                        </span>
                        {option.hint && <span className="alignment-option-hint">{option.hint}</span>}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          )
        })}
      </div>

      {noteOpen && (
        <div className="alignment-note-area">
          <textarea
            aria-label="补充说明"
            placeholder="补充口径要求或缩窄范围，例如：只看昨天一天的数据…"
            maxLength={300}
            value={note}
            disabled={busy}
            onChange={event => {
              setNote(event.target.value)
            }}
          />
          <div className="alignment-note-meta">
            <span>补充后将与所选方向一并继续执行</span>
            <span>{note.length} / 300</span>
          </div>
        </div>
      )}

      <p className="alignment-choice-hint">
        {sent ? '已提交，等待任务接续。' : ready ? '确认后按所选方向继续。' : '请为每个问题选择方向，也可以直接在输入框补充要求。'}
      </p>

      <footer className="alignment-card-footer">
        <label className="alignment-remember-label">
          <input
            type="checkbox"
            checked={remember}
            disabled={busy}
            onChange={event => {
              setRemember(event.target.checked)
            }}
          />
          <span>记住此口径（本工作空间复用）</span>
        </label>

        <div className="alignment-card-actions">
          <button
            type="button"
            className="alignment-secondary-btn"
            aria-expanded={noteOpen}
            disabled={busy}
            onClick={() => {
              setNoteOpen(open => !open)
            }}
          >
            <MessageSquarePlus size={14} aria-hidden="true" />
            <span>补充说明</span>
          </button>

          <button
            type="button"
            className="alignment-primary-btn"
            disabled={busy || !ready}
            onClick={() => void submit()}
          >
            {submitting && <Loader2 size={14} aria-hidden="true" />}
            <span>{submitting ? '正在提交…' : sent ? '已提交' : '按此继续'}</span>
            {!submitting && <CornerDownLeft size={13} className="alignment-primary-kbd" aria-hidden="true" />}
          </button>
        </div>
      </footer>

      {submitError && (
        <p className="alignment-card-error" role="alert">
          {submitError}
        </p>
      )}
    </section>
  )
}
