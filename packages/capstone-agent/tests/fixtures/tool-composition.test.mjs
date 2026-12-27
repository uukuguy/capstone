import test from 'node:test';

test('composition reports completed dispatches across success, reuse and local failure',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};
 const t=tool(cwd,async()=>native({status:'ok',rows:[1]}),{catalog:declared});
 const call={tools:['read'],program:`await tools.call('read',{id:1});return 'ok';`};
 const first=await t.execute('first',call);
 assert.equal(first.details.completed_leaf_calls,1);
 const reuse=await t.execute('reuse',call);
 assert.equal(reuse.details.completed_leaf_calls,0);
 const failed=await t.execute('failure',{tools:['read'],program:`await tools.call('read',{id:2});throw Error('processing');`});
 assert.equal(failed.isError,true);
 assert.equal(failed.details.kind,'capstone-tool-composition/1');
 assert.equal(failed.details.completed_leaf_calls,1);
}));
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createToolCompositionTool,compositionPolicy} from '../../src/capstone_agent/resources/tool-composition.mjs';
import {rpcEvent} from '../../src/capstone_agent/resources/general-sdk.mjs';
import {boundToolResult,savedToolObservation} from '../../src/capstone_agent/resources/tool-result-context.mjs';
import {compositionSelection,createGatewayUseLedger,gatewayUseLedger} from '../../src/capstone_agent/resources/gateway-tool-use.mjs';
import {createHash} from 'node:crypto';

const catalog={revision:'catalog',tools:{data_gateway_read:{name:'read',inputSchema:{type:'object'},description:'Read selected data'}},tool_hashes:{data_gateway_read:'a'.repeat(64)}};

test('composition advertises both call forms within a bounded model-facing schema',()=>{
 const {description,parameters}=tool('/unused',async()=>{});
 assert.ok(Buffer.byteLength(JSON.stringify({description,parameters}))<=3300);
 assert.match(description,/tools\.help\(\)/);
 assert.deepEqual(parameters.oneOf.map(form=>form.required),[['calls'],['program','tools'],['paged_table']]);
});

for(const local of ['return {index:tools.inspect(r.ref)};',
 'return {text:JSON.stringify(tools.read(r.ref,"/data"))};',
 'const fields=tools.read(r.ref,"/data");return Object.keys(fields);']){
 test('unawaited observation helpers fail explicitly and retain completed source calls: '+local,()=>fixture(async cwd=>{
  let calls=0;const t=tool(cwd,async()=>{calls++;return native({value:7});});
  const result=await t.execute('forgot-await',{tools:['read'],program:`const r=await tools.call('read',{});${local}`});
  assert.equal(result.isError,true);
  const body=JSON.parse(result.content[0].text);
  assert.match(body.message,/composition_unawaited_helper/);assert.match(body.message,/await/);
  assert.equal(body.completed_calls.length,1);assert.equal(calls,1);
  const restored=await t.execute('recover-await',{tools:[],program:`return await tools.read(${JSON.stringify(body.completed_calls[0].ref)},'/data/value');`});
  assert.equal(restored.isError,false);assert.equal(JSON.parse(restored.content[0].text).result,7);
  assert.equal(calls,1);
 }));
}

test('discarded source handles drain before failure and remain recoverable',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>{calls++;await new Promise(resolve=>setTimeout(resolve,10));return native({value:7});});
 const result=await t.execute('discarded',{tools:['read'],program:`tools.call('read',{});return 'finished';`});
 assert.equal(result.isError,true);const body=JSON.parse(result.content[0].text);
 assert.match(body.message,/composition_unawaited_helper/);assert.equal(body.completed_calls.length,1);assert.equal(calls,1);
}));

test('unawaited batches drain issued calls without claiming success or retrying',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>native({value:++calls}));
 const result=await t.execute('batch-discarded',{tools:['read'],program:`tools.batch([{tool:'read',arguments:{i:1}},{tool:'read',arguments:{i:2}}]);return 'finished';`});
 assert.equal(result.isError,true);const body=JSON.parse(result.content[0].text);
 assert.match(body.message,/composition_unawaited_helper/);assert.equal(body.completed_calls.length,2);assert.equal(calls,2);
}));

test('Promise combinators and progress prints keep their supported behavior',()=>fixture(async cwd=>{
 const progress=[];const t=tool(cwd,async()=>native({value:7}),{onProgress:text=>progress.push(text)});
 const result=await t.execute('awaited',{tools:['read'],program:`
 const values=await Promise.all([tools.call('read',{}).then(r=>r.data.value).finally(()=>{}),
  tools.python('import json,sys;print(json.load(sys.stdin))',8)]);
 print('bounded progress');return values;`});
 assert.equal(result.isError,false);assert.deepEqual(JSON.parse(result.content[0].text).result,[7,'8\n']);
 assert.deepEqual(progress,['bounded progress']);
}));

test('private Python helper has identical global/tools entry points and discoverable contracts',()=>fixture(async cwd=>{
 let upstream=0;
 const t=tool(cwd,async()=>{upstream++;return native({});});
 const result=await t.execute('python-alias',{tools:[],program:`
 const answer=await tools.python('import json,sys; print(json.dumps(json.load(sys.stdin)))',{items:[1,2,3]});
 return {same:tools.python===python,answer:JSON.parse(answer),help:tools.help()};`});
 assert.equal(result.isError,false,JSON.stringify(result));
 const value=JSON.parse(result.content[0].text).result;
 assert.equal(value.same,true);assert.deepEqual(value.answer,{items:[1,2,3]});
 assert.match(value.help.python,/JSON stdin/);
 assert.match(value.help.describe,/exact/);
 assert.match(value.help.follow,/issued/);
 assert.equal(upstream,0);
}));

test('application selects eight rolling composition slots',()=>{
 assert.equal(compositionPolicy.concurrency,8);
});

test('reference pipeline fetches once and analyzes remotely without returning source rows',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);let fetches=0;const analyses=[];
 const rows=[2,4,6]; // Test server-owned data, never returned by its tools.
 const t=tool(cwd,async(_name,args)=>{
  if(args.operation==='fetch'){fetches++;return native({dataset_ref:'dataset:one'});}
  assert.equal(args.dataset_ref,'dataset:one');analyses.push(args.operation);
  return native({result_ref:'result:'+args.operation,summary:args.operation==='sum'?rows.reduce((a,b)=>a+b,0):rows.length});
 },{catalog:declared});
 const response=await t.execute('reference-chain',{tools:['read'],program:`
 const source=await tools.call('read',{operation:'fetch'});
 return tools.map(['sum','count'],async operation=>{
  const result=await tools.call('read',{operation,dataset_ref:source.data.dataset_ref});
  return result.data;
 });`});
 assert.equal(response.isError,false,JSON.stringify(response));
 const body=JSON.parse(response.content[0].text);
 assert.equal(fetches,1);assert.deepEqual(analyses.sort(),['count','sum']);
 assert.deepEqual(body.result,[{result_ref:'result:sum',summary:12},{result_ref:'result:count',summary:3}]);
 assert.equal(body.completed_calls.length,3);
 assert.equal(response.content[0].text.includes('"rows"'),false);
}));

test('one pipeline plans exact calls, reuses observations, validates mappings and publishes only valid tables',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};let count=0;
 const t=tool(cwd,async()=>{count++;return native({rows:[{day:'2025-06-15',reading:4}]});},{catalog:declared});
 const plan=[{tool:'read',arguments:{}}];
 const first=await t.execute('pipeline',{tools:['read'],program:`
 const plan=await tools.plan(${JSON.stringify(plan)},{purpose:'Compare observed rows',output:'comparison table',basis_refs:[]});
 const [r]=await tools.batch(${JSON.stringify(plan)});
 try{await tools.table({name:'comparison',sources:[{ref:r.ref,pointer:'/data/rows'}],columns:[{name:'value',pointer:'/missing',type:'number'}]});}catch(e){return {plan,ref:r.ref,error:JSON.parse(e.message)};}`});
 const initial=JSON.parse(first.content[0].text).result;assert.equal(count,1);assert.equal(initial.plan.requested_calls,1);
 assert.equal(initial.error.code,'dataset_validation_failed');assert.equal(initial.error.published,false);
 const next=await t.execute('repair',{tools:['read'],program:`
 const plan=await tools.plan(${JSON.stringify(plan)},{purpose:'Repair mapping from prior source',output:'comparison table',basis_refs:[${JSON.stringify(initial.ref)}]});
 const [r]=await tools.batch(${JSON.stringify(plan)});
 const saved=await tools.table({name:'comparison',sources:[{ref:r.ref,pointer:'/data/rows'}],columns:[{name:'value',pointer:'/reading',type:'number'}]});return {plan,saved};`});
 const result=JSON.parse(next.content[0].text);assert.equal(next.isError,false,JSON.stringify(next));assert.equal(count,1);
 assert.equal(result.result.plan.existing_observations[0].ref,initial.ref);
 assert.match(await readFile(result.result.saved.path,'utf8'),/value\n4/);
 const bad=await t.execute('foreign-plan',{tools:['read'],program:`return tools.plan(${JSON.stringify(plan)},{purpose:'Read',output:'table',basis_refs:['foreign']});`});
 assert.equal(bad.isError,true);assert.equal(count,1);
}));

test('35 successful reads are reused after local processing failure and outer native reference exposes the manifest',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};
 const ledger=createGatewayUseLedger();let count=0;
 const t=tool(cwd,async(_name,args)=>{count++;return native({rows:[{n:args.n}]});},{catalog:declared,useLedger:ledger});
 const plan=`Array.from({length:35},(_,n)=>({tool:'read',arguments:{n}}))`;
 const failed=await t.execute('processing',{tools:['read'],program:`await tools.batch(${plan});throw Error('local table mapping failed');`});
 assert.equal(failed.isError,true);assert.equal(count,35);
 const repaired=await t.execute('repair',{tools:['read'],program:`return (await tools.batch(${plan})).map(r=>r.data.rows[0].n);`});
 const result=JSON.parse(repaired.content[0].text);assert.equal(result.calls,0);assert.equal(result.reused_call_count,35);assert.equal(count,35);
 const outer='native-observation:task:'+createHash('sha256').update('repair').digest('hex');
 const read=await t.execute('inspect',{tools:[],program:`return tools.read(${JSON.stringify(outer)},'/completed_calls',{offset:0,limit:2});`});
 assert.equal(read.isError,false,JSON.stringify(read));assert.equal(JSON.parse(read.content[0].text).result.total_items,35);assert.equal(count,35);
}));

test('failed explicit refresh invalidates the older reusable snapshot and batches retain the refresh reason',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};let count=0;
 const t=tool(cwd,async()=>{count++;return count===2?{isError:true,content:[{type:'text',text:JSON.stringify({status:'error'})}]}:native({n:count});},{catalog:declared});
 await t.execute('first',{tools:['read'],program:`return tools.call('read',{});`});
 const refresh=await t.execute('refresh',{tools:['read'],program:`return tools.batch([{tool:'read',arguments:{}}],{refresh_reason:'New source version requested'});`});
 assert.equal(JSON.parse(refresh.content[0].text).completed_calls[0].refresh_reason,'New source version requested');
 const next=await t.execute('next',{tools:['read'],program:`return tools.call('read',{});`});
 assert.equal(count,3);assert.equal(JSON.parse(next.content[0].text).result.data.n,3);
}));

test('successful readonly observations survive processing failures and repeated batches reuse exact references',()=>fixture(async cwd=>{
 let count=0;
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};
 const t=tool(cwd,async(_name,args)=>{count++;await new Promise(r=>setTimeout(r,5));return native({rows:[{n:args.n}]});},{catalog:declared});
 const program=`return tools.batch([{tool:'read',arguments:{n:1}},{tool:'read',arguments:{n:1}},{tool:'read',arguments:{n:2}}]);`;
 const first=await t.execute('first',{tools:['read'],program:program.replace('return tools.batch','await tools.batch')+`throw Error('local processing failed');`});
 assert.equal(first.isError,true);assert.equal(count,2);
 const second=await t.execute('second',{tools:['read'],program});
 const body=JSON.parse(second.content[0].text);assert.equal(second.isError,false,JSON.stringify(second));
 assert.equal(count,2);assert.equal(body.calls,0);assert.equal(body.reused_call_count,3);
 assert.equal(body.completed_calls.length,3);assert.equal(body.result[0].ref,body.result[1].ref);
 assert.equal(body.result[0].reused,true);assert.ok(body.result[0].observed_at);
 const refreshed=await t.execute('refresh',{tools:['read'],program:`return tools.call('read',{n:1},{refresh_reason:'Check changed source after user update'});`});
 assert.equal(refreshed.isError,false,JSON.stringify(refreshed));assert.equal(count,3);
 const changed=await t.execute('changed',{tools:['read'],program:`return tools.call('read',{n:3});`});
 assert.equal(changed.isError,false);assert.equal(count,4);
}));

test('reuse does not include unknown semantics or failed reads; returned actions always refresh',()=>fixture(async cwd=>{
 let count=0;const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};
 const t=tool(cwd,async()=>{count++;return count===1?{isError:true,content:[{type:'text',text:JSON.stringify({status:'error'})}]}:native({next:{tool:'read',arguments:{}}});},{catalog:declared});
 const r=await t.execute('follow',{tools:['read'],program:`await tools.call('read',{});const r=await tools.call('read',{});return tools.follow(r.ref,'/data/next');`});
 assert.equal(r.isError,false,JSON.stringify(r));assert.equal(count,3);
 const unknown=tool(cwd,async()=>{count++;return native({});});
 await unknown.execute('unknown',{tools:['read'],program:`await tools.call('read',{});return tools.call('read',{});`});assert.equal(count,5);
 const invalid=await t.execute('invalid',{tools:['read'],program:`return tools.batch([{tool:'read',arguments:{}}],{refresh_reason:''});`});
 assert.equal(invalid.isError,true);assert.equal(count,5);
}));

test('batch checks every frozen argument before execution and preserves reservation on rejection',()=>fixture(async cwd=>{
 let calls=0,checked=[];
 const t=tool(cwd,async()=>{calls++;return native({n:1});},{validateCalls:async plan=>{
  checked.push(plan);if(plan.some(x=>typeof x.arguments.n!=='number'))throw Error('/calls/1/arguments/n: integer required');
 }});
 const result=await t.execute('validate',{tools:['read'],max_calls:2,program:`
 try{await tools.batch([{tool:'read',arguments:{n:1}},{tool:'read',arguments:{n:'2'}}]);}catch(e){print(e.message);}
 return tools.batch([{tool:'read',arguments:{n:1}},{tool:'read',arguments:{n:2}}]);`});
 assert.equal(result.isError,false,JSON.stringify(result));assert.equal(calls,2);assert.equal(checked.length,2);
 assert.equal(checked[0][0].name,'data_gateway_read');assert.equal(checked[0][1].arguments.n,'2');
}));

test('batch fails closed without validation and concurrent preflights cannot oversubscribe capacity',()=>fixture(async cwd=>{
 let calls=0;
 const unavailable=tool(cwd,async()=>{calls++;return native({});},{validateCalls:undefined});
 const rejected=await unavailable.execute('missing-validator',{tools:['read'],program:`return tools.batch([{tool:'read',arguments:{}}]);`});
 assert.equal(rejected.isError,true);assert.equal(calls,0);
 const t=tool(cwd,async()=>{calls++;return native({});},{validateCalls:async()=>new Promise(resolve=>setTimeout(resolve,10))});
 const result=await t.execute('race',{tools:['read'],max_calls:2,program:`const plan=[{tool:'read',arguments:{}},{tool:'read',arguments:{}}];return Promise.allSettled([tools.batch(plan),tools.batch(plan)]);`});
 assert.equal(result.isError,false,JSON.stringify(result));assert.equal(calls,2);
 assert.deepEqual(JSON.parse(result.content[0].text).result.map(r=>r.status).sort(),['fulfilled','rejected']);
}));

test('failed programs retain all completed handles and recover the earliest result without upstream calls',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>native({n:++calls}));
 const result=await t.execute('many',{tools:['read'],program:`for(let i=0;i<12;i++)await tools.call('read',{});throw Error('save failed');`});
 assert.equal(result.isError,true);const failure=JSON.parse(result.content[0].text);
 assert.equal(failure.completed_calls.length,12);assert.equal(failure.completed_call_count,12);
 const ref=failure.completed_calls[0].ref;
 const reused=await t.execute('recover',{tools:[],program:`return tools.read(${JSON.stringify(ref)},'/data/n');`});
 assert.equal(JSON.parse(reused.content[0].text).result,1);assert.equal(calls,12);
}));

test('inspection exposes bounded structure, and failed nested calls remain visible on program success',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>{calls++;return {isError:true,content:[{type:'text',text:JSON.stringify({status:'error',data:null,gaps:[{reason:'blocked'}]})}]};});
 const result=await t.execute('inspect',{tools:['read'],program:`const r=await tools.call('read',{});return tools.inspect(r.ref);`});
 const body=JSON.parse(result.content[0].text);
 assert.equal(result.isError,false);assert.equal(body.failed_call_count,1);assert.equal(body.failed_calls.length,1);
 assert.equal(body.result.type,'object');assert.ok(body.result.keys.includes('data'));assert.equal(calls,1);
}));

test('large failure manifests are paged from an issued saved reference without repeating any call',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>native({n:++calls}),{policy:{...compositionPolicy,output_bytes:1500}});
 const result=await t.execute('large-failure',{tools:['read'],program:`for(let i=0;i<20;i++)await tools.call('read',{});throw Error('later failure');`});
 const body=JSON.parse(result.content[0].text);assert.equal(result.isError,true);assert.ok(body.full_result);
 const page=await t.execute('manifest',{tools:[],program:`return tools.read(${JSON.stringify(body.full_result)},'/completed_calls',{offset:0,limit:2});`});
 const recovered=JSON.parse(page.content[0].text).result;
 assert.equal(recovered.total_items,20);assert.equal(recovered.next_offset,2);assert.equal(recovered.items.length,2);
 assert.equal(calls,20);
}));

test('read diagnostics locate a failed field and successful results remain directly reusable',()=>fixture(async cwd=>{
 let calls=0;const t=tool(cwd,async()=>{calls++;return native({rows:[{n:5}]});});
 const first=await t.execute('first',{tools:['read'],program:`return (await tools.call('read',{})).ref;`});
 const ref=JSON.parse(first.content[0].text).result;
 const failed=await t.execute('wrong',{tools:[],program:`return tools.read(${JSON.stringify(ref)},'/data/missing');`});
 assert.equal(failed.isError,true);assert.match(failed.content[0].text,/available_keys.*rows/);
 assert.match(failed.content[0].text,/\/data/);
 const good=await t.execute('reuse',{tools:[],program:`return (await tools.read(${JSON.stringify(ref)},'/data/rows'))[0].n;`});
 assert.equal(JSON.parse(good.content[0].text).result,5);assert.equal(calls,1);
}));

test('direct saved discovery can be paged without another upstream call',()=>fixture(async cwd=>{
 const rows=Array.from({length:500},(_,i)=>({id:i,text:'x'.repeat(100)}));
 const saved=await boundToolResult({content:[{type:'text',text:JSON.stringify({data:{rows}})}]},
  {cwd,toolName:'dynamic_discovery',callId:'discovery'});
 const ref=JSON.parse(saved.content[0].text).full_result;
 const t=tool(cwd,async()=>assert.fail('must reuse the observation'));
 const result=await t.execute('page',{tools:['read'],program:`return await tools.read(${JSON.stringify(ref)},'/data/rows',{offset:498,limit:10});`});
 assert.equal(result.isError,false,JSON.stringify(result));
 assert.deepEqual(JSON.parse(result.content[0].text).result,{items:rows.slice(498),offset:498,total_items:500,next_offset:null});
 const tooWide=await t.execute('wide',{tools:['read'],program:`return await tools.read(${JSON.stringify(ref)},'/data/rows');`});
 assert.equal(tooWide.isError,true);assert.match(tooWide.content[0].text,/read budget/);
 const recovery=await t.execute('recover-wide',{tools:[],program:`
 try{await tools.read(${JSON.stringify(ref)},'/data/rows');throw Error('expected read budget');}
 catch(error){const detail=JSON.parse(error.message);const action=detail.recovery;
 const page=await tools.read(action.ref,action.pointer,action.page);
 return {code:detail.code,page,maximum:detail.maximum_bytes};}`});
 assert.equal(recovery.isError,false,JSON.stringify(recovery));
 const repaired=JSON.parse(recovery.content[0].text).result;
 assert.equal(repaired.code,'observation_read_budget_exceeded');
 assert.ok(repaired.page.items.length>0&&repaired.page.items.length<rows.length);
 assert.deepEqual(repaired.page.items,rows.slice(0,repaired.page.items.length));
 assert.ok(Buffer.byteLength(JSON.stringify(repaired.page))<=repaired.maximum);
 const invalid=await t.execute('bad',{tools:['read'],program:`return await tools.read(${JSON.stringify(ref)},'/data/rows',{offset:-1,limit:10});`});
 assert.equal(invalid.isError,true);assert.match(invalid.content[0].text,/page/);
}));

test('compaction transport exposes lifecycle without summary or raw errors',()=>{
 const completed=rpcEvent({type:'compaction_end',reason:'threshold',result:{
  firstKeptEntryId:'entry_abc',tokensBefore:5200,summary:'PRIVATE'}});
 assert.deepEqual(completed,{type:'compaction_end',reason:'threshold',status:'completed',willRetry:false,
  first_kept_entry_id:'entry_abc',tokens_before:5200});
 assert.deepEqual(rpcEvent({type:'compaction_start',reason:'threshold',messages:['PRIVATE']}),{type:'compaction_start',reason:'threshold'});
 for(const [extra,status] of [[{result:{summary:'PRIVATE'}},'completed'],[{aborted:true},'cancelled'],[{errorMessage:'PRIVATE'},'failed'],[{},'skipped']]){
  assert.deepEqual(rpcEvent({type:'compaction_end',reason:'overflow',willRetry:true,...extra}),{type:'compaction_end',reason:'overflow',status,willRetry:true});
 }
});

test('batch preflight rejects capacity and unselected tools before any call',()=>fixture(async cwd=>{
 let issued=0;const t=tool(cwd,async()=>{issued++;return native({});});
 for(const [max_calls,program] of [
  [1,`return await tools.batch([{tool:'read',arguments:{}},{tool:'read',arguments:{}}]);`],
  [2,`return await tools.batch([{tool:'read',arguments:{}},{tool:'unknown',arguments:{}}]);`]]){
  const result=await t.execute('reject',{tools:['read'],max_calls,program});
  assert.equal(result.isError,true);assert.match(result.content[0].text,/preflight/);
 }
 assert.equal(issued,0);
}));

test('batch capacity includes earlier calls and rejection consumes no reserved capacity',()=>fixture(async cwd=>{
 let issued=0;const t=tool(cwd,async()=>{issued++;return native({});});
 const result=await t.execute('remaining',{tools:['read'],max_calls:2,program:`
 await tools.call('read',{});
 try{await tools.batch([{tool:'read',arguments:{}},{tool:'read',arguments:{}}]);throw Error('should reject');}
 catch(e){if(!e.message.includes('preflight'))throw e;}
 return await tools.batch([{tool:'read',arguments:{}}]);`});
 assert.equal(result.isError,false,JSON.stringify(result));assert.equal(issued,2);
}));

test('batch reserves capacity, preserves argument order and uses normal observation refs',()=>fixture(async cwd=>{
 const issued=[];const t=tool(cwd,async(_n,args)=>{issued.push(args);return native(args);});
 const result=await t.execute('batch',{tools:['read'],max_calls:2,program:`
 const out=await tools.batch([{tool:'read',arguments:{n:1}},{tool:'read',arguments:{n:2}}]);
 return {values:out.map(x=>x.data.n),read:await tools.read(out[1].ref,'/data/n')};`});
 assert.equal(result.isError,false,JSON.stringify(result));
 assert.deepEqual(JSON.parse(result.content[0].text).result,{values:[1,2],read:2});assert.equal(issued.length,2);
}));

test('explicit non-correctable rejection survives programs and retains its source',()=>fixture(async cwd=>{
 let issued=0;
 const t=tool(cwd,async()=>{issued++;return {isError:true,content:[{type:'text',text:JSON.stringify({status:'error',gaps:[{reason:'unavailable',scope:{executed:false,correctable:false}}]})}]};});
 const input={tools:['read'],program:`return await tools.call('read',{ref:'opaque'});`};
 const first=JSON.parse((await t.execute('first',input)).content[0].text);
 const second=JSON.parse((await t.execute('second',input)).content[0].text);
 assert.equal(issued,1);
 assert.equal(second.result.status,'not_executed');
 assert.equal(second.result.previous_call,first.result.ref);
 assert.equal(second.result.ref,null);
 await t.execute('changed',{...input,program:`return await tools.call('read',{ref:'different'});`});
 assert.equal(issued,2);
}));

test('later programs read exact saved fields without another upstream call',()=>fixture(async cwd=>{
 let issued=0;const t=tool(cwd,async()=>{issued++;return native({rows:[{name:'Exact',n:5}]});});
 const first=JSON.parse((await t.execute('first',{tools:['read'],program:`return (await tools.call('read',{})).ref;`})).content[0].text);
 const second=await t.execute('reuse',{tools:[],program:`return await tools.read(${JSON.stringify(first.result)},'/data/rows/0');`});
 assert.equal(second.isError,false,JSON.stringify(second));
 assert.deepEqual(JSON.parse(second.content[0].text).result,{name:'Exact',n:5});assert.equal(issued,1);
 const denied=await t.execute('unknown',{tools:[],program:`return await tools.read('invented','/data');`});
 assert.equal(denied.isError,true);
}));

test('unknown effects and correctable errors do not become permanent rejections',()=>fixture(async cwd=>{
 for(const scope of [{correctable:false},{executed:true,correctable:false},{executed:false,correctable:true}]){
  let issued=0;const t=tool(cwd,async()=>{issued++;return {isError:true,content:[{type:'text',text:JSON.stringify({status:'error',gaps:[{reason:'rejected',scope}]})}]};});
  for(let i=0;i<2;i++)await t.execute(String(i),{tools:['read'],program:`return await tools.call('read',{});`});
  assert.equal(issued,2);
 }
}));

test('follow copies an observed action exactly and rechecks selected task identities',()=>fixture(async cwd=>{
  const actual={tools:{random_submit:{name:'submit',inputSchema:{type:'object'}},random_read:{name:'read_action',inputSchema:{type:'object'}}}};
  const args={opaque_ref:'instance-only',field_names:['EXACT_Column'],cursor:'opaque:cursor',revision:'r2'};
  const issued=[];
  const t=tool(cwd,async(name,input)=>{issued.push([name,input]);return name==='random_submit'
    ?native({next_action:{tool:'read_action',arguments:args}}):native({done:true});},{catalog:actual});
  const result=await t.execute('follow',{tools:['submit','read_action'],program:`
    const r=await tools.call('submit',{});
    r.data.next_action.arguments.field_names[0]='WRONG';
    return await tools.follow(r.ref,'/data/next_action');`});
  assert.equal(result.isError,false);assert.deepEqual(issued,[['random_submit',{}],['random_read',args]]);
  const denied=await t.execute('denied',{tools:['submit'],program:`const r=await tools.call('submit',{});return await tools.follow(r.ref,'/data/next_action');`});
  assert.equal(denied.isError,true);assert.equal(issued.filter(([n])=>n==='random_read').length,1);
}));

test('save failure exposes completed observation references and recovers without reading again',()=>fixture(async cwd=>{
  let calls=0;const t=tool(cwd,async()=>{calls++;return native({rows:[{n:5}]});});
  const failed=await t.execute('bad-save',{tools:['read'],program:`const r=await tools.call('read',{});await saveContext('rows',{datasets:[{name:'rows',value:r.data.rows}]});`});
  assert.equal(failed.isError,true);
  const diagnostic=JSON.parse(failed.content[0].text);
  assert.match(diagnostic.message,/datasets\/0\/call/);
  assert.equal(diagnostic.completed_calls.length,1);
  const ref=diagnostic.completed_calls[0].ref;
  const recovered=await t.execute('recover',{tools:[],program:`return await saveContext('rows',{datasets:[{name:'rows',call:${JSON.stringify(ref)},pointer:'/data/rows'}]});`});
  assert.equal(recovered.isError,false);assert.equal(calls,1);
}));

test('follow rejects unknown references and cannot call an unobserved action',()=>fixture(async cwd=>{
  let calls=0;const t=tool(cwd,async()=>{calls++;return native({});});
  const r=await t.execute('forged-action',{tools:['read'],program:`return await tools.follow('forged','/data/next_action');`});
  assert.equal(r.isError,true);assert.match(r.content[0].text,/Unknown observation reference/);assert.equal(calls,0);
}));

test('follow honors returned wait and rejects actions from failed observations',()=>fixture(async cwd=>{
  const issued=[];
  const t=tool(cwd,async(_name,args)=>{issued.push(Date.now());return args.fail
    ?{isError:true,content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',data:{next_action:{tool:'read',arguments:{}}}}})}]}
    :native({poll_after_seconds:0.04,next_action:{tool:'read',arguments:{done:true}}});});
  const result=await t.execute('wait',{tools:['read'],program:`const r=await tools.call('read',{});return tools.follow(r.ref,'/data/next_action');`});
  assert.equal(result.isError,false);assert.ok(issued[1]-issued[0]>=35);
  const denied=await t.execute('failed-source',{tools:['read'],program:`const r=await tools.call('read',{fail:true});return tools.follow(r.ref,'/data/next_action');`});
  assert.equal(denied.isError,true);assert.match(denied.content[0].text,/not a successful observation/);
  assert.equal(issued.length,3);
}));

test('selection, program calls and describe share source and registration identities',()=>fixture(async cwd=>{
  const actual={revision:'identity',tools:{transport_alpha:{name:'source_alpha',inputSchema:{type:'object'},description:'Alpha',
    outputSchema:{type:'object',properties:{job_state:{type:'string'}}},
    _meta:{usage:{purpose:'Inspect saved progress',execution:'Status reads do not advance the job'}}},
    transport_beta:{name:'source_beta',inputSchema:{type:'object'},description:'Beta'}}};
  for(const selected of ['source_alpha','transport_alpha']){
    const issued=[];
    const result=await tool(cwd,async name=>{issued.push(name);return native({n:issued.length});},{catalog:actual}).execute('aliases',{
      tools:[selected,'source_alpha'],program:`
        if(tools.describe('source_alpha').name!=='source_alpha')throw Error('Source contract lost');
        if(tools.describe('transport_alpha').name!=='source_alpha')throw Error('Registered contract lost');
        if(tools.describe('source_alpha')._meta.usage.execution!=='Status reads do not advance the job')throw Error('Usage lost');
        if(tools.describe('transport_alpha').outputSchema.properties.job_state.type!=='string')throw Error('Output schema lost');
        await tools.call('source_alpha',{});return await tools.call('transport_alpha',{});`});
    assert.equal(result.isError,false,JSON.stringify(result));
    assert.deepEqual(issued,['transport_alpha','transport_alpha']);
  }
}));

test('source identities cannot bypass selected or task-admitted tool grants',()=>fixture(async cwd=>{
  const actual={tools:{transport_alpha:{name:'source_alpha',inputSchema:{type:'object'}},
    transport_beta:{name:'source_beta',inputSchema:{type:'object'}}}};
  let calls=0;
  const t=tool(cwd,async()=>{calls++;return native({});},{catalog:actual,admittedNames:['transport_alpha']});
  for(const input of [
    {tools:['source_beta'],program:'return 1;'},
    {tools:['source_alpha'],program:"return tools.describe('source_beta');"},
    {tools:['source_alpha'],program:"return await tools.call('source_beta',{});"}]){
    const r=await t.execute('deny',input);assert.equal(r.isError,true,JSON.stringify(r));
  }
  assert.equal(calls,0);
}));

test('ambiguous source selection fails before any composition call',()=>fixture(async cwd=>{
 const actual={tools:{transport_alpha:{name:'same',inputSchema:{type:'object'}},transport_beta:{name:'same',inputSchema:{type:'object'}}}};
 let calls=0;
 const result=await tool(cwd,async()=>{calls++;return native({});},{catalog:actual}).execute('ambiguous',{
  tools:['same'],program:"return await tools.call('same',{});"});
 assert.equal(result.isError,true);assert.match(result.content[0].text,/ambiguous/i);assert.equal(calls,0);
}));

test('switching source and registered names cannot reset repeated-resource failure limits',()=>fixture(async cwd=>{
 let issued=0;
 const t=tool(cwd,async name=>{assert.equal(name,'data_gateway_read');issued++;return {
  content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',gaps:[{reason:'query_timeout'}]}})}]};});
 const result=await t.execute('same-resource',{tools:['read'],program:`
  const out=[];for(let i=0;i<8;i++)out.push(await tools.call(i%2?'read':'data_gateway_read',{}));return out;`});
 assert.equal(result.isError,false,JSON.stringify(result));
 const body=JSON.parse(result.content[0].text);
 assert.equal(issued,compositionPolicy.consecutive_resource_failures);
 assert.equal(body.skipped_calls,8-issued);
}));

test('composition admits any granted tool without a toolset-specific declaration',()=>fixture(async cwd=>{
 for(const group of ['readonly_sql','renamed_relation']){
  const selected={...catalog,tools:{...catalog.tools,renamed_action:{inputSchema:{type:'object'},_meta:{'data-gateway/toolset':group}}}};
  let calls=0;
  const result=await tool(cwd,async()=>{calls++;return native({});},{catalog:selected}).execute('selected',{
   tools:['renamed_action'],program:"return await tools.call('renamed_action',{});"});
  assert.equal(result.isError,false);assert.equal(calls,1);
  assert.equal(JSON.parse(result.content[0].text).advanced_exploration,undefined);
 }
}));
test('repeated resource timeouts stop queued calls without inventing source observations',()=>fixture(async cwd=>{
  let issued=0;
  const t=tool(cwd,async()=>{issued++;await new Promise(r=>setTimeout(r,5));return {content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',data:null,gaps:[{reason:'query_timeout'}]}})}]};});
  const result=await t.execute('bounded',{tools:['data_gateway_read'],concurrency:2,program:`return await Promise.all(Array.from({length:20},()=>tools.call('data_gateway_read',{})));`});
  assert.equal(result.isError,false);const body=JSON.parse(result.content[0].text);
  assert.ok(issued<=4);assert.ok(body.skipped_calls>=16);
  for(const r of body.result.filter(r=>r.status==='not_executed'))assert.equal(r.ref,null);
}));
const native=value=>({content:[{type:'text',text:JSON.stringify({structuredContent:{status:'ok',data:value,provenance:{source_instance:'test',revision:'one'},gaps:[]}})}],details:{kind:'external_gateway_observation',tool:'data_gateway_read',catalog_revision:'catalog',output_sha256:'b'.repeat(64)}});
test('a query timeout that forbids the same request is not sent upstream again',()=>fixture(async cwd=>{
  let issued=0;
  const gap={reason:'query_timeout',scope:{executed:true,retry_same_request:false,fields:['ID','MEAS_TYPE','DATASOURCE_ID','CREATE_TIME'],suggested_request:{request:{table:'T',filters:[{field:'t.ID',op:'eq',value:'0101110000'}]}}}};
  const result=await tool(cwd,async()=>{issued++;return {content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',gaps:[gap]}})}]}}).execute('no-same-retry',{tools:['data_gateway_read'],program:`
    const first=await tools.call('data_gateway_read',{limit:5});
    const second=await tools.call('data_gateway_read',{limit:5});
    const changed=await tools.call('data_gateway_read',{limit:1});
    return {first,second,changed};`});
  assert.equal(result.isError,false);
  assert.equal(issued,2);
  const body=JSON.parse(result.content[0].text);
  assert.equal(body.result.second.status,'not_executed');
  assert.equal(body.result.second.gaps[0].scope.retry_same_request,false);
  assert.equal(body.result.second.gaps[0].scope.suggested_request.request.filters[0].field,'t.ID');
  assert.equal(body.result.first.recovery.includes('suggested_request'),true);
}));
test('changed query conditions remain callable after an unchanged condition exhausts its timeout budget',()=>fixture(async cwd=>{
  const issued=[];
  const result=await tool(cwd,async(_name,args)=>{issued.push(args.limit);return args.limit===10?native({n:1}):{content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',gaps:[{reason:'query_timeout'}]}})}]};
  }).execute('changed',{tools:['data_gateway_read'],program:`
    for(let i=0;i<4;i++)await tools.call('data_gateway_read',{limit:1000});
    return await tools.call('data_gateway_read',{limit:10});`});
  assert.equal(result.isError,false);assert.deepEqual(issued,[1000,1000,1000,10]);
  assert.equal(JSON.parse(result.content[0].text).result.ok,true);
}));
test('a resource failure limit leaves independent tools and partial quality results usable',()=>fixture(async cwd=>{
  const two={...catalog,tools:{...catalog.tools,data_gateway_other:catalog.tools.data_gateway_read}};let reads=0,others=0;
  const result=await tool(cwd,async name=>{
    if(name==='data_gateway_read'){reads++;return {content:[{type:'text',text:JSON.stringify({structuredContent:{status:'error',gaps:[{reason:'query_timeout'}]}})}]};}
    others++;return {content:[{type:'text',text:JSON.stringify({structuredContent:{status:'partial',data:{n:others},gaps:[{reason:'missing_day'}]}})}]};
  },{catalog:two}).execute('independent',{tools:['data_gateway_read','data_gateway_other'],concurrency:1,program:`
    const failed=[];for(let i=0;i<8;i++)failed.push(await tools.call('data_gateway_read',{}));
    const good=[];for(let i=0;i<8;i++)good.push(await tools.call('data_gateway_other',{}));return {failed,good};`});
  assert.equal(result.isError,false);assert.equal(reads,3);assert.equal(others,8);
  const body=JSON.parse(result.content[0].text);assert.equal(body.calls,11);assert.equal(body.skipped_calls,5);
  assert.ok(body.result.good.every(r=>r.ok&&r.status==='partial'&&r.ref));
}));
async function fixture(run){const cwd=await mkdtemp(join(tmpdir(),'tool-composition-'));try{await run(cwd);}finally{await rm(cwd,{recursive:true,force:true});}}
function tool(cwd,invoke,extras={}){return createToolCompositionTool({policy:compositionPolicy,cwd,catalog,invoke,validateCalls:async()=>{},scope:{task_id:'task',attempt_id:'attempt'},deadlineAt:Date.now()+10000,...extras});}
function value(result){assert.equal(result.isError,true,JSON.stringify(result));}

test('one real program overlaps independent calls then passes observed data to a dependent call',()=>fixture(async cwd=>{
  let active=0,peak=0,release;const ready=new Promise(resolve=>{release=resolve;});const calls=[];
  const t=tool(cwd,async(name,args,{callId})=>{
    calls.push({name,args,callId});active++;peak=Math.max(peak,active);if(active===2)release();
    if(args.value<3)await ready;active--;return native({value:args.value});
  },{catalog:{...catalog,tools:{data_gateway_read:{...catalog.tools.data_gateway_read,annotations:{readOnlyHint:true}}}}});
  const result=await t.execute('outer',{tools:['data_gateway_read'],program:`
    const [a,b]=await Promise.all([tools.call('data_gateway_read',{value:1}),tools.call('data_gateway_read',{value:2})]);
    const c=await tools.call('data_gateway_read',{value:a.data.value+b.data.value});
    return {sum:c.data.value};
  `},new AbortController().signal);
  assert.equal(result.isError,false,JSON.stringify(result));assert.equal(peak,2);
  assert.deepEqual(calls.map(c=>c.args.value),[1,2,3]);assert.equal(new Set(calls.map(c=>c.callId)).size,3);
  assert.match(result.content[0].text,/"sum":3/);
}));
test('program has no inherited credentials and can combine a call, Python and a source-backed data package',()=>fixture(async cwd=>{
  process.env.CAPSTONE_COMPOSITION_SECRET_TEST='must-not-inherit';
  try{
    const result=await tool(cwd,async()=>native({unit:'MW',rows:[{n:2},{n:3}]})).execute('outer',{tools:['data_gateway_read'],program:`
      if(process.env.CAPSTONE_COMPOSITION_SECRET_TEST)throw new Error('credential inherited');
      const data=await tools.call('data_gateway_read',{});
      const saved=await saveContext('inputs',{bindings:{unit:{call:data.ref,pointer:'/data/unit'},method:{value:'sum'}},datasets:[{name:'load',call:data.ref,pointer:'/data/rows'}]});
      const context=await loadContext(saved.path);
      const text=await python('import sys,json; d=json.load(sys.stdin); print(sum(r["n"] for r in d))',context.datasets.load.data);
      return {total:Number(text.trim()),package:saved.path};
    `},new AbortController().signal);
    assert.equal(result.isError,false,JSON.stringify(result));assert.match(result.content[0].text,/"total":5/);
    const products=JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8'));assert.equal(products.products[0].role,'support');
  }finally{delete process.env.CAPSTONE_COMPOSITION_SECRET_TEST;}
}));
test('selection cannot call an ungranted tool, recursively invoke composition, or exceed its call budget',()=>fixture(async cwd=>{
  let calls=0;const t=tool(cwd,async()=>{calls++;return native({});});
  value(await t.execute('a',{tools:['unknown'],program:'return 1;'},new AbortController().signal));
  value(await t.execute('b',{tools:['data_gateway_read'],program:`await tools.call('agent_tools_execute',{});`},new AbortController().signal));
  value(await t.execute('c',{tools:['data_gateway_read'],max_calls:1,program:`await tools.call('data_gateway_read',{}); await tools.call('data_gateway_read',{});`},new AbortController().signal));
  assert.equal(calls,1);
}));
test('abort interrupts the real program and pending gateway calls',()=>fixture(async cwd=>{
  const abort=new AbortController();let entered;const started=new Promise(resolve=>{entered=resolve;});
  const t=tool(cwd,async(_name,_args,{signal})=>{entered();await new Promise((resolve,reject)=>{signal.addEventListener('abort',()=>reject(signal.reason),{once:true});});});
  const promise=t.execute('abort',{tools:['data_gateway_read'],program:`await tools.call('data_gateway_read',{});`},abort.signal);
  await started;abort.abort(new Error('cancelled'));await assert.rejects(promise,/cancelled|abort/i);
}));
test('timeout terminates an otherwise non-returning program and retains an explicit failure',()=>fixture(async cwd=>{
  const result=await tool(cwd,async()=>native({})).execute('timeout',{tools:['data_gateway_read'],timeout_ms:100,program:'await new Promise(()=>{});'},new AbortController().signal);
  value(result);assert.match(result.content[0].text,/timeout/i);
}));
test('bounded concurrency assigns unique IDs to queued calls and drains them before return',()=>fixture(async cwd=>{
  const ids=[];let active=0,peak=0;
  const result=await tool(cwd,async(_name,args,{callId})=>{
    ids.push(callId);active++;peak=Math.max(peak,active);await new Promise(resolve=>setTimeout(resolve,5));active--;return native(args);
  },{catalog:{...catalog,tools:{data_gateway_read:{...catalog.tools.data_gateway_read,annotations:{readOnlyHint:true}}}}}).execute('queue',{tools:['data_gateway_read'],concurrency:2,program:`return await Promise.all(Array.from({length:9},(_,i)=>tools.call('data_gateway_read',{i})));`},new AbortController().signal);
  assert.equal(result.isError,false);assert.equal(ids.length,9);assert.equal(new Set(ids).size,9);assert.equal(peak,2);assert.equal(active,0);
}));
test('large returns spill before delivery and later programs reuse actual session observations without querying again',()=>fixture(async cwd=>{
  let count=0;const t=tool(cwd,async()=>{count++;return native({unit:'MW',rows:[1,2]});});
  const first=await t.execute('first',{tools:['data_gateway_read'],program:`return (await tools.call('data_gateway_read',{})).ref;`});
  const ref=JSON.parse(first.content[0].text).result;
  const second=await t.execute('second',{tools:[],program:`return await saveContext('reuse',{bindings:{unit:{call:${JSON.stringify(ref)},pointer:'/data/unit'}}});`});
  assert.equal(second.isError,false,JSON.stringify(second));assert.equal(count,1);
  const large=await t.execute('large',{tools:[],program:`return 'x'.repeat(100000);`});
  assert.equal(large.isError,false);const preview=JSON.parse(large.content[0].text);assert.equal(preview.preview_truncated,true);
  assert.equal(JSON.parse(await readFile(preview.full_result.path,'utf8')).result.length,100000);
  assert.ok(JSON.stringify(rpcEvent({type:'tool_execution_end',toolName:'agent_tools_execute',result:large})).length<40000);
}));
test('abort kills a real Python descendant before the next instruction can run',()=>fixture(async cwd=>{
  const abort=new AbortController();let entered;const ready=new Promise(resolve=>{entered=resolve;});
  const t=tool(cwd,async(_name,_args,{signal})=>{entered();await new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(signal.reason),{once:true}));});
  const code="import subprocess,sys; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); open('descendant.pid','w').write(str(p.pid)); print('ready')";
  const run=t.execute('descendant',{tools:['data_gateway_read'],program:`await python(${JSON.stringify(code)},{});await tools.call('data_gateway_read',{});`},abort.signal);
  await ready;const pid=Number(await readFile(join(cwd,'descendant.pid'),'utf8'));abort.abort(Error('cancelled'));
  await assert.rejects(run,/cancelled/);
  let active=true;
  for(let i=0;i<100;i++){
    try{process.kill(pid,0);if(process.platform==='linux'&&(await readFile(`/proc/${pid}/stat`,'utf8')).split(') ')[1].startsWith('Z')){active=false;break;}}
    catch(error){if(error.code==='ESRCH'||error.code==='ENOENT'){active=false;break;}throw error;}
    await new Promise(resolve=>setTimeout(resolve,10));
  }
  assert.equal(active,false,'Python descendant remained active after abort');
}));

test('followPages saves each page and resumes across bounded programs',()=>fixture(async cwd=>{
  const issued=[];
  const t=tool(cwd,async(_name,args)=>{
    if(!Object.hasOwn(args,'cursor'))return native({next:{tool:'read',arguments:{cursor:1}}});
    issued.push(args.cursor);
    return native({rows:[args.cursor],next:args.cursor<3?{tool:'read',arguments:{cursor:args.cursor+1}}:null});
  });
  const run=async(id,program,max_calls)=>{
    const result=await t.execute(id,{tools:['read'],program,max_calls});
    assert.equal(result.isError,false,result.content[0].text);
    return JSON.parse(result.content[0].text).result;
  };
  const first=await run('first',`
    const root=await tools.call('read',{});
    const saved=[];
    const batch=await tools.followPages({ref:root.ref,pointer:'/data/next'},'/data/next',1,
      async page=>{saved.push(...page.data.rows);});
    return {saved,...batch};`,2);
  assert.deepEqual(first.saved,[1]);
  assert.equal(first.pages,1);
  assert.ok(first.next.ref);
  const second=await run('second',`
    const saved=[];
    const batch=await tools.followPages(${JSON.stringify(first.next)},'/data/next',2,
      async page=>{saved.push(...page.data.rows);});
    return {saved,...batch};`,2);
  assert.deepEqual(second,{saved:[2,3],pages:2,next:null});
  assert.deepEqual(issued,[1,2,3]);
}));

test('followPages resumes from a host-admitted historical receipt in a new executor',()=>fixture(async cwd=>{
  const path=join(cwd,'receipt.json');
  const bytes=JSON.stringify({structuredContent:{status:'partial',data:{
    next:{tool:'read',arguments:{cursor:'bound-page'}},
  }}});
  await writeFile(path,bytes);
  const historical=[{tool_call_id:'saved-call',path,sha256:createHash('sha256').update(bytes).digest('hex')}];
  const issued=[];
  const program=`return await tools.followPages({historicalCallId:'saved-call',pointer:'/data/next'},
    '/data/next',1,async page=>{if(page.data.rows[0]!==1)throw Error('incorrect page');});`;
  const run=observations=>tool(cwd,async(name,args)=>{issued.push([name,args]);return native({rows:[1]});},
    {historicalObservations:observations}).execute('restored',{tools:['read'],program});
  assert.equal((await run([])).isError,true);
  const restored=await run(historical);
  assert.equal(restored.isError,false,restored.content[0].text);
  assert.deepEqual(JSON.parse(restored.content[0].text).result,{pages:1,next:null});
  assert.deepEqual(issued,[['data_gateway_read',{cursor:'bound-page'}]]);
  await writeFile(path,bytes+' ');
  const tampered=await run(historical);
  assert.equal(tampered.isError,true);
  assert.match(tampered.content[0].text,/digest changed/);
  assert.equal(issued.length,1);
}));

test('paged table follows gateway partitions through the batch limit and publishes only after exhaustion',()=>fixture(async cwd=>{
  const issued=[];
  const t=tool(cwd,async(_name,args,{callId})=>{
    if(!args.cursor)return native({actions:[{tool:'read',arguments:{cursor:1}},{tool:'read',arguments:{cursor:3}}]});
    const cursor=args.cursor;
    issued.push(cursor);
    const response=native({rows:[{id:String(cursor)}],next:cursor===1?{tool:'read',arguments:{cursor:2}}:null});
    response.details.tool_call_id=callId;
    return response;
  });
  const plan=await t.execute('plan',{tools:['read'],program:"return (await tools.call('read',{})).ref;"});
  const ref=JSON.parse(plan.content[0].text).result;
  const spec={
    name:'inventory',tool:'read',ref,actions_pointer:'/data/actions',rows_pointer:'/data/rows',
    next_pointer:'/data/next',columns:['id'],
    key:'id',expected_rows:3,max_pages:1,
  };
  const limited=await t.execute('limited',{max_calls:1,paged_table:spec});
  assert.equal(limited.isError,true);
  assert.match(limited.content[0].text,/page budget/);
  assert.deepEqual(issued,[1]);
  const manifest=JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8'));
  assert.equal(manifest.products.length,2);
  assert.match(manifest.products[1].path,/\/page-receipts-[a-f0-9]{64}\.json$/);
  assert.match(manifest.products[0].path,/\/preview\.csv$/);
  assert.equal(await readFile(join(cwd,manifest.products[0].path),'utf8'),'id\n1\n');
  const result=await t.execute('export',{max_calls:1,paged_table:{...spec,max_pages:2}});
  assert.equal(result.isError,false,result.content[0].text);
  const product=JSON.parse(result.content[0].text).result;
  assert.equal(product.rows,3);
  assert.deepEqual(issued,[1,2,3]);
  assert.equal(await readFile(product.path,'utf8'),'id\n1\n2\n3\n');
  assert.equal(await readFile(product.preview_path,'utf8'),'id\n1\n');
}));

test('paged table saves empty partitions and publishes a header for zero observed rows',()=>fixture(async cwd=>{
  const actions=[1,2].map(id=>({tool:'read',arguments:{id}}));
  const issued=[];
  const t=tool(cwd,async(_name,args,{callId})=>{
    if(!args.id)return native({actions});
    issued.push(args.id);
    const reply=native({rows:[],next:null});
    reply.details.tool_call_id=callId;
    return reply;
  });
  const root=await t.execute('root',{tools:['read'],program:"return (await tools.call('read',{})).ref;"});
  const spec={name:'empty',tool:'read',ref:JSON.parse(root.content[0].text).result,
    actions_pointer:'/data/actions',rows_pointer:'/data/rows',next_pointer:'/data/next',
    columns:['id'],key:'id',expected_rows:0,max_pages:1};
  const partial=await t.execute('partial',{paged_table:spec});
  assert.match(partial.content[0].text,/page budget/);
  for(const id of ['resume','reopen']){
    const result=await t.execute(id,{paged_table:{...spec,resume_only:true}});
    assert.equal(result.isError,false,result.content[0].text);
    const product=JSON.parse(result.content[0].text).result;
    assert.equal(product.rows,0);
    assert.equal(await readFile(product.path,'utf8'),'id\n');
    assert.deepEqual(issued,[1,2]);
  }
}));

test('paged table resumes an interrupted export from admitted root and page receipts',()=>fixture(async cwd=>{
  const actions=[{tool:'read',arguments:{cursor:1}},{tool:'read',arguments:{cursor:3}}];
  const issued=[],historical=[];
  async function invoke(_name,args,{callId}){
    if(!args.cursor)return native({actions});
    issued.push(args.cursor);
    const page={rows:[{id:String(args.cursor)}],
      next:args.cursor===1?{tool:'read',arguments:{cursor:2}}:null};
    const bytes=JSON.stringify({structuredContent:{status:'ok',data:page}});
    const path=join(cwd,'receipt-page-'+args.cursor+'.json');
    await writeFile(path,bytes);
    historical.push({tool_call_id:callId,path,sha256:createHash('sha256').update(bytes).digest('hex')});
    const reply=native(page);reply.details.tool_call_id=callId;
    return reply;
  }
  const first=tool(cwd,invoke);
  const plan=await first.execute('root',{tools:['read'],program:"return (await tools.call('read',{})).ref;"});
  const ref=JSON.parse(plan.content[0].text).result;
  const spec={name:'interrupted',tool:'read',actions_pointer:'/data/actions',rows_pointer:'/data/rows',
    next_pointer:'/data/next',columns:['id'],key:'id',expected_rows:3,max_pages:1};
  const absent=await first.execute('absent',{paged_table:{...spec,ref,resume_only:true}});
  assert.equal(absent.isError,true);
  assert.match(absent.content[0].text,/No saved cursor/);
  assert.deepEqual(issued,[]);
  const interrupted=await first.execute('partial',{paged_table:{...spec,ref}});
  assert.match(interrupted.content[0].text,/page budget/);
  assert.deepEqual(issued,[1]);
  const manifest=JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8'));
  const index=manifest.products.find(item=>item.path.endsWith('.json'));
  assert.ok(index && interrupted.content[0].text.includes(index.path));
  const indexBytes=await readFile(join(cwd,index.path));
  assert.ok(index.path.includes(createHash('sha256').update(indexBytes).digest('hex')));
  const [header,entry]=JSON.parse(indexBytes);
  assert.match(header.export_sha256,/^[a-f0-9]{64}$/);
  assert.ok(index.path.includes(header.export_sha256.slice(0,12)));
  assert.deepEqual(header,{schema:'capstone-page-receipt-index/1',export_sha256:header.export_sha256,
    tool:'data_gateway_read',catalog_revision:catalog.revision,page_count:1});
  assert.deepEqual(entry,{partition:'0',call_id:historical[0].tool_call_id,
    rows_pointer:'/data/rows',row_count:1,rows_sha256:createHash('sha256').update('[{"id":"1"}]').digest('hex')});

  const rootBytes=JSON.stringify({structuredContent:{status:'ok',data:{actions}}});
  const rootPath=join(cwd,'receipt-root.json');
  await writeFile(rootPath,rootBytes);
  const root={tool_call_id:'root-receipt',path:rootPath,
    sha256:createHash('sha256').update(rootBytes).digest('hex')};
  const resume={paged_table:{...spec,historical_call_id:root.tool_call_id,max_pages:2,resume_only:true}};
  const denied=await tool(cwd,invoke,{historicalObservations:historical}).execute('denied',resume);
  assert.equal(denied.isError,true);
  assert.deepEqual(issued,[1]);
  const restored=tool(cwd,invoke,{historicalObservations:[root,...historical]});
  await writeFile(rootPath,rootBytes+' ');
  const altered=await restored.execute('altered',resume);
  assert.equal(altered.isError,true);
  assert.match(altered.content[0].text,/digest changed/);
  assert.deepEqual(issued,[1]);
  await writeFile(rootPath,rootBytes);
  const result=await restored.execute('resumed',resume);
  assert.equal(result.isError,false,result.content[0].text);
  assert.deepEqual(issued,[1,2,3]);
  const product=JSON.parse(result.content[0].text).result;
  assert.equal(await readFile(product.path,'utf8'),'id\n1\n2\n3\n');
  await fixture(async fresh=>{
    const page={...historical[0],tool:'data_gateway_read'};
    const checkpoint={source_ref:'selected-index',path:join(cwd,index.path),size_bytes:indexBytes.length,
      sha256:createHash('sha256').update(indexBytes).digest('hex')};
    const freshTool=tool(fresh,invoke,{checkpointSources:()=>[checkpoint],historicalObservations:[root,page]});
    const input={paged_table:{...resume.paged_table,checkpoint_ref:checkpoint.source_ref}};
    const rejected=await freshTool.execute('missing-request-digest',input);
    assert.equal(rejected.isError,true);
    assert.deepEqual(issued,[1,2,3]);
    page.arguments_sha256=createHash('sha256').update('{"cursor":1}').digest('hex');
    const recovered=await freshTool.execute('fresh-workspace',input);
    assert.equal(recovered.isError,false,recovered.content[0].text);
    assert.deepEqual(issued,[1,2,3,2,3]);
    assert.equal(await readFile(JSON.parse(recovered.content[0].text).result.path,'utf8'),'id\n1\n2\n3\n');
  });
}));

const partitionCatalog=structuredClone(catalog);
partitionCatalog.tools.data_gateway_read.annotations={readOnlyHint:true};

test('paired rollup template aligns complete rows and weights means by coverage',()=>fixture(async cwd=>{
  let calls=0;
  const t=tool(cwd,async(_name,args)=>{calls++;return native({rows:args.rows});},
    {catalog:partitionCatalog,programAdmittedNames:[]});
  const request=rows=>({tool:'read',arguments:{rows}});
  const input={paired_rollup:{
    output_name:'rollup',
    primary:{rows:'/data/rows',key:'/date',count:'/count',mean:'/mean',value:'/peak',expected:2},
    secondary:{rows:'/data/rows',key:'/date',count:'/count',value:'/temp',expected:1},
    partitions:[{id:'window',primary:request([
      {date:'a',count:2,mean:3,peak:4},{date:'b',count:1,mean:9,peak:9},
    ]),secondary:request([{date:'a',count:1,temp:6},{date:'b',count:1,temp:7}])}],
  }};
  const result=await t.execute('rollup',input);
  assert.equal(result.isError,false,result.content[0].text);
  const [row]=JSON.parse(result.content[0].text).result.partitions;
  assert.deepEqual([row.count,row.mean,row.peak,row.paired_days,row.correlation],[3,5,9,1,null]);
  assert.deepEqual(JSON.parse(await readFile(join(cwd,'rollup.json'),'utf8')).partitions,[row]);
  const manifest=JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8'));
  assert.deepEqual(manifest.products,[{path:'rollup.json',role:'primary'}]);
  const repeated=await t.execute('duplicate',input);
  assert.equal(repeated.isError,true);
  assert.match(repeated.content[0].text,/Output already exists/);
  assert.equal(calls,2);
}));

test('paired rollup runs an optional result script and retains its template product on script failure',()=>fixture(async cwd=>{
  let calls=0;
  const t=tool(cwd,async(_name,args)=>{calls++;return native({rows:args.rows});},
    {catalog:partitionCatalog,programAdmittedNames:[]});
  const spec={
    primary:{rows:'/data/rows',key:'/date',count:'/count',mean:'/mean',value:'/peak',expected:2},
    secondary:{rows:'/data/rows',key:'/date',count:'/count',value:'/temp',expected:1},
    partitions:[{id:'window',primary:{tool:'read',arguments:{rows:[{date:'a',count:2,mean:3,peak:4}]}},
      secondary:{tool:'read',arguments:{rows:[]}}}],
  };
  const result=await t.execute('glue',{paired_rollup:{...spec,output_name:'rollup',
    result_script:`let codeGenerationBlocked=false;
      try{Function('return 1');}catch{codeGenerationBlocked=true;}
      return {values:windows.filter(row=>!row.paired_days).map(row=>row.mean),codeGenerationBlocked,
        globals:[typeof process,typeof require,typeof fetch,typeof tools]};`}});
  assert.equal(result.isError,false,result.content[0].text);
  const body=JSON.parse(result.content[0].text);
  assert.deepEqual(body.result_script,{status:'ok',value:{values:[3],codeGenerationBlocked:true,globals:Array(4).fill('undefined')}});
  assert.equal(body.product.path,'rollup.json');
  assert.equal(result.details.completed_leaf_calls,2);
  const rejected=await t.execute('bad-script',{paired_rollup:{...spec,output_name:'saved',
    result_script:'return await tools.call("read",{});'}});
  const partial=JSON.parse(rejected.content[0].text);
  assert.equal(rejected.isError,false);
  assert.equal(partial.result_script.status,'error');
  assert.equal(partial.product.path,'saved.json');
  assert.equal(JSON.parse(await readFile(join(cwd,'saved.json'),'utf8')).partitions[0].mean,3);
  assert.equal(rejected.details.completed_leaf_calls,2);
  assert.equal(calls,4);
}));

test('conditional coverage template dispatches followups only after a positive count',()=>fixture(async cwd=>{
  const issued=[];
  let contractsResolved=false;
  const t=tool(cwd,async(_name,args)=>{
    issued.push(args.id);
    return native(args.id==='unknown'?{}:{count:args.id==='positive'?3:0});
  },{catalog:partitionCatalog,programAdmittedNames:[],
    resolveContracts:async()=>{contractsResolved=true;},
    validateCalls:async()=>assert.equal(contractsResolved,true)});
  const spec={
    output_name:'conditional',
    count_pointer:'/data/count',
    partitions:['positive','empty','unknown'].map(id=>({id,probe:{tool:'read',arguments:{id}},
      followups:[{tool:'read',arguments:{id:id+'-followup'}}]})),
  };
  const denied=await t.execute('over-budget',{conditional_coverage:spec,max_calls:5});
  assert.equal(denied.isError,true);
  assert.match(denied.content[0].text,/exceeds the call budget/);
  assert.deepEqual(issued,[]);
  const result=await t.execute('conditional',{conditional_coverage:spec});
  assert.equal(result.isError,false,result.content[0].text);
  assert.deepEqual(issued.sort(),['empty','positive','positive-followup','unknown']);
  const {partitions}=JSON.parse(result.content[0].text).result;
  assert.deepEqual(partitions.map(p=>[p.count,p.followed]),[[3,true],[0,false],[null,false]]);
  assert.deepEqual(JSON.parse(await readFile(join(cwd,'conditional.json'),'utf8')).partitions,partitions);
  assert.deepEqual(JSON.parse(await readFile(join(cwd,'.capstone-products.json'),'utf8')).products,
    [{path:'conditional.json',role:'primary'}]);
  assert.equal(result.details.completed_leaf_calls,4);
}));

test('concurrent partition exports reserve both output names before dispatch',()=>fixture(async cwd=>{
  const started=Promise.withResolvers(),release=Promise.withResolvers();
  let calls=0;
  const invoke=async()=>{
    calls++;
    started.resolve();
    await release.promise;
    return native({rows:[],next:null});
  };
  const create=()=>tool(cwd,invoke,{catalog:partitionCatalog});
  const spec={name:'sample',tool:'read',partitions:[{id:'one',arguments:{}}],
    rows_pointer:'/data/rows',next_pointer:'/data/next',key_pointer:'/id',max_pages_per_partition:1};
  const first=create().execute('first',{partitioned_pages:spec});
  try{
    await Promise.race([started.promise,first.then(result=>{
      assert.fail('First export finished before dispatch: '+result.content[0].text);
    })]);
    for(const name of ['sample','sample_refs']){
      const other=await create().execute('other',{partitioned_pages:{...spec,name}});
      assert.equal(other.isError,true);
      assert.match(other.content[0].text,/using this output name/);
    }
  }finally{release.resolve();}
  assert.equal((await first).isError,false);
  assert.equal(calls,1);
}));

test('coverage keeps blocked receipts separate from consumed pages',()=>fixture(async cwd=>{
  const t=tool(cwd,async(_name,args)=>{
    const reply=native({rows:[],next:args.part==='partial'?{tool:'read',arguments:{part:'blocked'}}:null});
    if(args.part==='blocked'){
      reply.content[0].text=JSON.stringify({structuredContent:{status:'unavailable',data:null}});
    }
    return reply;
  },{catalog:partitionCatalog});
  const result=await t.execute('coverage',{partitioned_pages:{
    name:'mixed',tool:'read',partitions:['empty','blocked','partial'].map(id=>({id,arguments:{part:id}})),
    rows_pointer:'/data/rows',next_pointer:'/data/next',key_pointer:'/id',max_pages_per_partition:2,
  }});
  assert.equal(result.isError,false,result.content[0].text);
  const [empty,blocked,partial]=JSON.parse(result.content[0].text).result.partitions;
  assert.deepEqual([empty.status,blocked.status,partial.status],['empty','blocked','partial']);
  assert.ok(blocked.blocked_ref && partial.blocked_ref);
  const report=await readFile(join(cwd,'out','mixed.csv'),'utf8');
  assert.ok(report.includes('blocked,0,0,0,blocked,'+blocked.blocked_ref+'\n'));
  assert.ok(report.includes('partial,1,0,0,partial,'+partial.blocked_ref+'\n'));
  const index=await readFile(join(cwd,'out','mixed_refs.csv'),'utf8');
  assert.equal(index.trimEnd().split('\n').length,3);
}));

test('partitioned page coverage reports overlapping source keys even when the cursor ends',()=>fixture(async cwd=>{
  const t=tool(cwd,async(_name,args,{callId})=>{
    const response=native({rows:args.page===1?[{id:'a'},{id:'b'}]:[{id:'b'},{id:'c'}],
      next:args.page===1?{tool:'read',arguments:{page:2}}:null});
    response.details.tool_call_id=callId;
    return response;
  },{catalog:partitionCatalog});
  const result=await t.execute('overlap',{partitioned_pages:{
    name:'overlap',tool:'read',partitions:[{id:'one',arguments:{page:1}}],
    rows_pointer:'/data/rows',next_pointer:'/data/next',key_pointer:'/id',max_pages_per_partition:2,
  }});
  assert.equal(result.isError,false,result.content[0].text);
  assert.equal(await readFile(join(cwd,'out','overlap.csv'),'utf8'),
    'partition_id,pages,rows,duplicate_ids,status\none,2,4,1,partial\n');
}));

test('partitioned page template follows returned cursors and publishes a coverage CSV',()=>fixture(async cwd=>{
  const issued=[];
  const t=tool(cwd,async(_name,args,{callId})=>{
    const {partition,page}=args;
    issued.push([partition,page]);
    const response=native({rows:[{id:partition+':'+page}],
      next:page===0||partition==='two'?{tool:'read',arguments:{partition,page:page+1}}:null});
    response.details.tool_call_id=callId;
    return response;
  },{catalog:partitionCatalog,programAdmittedNames:[]});
  assert.ok(t.parameters.properties.partitioned_pages);
  const dynamic=await t.execute('dynamic',{tools:['read'],program:'return 1;'});
  assert.equal(dynamic.isError,true);
  assert.match(dynamic.content[0].text,/outside the configured program scope/);
  const spec={name:'coverage',tool:'read',common_arguments:{page:0},partitions:[
    {id:'one',arguments:{partition:'one'}},
    {id:'two',arguments:{partition:'two'}},
  ],rows_pointer:'/data/rows',next_pointer:'/data/next',key_pointer:'/id',max_pages_per_partition:2};
  const ungranted=await t.execute('ungranted',{partitioned_pages:{...spec,tool:'other'}});
  assert.equal(ungranted.isError,true);
  assert.equal(issued.length,0);
  const denied=await t.execute('limit',{partitioned_pages:spec,max_calls:3});
  assert.equal(denied.isError,true);
  assert.match(denied.content[0].text,/exceeds the call budget/);
  assert.equal(issued.length,0);
  const result=await t.execute('coverage',{partitioned_pages:spec});
  assert.equal(result.isError,false,result.content[0].text);
  assert.equal(result.details.completed_leaf_calls,4);
  assert.deepEqual(issued.sort(),[['one',0],['one',1],['two',0],['two',1]]);
  const manifest=await readFile(join(cwd,'out','coverage.csv'),'utf8');
  assert.equal(manifest,'partition_id,pages,rows,duplicate_ids,status\none,2,2,0,ok\ntwo,2,2,0,partial\n');
  const receiptIndex=await readFile(join(cwd,'out','coverage_refs.csv'),'utf8');
  assert.equal(receiptIndex.trimEnd().split('\n').length,5);
  assert.match(receiptIndex,/^partition_id,page,observation_ref/);
  const repeated=await t.execute('repeat',{partitioned_pages:spec});
  assert.equal(repeated.isError,true);
  assert.match(repeated.content[0].text,/Output already exists/);
  assert.equal(issued.length,4);
  assert.equal(await readFile(join(cwd,'out','coverage_refs.csv'),'utf8'),receiptIndex);
  const firstOnly=await t.execute('sample',{partitioned_pages:{...spec,name:'sample',max_pages_per_partition:1}});
  assert.equal(firstOnly.isError,false);
  assert.equal(await readFile(join(cwd,'out','sample.csv'),'utf8'),
    'partition_id,pages,rows,duplicate_ids,status\none,1,1,0,partial\ntwo,1,1,0,partial\n');
}));

test('tools.awaitJob follows returned next_actions chains to terminal completion inside one program',()=>fixture(async cwd=>{
  const declared=structuredClone(catalog);
  let step=0;
  const withProvenance=tool(cwd,async(_name,args)=>{
    step++;
    if(args.phase==='start')return {isError:false,content:[{type:'text',text:JSON.stringify({
      structuredContent:{status:'partial',data:{state:'queued'},
        provenance:{next_actions:[{tool:'read',arguments:{phase:'poll-1'}}]}},
    })}]};
    if(args.phase==='poll-1')return {isError:false,content:[{type:'text',text:JSON.stringify({
      structuredContent:{status:'partial',data:{state:'running'},
        provenance:{next_actions:[{tool:'read',arguments:{phase:'done'}}]}},
    })}]};
    return {isError:false,content:[{type:'text',text:JSON.stringify({
      structuredContent:{status:'ok',data:{state:'completed',rows:[{id:1,val:42}]}},
    })}]};
  },{catalog:declared});
  step=0;
  const result=await withProvenance.execute('await-job',{tools:['read'],program:`
    const initial=await tools.call('read',{phase:'start'});
    return await tools.awaitJob(initial.ref,{max_steps:4,poll_ms:0,max_wait_ms:5000});`});
  assert.equal(result.isError,false,result.content[0].text);
  const body=JSON.parse(result.content[0].text).result;
  assert.equal(step,3);
  assert.equal(body.steps,2);
  assert.equal(body.status,'ok');
  assert.equal(body.state,'completed');
  assert.deepEqual(body.data.rows,[{id:1,val:42}]);
  assert.ok(body.final_ref && body.final_ref.length>0);
}));

test('tools.table with register_product returns primary role, null_counts and sample_rows',()=>fixture(async cwd=>{
  const t=tool(cwd,async()=>native({rows:[
    {id:'a',reading:10},{id:'b',reading:null},{id:'c',reading:30},{id:'d',reading:40},
  ]}));
  const result=await t.execute('table-reg',{tools:['read'],program:`
    const src=await tools.call('read',{});
    return await tools.table({
      name:'registered_sample',
      sources:[{ref:src.ref,pointer:'/data/rows'}],
      columns:[{name:'id',pointer:'/id',type:'string'},{name:'reading',pointer:'/reading',type:'number',nullable:true}],
      register_product:true,
      role:'primary',
    });`});
  assert.equal(result.isError,false,result.content[0].text);
  const saved=JSON.parse(result.content[0].text).result;
  assert.equal(saved.role,'primary');
  assert.deepEqual(saved.null_counts,{id:0,reading:1});
  assert.deepEqual(saved.sample_rows,[{id:'a',reading:10},{id:'b',reading:null},{id:'c',reading:30}]);
  const products=JSON.parse(await readFile(saved.products_manifest_path,'utf8')).products;
  assert.ok(products.some(p=>p.role==='primary'&&p.path.endsWith('/data.csv')));
}));

test('tools.awaitJob stops immediately when initial response is already state=succeeded',()=>fixture(async cwd=>{
  const declared=structuredClone(catalog);
  let calls=0;
  const oneShot=tool(cwd,async()=>{
    calls++;
    return {isError:false,content:[{type:'text',text:JSON.stringify({
      structuredContent:{status:'ok',data:{state:'succeeded',aggregates:{count:1440}},
        provenance:{agent_guidance:{next_actions:[{tool:'read',arguments:{phase:'optional-page'}}]}}},
    })}]};
  },{catalog:declared});
  const result=await oneShot.execute('await-terminal',{tools:['read'],program:`
    const initial=await tools.call('read',{phase:'prepare'});
    return await tools.awaitJob(initial.ref,{max_steps:4,poll_ms:0,max_wait_ms:5000});`});
  assert.equal(result.isError,false,result.content[0].text);
  const body=JSON.parse(result.content[0].text).result;
  assert.equal(calls,1);
  assert.equal(body.steps,0);
  assert.equal(body.state,'succeeded');
  assert.deepEqual(body.data.aggregates,{count:1440});
}));

test('composition reports exact unsupported top-level key names without dispatching leaf calls',()=>fixture(async cwd=>{
  let dispatched=0;
  const t=tool(cwd,async()=>{dispatched++;return native({ok:true});});
  const result=await t.execute('bad-root',{calls:[{id:'one',tool:'read',arguments:{}}],tool:'agent_tools_execute'});
  assert.equal(result.isError,true);
  assert.match(result.content[0].text,/Unsupported top-level key\(s\) for agent_tools_execute: tool/);
  assert.match(result.content[0].text,/\{"calls":\[\.\.\.\]\}/);
  assert.equal(dispatched,0);
}));


test('a corrected work revision must re-admit a program observation before reuse',()=>fixture(async cwd=>{
 const declared=structuredClone(catalog);declared.tools.data_gateway_read.annotations={readOnlyHint:true,idempotentHint:true};
 let revision=1,calls=0;const receipts=new Set();
 const t=tool(cwd,async()=>{
   const result=native({n:++calls});result.details.tool_call_id='leaf-'+calls;return result;
 },{catalog:declared,workSelection:()=>({revision,receipts})});
 const input={tools:['read'],program:"const r=await tools.call('read',{});return {ref:r.ref,n:r.data.n};"};
 const body=result=>JSON.parse(result.content[0].text).result;
 const old=body(await t.execute('first',input));
 const read={tools:[],program:"return tools.read("+JSON.stringify(old.ref)+",'/data/n');"};
 assert.equal(body(await t.execute('same',read)),1);
 assert.deepEqual(body(await t.execute('reuse',input)),old);
 revision++;
 const denied=await t.execute('withdrawn',read);
 assert.equal(denied.isError,true);assert.match(denied.content[0].text,/current work revision/);
 assert.equal(body(await t.execute('fresh',input)).n,2);
 assert.equal(calls,2);
 receipts.add('leaf-1');
 assert.equal(body(await t.execute('checked',read)),1);
}));

test('a delegated program reads its own direct observation, never a parent, sibling or abandoned attempt',()=>fixture(async cwd=>{
 const parent={workRuntime:{},workRevision:7,workReceipts:new Set(['parent'])};
 const first={...parent},sibling={...parent},retry={...parent};
 const saved=await boundToolResult({content:[{type:'text',text:JSON.stringify({data:{n:42}})}]},
   {cwd,toolName:'data_gateway_read',callId:'direct',retain:true});
 const observation=savedToolObservation(saved);
 const selection=compositionSelection(first,{execution_revision:1});
 const reader=(cfg,revision)=>tool(cwd,async()=>assert.fail('no additional source request'),{
   useLedger:gatewayUseLedger(cfg),workSelection:cfg===first?selection:compositionSelection(cfg,{execution_revision:revision})});
 const local=reader(first,1);
 gatewayUseLedger(first).record('data_gateway_read','direct',observation);
 gatewayUseLedger(first).record('data_gateway_read','without-payload');
 for(const handle of ['direct',observation.reference]){
   const program={tools:[],program:"return tools.read("+JSON.stringify(handle)+",'/data/n');"};
   const ok=await local.execute('own-read',program);
   assert.equal(ok.isError,false,ok.content[0].text);
   assert.equal(JSON.parse(ok.content[0].text).result,42);
   for(const t of [reader(sibling,1),reader(retry,2)]){
     const denied=await t.execute('foreign',program);
     assert.equal(denied.isError,true);
     assert.match(denied.content[0].text,/current work revision/);
   }
 }
 assert.equal(selection().revision,1);
 assert.equal(selection().receipts.has('parent'),false);
 assert.equal(selection().receipts.has('without-payload'),false);
 assert.equal(compositionSelection(parent)().receipts.has('direct'),false);
}));

test('a full result handle and a ledger id must have a current work receipt',()=>fixture(async cwd=>{
 const rows=Array.from({length:500},(_,i)=>({id:i,text:'x'.repeat(100)}));
 const saved=await boundToolResult({content:[{type:'text',text:JSON.stringify({data:{rows}})}]},
   {cwd,toolName:'dynamic_discovery',callId:'discovery'});
 const ref=JSON.parse(saved.content[0].text).full_result;
 const receipts=new Set(),useLedger={record(){},resolve(id){assert.equal(id,'discovery');return {ok:true,reference:ref};}};
 const t=tool(cwd,async()=>assert.fail('no upstream call'),{useLedger,workSelection:()=>({revision:2,receipts})});
 for(const source of [ref,'discovery']){
   const input={tools:[],program:"return tools.read("+JSON.stringify(source)+",'/data/rows/0/id');"};
   receipts.clear();
   const blocked=await t.execute('withdrawn',input);
   assert.equal(blocked.isError,true);assert.match(blocked.content[0].text,/current work revision/);
   receipts.add('discovery');
   const checked=await t.execute('checked',input);
   assert.equal(checked.isError,false,checked.content[0].text);
   assert.equal(JSON.parse(checked.content[0].text).result,0);
 }
}));


test('job helper stops before alternative, review, changed identity or over-budget actions',()=>fixture(async cwd=>{
  for(const signal of ['choice','stop','review','changed','wait','conflict','gap','finished']){
    let calls=0;
    const t=tool(cwd,async()=>{
      calls++;
      const step={tool:'read',arguments:{job_id:signal==='changed'?'other':'owned'}};
      const data={state:'running',job_id:'owned'};
      const provenance={next_actions:[step]};
      if(signal==='choice')data.choice_points=[{id:'choose'}];
      if(signal==='conflict')data.next={tool:'read',arguments:{cursor:'conflicting'}};
      if(signal==='wait')step.not_before_seconds=10;
      if(signal==='gap')provenance.source_access_policy={retryable:false};
      if(signal==='finished')data.has_more=false;
      if(['stop','review'].includes(signal))provenance.navigation={schema:'gateway-navigation/1',
        decision:signal,action_count:1,repeat_same_input:false,requires_choice:true};
      return {content:[{type:'text',text:JSON.stringify({structuredContent:{status:'partial',data,provenance}})}]};
    });
    const result=await t.execute('no-poll-'+signal,{tools:['read'],program:`
      const initial=await tools.call('read',{});
      return await tools.awaitJob(initial.ref,{max_steps:4,poll_ms:0,max_wait_ms:10});`});
    assert.equal(result.isError,false,result.content[0].text);
    assert.equal(calls,1,signal);
    const body=JSON.parse(result.content[0].text).result;
    assert.equal(body.steps,0);
    assert.equal(body.data.job_id,'owned');
    assert.ok(body.final_ref);
  }
}));

test('followPages saves the page and reports a blocker instead of claiming completion',()=>fixture(async cwd=>{
  for(const condition of ['cycle','review','job','gap','missing']){
    let count=0;
    const t=tool(cwd,async()=>{
      count++;
      if(count===1)return native({next:{tool:'read',arguments:{cursor:1}}});
      const data={has_more:true,rows:[1],next:{tool:'read',arguments:{cursor:2}}};
      if(condition==='cycle')data.next.arguments.cursor=1;
      if(condition==='review')data.choice_points=[{id:'choice'}];
      if(condition==='job')data.next.arguments.job_id='other';
      if(condition==='gap')data.retry_same_request=false;
      if(condition==='missing')delete data.next;
      return native(data);
    });
    const result=await t.execute('stop-'+condition,{tools:['read'],program:`
      const root=await tools.call('read',{});
      const saved=[];
      const batch=await tools.followPages({ref:root.ref,pointer:'/data/next'},'/data/next',3,
        async page=>{saved.push(...page.data.rows);});
      return {...batch,saved};`});
    assert.equal(result.isError,false,result.content[0].text);
    const body=JSON.parse(result.content[0].text).result;
    assert.equal(count,2,condition);
    assert.deepEqual(body.saved,[1]);
    assert.equal(body.next,null);
    assert.ok(body.blocked);
  }
}));


test('awaitJob detects an anonymous polling cycle without resubmitting the same action',()=>fixture(async cwd=>{
  const sent=[];
  const t=tool(cwd,async(_name,args)=>{
    sent.push(args);
    return {isError:false,content:[{type:'text',text:JSON.stringify({structuredContent:{
      status:'partial',data:{state:'running'},provenance:{next_actions:[{tool:'read',arguments:{phase:'again'}}]},
    }})}]};
  });
  const result=await t.execute('cycle',{tools:['read'],program:`
    const initial=await tools.call('read',{phase:'start'});
    return tools.awaitJob(initial.ref,{max_steps:5,poll_ms:0});`});
  assert.equal(result.isError,false,result.content[0].text);
  assert.deepEqual(sent,[{phase:'start'},{phase:'again'}]);
  assert.equal(JSON.parse(result.content[0].text).result.steps,1);
}));
