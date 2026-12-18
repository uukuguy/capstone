import type { EventEnvelope } from './threadProtocol'

export type AlignmentDecisionOption = {
  id: string
  label: string
  hint?: string
}

export type AlignmentDecision = {
  id: string
  title: string
  multi_select?: boolean
  recommended: string[]
  options: AlignmentDecisionOption[]
}

export type AlignmentAnchor = {
  label: string
  value: string
  source_ref?: string
}

export type AlignmentCheckpointPayload = {
  schema: 'capstone-alignment-checkpoint/1' | 'capstone-alignment-checkpoint/2'
  checkpoint_id: string
  source_attempt_id: string
  reason: 'ambiguity' | 'cost_scope' | 'gap_fallback'
  summary: string
  confirmed_anchors?: AlignmentAnchor[]
  estimated_scope?: string
  decisions: AlignmentDecision[]
  remember_default?: boolean
}

export type AlignmentResponseDecision = {
  decision_id: string
  title: string
  option_ids: string[]
  option_labels: string[]
}

export type AlignmentResponse = {
  checkpoint_id: string
  decisions: AlignmentResponseDecision[]
  note?: string
  remember_card?: boolean
}

export type AlignmentCardCandidate = {
  schema: 'capstone-alignment-card/1'
  intent_summary: string
  decisions: { title: string; choice_labels: string[] }[]
  anchors: { label: string; value: string }[]
  note?: string
  source: { thread_id: string; attempt_id: string; checkpoint_id: string }
}

export type AlignmentCard = AlignmentCardCandidate & {
  card_id: string
  hit_count: number
  updated_at: string
}

const IDENTIFIER = /^[a-z0-9_-]{1,32}$/
const CHECKPOINT_ID = /^acp_[a-f0-9]{20}$/
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/

function cleanText(value: unknown, min: number, max: number): string | undefined {
  if (typeof value !== 'string') return
  const text = value.trim()
  if (text.length < min || text.length > max || CONTROL.test(text) || text.includes('```')) return
  return text
}

function exactObject(value: unknown, required: string[], optional: string[] = []): Record<string, unknown> | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return
  const record = value as Record<string, unknown>
  if (required.some(key => !Object.hasOwn(record, key))) return
  const allowed = new Set([...required, ...optional])
  if (Object.keys(record).some(key => !allowed.has(key))) return
  return record
}

export function validAlignmentResponse(value: unknown): value is AlignmentResponse {
  const root = exactObject(value, ['checkpoint_id', 'decisions'], ['note', 'remember_card'])
  if (!root) return false
  if (typeof root.checkpoint_id !== 'string' || !CHECKPOINT_ID.test(root.checkpoint_id)) return false
  if (!Array.isArray(root.decisions) || root.decisions.length > 3) return false
  const seen = new Set<string>()
  for (const item of root.decisions) {
    const decision = exactObject(item, ['decision_id', 'title', 'option_ids', 'option_labels'])
    if (!decision) return false
    if (typeof decision.decision_id !== 'string' || !IDENTIFIER.test(decision.decision_id)) return false
    if (seen.has(decision.decision_id)) return false
    seen.add(decision.decision_id)
    if (!cleanText(decision.title, 1, 40)) return false
    if (!Array.isArray(decision.option_ids) || !Array.isArray(decision.option_labels)) return false
    if (decision.option_ids.length < 1 || decision.option_ids.length > 5) return false
    if (decision.option_ids.length !== decision.option_labels.length) return false
    if (new Set(decision.option_ids).size !== decision.option_ids.length) return false
    if (decision.option_ids.some(id => typeof id !== 'string' || !IDENTIFIER.test(id))) return false
    if (decision.option_labels.some(label => !cleanText(label, 1, 40))) return false
  }
  if (root.note !== undefined && root.note !== null && !cleanText(root.note, 1, 300)) return false
  if (!root.decisions.length && (!root.note || root.remember_card)) return false
  if (root.remember_card !== undefined && typeof root.remember_card !== 'boolean') return false
  return true
}

function checkedCheckpointPayload(value: unknown): AlignmentCheckpointPayload | null {
  const root = exactObject(
    value,
    ['schema', 'checkpoint_id', 'source_attempt_id', 'reason', 'summary', 'decisions'],
    ['confirmed_anchors', 'estimated_scope', 'remember_default'],
  )
  if (!root) return null
  if (root.schema !== 'capstone-alignment-checkpoint/1' && root.schema !== 'capstone-alignment-checkpoint/2') return null
  if (typeof root.checkpoint_id !== 'string' || !CHECKPOINT_ID.test(root.checkpoint_id)) return null
  const sourceAttemptId = cleanText(root.source_attempt_id, 1, 128)
  if (!sourceAttemptId) return null
  if (root.reason !== 'ambiguity' && root.reason !== 'cost_scope' && root.reason !== 'gap_fallback') return null
  const summary = cleanText(root.summary, 10, 180)
  if (!summary) return null

  let anchors: AlignmentAnchor[] | undefined
  if (root.confirmed_anchors !== undefined) {
    if (!Array.isArray(root.confirmed_anchors) || root.confirmed_anchors.length > 6) return null
    anchors = []
    for (const item of root.confirmed_anchors) {
      const record = exactObject(item, ['label', 'value'], ['source_ref'])
      if (!record) return null
      const label = cleanText(record.label, 1, 20)
      const val = cleanText(record.value, 1, 60)
      const sourceRef = record.source_ref === undefined ? undefined : cleanText(record.source_ref, 1, 128)
      if (!label || !val || (record.source_ref !== undefined && !sourceRef)) return null
      anchors.push({ label, value: val, ...(sourceRef ? { source_ref: sourceRef } : {}) })
    }
  }

  let estimatedScope: string | undefined
  if (root.estimated_scope !== undefined) {
    estimatedScope = cleanText(root.estimated_scope, 1, 80)
    if (!estimatedScope) return null
  }

  if (!Array.isArray(root.decisions) || root.decisions.length < 1 || root.decisions.length > 3) return null
  const decisionIds = new Set<string>()
  const decisions: AlignmentDecision[] = []
  for (const item of root.decisions) {
    const dec = exactObject(item, ['id', 'title', 'options', 'recommended'], ['multi_select'])
    if (!dec) return null
    if (typeof dec.id !== 'string' || !IDENTIFIER.test(dec.id) || decisionIds.has(dec.id)) return null
    decisionIds.add(dec.id)
    const title = cleanText(dec.title, 1, 40)
    if (!title) return null
    if (dec.multi_select !== undefined && typeof dec.multi_select !== 'boolean') return null
    if (!Array.isArray(dec.options) || dec.options.length < 2 || dec.options.length > 5) return null
    const optionIds = new Set<string>()
    const options: AlignmentDecisionOption[] = []
    for (const rawOpt of dec.options) {
      const opt = exactObject(rawOpt, ['id', 'label'], ['hint'])
      if (!opt) return null
      if (typeof opt.id !== 'string' || !IDENTIFIER.test(opt.id) || optionIds.has(opt.id)) return null
      optionIds.add(opt.id)
      const label = cleanText(opt.label, 1, 40)
      const hint = opt.hint === undefined ? undefined : cleanText(opt.hint, 1, 80)
      if (!label || (opt.hint !== undefined && !hint)) return null
      options.push({ id: opt.id, label, ...(hint ? { hint } : {}) })
    }
    if (!Array.isArray(dec.recommended) || (root.schema === 'capstone-alignment-checkpoint/1' && !dec.recommended.length) || dec.recommended.length > 5) return null
    if (new Set(dec.recommended).size !== dec.recommended.length) return null
    if (dec.recommended.some(id => typeof id !== 'string' || !optionIds.has(id))) return null
    if (dec.multi_select !== true && dec.recommended.length > 1) return null
    decisions.push({
      id: dec.id,
      title,
      multi_select: dec.multi_select === true,
      recommended: [...(dec.recommended as string[])],
      options,
    })
  }

  if (root.remember_default !== undefined && typeof root.remember_default !== 'boolean') return null
  return {
    schema: root.schema,
    checkpoint_id: root.checkpoint_id,
    source_attempt_id: sourceAttemptId,
    reason: root.reason,
    summary,
    ...(anchors !== undefined ? { confirmed_anchors: anchors } : {}),
    ...(estimatedScope !== undefined ? { estimated_scope: estimatedScope } : {}),
    decisions,
    ...(root.remember_default !== undefined ? { remember_default: root.remember_default } : {}),
  }
}

const FENCE_RE = /(?:^|\n)```capstone-alignment-checkpoint\r?\n([^\n]+)\r?\n```(?:\r?\n|$)/

export function parseCheckpointFence(markdown: string): { before: string; payload: AlignmentCheckpointPayload; after: string } | null {
  if (!markdown || !markdown.includes('capstone-alignment-checkpoint')) return null
  const match = FENCE_RE.exec(markdown)
  if (!match) return null
  let raw: unknown
  try {
    raw = JSON.parse(match[1])
  } catch {
    return null
  }
  const payload = checkedCheckpointPayload(raw)
  if (!payload) return null
  const start = match.index + (markdown[match.index] === '\n' ? 1 : 0)
  let before = markdown.slice(0, start).trimEnd()
  // Keep ordinary prose. Only remove the exact text fallback for this rendered card.
  if (payload.schema === 'capstone-alignment-checkpoint/2') {
    const lines = payload.decisions.map(decision => {
      const labels = decision.recommended.map(id => decision.options.find(option => option.id === id)?.label)
      return labels.length ? `- ${decision.title}（建议选「${labels.join('、')}」）` : `- ${decision.title}`
    })
    const fallback = `**需要确认方向**：${payload.summary}\n\n${lines.join('\n')}\n\n请明确选择，或在输入框补充要求。等待期间不会自动选择。`
    if (before.endsWith(fallback)) before = before.slice(0, -fallback.length).trimEnd()
  }
  const after = markdown.slice(match.index + match[0].length).trimStart()
  return { before, payload, after }
}

export function pendingCheckpoint(markdown: string, attemptId: unknown, events: readonly EventEnvelope[]) {
  const card = parseCheckpointFence(markdown)?.payload
  if (!card || card.schema !== 'capstone-alignment-checkpoint/2' || card.source_attempt_id !== attemptId) return
  const terminal = events.find(event => event.visibility === 'public' && event.attemptId === attemptId &&
    event.eventType === 'attempt_completed' && event.payload.alignment_checkpoint_id === card.checkpoint_id)
  if (terminal && !alignmentChoices(events).has(attemptId+'-'+card.checkpoint_id)) return card
}

export function alignmentChoices(events: readonly EventEnvelope[]) {
  const result = new Map<string, ReadonlyMap<string, string[]>>()
  const terminals = new Map<string, EventEnvelope>()
  const relevant = events.filter(e => e.visibility === 'public' &&
    (e.eventType === 'attempt_completed' && e.payload.alignment_checkpoint_id ||
      e.eventType === 'command_accepted' && e.payload.alignment_choice))
  for (const event of relevant.sort((a,b) => a.eventSeq - b.eventSeq)) {
    if (event.eventType === 'attempt_completed') {
      const id = event.payload.alignment_checkpoint_id
      if (event.attemptId && typeof id === 'string' && CHECKPOINT_ID.test(id)) {
        terminals.set(event.attemptId+'-'+id, event)
      }
      continue
    }
    if (event.payload.work_mode !== 'aligned') continue
    const choice = exactObject(event.payload.alignment_choice, ['source_attempt_id', 'checkpoint_id', 'decisions'])
    if (!choice || typeof choice.source_attempt_id !== 'string' || typeof choice.checkpoint_id !== 'string' ||
        !CHECKPOINT_ID.test(choice.checkpoint_id) || !Array.isArray(choice.decisions) || choice.decisions.length > 3) continue
    const key = choice.source_attempt_id+'-'+choice.checkpoint_id
    const terminal = terminals.get(key)
    if (!terminal || terminal.threadId !== event.threadId || terminal.runId !== event.runId ||
        terminal.eventSeq >= event.eventSeq || result.has(key)) continue
    const selected = new Map<string, string[]>()
    for (const row of choice.decisions) {
      const decision = exactObject(row, ['decision_id', 'option_ids'])
      if (!decision || typeof decision.decision_id !== 'string' || !IDENTIFIER.test(decision.decision_id) ||
          selected.has(decision.decision_id) || !Array.isArray(decision.option_ids) ||
          !decision.option_ids.length || decision.option_ids.length > 5 ||
          new Set(decision.option_ids).size !== decision.option_ids.length ||
          decision.option_ids.some(id => typeof id !== 'string' || !IDENTIFIER.test(id))) break
      selected.set(decision.decision_id, [...decision.option_ids])
    }
    if (selected.size === choice.decisions.length) result.set(key, selected)
  }
  return result
}

export function buildAlignmentReplyText(decisions: AlignmentResponseDecision[], note?: string): string {
  const parts = decisions.map(decision => `${decision.title}=${decision.option_labels.join('、')}`).join('；')
  const trimmedNote = note?.trim()
  return `按以下方向继续：${parts}${trimmedNote ? `；补充：${trimmedNote.slice(0, 300)}` : ''}`
}

export function buildAlignmentCardCandidate(
  threadId: string,
  payload: AlignmentCheckpointPayload,
  decisions: AlignmentResponseDecision[],
  note?: string,
): AlignmentCardCandidate {
  const summary = payload.summary.trim().slice(0, 200)
  const anchors = (payload.confirmed_anchors ?? []).slice(0, 6).map(item => ({
    label: item.label.trim().slice(0, 20),
    value: item.value.trim().slice(0, 60),
  }))
  const trimmedNote = note?.trim().slice(0, 300)
  return {
    schema: 'capstone-alignment-card/1',
    intent_summary: summary,
    decisions: decisions.slice(0, 3).map(decision => ({
      title: decision.title.trim().slice(0, 40),
      choice_labels: decision.option_labels.slice(0, 5).map(label => label.trim().slice(0, 40)),
    })),
    anchors,
    ...(trimmedNote ? { note: trimmedNote } : {}),
    source: {
      thread_id: threadId,
      attempt_id: payload.source_attempt_id,
      checkpoint_id: payload.checkpoint_id,
    },
  }
}

export function isValidAutoContinueSeconds(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 600
}
