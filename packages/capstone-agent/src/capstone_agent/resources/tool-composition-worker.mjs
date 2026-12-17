import {spawn} from 'node:child_process';
import {runInNewContext} from 'node:vm';
import {createToolIdentityResolver} from './tool-identity.mjs';
import {ObservationPointerError,observationPointer} from './observed-action.mjs';
let seq=0;const pending=new Map();
const unconsumed=new Set(),inFlight=new Set();
function missingAwait(kinds){
  const error=Error(JSON.stringify({code:'composition_unawaited_helper',helpers:[...new Set(kinds)],
    instruction:'Use await for asynchronous helpers before inspecting, transforming or serializing their results. Reuse completed_calls; do not repeat source retrieval.'}));
  error.code='composition_unawaited_helper';return error;
}
function tracked(kind,promise){
  const record={kind,promise};inFlight.add(record);
  if(kind!=='print')unconsumed.add(record);
  // Observe rejection even when model code forgets to consume this handle.
  promise.then(()=>inFlight.delete(record),()=>inFlight.delete(record));
  const consume=(method,args)=>{unconsumed.delete(record);return promise[method](...args);};
  return {then:(...args)=>consume('then',args),catch:(...args)=>consume('catch',args),
    finally:(...args)=>consume('finally',args),toJSON(){throw missingAwait([kind]);}};
}
const drain=async()=>{while(inFlight.size)await Promise.allSettled([...inFlight].map(record=>record.promise));};
const request=(kind,args)=>{
  let complete,fail;
  const promise=new Promise((resolve,reject)=>{complete=resolve;fail=reject;});
  const id=++seq;pending.set(id,{resolve:complete,reject:fail});
  const handle=tracked(kind,promise);process.send({kind,id,...args});return handle;
};
process.on('message',async message=>{
  if(message.kind==='reply'){const p=pending.get(message.id);if(p){pending.delete(message.id);message.error?p.reject(Error(message.error)):p.resolve(message.value);}return;}
  if(message.kind!=='start')return;
  const identities=createToolIdentityResolver(message.schemas);
  const saveContext=(name,spec)=>request('save',{name,spec});
  const loadContext=path=>request('load',{path});
  const tools={call:(name,args,options)=>request('call',{name:identities.resolve(name),args,options}),
    batch:async (calls,options)=>{
      const plan=await request('preflight',{calls,options});
      return Promise.all(Array.from({length:plan.count},(_,index)=>request('call',{batchRef:plan.ref,index})));
    },
    plan:(calls,options)=>request('plan',{calls,options}),
    table:spec=>request('table',{spec}),
    tableStage:spec=>request('table_stage',{spec}),
    tableProgress:name=>request('table_progress',{name}),
    tablePublish:name=>request('table_publish',{name}),
    read:(ref,pointer,page)=>request('read',{ref,pointer,page}),
    inspect:(ref,pointer='')=>request('inspect',{ref,pointer}),
    follow:(ref,pointer)=>request('follow',{ref,pointer}),
    awaitJob:async(initialRef,options={})=>{
      if(typeof initialRef!=='string'||!initialRef)throw Error('awaitJob expects an issued observation ref');
      if(options!==undefined&&(!options||typeof options!=='object'||Array.isArray(options)))
        throw Error('awaitJob options must be an object');
      const maxSteps=Number.isSafeInteger(options?.max_steps)?Math.min(Math.max(1,options.max_steps),16):16;
      const pollMs=Number.isSafeInteger(options?.poll_ms)?Math.min(Math.max(0,options.poll_ms),30000):2000;
      const maxWaitMs=Number.isSafeInteger(options?.max_wait_ms)?Math.min(Math.max(0,options.max_wait_ms),120000):90000;
      const findAction=doc=>{
        for(const ptr of ['/provenance/agent_guidance/next_actions/0','/provenance/next_actions/0','/data/next_action','/data/next']){
          try{
            const act=observationPointer(doc,ptr);
            if(act&&typeof act.tool==='string'&&act.arguments&&typeof act.arguments==='object'&&!Array.isArray(act.arguments))
              return {ptr,act};
          }catch(error){
            if(!(error instanceof ObservationPointerError))throw error;
          }
        }
        return null;
      };
      let currentRef=initialRef,steps=0,waitedMs=0,last=await tools.read(initialRef,'');
      while(steps<maxSteps){
        const state=last?.data?.state,status=last?.status;
        if(status==='error'||state==='failed'||state==='cancelled'||state==='succeeded'||state==='completed'||last?.data?.replan_required)break;
        const found=findAction(last);
        if(!found)break;
        const waitMs=Number.isFinite(found.act.wait_ms)?Math.max(0,found.act.wait_ms):
          (state==='running'||state==='queued'||last?.data?.background_running?pollMs:0);
        if(waitedMs+waitMs>maxWaitMs)break;
        if(waitMs>0){await new Promise(resolve=>setTimeout(resolve,waitMs));waitedMs+=waitMs;}
        const next=await tools.follow(currentRef,found.ptr);
        steps++;currentRef=next.ref;last=next.value;
        if(!next.ok||(last?.status==='ok'&&!findAction(last)))break;
      }
      return {final_ref:currentRef,steps,waited_ms:waitedMs,status:last?.status??null,
        state:last?.data?.state??null,data:last?.data??null,gaps:last?.gaps??[]};
    },
    followPages:async(cursor,nextPointer,maxPages,savePage)=>{
      const live=typeof cursor?.ref==='string',historical=typeof cursor?.historicalCallId==='string';
      if(live===historical||typeof cursor.pointer!=='string'||!cursor.pointer.startsWith('/')||
          typeof nextPointer!=='string'||!nextPointer.startsWith('/')||!Number.isSafeInteger(maxPages)||
          maxPages<1||maxPages>message.callLimit||typeof savePage!=='function')
        throw Error('followPages expects an issued action cursor, next-action pointer, page limit and save callback');
      let next=cursor,pages=0;
      while(next&&pages<maxPages){
        const page=next.historicalCallId===undefined
          ?await tools.follow(next.ref,next.pointer)
          :await request('follow',{historicalCallId:next.historicalCallId,pointer:next.pointer});
        if(!page.ok||!['ok','success','partial'].includes(page.status))return {pages,next,blocked:page.ref};
        let action;
        try{action=observationPointer(page.value,nextPointer);}catch(error){
          if(!(error instanceof ObservationPointerError))throw error;
        }
        if(action!==undefined&&action!==null&&(!action||typeof action.tool!=='string'||
            !action.arguments||typeof action.arguments!=='object'||Array.isArray(action.arguments)))
          throw Error('followPages: next-action pointer did not select an action');
        const following=action==null?null:{ref:page.ref,pointer:nextPointer};
        const historicalCursor=following&&page.historicalCallId
          ?{historicalCallId:page.historicalCallId,pointer:nextPointer}:null;
        await savePage(page,following,historicalCursor);
        next=following;
        pages++;
      }
      return {pages,next};
    },
    describe:name=>message.schemas[identities.resolve(name)],
    saveContext,loadContext,
    help:()=>({
      batch:'await tools.batch([{tool, arguments}, ...]); tool is a selected registered name and arguments is an object. Results follow input order. Preflight validates the entire batch before dispatch.',
      map:'await tools.map(items, async (item,index)=>value, {concurrency?}); returns input-ordered values. Default concurrency is this program limit. Independent chains overlap; await each dependent cursor inside its mapper. On error, stop starting new items, drain active mappers and throw; completed observation refs remain recoverable. No retry.',
      read:'await tools.read(issuedRef,pointer,{offset,limit}?) returns a selected field or an array page {items,total_items,next_offset,offset}. full_result is a literal issued reference object from an observation, never an ambient variable. Inspect first, then select bounded fields.',
      saveContext:'await tools.saveContext(name,{bindings:{key:{call:issuedRef,pointer:"/data/unit"},method:{value:"declared"},missing:{unknown:true,reason:"..."}},datasets:[{name:"rows",call:issuedRef,pointer:"/data/rows"}]}); datasets is an array, not an object. Global saveContext is the same function.',
      loadContext:'await tools.loadContext(saved.path); returns {bindings,datasets:{datasetName:{data,status,provenance,gaps}}}. Global loadContext is the same function.',
      call:'await tools.call(admittedName,arguments); returns {tool,ref,ok,status,data,value,...}. tool is the host-resolved registered name. Check ok before reading data.',
      python:'await tools.python(code,data) or python(code,data); identical private-workspace helper. Receives JSON stdin and returns stdout as text. It grants no additional tools, source access or host permissions.',
      describe:'tools.describe(admittedName) returns the exact admitted tool contract. Use its inputSchema and the returned result structure; do not guess parameter names or result fields.',
      inspect:'await tools.inspect(issuedRef,pointer="") returns structure and bounded field pointers, not data values. When needed, inspect and read selected fields in the same program.',
      tableStage:'await tools.tableStage({name,source:{ref,pointer},columns,key,expected_rows,partition?,next_pointer?}); saves one admitted page and its historical cursor in the same local transaction.',
      tableProgress:'await tools.tableProgress(name); reads saved row count and partition checkpoints in this task workspace.',
      tablePublish:'await tools.tablePublish(name); streams the CSV and registers it only when the exact expected row count is reached.',
      followPages:'await tools.followPages({ref,pointer},nextPointer,maxPages,async (page,next,history)=>{ /* save page and cursors together */ }); returns {pages,next} or a blocked observation. Continue next in a later program of this task. After recovery, start with {historicalCallId,pointer} only for a host-admitted historical receipt. Stop at the published call limit.',
      follow:'await tools.follow(issuedRef,pointer); executes an unchanged action from an issued observation with grant/schema checks and returned waits. A returned source result reference is not an observation ref.',
      awaitJob:'await tools.awaitJob(issuedRef,{max_steps?,poll_ms?,max_wait_ms?}); follows returned next_actions (advance/fetch/poll) until completion or terminal state, returning {final_ref,steps,status,state,data,gaps}.',
    }),
    map:async(items,mapper,options={})=>{
      const concurrency=options?.concurrency??message.concurrency;
      if(!Array.isArray(items)||typeof mapper!=='function'||!options||typeof options!=='object'||Array.isArray(options)||
          Object.keys(options).some(key=>key!=='concurrency')||!Number.isSafeInteger(concurrency)||concurrency<1||concurrency>message.concurrency)
        throw Error('tools.map expects an array, async mapper and optional concurrency within the program limit');
      const out=new Array(items.length);let next=0,failed=false,failure;
      await Promise.all(Array.from({length:Math.min(concurrency,items.length)},async()=>{
        while(!failed&&next<items.length){
          const index=next++;
          try{out[index]=await mapper(items[index],index);}
          catch(error){if(!failed){failed=true;failure=error;}}
        }
      }));
      if(failed)throw failure;return out;
    }};
  for(const name of ['batch','map','followPages','awaitJob']){
    const operation=tools[name];tools[name]=(...args)=>tracked(name,operation(...args));
  }
  const python=(code,data)=>tracked('python',new Promise((resolve,reject)=>{
    const child=spawn('python3',['-c',code],{stdio:['pipe','pipe','pipe']});let output='',error='';
    child.stdout.on('data',b=>{output+=b;if(Buffer.byteLength(output)>message.outputBytes){child.kill('SIGKILL');reject(Error('Python output budget exceeded'));}});
    child.stderr.on('data',b=>{error=(error+b).slice(-4096);});child.on('error',reject);
    child.on('close',code=>code===0?resolve(output):reject(Error(error||`Python exited ${code}`)));
    child.stdin.on('error',()=>{});child.stdin.end(JSON.stringify(data));
  }));
  tools.python=python;
  try{
    if(message.calls){
      const plan=await request('preflight',{calls:message.calls.map(({tool,arguments:args})=>({tool,arguments:args}))});
      const settled=await Promise.allSettled(message.calls.map((_,index)=>request('call',{batchRef:plan.ref,index})));
      const value=settled.map((out,index)=>({... (out.status==='fulfilled'?out.value:
        {ok:false,ref:null,status:'error',execution_status:'unknown',error:String(out.reason?.message??out.reason)}),tool:identities.resolve(message.calls[index].tool),id:message.calls[index].id,index}));
      process.send({kind:'done',value});return;
    }
    if(Object.hasOwn(message,'windows')){
      // Serialize input and output within the context. Never give it host objects.
      const source=`"use strict";
        const windows=JSON.parse(${JSON.stringify(JSON.stringify(message.windows))});
        const value=(() => {
${message.program}
})();
        JSON.stringify(value, (_key, item)=>{
          if(item && typeof item.then==='function')throw Error('Result script must return synchronous JSON');
          return item;
        });`;
      const output=runInNewContext(source,Object.create(null),{
        contextCodeGeneration:{strings:false,wasm:false},microtaskMode:'afterEvaluate',
      });
      if(Buffer.byteLength(output??'null')>message.outputBytes)throw Error('Result script output exceeds the response budget');
      process.send({kind:'done',value:JSON.parse(output??'null')});return;
    }
    const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
    const value=await new AsyncFunction('tools','python','saveContext','loadContext','print',message.program)(tools,python,
      saveContext,loadContext,text=>request('print',{text:String(text)}));
    const unfinished=[...new Set([...unconsumed,...inFlight].filter(record=>record.kind!=='print').map(record=>record.kind))];
    if(unfinished.length){await drain();throw missingAwait(unfinished);}
    await drain(); // Print acknowledgements need not be explicitly awaited.
    const serialized=JSON.stringify(value,(_key,item)=>{
      if(item&&typeof item.then==='function')throw missingAwait(['async_result']);
      return item;
    });
    process.send({kind:'done',value:serialized===undefined?null:JSON.parse(serialized)});
  }catch(error){
    if(error.code==='composition_unawaited_helper')await drain();
    process.send({kind:'failed',error:String(error.message??error)});
  }
});
