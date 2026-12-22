import type { EventEnvelope } from './threadProtocol'
import type { ProcessModelCall } from './ProcessCallTrace'
import {isExecutionLifecycleStep} from './executionLifecycle'
import {projectLlmPoolCalls} from './processLlmPool'
import {projectModelRequestPool,requestExecutionMs} from './processModelRequestPool'
import {responseOpeningIntent} from './executionIntent'

/** A legacy Work turn could start before the host selected a model or a read.
 * A tool receipt by itself gives no basis for reporting a model invocation. */
function unconfirmedToolTurn(events: readonly EventEnvelope[], attemptId: string, call: ProcessModelCall) {
  if (call.finishedAt || call.thinking || call.intent || call.retry || call.usage || call.stopReason
      || call.poolCalls?.length || call.requestPool?.length) return false
  const own = events.filter(e => e.visibility === 'public' && e.attemptId === attemptId)
  const start = own.find(e => e.eventId === call.id)
  const owner = start?.payload.task_id
  if (!start || typeof owner !== 'string' || !owner) return false
  const dispatch = own.find(e => {
    if (e.eventSeq <= start.eventSeq || e.eventType !== 'runtime_event' || e.payload.native_type !== 'tool_dispatch') return false
    const receipt = e.payload.dispatch_receipt as {schema?: unknown; task_id?: unknown} | undefined
    return receipt?.schema === 'capstone-tool-dispatch/1' && receipt.task_id === owner
  })
  if (!dispatch) return false
  return own.some(e => {
    if (e.eventSeq <= dispatch.eventSeq || !['attempt_completed','attempt_delivery_recovered'].includes(e.eventType)) return false
    const state = (e.payload.work as {task_state?: {schema?: unknown; revision_ref?: unknown;
      fulfillment?: {outcome?: unknown}}} | undefined)?.task_state
    return state?.schema === 'capstone-task-state/1' && state.revision_ref === attemptId
      && state.fulfillment?.outcome === 'complete'
  })
}

/** Only public parent request boundaries. Diagnostic text is never reasoning copy. */
export function projectProcessModelRequests(events: readonly EventEnvelope[], attemptId: string): ProcessModelCall[] {
  const calls: ProcessModelCall[] = []
  let pending: ProcessModelCall | undefined
  let turn: ProcessModelCall | undefined
  let openingText=''
  let retryOwner:ProcessModelCall|undefined
  const thinkingEvents=new Set<string>()
  const native = events.some(event=>event.attemptId===attemptId&&event.visibility==='public'&&['turn_route_selected','turn_plan_created'].includes(event.eventType)&&['native_conversation','pi','direct_pi'].includes(String(event.payload.source)))
  for (const event of events) {
    if (event.attemptId !== attemptId) continue
    if(pending&&event.visibility==='public'&&event.eventType==='assistant_thinking_delta'&&typeof event.payload.text==='string'){
      if(!thinkingEvents.has(event.eventId)){
        thinkingEvents.add(event.eventId)
        pending.thinking=(pending.thinking??'')+event.payload.text
        pending.thinkingStartedAt??=event.occurredAt
        pending.thinkingEndedAt=event.occurredAt
      }
      continue
    }
    if(pending&&event.eventType==='assistant_process_delta'&&typeof event.payload.text==='string'){
      if(pending.thinking)pending.thinkingSettled=true
      openingText=(openingText+event.payload.text).slice(0,512)
      pending.intent=responseOpeningIntent(openingText)
      continue
    }
    if(event.visibility!=='public')continue
    if (['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType)) {
      const aborted=['attempt_cancelled','attempt_interrupted'].includes(event.eventType)
      if(pending){
        if(aborted)pending.stopReason = 'aborted'
        pending.settled = true
      }
      if(retryOwner?.retry){
        if(aborted&&!retryOwner.retry.finished)retryOwner.retry.aborted=true
        retryOwner.retry.finished=true
      }
      retryOwner=undefined
      pending = undefined
      turn = undefined
      continue
    }
    if(native&&turn?.toolAssociation==='turn'&&event.eventType==='runtime_event'&&event.payload.native_type==='tool_execution_start'){
      const id=event.payload.tool_call_id
      if(typeof id==='string'&&id&&!turn.toolCallIds?.includes(id))turn.toolCallIds=[...(turn.toolCallIds??[]),id]
    }
    if (event.eventType !== 'runtime_action') continue
    const step=event.payload.task_step
    if (step && typeof step === 'object' && 'id' in step && typeof step.id === 'string' && isExecutionLifecycleStep(step.id)) continue
    if(event.payload.phase==='retry_started'){
      const attempt=event.payload.retry_attempt,maximum=event.payload.retry_maximum,delay=event.payload.retry_delay_ms
      if(typeof attempt==='number'&&Number.isInteger(attempt)&&attempt>=1&&attempt<=16&&typeof maximum==='number'&&Number.isInteger(maximum)&&maximum>=attempt&&maximum<=16&&typeof delay==='number'&&Number.isFinite(delay)&&delay>=0&&delay<=3600000){
        if(retryOwner?.retry){retryOwner.retry.success=false;retryOwner.retry.finished=true}
        retryOwner=calls.at(-1)
        if(retryOwner)retryOwner.retry={attempt,maximum,delayMs:delay}
      }
      continue
    }
    if(event.payload.phase==='retry_completed'){
      if(retryOwner?.retry&&retryOwner.retry.attempt===event.payload.retry_attempt&&typeof event.payload.retry_success==='boolean'){retryOwner.retry.success=event.payload.retry_success;retryOwner.retry.finished=true}
      retryOwner=undefined
      continue
    }
    if (event.payload.phase === 'started') {
      if(pending)pending.settled=true
      pending = { id: event.eventId, number: calls.length + 1, ms: 0, startedAt: event.occurredAt,
        ...(typeof event.payload.response_intent==='string'?{intent:event.payload.response_intent.slice(0,160)}:{}) }
      calls.push(pending)
      turn=pending
      openingText=''
    } else if (event.payload.phase === 'response_completed' && pending) {
      if(typeof event.payload.response_intent==='string')pending.intent=event.payload.response_intent.slice(0,160)
      if(typeof event.payload.response_text==='string')pending.intent??=responseOpeningIntent(event.payload.response_text)
      const usage=event.payload.usage
      if(usage&&typeof usage==='object'&&!Array.isArray(usage)){
        const values=usage as Record<string,unknown>
        const counts=Object.fromEntries(['input','output','cacheRead','cacheWrite','totalTokens']
          .filter(key=>typeof values[key]==='number'&&Number.isSafeInteger(values[key])&&Number(values[key])>=0&&Number(values[key])<=100_000_000)
          .map(key=>[key,values[key]]))
        if(Object.keys(counts).length)pending.usage=counts
      }
      // The host explicitly distinguishes text-only responses from tool requests.
      if(event.payload.response_kind==='text')pending.toolCallIds=[]
      if(native&&event.payload.response_kind==='tools'){
        pending.toolCallIds=[]
        pending.toolAssociation='turn'
      }
      if (event.payload.response_kind === 'error' || event.payload.response_kind === 'aborted') pending.stopReason = event.payload.response_kind
      if(typeof event.payload.error_code==='string'&&/^[a-z][a-z0-9_]{0,127}$/.test(event.payload.error_code))pending.errorCode=event.payload.error_code
      if(typeof event.payload.error_status==='number'&&Number.isInteger(event.payload.error_status)&&event.payload.error_status>=400&&event.payload.error_status<=599)pending.errorStatus=event.payload.error_status
      const elapsed = Date.parse(event.occurredAt) - Date.parse(pending.startedAt!)
      if (Number.isFinite(elapsed) && elapsed >= 0) {
        pending.finishedAt = event.occurredAt
        pending.ms = elapsed
        pending.settled = true
      }
      pending = undefined
    } else if (event.payload.phase === 'response_completed') {
      // A response without its opening boundary cannot extend the prior turn.
      turn = undefined
    } else if (['completed', 'interrupted'].includes(String(event.payload.phase))) {
      // A task terminal boundary cannot measure the preceding model request.
      if (pending && event.payload.phase === 'interrupted') {
        pending.stopReason = 'aborted'
        pending.settled = true
      }
      pending = undefined
      turn = undefined
    }
  }
  if(native){
    const poolCalls=projectLlmPoolCalls(events,attemptId)
    for(const call of calls){
      const selected=poolCalls.filter(child=>call.toolCallIds?.includes(child.parentToolCallId))
      if(selected.length)call.poolCalls=selected
    }
  }
  const dispatches=projectModelRequestPool(events,attemptId)
  for(const request of dispatches){
    const owner=request.kind==='main'?calls.find(call=>!call.requestPoolOnly&&call.number===request.modelTurnNumber)
      :calls.find(call=>request.parentToolCallId&&call.toolCallIds?.includes(request.parentToolCallId)&&(!call.poolCalls?.length||call.poolCalls.some(child=>child.id===request.childId&&child.parentToolCallId===request.parentToolCallId)))
    request.association=owner?request.kind:'unassociated'
    let target=owner??calls[0]
    if(!target){target={id:'unassociated-model-requests',number:0,ms:0,settled:true,toolCallIds:[],requestPoolOnly:true};calls.push(target)}
    target.requestPool=[...(target.requestPool??[]),request]
  }
  for(const call of calls){
    const main=call.requestPool?.filter(request=>request.association==='main')
    if(main?.length)call.ms=main.reduce((sum,request)=>sum+(requestExecutionMs(request)??0),0)
  }
  if (native && calls.length === 1 && unconfirmedToolTurn(events, attemptId, calls[0])) return []
  return calls
}
