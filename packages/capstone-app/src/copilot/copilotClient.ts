import type {
  CapstoneActionProposal,
  CapstoneCopilotClientConfig,
  SendCopilotTurnOptions,
  VerifiedGatewayCallTrace,
} from './types'

function buildUrl(base: string | undefined, path: string): string {
  const trimmed = (base ?? '').replace(/\/+$/, '')
  return `${trimmed}${path}`
}

function mergeHeaders(config: CapstoneCopilotClientConfig, extra?: Record<string, string>): Record<string, string> {
  return {
    'Content-Type': 'application/json',
    ...(config.headers ?? {}),
    ...(extra ?? {}),
  }
}

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(`HTTP ${response.status}: ${text || response.statusText}`)
  }
  return (await response.json()) as T
}

export class CapstoneCopilotClient {
  private readonly config: CapstoneCopilotClientConfig

  constructor(config: CapstoneCopilotClientConfig = {}) {
    this.config = config
  }

  private doFetch(path: string, init: RequestInit): Promise<Response> {
    const impl = this.config.fetchImpl ?? globalThis.fetch
    return impl(buildUrl(this.config.apiBaseUrl, path), init)
  }

  async fetchCapabilities(signal?: AbortSignal): Promise<Record<string, unknown>> {
    const response = await this.doFetch('/health/ready', {
      method: 'GET',
      headers: mergeHeaders(this.config),
      signal,
    })
    return readJson<Record<string, unknown>>(response)
  }

  async fetchGatewayCalls(
    threadId: string,
    options: { readonlyOnly?: boolean; status?: 'ok' | 'error' | 'all'; limit?: number; signal?: AbortSignal } = {},
  ): Promise<{ connection_id?: string | null; instance_id?: string | null; items: VerifiedGatewayCallTrace[] }> {
    const params = new URLSearchParams()
    params.set('readonly_only', String(options.readonlyOnly ?? true))
    params.set('status', options.status ?? 'ok')
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit))
    }
    const response = await this.doFetch(`/api/v1/threads/${encodeURIComponent(threadId)}/gateway-calls?${params.toString()}`, {
      method: 'GET',
      headers: mergeHeaders(this.config),
      signal: options.signal,
    })
    return readJson(response)
  }

  async fetchProposals(
    threadId: string,
    options: { status?: 'all' | 'pending' | 'applied' | 'dismissed'; signal?: AbortSignal } = {},
  ): Promise<{ items: CapstoneActionProposal[] }> {
    const params = new URLSearchParams()
    if (options.status) {
      params.set('status', options.status)
    }
    const query = params.toString() ? `?${params.toString()}` : ''
    const response = await this.doFetch(`/api/v1/threads/${encodeURIComponent(threadId)}/proposals${query}`, {
      method: 'GET',
      headers: mergeHeaders(this.config),
      signal: options.signal,
    })
    return readJson(response)
  }

  async resolveProposal(
    threadId: string,
    proposalId: string,
    status: 'applied' | 'dismissed',
    note?: string,
  ): Promise<CapstoneActionProposal> {
    const response = await this.doFetch(
      `/api/v1/threads/${encodeURIComponent(threadId)}/proposals/${encodeURIComponent(proposalId)}/resolve`,
      {
        method: 'POST',
        headers: mergeHeaders(this.config),
        body: JSON.stringify(note ? { status, note } : { status }),
      },
    )
    const body = await readJson<{ proposal: CapstoneActionProposal }>(response)
    return body.proposal
  }

  async sendTurn(
    threadId: string,
    prompt: string,
    options: SendCopilotTurnOptions = {},
  ): Promise<Record<string, unknown>> {
    const idSeed = `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`
    const command = {
      schema: 'capstone-command/1',
      command_id: `cmd_${idSeed}`,
      idempotency_key: `idem_${idSeed}`,
      thread_id: threadId,
      kind: 'send_message',
      target: {
        kind: 'work',
        id: this.config.workTargetId ?? 'wrk_main',
        expected_revision: 0,
      },
      payload: {
        text: prompt,
        ...(options.workMode === 'aligned' ? { work_mode: 'aligned' } : {}),
        ...(options.appContext
          ? {
              app_context: {
                schema: 'capstone-app-context/1' as const,
                ...options.appContext,
              },
            }
          : {}),
      },
    }

    const response = await this.doFetch(`/api/v1/threads/${encodeURIComponent(threadId)}/work`, {
      method: 'POST',
      headers: mergeHeaders(this.config, { Accept: 'text/event-stream, application/json' }),
      body: JSON.stringify(command),
      signal: options.signal,
    })

    if (!response.ok) {
      const text = await response.text().catch(() => '')
      throw new Error(`HTTP ${response.status}: ${text || response.statusText}`)
    }

    const contentType = response.headers.get('content-type') ?? ''
    if (!contentType.includes('text/event-stream') || !response.body) {
      return (await response.json()) as Record<string, unknown>
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let finalPayload: Record<string, unknown> = {}

    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        break
      }
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split(/\r?\n/)
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.startsWith('data:')) {
          continue
        }
        const rawData = line.slice(5).trim()
        if (!rawData || rawData === '[DONE]') {
          continue
        }
        try {
          const parsed = JSON.parse(rawData) as Record<string, unknown>
          options.onEvent?.(parsed)
          if (parsed.type === 'assistant_delta' && typeof parsed.text === 'string') {
            options.onDelta?.(parsed.text)
          }
          if (typeof parsed.answer === 'string' && !parsed.type) {
            options.onDelta?.(parsed.answer)
          }
          finalPayload = parsed
        } catch {
          // Ignore malformed non-JSON SSE keepalive comments/lines.
        }
      }
    }
    return finalPayload
  }
}
