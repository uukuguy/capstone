// Input is a host-published event stream, never the raw model stream.
const kinds = new Set(['understanding', 'finding', 'change', 'limit', 'queued', 'applied'])

export function updates(events, thread, attempt) {
  if (!thread || !attempt) return []
  const seen = new Set()
  const rows = []
  let revision = 0
  for (const e of [...events].sort((a,b) => a.eventSeq - b.eventSeq)) {
    if (e.visibility !== 'public' || e.threadId !== thread || e.attemptId !== attempt ||
        !Number.isSafeInteger(e.eventSeq) || e.eventSeq < 1) continue
    if (['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(e.eventType)) break
    if (e.eventType !== 'runtime_event' || e.payload?.native_type !== 'reader_update') continue
    const p = e.payload.update
    if (p?.schema !== 'capstone-reader-update/1' || p.thread !== thread || p.attempt !== attempt ||
        !Number.isSafeInteger(p.revision) || p.revision < 1 || p.revision < revision ||
        !kinds.has(p.kind) || !['model','host'].includes(p.author) ||
        (['queued','applied'].includes(p.kind) && p.author !== 'host') ||
        typeof p.id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(p.id) ||
        typeof p.text !== 'string' || !p.text.trim() || p.text.length > 240 ||
        /[<>\r\n]/.test(p.text) || seen.has(p.id)) continue
    revision = p.revision
    seen.add(p.id)
    const text = p.text.trim()
    if (rows.at(-1)?.text === text && rows.at(-1).revision === revision) continue
    rows.push({id:p.id, kind:p.kind, author:p.author, revision, text})
  }
  return rows
}
