import {readerUpdate} from './readerUpdates'
import {applicationCapacity,CapacityError,observeCapacity,rethrowDebugCapacity,assertCapacity} from './applicationCapacity'
import { parseContext, parseThreadSnapshot, type CommandReceipt, type EventEnvelope, type EventPage, type ModelContextSnapshot, type ThreadSnapshot } from './threadProtocol'
import { parseNetworkDiagram, parseNetworkView } from './networkValidation'
import type { DiagramNetworkView, NetworkDiagram } from './types'
import type { ThreadCatalog } from './threadCatalog'
import type { ModelWorkspace, OpenedModel } from './threadModelWorkspace'
import { readPendingCommands, writePendingCommands } from './threadSessionState'
import { parseWorkSnapshot, type WorkSnapshot } from './threadWorkProtocol'
import type { AnyThreadCommand } from './threadClient'
import { ThreadTransportError,isThreadVersionError } from './threadHttpTransport'
import { ResultProjectionDelivery } from './resultProjectionDelivery'
import {ResponseIntentProjection} from './responseIntentProjection'
import {parseThinkingPreview,type ThinkingPreview} from './thinkingPreview'
import {
  CapstoneThreadClient, type ThreadCommand, type ThreadTransport, type ThreadTransportState,
} from './threadClient'

const WORK_REFRESH_EVENTS = new Set(['session_skills_changed', 'session_title_changed', 'command.applied', 'attempt_started', 'attempt_cancel_requested', 'attempt_completed',
  'attempt_failed', 'attempt_cancelled', 'attempt_interrupted', 'model_workspace_changed', 'model_context_activated',
  'model_context_reopened', 'model_context_reverted', 'selection_activated', 'selection_reverted', 'runtime_mode_changed'])
const EMPTY_ATTEMPT_EVENTS: readonly EventEnvelope[] = []

export type ThreadConnection = ThreadTransportState | 'connecting'

export type PendingThreadCommand = {
  command: AnyThreadCommand
  receipt?: CommandReceipt
}

export type ThreadGridPage = {
  pageId: string
  context: ModelContextSnapshot
  networkView: DiagramNetworkView | null
}

/** Stable model membership is independent of Context/Attempt replay views. */
export type ThreadModelWorkingPage = {
  entryId: string
  model: OpenedModel
  context: ModelContextSnapshot | null
}

export type ThreadNetworkTask = {
  attemptId: string
  eventSeq: number
  pageId: string
  context: ModelContextSnapshot
  view: DiagramNetworkView
  presentationSource?: 'admitted_layer' | 'historical_baseline'
}

export type ThreadProjectionState = {
  connection: ThreadConnection
  synchronizationError?: string
  snapshot: ThreadSnapshot | null
  workSnapshot?: WorkSnapshot | null
  eventSeq: number
  resyncRequired: boolean
  pendingCommands: readonly PendingThreadCommand[]
  viewedGridPageId: string | null
  catalog: ThreadCatalog | null
  modelWorkspace?: ModelWorkspace | null
  networkView: DiagramNetworkView | null
  gridPages: readonly ThreadGridPage[]
  hasOlderHistory: boolean
  historyLoading: boolean
  historyAtLatest: boolean
}

export type ThreadFixtureDocument = {
  snapshot: unknown
  events: unknown
  assertions?: { transport_state?: unknown }
  local_view?: { viewed_grid_page_id?: unknown; draft?: unknown; replay?: unknown }
  catalog?: unknown
}

function fixtureConnection(fixture: ThreadFixtureDocument): ThreadTransportState {
  const value = fixture.assertions?.transport_state
  if (value === 'reconnecting' || value === 'resync_required' || value === 'offline') return value
  return 'live'
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return value as Record<string, unknown>
}

function acceptedInstruction(event: EventEnvelope): boolean {
  return event.eventType === 'command_accepted'
    && ['send_auto', 'send_ordinary', 'send_professional', 'send_message'].includes(String(event.payload.kind))
}

function countConversationMessages(events: readonly EventEnvelope[]): number {
  const assistant = new Set<string>()
  let messages = 0
  for (const event of events) {
    if (acceptedInstruction(event)) {
      const command = record(event.payload.payload)
      if (typeof command.text === 'string' && command.text.trim()) messages += 1
      continue
    }
    if (!['attempt_started', 'assistant_text_delta', 'attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted'].includes(event.eventType)) continue
    const key = event.attemptId || event.turnId || event.eventId
    if (!assistant.has(key)) { assistant.add(key); messages += 1 }
  }
  return messages
}

function startsAtConversationBoundary(events: readonly EventEnvelope[]): boolean {
  const first = events.find((event) => event.visibility === 'public')
  if (!first || acceptedInstruction(first)) return true
  return !first.attemptId && !first.turnId
}

function historyBytes(events: readonly EventEnvelope[]): number {
  return events.reduce((total, event) => total + new TextEncoder().encode(JSON.stringify(event)).byteLength, 0)
}

function mergeHistoryEvents(existing: readonly EventEnvelope[], incoming: readonly EventEnvelope[]): EventEnvelope[] {
  const merged = new Map(existing.map((event) => [event.eventSeq, event]))
  for (const event of incoming) {
    const previous = merged.get(event.eventSeq)
    if (previous && previous.eventId !== event.eventId) throw new Error('历史消息身份冲突')
    merged.set(event.eventSeq, event)
  }
  return [...merged.values()].sort((a, b) => a.eventSeq - b.eventSeq)
}

function shouldLoadInitialHistory(events: readonly EventEnvelope[]): boolean {
  return (countConversationMessages(events) < applicationCapacity('ui_initial_history_messages') || !startsAtConversationBoundary(events))
    && events.length < applicationCapacity('event_buffer_count') && historyBytes(events) < applicationCapacity('event_buffer_bytes')
}

export function instructionOrdinal(events: readonly EventEnvelope[], attemptId: string | undefined): number | undefined {
  const attempts = new Map<string, number>()
  const turns = new Map<string, number>()
  let next = 0
  for (const event of events) {
    if (event.eventType !== 'command_accepted' || !event.attemptId) continue
    const kind = event.payload.kind
    if (['send_auto', 'send_ordinary', 'send_professional', 'send_message'].includes(String(kind))) {
      const ordinal = attempts.get(event.attemptId) || (event.turnId && turns.get(event.turnId)) || ++next
      attempts.set(event.attemptId, ordinal)
      if (event.turnId) turns.set(event.turnId, ordinal)
    } else if (kind === 'retry_new_attempt') {
      const prior = record(event.payload.payload).retry_of
      const ordinal = (event.turnId && turns.get(event.turnId)) || (typeof prior === 'string' && attempts.get(prior))
      if (ordinal) attempts.set(event.attemptId, ordinal)
    }
  }
  return attemptId ? attempts.get(attemptId) : undefined
}

function resyncSnapshot(error: unknown): ThreadSnapshot | null {
  const body = record(record(error).body)
  if (body.error !== 'resync_required' || !('snapshot' in body)) return null
  try {
    return parseThreadSnapshot(body.snapshot)
  } catch (error) {
      if(error instanceof CapacityError)throw error
    return null
  }
}

function requiresResync(error: unknown): boolean {
  if (record(record(error).body).error === 'resync_required') return true
  if (resyncSnapshot(error)) return true
  return error instanceof Error && (
    error.message.includes('contiguous') || error.message.includes('does not match')
  )
}

async function readSnapshotEvents(
  client: CapstoneThreadClient,
  snapshot: Pick<ThreadSnapshot, 'threadId' | 'baseEventSeq' | 'lastEventSeq'>,
  intern: (event: EventEnvelope) => EventEnvelope = (event) => event,
  signal?: AbortSignal,
): Promise<EventEnvelope[]> {
  const events: EventEnvelope[] = []
  let cursor = snapshot.baseEventSeq
  while (cursor < snapshot.lastEventSeq) {
    const page = await client.readAfter(snapshot.threadId, cursor, signal)
    if (page.threadId !== snapshot.threadId) throw new Error('event page thread does not match snapshot')
    for (const event of page.events) {
      // `readAfter` may observe events appended after the snapshot was
      // captured. They are outside this restore target and belong to the
      // subsequent catch-up pass; do not turn that normal race into offline.
      if (event.eventSeq > snapshot.lastEventSeq) break
      if (event.eventSeq !== cursor + 1) throw new Error('event history is not contiguous')
      events.push(intern(event))
      cursor = event.eventSeq
    }
    if (page.nextEventSeq < cursor) {
      throw new Error('event history cursor does not match snapshot')
    }
    if (cursor < snapshot.lastEventSeq && page.nextEventSeq > snapshot.lastEventSeq) {
      throw new Error('event history is incomplete')
    }
    if (cursor < snapshot.lastEventSeq) cursor = page.nextEventSeq
    if (!page.hasMore && cursor < snapshot.lastEventSeq) throw new Error('event history is incomplete')
    if (page.events.length === 0 && cursor < snapshot.lastEventSeq) throw new Error('event history made no progress')
  }
  return events
}

/** A checked-fixture transport for the first Web/TUI projection prototype. */
export function createFixtureTransport(fixture: ThreadFixtureDocument): ThreadTransport {
  const receipts = new Map<string, Record<string, unknown>>()
  const snapshot = structuredClone(record(fixture.snapshot))
  const run = record(snapshot.run)
  const eventDocument = record(fixture.events)
  const eventLog = Array.isArray(eventDocument.events) ? [...eventDocument.events] : []
  let nextEventSeq = typeof eventDocument.next_event_seq === 'number'
    ? eventDocument.next_event_seq
    : eventLog.reduce((maximum, event) => Math.max(maximum, record(event).event_seq as number || 0), 0)

  function readEventDocument(afterEventSeq: number): Record<string, unknown> {
    return {
      ...eventDocument,
      after_event_seq: afterEventSeq,
      next_event_seq: nextEventSeq,
      has_more: false,
      events: eventLog.filter((event) => {
        const seq = record(event).event_seq
        return typeof seq === 'number' && seq > afterEventSeq
      }),
    }
  }

  function appendMessageProjection(command: ThreadCommand): number | undefined {
    if (command.kind === 'switch_runtime') {
      const previous = snapshot.runtime_mode || 'capstone'
      snapshot.runtime_mode = command.payload.runtime_mode
      nextEventSeq += 1
      snapshot.last_event_seq = nextEventSeq
      eventLog.push({ event_id: `evt_fixture_${nextEventSeq}`, event_seq: nextEventSeq,
        event_type: 'runtime_mode_changed', event_version: 1, thread_id: command.thread_id,
        run_id: run.run_id, occurred_at: new Date().toISOString(), visibility: 'public',
        payload: { command_id: command.command_id, runtime_mode: snapshot.runtime_mode, previous_runtime_mode: previous } })
      return nextEventSeq
    }
    if (!['send_auto', 'send_ordinary', 'send_professional'].includes(command.kind)) return undefined
    const text = typeof command.payload.text === 'string' ? command.payload.text : ''
    if (!text) return undefined
    const token = `${command.command_id}_${nextEventSeq + 1}`
    const attemptId = `attempt_fixture_${token}`
    const turnId = `turn_fixture_${token}`
    const context = record(snapshot.active_model_context)
    const base = {
      thread_id: command.thread_id,
      run_id: command.run_id || run.run_id,
      turn_id: turnId,
      attempt_id: attemptId,
      model_context_id: context.id,
      selection_revision: context.selection_revision,
      occurred_at: new Date().toISOString(),
      visibility: 'public',
      event_version: 1,
    }
    const append = (event_type: string, payload: Record<string, unknown>) => {
      nextEventSeq += 1
      eventLog.push({
        ...base, event_id: `evt_fixture_${nextEventSeq}`, event_seq: nextEventSeq,
        event_type, payload,
      })
    }
    append('command_accepted', {
      command_id: command.command_id, kind: command.kind, payload: command.payload,
      runtime_mode: snapshot.runtime_mode || 'capstone',
    })
    append('attempt_started', { attempt_id: attemptId })
    append('assistant_text_delta', { text: `Fixture 已接收${command.kind === 'send_professional' ? '专业请求' : '自动指令'}：${text}` })
    append('attempt_completed', { attempt_id: attemptId })
    return nextEventSeq - 3
  }

  return {
    connectionState: fixtureConnection(fixture),
    getSnapshot: async () => snapshot,
    getCatalog: async () => fixture.catalog ?? { schema: 'capstone-thread-catalog/1', models: [], profiles: [] },
    readEvents: async (_threadId, afterEventSeq) => readEventDocument(afterEventSeq),
    sendCommand: async (command) => {
      const existing = receipts.get(command.idempotency_key)
      if (existing) return existing
      const acceptedEventSeq = appendMessageProjection(command)
      const receipt = {
        schema: 'capstone-command-receipt/1',
        command_id: command.command_id,
        idempotency_key: command.idempotency_key,
        thread_id: command.thread_id,
        ...(typeof run.run_id === 'string' ? { run_id: run.run_id } : {}),
        status: 'accepted',
        ...(acceptedEventSeq !== undefined ? { accepted_event_seq: acceptedEventSeq } : {}),
      }
      receipts.set(command.idempotency_key, receipt)
      return receipt
    },
  }
}

export class ThreadProjectionStore {
  private current: ThreadProjectionState = {
    connection: 'offline', snapshot: null, eventSeq: 0, resyncRequired: false,
    pendingCommands: [], viewedGridPageId: null, catalog: null,
    networkView: null, gridPages: [],
    hasOlderHistory: false, historyLoading: false,
    historyAtLatest: true,
  }

  private loadedThreadId: string | null = null
  private readonly previews=new Map<string,ThinkingPreview>()
  get thinkingPreviews():readonly ThinkingPreview[]{return [...this.previews.values()]}

  private receivePreview(preview:ThinkingPreview):void {
    const ledger=this.ledger
    if(!ledger||preview.thread_id!==ledger.threadId||preview.attempt_id!==ledger.currentAttempt?.attemptId)return
    try{preview=parseThinkingPreview(preview,ledger.threadId)}catch{return}
    // Search retained canonical history as well as the current event window.
    if(this.conversationEvents.some(event=>event.attemptId===preview.attempt_id&&(
      ['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType)||
      (Array.isArray(event.payload.preview_batch_ids)&&event.payload.preview_batch_ids.includes(preview.batch_id)))))return
    const key=preview.attempt_id+':'+preview.batch_id
    if(this.previews.has(key))return
    this.previews.set(key,preview)
    while(this.previews.size>256||[...this.previews.values()].reduce((n,item)=>n+item.text.length,0)>262144)this.previews.delete(this.previews.keys().next().value!)
    this.notify()
  }
  private olderHistoryCursor: number | null = null
  private networkContextEvents: EventEnvelope[] = []
  private readonly eventSizes = new Map<number, number>()
  private loadGeneration = 0
  private dispatching?: { generation: number; key: string; result: Promise<CommandReceipt> }
  private refreshingWorkSnapshot: number | null = null
  private readonly eventLog: EventEnvelope[] = []
  private readonly conversationArchive = new Map<number,EventEnvelope>()
  // Diagnostic replay is recoverable from the ledger and has its own byte
  // window. It must not turn the message archive into a second unbounded log.
  private readonly conversationDiagnostics = new Map<number,EventEnvelope>()
  private readonly conversationDiagnosticSizes = new Map<number,number>()
  private conversationDiagnosticBytes = 0
  private conversationHistoryComplete = false
  private readingConversation?: AbortController
  private readingAttempt?: { id: string; controller: AbortController }
  private selectedAttempt?: { id: string; events: EventEnvelope[] }
  private projectedHistory = false
  private conversationIntentsDirty = false
  // This cursor follows archived messages, not the independently evicted raw event window.
  private conversationBefore?: number
  private readonly resultDelivery = new ResultProjectionDelivery()
  private readonly networkDiagrams = new Map<string, NetworkDiagram>()
  private readonly sharedDiagrams = new Map<string, NetworkDiagram>()
  private readonly networkViews = new Map<string, DiagramNetworkView>()
  private readonly taskViews = new Map<string, ThreadNetworkTask>()
  private readonly contextPages = new Map<string, ThreadGridPage>()
  private readonly diagramAttempts = new Map<string, string | undefined>()
  private readonly listeners = new Set<(reason?: 'history') => void>()

  constructor(private readonly client: CapstoneThreadClient, private readonly storageKey?: string,
    private readonly options: { protocolVersion?: '1' | '2'; progressive?: boolean; onDemandHistory?: boolean } = {}) {}

  private get ledger() { return this.current.workSnapshot ?? this.current.snapshot }

  dispose(): void {
    this.loadGeneration += 1
    this.readingConversation?.abort()
    this.readingAttempt?.controller.abort()
    this.previews.clear()
    this.listeners.clear()
  }

  get state(): ThreadProjectionState {
    return this.current
  }

  get publicEvents(): readonly EventEnvelope[] {
    this.refreshIntents()
    return this.eventLog.filter((event) => event.visibility === 'public').map(event=>this.withIntent(event))
  }
  private withIntent(event: EventEnvelope): EventEnvelope {
    const intent=this.responseIntents.intent(event.eventId)
    return intent&&event.payload.response_intent===undefined?{...event,payload:{...event.payload,response_intent:intent}}:event
  }
  private refreshIntents(): void {
    if (!this.conversationIntentsDirty) return
    this.conversationIntentsDirty = false
    const events=[...this.conversationArchive.values(),...this.conversationDiagnostics.values(),...this.eventLog]
      .filter(event=>event.eventType==='runtime_action'||event.eventType==='assistant_process_delta')
      .sort((a,b)=>a.eventSeq-b.eventSeq)
    this.responseIntents.observe(events)
  }
  private readonly responseIntents=new ResponseIntentProjection()

  /** Message bodies outlive the bounded tool/token event window. */
  get conversationEvents(): readonly EventEnvelope[] {
    this.refreshIntents()
    const window = this.publicEvents.filter(event =>
      !['runtime_action','runtime_event','assistant_thinking_delta'].includes(event.eventType)
      || this.conversationDiagnostics.has(event.eventSeq))
    const archived = [...this.conversationArchive.values(),...this.conversationDiagnostics.values()]
    return mergeHistoryEvents(archived.map(event=>this.withIntent(event)),window)
  }
  get conversationHistoryReady(): boolean {
    return !this.client.supportsHistory||this.conversationHistoryComplete
  }
  get usesProjectedHistory(): boolean { return this.projectedHistory }
  get readsConversationOnDemand(): boolean { return this.options.onDemandHistory === true }
  get conversationAttemptEvents(): readonly EventEnvelope[] { return this.selectedAttempt?.events ?? EMPTY_ATTEMPT_EVENTS }

  async loadConversationAttemptDetails(attemptId: string): Promise<void> {
    const ledger = this.ledger
    if (!ledger || !this.projectedHistory || !this.client.supportsAttemptRecords) return
    if (this.readingAttempt?.id === attemptId) return
    this.readingAttempt?.controller.abort()
    if (this.selectedAttempt?.id === attemptId) return
    const controller = new AbortController()
    this.readingAttempt = { id: attemptId, controller }
    try {
      const page = await this.client.attemptRecords(ledger.threadId, attemptId, 0, controller.signal)
      if (controller.signal.aborted) return
      this.selectedAttempt = { id: attemptId, events: page.events.filter(event => event.visibility === 'public') }
      this.notify('history')
    } catch (cause) {
      if (!controller.signal.aborted) throw cause
    } finally {
      if (this.readingAttempt?.controller === controller) this.readingAttempt = undefined
    }
  }

  private retainConversation(events:readonly EventEnvelope[], projected = false):void {
    for(const event of events){
      if(readerUpdate(event)){
        // Public paragraphs survive eviction of large process records.
        this.conversationArchive.set(event.eventSeq,event)
      }else if(event.visibility==='public'&&['runtime_action','runtime_event','assistant_thinking_delta'].includes(event.eventType)){
        if(!this.conversationDiagnostics.has(event.eventSeq)){
          const bytes=new TextEncoder().encode(JSON.stringify(event)).byteLength
          this.conversationDiagnostics.set(event.eventSeq,event)
          this.conversationDiagnosticSizes.set(event.eventSeq,bytes)
          this.conversationDiagnosticBytes+=bytes
        }
      }else if(event.eventType==='assistant_process_delta'||(event.visibility==='public'&&(projected||[
        'command_accepted','attempt_started','attempt_completed','attempt_failed','answer_summary_recovered',
        'attempt_cancelled','attempt_interrupted','native_artifact_published','attempt_delivery_recovered',
        'attempt_native_terminal_observed','mission_review_requested',
        'turn_route_selected','turn_plan_created',
      ].includes(event.eventType))))this.conversationArchive.set(event.eventSeq,event)
    }
    const budget=applicationCapacity('event_buffer_bytes')
    if(this.conversationDiagnosticBytes>budget){
      // Keep execution receipts ahead of streamed thinking when replay exceeds the cache.
      const evictionOrder = [...this.conversationDiagnostics.values()].sort((a,b)=>
        Number(b.eventType==='assistant_thinking_delta')-Number(a.eventType==='assistant_thinking_delta')
        || a.eventSeq-b.eventSeq)
      for(const {eventSeq:seq} of evictionOrder){
        this.conversationDiagnosticBytes-=this.conversationDiagnosticSizes.get(seq)??0
        this.conversationDiagnostics.delete(seq)
        this.conversationDiagnosticSizes.delete(seq)
        if(this.conversationDiagnosticBytes<=budget)break
      }
    }
    this.conversationIntentsDirty = true
  }

  async loadOlderConversation(): Promise<void> {
    const ledger = this.ledger
    const cursor = this.conversationBefore
    if (!ledger || cursor === undefined || this.conversationHistoryReady || this.current.historyLoading) return
    const generation = this.loadGeneration
    const read = new AbortController()
    this.readingConversation = read
    this.current = { ...this.current, historyLoading: true }
    this.notify()
    try {
      let before = cursor
      // Keep file references and notices without stopping the reader on a
      // page that has no message. The raw view can also contain execution-only pages.
      for (let step = 0; step < applicationCapacity('artifact_initial_pages'); step++) {
        const page = await this.client.conversationHistory(ledger.threadId, before, read.signal)
        if (read.signal.aborted || generation !== this.loadGeneration) return
        this.retainConversation(page.events, page.conversation)
        this.projectedHistory ||= Boolean(page.conversation)
        before = this.conversationBefore = page.nextBeforeEventSeq
        this.conversationHistoryComplete = !page.hasMore
        this.current = { ...this.current, hasOlderHistory: page.hasMore }
        if (!page.hasMore || countConversationMessages(page.events)) break
      }
    } finally {
      if (!read.signal.aborted && generation === this.loadGeneration) {
        this.readingConversation = undefined
        this.current = { ...this.current, historyLoading: false }
        this.notify('history')
      }
    }
  }

  async restoreConversationHistory(signal?:AbortSignal):Promise<void> {
    const ledger=this.ledger,generation=this.loadGeneration
    if(!ledger||!this.client.supportsHistory||this.conversationHistoryComplete)return
    let cursor=this.conversationBefore ?? ledger.lastEventSeq+1
    let pages=1
    const active = () => !signal?.aborted && generation === this.loadGeneration
    // Start reading the next cursor before indexing this page. Keep at most
    // one request ahead and capture its rejection even if the reader leaves.
    const read = (before: number) => this.client.history(ledger.threadId,before,signal,this.options.progressive ? 'low' : undefined)
      .then(page => ({page}), error => ({error}))
    if (!active()) return
    let pending = read(cursor)
    let publishTimer: ReturnType<typeof setTimeout> | undefined
    let unpublished = false
    const publish = () => {
      publishTimer = undefined
      if (!unpublished || !active()) return
      unpublished = false
      this.notify('history')
    }
    try {
      while(active()){
        const result=await pending
        if(!active())return
        if('error' in result)throw result.error
        const {page}=result
        if(page.hasMore&&page.nextBeforeEventSeq>=cursor)throw new Error('历史消息游标未前进')
        if(page.hasMore)pending=read(page.nextBeforeEventSeq)
        // Keep the same bounded detail window as the eager reader.
        if (this.options.progressive && this.olderHistoryCursor === cursor &&
            !this.current.historyLoading && this.current.historyAtLatest &&
            pages < applicationCapacity('artifact_initial_pages') && shouldLoadInitialHistory(this.eventLog)) {
          this.prependHistory(page, true)
          if (this.current.snapshot) this.replayNetworkWindow(this.current.snapshot)
          this.trimProjectionCaches()
        } else {
          this.retainConversation(page.events)
        }
        pages++
        this.conversationHistoryComplete=!page.hasMore
        this.conversationBefore=cursor=page.nextBeforeEventSeq
        if(!this.options.progressive)this.notify()
        else {
          unpublished = true
          // Group nearby pages. Post visible history even if the next page
          // is slow. Detail-only pages can wait for the next visible update.
          if (publishTimer === undefined && countConversationMessages(page.events) > 0) {
            publishTimer = setTimeout(publish, 80)
          }
        }
        if(!page.hasMore)return
      }
    } finally {
      if (publishTimer !== undefined) clearTimeout(publishTimer)
      publish()
    }
  }

  async revealInstruction(attemptId: string, signal: AbortSignal): Promise<EventEnvelope | undefined> {
    const ledger = this.ledger
    const generation = this.loadGeneration
    if (!ledger || signal.aborted) return
    const matches = (event: EventEnvelope) => event.attemptId === attemptId && event.visibility === 'public' && acceptedInstruction(event)
    for (const event of this.conversationArchive.values()) if (matches(event)) return event
    if (!this.client.supportsAttemptRecords) {
      return this.eventLog.find(matches)
    }
    // A user can follow an attempt reference before its history page arrives.
    const page = await this.client.attemptRecords(ledger.threadId, attemptId, 0, signal, 1)
    if (signal.aborted || generation !== this.loadGeneration) return
    const admission = page.events.find(matches)
    if (!admission) return
    this.retainConversation([admission])
    this.notify()
    return admission
  }

  get networkTasks(): readonly ThreadNetworkTask[] {
    return [...this.taskViews.values()]
  }

  get modelWorkingPages(): readonly ThreadModelWorkingPage[] {
    const workspace = this.current.modelWorkspace
    if (!workspace) return []
    return workspace.models.map(model => ({ entryId: model.entryId, model,
      context: model.entryId === workspace.currentEntryId ? this.current.snapshot?.activeModelContext ?? null : null }))
  }

  get latestNetworkEvent(): EventEnvelope | undefined {
    const contextId = this.current.snapshot?.activeModelContext.id
    const hasDiagramSource = Boolean(contextId && this.diagramAttempts.has(contextId))
    const diagramAttempt = contextId ? this.diagramAttempts.get(contextId) : undefined
    if (hasDiagramSource && !diagramAttempt) return undefined
    return [...this.networkContextEvents, ...this.eventLog].filter((event) =>
      ['network_layer', 'network_layer_unavailable'].includes(event.eventType)
      && event.modelContextId === contextId && (!hasDiagramSource || event.attemptId === diagramAttempt))
      .sort((a, b) => b.eventSeq - a.eventSeq)[0]
  }

  private trimHistory(keepLatest: boolean): void {
    this.retainConversation(this.eventLog)
    let bytes = 0
    for (const event of this.eventLog) {
      if (!this.eventSizes.has(event.eventSeq)) this.eventSizes.set(event.eventSeq, new TextEncoder().encode(JSON.stringify(event)).byteLength)
      bytes += this.eventSizes.get(event.eventSeq)!
    }
    // The server retains the complete ledger. This is a recoverable display
    // window, so apply its eviction policy before checking retained capacity.
    let trimmed = false
    while (this.eventLog.length > 1 && (this.eventLog.length > applicationCapacity('event_buffer_count') || bytes > applicationCapacity('event_buffer_bytes'))) {
      // Diagnostic token deltas are retained by the server. They must not
      // evict the public instruction, tool actions or completed outcome.
      const diagnostic = this.eventLog.findIndex(event => event.visibility === 'diagnostic')
      const event = diagnostic >= 0 ? this.eventLog.splice(diagnostic, 1)[0]
        : keepLatest ? this.eventLog.shift()! : this.eventLog.pop()!
      bytes -= this.eventSizes.get(event.eventSeq) || 0
      this.eventSizes.delete(event.eventSeq)
      trimmed ||= event.visibility === 'public'
    }
    observeCapacity(this.eventLog.length,'event_buffer_count','history.retained')
    observeCapacity(bytes,'event_buffer_bytes','history.retained')
    if (trimmed) {
      if (keepLatest) this.olderHistoryCursor = this.eventLog[0]?.eventSeq ?? null
      this.current = { ...this.current, hasOlderHistory: keepLatest || this.current.hasOlderHistory, historyAtLatest: keepLatest }
    }
  }

  private trimProjectionCaches(): void {
    const snapshot = this.current.snapshot
    const protectedPages = new Set([snapshot?.activeGridPageId, this.current.viewedGridPageId])
    const pages = this.current.gridPages
    observeCapacity(pages.length,'ui_cache_items','projection.pages')
    if (pages.length > applicationCapacity('ui_cache_items')) {
      const retained = new Set(pages.filter((page) => protectedPages.has(page.pageId)).map((page) => page.pageId))
      for (const page of [...pages].reverse()) if (retained.size < applicationCapacity('ui_cache_items')) retained.add(page.pageId)
      this.current = { ...this.current, gridPages: pages.filter((page) => retained.has(page.pageId)) }
    }
    const protectedContexts = new Set(this.current.gridPages.map((page) => page.context.id))
    protectedContexts.add(snapshot?.activeModelContext.id || '')
    for (const cache of [this.networkDiagrams, this.networkViews, this.contextPages, this.diagramAttempts]) {
      observeCapacity(cache.size,'ui_cache_items','projection.cache')
      for (const key of cache.keys()) {
        if (cache.size <= applicationCapacity('ui_cache_items')) break
        if (!protectedContexts.has(key)) cache.delete(key)
      }
    }
    // Diagram objects already admitted to retained events remain attached to
    // those events. The interning index does not need to retain every old key.
    while (this.sharedDiagrams.size > applicationCapacity('ui_cache_items')) this.sharedDiagrams.delete(this.sharedDiagrams.keys().next().value!)
  }

  get canStreamEvents(): boolean {
    return this.client.supportsEventStream
  }

  subscribe(listener: (reason?: 'history') => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private notify(reason?: 'history'): void {
    if (reason !== 'history' && this.ledger) writePendingCommands(this.storageKey,
      this.current.pendingCommands.filter((entry) => !entry.receipt).map((entry) => entry.command))
    for (const listener of this.listeners) listener(reason)
  }

  /** Optional views must not hold the workspace entry or one another open. */
  startBindings(signal: AbortSignal): void {
    const ledger = this.ledger
    if (!this.options.progressive || !ledger || signal.aborted) return
    const generation = this.loadGeneration
    const current = () => !signal.aborted && generation === this.loadGeneration
    const timer = setTimeout(() => {
      if (!current()) return
      if (!this.current.catalog) {
        void this.client.catalog(ledger.threadId, signal).then(catalog => {
          if (!current()) return
          this.current = { ...this.current, catalog }
          this.notify()
        }).catch(rethrowDebugCapacity)
      }
      const snapshot = this.current.snapshot
      if (!snapshot) return
      // V2 restores the selected professional context in ThreadWorkAdapter.
      if (this.options.protocolVersion === '2') return
      void this.refreshModels(signal).catch(rethrowDebugCapacity)
      const contextId = snapshot.activeModelContext.id
      if (!this.client.supportsHistory || this.current.networkView) return
      void this.client.networkContextEvents(ledger.threadId, contextId, signal).then(seeds => {
        const active = this.current.snapshot
        if (!current() || active?.activeModelContext.id !== contextId || !seeds.length) return
        this.networkContextEvents = seeds
        this.replayNetworkWindow(active)
        this.trimProjectionCaches()
        this.notify()
      }).catch(rethrowDebugCapacity)
    }, 0)
    signal.addEventListener('abort', () => clearTimeout(timer), { once: true })
  }

  async load(threadId: string, signal?: AbortSignal, initialSnapshot?: unknown): Promise<void> {
    this.previews.clear()
    this.readingConversation?.abort()
    this.readingConversation = undefined
    this.readingAttempt?.controller.abort()
    this.readingAttempt = undefined
    const generation = ++this.loadGeneration
    const sameThread = this.loadedThreadId === threadId
    if(!sameThread){
      this.conversationArchive.clear();this.conversationDiagnostics.clear()
      this.conversationDiagnosticSizes.clear();this.conversationDiagnosticBytes=0
      this.conversationHistoryComplete=false;this.responseIntents.clear();this.conversationIntentsDirty=false
      this.projectedHistory = false
      this.selectedAttempt = undefined
    }
    const previousView = this.loadedThreadId === threadId ? this.current.viewedGridPageId : null
    this.current = {
      ...this.current,
      connection: 'connecting', snapshot: sameThread ? this.current.snapshot : null, workSnapshot: sameThread ? this.current.workSnapshot : null,
      eventSeq: sameThread ? this.current.eventSeq : 0, resyncRequired: false,
      pendingCommands: sameThread ? this.current.pendingCommands : readPendingCommands(this.storageKey, threadId).map((command) => ({ command })),
    }
    this.notify()
    try {
      const representation = initialSnapshot === undefined
        ? (this.options.protocolVersion === '2' ? await this.client.loadWork(threadId, signal) : await this.client.load(threadId, signal))
        : (this.options.protocolVersion === '2' && initialSnapshot && typeof initialSnapshot === 'object'
            && 'schema' in initialSnapshot && initialSnapshot.schema === 'capstone-thread-snapshot/2'
          ? parseWorkSnapshot(initialSnapshot) : parseThreadSnapshot(initialSnapshot))
      const workSnapshot = 'works' in representation ? representation : null
      const snapshot = workSnapshot ? workSnapshot.professionalSnapshot ?? null : representation as ThreadSnapshot
      const ledger = workSnapshot ?? snapshot!
      if (generation !== this.loadGeneration || signal?.aborted) return
      if (ledger.threadId !== threadId) throw new Error('会话快照身份不一致')
      this.resultDelivery.clear()
      let catalog: ThreadCatalog | null = null
      try {
        if (!this.options.progressive) catalog = await this.client.catalog(threadId, signal)
      } catch (error) {
      if(error instanceof CapacityError)throw error
        // A legacy API may not expose the optional catalog yet. The active
        // snapshot remains authoritative and the Thread stays usable.
      }
      const connection = this.client.connectionState
      // Start with the newest verified page. The workspace can display it while
      // earlier conversation pages are restored without moving the live cursor.
      let restoredDiagrams = new Map<string, NetworkDiagram>()
      let history: Awaited<ReturnType<CapstoneThreadClient['history']>> | null = null
      let restoredEvents: EventEnvelope[] | null = null
      if (this.client.supportsHistory) {
        try {
          const active = snapshot?.currentAttempt || workSnapshot?.works.some(work => work.status === 'running' || work.status === 'queued')
          history = this.options.onDemandHistory && !active
            ? await this.client.conversationHistory(threadId, ledger.lastEventSeq + 1, signal)
            : await this.client.history(threadId, ledger.lastEventSeq + 1, signal)
          if (generation !== this.loadGeneration) return
          restoredEvents = history.events.map((event) => this.internDiagramEvent(event, restoredDiagrams))
          let pages = 1
          while (!this.options.onDemandHistory && !this.options.progressive && history.hasMore && pages < applicationCapacity('artifact_initial_pages') && shouldLoadInitialHistory(restoredEvents)) {
            try {
              const page = await this.client.history(threadId, history.nextBeforeEventSeq, signal)
              if (generation !== this.loadGeneration) return
              const pageDiagrams = new Map(restoredDiagrams)
              const incoming = page.events.map((event) => this.internDiagramEvent(event, pageDiagrams))
              restoredEvents = mergeHistoryEvents(restoredEvents, incoming)
              restoredDiagrams = pageDiagrams
              history = page
              pages += 1
            } catch (error) {
      if(error instanceof CapacityError)throw error
              break
            }
          }
        }
        catch (cause) {
          if (!(cause && typeof cause === 'object' && 'status' in cause && cause.status === 404)) throw cause
        }
      }
      restoredEvents = restoredEvents ?? await readSnapshotEvents(this.client, ledger, (event) => this.internDiagramEvent(event, restoredDiagrams), signal)
      let networkSeeds: EventEnvelope[] = []
      if (history && snapshot && !this.options.progressive) {
        try { networkSeeds = await this.client.networkContextEvents(threadId, snapshot.activeModelContext.id) }
        catch (error) {
      if(error instanceof CapacityError)throw error /* A missing network projection cannot substitute a different Context. */ }
      }
      // StrictMode and reconnects can overlap loads. A superseded response
      // must not replace the live cursor or erase events already received.
      if (generation !== this.loadGeneration || signal?.aborted) return
      this.conversationBefore = history?.nextBeforeEventSeq
      this.conversationHistoryComplete = !history?.hasMore
      this.projectedHistory ||= Boolean(history?.conversation)
      this.olderHistoryCursor = history?.hasMore ? history.nextBeforeEventSeq : null
      this.networkContextEvents = networkSeeds
      this.sharedDiagrams.clear()
      for (const [key, diagram] of restoredDiagrams) this.sharedDiagrams.set(key, diagram)
      this.current = {
        ...this.current,
        connection,
        snapshot, workSnapshot,
        eventSeq: ledger.lastEventSeq,
        resyncRequired: connection === 'resync_required',
        viewedGridPageId: previousView ?? snapshot?.activeGridPageId ?? null,
        catalog,
        hasOlderHistory: Boolean(history?.hasMore), historyLoading: false,
        historyAtLatest: true,
      }
      this.eventLog.length = 0
      this.eventSizes.clear()
      this.eventLog.push(...restoredEvents)
      if (history?.conversation) this.retainConversation(restoredEvents, true)
      this.trimHistory(true)
      this.networkDiagrams.clear()
      this.networkViews.clear()
      this.taskViews.clear()
      this.contextPages.clear()
      this.diagramAttempts.clear()
      this.current = { ...this.current, networkView: null, gridPages: [] }
      // Discover the latest Context for each model page before replaying
      // topology. A reopened Context must never inherit an older diagram.
      if (snapshot) for (const event of restoredEvents) this.applyGridPageHistory(event, snapshot)
      if (snapshot) this.rememberGridPage(snapshot.activeGridPageId, snapshot.activeModelContext)
      const networkEvents = [...new Map([...networkSeeds, ...restoredEvents].map((event) => [event.eventSeq, event])).values()].sort((a, b) => a.eventSeq - b.eventSeq)
      if (snapshot) for (const event of networkEvents) this.applyNetworkProjection(event, snapshot, this.admittedNetworkRefs(networkEvents, event))
      this.trimProjectionCaches()
      this.notify()
      this.loadedThreadId = threadId
      if (this.options.protocolVersion !== '2' && !this.options.progressive) await this.refreshModels()
    } catch (error) {
      rethrowDebugCapacity(error)
      if (generation !== this.loadGeneration) return
      const snapshot = resyncSnapshot(error)
      this.current = {
        ...this.current,
        connection: snapshot ? 'resync_required' : 'offline',
        resyncRequired: Boolean(snapshot),
        ...(snapshot ? { snapshot, eventSeq: snapshot.lastEventSeq } : {}),
      }
      this.notify()
      throw error
    }
  }

  async catchUp(waitForSnapshot = true,signal?:AbortSignal): Promise<EventPage> {
    const generation = this.loadGeneration
    if (this.current.resyncRequired || this.current.connection === 'resync_required') {
      throw new Error('thread is resync_required')
    }
    const snapshot = this.ledger
    if (!snapshot) throw new Error('thread snapshot is not loaded')
    try {
      const page = await this.client.readAfter(snapshot.threadId, this.current.eventSeq,signal)
      if (generation !== this.loadGeneration) return page
      if (page.threadId !== snapshot.threadId) throw new Error('event page thread does not match snapshot')
      this.applyPage(page)
      if(!this.current.resyncRequired)this.current={...this.current,connection:'live'}
      this.notify()
      if (this.options.protocolVersion === '2' && page.events.some(event => WORK_REFRESH_EVENTS.has(event.eventType))) {
        if(waitForSnapshot)await this.refreshWorkSnapshot()
        else this.refreshWorkInBackground()
      }
      return page
    } catch (error) {
      rethrowDebugCapacity(error)
      if (generation !== this.loadGeneration) throw error
      const snapshot = resyncSnapshot(error)
      this.current = {
        ...this.current,
        connection: requiresResync(error) ? 'resync_required' : 'reconnecting',
        resyncRequired: requiresResync(error),
        ...(snapshot ? { snapshot, eventSeq: snapshot.lastEventSeq } : {}),
      }
      this.notify()
      throw error
    }
  }

  async catchUpThrough(eventSeq: number,signal?:AbortSignal): Promise<void> {
    const generation = this.loadGeneration
    let more = true
    while (more || this.current.eventSeq < eventSeq) {
      const previous = this.current.eventSeq
      const page = await this.catchUp(true,signal)
      if (generation !== this.loadGeneration) throw new Error('thread projection changed during synchronization')
      more = page.hasMore
      if (this.current.eventSeq === previous && (more || this.current.eventSeq < eventSeq)) {
        throw new Error('accepted command events are not yet available; reconnect before retrying')
      }
    }
  }

  async refreshModels(signal?: AbortSignal): Promise<void> {
    const snapshot = this.current.snapshot
    const generation = this.loadGeneration
    if (!snapshot) return
    let workspace = await this.client.models(snapshot.threadId, signal)
    if (generation !== this.loadGeneration || signal?.aborted) return
    if (workspace === null) { this.current = { ...this.current, modelWorkspace: null }; return }
    if (workspace.eventSeq > this.current.eventSeq) await this.catchUpThrough(workspace.eventSeq)
    if (workspace.eventSeq < this.current.eventSeq) workspace = await this.client.models(snapshot.threadId, signal)
    if (generation !== this.loadGeneration || signal?.aborted || !workspace) return
    if (workspace.eventSeq > this.current.eventSeq) await this.catchUpThrough(workspace.eventSeq)
    const active = this.current.snapshot?.activeModelContext
    const entry = workspace.models.find((item) => item.entryId === workspace.currentEntryId)
    if (workspace.runId !== this.current.snapshot?.run.runId || !entry || entry.modelId !== active?.modelId || entry.modelRevision !== active?.modelRevision || entry.implementationFamily !== active?.implementationFamily) {
      this.current = { ...this.current, modelWorkspace: null }
      throw new Error('当前模型尚未同步，请重新连接。')
    }
    this.current = { ...this.current, modelWorkspace: workspace }
    if (!this.current.networkView && active) {
      try { await this.restoreHistoricalNetwork(active.id) } catch (error) {
      if(error instanceof CapacityError)throw error /* Keep an explicit unavailable view; never substitute another Context. */ }
      if (generation !== this.loadGeneration) return
    }
    this.notify()
  }

  /** Event-driven authority refresh, also used after the first v2 write to a v1 Thread. */
  private refreshWorkInBackground():void {
    const generation=this.loadGeneration
    void this.refreshWorkSnapshot().catch(error=>{
      if(generation!==this.loadGeneration)return
      const resync=requiresResync(error),fatal=error instanceof CapacityError||isThreadVersionError(error)
      this.current={...this.current,...(resync?{connection:'resync_required' as const,resyncRequired:true}:fatal?{connection:'offline' as const}:{}),
        synchronizationError:fatal||resync?'会话状态校验失败，请刷新会话后重试。':'会话状态同步异常。请刷新会话状态。'}
      this.notify()
    })
  }

  async refreshWorkSnapshot(): Promise<void> {
    if (this.options.protocolVersion !== '2' || !this.ledger || this.refreshingWorkSnapshot === this.loadGeneration) return
    const generation = this.loadGeneration
    const threadId = this.ledger.threadId
    this.refreshingWorkSnapshot = generation
    const deadline=AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms'))
    try {
      for (let read = 0; read < 3; read++) {
        const representation = await this.client.loadWork(threadId,deadline)
        if (generation !== this.loadGeneration || !('works' in representation)) return
        if (representation.lastEventSeq > this.current.eventSeq) await this.catchUpThrough(representation.lastEventSeq,deadline)
        if (generation !== this.loadGeneration) return
        if (representation.lastEventSeq !== this.current.eventSeq) continue
        this.current = { ...this.current, synchronizationError:undefined,workSnapshot: representation,
          snapshot: representation.professionalSnapshot ?? null }
        this.notify()
        return
      }
      // A moving cursor cannot authorize an action from an older availability projection.
      this.current = { ...this.current, connection: 'reconnecting' }; this.notify()
      throw new Error('任务状态正在更新，请重新连接后核对。')
    } finally { if (this.refreshingWorkSnapshot === generation) this.refreshingWorkSnapshot = null }
  }

  async restoreHistoricalNetwork(contextId: string, attemptId?: string): Promise<string> {
    const snapshot = this.current.snapshot
    const generation = this.loadGeneration
    if (!snapshot) throw new Error('会话尚未加载')
    const history = await this.client.historicalNetwork(snapshot.threadId, contextId, attemptId)
    if (generation !== this.loadGeneration) throw new Error('会话已改变')
    const pageId = contextId === this.current.snapshot?.activeModelContext.id ? this.current.snapshot.activeGridPageId : `page_${contextId}`
    this.rememberGridPage(pageId, history.context)
    for (const event of history.events) this.applyNetworkProjection(event, this.current.snapshot!, this.admittedNetworkRefs(history.events, event))
    if (attemptId && !this.taskViews.has(attemptId)) {
      const view = this.networkViews.get(contextId)
      let baseline:EventEnvelope|undefined
      for(const event of history.events){
        if(event.visibility==='public'&&event.eventType==='network_diagram'&&!event.attemptId&&event.modelContextId===contextId&&
          record(record(event.payload).diagram).ref===view?.diagram.ref&&(!baseline||event.eventSeq>baseline.eventSeq))baseline=event
      }
      if(view&&baseline)this.taskViews.set(attemptId,{attemptId,eventSeq:baseline.eventSeq,pageId,context:history.context,view,presentationSource:'historical_baseline'})
    }
    this.trimProjectionCaches()
    this.notify()
    return pageId
  }

  async consumeEvents(signal?: AbortSignal): Promise<void> {
    this.previews.clear();this.notify()
    let receiving=true
    const generation = this.loadGeneration
    if (this.current.resyncRequired || this.current.connection === 'resync_required') {
      throw new Error('thread is resync_required')
    }
    const snapshot = this.ledger
    if (!snapshot) throw new Error('thread snapshot is not loaded')
    try {
      for await (const event of this.client.events(snapshot.threadId, this.current.eventSeq, signal,preview=>{
        if(receiving&&generation===this.loadGeneration&&!signal?.aborted)this.receivePreview(preview)
      })) {
        if (generation !== this.loadGeneration) return
        const previousSeq = this.current.eventSeq
        this.applyEvent(event)
        if (this.options.protocolVersion === '2' && event.eventSeq > previousSeq && WORK_REFRESH_EVENTS.has(event.eventType)) this.refreshWorkInBackground()
        if (this.options.protocolVersion !== '2' && ['model_workspace_changed', 'model_context_activated', 'model_context_reopened', 'model_context_reverted', 'attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted'].includes(event.eventType)) await this.refreshModels()
      }
      if (signal && !signal.aborted && generation === this.loadGeneration) throw new Error('实时连接已关闭，正在恢复。')
    } catch (error) {
      rethrowDebugCapacity(error)
      if (generation !== this.loadGeneration) return
      if (error instanceof DOMException && error.name === 'AbortError') throw error
      const snapshot = resyncSnapshot(error)
      this.current = {
        ...this.current,
        connection: requiresResync(error) ? 'resync_required' : 'reconnecting',
        resyncRequired: requiresResync(error),
        ...(snapshot ? {
          snapshot, eventSeq: snapshot.lastEventSeq,
          viewedGridPageId: snapshot.activeGridPageId,
        } : {}),
      }
      if (snapshot) this.eventLog.length = 0
      this.notify()
      throw error
    } finally {
      receiving=false
      if(generation===this.loadGeneration){this.previews.clear();this.notify()}
    }
  }

  private prependHistory(page: Awaited<ReturnType<CapstoneThreadClient['history']>>, keepLatest: boolean): void {
    const diagrams = new Map(this.sharedDiagrams)
    const incoming = page.events.map(event => this.internDiagramEvent(event, diagrams))
    const merged = mergeHistoryEvents(this.eventLog, incoming)
    this.sharedDiagrams.clear()
    for (const [key, diagram] of diagrams) this.sharedDiagrams.set(key, diagram)
    this.eventLog.length = 0
    this.eventLog.push(...merged)
    this.olderHistoryCursor = page.hasMore ? page.nextBeforeEventSeq : null
    this.current = { ...this.current, hasOlderHistory: page.hasMore }
    this.trimHistory(keepLatest)
  }

  private replayNetworkWindow(snapshot: ThreadSnapshot): void {
    for (const event of this.eventLog) this.applyGridPageHistory(event, snapshot)
    const events = mergeHistoryEvents(this.networkContextEvents, this.eventLog)
    for (const event of events) this.applyNetworkProjection(event, snapshot, this.admittedNetworkRefs(events, event))
  }

  async loadOlderHistory(): Promise<void> {
    const snapshot = this.ledger
    const cursor = this.olderHistoryCursor
    const generation = this.loadGeneration
    if (!snapshot || cursor === null || this.current.historyLoading) return
    this.current = { ...this.current, historyLoading: true }; this.notify()
    try {
      const page = await this.client.history(snapshot.threadId, cursor)
      if (generation !== this.loadGeneration) return
      this.prependHistory(page, false)
      if (this.current.snapshot) {
      const liveSnapshot = this.current.snapshot!
      try {
        const seeds = await this.client.networkContextEvents(liveSnapshot.threadId, liveSnapshot.activeModelContext.id)
        if (generation !== this.loadGeneration) return
        if (this.current.snapshot?.activeModelContext.id === liveSnapshot.activeModelContext.id) this.networkContextEvents = seeds
      } catch (error) {
      if(error instanceof CapacityError)throw error /* Preserve the verified view if its projection read is unavailable. */ }
      this.replayNetworkWindow(this.current.snapshot!)
      }
      this.trimProjectionCaches()
    } finally {
      if (generation === this.loadGeneration) { this.current = { ...this.current, historyLoading: false }; this.notify() }
    }
  }

  viewGridPage(pageId: string): void {
    if (!pageId) throw new Error('grid page id is required')
    this.current = { ...this.current, viewedGridPageId: pageId }
    this.notify()
  }

  private admittedNetworkRefs(events: readonly EventEnvelope[], layer: EventEnvelope): string[] {
    return events.filter((event) => event.eventType === 'attempt_completed' && event.attemptId === layer.attemptId
      && event.modelContextId === layer.modelContextId).flatMap((event) => {
      const refs = event.payload.result_refs
      return Array.isArray(refs) ? refs.filter((ref): ref is string => typeof ref === 'string') : []
    })
  }

  returnLiveGridPage(): void {
    const snapshot = this.current.snapshot
    if (!snapshot) throw new Error('thread snapshot is not loaded')
    this.current = { ...this.current, viewedGridPageId: snapshot.activeGridPageId }
    this.notify()
  }

  async dispatch(command: AnyThreadCommand): Promise<CommandReceipt> {
    const generation = this.loadGeneration
    const snapshot = this.ledger
    if (!snapshot) throw new Error('thread snapshot is not loaded')
    if (this.current.resyncRequired || this.current.connection !== 'live') {
      throw new Error(`thread is ${this.current.connection}`)
    }
    if (command.thread_id !== snapshot.threadId) throw new Error('command thread does not match snapshot')
    const existing = this.current.pendingCommands.find((entry) => entry.command.idempotency_key === command.idempotency_key)
    if (!existing && this.current.pendingCommands.some((entry) => !entry.receipt)) {
      throw new Error('previous command receipt is unresolved; 请重新连接核对发送结果。')
    }
    if (existing) {
      const sameCommand = existing.command.command_id === command.command_id
        && existing.command.thread_id === command.thread_id
        && existing.command.run_id === command.run_id
        && existing.command.kind === command.kind
        && existing.command.schema === command.schema
        && (existing.command.schema === 'capstone-command/1' && command.schema === 'capstone-command/1'
          ? existing.command.expected_event_seq === command.expected_event_seq
          : existing.command.schema === 'capstone-command/2' && command.schema === 'capstone-command/2' && JSON.stringify(existing.command.target) === JSON.stringify(command.target))
        && JSON.stringify(existing.command.payload) === JSON.stringify(command.payload)
      if (!sameCommand) throw new Error('idempotency key is already bound to another command')
      if (existing.receipt) return existing.receipt
      if (this.dispatching?.generation === generation && this.dispatching.key === command.idempotency_key) {
        return this.dispatching.result
      }
    }
    if (!existing) {
      assertCapacity(this.current.pendingCommands.length+1,'receipt_count','command.pending')
      this.current = {
        ...this.current,
        pendingCommands: [...this.current.pendingCommands, { command }],
      }
    }
    // Register before notifying subscribers. A synchronous retry must join this send.
    let start!: () => void
    const result = new Promise<CommandReceipt>((resolve, reject) => {
      start = () => {
        try {
          if (!existing) this.notify()
          resolve(this.sendAndReconcile(command, generation))
        } catch (error) { reject(error) }
      }
    })
    this.dispatching = { generation, key: command.idempotency_key, result }
    start()
    try { return await result }
    finally { if (this.dispatching?.result === result) this.dispatching = undefined }
  }

  private async sendAndReconcile(command: AnyThreadCommand, generation: number): Promise<CommandReceipt> {
    try {
      const receipt = await this.client.send(command)
      if (receipt.threadId !== command.thread_id) throw new Error('receipt thread does not match snapshot')
      if (receipt.commandId !== command.command_id) throw new Error('receipt command does not match command')
      if (receipt.idempotencyKey !== command.idempotency_key) throw new Error('receipt idempotency key does not match command')
      if (receipt.status !== 'rejected' && command.run_id && receipt.runId && receipt.runId !== command.run_id) {
        throw new Error('receipt run does not match command')
      }
      if (generation !== this.loadGeneration || receipt.status === 'pending') return receipt
      this.current = {
        ...this.current,
        pendingCommands: this.current.pendingCommands.map((entry) => (
          entry.command.idempotency_key === command.idempotency_key ? { ...entry, receipt } : entry
        )),
      }
      this.notify()
      // The receipt is authoritative even if reading its events fails. Keep
      // reconnect state, but do not tell the Composer that an accepted send failed.
      if (!this.canStreamEvents) {
        try { await this.catchUp() } catch (error) {
      if(error instanceof CapacityError)throw error /* catchUp records the recovery state */ }
      }
      return receipt
    } catch (error) {
      rethrowDebugCapacity(error)
      if (generation !== this.loadGeneration) throw error
      if (error instanceof ThreadTransportError && [400, 401, 403, 422].includes(error.status)) {
        this.current = { ...this.current, pendingCommands: this.current.pendingCommands.filter(entry => entry.command.idempotency_key !== command.idempotency_key) }
        this.notify()
        throw error
      }
      this.current = { ...this.current, connection: 'reconnecting' }
      this.notify()
      throw error
    }
  }

  private applyPage(page: EventPage): void {
    for (const event of page.events) this.applyEvent(event)
  }

  private applyEvent(event: EventEnvelope): void {
    const snapshot = this.current.snapshot
    const ledger = this.ledger
    // Catch-up and SSE can deliver the same admitted event. Keep one copy
    // without moving the cursor backwards or hiding a conflicting event.
    if (ledger && event.threadId === ledger.threadId && event.eventSeq <= this.current.eventSeq) {
      const previous = this.eventLog.find((item) => item.eventSeq === event.eventSeq)
      if (previous?.eventId === event.eventId && JSON.stringify(previous) === JSON.stringify(event)) return
      throw new Error('duplicate event does not match admitted history')
    }
    if (!ledger || event.threadId !== ledger.threadId || event.eventSeq !== this.current.eventSeq + 1) {
      throw new Error('event stream is not contiguous')
    }
    event = this.internDiagramEvent(event)
    for(const [key,preview] of this.previews)if(preview.attempt_id===event.attemptId&&(
      ['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType)||
      (Array.isArray(event.payload.preview_batch_ids)&&event.payload.preview_batch_ids.includes(preview.batch_id))))this.previews.delete(key)
    const workSnapshot = this.current.workSnapshot
    // The host explicitly clears the active calculation context when a native
    // conversation closes its last model. Do this before the asynchronous
    // snapshot refresh, without deleting retained read-only model pages.
    if (workSnapshot?.modelContext && !workSnapshot.currentAttempt &&
        ['general-chat', 'enterprise-research'].includes(workSnapshot.sessionType ?? '') &&
        event.visibility === 'public' && event.runId === workSnapshot.runId &&
        event.eventType === 'model_workspace_changed' && event.payload.model_context_cleared === true &&
        event.payload.current_model_name === null && !event.modelContextId && !event.selectionRevision) {
      let matches = false
      try {
        matches = JSON.stringify(parseContext(event.payload.previous_context)) === JSON.stringify(workSnapshot.modelContext)
      } catch (error) { rethrowDebugCapacity(error) }
      if (matches) {
        const document = workSnapshot.toDocument()
        delete document.pending_model_switch
        delete document.pending_selection
        this.resultDelivery.clear()
        this.current = { ...this.current, snapshot: null, networkView: null, viewedGridPageId: null,
          workSnapshot: parseWorkSnapshot({ ...document, active_model_context: null,
            selected_model_context_id: null, active_grid_page_id: null, last_event_seq: event.eventSeq }),
          eventSeq: event.eventSeq }
        this.eventLog.push(event)
        this.trimHistory(this.current.historyAtLatest)
        this.notify()
        return
      }
    }
    if (workSnapshot) {
      const document = workSnapshot.toDocument()
      const payload = record(event.payload)
      if(event.eventType==='mission_associated'){const refs=(document.mission_refs||[]) as Record<string,unknown>[];if(!refs.some(ref=>ref.mission_id===payload.mission_id)){const origin=record(payload.origin);document.mission_refs=[...refs,{mission_id:payload.mission_id,...(origin.work_id===undefined?{}:{work_id:origin.work_id})}]}}
      if (event.eventType === 'session_title_changed') document.session_title = payload.session_title
      if (event.eventType === 'session_skills_changed') document.session_skills = payload.session_skills
      if (event.eventType === 'runtime_mode_changed') document.runtime_mode = payload.runtime_mode
      const current = record(document.current_attempt)
      if (['command_accepted', 'mission_review_requested', 'attempt_started'].includes(event.eventType) && event.attemptId && event.turnId) {
        document.current_attempt = {attempt_id: event.attemptId, turn_id: event.turnId,
          phase: event.eventType === 'attempt_started' ? 'running' : 'accepted',
          target_model_context_id: event.modelContextId ?? null,
          runtime_mode: payload.runtime_mode ?? current.runtime_mode ?? workSnapshot.runtimeMode,
          work_id: payload.work_id ?? current.work_id ?? null}
      } else if (['attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted'].includes(event.eventType)
          && (!current.attempt_id || current.attempt_id === event.attemptId)) document.current_attempt = null
      if (payload.work !== undefined) {
        const work = record(payload.work)
        if (work.work_id !== payload.work_id) throw new Error('Work event identity does not match its projection')
        const previous = workSnapshot.works.find(item => item.workId === work.work_id)
        if (previous && Number(work.revision) < previous.revision) throw new Error('Work revision went backwards')
        const works = (document.works as Record<string, unknown>[]).filter(item => item.work_id !== work.work_id)
        // Preserve the server's Work order when replacing an existing record.
        document.works = previous ? (document.works as Record<string, unknown>[]).map(item => item.work_id === work.work_id ? work : item) : [...works, work]
      }
      this.current = { ...this.current, workSnapshot: parseWorkSnapshot({ ...document, last_event_seq: event.eventSeq }) }
    }
    if (!snapshot) {
      this.current = { ...this.current, eventSeq: event.eventSeq }
      this.eventLog.push(event); this.trimHistory(this.current.historyAtLatest); this.notify()
      return
    }
    let currentAttempt = snapshot.currentAttempt
    const previousActivePage = snapshot.activeGridPageId
    let viewedGridPageId = this.current.viewedGridPageId
    const document = snapshot.toDocument()
    const payload = record(event.payload)
    this.resultDelivery.accept(event)
    const deliveredProjections = this.resultDelivery.complete(event)
    if (event.eventType === 'session_title_changed') {
      document.session_title = payload.session_title
    } else if (event.eventType === 'session_skills_changed') {
      document.session_skills = payload.session_skills
    } else if (event.eventType === 'runtime_mode_changed') {
      document.runtime_mode = payload.runtime_mode
    } else if (event.eventType === 'model_context_change_pending') {
      document.pending_model_switch = {
        command_id: payload.command_id,
        model_id: payload.model_id,
        model_revision: payload.model_revision,
        implementation_family: payload.implementation_family,
        ...(payload.reason === 'explicit_reopen' ? { reason: payload.reason } : {}),
        ...(typeof payload.fresh_context_reason === 'string' ? { fresh_context_reason: payload.fresh_context_reason } : {}),
        selection: payload.selection,
      }
      delete document.pending_selection
    } else if (event.eventType === 'selection_change_pending') {
      document.pending_selection = { command_id: payload.command_id, selection: payload.selection }
    } else if (event.eventType === 'model_context_activated' || event.eventType === 'model_context_reopened' || event.eventType === 'model_context_reverted') {
      this.current = { ...this.current, networkView: null }
      const context = payload.model_context ?? payload.restored_context
      if (context) document.active_model_context = context
      const page = payload.active_grid_page_id ?? payload.restored_grid_page_id
      if (typeof page === 'string') document.active_grid_page_id = page
      delete document.pending_model_switch
      delete document.pending_selection
      if (viewedGridPageId === previousActivePage && typeof page === 'string') viewedGridPageId = page
    } else if (event.eventType === 'selection_activated') {
      const activeContext = record(document.active_model_context)
      activeContext.selection_revision = event.selectionRevision
      activeContext.enabled_profiles = payload.selection
      document.active_model_context = activeContext
      delete document.pending_selection
    } else if (event.eventType === 'selection_reverted') {
      const activeContext = record(document.active_model_context)
      activeContext.selection_revision = event.selectionRevision
      activeContext.enabled_profiles = payload.restored_selection
      document.active_model_context = activeContext
      delete document.pending_selection
    }
    const resultProjections = deliveredProjections ?? payload.result_projections
    if (['attempt_completed', 'attempt_failed'].includes(event.eventType) && Array.isArray(resultProjections)) {
      const existing = Array.isArray(document.result_projections) ? document.result_projections : []
      const combined=[...existing,...resultProjections]
      const limit=applicationCapacity('ui_result_projection_count')
      observeCapacity(combined.length,'ui_result_projection_count','projection.results')
      if(combined.length>limit){
        const app=record(document.application_state),previous=record(app.result_projection_history)
        app.result_projection_history={omitted_count:(Number.isSafeInteger(previous.omitted_count)?previous.omitted_count as number:0)+combined.length-limit,has_more:true,model_context_id:event.modelContextId??null}
        document.application_state=app
      }
      document.result_projections=combined.slice(-limit)
    }
    const identity = event.turnId && event.attemptId && event.modelContextId
      ? { turnId: event.turnId, attemptId: event.attemptId, targetModelContextId: event.modelContextId }
      : null
    if (event.eventType === 'command_accepted' && identity) {
      currentAttempt = { ...identity, phase: 'accepted', runtimeMode: payload.runtime_mode === 'pi_reference' ? 'pi_reference' : payload.runtime_mode === 'capstone' ? 'capstone' : snapshot.runtimeMode }
    } else if (event.eventType === 'attempt_started' && identity) {
      currentAttempt = { ...identity, phase: 'running', runtimeMode: currentAttempt?.runtimeMode || snapshot.runtimeMode }
    } else if (event.eventType === 'attempt_completed' || event.eventType === 'attempt_failed' ||
      event.eventType === 'attempt_cancelled' || event.eventType === 'attempt_interrupted') {
      if (!currentAttempt || !event.attemptId || currentAttempt.attemptId === event.attemptId) currentAttempt = null
    }
    const projected = parseThreadSnapshot({
      ...document,
      current_attempt: currentAttempt ? {
        turn_id: currentAttempt.turnId, attempt_id: currentAttempt.attemptId,
        phase: currentAttempt.phase, target_model_context_id: currentAttempt.targetModelContextId,
        runtime_mode: currentAttempt.runtimeMode,
      } : null,
      last_event_seq: event.eventSeq,
    })
    this.current = { ...this.current, snapshot: projected, eventSeq: event.eventSeq, viewedGridPageId }
    if (this.current.workSnapshot) {
      this.current = { ...this.current, workSnapshot: parseWorkSnapshot({ ...this.current.workSnapshot.toDocument(),
        ...projected.toDocument(), schema: 'capstone-thread-snapshot/2', selected_model_context_id: projected.activeModelContext.id }) }
    }
    this.applyGridPageHistory(event, projected)
    this.rememberGridPage(projected.activeGridPageId, projected.activeModelContext)
    const activeView = this.current.gridPages.find((page) => page.pageId === projected.activeGridPageId)?.networkView ?? null
    this.current = { ...this.current, networkView: activeView }
    this.applyNetworkProjection(event, projected)
    this.eventLog.push(event)
    if (['network_diagram', 'network_layer', 'network_layer_unavailable', 'attempt_completed'].includes(event.eventType)
        && event.modelContextId === projected.activeModelContext.id) {
      const retainedNetworkEvents=[...this.networkContextEvents.filter((item) =>
        item.modelContextId === event.modelContextId && item.eventType !== event.eventType), event]
      observeCapacity(retainedNetworkEvents.length,'ui_network_event_items','projection.network-events')
      this.networkContextEvents = retainedNetworkEvents.slice(-applicationCapacity('ui_network_event_items'))
    }
    this.trimHistory(this.current.historyAtLatest)
    this.trimProjectionCaches()
    this.notify()
  }

  private internDiagramEvent(event: EventEnvelope, diagrams = this.sharedDiagrams): EventEnvelope {
    if (event.eventType !== 'network_diagram') return event
    const parsed = parseNetworkDiagram(event.payload.diagram)
    if (!parsed) return event
    // Older records omit this optional list. An empty list has the same state.
    const diagram = { ...parsed, disconnections: parsed.disconnections ?? [] }
    const key = `${diagram.model.id}:${diagram.model.revision}:${diagram.ref}`
    const existing = diagrams.get(key)
    const identity = (value: NetworkDiagram) => JSON.stringify(value, (_key, item) =>
      item && typeof item === 'object' && !Array.isArray(item)
        ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item)
    if (existing && identity(existing) !== identity(diagram)) {
      throw new Error('diagram identity does not match admitted history; 请重新同步电网图。')
    }
    if (!existing) diagrams.set(key, diagram)
    return { ...event, payload: { ...event.payload, diagram: existing || diagram } }
  }

  private rememberGridPage(pageId: string, context: ModelContextSnapshot): void {
    const existing = this.current.gridPages.find((page) => page.pageId === pageId)
    if (existing && existing.context.id !== context.id) {
      const historical = { ...existing, pageId: `page_${existing.context.id}` }
      this.contextPages.set(existing.context.id, historical)
      this.current = { ...this.current, gridPages: this.current.gridPages.map((item) => item === existing ? historical : item),
        viewedGridPageId: this.current.viewedGridPageId === pageId && pageId !== this.current.snapshot?.activeGridPageId ? historical.pageId : this.current.viewedGridPageId }
    }
    const page: ThreadGridPage = {
      pageId, context,
      networkView: (() => {
        const view = this.networkViews.get(context.id)
        return view?.diagram.model.id === context.modelId && view.diagram.model.revision === context.modelRevision ? view : null
      })(),
    }
    this.contextPages.set(context.id, page)
    this.current = { ...this.current, gridPages: existing && existing.context.id === context.id
      ? this.current.gridPages.map((item) => item.pageId === pageId ? page : item)
      : [...this.current.gridPages, page] }
  }

  private applyGridPageHistory(event: EventEnvelope, snapshot: ThreadSnapshot): void {
    if (event.visibility !== 'public') return
    if (!['model_context_activated', 'model_context_reopened', 'model_context_reverted'].includes(event.eventType)) return
    const payload = record(event.payload)
    for (const [pageId, context] of [
      [payload.previous_grid_page_id, payload.previous_context],
      [payload.active_grid_page_id ?? payload.restored_grid_page_id, payload.model_context ?? payload.restored_context],
    ]) {
      if (typeof pageId !== 'string' || !context) continue
      try {
        const parsed = parseThreadSnapshot({
          ...snapshot.toDocument(), active_grid_page_id: pageId,
          active_model_context: context, current_attempt: null,
        })
        this.rememberGridPage(parsed.activeGridPageId, parsed.activeModelContext)
      } catch (error) {
      if(error instanceof CapacityError)throw error
        // An incomplete history entry does not supply a usable page Context.
      }
    }
  }

  private applyNetworkProjection(event: EventEnvelope, snapshot: ThreadSnapshot, completedRefs: string[] = []): void {
    if (event.visibility !== 'public') return
    if (event.eventType === 'attempt_completed' && event.attemptId) {
      const layer = this.eventLog.slice().reverse().find((item) => item.eventType === 'network_layer' &&
        item.attemptId === event.attemptId && item.modelContextId === event.modelContextId)
      const refs = record(event.payload).result_refs
      if (layer) this.applyNetworkProjection(layer, snapshot, Array.isArray(refs) ? refs.filter((ref): ref is string => typeof ref === 'string') : [])
      return
    }
    const page = event.modelContextId ? this.contextPages.get(event.modelContextId) : undefined
    if (!page) return
    const context = page.context
    const setView = (networkView: DiagramNetworkView | null) => {
      if (networkView) this.networkViews.set(context.id, networkView)
      else this.networkViews.delete(context.id)
      this.current = { ...this.current,
        gridPages: this.current.gridPages.map((item) => item.pageId === page.pageId && item.context.id === context.id ? { ...item, networkView } : item),
        ...(context.id === snapshot.activeModelContext.id ? { networkView } : {}),
      }
    }
    const payload = record(event.payload)
    if (event.eventType === 'network_diagram') {
      const diagram = parseNetworkDiagram(payload.diagram)
      if (!diagram || diagram.model.id !== context.modelId || diagram.model.revision !== context.modelRevision) {
        this.networkDiagrams.delete(context.id)
        setView(null)
        return
      }
      this.networkDiagrams.set(context.id, diagram)
      this.diagramAttempts.set(context.id, event.attemptId)
      setView(event.attemptId ? null : parseNetworkView({ schema: 'capstone-network-view/2.0', ordinal: 1, diagram,
        layer: { schema: 'capstone-network-layer/1.0', ordinal: 1, diagram_ref: diagram.ref, model_revision: diagram.model.revision,
          focus_ids: [], next_focus_ids: [], overlay: null } }, 1, []) as DiagramNetworkView | null)
      return
    }
    if (event.eventType === 'network_layer') {
      const diagram = this.networkDiagrams.get(context.id)
      if (!diagram || typeof payload.ordinal !== 'number' || this.diagramAttempts.get(context.id) !== event.attemptId) return
      const view = parseNetworkView({
        schema: 'capstone-network-view/2.0',
        ordinal: payload.ordinal,
        diagram,
        layer: payload.layer,
      }, payload.ordinal, [
        ...completedRefs,
        ...(snapshot.resultProjections || []).filter((item) => item.attemptId === event.attemptId && item.modelContextId === context.id)
          .flatMap((item) => item.resultRef ? [item.resultRef] : []),
        ...this.eventLog.filter((item) => item.eventType === 'attempt_completed' && item.attemptId === event.attemptId &&
          item.modelContextId === context.id).flatMap((item) => {
            const refs = record(item.payload).result_refs
            return Array.isArray(refs) ? refs.filter((ref): ref is string => typeof ref === 'string') : []
          }),
      ])
      if (view?.schema !== 'capstone-network-view/2.0' ||
          view.diagram.model.id !== context.modelId || view.diagram.model.revision !== context.modelRevision) return
      if (event.attemptId) {
        this.taskViews.set(event.attemptId, { attemptId: event.attemptId, eventSeq: event.eventSeq,
          pageId: page.pageId, context, view, presentationSource:'admitted_layer' })
        observeCapacity(this.taskViews.size,'ui_cache_items','projection.task-views')
        if (this.taskViews.size > applicationCapacity('ui_cache_items')) this.taskViews.delete(this.taskViews.keys().next().value!)
      }
      setView(view)
      return
    }
    if (event.eventType === 'network_layer_unavailable') {
      if (event.attemptId) this.taskViews.delete(event.attemptId)
      this.networkDiagrams.delete(context.id)
      setView(null)
    }
  }
}
