import {assertCapacity} from './applicationCapacity'

export async function* eventFrames(body: ReadableStream<Uint8Array>) {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const encoder = new TextEncoder()
  let buffer = ''
  let previousCR = false
  try {
    while (true) {
      const {done, value} = await reader.read()
      if (done) return
      let chunk = decoder.decode(value, {stream: true})
      if (!chunk) continue
      if (previousCR && chunk.startsWith('\n')) chunk = chunk.slice(1)
      previousCR = chunk.endsWith('\r')
      buffer += chunk.replace(/\r\n?/g, '\n')
      let boundary: number
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        assertCapacity(encoder.encode(frame).byteLength, 'event_bytes', 'transport.sse.frame')
        let eventName = ''
        const data: string[] = []
        for (const line of frame.split('\n')) {
          const colon = line.indexOf(':')
          const field = colon < 0 ? line : line.slice(0, colon)
          const text = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
          if (field === 'data') data.push(text)
          if (field === 'event') eventName = text
        }
        if (data.length) yield {eventName, data: data.join('\n')}
      }
      assertCapacity(encoder.encode(buffer).byteLength, 'event_bytes', 'transport.sse.buffer')
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
