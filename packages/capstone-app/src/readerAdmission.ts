import routes from './readerPolicy.generated.json'
import {parseCheckpointFence} from './alignmentCheckpoint'

// Historical replies and live deltas are untrusted. The API alone can extract
// an answer from a protocol. The App only displays admitted prose and data.
const policy: Readonly<Record<string, string>> = routes
const marker = /<\/?capstone-(?:work|answer(?:-summary)?)(?:[>\s]|$)|["'](?:answer|summary|verdict|summary_points|task_state_report|decision|findings|metrics)["']\s*:|[{,]\s*(?:answer|summary|verdict|summary_points|task_state_report|decision|findings|metrics)\s*:|["']?schema["']?\s*:\s*["']?capstone-(?:answer-view|work)\//i
const control = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u
const arrayStart = /^\[\s*(?:["{\[\]]|(?:true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(?:,|\]$|$)|$)/
const intervalProse = /^\[\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*,\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*\][ \t]+[^\s{\[\]"',}:]/
const fence = /^```(?:json)?[ \t]*\r?\n\s*/i
const escapes = /\\(u[0-9a-fA-F]{4}|["\\/nrtbf])/g
const punctuation: Record<string, string> = { '“':'"', '”':'"', '‘':"'", '’':"'", '：':':', '｛':'{', '｝':'}', '，':',' }

function normalized(text: string) {
  for (let i = 0; i < 6 && text.includes('\\'); i++) {
    const next = text.replace(escapes, (_, code: string) =>
      code[0] === 'u' ? String.fromCharCode(parseInt(code.slice(1), 16)) : '"\\/'.includes(code) ? code : ' ')
    if (text === next) break
    text = next
  }
  if (text.search(escapes) >= 0) return undefined
  return text.replace(/[“”‘’：｛｝，]/g, ch => punctuation[ch])
}

function data(text: string) {
  try {
    JSON.parse(text, (key, value) => {
      if (control.test(key) || (typeof value === 'string' && control.test(value)) ||
          (typeof value === 'number' && !Number.isFinite(value))) throw new Error('Invalid JSON data')
      return value
    })
    // JSON.parse accepts duplicate fields. Inspect only already valid tokens.
    const stack: Set<string>[] = []
    const tokens = /"(?:[^"\\]|\\.)*"|[{}]/g
    for (let token; (token = tokens.exec(text)) !== null;) {
      if (token[0] === '{') stack.push(new Set())
      else if (token[0] === '}') stack.pop()
      else if (stack.length) {
        let i = tokens.lastIndex
        while (i < text.length && /\s/.test(text[i])) i++
        if (text[i] === ':') {
          const keys = stack[stack.length - 1], key = JSON.parse(token[0])
          if (keys.has(key)) return false
          keys.add(key)
        }
      }
    }
    return true
  } catch {
    return false
  }
}

function blocksValid(text: string) {
  const opening = /(?:^|\n)[ \t]*```json[ \t]*\r?\n/ig
  while (opening.exec(text)) {
    const end = text.indexOf('```', opening.lastIndex)
    if (end < 0 || !data(text.slice(opening.lastIndex, end))) return false
    opening.lastIndex = end + 3
  }
  return true
}

function shape(raw: string, text: string, pending: boolean) {
  if (!text || control.test(raw)) return 'invalid'
  const scan = normalized(text)
  if (scan === undefined) return 'invalid'
  if (marker.test(scan)) return 'internal'
  if (text.startsWith('{') || (arrayStart.test(text) && !intervalProse.test(text)) || /^```json[ \t]*\r?\n/i.test(raw.trim())) return 'structured'
  if (pending && (['<capstone-work>', '<capstone-answer>', '<capstone-answer-summary>']
    .some(tag => tag.startsWith(scan.toLowerCase())) || /\{\s*(?:["']|$)/.test(scan))) return 'internal'
  if (text.includes('```') && !blocksValid(text)) return 'invalid'
  const tail = text.includes('\n') ? text.match(/(?:^|\n)[ \t]*([{\[]\s*(?:["'{\[]|-?\d+(?:\.\d+)?\s*,)[^\n]*)$/) : null
  if (tail && !data(tail[1])) return 'invalid'
  const inner = scan.replace(/^["\s]+/, '')
  if (inner.startsWith('{') || (arrayStart.test(inner) && !intervalProse.test(inner))) return 'invalid'
  return 'prose'
}

// A progress entry describes one item. It cannot introduce a data payload or a control card.
export function progressLine(value: unknown): string {
  if (typeof value !== 'string') return ''
  const text = value.trim()
  if (text.length > 320 || Array.from(text).length > 160 || /[\r\n{}]|```|!\[/.test(text)) return ''
  return shape(text, text, false) === 'prose' ? text : ''
}

// A field cannot embed a second reply, a JSON document or a control card.
export function readableField(value: string): boolean {
  return shape(value, value.trim(), false) === 'prose' && !value.includes('```')
}

// Both structured fields and unconsumed Markdown text use the same label
// boundaries. Preserve code, math, escaped asterisks and arithmetic verbatim.
export function* readerLabels(value: string, mode: 'markdown' | 'field') {
  const tokens = /\x60+[^\x60\n]*\x60+|\$[^$\r\n]*\$|(?<![\\*])\*\*(?!\*)([^*\r\n\x60]+?)(?<!\\)\*\*(?!\*)/gu
  for (const match of value.matchAll(tokens)) {
    if (!match[1]) continue
    const label = match[1].trim()
    if (!label || (mode === 'markdown' && !/[\p{Script=Han}【】（）]/u.test(label))) continue
    if (label !== match[1] && !/^【[^【】]+】$/u.test(label)) continue
    yield {index: match.index, end: match.index + match[0].length, label}
  }
}

export function readerMessage(value: string, pending = false): string {
  if (value.includes('```capstone-alignment-checkpoint')) {
    const card = parseCheckpointFence(value)
    const raw = value.match(/```capstone-alignment-checkpoint\r?\n([^\n]{1,32768})\r?\n```/)
    if (!card || !raw || !data(raw[1]) || value.split('```capstone-alignment-checkpoint').length !== 2) return ''
    if (!readerMessage(JSON.stringify(Object.values(card.payload))) ||
        [card.before, card.after].some(part => part.trim() && !readerMessage(part))) return ''
    return policy[(pending ? 'pending' : 'final') + '|structured|data'] === 'data' ? value : ''
  }
  const trimmed = value.trim()
  const text = fence.test(trimmed) ? trimmed.replace(fence, '').replace(/```$/, '').trim() : trimmed
  const kind = shape(value, text, pending)
  const decoded = kind === 'structured' && !pending ? data(text) ? 'data' : 'failed' : 'untouched'
  const channel = policy[[pending ? 'pending' : 'final', kind, decoded].join('|')]
  return channel === 'text' || channel === 'data' ? value : ''
}
