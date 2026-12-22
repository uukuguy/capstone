import {expect,it} from 'vitest'
import {projectProcessModelRequests} from './processModelRequests'
import {modelCallMs} from './ProcessCallTrace'
import type {EventEnvelope} from './threadProtocol'

it('keeps bounded token counts with the exact response instead of dropping LLM cost evidence',()=>{
 const completed={...boundary(2,'response_completed','tools'),payload:{phase:'response_completed',response_kind:'tools',
  usage:{input:8000,output:400,cacheRead:5000,cacheWrite:0,totalTokens:13400,cost:{total:99},secret:'hidden'}}};
 const calls=projectProcessModelRequests([boundary(1,'started'),completed,boundary(3,'started')],'attempt');
 expect(calls[0].usage).toEqual({input:8000,output:400,cacheRead:5000,cacheWrite:0,totalTokens:13400});
 expect(calls[1].usage).toBeUndefined();
});

const boundary=(seq:number,phase:string,responseKind?:string):EventEnvelope=>({eventId:`e${seq}`,eventSeq:seq,eventVersion:1,eventType:'runtime_action',threadId:'thread',runId:'run',attemptId:'attempt',visibility:'public',occurredAt:`2026-10-25T12:00:0${seq}Z`,payload:{phase,...(responseKind?{response_kind:responseKind}:{})}})
it('binds main dispatch by authoritative SDK turn and excludes queue age from parent timing',()=>{
 const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
 const record=(id:string,turn:number,extra:Record<string,unknown>={}):EventEnvelope=>({...boundary(3,id),eventType:'runtime_event',payload:{native_type:'model_request_pool',model_request_pool:{type:'model_request_pool',schema:'capstone-model-request-pool/1',request_id:id,chain_id:'main',kind:'main',model_turn_number:turn,status:'queued',depends_on:[],queued_at_ms:100,...extra}}})
 const [waiting]=projectProcessModelRequests([native,boundary(1,'started'),record('request-1',1)],'attempt')
 expect(modelCallMs(waiting,900)).toBe(0)
 const calls=projectProcessModelRequests([native,boundary(1,'started'),record('request-1',1,{status:'failed',started_at_ms:800,finished_at_ms:900}),record('request-2',1,{status:'completed',started_at_ms:950,finished_at_ms:1000}),record('request-3',99)],'attempt')
 expect(modelCallMs(calls[0],3000)).toBe(150)
 expect(calls[0].requestPool?.find(request=>request.id==='request-3')?.association).toBe('unassociated')
 expect(calls[0].stopReason).toBeUndefined()
})
it('associates analysis requests by exact parent tool and child and retains unmatched requests separately',()=>{
 const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
 const submit={...boundary(3,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:'submit',tool_name:'agent_llm_submit'}}
 const child={...boundary(4,'child'),eventType:'runtime_event',payload:{native_type:'llm_pool_call',llm_pool_call:{type:'llm_pool_call',schema:'capstone-llm-call-pool/1',parent_tool_call_id:'submit',child_id:'child',title:'检查',status:'running',queued_at_ms:100,started_at_ms:200}}}
 const request=(id:string,childId:string):EventEnvelope=>({...boundary(5,id),eventType:'runtime_event',payload:{native_type:'model_request_pool',model_request_pool:{type:'model_request_pool',schema:'capstone-model-request-pool/1',request_id:id,chain_id:`analysis:${childId}`,kind:'analysis',parent_tool_call_id:'submit',child_id:childId,model_turn_number:1,status:'running',depends_on:[],queued_at_ms:100,started_at_ms:200}}})
 const [call]=projectProcessModelRequests([native,boundary(1,'started'),boundary(2,'response_completed','tools'),submit,child,request('request-2','child'),request('request-3','other')],'attempt')
 expect(call.requestPool?.map(row=>row.association)).toEqual(['analysis','unassociated'])
})
it('attaches pool calls through exact submit ownership without moving them into a subsequent parent request',()=>{
 const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
 const submit={...boundary(3,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:'submit',tool_name:'agent_llm_submit'}}
 const child={...boundary(7,'child'),eventType:'runtime_event',payload:{native_type:'llm_pool_call',llm_pool_call:{type:'llm_pool_call',schema:'capstone-llm-call-pool/1',parent_tool_call_id:'submit',child_id:'child',title:'检查',status:'running',queued_at_ms:1,started_at_ms:2}}}
 const calls=projectProcessModelRequests([native,boundary(1,'started'),boundary(2,'response_completed','tools'),submit,boundary(4,'started'),boundary(5,'response_completed','text'),child],'attempt')
 expect(calls[0].poolCalls?.[0].id).toBe('child');expect(calls[1].poolCalls).toBeUndefined()
 const [unbound]=projectProcessModelRequests([native,submit,boundary(4,'started'),boundary(5,'response_completed','text'),child],'attempt')
 expect(unbound.poolCalls).toBeUndefined()
})

it('distinguishes a recorded text-only response from missing tool ownership metadata',()=>{
  const calls=projectProcessModelRequests([boundary(1,'started'),boundary(2,'response_completed','text'),boundary(3,'started'),boundary(4,'response_completed','tools')],'attempt')
  expect(calls[0].toolCallIds).toEqual([])
  expect(calls[1].toolCallIds).toBeUndefined()
})
it('retains safe model error classification on the failed request',()=>{
  const end=boundary(2,'response_completed','error');end.payload.error_code='model_context_limit';end.payload.error_status=400
  const [call]=projectProcessModelRequests([boundary(1,'started'),end],'attempt')
  expect(call.errorCode).toBe('model_context_limit')
  expect(call.errorStatus).toBe(400)
})
it('uses only the response first-line action comment and keeps reasoning out of the call purpose',()=>{
  const delta=(seq:number,type:string,text:string):EventEnvelope=>({...boundary(seq,'delta'),eventType:type,visibility:'diagnostic',payload:{text}})
  const calls=projectProcessModelRequests([boundary(1,'started'),delta(2,'assistant_thinking_delta','// PRIVATE reasoning'),delta(3,'assistant_process_delta','// 核对'),delta(4,'assistant_process_delta','指标口径\n实际回复\n// later text'),boundary(5,'response_completed','tools'),boundary(6,'completed'),boundary(7,'started')],'attempt')
  expect(calls[0].intent).toBe('核对指标口径')
  expect(calls[1].intent).toBeUndefined()
})
it('restores response purpose from a recorded response text when stream deltas are unavailable',()=>{
 const end=boundary(2,'response_completed','tools');end.payload.response_text='// 检查字段可用性\n调用工具'
 const [call]=projectProcessModelRequests([boundary(1,'started'),end],'attempt')
 expect(call.intent).toBe('检查字段可用性')
})
it('uses persisted public response intent when history contains no diagnostic deltas',()=>{
 const end=boundary(2,'response_completed','tools');end.payload.response_intent='核对字段与来源'
 expect(projectProcessModelRequests([boundary(1,'started'),end],'attempt')[0].intent).toBe('核对字段与来源')
})
it('keeps public thinking within its actual request and does not aggregate later rounds',()=>{
  const thought=(seq:number,text:string):EventEnvelope=>({...boundary(seq,'thought'),eventType:'assistant_thinking_delta',payload:{text}})
  const first=thought(2,'First thought. ')
  const calls=projectProcessModelRequests([boundary(1,'started'),first,first,boundary(3,'response_completed','tools'),thought(4,'Outside response.'),boundary(5,'completed'),boundary(6,'started'),thought(7,'Second thought.')],'attempt')
  expect(calls[0].thinking).toBe('First thought. ')
  expect(calls[1].thinking).toBe('Second thought.')
})
it('binds Pi tool calls to the model turn that requested them',()=>{
  const route={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'pi',route:'ordinary'}}
  const tool=(seq:number,id:string):EventEnvelope=>({...boundary(seq,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:id,tool_name:'grid_result_compare'}})
  const calls=projectProcessModelRequests([route,boundary(1,'started'),boundary(2,'response_completed','tools'),tool(3,'a'),tool(4,'b'),boundary(5,'completed')],'attempt')
  expect(calls[0].toolAssociation).toBe('turn')
  expect(calls[0].toolCallIds).toEqual(['a','b'])
})
it('binds observed native tools through explicit SDK turn boundaries, never just adjacent times',()=>{
  const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
  const tool=(seq:number,id:string):EventEnvelope=>({...boundary(seq,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:id,tool_name:'read'}})
  const calls=projectProcessModelRequests([native,tool(0,'outside'),boundary(1,'started'),boundary(2,'response_completed','tools'),tool(3,'first'),tool(3,'first'),boundary(4,'completed'),tool(4,'after'),boundary(5,'started'),boundary(6,'response_completed','text'),boundary(7,'completed')],'attempt')
  expect(calls.map(call=>call.toolCallIds)).toEqual([['first'],[]])
  expect(calls[0].toolAssociation).toBe('turn')
  const [legacy]=projectProcessModelRequests([boundary(1,'started'),boundary(2,'response_completed','tools'),tool(3,'unbound')],'attempt')
  expect(legacy.toolCallIds).toBeUndefined()
})
it('keeps a missing response incomplete when a new explicit turn starts',()=>{
  const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
  const tool={...boundary(5,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:'second-tool',tool_name:'read'}}
  const calls=projectProcessModelRequests([native,boundary(1,'started'),boundary(2,'started'),boundary(4,'response_completed','tools'),tool],'attempt')
  expect(calls).toHaveLength(2)
  expect(calls[0].finishedAt).toBeUndefined();expect(calls[0].settled).toBe(true)
  expect(calls[1].ms).toBe(2000);expect(calls[1].toolCallIds).toEqual(['second-tool'])
})
it('does not bind a tool to the old turn after an unmatched response boundary',()=>{
  const native={...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
  const tool={...boundary(5,'tool'),eventType:'runtime_event',payload:{native_type:'tool_execution_start',tool_call_id:'unbound',tool_name:'read'}}
  const [call]=projectProcessModelRequests([native,boundary(1,'started'),boundary(2,'response_completed','tools'),boundary(4,'response_completed','tools'),tool],'attempt')
  expect(call.toolCallIds).toEqual([])
})
it('binds explicit retry lifecycle to the failed request without inferring replay',()=>{
 const error=boundary(2,'response_completed','error')
 const start={...boundary(3,'retry_started'),payload:{phase:'retry_started',retry_attempt:1,retry_maximum:2,retry_delay_ms:1000}}
 const finish={...boundary(6,'retry_completed'),payload:{phase:'retry_completed',retry_attempt:1,retry_success:true}}
 const calls=projectProcessModelRequests([boundary(1,'started'),error,start,boundary(4,'started'),boundary(5,'response_completed','text'),finish],'attempt')
 expect(calls[0].retry).toEqual({attempt:1,maximum:2,delayMs:1000,success:true,finished:true})
 expect(calls[1].retry).toBeUndefined()
 expect(calls).toHaveLength(2)
})

it.each([true,false])('settles both retry rows when a second retry finishes (%s)',success=>{
 const retry=(seq:number,attempt:number)=>({...boundary(seq,'retry_started'),payload:{phase:'retry_started',retry_attempt:attempt,retry_maximum:2,retry_delay_ms:1000}})
 const end={...boundary(8,'retry_completed'),payload:{phase:'retry_completed',retry_attempt:2,retry_success:success}}
 const calls=projectProcessModelRequests([boundary(1,'started'),boundary(2,'response_completed','error'),retry(3,1),boundary(4,'started'),boundary(5,'response_completed','error'),retry(6,2),boundary(7,'started'),end],'attempt')
 expect(calls[0].retry).toMatchObject({attempt:1,success:false,finished:true})
 expect(calls[1].retry).toMatchObject({attempt:2,success,finished:true})
})

it('marks an open retry as aborted when the attempt is cancelled or interrupted',()=>{
 const retry={...boundary(3,'retry_started'),payload:{phase:'retry_started',retry_attempt:2,retry_maximum:3,retry_delay_ms:3000}}
 const cancelled={...boundary(5,'attempt_cancelled'),eventType:'attempt_cancelled',payload:{reason:'cancelled'}}
 const calls=projectProcessModelRequests([boundary(1,'started'),boundary(2,'response_completed','error'),retry,boundary(4,'started'),cancelled],'attempt')
 expect(calls[0].retry).toMatchObject({attempt:2,maximum:3,aborted:true,finished:true})
})


it('does not infer a model from a tool-only Work turn start on historical replay', () => {
  const route = {...boundary(0,'route'),eventType:'turn_route_selected',payload:{source:'native_conversation'}}
  const tool = {...boundary(2,'tool'),eventType:'runtime_event',payload:{native_type:'tool_dispatch',
    dispatch_receipt:{schema:'capstone-tool-dispatch/1',task_id:'owner'}}}
  const start = {...boundary(1,'started'),payload:{phase:'started',task_id:'owner'}}
  const terminal = {...boundary(3,'done'),eventType:'attempt_completed',payload:{work:{
    task_state:{schema:'capstone-task-state/1',revision_ref:'attempt',fulfillment:{outcome:'complete',gap_count:0}}}}}
  const calls = (...events:EventEnvelope[]) => projectProcessModelRequests([route,start,...events], 'attempt')
  expect(calls(tool,terminal)).toHaveLength(0)
  expect(calls(tool,{...terminal,eventType:'attempt_delivery_recovered'})).toHaveLength(0)
  expect(calls(tool)).toHaveLength(1)
  expect(calls({...tool,attemptId:'other'},terminal)).toHaveLength(1)
  expect(calls(tool,{...terminal,eventType:'attempt_interrupted'})).toHaveLength(1)
  expect(calls(boundary(2,'response_completed','tools'),tool,terminal)).toHaveLength(1)
  expect(calls({...tool,eventType:'assistant_thinking_delta',payload:{text:'Analysis'}},tool,terminal)).toHaveLength(1)
})
