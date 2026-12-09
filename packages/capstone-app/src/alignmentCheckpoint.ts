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
  schema: 'capstone-alignment-checkpoint/1'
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
  for (const item of root.decisions) {
    const decision = exactObject(item, ['decision_id', 'title', 'option_ids', 'option_labels'])
    if (!decision) return false
    if (typeof decision.decision_id !== 'string' || !IDENTIFIER.test(decision.decision_id)) return false
    if (!cleanText(decision.title, 1, 40)) return false
    if (!Array.isArray(decision.option_ids) || !Array.isArray(decision.option_labels)) return false
    if (decision.option_ids.length < 1 || decision.option_ids.length > 5) return false
    if (decision.option_ids.length !== decision.option_labels.length) return false
    if (new Set(decision.option_ids).size !== decision.option_ids.length) return false
    if (decision.option_ids.some(id => typeof id !== 'string' || !IDENTIFIER.test(id))) return false
    if (decision.option_labels.some(label => !cleanText(label, 1, 40))) return false
  }
  if (root.note !== undefined && root.note !== null && !cleanText(root.note, 1, 300)) return false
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
  if (root.schema !== 'capstone-alignment-checkpoint/1') return null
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
    if (!Array.isArray(dec.recommended) || dec.recommended.length < 1 || dec.recommended.length > 5) return null
    if (new Set(dec.recommended).size !== dec.recommended.length) return null
    if (dec.recommended.some(id => typeof id !== 'string' || !optionIds.has(id))) return null
    if (dec.multi_select !== true && dec.recommended.length !== 1) return null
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
    schema: 'capstone-alignment-checkpoint/1',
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
  const before = markdown.slice(0, start).trimEnd()
  const after = markdown.slice(match.index + match[0].length).trimStart()
  return { before, payload, after }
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

export const DEFAULT_ALIGNMENT_AUTO_CONTINUE_SECONDS = 30
export const ALIGNMENT_AUTO_CONTINUE_OPTIONS = [0, 15, 30, 60, 120] as const
export const ALIGNMENT_AUTO_CONTINUE_KEY = 'capstone.alignment.auto-continue-seconds'
export const ALIGNMENT_AUTO_CONTINUE_EVENT = 'capstone-alignment-auto-continue'

export function isValidAutoContinueSeconds(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 600
}

function parseSavedAutoContinue(raw: string | null): number | undefined {
  if (!raw || !/^\d+$/.test(raw.trim())) return undefined
  const parsed = Number.parseInt(raw.trim(), 10)
  return isValidAutoContinueSeconds(parsed) ? parsed : undefined
}

export function hasSavedAlignmentAutoContinue(): boolean {
  try {
    return parseSavedAutoContinue(localStorage.getItem(ALIGNMENT_AUTO_CONTINUE_KEY)) !== undefined
  } catch {
    return false
  }
}

export function readAlignmentAutoContinueSeconds(fallback = DEFAULT_ALIGNMENT_AUTO_CONTINUE_SECONDS): number {
  try {
    const saved = parseSavedAutoContinue(localStorage.getItem(ALIGNMENT_AUTO_CONTINUE_KEY))
    if (saved !== undefined) return saved
  } catch {
    /* Fall back to catalog or default value. */
  }
  return isValidAutoContinueSeconds(fallback) ? fallback : DEFAULT_ALIGNMENT_AUTO_CONTINUE_SECONDS
}

export function writeAlignmentAutoContinueSeconds(seconds: number): void {
  if (!isValidAutoContinueSeconds(seconds)) return
  try {
    localStorage.setItem(ALIGNMENT_AUTO_CONTINUE_KEY, String(seconds))
  } catch {
    /* Live state still updates via custom event. */
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(ALIGNMENT_AUTO_CONTINUE_EVENT, { detail: seconds }))
  }
}

export function formatAutoContinueOption(seconds: number): string {
  return seconds === 0 ? '不自动继续' : `${seconds} 秒`
}

export function autoContinueOptionList(current: number): number[] {
  const values = new Set<number>(ALIGNMENT_AUTO_CONTINUE_OPTIONS)
  if (isValidAutoContinueSeconds(current)) values.add(current)
  return [...values].sort((a, b) => a - b)
}
