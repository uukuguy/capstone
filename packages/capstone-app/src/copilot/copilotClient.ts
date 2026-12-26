import {commandKey} from '../commandKey'
import {isWorkMode} from '../threadInput'
import { HttpThreadTransport, ThreadTransportError } from '../threadHttpTransport'
import { waitForRetry } from '../httpRetry'
import { buildSendMessageCommand, parseWorkSnapshot } from '../threadWorkProtocol'
import { parseCommandReceipt, parseEventPage, ThreadProtocolError } from '../threadProtocol'
import { isAccountAuthMode } from '../threadAccess'
import { currentWorkspaceName, normalizeWorkspaceName } from '../workspaceName'
import type {
  CapstoneActionProposal,
  CapstoneCopilotClientConfig,
  SendCopilotTurnOptions,
  VerifiedGatewayCallTrace,
} from './types'

const THREAD_VERSION = '2'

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
    if (config.authMode !== undefined && !['open','operator','account'].includes(config.authMode))
      throw new Error('Invalid authentication mode')
    this.config = {...config, workspace: config.workspace === undefined ? undefined : normalizeWorkspaceName(config.workspace)}
  }

  private async doFetch(path: string, init: RequestInit): Promise<Response> {
    const impl = this.config.fetchImpl ?? globalThis.fetch
    const workspace = this.config.workspace ?? currentWorkspaceName()
    const account = this.config.authMode === undefined ? isAccountAuthMode() : this.config.authMode === 'account'
    const headers = new Headers(init.headers)
    if (workspace !== 'enterprise') headers.set('Capstone-Workspace', encodeURIComponent(workspace))
    else headers.delete('Capstone-Workspace')
    if (account) headers.set('X-Capstone-CSRF', '1')
    else headers.delete('X-Capstone-CSRF')
    if (path.startsWith('/api/v1/threads/')) headers.set('capstone-thread-version', THREAD_VERSION)
    const requestHeaders = Object.fromEntries(headers.entries())
    if (account) {
      delete requestHeaders['x-capstone-csrf']
      requestHeaders['X-Capstone-CSRF'] = '1'
    }
    const response = await impl(buildUrl(this.config.apiBaseUrl, path), {
      ...init,
      credentials: account ? 'include' : 'omit',
      cache: 'no-store',
      headers: requestHeaders,
    })
    if (path.startsWith('/api/v1/threads/') && response.ok && workspace !== 'enterprise') {
      let matches = false
      try { matches = normalizeWorkspaceName(decodeURIComponent(response.headers.get('Capstone-Workspace') ?? '')) === workspace }
      catch { /* Reject missing or invalid scope. */ }
      if (!matches) {
        await response.body?.cancel().catch(()=>undefined)
        throw new ThreadTransportError(409, 'Workspace response does not match the requested scope')
      }
    }
    return response
  }

  private threadTransport(): HttpThreadTransport {
    const configuredFetch = this.config.fetchImpl ?? globalThis.fetch
    const fetcher: typeof fetch = (input, init) => {
      const headers = new Headers(this.config.headers)
      for (const [key,value] of new Headers(init?.headers)) headers.set(key,value)
      // Scope and authentication are selected by the host configuration.
      if (this.config.workspace !== undefined) {
        if (this.config.workspace === 'enterprise') headers.delete('Capstone-Workspace')
        else headers.set('Capstone-Workspace',encodeURIComponent(this.config.workspace))
      }
      if (this.config.authMode !== undefined) {
        if (this.config.authMode === 'account') headers.set('X-Capstone-CSRF','1')
        else headers.delete('X-Capstone-CSRF')
      }
      return configuredFetch(input, {...init,headers})
    }
    return new HttpThreadTransport(this.config.apiBaseUrl ?? '', '', fetcher, '/api/v1/threads', THREAD_VERSION,
      this.config.workspace, this.config.authMode === undefined ? undefined : this.config.authMode === 'account')
  }

  private async resolveConversation(transport: HttpThreadTransport, threadId: string, signal?: AbortSignal) {
    const snapshot = parseWorkSnapshot(await transport.getSnapshot(threadId, signal))
    if (snapshot.threadId !== threadId) throw new ThreadProtocolError('Snapshot thread identity mismatch')
    const target = this.config.workTargetId
    const work = target !== undefined
      ? snapshot.works.find(item => item.workId === target)
      : snapshot.works.find(item => item.conversationMode && !item.goalMode)
    if (target !== undefined && !work) throw new ThreadProtocolError('Selected work is unavailable')
    return { snapshot, work }
  }

  async readConversation(threadId: string, signal?: AbortSignal) {
    const transport = this.threadTransport()
    const { snapshot, work } = await this.resolveConversation(transport, threadId, signal)
    const messages: import('./types').CopilotMessage[] = []
    // A new conversation must not inherit the history of task or Goal work.
    // Snapshots without any Work records still support unbound legacy turns.
    if (!work && snapshot.works.length > 0)
      return { messages, cursor: snapshot.lastEventSeq, attemptId: undefined, runId: snapshot.runId }
    const attempts = new Map<string, import('./types').CopilotMessage>()
    let cursor = snapshot.baseEventSeq
    while (cursor < snapshot.lastEventSeq) {
      const page = parseEventPage(await transport.readEvents(threadId, cursor, signal), cursor)
      if (page.threadId !== threadId || page.nextEventSeq <= cursor) throw new Error('Invalid history cursor')
      for (const event of page.events) {
        if (event.runId !== snapshot.runId) throw new ThreadProtocolError('History run identity mismatch')
        if (event.eventSeq > snapshot.lastEventSeq || event.visibility !== 'public' || !event.attemptId) continue
        if (event.eventType === 'command_accepted') {
          if (work && event.payload.work_id !== work.workId) continue
          const input = event.payload.payload as {text?: unknown} | undefined
          if (typeof input?.text !== 'string') continue
          messages.push({id: `user_${event.attemptId}`, role: 'user', content: input.text, status: 'done'})
          const answer: import('./types').CopilotMessage = {id: `answer_${event.attemptId}`, role: 'assistant', content: '', status: 'streaming'}
          attempts.set(event.attemptId, answer)
          messages.push(answer)
        }
        const answer = attempts.get(event.attemptId)
        if (!answer) continue
        if (event.eventType === 'assistant_text_delta' && typeof event.payload.text === 'string') answer.content += event.payload.text
        if (event.eventType === 'attempt_completed') {
          if (typeof event.payload.answer === 'string') answer.content = event.payload.answer
          answer.status = 'done'
        }
        if (['attempt_failed','attempt_interrupted','attempt_cancelled'].includes(event.eventType)) answer.status = 'error'
      }
      cursor = page.nextEventSeq
      if (!page.hasMore) break
    }
    const current = snapshot.currentAttempt
    const active = current && ['created','accepted','running','waiting','committing'].includes(current.phase)
      && (!work || current.workId === work.workId) ? current.attemptId : undefined
    if (active && !attempts.has(active)) {
      messages.push({id:`answer_${active}`, role:'assistant', content:'', status:'streaming'})
    }
    return { messages, cursor: snapshot.lastEventSeq, attemptId: active, runId: snapshot.runId }
  }

  async readMessages(threadId: string, signal?: AbortSignal) {
    return (await this.readConversation(threadId, signal)).messages
  }

  async followAttempt(threadId: string, cursor: number, initialAttemptId: string | undefined,
    options: SendCopilotTurnOptions = {}, commandId?: string, expectedRunId?: string) {
    const transport = this.threadTransport()
    let attemptId = initialAttemptId
    let disconnected = 0
    while (!options.signal?.aborted) {
      try {
        for await (const event of transport.streamEvents(threadId, cursor, options.signal)) {
          if (expectedRunId !== undefined && event.runId !== expectedRunId)
            throw new ThreadProtocolError('Stream run identity mismatch')
          cursor = event.eventSeq
          if (event.visibility !== 'public') continue
          if (!attemptId && event.eventType === 'command_accepted' && event.payload.command_id === commandId)
            attemptId = event.attemptId
          if (!attemptId || event.attemptId !== attemptId) continue
          options.onEvent?.(event.payload)
          if (event.eventType === 'assistant_text_delta' && typeof event.payload.text === 'string')
            options.onDelta?.(event.payload.text)
          if (event.eventType === 'attempt_completed') return { attempt_id: attemptId, answer: event.payload.answer }
          if (['attempt_failed', 'attempt_cancelled', 'attempt_interrupted'].includes(event.eventType))
            throw new Error(`Attempt ${event.eventType}`)
        }
        if (++disconnected > 3) throw new Error('Event stream disconnected')
      } catch (error) {
        if (options.signal?.aborted || error instanceof ThreadProtocolError || (error instanceof Error && error.message.startsWith('Attempt '))) throw error
        if (error instanceof ThreadTransportError && error.status >= 400 && error.status < 500) throw error
        if (++disconnected > 3) throw error
      }
      await waitForRetry(200 * disconnected, options.signal)
    }
    throw new DOMException('Aborted', 'AbortError')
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
    options: { readonlyOnly?: boolean; status?: 'ok' | 'error' | 'all'; limit?: number; attemptId?: string; cursor?: string; signal?: AbortSignal } = {},
  ): Promise<{ connection_id?: string | null; instance_id?: string | null; items: VerifiedGatewayCallTrace[]; through_event_seq?: number; has_more?: boolean; next_cursor?: string | null; complete?: boolean; limitations?: string[] }> {
    const params = new URLSearchParams()
    params.set('readonly_only', String(options.readonlyOnly ?? true))
    params.set('status', options.status ?? 'ok')
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit))
    }
    if (options.attemptId) params.set('attempt_id', options.attemptId)
    if (options.cursor) params.set('cursor', options.cursor)
    const response = await this.doFetch(`/api/v1/threads/${encodeURIComponent(threadId)}/gateway-calls?${params.toString()}`, {
      method: 'GET',
      headers: mergeHeaders(this.config),
      signal: options.signal,
    })
    return readJson(response)
  }

  async fetchProposals(
    threadId: string,
    options: { status?: 'all' | 'pending' | 'applying' | 'applied' | 'dismissed'; signal?: AbortSignal } = {},
  ): Promise<{ items: CapstoneActionProposal[] }> {
    const params = new URLSearchParams()
    if (options.status) {
      params.set('status', options.status)
    }
    const query = params.toString() ? `?${params.toString()}` : ''
    const items: CapstoneActionProposal[] = []
    let after = 0
    for (;;) {
      const separator = query ? '&' : '?'
      const response = await this.doFetch(`/api/v1/threads/${encodeURIComponent(threadId)}/proposals${query}${separator}after=${after}`, {
        method: 'GET', headers: mergeHeaders(this.config), signal: options.signal,
      })
      const page = await readJson<{items: CapstoneActionProposal[]; has_more?: boolean; next_cursor?: number | null}>(response)
      items.push(...page.items)
      if (!page.has_more) return {items}
      if (!Number.isSafeInteger(page.next_cursor) || page.next_cursor! <= after) throw new Error('Invalid proposal cursor')
      after = page.next_cursor!
    }
  }

  async resolveProposal(
    threadId: string,
    proposalId: string,
    status: 'applying' | 'applied' | 'dismissed',
    note?: string,
  ): Promise<CapstoneActionProposal> {
    let recoverable = true
    try {
      const response = await this.doFetch(
        `/api/v1/threads/${encodeURIComponent(threadId)}/proposals/${encodeURIComponent(proposalId)}/resolve`,
        {
          method: 'POST',
          headers: mergeHeaders(this.config),
          body: JSON.stringify(note ? { status, note } : { status }),
        },
      )
      recoverable = response.ok || response.status === 409 || response.status >= 500
      const body = await readJson<{ proposal: CapstoneActionProposal }>(response)
      if (body.proposal?.proposal_id !== proposalId || body.proposal.status !== status)
        throw new Error('Proposal acknowledgment mismatch')
      return body.proposal
    } catch (failure) {
      // The host may have committed before the response was lost. Read its
      // decision once. Never retry the business action to discover its state.
      if (!recoverable) throw failure
      const page = await this.fetchProposals(threadId, {status:'all'}).catch(() => null)
      const saved = page?.items.find(item => item.proposal_id === proposalId)
      if (saved && (saved.status === (status === 'applying' ? 'applied' : status)))
        return saved
      throw failure
    }
  }

  async sendTurn(
    threadId: string,
    prompt: string,
    options: SendCopilotTurnOptions = {},
  ) {
    const mode = options.workMode
    if (mode !== undefined && !isWorkMode(mode)) throw new ThreadProtocolError('工作模式无效')
    const idSeed = commandKey()
    const transport = this.threadTransport()
    const { snapshot, work } = await this.resolveConversation(transport, threadId, options.signal)
    const command = buildSendMessageCommand(threadId, snapshot.runId, `cmd_${idSeed}`,
      `idem_${idSeed}`, work?.workId ?? 'new', work?.revision ?? 0, prompt)
    command.payload = {
      text: prompt,
      ...(mode === undefined ? {} : { work_mode: mode }),
      ...(options.appContext ? { app_context: { ...options.appContext, schema: 'capstone-app-context/1' as const } } : {}),
    }
    let response: unknown
    try {
      response = await transport.sendWorkCommand(command, options.signal)
    } catch (error) {
      if (options.signal?.aborted) throw error
      if (error instanceof ThreadTransportError && error.status >= 400 && error.status < 500) throw error
      // The first response may have been lost after commit. Repeat only the
      // same operation identity so the server returns its existing receipt.
      response = await transport.sendWorkCommand(command, options.signal)
    }
    const receipt = parseCommandReceipt(response)
    if (receipt.commandId !== command.command_id || receipt.idempotencyKey !== command.idempotency_key
      || receipt.threadId !== threadId || (receipt.runId !== undefined && receipt.runId !== snapshot.runId))
      throw new Error('Command receipt identity mismatch')
    if (receipt.status !== 'accepted') throw new Error(receipt.rejection ?? 'Command was not accepted')
    const attemptId = typeof receipt.target?.attempt_id === 'string' ? receipt.target.attempt_id : undefined
    options.onAccepted?.(receipt.commandId, attemptId)
    return this.followAttempt(threadId, snapshot.lastEventSeq, attemptId, options, command.command_id, snapshot.runId)
  }
}
