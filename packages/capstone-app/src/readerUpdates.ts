import type { EventEnvelope } from './threadProtocol'

const closed = new Set(['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted','attempt_delivery_recovered'])
const fields = new Set(['schema','id','thread_id','attempt_id','author','revision','sequence','kind','text'])

export type ReaderUpdate = {
  id: string
  revision: number
  sequence: number
  eventSeq: number
  kind: 'intent' | 'progress' | 'applied' | 'limit'
  text: string
}

const positive = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value > 0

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
      (kind !== 'intent' && kind !== 'progress' && kind !== 'limit' && kind !== 'applied') ||
      value.author !== (kind === 'intent' ? 'model' : 'host') ||
      typeof text !== 'string' || !text.trim() || Array.from(text).length > 240 ||
      /[<>\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(text) ||
      Object.keys(value).some(key => !fields.has(key) && !(kind === 'applied' && key === 'instruction_id'))) return
  if (kind === 'applied' && (revision < 2 || typeof value.instruction_id !== 'string' ||
      !value.instruction_id || value.instruction_id.length > 256)) return
  return {id, kind, text: text.trim(), revision, sequence, eventSeq: event.eventSeq}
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
    if (note.kind === 'progress') {
      const prior = rows.findIndex(row => row.revision === revision && row.kind === 'progress')
      if (prior >= 0) rows.splice(prior, 1)
    }
    if (!rows.some(row => row.revision === revision && row.kind === note.kind && row.text === note.text)) {
      rows.push(note)
    }
  }
  return rows
}
