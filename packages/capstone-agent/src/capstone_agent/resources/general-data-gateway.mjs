// The host supplies this task-bound relay and catalog. Upstream credentials
// and endpoint selectors are never tool parameters or native task inputs.
import {boundToolResult,readHistoricalObservation,savedToolObservation} from './tool-result-context.mjs';
import {createHash} from 'node:crypto';
import {gatewayUseLedger,gatewayToolDescription} from './gateway-tool-use.mjs';
import {setTimeout as wait} from 'node:timers/promises';
import {isDeepStrictEqual} from 'node:util';
import {automaticContinuation,observedAction} from './observed-action.mjs';
import {createToolIdentityResolver} from './tool-identity.mjs';
import {
  checkNationalFeatureBatch,
  checkNationalFeatureCall,
  inspectNationalFeatureReceipt,
  recordNationalFeatureFailure,
} from './national-features-adapter.mjs';

export function createHistoricalGatewayFollow(observations,catalog,admittedNames,invoke,deadlineAt=Infinity){
  const identities=createToolIdentityResolver(catalog,admittedNames);
  const allowedKeys=new Set(['historical_call_id','pointer','max_steps','max_wait_ms']);
  const nextContinuation=source=>automaticContinuation(source,tool=>identities.resolve(tool));
  return {
    name:'agent_gateway_follow',label:'Follow saved gateway action',executionRole:'orchestrator',
    description:'Execute one exact action from an admitted historical gateway receipt. Set max_steps>1 to follow unique page or polling actions on that same tool until completion, a choice or a stop signal. Supply its historical call ID and action pointer, for example /provenance/agent_guidance/next_actions/0. Never reconstruct action arguments.',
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
      if(maxSteps>1&&action.waitMs>maxWaitMs)throw Error('Returned wait exceeds the follow budget');
      if(action.waitMs>=deadlineAt-Date.now())throw Error('Returned wait exceeds the task deadline');
      if(action.waitMs)await wait(action.waitMs,undefined,{signal});
      signal?.throwIfAborted();
      let latest=await invoke(name,action.args,{callId:callId+':follow',signal});
      if(maxSteps===1)return {content:latest.content,isError:latest.isError};
      let stepsExecuted=1,waitedMs=action.waitMs||0;
      const submitted=[action.args];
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
        const nextAction=nextContinuation(parsed);
        if(!nextAction||nextAction.name!==name||'preparation_ref' in nextAction.args||
            ['job_ref','job_id'].some(key=>!isDeepStrictEqual(action.args[key],nextAction.args[key])))break;
        const polling=state==='running'||state==='queued'||parsed.data?.background_running===true;
        const sameJob=['job_ref','job_id'].some(key=>typeof action.args[key]==='string'&&action.args[key]);
        if(!(polling&&sameJob)&&submitted.some(args=>isDeepStrictEqual(args,nextAction.args)))break;
        const stepWait=nextAction.waitMs>0?nextAction.waitMs:
          (state==='running'||state==='queued'||parsed.data?.background_running?1500:0);
        if(waitedMs+stepWait>maxWaitMs||stepWait>=deadlineAt-Date.now())break;
        if(stepWait>0){await wait(stepWait,undefined,{signal});waitedMs+=stepWait;}
        signal?.throwIfAborted();
        stepsExecuted++;
        submitted.push(nextAction.args);
        latest=await invoke(nextAction.name,nextAction.args,{callId:`${callId}:follow:${stepsExecuted}`,signal});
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
  !['job_ref','job_id','preparation_ref'].some(key=>Object.hasOwn(args??{},key));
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
    signal?.throwIfAborted();
    deadline.throwIfAborted();
    if(!response.ok||result?.catalog_revision!==gateway.catalog.revision||result?.executed!==false)
      throw Error('Selected contract load failed: '+(publicErrors.has(result?.error)?result.error:'gateway_contract_invalid'));
    for(const name of missing){
      const original=gateway.catalog.tools[name],exact=result.tools?.[name];
      if(!exact||!Object.hasOwn(result.tools,name)||!exact.inputSchema||typeof exact.inputSchema!=='object'||
          Array.isArray(exact.inputSchema)||exact.name!==original.name||
          exact.progressive?.tool_key!==original.progressive.tool_key||
          exact.progressive?.tool_contract_revision!==original.progressive.tool_contract_revision||
          !gateway.catalog.tool_hashes?.[name]||result.tool_hashes?.[name]!==gateway.catalog.tool_hashes[name])
        throw Error('Selected contract identity changed');
    }
    // A schema response may not extend the grant or replace a sibling.
    for(const name of missing)gateway.catalog.tools[name]=result.tools[name];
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
  checkNationalFeatureBatch(gateway,calls);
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

const jobProgressHistory=new WeakMap();

function recordJobProgress(gateway,data){
  if(!gateway||!data||typeof data!=='object')return;
  const jobId=typeof data.job_id==='string'&&data.job_id?data.job_id
    :typeof data.job_ref==='string'&&data.job_ref?data.job_ref:null;
  const completed=data.completed_shards,total=data.total_shards;
  if(!jobId||!Number.isFinite(completed)||!Number.isFinite(total)||total<=0)return;
  const state=typeof data.state==='string'?data.state:'';
  if(!['running','queued','paused'].includes(state))return;
  let perGateway=jobProgressHistory.get(gateway);
  if(!perGateway){perGateway=new Map();jobProgressHistory.set(gateway,perGateway);}
  const now=Date.now();
  const existing=perGateway.get(jobId);
  if(!existing){
    perGateway.set(jobId,{firstAt:now,firstCompleted:completed,lastAt:now,lastCompleted:completed});
  }else{
    existing.lastAt=now;
    existing.lastCompleted=Math.max(existing.lastCompleted,completed);
  }
  const entry=perGateway.get(jobId);
  const remaining=Math.max(0,total-completed);
  const percent=Math.round((completed/total)*1000)/10;
  let rate=null;
  const deltaShards=completed-entry.firstCompleted;
  const deltaSec=(now-entry.firstAt)/1000;
  if(deltaShards>0&&deltaSec>=1){
    rate=deltaShards/deltaSec;
  }else if(Array.isArray(data.recent_attempts)&&data.recent_attempts.length>=2){
    const times=data.recent_attempts
      .map(item=>typeof item?.updated==='number'&&Number.isFinite(item.updated)?item.updated
        :typeof item?.created==='number'&&Number.isFinite(item.created)?item.created:null)
      .filter(t=>t!==null).sort((a,b)=>a-b);
    if(times.length>=2&&times[times.length-1]-times[0]>=1){
      const span=times[times.length-1]-times[0];
      const shardIds=new Set(data.recent_attempts.map(item=>item?.shard).filter(s=>Number.isFinite(s)));
      if(shardIds.size>=2){
        rate=(shardIds.size-1)/span;
      }
    }
  }
  const eta=rate&&rate>0?{
    observed_shards_per_second:Math.round(rate*1000)/1000,
    estimated_remaining_seconds:Math.ceil(remaining/rate),
  }:{};
  return {
    job_id:jobId,
    state,
    completed_shards:completed,
    total_shards:total,
    remaining_shards:remaining,
    percent,
    ...eta,
    guidance:rate&&rate>0
      ?'Background job is actively advancing; continue waiting with wait_seconds>=15 (or follow next_actions) until terminal state before running series analysis.'
      :'Background job is still pending/running without new completed shards yet; wait briefly before checking status again.',
  };
}

function recoverableFailedJob(source){
  if(!source||typeof source!=='object'||Array.isArray(source))return null;
  const data=source.data;
  if(!data||typeof data!=='object'||Array.isArray(data))return null;
  const failure=data.failure;
  if(data.state!=='failed'||!failure||typeof failure!=='object'||failure.explicit_retry_required!==true)return null;
  const jobId=typeof data.job_id==='string'&&data.job_id?data.job_id
    :typeof data.job_ref==='string'&&data.job_ref?data.job_ref:null;
  if(!jobId)return null;
  const out={job_id:jobId,state:'failed'};
  for(const key of ['completed_shards','total_shards','point_count']){
    if(Number.isSafeInteger(data[key])&&data[key]>=0)out[key]=data[key];
  }
  if(Number.isSafeInteger(failure.shard_index)&&failure.shard_index>=0)out.failed_shard_index=failure.shard_index;
  if(typeof failure.reason==='string'&&failure.reason.length<=64)out.reason=failure.reason;
  out.guidance='Committed shards remain saved in gateway storage. Wait for any concurrent background fetch to finish, then resume from this exact job_id using fetch_national_measurements({job_id:"'+jobId+'",retry_failed:true,background:true}) instead of starting a new job or abandoning the task.';
  return out;
}

function wideTableRouteHint(name,source,rawText){
  const text=typeof rawText==='string'?rawText:'';
  const code=source?.data?.code??source?.code??'';
  const isResolveTool=typeof name==='string'&&name.includes('resolve_gateway_metric_query');
  const unresolved=(code==='dictionary_binding_unresolved')
    ||text.includes('dictionary_binding_unresolved')
    ||/no verified wide[- ]table route/i.test(text);
  if(!isResolveTool&&!unresolved)return null;
  if(!unresolved&&source?.status!=='error')return null;
  return 'A missing wide-table route (dictionary_binding_unresolved) only means no precomputed wide-table binding matched; it does NOT mean the national measurement bus lacks data. Query search_national_directory(kind="metrics", queries=[...]) to confirm metric codes and measurement method, then call prepare_national_measurement_query directly for the target object and window.';
}

function decisionContext(config,name,args,source,ref){
  const gateway=config.dataGateway;
  const context={};
  const data=source?.data;
  const summary=source?.calculation?.sample_summary;
  if(source?.status==='ok'&&summary?.basis==='returned_source_samples'&&
      data?.data_ref&&data.data_ref===args.data_ref&&summary.unit===data.unit&&
      Array.isArray(data.points)&&data.points.length>0&&summary.valid_points===data.points.length&&
      JSON.stringify(summary).length<=2048){
    context.sample_window={data_ref:data.data_ref,summary,
      note:'These are samples in this window. Distinguish sums of interval energy from power-based estimates. Cite this data_ref and coverage. Report ties from points if maximum_times_complete is false. A difference alone does not establish its cause.'};
  }
  if(data?.partition_summary||Array.isArray(data?.metrics)&&data.metrics.some(m=>m?.query_options?.length)){
    context.coverage_policy='Use observed mapping IDs, object references and revisions. Check partition availability once per common mapping and year. Confirm a missing physical partition before stopping. Empty results, incomplete scans and parameter errors do not prove absence. Verify missing definitions separately. Check exact schemas before batching.';
  }
  if(data?.business_resolution||Array.isArray(data?.business_resolutions)){
    context.source_binding_policy='量测数据源编号需由该对象和指标的源记录或已核实绑定确认。对象表名不能当作数据源编号。缺少绑定时分别核对具体指标，不能把单个参数组合返回零点解释为全天无数据。';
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
  if(source?.status==='partial'&&['running','queued','paused'].includes(data?.state)){
    const jobProgress=recordJobProgress(gateway,data);
    if(jobProgress)context.job_progress=jobProgress;
  }
  if(args?.kind==='tables'&&Array.isArray(data?.rows)&&data.rows.length===0&&Array.isArray(data?.query_hits)){
    context.empty_directory_hint='0 rows matched in table directory. Table directory search matches table/topic names, not specific entity names; query the relevant model table directly to resolve an entity ID instead of repeating table directory searches.';
  }else if(args?.kind==='metrics'&&Array.isArray(data?.rows)&&data.rows.length===0){
    if(typeof args?.query==='string'&&/\s/.test(args.query.trim())&&!Array.isArray(args?.queries)){
      context.empty_directory_hint='0 rows matched when searching multiple space-separated terms in query. Pass multiple metric codes or keywords as an array via queries:[...] instead of joining them in query.';
    }else if(args?.object_code||args?.object_type||args?.table_name){
      context.empty_directory_hint='0 rows matched with object_code/object_type/table_name filter applied. Retry search_national_directory(kind="metrics", queries=[...]) WITHOUT object_code/object_type/table_name to locate metrics whose definition table differs from the object table.';
    }
  }
  const featureProjection=inspectNationalFeatureReceipt(gateway,name,args,source,ref);
  if(featureProjection)context.national_features_projection=featureProjection;
  return context;
}

export function createDataGatewayTools(config,{fetchImpl=globalThis.fetch,cwd=config.toolResultCwd}={}) {
  const gateway=config.dataGateway;
  if(!gateway)return [];
  let stopped;
  function failure(code,stop=false,validation=[],gatewayStatus){
    const types=new Set(['null','boolean','object','array','string','integer','number']);
    const bounds=new Set(['minimum','maximum','exclusiveMinimum','exclusiveMaximum','minItems','maxItems','minLength','maxLength']);
    const details=Array.isArray(validation)?validation.slice(0,8).filter(item=>item&&typeof item.path==='string'&&item.path.length<=256&&typeof item.rule==='string'&&item.rule.length<=64&&(types.has(item.actual_type)||item.actual_type==='missing'&&item.rule==='required')).map(item=>({path:item.path,rule:item.rule,actual_type:item.actual_type,...(types.has(item.expected)?{expected:item.expected}:{}),...(bounds.has(item.rule)&&typeof item.bound==='number'&&Number.isFinite(item.bound)?{bound:item.bound}:{}),...(Array.isArray(item.allowed_values)?{allowed_values:item.allowed_values.slice(0,16)}:{}),...(typeof item.pattern==='string'?{pattern:item.pattern.slice(0,128)}:{}),...(Array.isArray(item.unexpected_keys)?{unexpected_keys:item.unexpected_keys.slice(0,8)}:{}),...(Array.isArray(item.allowed_keys)?{allowed_keys:item.allowed_keys.slice(0,16)}:{})})):[];
    const observedStatus=code==='gateway_result_body_unavailable'&&['ok','partial','unavailable','error','failed','cancelled'].includes(gatewayStatus)
      ? ' 网关回执确认的执行状态：'+gatewayStatus+'。业务响应体不可用。' : '';
    if(details.some(item=>item.rule==='object_table_is_not_measurement_source'))
      return new Error('本次未执行。data_source_id 误用了对象表名。请分别核对当前对象、指标的源记录或已核实绑定，使用量测数据源编号。无法确认时只报告绑定缺失。');
    if(details.some(item=>item.rule==='object_id_is_not_measurement_source'))
      return new Error('本次未执行。data_source_id 误用了对象编号。请分别核对当前对象、指标的源记录或已核实绑定，使用量测数据源编号。无法确认时只报告绑定缺失。');
    if(details.some(item=>item.rule==='metric_id_is_not_measurement_source'))
      return new Error('本次未执行。data_source_id 误用了指标编号（metric_id）。请先调用 discover_national_measurements(method="...", lookup_source=true) 获取真实量测数据源编号。');
    const message=(code==='gateway_result_body_unavailable'?'原业务响应不可用，请查回原调用记录。 code='+code:
      code==='gateway_operation_retry_blocked'?'当前操作禁止自动重放；请先核对原失败诊断、连接和源端执行状态。 code='+code:code)+observedStatus+
      (code==='gateway_arguments_invalid'?'':'; do not retry this call')+
      (details.length?'; not executed; correct arguments using the exact contract: '+JSON.stringify(details):'')+(stop?
      ' or probe other gateway tools in this task. Report this failure only; gateway-wide availability is unverified.':'');
    if(stop)stopped=message;
    return new Error(message);
  }
  return Object.entries(gateway.catalog.tools).map(([name,schema])=>({
    name,label:name,description:gatewayToolDescription(schema,config.runtimeLimits?.tool_summary_chars)??name,parameters:schema.inputSchema,
    async execute(callId,args,signal,_onUpdate,context){
      await resolveGatewayContracts(config,[name],{signal,fetchImpl});
      const observationPolicy=context?.[gatewayInvocationOptions];
      checkNationalFeatureCall(gateway,name,args);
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
        let code,validation,gatewayStatus,executed,retryable,sourceLimit;
        try{const body=await response.json();code=body.error;validation=body.validation_errors;gatewayStatus=body.gateway_observed_status;sourceLimit=body.source_limit;executed=body.executed;retryable=body.retryable;}catch{}
        signal?.throwIfAborted();
        if(!publicErrors.has(code))code='gateway_request_failed';
        if(retryable===false&&Number.isSafeInteger(sourceLimit?.retry_after_seconds)&&
            sourceLimit.retry_after_seconds>=1&&sourceLimit.retry_after_seconds<=300&&
            ['in_flight','cooldown','result_unknown'].includes(sourceLimit.reason)){
          const situation=executed===false?'本次请求已在本地拦截。':'原请求结果未知。';
          throw Error(situation+'网关回源受限，建议至少等待 '+sourceLimit.retry_after_seconds+
            ' 秒。保留已有结果和任务编号，可查本地状态。请勿自动重放、换接口或拆分窗口。 code='+code);
        }
        if(code==='gateway_transport_failed'&&executed===false&&retryable===true){
          throw new Error('gateway_transport_failed; not executed (transient gateway connection interruption); you may retry after a brief pause or continue other work.');
        }
        if(code==='gateway_timeout'||response.status===429){
          recordNationalFeatureFailure(gateway,name,args,{errorCode:response.status===429?'rate_limit':code});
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
      const recoverable=recoverableFailedJob(source);
      const wideTableHint=value.is_error===true||source?.status==='error'
        ?wideTableRouteHint(name,source,value.result_json):null;
      const bgWorkerLimitHint=(name.endsWith('fetch_national_measurements')&&source?.status==='error'
        &&Array.isArray(source?.gaps)&&source.gaps.some(g=>g?.reason==='invalid_query')
        &&source?.provenance?.source_access_attempted===false
        &&source?.provenance?.source_requests===0)
        ?'fetch_national_measurements returned invalid_query with 0 source calls, typically because Data Gateway background_workers (max 2 concurrent background jobs) are currently busy. Wait for active background jobs to finish, then call fetch_national_measurements(job_id=..., background=true) again with the same job_id.'
        :null;
      const decision=saved&&value.is_error!==true
        ? {...decisionContext(config,name,args,source,callId),...(recoverable?{recoverable_job:recoverable}:{}),...(wideTableHint?{wide_table_route_hint:wideTableHint}:{}),...(bgWorkerLimitHint?{background_worker_limit_hint:bgWorkerLimitHint}:{})}
        : (()=>{
          const f=recordNationalFeatureFailure(gateway,name,args,{source,ref:callId});
          return {...(f?{national_features_projection:{failure:f}}:{}),...(recoverable?{recoverable_job:recoverable}:{}),...(wideTableHint?{wide_table_route_hint:wideTableHint}:{}),...(bgWorkerLimitHint?{background_worker_limit_hint:bgWorkerLimitHint}:{})};
        })();
      const observation=saved&&{...saved,receipt,...(Object.keys(decision).length?{decision}:{}),
        observedAt:receipt.observed_at?Date.parse(receipt.observed_at):Date.now(),
        ok:value.is_error!==true&&!['error','failed','denied'].includes(source?.status)};
      ledger.record(name,callId,observation);
      if(typeof config.researchTaskId==='string')ledger.record(name,'native-observation:'+config.researchTaskId+':'+createHash('sha256').update(callId).digest('hex'),observation);
      const allowed=config.applicationPolicy?.allowed_tools??[];
      const reader=allowed.includes('agent_observation_read')?
        'Use agent_observation_read with this observation_ref if needed. Load the reader first if inactive.':
        config.toolComposition&&['agent_tools_execute','bash','write'].every(tool=>allowed.includes(tool))?
        'If needed call agent_tools_execute with tools:[] and a program using await tools.read(ref, pointer), where ref is this observation_ref.':
        'Only use a reader exposed for this task.';
      if(saved){
        result.content=[...result.content,{type:'text',text:JSON.stringify({observation_ref:callId,
          ...(receipt.reused_from?{reused:true,original_observation_ref:receipt.reused_from,observed_at:receipt.observed_at}:{}),
          ...decision,
          base_pointer:'',instruction:'Task-issued observation reference. Reuse this result without another source call. '+reader})}];
      }else if(Object.keys(decision).length){
        result.content=[...result.content,{type:'text',text:JSON.stringify(decision)}];
      }
      return result;
    }
  }));
}
