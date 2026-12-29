// Returned actions are copied from host observations, never from model-edited
// response objects. Identity/schema/grant checks remain on the ordinary call path.
import {isDeepStrictEqual} from 'node:util';

const record=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const blocked=item=>item?.requires_confirmation||item?.approval_required||item?.requires_approval||
  item?.cost_exceeded||item?.replan_required||item?.execution_allowed===false||item?.retry_same_request===false;
const actionShape=item=>record(item)&&typeof item.tool==='string'&&item.tool.trim()!==''&&record(item.arguments);

export function navigationState(source){
  const provenance=source?.provenance;
  if(!record(provenance)||!Object.hasOwn(provenance,'navigation'))return null;
  const nav=provenance.navigation,actions=provenance.next_actions;
  if(nav?.schema!=='gateway-navigation/1'||nav.repeat_same_input!==false||
     typeof nav.requires_choice!=='boolean'||!Array.isArray(actions)||nav.action_count!==actions.length||
     !actions.every(actionShape))return 'invalid';
  const {decision,requires_choice:choice}=nav;
  if(actions.length)return decision==='review'||decision==='ready'&&!choice?decision:'invalid';
  return decision==='stop'||decision===(choice?'clarify':'done')?decision:'invalid';
}

export function canFollow(admitted,terminal,offered,automatic,review,unique){
  return admitted&&!terminal&&offered&&(!automatic||unique&&!review);
}

function permitted(source,action,automatic){
  const {data,provenance}=source??{},state=navigationState(source);
  if(provenance!==undefined&&(!record(provenance)||
     ['agent_guidance','source_access_policy'].some(key=>provenance[key]!==undefined&&!record(provenance[key]))))return false;
  const parts=[source,data,provenance,provenance?.agent_guidance,action];
  const stopped=parts.some(blocked)||provenance?.source_access_policy?.retryable===false||
    (['error','failed','unavailable','denied','partial'].includes(source?.status)&&provenance?.retry_policy==='explicit_only')||
    ['ambiguous','incomplete','no_common_source'].includes(data?.window_check?.state)||
    (!provenance?.next_actions?.length&&['needs_component_selection','needs_business_scope','needs_metric_disambiguation',
      'needs_object_disambiguation','needs_data_source_selection','needs_confirmation'].includes(data?.business_resolution?.state))||
    ['invalid','stop','done','clarify'].includes(state);
  const offered=state===null||(!stopped&&provenance.next_actions.some(item=>isDeepStrictEqual(item,action)));
  const admitted=['ok','partial'].includes(source?.status)||state===null&&(!source?.status||source.status==='success');
  return canFollow(admitted,stopped,offered,automatic,
    state==='review'||parts.some(part=>part?.choice_points?.length),state===null||provenance?.next_actions?.length===1);
}

// Use the same receipt check for native history, in-program jobs and pages.
// A cursor helper may have an explicit page pointer without a has_more flag.
export function automaticContinuation(source,resolve,{pointer,job=false}={}){
  const {data,provenance}=source??{};
  if(!['ok','success','partial'].includes(source?.status)||!record(data)||data.complete===true||data.has_more===false||
     (data.state!==undefined&&!['running','queued'].includes(data.state)&&!(data.state==='paused'&&data.background_running===true)))return null;
  const polling=['running','queued'].includes(data.state)||data.background_running===true;
  if(job&&!polling||!job&&!pointer&&!polling&&!(data.complete===false||data.has_more===true||data.next_cursor))return null;
  const pointers=new Set();
  if(pointer)pointers.add(pointer);
  for(const [base,items] of [['/provenance/agent_guidance',provenance?.agent_guidance?.next_actions],
                              ['/provenance',provenance?.next_actions]]){
    if(items===undefined)continue;
    if(!Array.isArray(items)||items.length>1)return null;
    if(items.length)pointers.add(base+'/next_actions/0');
  }
  for(const key of ['next_action','next'])if(record(data[key]))pointers.add('/data/'+key);
  const records=new Map([['cur',{value:source,ok:true}]]);
  let result;
  for(const path of pointers){
    try{
      const raw=observationPointer(source,path);
      if(!permitted(source,raw,true))return null;
      const candidate=observedAction(records,'cur',path);
      const name=resolve(candidate.name);
      if('preparation_ref' in candidate.args||result&&(result.name!==name||
        result.delay!==(raw.not_before_seconds??0)||result.wait!==(raw.wait_ms??0)||
        !isDeepStrictEqual(result.args,candidate.args)))return null;
      for(const key of ['job_ref','job_id']){
        if(data[key]!==undefined&&candidate.args[key]!==data[key])return null;
      }
      result={name,args:candidate.args,delay:raw.not_before_seconds??0,wait:raw.wait_ms??0,
              pointer:result?.pointer??path,waitMs:Math.max(result?.waitMs??0,candidate.waitMs)};
    }catch{return null;}
  }
  if(!result)return null;
  const {delay,wait,...continuation}=result;
  return continuation;
}

export class ObservationPointerError extends Error {}
export function observationPointer(value,path=''){
  if(typeof path!=='string'||(path!==''&&!path.startsWith('/')))throw Error('/pointer: expected a JSON pointer; use empty string for the root');
  let parent='';
  for(const encoded of (path===''?[]:path.slice(1).split('/'))){
    const key=encoded.replace(/~1/g,'/').replace(/~0/g,'~');
    if(value===null||typeof value!=='object'||!Object.hasOwn(value,key)){
      const keys=value&&typeof value==='object'?Object.keys(value):[];
      throw new ObservationPointerError('/pointer: source field missing; '+JSON.stringify({
        pointer:path.slice(0,256),parent_pointer:parent.slice(0,256),
        parent_type:value===null?'null':Array.isArray(value)?'array':typeof value,
        available_keys:keys.slice(0,16).map(k=>k.slice(0,80)),keys_truncated:keys.length>16,
      })+'; tools.read returns the selected field directly, without a value wrapper. Read an existing field from the same reference; do not repeat the upstream call');
    }
    value=value[key];parent+='/'+encoded;
  }
  return value;
}
export function observationRecordPointer(record,path=''){
  const prefix=record.envelope_pointer;
  if(prefix&&typeof path==='string'&&(path===prefix||path.startsWith(prefix+'/')))path=path.slice(prefix.length);
  return observationPointer(record.value,path);
}
export function readObservation(records,ref,path){
  const record=records.get(ref);
  if(!record)throw Error('/ref: Unknown observation reference; use an exact task-issued observation_ref, tools.call/completed_calls ref or full_result object. Call/source identifiers work only when issued and retained by this task; do not reconstruct them or use another task\'s references.');
  return structuredClone(observationRecordPointer(record,path));
}
export function observedAction(records,ref,path){
  const record=records.get(ref);
  if(!record)throw Error('/ref: Unknown observation reference');
  if(record.ok!==true)throw Error('/ref: action source was not a successful observation');
  const value=readObservation(records,ref,path);
  if(!value||typeof value!=='object'||typeof value.tool!=='string'||!value.arguments||
      typeof value.arguments!=='object'||Array.isArray(value.arguments))throw Error('/pointer: expected an observed action with tool and arguments');
  const source=record.value?.structuredContent??record.value;
  if(!permitted(source,value,false))throw Error('/pointer: gateway action requires review or is unavailable');
  const waits=[value.not_before_seconds,source?.data?.poll_after_seconds].filter(v=>v!==undefined);
  if(value.wait_ms!==undefined){
    if(!Number.isFinite(value.wait_ms)||value.wait_ms<0)throw Error('/pointer: invalid returned wait duration');
    waits.push(value.wait_ms/1000);
  }
  if(waits.some(v=>typeof v!=='number'||!Number.isFinite(v)||v<0||v>120))throw Error('/pointer: invalid returned wait duration');
  return {name:value.tool,args:structuredClone(value.arguments),
    waitMs:Math.max(0,(record.observedAt??Date.now())+Math.max(0,...waits)*1000-Date.now())};
}
