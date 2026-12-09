import { createContext, useContext, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Check, CheckCircle2, ChevronDown, ChevronUp, Clock, Compass, CornerDownLeft, Loader2, MessageSquarePlus, Pause, Play } from 'lucide-react'
import {
  autoContinueOptionList,
  formatAutoContinueOption,
  hasSavedAlignmentAutoContinue,
  readAlignmentAutoContinueSeconds,
  writeAlignmentAutoContinueSeconds,
  ALIGNMENT_AUTO_CONTINUE_EVENT,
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
  defaultAutoContinueSeconds?: number
  checkpointOccurredAt?: number
  autoContinuePausedExternally?: boolean
}

export const AlignmentInteractionContext = createContext<AlignmentInteractionContextValue>({})

export function AlignmentAutoContinueSetting({ defaultSeconds }: { defaultSeconds?: number }) {
  const [seconds, setSeconds] = useState(() => readAlignmentAutoContinueSeconds(defaultSeconds))
  useEffect(() => {
    if (!hasSavedAlignmentAutoContinue()) {
      setSeconds(readAlignmentAutoContinueSeconds(defaultSeconds))
    }
  }, [defaultSeconds])
  useEffect(() => {
    const onChanged = (event: Event) => {
      const detail = (event as CustomEvent<number>).detail
      if (typeof detail === 'number') setSeconds(detail)
      else setSeconds(readAlignmentAutoContinueSeconds(defaultSeconds))
    }
    window.addEventListener(ALIGNMENT_AUTO_CONTINUE_EVENT, onChanged)
    return () => window.removeEventListener(ALIGNMENT_AUTO_CONTINUE_EVENT, onChanged)
  }, [defaultSeconds])
  return (
    <label className="workspace-cache-setting">
      确认卡自动继续
      <select
        aria-label="确认卡自动继续等待时间"
        value={seconds}
        onChange={event => writeAlignmentAutoContinueSeconds(Number(event.target.value))}
      >
        {autoContinueOptionList(seconds).map(option => (
          <option key={option} value={option}>{formatAutoContinueOption(option)}</option>
        ))}
      </select>
    </label>
  )
}

const REASON_LABELS: Record<AlignmentCheckpointPayload['reason'], string> = {
  ambiguity: '需要确认方向',
  cost_scope: '确认查询范围',
  gap_fallback: '目录缺口确认',
}

function initialSelections(decisions: AlignmentDecision[]): Record<string, string[]> {
  return Object.fromEntries(decisions.map(decision => [decision.id, [...decision.recommended]]))
}

export default function AlignmentCheckpointCard({ payload }: { payload: AlignmentCheckpointPayload }) {
  const {
    activeCheckpointId,
    respond,
    disabled,
    defaultAutoContinueSeconds,
    checkpointOccurredAt,
    autoContinuePausedExternally,
  } = useContext(AlignmentInteractionContext)
  const isActive = activeCheckpointId === payload.checkpoint_id && typeof respond === 'function'

  const [selections, setSelections] = useState<Record<string, string[]>>(() => initialSelections(payload.decisions))
  const [remember, setRemember] = useState<boolean>(() => Boolean(payload.remember_default))
  const [noteOpen, setNoteOpen] = useState(false)
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [expandedHistory, setExpandedHistory] = useState(false)
  const [autoSeconds, setAutoSeconds] = useState(() => readAlignmentAutoContinueSeconds(defaultAutoContinueSeconds))
  const [paused, setPaused] = useState(false)
  const [staleHistory, setStaleHistory] = useState(false)
  const [remainingSeconds, setRemainingSeconds] = useState(autoSeconds)
  const deadlineRef = useRef<number | null>(null)
  const autoSubmittedRef = useRef(false)
  const localOverrideRef = useRef(false)

  useEffect(() => {
    if (!hasSavedAlignmentAutoContinue()) {
      setAutoSeconds(readAlignmentAutoContinueSeconds(defaultAutoContinueSeconds))
    }
  }, [defaultAutoContinueSeconds])

  useEffect(() => {
    const onChanged = (event: Event) => {
      const detail = (event as CustomEvent<number>).detail
      setAutoSeconds(typeof detail === 'number' ? detail : readAlignmentAutoContinueSeconds(defaultAutoContinueSeconds))
    }
    window.addEventListener(ALIGNMENT_AUTO_CONTINUE_EVENT, onChanged)
    return () => window.removeEventListener(ALIGNMENT_AUTO_CONTINUE_EVENT, onChanged)
  }, [defaultAutoContinueSeconds])

  useEffect(() => {
    autoSubmittedRef.current = false
    localOverrideRef.current = false
  }, [payload.checkpoint_id])

  useEffect(() => {
    if (!isActive || autoSeconds <= 0) {
      deadlineRef.current = null
      setRemainingSeconds(0)
      setStaleHistory(false)
      return
    }
    if (
      !localOverrideRef.current &&
      typeof checkpointOccurredAt === 'number' &&
      Number.isFinite(checkpointOccurredAt)
    ) {
      const ageMs = Date.now() - checkpointOccurredAt
      if (ageMs > Math.max(autoSeconds, 30) * 1000 + 60_000) {
        deadlineRef.current = null
        setStaleHistory(true)
        setPaused(true)
        setRemainingSeconds(autoSeconds)
        return
      }
      const initialMs = Math.max(1000, autoSeconds * 1000 - Math.max(0, ageMs))
      deadlineRef.current = Date.now() + initialMs
      setStaleHistory(false)
      setPaused(false)
      setRemainingSeconds(Math.ceil(initialMs / 1000))
      return
    }
    const initialMs = autoSeconds * 1000
    deadlineRef.current = Date.now() + initialMs
    setStaleHistory(false)
    setPaused(false)
    setRemainingSeconds(autoSeconds)
  }, [isActive, payload.checkpoint_id, autoSeconds, checkpointOccurredAt])

  const pauseAutoContinue = () => {
    deadlineRef.current = null
    setPaused(true)
  }

  const resumeAutoContinue = () => {
    if (autoSeconds <= 0 || autoContinuePausedExternally) return
    localOverrideRef.current = true
    deadlineRef.current = Date.now() + autoSeconds * 1000
    setStaleHistory(false)
    setPaused(false)
    setRemainingSeconds(autoSeconds)
  }

  const toggleOption = (decision: AlignmentDecision, optionId: string) => {
    if (!isActive || submitting || disabled) return
    pauseAutoContinue()
    setSubmitError(null)
    setSelections(current => {
      const prev = current[decision.id] ?? decision.recommended
      if (!decision.multi_select) {
        return { ...current, [decision.id]: [optionId] }
      }
      const exists = prev.includes(optionId)
      if (exists && prev.length === 1) return current
      const next = exists ? prev.filter(id => id !== optionId) : [...prev, optionId]
      return { ...current, [decision.id]: next }
    })
  }

  const handleRadioKeyDown = (event: KeyboardEvent<HTMLDivElement>, decision: AlignmentDecision) => {
    if (!isActive || submitting || disabled || decision.multi_select) return
    const keys = ['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp']
    if (!keys.includes(event.key)) return
    event.preventDefault()
    const currentId = (selections[decision.id] ?? decision.recommended)[0]
    const index = Math.max(0, decision.options.findIndex(opt => opt.id === currentId))
    const delta = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1
    const nextOption = decision.options[(index + delta + decision.options.length) % decision.options.length]
    toggleOption(decision, nextOption.id)
    const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="radio"]')
    const nextButton = buttons[(index + delta + decision.options.length) % decision.options.length]
    nextButton?.focus()
  }

  const submit = async (options?: { auto?: boolean }) => {
    if (!isActive || !respond || submitting || disabled) return
    const auto = options?.auto === true
    deadlineRef.current = null
    if (!auto) {
      setPaused(true)
    }
    const chosen: AlignmentResponseDecision[] = payload.decisions.map(decision => {
      const ids = auto
        ? decision.recommended
        : (selections[decision.id]?.length ? selections[decision.id] : decision.recommended)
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
      const trimmedNote = auto ? undefined : note.trim() ? note.trim().slice(0, 300) : undefined
      await respond(payload, chosen, trimmedNote, auto ? false : remember)
    } catch (error) {
      setPaused(true)
      deadlineRef.current = null
      setSubmitError(error instanceof Error && error.message ? error.message : '提交确认失败，可重试或直接在下方回复。')
    } finally {
      setSubmitting(false)
    }
  }

  const submitRef = useRef(submit)
  submitRef.current = submit

  const countdownRunning = isActive && autoSeconds > 0 && !paused && !autoContinuePausedExternally && !submitting && !disabled
  useEffect(() => {
    if (!countdownRunning) return
    if (deadlineRef.current === null) {
      deadlineRef.current = Date.now() + Math.max(1, remainingSeconds || autoSeconds) * 1000
    }
    const tick = () => {
      if (deadlineRef.current === null) return
      const next = Math.max(0, Math.ceil((deadlineRef.current - Date.now()) / 1000))
      setRemainingSeconds(next)
      if (next <= 0 && !autoSubmittedRef.current) {
        autoSubmittedRef.current = true
        clearInterval(timer)
        void submitRef.current({ auto: true })
      }
    }
    const timer = window.setInterval(tick, 250)
    return () => window.clearInterval(timer)
  }, [countdownRunning, autoSeconds, payload.checkpoint_id])

  const handleCardKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (isActive && (event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault()
      void submit()
    }
  }

  if (!isActive) {
    const primaryTitle = payload.decisions[0]?.title ?? '方向确认'
    return (
      <section className="alignment-card-collapsed" aria-label={`已完成的确认点：${primaryTitle}`}>
        <button
          type="button"
          className="alignment-card-collapsed-trigger"
          aria-expanded={expandedHistory}
          onClick={() => setExpandedHistory(open => !open)}
        >
          <span className="alignment-card-collapsed-main">
            <CheckCircle2 aria-hidden="true" />
            <span className="alignment-card-collapsed-title">确认点 · {primaryTitle}</span>
            <span className="alignment-card-collapsed-status">已由后续指令接续</span>
          </span>
          {expandedHistory ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
        </button>
        {expandedHistory && (
          <div className="alignment-card-collapsed-body">
            <p className="alignment-card-summary" style={{ marginTop: 8 }}>{payload.summary}</p>
            <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: 12.5, lineHeight: 1.55 }}>
              {payload.decisions.map(decision => {
                const labels = decision.recommended
                  .map(id => decision.options.find(opt => opt.id === id)?.label)
                  .filter(Boolean)
                return (
                  <li key={decision.id}>
                    {decision.title}：推荐「{labels.join('、')}」（共 {decision.options.length} 项）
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
          const picked = selections[decision.id] ?? decision.recommended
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
                      className={`alignment-option-btn${selected ? ' is-selected' : ''}`}
                      disabled={submitting || disabled}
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
            disabled={submitting || disabled}
            onChange={event => {
              pauseAutoContinue()
              setNote(event.target.value)
            }}
          />
          <div className="alignment-note-meta">
            <span>补充后将与所选方向一并继续执行</span>
            <span>{note.length} / 300</span>
          </div>
        </div>
      )}

      <div className="alignment-countdown-bar">
        <div className="alignment-countdown-main">
          <Clock size={13} aria-hidden="true" />
          {autoSeconds === 0 ? (
            <span className="alignment-countdown-status">等待手动确认</span>
          ) : countdownRunning ? (
            <>
              <span className="alignment-countdown-status" role="status">
                {remainingSeconds} 秒后按推荐继续
              </span>
              <button
                type="button"
                className="alignment-countdown-toggle"
                disabled={submitting || disabled}
                onClick={pauseAutoContinue}
              >
                <Pause size={11} aria-hidden="true" />
                <span>暂停</span>
              </button>
            </>
          ) : (
            <>
              <span className="alignment-countdown-status">
                {staleHistory ? '历史确认点 · 等待手动确认' : '已暂停自动继续'}
              </span>
              {!autoContinuePausedExternally && (
                <button
                  type="button"
                  className="alignment-countdown-toggle"
                  disabled={submitting || disabled}
                  onClick={resumeAutoContinue}
                >
                  <Play size={11} aria-hidden="true" />
                  <span>恢复</span>
                </button>
              )}
            </>
          )}
        </div>
        <label className="alignment-countdown-setting">
          <span>等待</span>
          <select
            aria-label="自动继续等待时间"
            value={autoSeconds}
            disabled={submitting || disabled}
            onChange={event => {
              const next = Number(event.target.value)
              localOverrideRef.current = true
              writeAlignmentAutoContinueSeconds(next)
              if (next <= 0) {
                deadlineRef.current = null
                setRemainingSeconds(0)
                setPaused(false)
              } else {
                deadlineRef.current = Date.now() + next * 1000
                setStaleHistory(false)
                setPaused(false)
                setRemainingSeconds(next)
              }
            }}
          >
            {autoContinueOptionList(autoSeconds).map(option => (
              <option key={option} value={option}>{formatAutoContinueOption(option)}</option>
            ))}
          </select>
        </label>
        {countdownRunning && (
          <div className="alignment-countdown-progress" aria-hidden="true">
            <div
              className="alignment-countdown-progress-fill"
              style={{ width: `${Math.min(100, Math.max(0, (remainingSeconds / autoSeconds) * 100))}%` }}
            />
          </div>
        )}
      </div>

      <footer className="alignment-card-footer">
        <label className="alignment-remember-label">
          <input
            type="checkbox"
            checked={remember}
            disabled={submitting || disabled}
            onChange={event => {
              pauseAutoContinue()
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
            disabled={submitting || disabled}
            onClick={() => {
              pauseAutoContinue()
              setNoteOpen(open => !open)
            }}
          >
            <MessageSquarePlus size={14} aria-hidden="true" />
            <span>补充说明</span>
          </button>

          <button
            type="button"
            className="alignment-primary-btn"
            disabled={submitting || disabled}
            onClick={() => void submit()}
          >
            {submitting && <Loader2 size={14} aria-hidden="true" />}
            <span>{submitting ? '正在续接…' : countdownRunning ? `按此继续 (${remainingSeconds}s)` : '按此继续'}</span>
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
