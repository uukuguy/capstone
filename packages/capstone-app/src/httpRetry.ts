import {applicationCapacity} from './applicationCapacity'
import {observeServerClock} from './serverClock'

export function waitForRetry(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve() }, ms)
    function abort() { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    if (signal?.aborted) abort()
    else signal?.addEventListener('abort', abort, { once: true })
  })
}

/** Recover bounded cold starts for reads. Writes retain their own retry contract. */
export async function fetchWithReadRetry(url: string, init: RequestInit = {}, fetcher: typeof fetch = fetch,
                                         readAttempts: number = applicationCapacity('ui_read_attempts')): Promise<Response> {
  const read = !init.method || init.method.toUpperCase() === 'GET'
  return fetchWithRetry(url, init, fetcher, read ? readAttempts : 1)
}

/** Preparing the workers again is safe after a failed startup connection. */
export function fetchWorkbenchPreparation(origin: string, signal: AbortSignal): Promise<Response> {
  return fetchWithRetry(`${origin.replace(/\/$/, '')}/api/v1/workbench-preparation`, {
    method: 'POST', signal, credentials: 'omit', cache: 'no-store',
  }, fetch, applicationCapacity('ui_access_attempts'))
}

async function fetchWithRetry(url: string, init: RequestInit, fetcher: typeof fetch,
                              attempts: number): Promise<Response> {
  for (let attempt = 0; attempt < attempts; attempt++) {
    init.signal?.throwIfAborted()
    let response: Response
    const started = performance.now()
    try { response = await fetcher.call(globalThis, url, init) }
    catch (cause) {
      if (attempt + 1 === attempts || !(cause instanceof TypeError)) throw cause
      await waitForRetry(Math.min(applicationCapacity('ui_read_retry_base_ms') * 2 ** attempt, applicationCapacity('ui_read_retry_max_ms')), init.signal)
      continue
    }
    if ([502, 503, 504].includes(response.status) && attempt + 1 < attempts) {
      await response.body?.cancel()
      await waitForRetry(Math.min(applicationCapacity('ui_read_retry_base_ms') * 2 ** attempt, applicationCapacity('ui_read_retry_max_ms')), init.signal)
      continue
    }
    const configuredOrigin = import.meta.env.VITE_API_ORIGIN || window.location.origin
    if (new URL(url, window.location.href).origin === new URL(configuredOrigin).origin && response.ok)
      observeServerClock(response.headers.get('Date'), started, performance.now())
    return response
  }
  throw new Error('读取请求未完成')
}
