import type { EventEnvelope } from './threadProtocol'

const closed = new Set(['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted','attempt_delivery_recovered'])
const baseFields = new Set(['schema','id','thread_id','attempt_id','author','revision','sequence','kind','text'])
const stepExtraFields = new Set(['step','phase','action','outcome','wake_reason','parent_step'])
const stepPhases = new Set(['active','done','limited'])
const wakeReasons = new Set(['instruction','results','capability','repair','correction','reuse'])
const priorExpKinds = new Set(['recipe','card','quirk'])
const priorAtlasKinds = new Set(['object','metric','object_type','relation'])

export type PriorExperienceItem = {
  kind: 'recipe' | 'card' | 'quirk'
  title: string
  detail: string
  status?: 'active' | 'stale'
  hit_count?: number
}

export type PriorAtlasItem = {
  kind: 'object' | 'metric' | 'object_type' | 'relation'
  title: string
  detail: string
}

export type ReaderPriorDetail = {
  gateway?: string
  counts: { recipes: number; cards: number; quirks: number; atlas: number }
  experience: PriorExperienceItem[]
  atlas: PriorAtlasItem[]
}

export type ReaderUpdate = {
  id: string
  revision: number
  sequence: number
  eventSeq: number
  occurredAt: string
  startedAt?: string
  kind: 'intent' | 'progress' | 'applied' | 'limit' | 'step' | 'prior'
  step?: number
  phase?: 'active' | 'done' | 'limited'
  action?: string
  outcome?: string
  wakeReason?: 'instruction' | 'results' | 'capability' | 'repair' | 'correction' | 'reuse'
  parentStep?: number
  prior?: ReaderPriorDetail
  text: string
}

const positive = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value > 0

const nonNegInt = (value: unknown, max: number): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value <= max

const safeText = (value: unknown, maxLen: number): value is string =>
  typeof value === 'string' && value.trim().length > 0 && Array.from(value).length <= maxLen &&
  !/[<>\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(value)

const safePriorText = (value: unknown, maxLen: number): value is string =>
  safeText(value, maxLen) && !/[{}]/.test(value)

function parsePriorDetail(raw: unknown): ReaderPriorDetail | undefined {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return
  const obj = raw as Record<string, unknown>
  for (const key of Object.keys(obj)) {
    if (key !== 'gateway' && key !== 'counts' && key !== 'experience' && key !== 'atlas') return
  }
  if (obj.gateway !== undefined && !safePriorText(obj.gateway, 64)) return
  const rawCounts = obj.counts
  if (!rawCounts || typeof rawCounts !== 'object' || Array.isArray(rawCounts)) return
  const c = rawCounts as Record<string, unknown>
  const countKeys = Object.keys(c)
  if (countKeys.length !== 4 || !countKeys.every(k => k === 'recipes' || k === 'cards' || k === 'quirks' || k === 'atlas')) return
  if (!nonNegInt(c.recipes, 100) || !nonNegInt(c.cards, 100) || !nonNegInt(c.quirks, 100) || !nonNegInt(c.atlas, 100)) return
  if (c.recipes + c.cards + c.quirks + c.atlas < 1) return
  if (!Array.isArray(obj.experience) || obj.experience.length > 6 || !Array.isArray(obj.atlas) || obj.atlas.length > 8) return
  if (obj.experience.length === 0 && obj.atlas.length === 0) return

  const experience: PriorExperienceItem[] = []
  for (const entry of obj.experience) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return
    const item = entry as Record<string, unknown>
    for (const k of Object.keys(item)) {
      if (k !== 'kind' && k !== 'title' && k !== 'detail' && k !== 'status' && k !== 'hit_count') return
    }
    if (typeof item.kind !== 'string' || !priorExpKinds.has(item.kind) ||
        !safePriorText(item.title, 80) || !safePriorText(item.detail, 180)) return
    if (item.status !== undefined && item.status !== 'active' && item.status !== 'stale') return
    if (item.hit_count !== undefined && (!positive(item.hit_count) || item.hit_count > 100000)) return
    experience.push({
      kind: item.kind as PriorExperienceItem['kind'],
      title: item.title.trim(),
      detail: item.detail.trim(),
      ...(item.status ? {status: item.status} : {}),
      ...(item.hit_count ? {hit_count: item.hit_count} : {}),
    })
  }

  const atlas: PriorAtlasItem[] = []
  for (const entry of obj.atlas) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return
    const item = entry as Record<string, unknown>
    const keys = Object.keys(item)
    if (keys.length !== 3 || !keys.every(k => k === 'kind' || k === 'title' || k === 'detail')) return
    if (typeof item.kind !== 'string' || !priorAtlasKinds.has(item.kind) ||
        !safePriorText(item.title, 80) || !safePriorText(item.detail, 180)) return
    atlas.push({
      kind: item.kind as PriorAtlasItem['kind'],
      title: item.title.trim(),
      detail: item.detail.trim(),
    })
  }

  return {
    ...(typeof obj.gateway === 'string' ? {gateway: obj.gateway.trim()} : {}),
    counts: {recipes: c.recipes, cards: c.cards, quirks: c.quirks, atlas: c.atlas},
    experience,
    atlas,
  }
}

/** Never synthesize a public statement from a process comment, tool result or thinking delta. */
export function readerUpdate(event: EventEnvelope): ReaderUpdate | undefined {
  if (event.visibility !== 'public' || event.eventType !== 'runtime_event' ||
      event.payload.native_type !== 'reader_update' || !event.attemptId || !positive(event.eventSeq)) return
  const update = event.payload.reader_update
  if (!update || typeof update !== 'object' || Array.isArray(update)) return
  const value = update as Record<string, unknown>
  const {id, kind, text, revision, sequence} = value
  if (value.schema !== 'capstone-reader-update/1' || value.thread_id !== event.threadId ||
      value.attempt_id !== event.attemptId || typeof id !== 'string' || !/^update-[0-9a-f]{24}$/.test(id) ||
      !positive(revision) || !positive(sequence) ||
      (kind !== 'intent' && kind !== 'progress' && kind !== 'limit' && kind !== 'applied' && kind !== 'step' && kind !== 'prior') ||
      value.author !== (kind === 'intent' ? 'model' : 'host') ||
      !safeText(text, 240)) return
  for (const key of Object.keys(value)) {
    if (baseFields.has(key)) continue
    if (kind === 'applied' && key === 'instruction_id') continue
    if (kind === 'step' && stepExtraFields.has(key)) continue
    if (kind === 'prior' && key === 'prior') continue
    return
  }
  if (kind === 'prior') {
    const prior = parsePriorDetail(value.prior)
    if (!prior) return
    return {id, kind, prior, text: text.trim(), revision, sequence, eventSeq: event.eventSeq, occurredAt: event.occurredAt}
  }
  if (kind === 'applied' && (revision < 2 || typeof value.instruction_id !== 'string' ||
      !value.instruction_id || value.instruction_id.length > 256)) return
  if (kind === 'step') {
    const {step, phase, action, outcome, wake_reason, parent_step} = value
    if (!positive(step) || step > 1000 || typeof phase !== 'string' || !stepPhases.has(phase) || !safeText(action, 120)) return
    if (outcome !== undefined && !safeText(outcome, 120)) return
    if (wake_reason !== undefined && (typeof wake_reason !== 'string' || !wakeReasons.has(wake_reason))) return
    if (parent_step !== undefined && (!positive(parent_step) || parent_step >= step)) return
    return {
      id,
      kind,
      step,
      phase: phase as ReaderUpdate['phase'],
      action: action.trim(),
      ...(outcome ? {outcome: outcome.trim()} : {}),
      ...(wake_reason ? {wakeReason: wake_reason as ReaderUpdate['wakeReason']} : {}),
      ...(parent_step ? {parentStep: parent_step} : {}),
      text: text.trim(),
      revision,
      sequence,
      eventSeq: event.eventSeq,
      occurredAt: event.occurredAt,
      startedAt: event.occurredAt,
    }
  }
  return {id, kind, text: text.trim(), revision, sequence, eventSeq: event.eventSeq, occurredAt: event.occurredAt}
}

export function readerUpdates(events: readonly EventEnvelope[], thread: string, attempt: string): ReaderUpdate[] {
  const seen = new Set<string>()
  const rows: ReaderUpdate[] = []
  let revision = 0, sequence = 0
  for (const event of events.filter(e => e.threadId === thread && e.attemptId === attempt &&
       e.visibility === 'public' && (closed.has(e.eventType) || e.payload.native_type === 'reader_update'))
       .sort((a,b) => a.eventSeq - b.eventSeq)) {
    if (closed.has(event.eventType)) break
    const note = readerUpdate(event)
    if (!note || seen.has(note.id) || note.revision < revision || note.sequence <= sequence) continue
    seen.add(note.id)
    revision = note.revision
    sequence = note.sequence
    if (note.kind === 'step' && note.step !== undefined) {
      const existingIndex = rows.findIndex(row => row.revision === revision && row.kind === 'step' && row.step === note.step)
      if (existingIndex >= 0) {
        const prev = rows[existingIndex]
        rows[existingIndex] = {
          ...note,
          startedAt: prev.startedAt ?? prev.occurredAt,
        }
        continue
      }
      rows.push(note)
      continue
    }
    if (!rows.some(row => row.revision === revision && row.kind === note.kind && row.text === note.text)) {
      rows.push(note)
    }
  }
  return rows
}
