import {afterEach} from 'vitest'
import {initializeApplicationCapacity} from './applicationCapacity'
import { describe, expect, it, vi } from 'vitest'
import { CapstoneThreadClient, type ThreadCommand, type ThreadTransport } from './threadClient'
import { projectProcessModelRequests } from './processModelRequests'
import { createFixtureTransport, instructionOrdinal, ThreadProjectionStore } from './threadProjectionStore'
import { sampleDiagramView } from './networkFixture'
import { historyContexts, historyFixture, historyWorkspace } from './threadHistory.test-support'
import { parseEventEnvelope } from './threadProtocol'
import { ThreadTransportError } from './threadHttpTransport'

const context = {
  id: 'ctx_ieee39_7', model_id: 'ieee39', model_revision: '7',
  implementation_family: 'pandapower', selection_revision: 'sel_2',
}

const idleFixture = {
  snapshot: {
    schema: 'capstone-thread-snapshot/1', thread_id: 'thr_demo_39',
    run: { run_id: 'run_001', state: 'open' }, active_model_context: context,
    active_grid_page_id: 'page_ieee39', current_attempt: null,
    last_event_seq: 0, base_event_seq: 0,
  },
  events: {
    schema: 'capstone-thread-events/1', thread_id: 'thr_demo_39',
    after_event_seq: 0, next_event_seq: 0, has_more: false, events: [],
  },
  assertions: { transport_state: 'live' },
  catalog: {
    schema: 'capstone-thread-catalog/1', models: [], profiles: [],
  },
}

it('keeps thinking previews outside history and reconciles durable and late batches',async()=>{
  const preview={thread_id:'thr_demo_39',attempt_id:'attempt_0',batch_id:'batch_1',text:'Live thought',created_at:'2026-11-05T00:00:00Z'}
  let deliver:((value:typeof preview)=>void)|undefined
  let advance:((value:ReturnType<typeof parseEventEnvelope>)=>void)|undefined
  let finish:(()=>void)|undefined
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    async *streamEvents(_id,_seq,_signal,onPreview){
      deliver=onPreview
      yield parseEventEnvelope(conversationalEvent(1,'attempt_started',0))
      yield await new Promise<ReturnType<typeof parseEventEnvelope>>(resolve=>{advance=resolve})
      await new Promise<void>(resolve=>{finish=resolve})
    }}))
  await store.load('thr_demo_39')
  const consuming=store.consumeEvents()
  await vi.waitFor(()=>expect(store.state.eventSeq).toBe(1))
  deliver!({...preview,thread_id:'thr_wrong'})
  expect(store.thinkingPreviews).toEqual([])
  deliver!(preview)
  expect(store.thinkingPreviews[0]?.text).toBe('Live thought')
  expect(store.state.eventSeq).toBe(1)
  expect(store.conversationEvents).toHaveLength(1)
  advance!(parseEventEnvelope(conversationalEvent(2,'assistant_thinking_delta',0,{text:'Live thought',preview_batch_ids:['batch_1']})))
  await vi.waitFor(()=>expect(store.state.eventSeq).toBe(2))
  expect(store.thinkingPreviews).toEqual([])
  deliver!(preview)
  expect(store.thinkingPreviews).toEqual([])
  expect(store.state.eventSeq).toBe(2)
  finish!();await consuming
})

it('drops previews on disconnect and terminal events and rejects stale attempt previews',async()=>{
  const preview={thread_id:'thr_demo_39',attempt_id:'attempt_0',batch_id:'batch_1',text:'Live thought',created_at:'2026-11-05T00:00:00Z'}
  let deliver:((value:typeof preview)=>void)|undefined
  let finish:(()=>void)|undefined
  let terminal=false
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    async *streamEvents(_id,seq,_signal,onPreview){
      deliver=onPreview
      if(!seq)yield parseEventEnvelope(conversationalEvent(1,'attempt_started',0))
      await new Promise<void>(resolve=>{finish=resolve})
      if(terminal)yield parseEventEnvelope(conversationalEvent(2,'attempt_completed',0,{answer:'Done'}))
      else throw new Error('Disconnected')
    }}))
  await store.load('thr_demo_39')
  const first=store.consumeEvents().catch(error=>error)
  await vi.waitFor(()=>expect(finish).toBeDefined())
  deliver!(preview)
  expect(store.thinkingPreviews).toHaveLength(1)
  finish!();await first
  expect(store.thinkingPreviews).toEqual([])
  deliver!({...preview,batch_id:'late'})
  expect(store.thinkingPreviews).toEqual([])
  terminal=true;finish=undefined
  const second=store.consumeEvents()
  await vi.waitFor(()=>expect(finish).toBeDefined())
  deliver!({...preview,attempt_id:'attempt_old'})
  expect(store.thinkingPreviews).toEqual([])
  deliver!(preview)
  expect(store.thinkingPreviews).toHaveLength(1)
  finish!();await second
  expect(store.thinkingPreviews).toEqual([])
  expect(store.state.eventSeq).toBe(2)
  expect(store.conversationEvents.map(event=>event.eventType)).toEqual(['attempt_started','attempt_completed'])
})

function conversationalEvent(eventSeq: number, eventType: string, attemptIndex: number, payload: Record<string, unknown> = {}) {
  return {
    event_id: `evt_${eventSeq}`, event_seq: eventSeq, event_type: eventType, event_version: 1,
    thread_id: 'thr_demo_39', run_id: 'run_001', turn_id: `turn_${attemptIndex}`, attempt_id: `attempt_${attemptIndex}`,
    model_context_id: context.id, selection_revision: context.selection_revision,
    occurred_at: `2026-10-06T00:${String(attemptIndex).padStart(2, '0')}:00Z`, visibility: 'public',
    payload,
  }
}

function pagedHistory(events: Record<string, unknown>[], pageSize: number) {
  return vi.fn(async (_threadId: string, before?: number) => {
    const cursor = before ?? events.length + 1
    const selected = events.filter((event) => typeof event.event_seq === 'number' && event.event_seq < cursor).slice(-pageSize)
    return {
      schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39', before_event_seq: cursor,
      next_before_event_seq: selected[0]?.event_seq ?? cursor,
      has_more: Boolean(selected[0] && selected[0].event_seq !== 1),
      events: selected,
    }
  })
}

it('reads one projected page on open, then reads earlier messages and selected details independently', async () => {
  const instruction = conversationalEvent(1, 'command_accepted', 1, { kind: 'send_message', payload: { text: 'first' } })
  const first = conversationalEvent(2, 'attempt_completed', 1, { answer: 'first answer' })
  const latest = conversationalEvent(5, 'attempt_completed', 2, { answer: 'latest answer' })
  const source = pagedHistory([instruction, first, latest], 1)
  const raw = vi.fn()
  const readConversationHistory = vi.fn(async (id: string, before: number) => ({
    ...await source(id, before), schema: 'capstone-conversation-history/1',
  }))
  const step = conversationalEvent(4, 'tool_completed', 2, { tool_call_id: 'tool_1' })
  const readAttemptRecords = vi.fn(async (threadId: string, attemptId: string) => ({ threadId, attemptId,
    instruction: 'latest', modelContext: null, events: [parseEventEnvelope(step)], nextAfter: 4, hasMore: false,
  }))
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture),
    readHistory: raw, readConversationHistory, readAttemptRecords,
  }), undefined, { protocolVersion: '2', progressive: true, onDemandHistory: true })
  await store.load('thr_demo_39', undefined, { ...idleFixture.snapshot, last_event_seq: 5 })
  expect(readConversationHistory.mock.calls.map(call => call[1])).toEqual([6])
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([5])
  expect(readAttemptRecords).not.toHaveBeenCalled()
  await store.loadOlderConversation()
  expect(readConversationHistory.mock.calls.map(call => call[1])).toEqual([6, 5])
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([2, 5])
  await store.loadConversationAttemptDetails('attempt_2')
  expect(readAttemptRecords).toHaveBeenCalledOnce()
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([2, 5])
  expect(store.conversationAttemptEvents.map(row => row.eventSeq)).toEqual([4])
  await store.loadOlderConversation()
  expect(raw).not.toHaveBeenCalled()
  expect(store.conversationHistoryReady).toBe(true)
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([1, 2, 5])
  expect(store.state.eventSeq).toBe(5)
})

it('skips execution-only legacy pages on demand and retries from the last verified cursor', async () => {
  const old = conversationalEvent(1, 'command_accepted', 1, { kind: 'send_message', payload: { text: 'first' } })
  const trace = conversationalEvent(2, 'tool_started', 2)
  const latest = conversationalEvent(3, 'attempt_completed', 2, { answer: 'latest' })
  const data = pagedHistory([old, trace, latest], 1)
  let failed = false
  const readHistory = vi.fn(async (id: string, before?: number) => {
    if (before === 2 && !failed) { failed = true; throw new Error('try again') }
    return data(id, before)
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture), readHistory }),
    undefined, { progressive: true, onDemandHistory: true })
  await store.load('thr_demo_39', undefined, { ...idleFixture.snapshot, last_event_seq: 3 })
  expect(readHistory.mock.calls.map(call => call[1])).toEqual([4])
  await expect(store.loadOlderConversation()).rejects.toThrow('try again')
  expect(store.state.historyLoading).toBe(false)
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([3])
  await store.loadOlderConversation()
  expect(readHistory.mock.calls.map(call => call[1])).toEqual([4, 3, 2, 2])
  expect(store.conversationEvents.map(row => row.eventSeq)).toEqual([1, 3])
})

it('keeps file references and reads past an attachment-only projected page in one scroll', async () => {
  const sources = pagedHistory([
    conversationalEvent(1, 'command_accepted', 1, { kind: 'send_message', payload: { text: 'first' } }),
    conversationalEvent(2, 'native_artifact_published', 2),
    conversationalEvent(3, 'attempt_completed', 2, { answer: 'latest' }),
  ], 1)
  const readConversationHistory = vi.fn(async (id: string, before: number) => ({
    ...await sources(id, before), schema: 'capstone-conversation-history/1',
  }))
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture),
    readHistory: vi.fn(), readConversationHistory,
  }), undefined, { progressive: true, onDemandHistory: true })
  await store.load('thr_demo_39', undefined, { ...idleFixture.snapshot, last_event_seq: 3 })
  await store.loadOlderConversation()
  expect(readConversationHistory.mock.calls.map(call => call[1])).toEqual([4, 3, 2])
  expect(store.conversationEvents.map(row => row.eventType)).toEqual(['command_accepted', 'native_artifact_published', 'attempt_completed'])
  expect(store.conversationHistoryReady).toBe(true)
})

it('opens one recent page before optional bindings and resumes older messages without rereading pages',async()=>{
  const events=Array.from({length:6},(_,i)=>conversationalEvent(i+1,i%2?'attempt_completed':'command_accepted',Math.floor(i/2),
    i%2?{answer:'answer'}:{kind:'send_message',payload:{text:'question'}}))
  const history=pagedHistory(events,2)
  const snapshot={...idleFixture.snapshot,last_event_seq:6}
  const getSnapshot=vi.fn(async()=>snapshot)
  const getCatalog=vi.fn(async()=>idleFixture.catalog)
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),getSnapshot,getCatalog,readHistory:history}),undefined,{protocolVersion:'2',progressive:true})
  const controller=new AbortController()
  await store.load('thr_demo_39',controller.signal,snapshot)
  expect(getSnapshot).not.toHaveBeenCalled()
  expect(getCatalog).not.toHaveBeenCalled()
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([5,6])
  expect(store.conversationHistoryReady).toBe(false)
  const publish=vi.fn()
  store.subscribe(publish)
  await store.restoreConversationHistory(controller.signal)
  expect(publish).toHaveBeenCalledOnce()
  expect(history.mock.calls.map(call=>call[1])).toEqual([7,5,3])
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([1,2,3,4,5,6])
  expect(store.publicEvents.map(e=>e.eventSeq)).toEqual([1,2,3,4,5,6])
  expect(store.state.hasOlderHistory).toBe(false)
  expect(store.conversationHistoryReady).toBe(true)
  expect(store.state.eventSeq).toBe(6)
})

it('publishes the retained history and resumes at the failed cursor',async()=>{
  const events=Array.from({length:6},(_,i)=>conversationalEvent(i+1,'attempt_completed',i,{answer:'answer'}))
  const history=pagedHistory(events,2)
  let fail=true
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    readHistory:async(id,before)=>{
      if(before===3 && fail){fail=false;throw new Error('history interrupted')}
      return history(id,before)
    }
  }),undefined,{protocolVersion:'2',progressive:true})
  await store.load('thr_demo_39',undefined,{...idleFixture.snapshot,last_event_seq:6})
  const publish=vi.fn()
  store.subscribe(publish)
  await expect(store.restoreConversationHistory()).rejects.toThrow('history interrupted')
  expect(publish).toHaveBeenCalledOnce()
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([3,4,5,6])
  expect(store.conversationHistoryReady).toBe(false)
  await store.restoreConversationHistory()
  expect(history.mock.calls.map(call=>call[1])).toEqual([7,5,3])
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([1,2,3,4,5,6])
  expect(store.conversationHistoryReady).toBe(true)
})

it('publishes available messages while the oldest page and catalog are pending',async()=>{
  const events=Array.from({length:6},(_,i)=>conversationalEvent(i+1,'attempt_completed',i,{answer:'answer'}))
  const history=pagedHistory(events,2)
  let releaseOldest!:()=>void
  const oldest=new Promise<void>(resolve=>{releaseOldest=resolve})
  const catalog=new Promise<never>(()=>{})
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    getCatalog:()=>catalog,
    readHistory:async(id,before)=>{
      if(before===3)await oldest
      return history(id,before)
    }
  }),undefined,{protocolVersion:'2',progressive:true})
  const controller=new AbortController()
  await store.load('thr_demo_39',controller.signal,{...idleFixture.snapshot,last_event_seq:6})
  const updates:number[][]=[]
  store.subscribe(reason=>{if(reason==='history')updates.push(store.conversationEvents.map(event=>event.eventSeq))})
  store.startBindings(controller.signal)
  const ready=store.restoreConversationHistory(controller.signal)
  await vi.waitFor(()=>expect(updates).toEqual([[3,4,5,6]]))
  expect(store.conversationHistoryReady).toBe(false)
  expect(store.state.catalog).toBeNull()
  releaseOldest()
  await ready
  expect(updates).toEqual([[3,4,5,6],[1,2,3,4,5,6]])
  expect(store.conversationHistoryReady).toBe(true)
  expect(store.state.eventSeq).toBe(6)
  controller.abort()
})

it('reveals a selected instruction before background history and admits it once', async () => {
  const instruction = conversationalEvent(1, 'command_accepted', 1, { kind: 'send_message', payload: { text: 'first' } })
  const answer = conversationalEvent(2, 'attempt_completed', 1, { answer: 'answer' })
  const recent = conversationalEvent(3, 'attempt_completed', 2, { answer: 'recent' })
  const history = pagedHistory([instruction, answer, recent], 1)
  let releaseHistory!: () => void
  const pendingHistory = new Promise<void>(resolve => { releaseHistory = resolve })
  const readAttemptRecords = vi.fn(async (threadId: string, attemptId: string) => ({
    threadId, attemptId, instruction: 'first', modelContext: null,
    events: [parseEventEnvelope(instruction)], nextAfter: 1, hasMore: false,
  }))
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture),
    readAttemptRecords,
    readHistory: async (id, before) => {
      if (before === 3) await pendingHistory
      return history(id, before)
    },
  }), undefined, { protocolVersion: '2', progressive: true })
  await store.load('thr_demo_39', undefined, { ...idleFixture.snapshot, last_event_seq: 3 })
  const background = store.restoreConversationHistory()
  const selection = new AbortController()
  const publish = vi.fn()
  store.subscribe(publish)
  const admission = await store.revealInstruction('attempt_1', selection.signal)
  expect(admission?.eventSeq).toBe(1)
  expect(readAttemptRecords).toHaveBeenCalledWith('thr_demo_39', 'attempt_1', 0, selection.signal, 1)
  expect(publish).toHaveBeenCalledOnce()
  expect(store.conversationEvents.map(event => event.eventSeq)).toEqual([1, 3])
  expect(store.state.eventSeq).toBe(3)
  expect(store.conversationHistoryReady).toBe(false)
  await expect(store.revealInstruction('attempt_1', selection.signal)).resolves.toBe(admission)
  expect(readAttemptRecords).toHaveBeenCalledOnce()
  releaseHistory()
  await background
  expect(store.conversationEvents.map(event => event.eventSeq)).toEqual([1, 2, 3])
})

it('ignores a selected instruction response after the user replaces the selection', async () => {
  const instruction = conversationalEvent(1, 'command_accepted', 1, { kind: 'send_message', payload: { text: 'first' } })
  const history = pagedHistory([instruction, conversationalEvent(2, 'attempt_completed', 2, { answer: 'recent' })], 1)
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture), readHistory: history,
    readAttemptRecords: async (threadId, attemptId) => {
      await pending
      return { threadId, attemptId, instruction: 'first', modelContext: null,
        events: [parseEventEnvelope(instruction)], nextAfter: 1, hasMore: false }
    },
  }), undefined, { protocolVersion: '2', progressive: true })
  await store.load('thr_demo_39', undefined, { ...idleFixture.snapshot, last_event_seq: 2 })
  const selection = new AbortController()
  const request = store.revealInstruction('attempt_1', selection.signal)
  selection.abort()
  release()
  await expect(request).resolves.toBeUndefined()
  expect(store.conversationEvents.map(event => event.eventSeq)).toEqual([2])
})

it('does not publish late catalog or history responses after leaving a workspace session',async()=>{
  const events=[conversationalEvent(1,'command_accepted',0,{kind:'send_message',payload:{text:'first'}}),
    conversationalEvent(2,'attempt_completed',0,{answer:'last'})]
  const history=pagedHistory(events,1)
  let release!:()=>void
  const pending=new Promise<void>(resolve=>{release=resolve})
  const getCatalog=vi.fn(async()=>{await pending;return idleFixture.catalog})
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    getCatalog,readHistory:async(id,before)=>{if(before===2)await pending;return history(id,before)}
  }),undefined,{protocolVersion:'2',progressive:true})
  const controller=new AbortController()
  await store.load('thr_demo_39',controller.signal,{...idleFixture.snapshot,last_event_seq:2})
  store.startBindings(controller.signal)
  const restore=store.restoreConversationHistory(controller.signal)
  await vi.waitFor(()=>expect(getCatalog).toHaveBeenCalledOnce())
  controller.abort()
  release()
  await restore
  expect(store.state.catalog).toBeNull()
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([2])
  expect(store.conversationHistoryReady).toBe(false)
  await store.restoreConversationHistory()
  expect(store.conversationEvents.map(e=>e.eventSeq)).toEqual([1,2])
  expect(store.state.eventSeq).toBe(2)
})

it('restores conversation bodies beyond the raw event window without dropping recent records',async()=>{
  initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'normal',limits:{event_buffer_count:2}})
  const events=Array.from({length:8},(_,index)=>conversationalEvent(index+1,index%2===0?'command_accepted':'attempt_completed',Math.floor(index/2),index%2===0?{kind:'send_auto',payload:{text:`问题${index}`}}:{answer:`回答${index}`}))
  const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:8}}
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),readHistory:pagedHistory(events,2)}))
  await store.load('thr_demo_39')
  await store.restoreConversationHistory()
  expect(store.publicEvents.length).toBeLessThanOrEqual(2)
  expect(store.conversationEvents.map(event=>event.eventSeq)).toEqual([1,2,3,4,5,6,7,8])
  expect(store.state.eventSeq).toBe(8)
  await store.restoreConversationHistory()
  expect(store.conversationEvents).toHaveLength(8)
})

it('retains native routing identity beyond the raw window for exact tool grouping',async()=>{
 initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'normal',limits:{event_buffer_count:2}})
 const events=[conversationalEvent(1,'turn_route_selected',0,{route:'ordinary',source:'native_conversation'}),
  conversationalEvent(2,'runtime_action',0,{phase:'started',runtime_mode:'capstone'}),
  conversationalEvent(3,'assistant_thinking_delta',0,{text:'先核对已保存的结果。'}),
  conversationalEvent(4,'runtime_action',0,{phase:'response_completed',runtime_mode:'capstone',response_kind:'tools'}),
  conversationalEvent(5,'runtime_event',0,{native_type:'tool_execution_start',tool_call_id:'observed-call',tool_name:'bash',task_id:'task'})]
 const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:5}}
 const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),readHistory:pagedHistory(events,2)}))
 await store.load('thr_demo_39');await store.restoreConversationHistory()
 expect(store.publicEvents.length).toBeLessThanOrEqual(2)
 expect(store.conversationEvents.map(event=>event.eventType)).toEqual(['turn_route_selected','runtime_action','assistant_thinking_delta','runtime_action','runtime_event'])
 const calls=projectProcessModelRequests(store.conversationEvents,'attempt_0')
 expect(calls).toHaveLength(1)
 expect(calls[0].toolCallIds).toEqual(['observed-call'])
 expect(calls[0].thinking).toBe('先核对已保存的结果。')
})

it('preserves historical tool receipts when thinking deltas exhaust the diagnostic buffer',async()=>{
 initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'debug',limits:{event_buffer_count:2,event_buffer_bytes:3600}})
 const events=[
  conversationalEvent(1,'runtime_event',0,{native_type:'tool_execution_end',tool_call_id:'saved-call',tool_name:'read',task_id:'task'}),
  ...Array.from({length:12},(_,i)=>conversationalEvent(i+2,'assistant_thinking_delta',0,{text:'x'.repeat(600)})),
 ]
 const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:13}}
 const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),readHistory:pagedHistory(events,13)}))
 await store.load('thr_demo_39');await store.restoreConversationHistory()
 expect(store.conversationEvents.some(e=>e.payload.tool_call_id==='saved-call')).toBe(true)
})

it('bounds archived diagnostic bytes while preserving conversation bodies',async()=>{
 const budget=6000
 initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'debug',limits:{event_buffer_count:2,event_buffer_bytes:budget}})
 const events=[conversationalEvent(1,'command_accepted',0,{kind:'send_auto',payload:{text:'保留问题'}}),
  conversationalEvent(2,'attempt_completed',0,{answer:'保留回答'}),
  ...Array.from({length:40},(_,i)=>conversationalEvent(i+3,
   ['runtime_action','runtime_event','assistant_thinking_delta'][i%3],0,
   {text:'x'.repeat(500),phase:'started',native_type:'tool_execution_start',tool_name:'read'}))]
 const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:42}}
 const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),readHistory:pagedHistory(events,5)}))
 await store.load('thr_demo_39');await store.restoreConversationHistory()
 const diagnostics=store.conversationEvents.filter(e=>['runtime_action','runtime_event','assistant_thinking_delta'].includes(e.eventType))
 expect(diagnostics.length).toBeLessThan(40)
 expect(diagnostics.reduce((n,e)=>n+new TextEncoder().encode(JSON.stringify(e)).byteLength,0)).toBeLessThanOrEqual(budget)
 expect(store.conversationEvents.some(e=>e.eventSeq===1)).toBe(true)
 expect(store.conversationEvents.some(e=>e.eventSeq===2)).toBe(true)
 expect(diagnostics.at(-1)?.eventSeq).toBe(42)
 expect(store.state.eventSeq).toBe(42)
})

it('loads durable model membership independently of the legacy snapshot', async () => {
  const model = { entry_id: 'mdl_ieee39', model_id: context.model_id, model_revision: context.model_revision,
    implementation_family: context.implementation_family, authority_model_ref: 'gridctl:ieee39', display_name: 'IEEE-39', diagram_provider_id: 'gridctl', last_active_seq: 0 }
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture),
    getModels: async () => ({ schema: 'capstone-thread-model-workspace/1', thread_id: 'thr_demo_39', run_id: 'run_001', event_seq: 0,
      current_entry_id: model.entry_id, models: [model], blocked_reason: null }) }))
  await store.load('thr_demo_39')
  expect(store.state.modelWorkspace?.currentEntryId).toBe(model.entry_id)
})

it('keeps model working pages distinct from historical Context views', async () => {
  const fixture = historyFixture()
  const workspace = historyWorkspace((fixture.snapshot as { last_event_seq: number }).last_event_seq)
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(fixture), getModels: async () => workspace }))
  await store.load('thr_history')
  expect(store.state.gridPages).toHaveLength(3)
  expect(store.modelWorkingPages).toHaveLength(2)
  expect(store.modelWorkingPages.find(page => page.entryId === 'mdl_ieee')?.context?.id).toBe(historyContexts.active.id)
  workspace.models = workspace.models.slice(0, 1)
  await store.refreshModels()
  expect(store.modelWorkingPages).toHaveLength(1)
  expect(store.state.gridPages.find(page => page.context.id === historyContexts.historical.id)).toBeTruthy()
})

it('does not label a fresh baseline with an older analysis instruction', async () => {
  const fixture = historyFixture()
  const document = fixture.events as { events: Record<string, unknown>[]; next_event_seq: number }
  const source = [...document.events].reverse().find(event => event.event_type === 'network_diagram')!
  const baseline = { ...source, event_id: 'evt_baseline', event_seq: document.events.length + 1, attempt_id: undefined }
  document.events.push(baseline)
  document.next_event_seq = baseline.event_seq
  ;(fixture.snapshot as { last_event_seq: number }).last_event_seq = baseline.event_seq
  const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))
  await store.load('thr_history')
  expect(store.state.networkView).toBeTruthy()
  expect(store.latestNetworkEvent).toBeUndefined()
})

it('loads bounded recent history without moving the live cursor', async () => {
  const events = Array.from({ length: 10 }, (_, index) => ({
    event_id: `evt_${index + 1}`, event_seq: index + 1, event_type: 'command_accepted', event_version: 1,
    thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-10-06T00:00:00Z', visibility: 'public',
    turn_id: `turn_${index + 1}`, attempt_id: `attempt_${index + 1}`,
    model_context_id: context.id, selection_revision: context.selection_revision,
    payload: { command_id: `cmd_${index + 1}`, kind: 'send_auto', payload: { text: `question ${index + 1}` } },
  }))
  const forward = vi.fn()
  const history = vi.fn(async (_id: string, before?: number) => {
    const cursor = before ?? 11
    const selected = events.filter((e) => e.event_seq < cursor).slice(-2)
    return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39', before_event_seq: cursor,
      next_before_event_seq: selected[0]?.event_seq ?? cursor, has_more: selected[0]?.event_seq > 1, events: selected }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture), getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: 10 }),
    readEvents: forward, readHistory: history,
  }))
  await store.load('thr_demo_39')
  expect(forward).not.toHaveBeenCalled()
  expect(store.publicEvents.map((e) => e.eventSeq)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
  expect(store.state.hasOlderHistory).toBe(false)
  await store.loadOlderHistory()
  expect(store.publicEvents.map((e) => e.eventSeq)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
  expect(store.state.eventSeq).toBe(10)
})

it('restores a short conversation that spans several bounded history pages', async () => {
  const events: Record<string, unknown>[] = []
  const append = (eventType: string, attemptIndex: number, payload: Record<string, unknown> = {}) => {
    events.push(conversationalEvent(events.length + 1, eventType, attemptIndex, payload))
  }
  for (let turn = 1; turn <= 4; turn++) {
    append('command_accepted', turn, { command_id: `cmd_${turn}`, kind: 'send_auto', payload: { text: `question ${turn}` } })
    append('attempt_started', turn)
    for (let step = 0; step < 42; step++) {
      append(step % 2 === 0 ? 'tool_started' : 'tool_completed', turn, { tool_call_id: `tool_${turn}_${Math.floor(step / 2)}`, tool_name: 'grid_context_get' })
    }
    append('assistant_text_delta', turn, { text: `partial answer ${turn}` })
    append('attempt_completed', turn, { answer: `answer ${turn}` })
  }
  const history = pagedHistory(events, 128)
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: events.length }),
    readHistory: history,
  }))

  await store.load('thr_demo_39')

  expect(history).toHaveBeenCalledTimes(2)
  expect(store.publicEvents.filter((event) => event.eventType === 'command_accepted').map((event) => event.payload.payload))
    .toEqual([{ text: 'question 1' }, { text: 'question 2' }, { text: 'question 3' }, { text: 'question 4' }])
  expect(store.publicEvents.filter((event) => event.eventType === 'attempt_completed').map((event) => event.payload.answer))
    .toEqual(['answer 1', 'answer 2', 'answer 3', 'answer 4'])
  expect(store.state.eventSeq).toBe(events.length)
  expect(store.state.hasOlderHistory).toBe(false)
})

it('restores legacy diagrams when new records add an empty disconnection list', async () => {
  const diagram = { ...sampleDiagramView.diagram, model: { id: context.model_id, revision: context.model_revision, source: 'gridctl' } }
  const events = [
    conversationalEvent(1, 'network_diagram', 1, { diagram }),
    conversationalEvent(2, 'network_diagram', 1, { diagram: { disconnections: [], ...diagram } }),
  ]
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: 2 }),
    readHistory: pagedHistory(events, 128),
  }))
  await expect(store.load('thr_demo_39')).resolves.toBeUndefined()
  expect(store.publicEvents.map(event => event.eventSeq)).toEqual([1, 2])
})

it('keeps current history when an older page diagram conflicts during merge', async () => {
  let calls = 0
  const diagram = { ...sampleDiagramView.diagram, model: { id: context.model_id, revision: context.model_revision, source: 'gridctl' } }
  const retained = conversationalEvent(2, 'network_diagram', 1, { diagram })
  const conflicting = conversationalEvent(1, 'network_diagram', 1, {
    diagram: { ...diagram, buses: [{ ...diagram.buses[0], label: 'Changed bus label' }, ...diagram.buses.slice(1)] },
  })
  const history = vi.fn(async (_threadId: string, before?: number) => {
    calls += 1
    if (calls === 1) return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39', before_event_seq: before,
      next_before_event_seq: 2, has_more: false, events: [retained] }
    return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39', before_event_seq: 2,
      next_before_event_seq: 1, has_more: false, events: [conflicting] }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: 2 }),
    readHistory: history,
  }))
  await store.load('thr_demo_39')
  ;(store as unknown as { olderHistoryCursor: number | null }).olderHistoryCursor = 2
  ;(store.state as unknown as { hasOlderHistory: boolean }).hasOlderHistory = true

  await expect(store.loadOlderHistory()).rejects.toThrow('diagram identity does not match')

  expect(store.publicEvents.map((event) => event.eventId)).toEqual(['evt_2'])
  expect(store.state.historyLoading).toBe(false)
})

it('does not poison diagram cache when an older page fails before a corrected retry', async () => {
  let retry = false
  const diagram = { ...sampleDiagramView.diagram, model: { id: context.model_id, revision: context.model_revision, source: 'gridctl' } }
  const bad = conversationalEvent(1, 'network_diagram', 1, {
    diagram: { ...diagram, buses: [{ ...diagram.buses[0], label: 'Wrong bus label' }, ...diagram.buses.slice(1)] },
  })
  const corrected = conversationalEvent(1, 'network_diagram', 1, { diagram })
  const conflict = conversationalEvent(2, 'network_diagram', 1, { diagram })
  const history = vi.fn(async (_threadId: string, before?: number) => {
    if (before === 1) return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 1, next_before_event_seq: 1, has_more: false, events: [] }
    if (before === 3 && !retry) return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 3, next_before_event_seq: 1, has_more: false, events: [bad, conflict] }
    return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 3, next_before_event_seq: 1, has_more: false, events: [corrected] }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: 0 }),
    readHistory: history,
  }))
  await store.load('thr_demo_39')
  history.mockClear()
  ;(store as unknown as { olderHistoryCursor: number | null }).olderHistoryCursor = 3
  ;(store.state as unknown as { hasOlderHistory: boolean }).hasOlderHistory = true

  await expect(store.loadOlderHistory()).rejects.toThrow('diagram identity does not match')
  retry = true
  await expect(store.loadOlderHistory()).resolves.toBeUndefined()

  expect(store.publicEvents.map((event) => event.eventId)).toEqual(['evt_1'])
  expect(history).toHaveBeenCalledTimes(2)
})

it('does not poison diagram cache when an optional startup older page fails before retry', async () => {
  let retry = false
  const diagram = { ...sampleDiagramView.diagram, model: { id: context.model_id, revision: context.model_revision, source: 'gridctl' } }
  const latest = conversationalEvent(3, 'attempt_completed', 2, { answer: 'latest answer' })
  const bad = conversationalEvent(1, 'network_diagram', 1, {
    diagram: { ...diagram, buses: [{ ...diagram.buses[0], label: 'Wrong startup label' }, ...diagram.buses.slice(1)] },
  })
  const corrected = conversationalEvent(1, 'network_diagram', 1, { diagram })
  const conflict = conversationalEvent(2, 'network_diagram', 1, { diagram })
  const history = vi.fn(async (_threadId: string, before?: number) => {
    if (before === 4) return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 4, next_before_event_seq: 3, has_more: true, events: [latest] }
    if (before === 3 && !retry) return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 3, next_before_event_seq: 1, has_more: false, events: [bad, conflict] }
    return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39',
      before_event_seq: 3, next_before_event_seq: 1, has_more: false, events: [corrected] }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: 3 }),
    readHistory: history,
  }))

  await store.load('thr_demo_39')
  expect(store.publicEvents.map((event) => event.eventId)).toEqual(['evt_3'])
  history.mockClear()
  retry = true

  await expect(store.loadOlderHistory()).resolves.toBeUndefined()

  expect(store.publicEvents.map((event) => event.eventId)).toEqual(['evt_1', 'evt_3'])
  expect(history).toHaveBeenCalledTimes(1)
})

it('keeps the latest restored page when an optional older startup page fails', async () => {
  const events: Record<string, unknown>[] = []
  for (let turn = 1; turn <= 4; turn++) {
    events.push(conversationalEvent(events.length + 1, 'command_accepted', turn, {
      command_id: `cmd_${turn}`, kind: 'send_auto', payload: { text: `question ${turn}` },
    }))
    for (let step = 0; step < 42; step++) events.push(conversationalEvent(events.length + 1, 'tool_completed', turn, {
      tool_call_id: `tool_${turn}_${step}`, tool_name: 'grid_context_get',
    }))
    events.push(conversationalEvent(events.length + 1, 'attempt_completed', turn, { answer: `answer ${turn}` }))
  }
  const history = vi.fn(async (_threadId: string, before?: number) => {
    const cursor = before ?? events.length + 1
    if (cursor !== events.length + 1) throw new Error('older page unavailable')
    const selected = events.filter((event) => typeof event.event_seq === 'number' && event.event_seq < cursor).slice(-128)
    return { schema: 'capstone-thread-history/1', thread_id: 'thr_demo_39', before_event_seq: cursor,
      next_before_event_seq: selected[0]?.event_seq ?? cursor, has_more: true, events: selected }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    getSnapshot: async () => ({ ...idleFixture.snapshot, last_event_seq: events.length }),
    readHistory: history,
  }))

  await store.load('thr_demo_39')

  expect(history).toHaveBeenCalledTimes(2)
  expect(store.publicEvents).toHaveLength(128)
  expect(store.publicEvents[0].eventSeq).toBe(events.length - 127)
  expect(store.state.eventSeq).toBe(events.length)
  expect(store.state.connection).toBe('live')
  expect(store.state.hasOlderHistory).toBe(true)
})

it('catches up a workspace projection ahead of the loaded snapshot before exposing model controls', async () => {
  const nextContext = { ...context, id: 'ctx_case57', model_id: 'case57' }
  const event = { event_id: 'evt_switch', event_seq: 1, event_type: 'model_context_activated', event_version: 1,
    thread_id: 'thr_demo_39', run_id: 'run_001', model_context_id: nextContext.id,
    occurred_at: '2026-10-08T00:00:00Z', visibility: 'public',
    payload: { model_context: nextContext, active_grid_page_id: 'page_case57', previous_context: context, previous_grid_page_id: 'page_ieee39' } }
  const transport = createFixtureTransport(idleFixture)
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport,
    readEvents: async (_threadId, after) => ({ schema: 'capstone-thread-events/1', thread_id: 'thr_demo_39', after_event_seq: after,
      next_event_seq: 1, has_more: false, events: after < 1 ? [event] : [] }),
    getModels: async () => ({ schema: 'capstone-thread-model-workspace/1', thread_id: 'thr_demo_39', run_id: 'run_001',
      event_seq: 1, current_entry_id: 'mdl_case57', blocked_reason: null, models: [{ entry_id: 'mdl_case57', model_id: 'case57',
        model_revision: '7', implementation_family: 'pandapower', authority_model_ref: 'gridctl:case57', display_name: 'case57',
        diagram_provider_id: 'gridctl', last_active_seq: 1 }] }),
  }))
  await store.load('thr_demo_39')
  expect(store.state.eventSeq).toBe(1)
  expect(store.state.snapshot?.activeModelContext.id).toBe('ctx_case57')
  expect(store.state.modelWorkspace?.currentEntryId).toBe('mdl_case57')
})

it('recovers a lost model-control receipt with its original identity and one activation', async () => {
  const nextContext = { ...context, id: 'ctx_case57', model_id: 'case57' }
  const command: ThreadCommand = { schema: 'capstone-command/1', thread_id: 'thr_demo_39', run_id: 'run_001',
    command_id: 'cmd_lost_model', idempotency_key: 'idem_lost_model', kind: 'activate_model', expected_event_seq: 0,
    payload: { entry_id: 'mdl_case57' } }
  let committed = false
  const transport = createFixtureTransport(idleFixture)
  const event = { event_id: 'evt_switch', event_seq: 1, event_type: 'model_context_activated', event_version: 1,
    thread_id: 'thr_demo_39', run_id: 'run_001', model_context_id: nextContext.id, occurred_at: '2026-10-08T00:00:00Z', visibility: 'public',
    payload: { model_context: nextContext, active_grid_page_id: 'page_case57', previous_context: context, previous_grid_page_id: 'page_ieee39' } }
  const sendCommand = vi.fn(async (submitted: ThreadCommand) => {
    expect(submitted).toEqual(command)
    if (!committed) { committed = true; throw new Error('response lost after commit') }
    return { schema: 'capstone-command-receipt/1', thread_id: command.thread_id, command_id: command.command_id,
      idempotency_key: command.idempotency_key, status: 'accepted', accepted_event_seq: 1 }
  })
  const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport, sendCommand,
    getSnapshot: async () => ({ ...idleFixture.snapshot, active_model_context: committed ? nextContext : context,
      active_grid_page_id: committed ? 'page_case57' : 'page_ieee39', last_event_seq: committed ? 1 : 0 }),
    readEvents: async (_id, after) => ({ schema: 'capstone-thread-events/1', thread_id: 'thr_demo_39', after_event_seq: after,
      next_event_seq: committed ? 1 : 0, has_more: false, events: committed && after < 1 ? [event] : [] }),
    getModels: async () => ({ schema: 'capstone-thread-model-workspace/1', thread_id: 'thr_demo_39', run_id: 'run_001',
      event_seq: committed ? 1 : 0, current_entry_id: committed ? 'mdl_case57' : 'mdl_ieee39', blocked_reason: null,
      models: ['ieee39', 'case57'].map((model_id) => ({ entry_id: `mdl_${model_id}`, model_id, model_revision: '7',
        implementation_family: 'pandapower', authority_model_ref: `gridctl:${model_id}`, display_name: model_id, diagram_provider_id: 'gridctl', last_active_seq: 0 })) }),
  }))
  await store.load('thr_demo_39')
  await expect(store.dispatch(command)).rejects.toThrow('response lost')
  await store.load('thr_demo_39')
  expect(store.state.modelWorkspace?.currentEntryId).toBe('mdl_case57')
  expect((await store.dispatch(command)).status).toBe('accepted')
  expect(sendCommand).toHaveBeenCalledTimes(2)
  expect(store.publicEvents.filter((item) => item.eventType === 'model_context_activated')).toHaveLength(1)
  expect(store.state.snapshot?.currentAttempt).toBeNull()
})

it('keeps a short model purpose after live diagnostic opening text leaves the window',async()=>{
  initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'normal',limits:{event_buffer_count:1}})
  const events=[
    conversationalEvent(1,'runtime_action',0,{phase:'started',runtime_mode:'capstone'}),
    {...conversationalEvent(2,'assistant_process_delta',0,{text:'打开模型上下文\n后文'}),visibility:'diagnostic'},
    conversationalEvent(3,'runtime_action',0,{phase:'response_completed',runtime_mode:'capstone',response_kind:'text'}),
  ]
  // Diagnostic events arrive on the live stream, never the public history RPC.
  const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:0}}
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),
    readHistory:pagedHistory([],3),streamEvents:async function*(){for(const event of events)yield parseEventEnvelope(event)}}))
  await store.load('thr_demo_39')
  await expect(store.consumeEvents(new AbortController().signal)).rejects.toThrow('实时连接已关闭')
  const started=store.conversationEvents.find(event=>event.eventType==='runtime_action'&&event.payload.phase==='started')
  expect(started?.payload.response_intent).toBe('打开模型上下文')
  expect(projectProcessModelRequests(store.conversationEvents,'attempt_0')[0]?.intent).toBe('打开模型上下文')
})

it('keeps public task actions when diagnostic deltas exceed the local event budget', async () => {
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    streamEvents: async function* () {
      for (let seq = 1; seq <= 1104; seq++) {
        const eventType = seq === 1 ? 'command_accepted' : seq === 2 ? 'tool_started'
          : seq === 3 ? 'tool_completed' : seq === 1104 ? 'attempt_completed' : 'assistant_process_delta'
        yield parseEventEnvelope({ ...conversationalEvent(seq, eventType, 1,
          seq === 1 ? { kind: 'send_auto', payload: { text: 'Analyze this model' } }
            : seq === 1104 ? { answer: 'Completed' }
              : { tool_name: 'domain_read', tool_call_id: 'call_1', ok: true }),
          visibility: eventType === 'assistant_process_delta' ? 'diagnostic' : 'public' })
      }
    },
  }))
  await store.load('thr_demo_39')
  await expect(store.consumeEvents(new AbortController().signal)).rejects.toThrow('实时连接已关闭')
  expect(store.publicEvents.map(event => event.eventType)).toEqual([
    'command_accepted', 'tool_started', 'tool_completed', 'attempt_completed',
  ])
  expect(store.state.eventSeq).toBe(1104)
  expect(store.state.hasOlderHistory).toBe(false)
})

it('bounds a continuing stream and treats clean EOF as a reconnect without changing the live cursor', async () => {
  initializeApplicationCapacity({event_buffer_count:1024})
  const store = new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    streamEvents: async function* () {
      for (let seq = 1; seq <= 1100; seq++) yield {
        eventId: `evt_${seq}`, eventSeq: seq, eventType: 'assistant_text_delta', eventVersion: 1,
        threadId: 'thr_demo_39', runId: 'run_001', occurredAt: '2026-10-06T00:00:00Z',
        visibility: 'public' as const, payload: { text: `message ${seq}` },
      }
    },
  }))
  await store.load('thr_demo_39')
  await expect(store.consumeEvents(new AbortController().signal)).rejects.toThrow('实时连接已关闭')
  expect(store.state.eventSeq).toBe(1100)
  expect(store.publicEvents).toHaveLength(1024)
  expect(store.publicEvents[0].eventSeq).toBe(77)
  expect(store.state.hasOlderHistory).toBe(true)
  expect(store.state.connection).toBe('reconnecting')
})
it('trims the recoverable history window in debug mode and consumes later events',async()=>{
  initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'debug',limits:{event_buffer_count:2}})
  let emitted=0
  const store=new ThreadProjectionStore(new CapstoneThreadClient({
    ...createFixtureTransport(idleFixture),
    streamEvents:async function*(){
      for(let seq=1;seq<=4;seq++){
        emitted++
        yield {eventId:`evt_${seq}`,eventSeq:seq,eventType:'assistant_text_delta',eventVersion:1,threadId:'thr_demo_39',runId:'run_001',occurredAt:'2026-10-06T00:00:00Z',visibility:'public' as const,payload:{text:`message ${seq}`}}
      }
    },
  }))
  await store.load('thr_demo_39')
  await expect(store.consumeEvents(new AbortController().signal)).rejects.toThrow('实时连接已关闭')
  expect(emitted).toBe(4)
  expect(store.publicEvents.map(event=>event.eventSeq)).toEqual([3,4])
  expect(store.state.eventSeq).toBe(4)
  expect(store.state.hasOlderHistory).toBe(true)
  expect(store.state.connection).toBe('reconnecting')
})
it('trims by retained history bytes in debug mode without dropping the latest event cursor',async()=>{
  const event=(seq:number)=>({eventId:`evt_${seq}`,eventSeq:seq,eventType:'assistant_text_delta',eventVersion:1,
    threadId:'thr_demo_39',runId:'run_001',occurredAt:'2026-10-06T00:00:00Z',visibility:'public' as const,payload:{text:'x'.repeat(150)}})
  const size=new TextEncoder().encode(JSON.stringify(event(1))).byteLength
  initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'debug',limits:{event_buffer_count:10,event_buffer_bytes:size*2+4}})
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),
    streamEvents:async function*(){for(let seq=1;seq<=4;seq++)yield event(seq)}}))
  await store.load('thr_demo_39')
  await expect(store.consumeEvents(new AbortController().signal)).rejects.toThrow('实时连接已关闭')
  expect(store.publicEvents.map(item=>item.eventSeq)).toEqual([3,4])
  expect(store.state.eventSeq).toBe(4)
  expect(store.state.hasOlderHistory).toBe(true)
})

const historicalFixture = {
  snapshot: {
    schema: 'capstone-thread-snapshot/1', thread_id: 'thr_demo_39',
    run: { run_id: 'run_001', state: 'open' }, active_model_context: context,
    active_grid_page_id: 'page_ieee39', current_attempt: {
      turn_id: 'turn_004', attempt_id: 'attempt_004a', phase: 'running',
      target_model_context_id: 'ctx_ieee39_7',
    }, last_event_seq: 180, base_event_seq: 180,
  },
  events: {
    schema: 'capstone-thread-events/1', thread_id: 'thr_demo_39',
    after_event_seq: 180, next_event_seq: 183, has_more: false,
    events: [
      {
        event_id: 'evt_181', event_seq: 181, event_type: 'grid_page_registered', event_version: 1,
        thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:01Z',
        visibility: 'public', payload: { grid_page_id: 'page_scigrid_2' },
      },
      {
        event_id: 'evt_182', event_seq: 182, event_type: 'grid_page_viewed', event_version: 1,
        thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:02Z',
        visibility: 'public', payload: { grid_page_id: 'page_scigrid_2', view_only: true },
      },
      {
        event_id: 'evt_183', event_seq: 183, event_type: 'attempt_progress', event_version: 1,
        thread_id: 'thr_demo_39', run_id: 'run_001', turn_id: 'turn_004', attempt_id: 'attempt_004a',
        model_context_id: 'ctx_ieee39_7', selection_revision: 'sel_2', occurred_at: '2026-09-30T00:00:03Z',
        visibility: 'public', payload: { phase: 'running' },
      },
    ],
  },
  assertions: { transport_state: 'live' },
}

const dynamicDiagram = {
  ...sampleDiagramView.diagram,
  model: { id: 'ieee39', revision: '7', source: 'pypsamodelctl' },
}
const dynamicLayer = {
  ...sampleDiagramView.layer,
  model_revision: '7',
}

it.each(['valid', 'wrong-context', 'wrong-revision', 'private', 'missing-flag'] as const)(
  'clears only an explicit matching last-model close before snapshot refresh: %s', async variant => {
    const events = [
      { ...conversationalEvent(1, 'network_diagram', 1), payload: { diagram: dynamicDiagram } },
      { ...conversationalEvent(2, 'network_layer', 1), payload: { ordinal: 1, layer: dynamicLayer } },
    ]
    const fixture = { ...idleFixture, snapshot: { ...idleFixture.snapshot,
      schema: 'capstone-thread-snapshot/2', minimum_protocol_version: 2,
      selected_model_context_id: context.id, session_type: 'enterprise-research', works: [], task_context: null,
      last_event_seq: 2 }, events: { ...idleFixture.events, next_event_seq: 2, events } }
    const close = parseEventEnvelope({ event_id: 'evt_close', event_seq: 3, event_type: 'model_workspace_changed',
      event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001',
      occurred_at: '2026-10-26T00:00:00Z', visibility: variant === 'private' ? 'diagnostic' : 'public',
      payload: { model_context_cleared: variant !== 'missing-flag', current_model_name: null,
        previous_context: { ...context, ...(variant === 'wrong-context' ? { id: 'ctx_other' } : {}),
          ...(variant === 'wrong-revision' ? { model_revision: '8' } : {}) } } })
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(fixture),
      streamEvents: async function* () { yield close },
    }), undefined, { protocolVersion: '2' })
    await store.load('thr_demo_39')
    const historicalView = store.state.gridPages[0].networkView
    expect(historicalView).toBeTruthy()
    vi.spyOn(store, 'refreshWorkSnapshot').mockResolvedValue(undefined)
    await store.consumeEvents()
    expect(store.state.eventSeq).toBe(3)
    expect(store.state.workSnapshot?.modelContext?.id ?? null).toBe(variant === 'valid' ? null : context.id)
    expect(store.state.snapshot?.activeModelContext.id ?? null).toBe(variant === 'valid' ? null : context.id)
    if (variant === 'valid') {
      expect(store.state.workSnapshot?.selectedModelContextId).toBeNull()
      expect(store.state.workSnapshot?.toDocument().active_grid_page_id).toBeNull()
      expect(store.state.networkView).toBeNull()
      expect(store.state.viewedGridPageId).toBeNull()
      expect(store.state.gridPages[0].networkView).toBe(historicalView)
      store.viewGridPage(store.state.gridPages[0].pageId)
      expect(store.state.gridPages[0].context.id).toBe(context.id)
    }
  })

it('shares immutable geometry between repeated instructions while retaining every event and task', async () => {
  const events = [1, 2, 3, 4].map((seq) => ({
    event_id: `evt_${seq}`, event_seq: seq,
    event_type: seq % 2 ? 'network_diagram' : 'network_layer', event_version: 1,
    thread_id: 'thr_demo_39', run_id: 'run_001', attempt_id: seq < 3 ? 'attempt_a' : 'attempt_b',
    model_context_id: context.id, occurred_at: '2026-09-30T00:00:00Z', visibility: 'public',
    payload: seq % 2 ? { diagram: structuredClone(dynamicDiagram) } : { ordinal: 1, layer: dynamicLayer },
  }))
  const fixture = { ...idleFixture, snapshot: { ...idleFixture.snapshot, last_event_seq: 4 },
    events: { ...idleFixture.events, next_event_seq: 4, events } }
  const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))
  await store.load('thr_demo_39')
  expect(store.publicEvents).toHaveLength(4)
  expect(store.networkTasks).toHaveLength(2)
  expect(store.networkTasks.every(task=>task.presentationSource==='admitted_layer')).toBe(true)
  expect(store.networkTasks[0].view.diagram).toBe(store.networkTasks[1].view.diagram)
  const diagrams = store.publicEvents.filter((event) => event.eventType === 'network_diagram')
  expect(diagrams[0].payload.diagram).toBe(diagrams[1].payload.diagram)
})

function command(): ThreadCommand {
  return {
    schema: 'capstone-command/1', command_id: 'cmd_1', idempotency_key: 'idem_1',
    thread_id: 'thr_demo_39', run_id: 'run_001', kind: 'cancel_live_attempt',
    expected_event_seq: 0, payload: { attempt_id: 'attempt_004a' },
  }
}

it('preserves the unresolved exact request when the pending receipt budget is full',async()=>{
  initializeApplicationCapacity({receipt_count:1})
  const sendCommand=vi.fn().mockRejectedValue(new TypeError('response lost'))
  const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(idleFixture),sendCommand}))
  await store.load('thr_demo_39')
  const first=command()
  await expect(store.dispatch(first)).rejects.toThrow('response lost')
  await store.load('thr_demo_39')
  await expect(store.dispatch({...first,command_id:'cmd_other',idempotency_key:'idem_other'})).rejects.toThrow('previous command receipt is unresolved')
  expect(store.state.pendingCommands.map(item=>item.command)).toEqual([first])
  expect(sendCommand).toHaveBeenCalledTimes(1)
})

describe('ThreadProjectionStore', () => {
  it('shares an in-flight request only for the exact command and reuses its final receipt', async () => {
    const transport=createFixtureTransport(idleFixture)
    const sendCommand=vi.fn(transport.sendCommand)
    const store=new ThreadProjectionStore(new CapstoneThreadClient({...transport,sendCommand}))
    await store.load('thr_demo_39')
    const first=store.dispatch(command())
    const duplicate=store.dispatch(command())
    await expect(store.dispatch({...command(),payload:{attempt_id:'other'}})).rejects.toThrow('already bound')
    const receipt=await first
    expect((await duplicate).toDocument()).toEqual(receipt.toDocument())
    expect((await store.dispatch(command())).toDocument()).toEqual(receipt.toDocument())
    expect(sendCommand).toHaveBeenCalledTimes(1)
  })

  it('retains a provisional receipt across refresh until the exact retry resolves', async () => {
    const transport=createFixtureTransport(idleFixture)
    const sendCommand=vi.fn(transport.sendCommand)
    sendCommand.mockResolvedValueOnce({...await transport.sendCommand(command()) as object,status:'pending'})
    const client=new CapstoneThreadClient({...transport,sendCommand})
    const store=new ThreadProjectionStore(client,'pending-refresh')
    await store.load('thr_demo_39')
    await expect(store.dispatch(command())).resolves.toMatchObject({status:'pending'})
    const refreshed=new ThreadProjectionStore(client,'pending-refresh')
    await refreshed.load('thr_demo_39')
    expect(refreshed.state.pendingCommands).toEqual([{command:command()}])
    await expect(refreshed.dispatch({...command(),idempotency_key:'idem_other'})).rejects.toThrow('unresolved')
    await expect(refreshed.dispatch(command())).resolves.toMatchObject({status:'accepted'})
    expect(sendCommand).toHaveBeenCalledTimes(2)
    expect(sessionStorage.getItem('pending-refresh.commands')).toBeNull()
  })

  it('rejects a receipt for a different run and retains the request for verification', async () => {
    const transport=createFixtureTransport(idleFixture)
    const sendCommand=vi.fn(transport.sendCommand)
    sendCommand.mockResolvedValueOnce({...await transport.sendCommand(command()) as object,run_id:'run_other'})
    const store=new ThreadProjectionStore(new CapstoneThreadClient({...transport,sendCommand}))
    await store.load('thr_demo_39')
    await expect(store.dispatch(command())).rejects.toThrow('receipt run')
    expect(store.state.pendingCommands).toEqual([{command:command()}])
  })
  it('preserves the loaded snapshot and cursor when a newer server requires an upgrade', async () => {
    let reads = 0
    const sendCommand = vi.fn()
    const store = new ThreadProjectionStore(new CapstoneThreadClient({
      ...createFixtureTransport(idleFixture), sendCommand,
      getSnapshot: async () => {
        if (++reads === 1) return idleFixture.snapshot
        throw new ThreadTransportError(409, '版本不兼容', { error: 'protocol_upgrade_required' })
      },
    }))
    await store.load('thr_demo_39')
    const snapshot = store.state.snapshot
    const cursor = store.state.eventSeq
    await expect(store.load('thr_demo_39')).rejects.toThrow('版本')
    expect(store.state.snapshot).toBe(snapshot)
    expect(store.state.eventSeq).toBe(cursor)
    expect(sendCommand).not.toHaveBeenCalled()
  })
  it('keeps the same Thread snapshot visible while reconnecting', async () => {
    let finish!: (value: unknown) => void
    let loads = 0
    const store = new ThreadProjectionStore(new CapstoneThreadClient({
      ...createFixtureTransport(idleFixture),
      getSnapshot: async () => ++loads === 1 ? idleFixture.snapshot : new Promise((resolve) => { finish = resolve }),
    }))
    await store.load('thr_demo_39')
    const snapshot = store.state.snapshot
    const reconnect = store.load('thr_demo_39')
    expect(store.state.snapshot).toBe(snapshot)
    expect(store.state.connection).toBe('connecting')
    finish(idleFixture.snapshot)
    await reconnect
  })

  it('keeps an accepted receipt when its subsequent event read fails', async () => {
    const store = new ThreadProjectionStore(new CapstoneThreadClient({
      ...createFixtureTransport(idleFixture),
      readEvents: async () => { throw new Error('event connection lost') },
    }))
    await store.load('thr_demo_39')
    await expect(store.dispatch(command())).resolves.toMatchObject({ status: 'accepted' })
    expect(store.state.pendingCommands[0].receipt?.status).toBe('accepted')
    expect(store.state.connection).toBe('reconnecting')
  })

  it('blocks a fresh command while a previous receipt is unknown but permits its exact replay', async () => {
    let sends = 0
    const transport = createFixtureTransport(idleFixture)
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport,
      sendCommand: async (value) => {
        if (++sends === 1) throw new Error('receipt lost')
        return transport.sendCommand(value)
      },
    }))
    await store.load('thr_demo_39')
    await expect(store.dispatch(command())).rejects.toThrow('receipt lost')
    await store.load('thr_demo_39')
    await expect(store.dispatch({ ...command(), command_id: 'cmd_new', idempotency_key: 'idem_new' }))
      .rejects.toThrow('previous command receipt is unresolved')
    expect(sends).toBe(1)
    await expect(store.dispatch(command())).resolves.toMatchObject({ status: 'accepted' })
    expect(store.state.pendingCommands).toHaveLength(1)
  })
  it('numbers instructions without counting cancellations and preserves retry numbering', () => {
    const events = [
      ['send_auto', 'attempt_a', 'turn_a', {}],
      ['cancel_live_attempt', 'attempt_a', 'turn_a', {}],
      ['send_professional', 'attempt_b', 'turn_b', {}],
      ['retry_new_attempt', 'attempt_retry', 'turn_b', { retry_of: 'attempt_b' }],
    ].map(([kind, attempt_id, turn_id, payload], index) => parseEventEnvelope({
      event_id: `evt_number_${index}`, event_seq: index + 1, event_type: 'command_accepted', event_version: 1,
      thread_id: 'thr_demo_39', run_id: 'run_001', attempt_id, turn_id,
      occurred_at: '2026-10-05T00:00:00Z', visibility: 'public', payload: { kind, payload },
    }))
    expect(instructionOrdinal(events, 'attempt_a')).toBe(1)
    expect(instructionOrdinal(events, 'attempt_b')).toBe(2)
    expect(instructionOrdinal(events, 'attempt_retry')).toBe(2)
  })
  it('retains each instruction layer separately and restores it from history', async () => {
    const diagram = { ...dynamicDiagram, coordinate_system: 'schematic' }
    const rawEvents = [
      ['network_diagram', 'attempt_flow', { diagram }],
      ['network_layer', 'attempt_flow', { ordinal: 1, layer: { ...dynamicLayer, focus_ids: ['line:1'], overlay: { metric: 'loading_percent', unit: '%', source_ref: `result:sha256:${'c'.repeat(64)}`, values: [{ id: 'line:1', value: 42 }] } } }],
      ['attempt_completed', 'attempt_flow', { result_refs: [`result:sha256:${'c'.repeat(64)}`] }],
      ['network_diagram', 'attempt_rank', { diagram }],
      ['network_layer', 'attempt_rank', { ordinal: 1, layer: { ...dynamicLayer, focus_ids: ['line:1'], overlay: null } }],
    ].map(([event_type, attempt_id, payload], index) => ({ event_id: `evt_task_${index}`, event_seq: index + 1,
      event_type, attempt_id, payload, event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001',
      model_context_id: context.id, occurred_at: '2026-10-05T00:00:00Z', visibility: 'public' }))
    const fixture = { ...structuredClone(idleFixture), snapshot: { ...idleFixture.snapshot, last_event_seq: rawEvents.length },
      events: { ...idleFixture.events, next_event_seq: rawEvents.length, events: rawEvents } }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))
    await store.load('thr_demo_39')
    expect(store.networkTasks.map((task) => task.attemptId)).toEqual(['attempt_flow', 'attempt_rank'])
    expect(store.networkTasks[0].view.layer.overlay).not.toBeNull()
    expect(store.networkTasks[1].view.layer.overlay).toBeNull()
    expect(store.state.networkView).toEqual(store.networkTasks[1].view)
    await store.load('thr_demo_39')
    expect(store.networkTasks.map((task) => task.attemptId)).toEqual(['attempt_flow', 'attempt_rank'])
  })

  it.each(['event', 'failure'])('ignores a superseded stream %s after a newer load', async (outcome) => {
    let release!: () => void
    const gate = new Promise<void>((resolve) => { release = resolve })
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(structuredClone(idleFixture)),
      streamEvents: async function* () {
        await gate
        if (outcome === 'failure') throw new Error('old stream failed')
        yield parseEventEnvelope({ event_id: 'evt_old', event_seq: 1, event_type: 'assistant_text_delta',
          event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-10-05T00:00:00Z',
          visibility: 'public', payload: { text: 'superseded' } })
      },
    }))
    await store.load('thr_demo_39')
    const oldStream = store.consumeEvents()
    await store.load('thr_demo_39')
    release()
    await oldStream
    expect(store.state.connection).toBe('live')
    expect(store.state.eventSeq).toBe(0)
    expect(store.publicEvents).toEqual([])
  })

  it('ignores an old catch-up failure after a newer load', async () => {
    const transport = createFixtureTransport(structuredClone(idleFixture))
    let reject!: (error: Error) => void
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport,
      readEvents: async () => new Promise((_resolve, fail) => { reject = fail }),
    }))
    await store.load('thr_demo_39')
    const oldRead = store.catchUp()
    await store.load('thr_demo_39')
    reject(new Error('old event request failed'))
    await oldRead.catch(() => {})
    expect(store.state.connection).toBe('live')
  })

  it('does not let an older load erase events admitted after the latest load', async () => {
    const transport = createFixtureTransport(structuredClone(idleFixture))
    let release!: (snapshot: unknown) => void
    let calls = 0
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport,
      getSnapshot: async () => ++calls === 1 ? new Promise((resolve) => { release = resolve }) : idleFixture.snapshot,
    }))
    const oldLoad = store.load('thr_demo_39')
    await store.load('thr_demo_39')
    await store.dispatch({ ...command(), kind: 'send_auto', payload: { text: '有哪些 PyPSA 的电网模型？' } })
    const admittedCursor = store.state.eventSeq
    const admittedEvents = [...store.publicEvents]
    expect(admittedCursor).toBeGreaterThan(0)
    release(idleFixture.snapshot)
    await oldLoad
    expect(store.state.eventSeq).toBe(admittedCursor)
    expect(store.publicEvents).toEqual(admittedEvents)
  })

  it('ignores a failed superseded load after the latest projection becomes live', async () => {
    const transport = createFixtureTransport(structuredClone(idleFixture))
    let reject!: (error: Error) => void
    let calls = 0
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...transport,
      getSnapshot: async () => ++calls === 1 ? new Promise((_resolve, fail) => { reject = fail }) : idleFixture.snapshot,
    }))
    const oldLoad = store.load('thr_demo_39')
    await store.load('thr_demo_39')
    reject(new Error('old request failed'))
    await oldLoad
    expect(store.state.connection).toBe('live')
    expect(store.state.snapshot?.threadId).toBe('thr_demo_39')
  })

  it('does not duplicate events or regress the cursor when catch-up overlaps SSE delivery', async () => {
    const events = [1, 2].map((sequence) => parseEventEnvelope({ event_id: `evt_${sequence}`, event_seq: sequence, event_type: 'assistant_text_delta', event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-10-05T00:00:00Z', visibility: 'public', payload: { text: `${sequence}` } }))
    let finishRead: ((value: unknown) => void) | undefined
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture),
      readEvents: async () => new Promise((resolve) => { finishRead = resolve }),
      streamEvents: async function* () { yield* events },
    }))
    await store.load('thr_demo_39')
    const read = store.catchUp()
    await store.consumeEvents()
    finishRead!({ schema: 'capstone-thread-events/1', thread_id: 'thr_demo_39', after_event_seq: 0, next_event_seq: 1, has_more: false, events: [{ event_id: 'evt_1', event_seq: 1, event_type: 'assistant_text_delta', event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-10-05T00:00:00Z', visibility: 'public', payload: { text: '1' } }] })
    await expect(read).resolves.toBeTruthy()
    expect(store.state.eventSeq).toBe(2)
    expect(store.publicEvents).toHaveLength(2)
  })
  it.each(['model_context_activated', 'model_context_reopened'])('restores the exact previous live diagram after failed %s and on reload', async (changeType) => {
    const nextContext = { ...context, id: 'ctx_next', ...(changeType === 'model_context_activated' ? { model_id: 'pypsa39', implementation_family: 'pypsa' } : {}) }
    const failedDiagram = { ...dynamicDiagram, model: { ...dynamicDiagram.model, id: nextContext.model_id }, ref: `diagram:sha256:${'c'.repeat(64)}` }
    const events = [
      ['network_diagram', context.id, { diagram: dynamicDiagram }],
      ['network_layer', context.id, { ordinal: 1, layer: dynamicLayer }],
      [changeType, nextContext.id, { model_context: nextContext, previous_context: context, active_grid_page_id: changeType === 'model_context_activated' ? 'page_pypsa39' : 'page_ieee39', previous_grid_page_id: 'page_ieee39' }],
      ['network_diagram', nextContext.id, { diagram: failedDiagram }],
      ['network_layer', nextContext.id, { ordinal: 1, layer: { ...dynamicLayer, diagram_ref: failedDiagram.ref, focus_ids: [] } }],
      ['model_context_reverted', context.id, { restored_context: context, restored_grid_page_id: 'page_ieee39' }],
    ].map(([event_type, model_context_id, payload], index) => ({
      event_id: `evt_${index + 1}`, event_seq: index + 1, event_type, event_version: 1, model_context_id,
      thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-10-05T00:00:00Z', visibility: 'public', payload,
    }))
    const transport = { ...createFixtureTransport(idleFixture),
      streamEvents: async function* () { for (const event of events) yield parseEventEnvelope(event) },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(transport))
    await store.load('thr_demo_39')
    await store.consumeEvents()
    expect(store.state.snapshot?.activeModelContext.id).toBe(context.id)
    expect(store.state.networkView?.diagram.model.id).toBe('ieee39')
    expect(store.state.networkView?.diagram.ref).toBe(dynamicDiagram.ref)
    expect(store.state.networkView?.layer.focus_ids).toEqual(dynamicLayer.focus_ids)
    const restored = store.state.networkView
    const replay = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport({ ...idleFixture,
      snapshot: { ...idleFixture.snapshot, last_event_seq: events.length },
      events: { ...idleFixture.events, next_event_seq: events.length, events },
    })))
    await replay.load('thr_demo_39')
    expect(replay.state.networkView).toEqual(restored)
  })
  it('restores model pages and their own context-bound network views from typed history', async () => {
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(historyFixture())))
    await store.load('thr_history')

    expect(store.state.gridPages.map((page) => page.pageId)).toEqual(['page_ctx_ieee_old', 'page_regional-six-bus', 'page_ieee39'])
    expect(store.state.gridPages.find((page) => page.context.id === historyContexts.initial.id)?.networkView?.diagram.model.id).toBe('ieee39')
    const historical = store.state.gridPages.find((page) => page.pageId === 'page_regional-six-bus')!
    expect(historical.context.id).toBe(historyContexts.historical.id)
    expect(historical.networkView?.diagram.model).toMatchObject({ id: 'regional-six-bus', revision: historyContexts.historical.model_revision })
    expect(store.state.networkView?.diagram.model).toMatchObject({ id: 'ieee39', revision: historyContexts.active.model_revision })
    const before = store.state.snapshot?.toDocument()
    store.viewGridPage(historical.pageId)
    expect(store.state.snapshot?.toDocument()).toEqual(before)
    expect(store.state.pendingCommands).toEqual([])
    await store.load('thr_history')
    expect(store.state.viewedGridPageId).toBe(historical.pageId)
    expect(store.state.gridPages.find((page) => page.pageId === historical.pageId)?.networkView).toEqual(historical.networkView)
  })

  it('leaves a historical page unavailable when only another context has a diagram', async () => {
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(historyFixture(false))))
    await store.load('thr_history')

    expect(store.state.gridPages.find((page) => page.pageId === 'page_regional-six-bus')?.networkView).toBeNull()
    expect(store.state.networkView?.diagram.model.id).toBe('ieee39')
  })

  it('restores a closed model baseline from its exact Context without activating it', async () => {
    const historical = historyContexts.historical
    const snapshotBefore = structuredClone(idleFixture.snapshot)
    const diagram = { ...sampleDiagramView.diagram, model: { id: historical.model_id, revision: historical.model_revision, source: 'pypsamodelctl' } }
    const readNetworkEvents = vi.fn(async (_threadId: string, _signal?: AbortSignal, contextId?: string) => {
      if (!contextId) return { schema: 'capstone-thread-network-events/1', thread_id: 'thr_demo_39', model_context_id: context.id, events: [] }
      expect(contextId).toBe(historical.id)
      return { schema: 'capstone-thread-network-events/1', thread_id: 'thr_demo_39', model_context_id: historical.id,
        model_context: historical, events: [{ event_id: 'evt_closed_diagram', event_seq: 1, event_type: 'network_diagram', event_version: 1,
          thread_id: 'thr_demo_39', run_id: 'run_001', model_context_id: historical.id, occurred_at: '2026-10-08T00:00:00Z', visibility: 'public', payload: { diagram } },
          { event_id:'evt_unrelated_later',event_seq:99,event_type:'attempt_completed',event_version:1,
            thread_id:'thr_demo_39',run_id:'run_001',model_context_id:historical.id,attempt_id:'attempt_unrelated',occurred_at:'2026-10-08T00:00:02Z',visibility:'public',payload:{} }] }
    })
    const store = new ThreadProjectionStore(new CapstoneThreadClient({ ...createFixtureTransport(idleFixture), readNetworkEvents }))
    await store.load('thr_demo_39')
    const pageId = await store.restoreHistoricalNetwork(historical.id, 'attempt_closed')
    expect(pageId).toBe(`page_${historical.id}`)
    expect(store.state.snapshot?.toDocument()).toEqual({ ...snapshotBefore, runtime_mode: 'capstone' })
    expect(store.networkTasks.find((task) => task.attemptId === 'attempt_closed')?.view.diagram.model.revision).toBe(historical.model_revision)
    expect(store.networkTasks.find(task=>task.attemptId==='attempt_closed')).toMatchObject({eventSeq:1,presentationSource:'historical_baseline'})
    expect(store.state.pendingCommands).toEqual([])
  })

  it('does not reuse an earlier diagram when a historical model was reopened at the same revision', async () => {
    const fixture = historyFixture()
    const document = fixture.events as { events: Record<string, unknown>[]; next_event_seq: number }
    const nextContext = { ...historyContexts.historical, id: 'ctx_regional_reopened' }
    const switchIndex = document.events.findIndex((event) =>
      event.event_type === 'model_context_activated' && event.model_context_id === historyContexts.active.id)
    const switchEvent = document.events[switchIndex]
    const switchPayload = switchEvent.payload as Record<string, unknown>
    switchPayload.previous_context = nextContext
    document.events.splice(switchIndex, 0, {
      ...switchEvent, event_type: 'model_context_reopened', model_context_id: nextContext.id,
      payload: { model_context: nextContext, previous_context: historyContexts.historical,
        active_grid_page_id: 'page_regional-six-bus', previous_grid_page_id: 'page_regional-six-bus', reason: 'explicit_reopen' },
    })
    document.events.forEach((event, index) => Object.assign(event, { event_seq: index + 1, event_id: `evt_${index + 1}` }))
    document.next_event_seq = document.events.length
    const snapshotDocument = fixture.snapshot as Record<string, unknown>
    snapshotDocument.last_event_seq = document.events.length
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))
    await store.load('thr_history')

    expect(store.state.gridPages).toHaveLength(4)
    expect(store.state.gridPages.find((page) => page.context.id === historyContexts.historical.id)?.networkView?.diagram.model.id).toBe('regional-six-bus')
    const historical = store.state.gridPages.find((page) => page.pageId === 'page_regional-six-bus')!
    expect(historical.context.id).toBe(nextContext.id)
    expect(historical.networkView).toBeNull()
    expect(store.state.networkView?.diagram.model.id).toBe('ieee39')
  })

  it('adds newly activated pages during live catch-up without moving a selected historical page', async () => {
    const fixture = historyFixture()
    const cursor = (fixture.snapshot as { last_event_seq: number }).last_event_seq
    const nextContext = { ...historyContexts.historical, id: 'ctx_pypsa39', model_id: 'pypsa39' }
    const store = new ThreadProjectionStore(new CapstoneThreadClient({
      ...createFixtureTransport(fixture),
      streamEvents: async function* () {
        yield parseEventEnvelope({
          event_id: `evt_${cursor + 1}`, event_seq: cursor + 1, event_type: 'model_context_activated', event_version: 1,
          thread_id: 'thr_history', run_id: 'run_history', model_context_id: nextContext.id,
          occurred_at: '2026-10-05T00:00:01Z', visibility: 'public',
          payload: { model_context: nextContext, previous_context: historyContexts.active,
            active_grid_page_id: 'page_pypsa39', previous_grid_page_id: 'page_ieee39' },
        })
      },
    }))
    await store.load('thr_history')
    store.viewGridPage('page_regional-six-bus')
    const historical = store.state.gridPages.find((page) => page.pageId === 'page_regional-six-bus')
    await store.consumeEvents()

    expect(store.state.viewedGridPageId).toBe('page_regional-six-bus')
    expect(store.state.snapshot?.activeModelContext.id).toBe(nextContext.id)
    expect(store.state.gridPages.map((page) => page.pageId)).toEqual(['page_ctx_ieee_old', 'page_regional-six-bus', 'page_ieee39', 'page_pypsa39'])
    expect(store.state.gridPages.find((page) => page.pageId === 'page_regional-six-bus')).toEqual(historical)
    expect(store.state.networkView).toBeNull()
  })

  it('loads a verified snapshot and initializes the live page', async () => {
    const transport = createFixtureTransport(idleFixture)
    const store = new ThreadProjectionStore(new CapstoneThreadClient(transport))

    await store.load('thr_demo_39')

    expect(store.state.connection).toBe('live')
    expect(store.state.eventSeq).toBe(0)
    expect(store.state.viewedGridPageId).toBe('page_ieee39')
    expect(store.state.resyncRequired).toBe(false)
    expect(store.state.catalog).toEqual({ models: [], profiles: [] })
  })

  it('restores public history from the snapshot cursor when a Thread is reloaded', async () => {
    const fixture = {
      ...idleFixture,
      snapshot: { ...idleFixture.snapshot, last_event_seq: 1 },
      events: {
        ...idleFixture.events,
        next_event_seq: 1,
        events: [{
          event_id: 'evt_1', event_seq: 1, event_type: 'assistant_text_delta', event_version: 1,
          thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:01Z',
          visibility: 'public', payload: { text: '历史回答' },
        }],
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))

    await store.load('thr_demo_39')
    expect(store.publicEvents.map((event) => event.eventSeq)).toEqual([1])
    await store.load('thr_demo_39')

    expect(store.publicEvents.map((event) => event.payload.text)).toEqual(['历史回答'])
  })

  it('restores the captured cursor when the history page also contains a later event', async () => {
    const laterEventTransport: ThreadTransport = {
      getSnapshot: vi.fn().mockResolvedValue({ ...idleFixture.snapshot, last_event_seq: 1 }),
      readEvents: vi.fn().mockResolvedValue({
        ...idleFixture.events,
        next_event_seq: 2,
        events: [
          {
            event_id: 'evt_1', event_seq: 1, event_type: 'assistant_text_delta', event_version: 1,
            thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:01Z',
            visibility: 'public', payload: { text: '已捕获' },
          },
          {
            event_id: 'evt_2', event_seq: 2, event_type: 'assistant_text_delta', event_version: 1,
            thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:02Z',
            visibility: 'public', payload: { text: '快照之后追加' },
          },
        ],
      }),
      sendCommand: vi.fn(),
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(laterEventTransport))

    await expect(store.load('thr_demo_39')).resolves.toBeUndefined()
    expect(store.state.eventSeq).toBe(1)
    expect(store.publicEvents.map((event) => event.payload.text)).toEqual(['已捕获'])
  })

  it('catches up contiguously without changing the local historical page', async () => {
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(historicalFixture)))
    await store.load('thr_demo_39')
    store.viewGridPage('page_scigrid_2')

    await store.catchUp()

    expect(store.state.eventSeq).toBe(183)
    expect(store.state.viewedGridPageId).toBe('page_scigrid_2')
    expect(store.state.snapshot?.activeGridPageId).toBe('page_ieee39')
  })

  it('enters resync_required and does not advance on an event gap', async () => {
    const gapTransport: ThreadTransport = {
      getSnapshot: vi.fn().mockResolvedValue(idleFixture.snapshot),
      readEvents: vi.fn().mockResolvedValue({
        ...idleFixture.events,
        after_event_seq: 0,
        next_event_seq: 2,
        events: [{
          event_id: 'evt_2', event_seq: 2, event_type: 'command_accepted', event_version: 1,
          thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:01Z',
          visibility: 'public', payload: {},
        }],
      }),
      sendCommand: vi.fn(),
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(gapTransport))
    await store.load('thr_demo_39')

    await expect(store.catchUp()).rejects.toThrow('contiguous')
    expect(store.state.eventSeq).toBe(0)
    expect(store.state.connection).toBe('resync_required')
    expect(store.state.resyncRequired).toBe(true)
  })

  it('reconciles retries under one idempotency key', async () => {
    const transport = createFixtureTransport(idleFixture)
    const store = new ThreadProjectionStore(new CapstoneThreadClient(transport))
    await store.load('thr_demo_39')

    await store.dispatch(command())
    await store.dispatch(command())

    expect(store.state.pendingCommands).toHaveLength(1)
    expect(store.state.pendingCommands[0]).toMatchObject({
      command: { command_id: 'cmd_1', idempotency_key: 'idem_1' },
      receipt: { commandId: 'cmd_1', idempotencyKey: 'idem_1', status: 'accepted' },
    })
  })

  it('rejects a changed command that reuses an existing idempotency key', async () => {
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(idleFixture)))
    await store.load('thr_demo_39')
    await store.dispatch(command())

    await expect(store.dispatch({ ...command(), payload: { attempt_id: 'attempt_other' } }))
      .rejects.toThrow('idempotency key is already bound')
  })

  it('preserves the transport recovery gate from a fixture', async () => {
    const fixture = { ...idleFixture, assertions: { transport_state: 'resync_required' } }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(createFixtureTransport(fixture)))

    await store.load('thr_demo_39')

    expect(store.state.connection).toBe('resync_required')
    expect(store.state.resyncRequired).toBe(true)
    await expect(store.catchUp()).rejects.toThrow('resync_required')
  })

  it('projects streamed Attempt lifecycle events into the shared snapshot', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        yield {
          eventId: 'evt_1', eventSeq: 1, eventType: 'command_accepted', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:01Z', visibility: 'public' as const, payload: {},
        }
        yield {
          eventId: 'evt_2', eventSeq: 2, eventType: 'attempt_started', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:02Z', visibility: 'public' as const, payload: {},
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')

    await store.consumeEvents()

    expect(store.state.eventSeq).toBe(2)
    expect(store.state.snapshot?.currentAttempt).toMatchObject({ attemptId: 'attempt_1', phase: 'running' })
  })

  it.each([false, true])('adopts admitted result projections from a completed Attempt event (parts=%s)', async (parts) => {
    const projection = {
      schema: 'capstone-result-projection/1.0', result_id: 'result_projection_1',
      result_ref: `result:sha256:${'a'.repeat(64)}`, evidence_refs: [`evidence:sha256:${'b'.repeat(64)}`],
      thread_id: 'thr_demo_39', run_id: 'run_001', turn_id: 'turn_1', attempt_id: 'attempt_1',
      model_context_id: 'ctx_ieee39_7', model_id: 'ieee39', model_revision: `revision:sha256:${'c'.repeat(64)}`,
      source: { capability_id: 'analysis.powerflow.ac.run', domain_pack_id: 'pandapower-static-analysis', implementation_family: 'pandapower' },
      status: 'completed', summary: [], tables: [], element_refs: [], overlay: null,
    }
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        const data = JSON.stringify(projection)
        const identity = {
          eventVersion: 1, threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:01Z', visibility: 'public' as const,
        }
        if (parts) {
          for (let index = 0; index < 2; index++) yield {
            ...identity, eventId: `evt_part_${index}`, eventSeq: index + 1, eventType: 'result_projection_part',
            payload: { result_id: projection.result_id, part_index: index, parts: 2,
              data: index === 0 ? data.slice(0, 100) : data.slice(100) },
          }
        }
        yield {
          eventId: 'evt_1', eventSeq: parts ? 3 : 1, eventType: 'attempt_completed', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:01Z', visibility: 'public' as const,
          payload: parts ? { result_projection_manifest: [{ result_id: projection.result_id, parts: 2 }],
            result_refs: [projection.result_ref], evidence_refs: projection.evidence_refs,
            admission: { mode: 'authority_backed', assurance: 'lineage_verified' } } : { result_projections: [projection] },
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')
    await store.consumeEvents()

    expect(store.state.snapshot?.resultProjections?.map((item) => item.resultId)).toEqual(['result_projection_1'])
  })

  it('replays a matching diagram and layer into the current model view', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        yield {
          eventId: 'evt_1', eventSeq: 1, eventType: 'network_diagram', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:01Z', visibility: 'public' as const,
          payload: { diagram: dynamicDiagram },
        }
        yield {
          eventId: 'evt_2', eventSeq: 2, eventType: 'network_layer', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', turnId: 'turn_1', attemptId: 'attempt_1',
          modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:02Z', visibility: 'public' as const,
          payload: { ordinal: 1, layer: dynamicLayer },
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')
    await store.consumeEvents()

    expect(store.state.networkView?.diagram.model.revision).toBe('7')
    expect(store.state.networkView?.layer.diagram_ref).toBe(store.state.networkView?.diagram.ref)
  })

  it('does not reuse a prior context diagram after a model switch', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        yield {
          eventId: 'evt_1', eventSeq: 1, eventType: 'network_diagram', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_ieee39_7',
          occurredAt: '2026-09-30T00:00:01Z', visibility: 'public' as const,
          payload: { diagram: dynamicDiagram },
        }
        yield {
          eventId: 'evt_2', eventSeq: 2, eventType: 'network_layer', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_ieee39_7',
          occurredAt: '2026-09-30T00:00:02Z', visibility: 'public' as const,
          payload: { ordinal: 1, layer: dynamicLayer },
        }
        yield {
          eventId: 'evt_3', eventSeq: 3, eventType: 'model_context_reopened', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_pypsa_1',
          selectionRevision: 'sel_0', occurredAt: '2026-09-30T00:00:03Z', visibility: 'public' as const,
          payload: {
            model_context: {
              id: 'ctx_pypsa_1', model_id: 'regional-six-bus', model_revision: 'revision:sha256:bbbb',
              implementation_family: 'pypsa', selection_revision: 'sel_0',
            }, active_grid_page_id: 'page_regional_six_bus', reason: 'explicit_reopen',
          },
        }
        yield {
          eventId: 'evt_4', eventSeq: 4, eventType: 'network_diagram', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_ieee39_7',
          occurredAt: '2026-09-30T00:00:04Z', visibility: 'public' as const,
          payload: { diagram: dynamicDiagram },
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')
    await store.consumeEvents()

    expect(store.state.snapshot?.activeModelContext.modelId).toBe('regional-six-bus')
    expect(store.state.networkView).toBeNull()
  })

  it('records public events and notifies the workspace projection subscriber', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        yield {
          eventId: 'evt_1', eventSeq: 1, eventType: 'assistant_text_delta', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', occurredAt: '2026-09-30T00:00:01Z',
          visibility: 'public' as const, payload: { text: 'ready' },
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    let updates = 0
    store.subscribe(() => { updates += 1 })
    await store.load('thr_demo_39')
    await store.consumeEvents()

    expect(store.publicEvents.map((event) => event.eventSeq)).toEqual([1])
    expect(updates).toBeGreaterThanOrEqual(2)
  })

  it('keeps a transient stream failure reconnectable instead of requiring resync', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        throw new Error('socket closed')
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')

    await expect(store.consumeEvents()).rejects.toThrow('socket closed')
    expect(store.state.connection).toBe('reconnecting')
    expect(store.state.resyncRequired).toBe(false)
    const snapshot=store.state.snapshot
    await store.catchUp()
    expect(store.state.connection).toBe('live')
    expect(store.state.snapshot).toBe(snapshot)
  })

  it('projects a model context switch and clears its staged state', async () => {
    const streamTransport: ThreadTransport = {
      ...createFixtureTransport(idleFixture),
      streamEvents: async function* () {
        yield {
          eventId: 'evt_1', eventSeq: 1, eventType: 'command_accepted', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', occurredAt: '2026-09-30T00:00:01Z',
          visibility: 'public' as const, payload: { kind: 'switch_model' },
        }
        yield {
          eventId: 'evt_2', eventSeq: 2, eventType: 'model_context_change_pending', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_ieee39_7', selectionRevision: 'sel_2',
          occurredAt: '2026-09-30T00:00:02Z', visibility: 'public' as const,
          payload: {
            command_id: 'cmd_switch', model_id: 'pypsa39', model_revision: 'revision:sha256:bbbb',
            implementation_family: 'pypsa', reason: 'explicit_reopen',
            selection: { schema: 'capstone-model-capability-selection/1', enabled_profiles: [] },
          },
        }
        yield {
          eventId: 'evt_3', eventSeq: 3, eventType: 'model_context_reopened', eventVersion: 1,
          threadId: 'thr_demo_39', runId: 'run_001', modelContextId: 'ctx_pypsa39_1', selectionRevision: 'sel_0',
          occurredAt: '2026-09-30T00:00:03Z', visibility: 'public' as const,
          payload: {
            model_context: {
              id: 'ctx_pypsa39_1', model_id: 'pypsa39', model_revision: 'revision:sha256:bbbb',
              implementation_family: 'pypsa', selection_revision: 'sel_0',
            }, active_grid_page_id: 'page_pypsa39',
            reason: 'explicit_reopen',
          },
        }
      },
    }
    const store = new ThreadProjectionStore(new CapstoneThreadClient(streamTransport))
    await store.load('thr_demo_39')
    await store.consumeEvents()

    expect(store.state.snapshot?.activeModelContext.modelId).toBe('pypsa39')
    expect(store.state.snapshot?.activeGridPageId).toBe('page_pypsa39')
    expect(store.state.viewedGridPageId).toBe('page_pypsa39')
    expect(store.state.snapshot?.pendingModelSwitch).toBeUndefined()
    expect(store.publicEvents.find((event) => event.eventType === 'model_context_reopened')?.payload.reason)
      .toBe('explicit_reopen')
  })
})

afterEach(()=>initializeApplicationCapacity())


it('keeps reader updates with the conversation when tool receipts exhaust the diagnostic cache',async()=>{
 initializeApplicationCapacity({schema:'capstone-capacity-profile/1',mode:'debug',limits:{event_buffer_count:2,event_buffer_bytes:3600}})
 const update={schema:'capstone-reader-update/1',id:'update-'+'a'.repeat(24),kind:'intent',author:'model',
  revision:1,sequence:1,thread_id:'thr_demo_39',attempt_id:'attempt_0',text:'我会核对适用范围。'}
 const events=[
  conversationalEvent(1,'runtime_event',0,{native_type:'reader_update',reader_update:update}),
  ...Array.from({length:12},(_,i)=>conversationalEvent(i+2,'runtime_event',0,{native_type:'tool_execution_end',summary:'x'.repeat(600)})),
 ]
 const fixture={...idleFixture,snapshot:{...idleFixture.snapshot,last_event_seq:13}}
 const store=new ThreadProjectionStore(new CapstoneThreadClient({...createFixtureTransport(fixture),readHistory:pagedHistory(events,13)}))
 await store.load('thr_demo_39')
 await store.restoreConversationHistory()
 expect(store.conversationEvents.filter(e=>e.eventSeq===1).map(e=>e.payload.reader_update)).toEqual([update])
 expect(store.conversationEvents.some(e=>e.eventSeq===2)).toBe(false)
})
