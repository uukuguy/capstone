// The host supplies this task-bound relay and catalog. Upstream credentials
// and endpoint selectors are never tool parameters or native task inputs.
import {boundToolResult,readHistoricalObservation,savedToolObservation,resolutionPreview} from './tool-result-context.mjs';
import {createHash} from 'node:crypto';
import {gatewayUseLedger,gatewayToolDescription} from './gateway-tool-use.mjs';
import {setTimeout as wait} from 'node:timers/promises';
import {observedAction} from './observed-action.mjs';
import {createToolIdentityResolver} from './tool-identity.mjs';

export function createHistoricalGatewayFollow(observations,catalog,admittedNames,invoke,deadlineAt=Infinity){
  const identities=createToolIdentityResolver(catalog,admittedNames);
  const allowedKeys=new Set(['historical_call_id','pointer','max_steps','max_wait_ms']);
  const nextContinuation=(source)=>{
    for(const ptr of ['/provenance/agent_guidance/next_actions/0','/provenance/next_actions/0','/data/next_action','/data/next']){
      try{
        const candidate=observedAction(new Map([['cur',{value:source,ok:true}]]),'cur',ptr);
        if(candidate?.name&&candidate?.args)return candidate;
      }catch{}
    }
    return null;
  };
  return {
    name:'agent_gateway_follow',label:'Follow saved gateway action',executionRole:'orchestrator',
    description:'Execute one exact action from an admitted historical gateway receipt, or set max_steps>1 to automatically advance/poll returned next_actions chains until completion. Supply its historical call ID and action pointer, for example /provenance/agent_guidance/next_actions/0. Never reconstruct action arguments.',
    parameters:{type:'object',properties:{
      historical_call_id:{type:'string',minLength:1,maxLength:128},
      pointer:{type:'string',minLength:1,maxLength:512,pattern:'^/'},
      max_steps:{type:'integer',minimum:1,maximum:16,description:'Optional loop count (1-16) to follow returned next_actions until terminal state.'},
      max_wait_ms:{type:'integer',minimum:0,maximum:120000,description:'Optional cumulative wait ceiling in ms when max_steps>1.'},
    },required:['historical_call_id','pointer'],additionalProperties:false},
    async execute(callId,input,signal){
      signal?.throwIfAborted();
      if(!input||typeof input!=='object'||Array.isArray(input)||
          Object.keys(input).some(key=>!allowedKeys.has(key))||
          typeof input.historical_call_id!=='string'||!input.historical_call_id||
          input.historical_call_id.length>128||typeof input.pointer!=='string'||
          !input.pointer.startsWith('/')||input.pointer.length>512)
        throw Error('Supply only the admitted historical call ID and action pointer');
      const maxSteps=input.max_steps??1;
      const maxWaitMs=input.max_wait_ms??60000;
      if(!Number.isSafeInteger(maxSteps)||maxSteps<1||maxSteps>16||
          !Number.isSafeInteger(maxWaitMs)||maxWaitMs<0||maxWaitMs>120000)
        throw Error('Invalid follow loop bounds');
      const item=observations.find(row=>row.tool_call_id===input.historical_call_id);
      if(!item)return {isError:true,content:[{type:'text',text:JSON.stringify({
        code:'historical_gateway_action_unavailable',executed:false,
        message:'The retained action is unavailable in the current gateway scope. Stop this continuation.',
      })}]};
      const source=await readHistoricalObservation(item);
      const records=new Map([[item.tool_call_id,{
        value:source,ok:['ok','success','partial'].includes(source.status),
      }]]);
      const action=observedAction(records,item.tool_call_id,input.pointer);
      const name=identities.resolve(action.name);
      if(action.waitMs>=deadlineAt-Date.now())throw Error('Returned wait exceeds the task deadline');
      if(action.waitMs)await wait(action.waitMs,undefined,{signal});
      signal?.throwIfAborted();
      let latest=await invoke(name,action.args,{callId:callId+':follow',signal});
      if(maxSteps===1)return {content:latest.content,isError:latest.isError};
      let stepsExecuted=1,waitedMs=action.waitMs||0;
      while(stepsExecuted<maxSteps&&!latest.isError){
        signal?.throwIfAborted();
        let parsed;
        try{
          const text=latest.content?.find(part=>part.type==='text')?.text;
          const raw=text?JSON.parse(text):undefined;
          parsed=raw?.structuredContent??raw;
        }catch{parsed=undefined;}
        if(!parsed||typeof parsed!=='object')break;
        const state=parsed.data?.state;
        if(parsed.status==='error'||state==='failed'||state==='cancelled'||state==='succeeded'||state==='completed'||parsed.data?.replan_required)break;
        const nextAction=nextContinuation(parsed);
        if(!nextAction)break;
        let nextName;
        try{nextName=identities.resolve(nextAction.name);}catch{break;}
        const stepWait=nextAction.waitMs>0?nextAction.waitMs:
          (state==='running'||state==='queued'||parsed.data?.background_running?1500:0);
        if(waitedMs+stepWait>maxWaitMs||stepWait>=deadlineAt-Date.now())break;
        if(stepWait>0){await wait(stepWait,undefined,{signal});waitedMs+=stepWait;}
        signal?.throwIfAborted();
        stepsExecuted++;
        latest=await invoke(nextName,nextAction.args,{callId:`${callId}:follow:${stepsExecuted}`,signal});
      }
      return {
        content:[...latest.content,{type:'text',text:JSON.stringify({steps_executed:stepsExecuted,waited_ms:waitedMs})}],
        isError:latest.isError,
      };
    },
  };
}

export const gatewayInvocationOptions=Symbol('gatewayInvocationOptions');
export const reusableGatewayRead=(schema,args)=>schema?.annotations?.readOnlyHint===true&&
  schema?.annotations?.idempotentHint===true&&schema?.annotations?.destructiveHint!==true&&
  !['job_ref','preparation_ref'].some(key=>Object.hasOwn(args??{},key));
const publicErrors=new Set(['gateway_arguments_invalid','gateway_request_invalid',
  'gateway_result_body_unavailable',
  'gateway_operation_retry_blocked',
  'gateway_tool_not_admitted','gateway_task_not_admitted','gateway_call_already_started',
  'gateway_publication_changed','gateway_authentication_failed','gateway_connection_failed',
  'gateway_call_failed_no_retry','gateway_timeout','gateway_transport_failed','gateway_output_invalid','gateway_catalog_invalid',
  'gateway_catalog_unavailable','gateway_unavailable','capacity_exceeded','unauthorized']);
const resourceErrors=new Set(['gateway_authentication_failed',
  'gateway_result_body_unavailable',
  'gateway_connection_failed','gateway_call_failed_no_retry','gateway_timeout','gateway_transport_failed','gateway_catalog_invalid',
  'gateway_catalog_unavailable','gateway_unavailable','gateway_task_not_admitted','unauthorized']);

export async function resolveGatewayContracts(config,names,{signal,fetchImpl=globalThis.fetch}={}){
  const gateway=config.dataGateway;
  const missing=names.filter(name=>gateway.catalog.tools[name]?.progressive&&!Object.hasOwn(gateway.catalog.tools[name],'inputSchema'));
  if(missing.length){
    const remaining=Math.min(1800000,config.deadlineAt-Date.now());
    if(remaining<=0)throw Error('gateway task deadline exceeded');
    const deadline=AbortSignal.timeout(Math.ceil(remaining));
    const response=await fetchImpl(gateway.url,{method:'POST',
      headers:{'Content-Type':'application/json',Authorization:'Bearer '+gateway.grant},
      body:JSON.stringify({operation:'resolve_contracts',names:missing}),
      signal:signal?AbortSignal.any([signal,deadline]):deadline});
    const result=await response.json();
    if(!response.ok||result.catalog_revision!==gateway.catalog.revision||result.executed!==false)
      throw Error('Selected contract load failed: '+(publicErrors.has(result.error)?result.error:'gateway_contract_invalid'));
    for(const name of missing){
      const original=gateway.catalog.tools[name],exact=result.tools?.[name];
      if(!exact||!Object.hasOwn(exact,'inputSchema')||exact.name!==original.name||
          exact.progressive?.tool_key!==original.progressive.tool_key||
          exact.progressive?.tool_contract_revision!==original.progressive.tool_contract_revision||
          result.tool_hashes?.[name]!==gateway.catalog.tool_hashes[name])throw Error('Selected contract identity changed');
    }
    Object.assign(gateway.catalog.tools,result.tools);
  }
  return Object.fromEntries(names.map(name=>[name,gateway.catalog.tools[name]]));
}

// Discover reference producers from the current publication, never from a
// configured tool name. Suggestions do not activate tools or confer grants.
function referenceSources(config,field){
  const allowed=config.applicationPolicy?.allowed_tools;
  return Object.entries(config.dataGateway.catalog.tools).filter(([name,tool])=>
    (!allowed||allowed.includes(name))&&tool.annotations?.readOnlyHint===true&&
    (tool.progressive?.capability?.semantics?.output_reference_kinds?.includes?.(field)||
      tool.description?.includes(field)&&!tool.inputSchema?.properties?.[field]))
    .sort(([,a],[,b])=>Number(b.description?.includes('definition_revision')??false)-
      Number(a.description?.includes('definition_revision')??false))
    .map(([name])=>name);
}

function checkMappingReference(config,name,args){
  const ref=args?.metric_ref;
  if(!ref?.object_ref||ref.measurement_id==null)return;
  const tool=config.dataGateway.catalog.tools[name];
  const provider=tool?.progressive?.capability?.provider_id;
  if(!provider||tool.annotations?.readOnlyHint!==true)return;
  // Only the provider that publishes versioned query options owns this
  // composite reference. Other providers can accept different structures.
  const sources=referenceSources(config,'metric_ref').filter(key=>{
    const candidate=config.dataGateway.catalog.tools[key];
    return candidate.progressive?.capability?.provider_id===provider&&
      candidate.description?.includes('measurement_id')&&candidate.description.includes('definition_revision');
  });
  if(!sources.length)return;
  const missing=['mapping_id','measurement_object_type','revision'].filter(key=>ref[key]==null);
  if(missing.length)throw Error('Incomplete metric_ref. No calls executed. Missing '+missing.join(', ')+
    '. Copy the complete query_options[].metric_ref from '+sources.join(', ')+
    ' for this object and measurement_id. A directory code alone is insufficient. If no mapping is published, report the gap.');
}

export async function validateGatewayBatch(config,calls,{signal,fetchImpl=globalThis.fetch}={}){
  const gateway=config.dataGateway;
  if(!gateway)throw Error('Batch preflight unavailable; no calls executed');
  for(const call of calls)checkMappingReference(config,call?.name,call?.arguments);
  const remaining=Math.min(1800000,config.deadlineAt-Date.now());
  if(remaining<=0)throw Error('gateway task deadline exceeded');
  const deadline=AbortSignal.timeout(Math.ceil(remaining));
  const response=await fetchImpl(gateway.url,{method:'POST',
    headers:{'Content-Type':'application/json',Authorization:'Bearer '+gateway.grant},
    body:JSON.stringify({operation:'validate_batch',calls}),
    signal:signal?AbortSignal.any([signal,deadline]):deadline});
  const result=await response.json();
  if(!response.ok){
    const capacity=result.capacity;
    const bounds=result.error==='capacity_exceeded'&&result.executed===false&&
      capacity?.dimension==='rpc_batch_requests'&&Number.isSafeInteger(capacity.actual)&&
      Number.isSafeInteger(capacity.limit)&&capacity.limit>0?
      `; rpc_batch_requests: actual=${capacity.actual}, limit=${capacity.limit}; split into smaller batches and validate again`:'';
    throw Error('Batch preflight failed; no calls executed; '+
      (publicErrors.has(result.error)?result.error:'gateway_request_failed')+bounds);
  }
  if(result.schema!=='capstone-gateway-preflight/1'||result.catalog_revision!==gateway.catalog.revision||
      result.executed!==false||typeof result.valid!=='boolean'||!Array.isArray(result.errors)||
      result.valid!==(result.errors.length===0))throw Error('Batch preflight receipt identity changed; no calls executed');
  if(!result.valid)throw Error('Batch preflight rejected; no calls executed; '+JSON.stringify(result.errors));
}

// Keep evidence local to one granted task, shared by direct and composed calls.
// Never infer a physical partition from a tool name or a metric identifier.
const partitionHistory=new WeakMap();
const publishedMappings=new WeakMap();
function rememberMappings(gateway,source){
  if(!Array.isArray(source?.data?.metrics)||source.status!=='ok')return;
  const mappings=publishedMappings.get(gateway)??new Map();
  const identities=createToolIdentityResolver(gateway.catalog.tools);
  for(const metric of source.data.metrics){
    if(!Array.isArray(metric?.query_options))continue;
    for(const option of metric.query_options){
      const ref=option?.metric_ref;
      if(!ref?.mapping_id||!ref.revision||ref.measurement_id!==metric.measurement_id)continue;
      try{
        const target=identities.resolve(option.tool);
        mappings.set(mappingIdentity(ref),target);
        if(mappings.size>2048)mappings.delete(mappings.keys().next().value);
      }catch{/* A mapping without an admitted target cannot bridge tools. */}
    }
  }
  publishedMappings.set(gateway,mappings);
}
const mappingIdentity=value=>JSON.stringify(value,(_,v)=>
  v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
function partitionScope(gateway,args){
  const {start_year,end_year,...rest}=args??{};
  const annual=Number.isInteger(start_year)&&Number.isInteger(end_year)&&start_year<=end_year;
  if(!annual&&(start_year!==undefined||end_year!==undefined))return;
  const {start_time=annual?start_year+'-01-01T00:00:00Z':undefined,
    end_time=annual?end_year+'-12-31T23:59:59.999Z':undefined,...selectors}=rest;
  if(typeof start_time!=='string'||typeof end_time!=='string'||!Object.keys(selectors).length)return;
  const start=Date.parse(start_time),end=Date.parse(end_time);
  if(!(start<end))return;
  const metric=selectors.metric_ref;
  if(!metric?.object_ref||!metric.mapping_id||!metric.revision||!metric.measurement_id)return;
  // A versioned mapping binds its object and annual table pattern. Retain all
  // other selectors, including explicit source overrides and sampling options.
  const {measurement_id,...mapping}=metric;
  const key=mappingIdentity({...selectors,metric_ref:mapping});
  const target=publishedMappings.get(gateway)?.get(mappingIdentity(metric));
  return {key,start,end,start_time,end_time,sourceRevision:metric.revision,measurement_id,target,
    revision:gateway.catalog.revision,grant:gateway.grant};
}
function rememberPartitions(gateway,name,args,source,ref){
  const {data,provenance:p}=source??{};
  const scope=partitionScope(gateway,args);
  const revision=data?.source_revision??p?.source_revision??p?.metadata_snapshot;
  if(!p?.source_instance||!revision||!['ok','partial','unavailable'].includes(source.status))return;
  if(scope&&scope.sourceRevision!==revision)return;
  const history=partitionHistory.get(gateway)??[];
  partitionHistory.set(gateway,history);
  // New evidence for a source supersedes all its previous revisions.
  const version=JSON.stringify([revision,p.metadata_snapshot,p.binding,p.origin]);
  const current=history.filter(h=>h.grant===gateway.grant&&h.revision===gateway.catalog.revision&&
    (h.instance!==p.source_instance||h.version===version&&!(scope?.key===h.key&&source.status==='ok'&&
      scope.end>h.start&&scope.start<h.end)));
  partitionHistory.set(gateway,current);
  if(!Array.isArray(source.gaps))return;
  const tables=source.gaps.flatMap(g=>g?.reason==='missing_annual_partition'&&Array.isArray(g.scope?.missing_tables)
    ?g.scope.missing_tables:[]).filter(t=>typeof t==='string'&&t.length<=256&&/_\d{4}$/.test(t));
  if(!tables.length)return;
  const evidence={observation_ref:ref,source_instance:p.source_instance,source_revision:revision,
    missing_tables:[...new Set(tables)].slice(0,16),window:[args?.start_time,args?.end_time]};
  if(!scope||evidence.missing_tables.length!==1||
    !reusableGatewayRead(gateway.catalog.tools[name],args))return evidence;
  current.push({...scope,name,instance:p.source_instance,version,evidence});
  if(current.length>64)current.shift();
  return evidence;
}
function repeatedPartition(gateway,name,args){
  const scope=partitionScope(gateway,args);
  if(!scope)return;
  return partitionHistory.get(gateway)?.findLast(h=>h.grant===scope.grant&&h.revision===scope.revision&&
    h.key===scope.key&&h.start<=scope.start&&h.end>=scope.end&&
    ((h.name===name&&scope.measurement_id===h.measurement_id)||
      (scope.target&&scope.target===h.target&&(h.name===name||name===scope.target)))&&
    h.evidence.missing_tables.some(table=>{
      const year=table.slice(-4);
      return scope.start_time.startsWith(year+'-')&&scope.end_time.startsWith(year+'-');
    }))?.evidence;
}

// A compact index into a saved receipt. Never infer a binding from a declaration,
// a sample, or an empty array. Keep exact options for dependent calls.
export function gatewayDigest(source,ref,decision){
  const data=source?.data;
  if(!data||!['ok','partial','unavailable'].includes(source.status))return;
  const declarations=resolutionPreview(source,ref)?.detail;
  if(declarations){
    const entries=declarations.business_resolutions??[declarations.business_resolution];
    if(entries.length!==declarations.total||entries.some(row=>!row?.metric))return;
  }
  const rows=Array.isArray(data.metrics)?data.metrics:undefined;
  const tables=Array.isArray(data.tables)?data.tables:undefined;
  if(rows?.some(r=>r?.measurement_id==null)||tables?.some(t=>typeof t?.table_ref!=='string'))return;
  if(!declarations&&!rows&&!tables&&!decision.partition_gap_ref)return;
  const metrics=rows?.slice(0,12).map(row=>({
    measurement_id:row?.measurement_id,name:row?.name,unit:row?.unit,
    query_options:row?.query_options
  }));
  const summary={observation_ref:ref,preview_truncated:true,status:source.status,
    provenance:{source_instance:source.provenance?.source_instance,source_revision:source.provenance?.source_revision,
      metadata_snapshot:source.provenance?.metadata_snapshot},
    pointers:{metrics:rows?'/data/metrics':undefined,tables:tables?'/data/tables':undefined,
      declarations:declarations?.pointer},total_metrics:rows?.length,returned_tables:tables?.length,
    data:{source_revision:data.source_revision,
    business_resolution:declarations?.business_resolution,business_resolutions:declarations?.business_resolutions,
    object:data.object&&{name:data.object.name,object_ref:data.object.object_ref},
    metrics,
    tables:tables?.slice(0,24).map(t=>({table_ref:t?.table_ref,readable:t?.readable,
      physical_registered:t?.physical_registered})),
    total:data.total,next_offset:data.next_offset,metadata_search_complete:data.metadata_search_complete,
    metadata_gaps:data.metadata_gaps,total_is_exact:data.total_is_exact,
    partition_summary:data.partition_summary,scan_complete:data.scan_complete,
    next_cursor:data.next_cursor,has_more:data.has_more,pagination:data.pagination,
    limitations:data.limitations},gaps:source.gaps,child_gaps:decision.gap_pointers?.filter(p=>p!=='/gaps')
      .map(pointer=>({pointer,gaps:data[pointer.split('/')[2]]?.result?.gaps})),
    scope:'Selected fields only. Read omitted data by observation_ref. Options do not prove values.'};
  if(rows?.length>12||rows&&Buffer.byteLength(JSON.stringify(summary))>6000){
    // Show the array index, never just the first few options. The reader
    // applies exact matching to the complete saved array before paging.
    summary.data.metrics=rows.slice(0,80).map(r=>({measurement_id:r?.measurement_id,name:r?.name}));
    summary.scope='Index only. Read exact options in one agent_observation_read using observation_ref, pointer=/data/metrics, match={field:"measurement_id",values:[...]}, fields=["measurement_id","query_options"]. Never infer absence from this index.';
  }
  if(Buffer.byteLength(JSON.stringify(summary))<=8000)return summary;
}

function decisionContext(config,name,args,source,ref){
  const gateway=config.dataGateway;
  const context={};
  const data=source?.data;
  if(data?.partition_summary||Array.isArray(data?.metrics)&&data.metrics.some(m=>m?.query_options?.length)){
    const checks=Object.entries(gateway.catalog.tools).filter(([tool,schema])=>{
      const props=schema.inputSchema?.properties;
      return schema.annotations?.readOnlyHint===true&&props?.metric_ref&&props.start_year&&props.end_year&&
        (!config.applicationPolicy?.allowed_tools||config.applicationPolicy.allowed_tools.includes(tool));
    }).map(([tool])=>tool);
    if(checks.length)context.annual_check_tools=checks.slice(0,4);
    context.coverage_policy='Use exact query_options[].metric_ref. Check availability for the requested year once per shared mapping with an admitted annual check when available. A directory listing, empty result, incomplete scan or parameter error cannot establish a missing partition. Verify missing definitions separately. Check exact schemas before batching.';
  }
  if(data?.business_resolution||Array.isArray(data?.business_resolutions)){
    context.declaration_policy='Reuse selected declarations from this receipt for the same snapshot, object type and scope. State the basis. Read omitted items via observation_ref. Candidates are not selections. A partial declaration proves neither object binding nor values. Never borrow IDs from another source. If verification is still needed, use one exact batch action via agent_tools_execute tools.follow(observation_ref,pointer).';
    const references={object_ref:referenceSources(config,'object_ref').slice(0,4),
      metric_ref:referenceSources(config,'metric_ref').slice(0,4)};
    if(references.metric_ref.length){
      context.reference_tools=references;
      context.mapping_policy='先复用本回执中同版同对象类型的已选声明。未选定时先按原口径核对候选或批量目录动作。需要时序值时，按获准工具的精确契约取得本来源 object_ref，再用各项 measurement_id 分别核对 query_options。只用实际返回的完整 metric_ref。无映射的分项单独报告。目录命中、原表记录和其他年份样本都不能证明对象映射。只核对请求年份。不要用全库搜索替代映射核对。';
    }
    const allowed=new Set(config.applicationPolicy?.allowed_tools??Object.keys(gateway.catalog.tools));
    const identities=createToolIdentityResolver(gateway.catalog.tools,
      (config.gatewayCodeModeTools??Object.keys(gateway.catalog.tools)).filter(tool=>allowed.has(tool)));
    const records=new Map([[ref,{value:source,ok:['ok','success','partial'].includes(source.status)}]]);
    const actions=[];
    for(const path of ['/provenance/next_actions','/provenance/agent_guidance/next_actions']){
      const list=path.includes('agent_guidance')?source.provenance?.agent_guidance?.next_actions:source.provenance?.next_actions;
      if(!Array.isArray(list))continue;
      for(let i=0;i<Math.min(4,list.length);i++){
        const pointer=path+'/'+i;
        try{
          const action=observedAction(records,ref,pointer);
          const tool=identities.resolve(action.name);
          if(!actions.some(a=>a.tool===tool))actions.push({tool,pointer});
        }catch{/* Unpublished or malformed suggestions are not executable hints. */}
      }
    }
    if(actions.length)context.optional_actions=actions;
  }
  rememberMappings(gateway,source);
  // Batch wrappers keep the actual source and missing tables on the child.
  // Never attribute one child's gap to siblings or to the entire batch.
  const missing=rememberPartitions(gateway,name,args,source,ref);
  const children=[];
  if(Array.isArray(data)){
    for(let i=0;i<data.length&&children.length<4;i++){
      const child=data[i]?.result;
      if(!Array.isArray(child?.gaps)||!child.gaps.some(g=>g?.reason==='missing_annual_partition'))continue;
      const evidence=rememberPartitions(gateway,name,data.length===1?args:undefined,child,ref);
      if(evidence)children.push('/data/'+i+'/result/gaps');
    }
  }
  if(missing||children.length){
    context.partition_gap_ref=ref;
    context.gap_pointers=missing?['/gaps',...children]:children;
    context.stop_rule='Confirmed physical partition missing. Stop reads, shorter windows, alternative interfaces and repeated searches on that same partition for affected years. Reuse across mappings only with shared physical partition evidence. Check unresolved mappings separately. Continue only for a distinct unanswered question or an independently supported authorized source. Explain gaps without replacing inputs or inventing values.';
  }
  return context;
}

export function createDataGatewayTools(config,{fetchImpl=globalThis.fetch,cwd=config.toolResultCwd}={}) {
  const gateway=config.dataGateway;
  if(!gateway)return [];
  let stopped;
  function failure(code,stop=false,validation=[],gatewayStatus){
    const types=new Set(['null','boolean','object','array','string','integer','number']);
    const bounds=new Set(['minimum','maximum','exclusiveMinimum','exclusiveMaximum','minItems','maxItems','minLength','maxLength']);
    const details=Array.isArray(validation)?validation.slice(0,8).filter(item=>item&&typeof item.path==='string'&&item.path.length<=256&&typeof item.rule==='string'&&item.rule.length<=64&&(types.has(item.actual_type)||item.actual_type==='missing'&&item.rule==='required')).map(item=>({path:item.path,rule:item.rule,actual_type:item.actual_type,...(types.has(item.expected)?{expected:item.expected}:{}),...(bounds.has(item.rule)&&typeof item.bound==='number'&&Number.isFinite(item.bound)?{bound:item.bound}:{})})):[];
    const observedStatus=code==='gateway_result_body_unavailable'&&['ok','partial','unavailable','error','failed','cancelled'].includes(gatewayStatus)
      ? ' 网关回执确认的执行状态：'+gatewayStatus+'。业务响应体不可用。' : '';
    const message=(code==='gateway_result_body_unavailable'?'原业务响应不可用，请查回原调用记录。 code='+code:
      code==='gateway_operation_retry_blocked'?'当前操作禁止自动重放；请先核对原失败诊断、连接和源端执行状态。 code='+code:code)+observedStatus+'; do not retry this call'+(details.length?'; not executed; correct arguments using the exact contract: '+JSON.stringify(details):'')+(stop?
      ' or probe other gateway tools in this task. Report this failure only; gateway-wide availability is unverified.':'');
    if(stop)stopped=message;
    return new Error(message);
  }
  return Object.entries(gateway.catalog.tools).map(([name,schema])=>({
    name,label:name,description:gatewayToolDescription(schema,config.runtimeLimits?.tool_summary_chars)??name,parameters:schema.inputSchema,
    async execute(callId,args,signal,_onUpdate,context){
      await resolveGatewayContracts(config,[name],{signal,fetchImpl});
      const observationPolicy=context?.[gatewayInvocationOptions];
      checkMappingReference(config,name,args);
      signal?.throwIfAborted();
      if(stopped)throw new Error(stopped);
      if(!observationPolicy?.refresh_reason&&reusableGatewayRead(gateway.catalog.tools[name],args)){
        const gap=repeatedPartition(gateway,name,args);
        if(gap)throw Error('Not executed. Reuse confirmed missing partition evidence from observation_ref '+gap.observation_ref+' at /gaps. Only this versioned mapping and window are covered.');
      }
      const remaining=Math.min(1800000,config.deadlineAt-Date.now());
      if(remaining<=0)throw new Error('gateway task deadline exceeded');
      const deadline=AbortSignal.timeout(Math.ceil(remaining));
      let response;
      try{
        response=await fetchImpl(gateway.url,{method:'POST',
          headers:{'Content-Type':'application/json',Authorization:'Bearer '+gateway.grant},
          body:JSON.stringify({call_id:callId,name,arguments:args,...(observationPolicy?{observation_policy:observationPolicy}:{})}),
          signal:signal?AbortSignal.any([signal,deadline]):deadline});
      }catch(error){
        signal?.throwIfAborted();
        throw failure('gateway_connection_failed',true);
      }
      if(!response.ok){
        let code,validation,gatewayStatus,executed,retryable;
        try{const body=await response.json();code=body.error;validation=body.validation_errors;gatewayStatus=body.gateway_observed_status;executed=body.executed;retryable=body.retryable;}catch{}
        signal?.throwIfAborted();
        if(!publicErrors.has(code))code='gateway_request_failed';
        if(code==='gateway_transport_failed'&&executed===false&&retryable===true){
          throw new Error('gateway_transport_failed; not executed (transient gateway connection interruption); you may retry after a brief pause or continue other work.');
        }
        throw failure(code,resourceErrors.has(code)||response.status>=500,code==='gateway_arguments_invalid'?validation:[],gatewayStatus);
      }
      const value=await response.json(),receipt=value.observation;
      if(typeof value.result_json!=='string'||receipt?.kind!=='external_gateway_observation'||
          receipt.task_id!==gateway.taskId||receipt.tool_call_id!==callId||receipt.tool!==name||
          receipt.catalog_revision!==gateway.catalog.revision||
          receipt.tool_schema_sha256!==gateway.catalog.tool_hashes[name])throw new Error('gateway receipt identity changed');
      const ledger=gatewayUseLedger(config);
      const result=await boundToolResult({content:[{type:'text',text:value.result_json}],details:receipt,isError:value.is_error===true},
        {cwd,toolName:name,callId,storageCallId:receipt.reused_from??callId,retain:true,
          maxChars:config.runtimeLimits?.tool_result_inline_chars??24000,projectStructured:true});
      const saved=savedToolObservation(result);
      let raw;try{raw=JSON.parse(value.result_json);}catch{}
      const source=raw?.structuredContent??raw;
      const decision=saved&&value.is_error!==true?decisionContext(config,name,args,source,callId):{};
      const observation=saved&&{...saved,receipt,digest:gatewayDigest(source,callId,decision),
        keepPreview:Boolean(decision.declaration_policy),
        ...(Object.keys(decision).length?{decision}:{}),
        observedAt:receipt.observed_at?Date.parse(receipt.observed_at):Date.now(),
        ok:value.is_error!==true&&!['error','failed','denied'].includes(source?.status)};
      ledger.record(name,callId,observation);
      if(typeof config.researchTaskId==='string')ledger.record(name,'native-observation:'+config.researchTaskId+':'+createHash('sha256').update(callId).digest('hex'),observation);
      if(saved)result.content=[...result.content,{type:'text',text:JSON.stringify({observation_ref:callId,
        ...(receipt.reused_from?{reused:true,original_observation_ref:receipt.reused_from,observed_at:receipt.observed_at}:{}),
        ...decision,
        base_pointer:'',instruction:'Task-issued observation reference. Pass observation_ref to agent_observation_read, or use composition tools.read/tools.inspect at the root. Reuse this result; no source call is needed.'})}];
      return result;
    }
  }));
}
