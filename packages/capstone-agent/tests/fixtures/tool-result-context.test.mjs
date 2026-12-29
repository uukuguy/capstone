import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,readdir,rm,symlink,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {boundToolResult,restoreToolResult,readSavedObservation,structureIndex} from '../../src/capstone_agent/resources/tool-result-context.mjs';
import {createDataGatewayTools,validateGatewayBatch} from '../../src/capstone_agent/resources/general-data-gateway.mjs';

test('incomplete mapped references stop a batch before dispatch without constraining another provider',async()=>{
 const published=id=>({annotations:{readOnlyHint:true},progressive:{capability:{provider_id:id}}});
 const config={deadlineAt:Date.now()+10000,dataGateway:{catalog:{revision:'v',tools:{
   directory:{...published('a'),description:'measurement_id, metric_ref, definition_revision'},
   source:published('a'),independent:published('b')}}}};
 let sent=0;
 const fetchImpl=async()=>{sent++;return {ok:true,json:async()=>({schema:'capstone-gateway-preflight/1',
   catalog_revision:'v',executed:false,valid:true,errors:[]})}};
 const args={metric_ref:{measurement_id:'x',object_ref:{object_id:'a'}}};
 await assert.rejects(validateGatewayBatch(config,[{name:'independent',arguments:args},
   {name:'source',arguments:args}],{fetchImpl}),/Incomplete metric_ref.*directory/);
 assert.equal(sent,0);
 await validateGatewayBatch(config,[{name:'independent',arguments:args}],{fetchImpl});
 assert.equal(sent,1);
});

test('long declarations preserve selected pairs, uncertainty and exact fallback paths',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'declarations-'));
 t.after(()=>rm(cwd,{recursive:true,force:true}));
 const rows=['a','b','c'].map((business_goal,i)=>({business_goal,state:'needs_object_snapshot',
   missing_inputs:['object'],metric:{MEAS_ID:String(i),NAME_CHN:'metric '+i},notes:'x'.repeat(15000)}));
 const source={status:'partial',data:{padding:'p'.repeat(40000),business_resolutions:rows,snapshot:{revision:'v1'}},
   provenance:{next_actions:[{tool:'lookup',arguments:{queries:['0','1','2']}}]},gaps:[{reason:'missing_directory'}]};
 const run=async(maxChars=24000)=>JSON.parse((await boundToolResult({content:[{type:'text',
   text:JSON.stringify({structuredContent:source})}]},{cwd,toolName:'resolve',callId:'current',maxChars})).content[0].text);
 const {declarations:d}=await run();
 assert.deepEqual(d.business_resolutions,rows.map(({notes,...rest})=>rest));
 assert.equal(d.snapshot_revision,'v1');assert.equal(d.actions_pointer,'/provenance/next_actions');
 assert.deepEqual(d.gap_reasons,['missing_directory']);
 const small=await run(1500);
 assert.equal(small.declarations.pointer,'/data/business_resolutions');
 assert.deepEqual(await readSavedObservation(small.full_result,small.declarations.pointer,{cwd}),rows);
 delete source.data.business_resolutions;
 source.data.business_resolution={business_goal:'ambiguous',state:'unresolved',metric_candidates:[rows[0],rows[1]]};
 const item=(await run()).declarations.business_resolution;
 assert.equal(item.metric,undefined);assert.equal(item.candidate_count,2);
 assert.equal(item.candidates_pointer,'/data/business_resolution/metric_candidates');
});

test('a long business resolution keeps scope and evidence stage ahead of static navigation',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'scope-'));
 t.after(()=>rm(cwd,{recursive:true,force:true}));
 const source={status:'partial',data:{provider_id:'epri-national-dispatch-bus',
   business_map:{version:'national-business-map/1',title:'STATIC-MAP',details:'m'.repeat(32000)},
   agent_guidance:{version:'provider-description/1',purpose:'STATIC-GUIDE',runtime_rules:{rule:'x'.repeat(16000)}},
   business_resolution:{business_goal:'fixture',state:'needs_metric_disambiguation',
     requested_scope:'scope-A',missing_inputs:['matching_business_scope'],metric_read_from:'local_atlas',
     data_coverage_verified:false,evidence_stage:'directory_resolution_only',
     metric_candidates:[{MEAS_ID:'candidate',NAME_CHN:'scope-B'}]}},
   provenance:{next_actions:[],source_access_policy:{schema:'gateway-source-access/1',retryable:false,retry_after_seconds:30}}};
 const project=async()=>JSON.parse((await boundToolResult({content:[{type:'text',text:JSON.stringify({structuredContent:source})}]},
   {cwd,toolName:'lookup',callId:'current',maxChars:6000})).content[0].text);
 const {declarations,preview,full_result}=await project();
 const item=declarations.business_resolution;
 assert.equal(item.requested_scope,'scope-A');
 assert.equal(item.metric_read_from,'local_atlas');
 assert.equal(item.data_coverage_verified,false);
 assert.equal(item.evidence_stage,'directory_resolution_only');
 assert.equal(item.metric,undefined);
 assert.equal(preview.provenance.source_access_policy.retryable,false);
 assert.doesNotMatch(JSON.stringify(preview),/STATIC-GUIDE|STATIC-MAP/);
 for(const name of ['business_map','agent_guidance']){
   const pointer=preview.data[name].read_pointer;
   assert.equal(pointer,'/data/'+name);
   assert.deepEqual(await readSavedObservation(full_result,pointer,{cwd}),source.data[name]);
 }
 delete source.data.business_resolution;
 const discovery=await project();
 assert.match(JSON.stringify(discovery.preview),/STATIC-GUIDE/);
});

test('task-local partition evidence requires a common versioned mapping, never empty scans or errors',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'partitions-'));
 t.after(()=>rm(cwd,{recursive:true,force:true}));
 const tools=Object.fromEntries(['metadata','probe','read','other'].map(name=>[name,{name,inputSchema:{},
   annotations:{readOnlyHint:true,idempotentHint:true}}]));
 const dataGateway={taskId:'task',catalog:{revision:'r',tools,tool_hashes:Object.fromEntries(Object.keys(tools).map(k=>[k,k]))}};
 const config={dataGateway,deadlineAt:Date.now()+10000};
 let body,calls=0;
 const run=(name,args={})=>createDataGatewayTools(config,{cwd,fetchImpl:async(_,options)=>{
   const {call_id}=JSON.parse(options.body);calls++;
   return {ok:true,json:async()=>({result_json:JSON.stringify({structuredContent:body}),observation:{
     kind:'external_gateway_observation',task_id:'task',tool_call_id:call_id,tool:name,catalog_revision:'r',tool_schema_sha256:name}})};
 }}).find(tool=>tool.name===name).execute('call-'+calls,args);
 const metric=measurement_id=>({measurement_id,mapping_id:'mapping',revision:'v1',object_ref:{object_id:'object'}});
 const args={metric_ref:metric('a'),start_time:'2026-01-01T00:00:00Z',end_time:'2026-01-03T00:00:00Z'};
 body={status:'ok',data:{metrics:['a','b'].map(measurement_id=>({measurement_id,query_options:[{tool:'read',metric_ref:metric(measurement_id)}]}))}};
 await run('metadata');
 body={status:'partial',data:{source_revision:'v1',sources:[],scan_complete:false},gaps:[{reason:'invalid_query'}],
   provenance:{source_instance:'source'}};
 await run('probe',args);
 body.gaps=[{reason:'missing_annual_partition',scope:{missing_tables:['example_2026']}}];
 await run('probe',args);
 const narrow={...args,metric_ref:metric('b'),end_time:'2026-01-01T00:30:00Z'};
 await assert.rejects(run('read',narrow),/call-2/);
 assert.equal(calls,3);
 body={status:'ok',data:{}};
 await run('other',narrow);
 await run('read',{...narrow,source_id:'independent'});
 await run('read',{...narrow,metric_ref:{...metric('b'),revision:'v2'}});
 await run('read',{...narrow,metric_ref:{...metric('b'),mapping_id:'other'}});
 await run('read',{...narrow,end_time:'2027-01-02T00:00:00Z'});
 assert.equal(calls,8);
 body={status:'partial',data:{business_resolution:{business_goal:'x',state:'pending'}},provenance:{
   next_actions:[{tool:'other',arguments:{queries:['x']}},{tool:'unpublished',arguments:{}}]}};
 const response=await run('metadata');
 assert.deepEqual(JSON.parse(response.content[1].text).optional_actions,[{tool:'other',pointer:'/provenance/next_actions/0'}]);
 assert.equal(calls,9);
 body={status:'unavailable',data:[{result:{status:'unavailable',gaps:[{reason:'missing_annual_partition',
   scope:{missing_tables:['example_2026']}}],provenance:{source_instance:'test',source_revision:'rev'}}}]};
 const nested=await run('other');
 assert.deepEqual(JSON.parse(nested.content[1].text).gap_pointers,['/data/0/result/gaps']);
});

test('bounded structure index exposes populated containers before empty slots without leaking data',()=>{
 const value={...Object.fromEntries(Array.from({length:20},(_,i)=>['slot_'+i,{}])),
  'samples/~':[{time:'2020-01-01',measurement:'secret-value-canary'}]};
 const before=structuredClone(value),index=structureIndex(value);
 const array=index.containers.find(c=>c.pointer==='/samples~1~0');
 assert.ok(array);assert.equal(array.length,1);assert.deepEqual(array.item_keys,['time','measurement']);
 assert.equal(index.keys_truncated,true);assert.equal(index.partial,true);
 assert.ok(JSON.stringify(index).length<=900);assert.doesNotMatch(JSON.stringify(index),/secret-value-canary/);
 assert.deepEqual(value,before);
});

test('saved-file handles expose the same structured root and retain exact legacy pointers',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'observation-root-'));
 try{
  const value={status:'ok',data:{rows:Array.from({length:100},(_,i)=>({n:i,text:'x'.repeat(100)}))}};
  const result=await boundToolResult({content:[{type:'text',text:JSON.stringify({structuredContent:value})}]},{cwd,toolName:'dynamic',callId:'root'});
  const ref=JSON.parse(result.content[0].text).full_result;
  assert.equal((await readSavedObservation(ref,'',{cwd})).status,'ok');
  assert.equal(await readSavedObservation(ref,'/data/rows/4/n',{cwd}),4);
  assert.equal(await readSavedObservation(ref,'/structuredContent/data/rows/4/n',{cwd}),4);
  await assert.rejects(readSavedObservation({...ref,base_pointer:''},'',{cwd}),/reference/);
 }finally{await rm(cwd,{recursive:true,force:true});}
});

test('reused observations share immutable bytes while keeping each host call identity',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'observation-reuse-'));
 try{
  const native={content:[{type:'text',text:JSON.stringify({data:{rows:['x'.repeat(9000)]}})}]};
  const a=JSON.parse((await boundToolResult(native,{cwd,toolName:'source',callId:'first'})).content[0].text).full_result;
  const b=JSON.parse((await boundToolResult(native,{cwd,toolName:'source',callId:'second',storageCallId:'first'})).content[0].text).full_result;
  assert.equal(a.path,b.path);assert.equal(b.call_id,'second');assert.equal((await readdir(join(cwd,'.observations'))).length,1);
  assert.equal((await readSavedObservation(b,'/data/rows',{cwd}))[0].length,9000);
 }finally{await rm(cwd,{recursive:true,force:true});}
});

test('issued saved observations support exact reads and reject forged or cross-workspace references',async()=>{
 const cwd=await mkdtemp(join(tmpdir(),'observation-read-')),other=await mkdtemp(join(tmpdir(),'observation-other-'));
 try{
  const body=JSON.stringify({data:{rows:Array.from({length:200},(_,i)=>({id:i,text:'x'.repeat(100)}))}});
  const bounded=await boundToolResult({content:[{type:'text',text:body}]},{cwd,toolName:'dynamic',callId:'saved'});
  const ref=JSON.parse(bounded.content[0].text).full_result;
  assert.deepEqual(await readSavedObservation(ref,'/data/rows/7',{cwd}),{id:7,text:'x'.repeat(100)});
  await assert.rejects(readSavedObservation({...ref,sha256:'0'.repeat(64)},'/data',{cwd}),/reference/);
  await assert.rejects(readSavedObservation(ref,'/data',{cwd:other}),/workspace/);
  await writeFile(ref.path,body.replace('"id":0','"id":9'));
  await assert.rejects(readSavedObservation(ref,'/data',{cwd}),/identity changed/);
  await rm(ref.path);await writeFile(join(other,'value.json'),body);
  await symlink(join(other,'value.json'),ref.path);
  await assert.rejects(readSavedObservation(ref,'/data',{cwd}));
 }finally{await rm(cwd,{recursive:true,force:true});await rm(other,{recursive:true,force:true});}
});

test('a bounded structure index exposes nested row shape even when verbose metadata consumes the preview',async()=>{
  const cwd=await mkdtemp(join(tmpdir(),'observation-shape-'));
  try{
    const value={...Object.fromEntries(Array.from({length:18},(_,i)=>['metadata_'+i,'x'.repeat(500)])),
      data:{rows:Array.from({length:200},(_,i)=>({object_ref:'id_'+i,time:'2025-07-01',value:i})),unit:'MW'}};
    const body=JSON.stringify({structuredContent:value});
    const result=await boundToolResult({content:[{type:'text',text:body}]},{cwd,toolName:'source',callId:'shape'});
    const envelope=JSON.parse(result.content[0].text);
    assert.equal(envelope.structure.base_pointer,'/structuredContent');
    const rows=envelope.structure.containers.find(entry=>entry.pointer==='/data/rows');
    assert.equal(rows.length,200);assert.deepEqual(rows.item_keys,['object_ref','time','value']);
    assert.ok(JSON.stringify(result.content).length<=6000);
    assert.equal(await readFile(envelope.full_result.path,'utf8'),body);
  }finally{await rm(cwd,{recursive:true,force:true})}
});

test('large gateway data stays complete on disk and exact at the host while model content is bounded',async()=>{
  const cwd=await mkdtemp(join(tmpdir(),'bounded-observation-'));
  try{
    const data={status:'ok',data:{unit:'MW',points:Array.from({length:5000},(_,i)=>({time:i,value:i+.5}))},gaps:[]};
    const businessRef='opaque/result?scope=original&signature='+ 'a'.repeat(512);
    data.data.points[4999].result_ref=businessRef;
    const body=JSON.stringify({content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data});
    const raw={content:[{type:'text',text:body}],details:{kind:'external_gateway_observation',output_sha256:'host-issued'}};
    const result=await boundToolResult(raw,{cwd,toolName:'data_gateway_series',callId:'query',maxChars:6000});
    assert.ok(JSON.stringify(result.content).length<6000);
    const projected=JSON.parse(result.content[0].text);
    assert.equal(projected.preview_truncated,true);
    assert.equal(projected.full_result.sha256,createHash('sha256').update(body).digest('hex'));
    assert.equal(await readFile(projected.full_result.path,'utf8'),body);
    assert.equal(projected.preview.data.unit,'MW');
    assert.equal(projected.preview_pointer,'/structuredContent');
    assert.equal(JSON.stringify(projected.preview).includes(businessRef),false);
    assert.equal(await readSavedObservation(projected.full_result,'/data/points/4999/result_ref',{cwd}),businessRef);
    const saved=JSON.parse(await readFile(projected.full_result.path,'utf8'));
    assert.deepEqual(saved.structuredContent.data.unit,projected.preview.data.unit);
    const observed={...result,content:[...result.content,{type:'text',text:'Host observation reference: source-exact'}],
      details:{...result.details,native_research_source:{source_ref:'source-exact'}}};
    const restored=restoreToolResult(observed);
    assert.equal(restored.content[0].text,body);
    assert.equal(restored.content[1].text,'Host observation reference: source-exact');
    assert.deepEqual(restored.details,observed.details);
    assert.equal(JSON.stringify(result).includes('Host observation reference'),false);
  }finally{await rm(cwd,{recursive:true,force:true});}
});

test('small results are unchanged and task-local paths cannot collide',async()=>{
  const small={content:[{type:'text',text:'{"status":"ok"}'}],details:{}};
  assert.equal(await boundToolResult(small,{toolName:'small',callId:'one'}),small);
  assert.equal(restoreToolResult(small),small);
  const roots=await Promise.all([mkdtemp(join(tmpdir(),'bounded-one-')),mkdtemp(join(tmpdir(),'bounded-two-'))]);
  try{
    const raw={content:[{type:'text',text:JSON.stringify({data:'x'.repeat(12000)})}],details:{}};
    const [a,b]=await Promise.all(roots.map(cwd=>boundToolResult(raw,{cwd,toolName:'same',callId:'same'})));
    assert.notEqual(JSON.parse(a.content[0].text).full_result.path,JSON.parse(b.content[0].text).full_result.path);
    assert.equal(restoreToolResult(a).content[0].text,raw.content[0].text);
  }finally{await Promise.all(roots.map(cwd=>rm(cwd,{recursive:true,force:true})));}
});
test('a native-created observation directory link cannot redirect saved results outside the task',async()=>{
  const roots=await Promise.all([mkdtemp(join(tmpdir(),'observation-owner-')),mkdtemp(join(tmpdir(),'observation-outside-'))]);
  try{
    await symlink(roots[1],join(roots[0],'.observations'));
    await assert.rejects(boundToolResult({content:[{type:'text',text:'x'.repeat(12000)}]},
      {cwd:roots[0],toolName:'query',callId:'call'}),/directory is invalid/);
    assert.deepEqual(await readdir(roots[1]),[]);
  }finally{await Promise.all(roots.map(cwd=>rm(cwd,{recursive:true,force:true})));}
});
test('older saved observation previews shrink without changing messages, source references or recent/error results',async()=>{
  const {projectObservationHistory}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const cwd=await mkdtemp(join(tmpdir(),'issued-observation-'));
  try{
  const make=async(id,isError=false)=>{
    const result=await boundToolResult({content:[{type:'text',text:JSON.stringify({rows:Array.from({length:50},()=> 'x'.repeat(600))})}]},{cwd,toolName:'source',callId:id});
    return {role:'toolResult',toolCallId:id,toolName:'source',isError,content:[...result.content,{type:'text',text:'Host provenance stays exact.'}]};
  };
  const old=await make('old'),recent=await make('recent'),error=await make('failure',true),user={role:'user',content:'Generate the report.'};
  const messages=[user,old,error,recent],before=JSON.stringify(messages);
  const result=projectObservationHistory(messages,{recentPreviews:1,maxPreviewChars:500});
  assert.equal(JSON.stringify(messages),before);
  assert.equal(result[0],user);assert.equal(result[2],error);assert.equal(result[3],recent);
  const full=JSON.parse(old.content[0].text),small=JSON.parse(result[1].content[0].text);
  assert.deepEqual(small.full_result,full.full_result);
  assert.equal(small.history_preview_compacted,true);assert.equal(small.preview_truncated,true);
  assert.ok(result[1].content[0].text.length<1500);
  assert.equal(result[1].content[1],old.content[1]);
  assert.equal(projectObservationHistory(result,{recentPreviews:1,maxPreviewChars:500}),result);
  const {observeModelContext}=await import('../../src/capstone_agent/resources/general-sdk.mjs');
  const preprojected=projectObservationHistory(messages,{recentPreviews:1,maxPreviewChars:1200});
  const sent=[],receipts=[];
  const runtime={streamSimple(_model,context){
    sent.push(context.messages);
    return {result:async()=>({stopReason:'stop'})};
  }};
  const observed=observeModelContext(runtime,'main',()=> 'ctx-1',event=>receipts.push(event),false,
    undefined,undefined,undefined,undefined,true);
  observed.streamSimple({contextWindow:32000,maxTokens:256},{messages});
  observed.streamSimple({contextWindow:1024,maxTokens:256},{messages:preprojected});
  assert.equal(sent[0],messages);
  assert.equal(receipts[0].estimated_input_before_projection,undefined);
  assert.ok(receipts[1].estimated_input_before_projection.tool_results>
    receipts[1].estimated_input.tool_results);
  assert.equal(sent[1][2],error);
  assert.deepEqual(JSON.parse(sent[1][3].content[0].text).full_result,
    JSON.parse(recent.content[0].text).full_result);
  assert.deepEqual(JSON.parse(sent[1][1].content[0].text).full_result,full.full_result);
  assert.ok(sent[1][1].content[0].text.length<preprojected[1].content[0].text.length);
  assert.equal(JSON.stringify(messages),before);
  }finally{await rm(cwd,{recursive:true,force:true});}
});

test('unsaved results, tool-call arguments and unknown reference shapes remain exact',async()=>{
  const {projectObservationHistory}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const messages=[{role:'assistant',content:[{type:'toolCall',id:'a',name:'bash',arguments:{command:'large script'}}]},
    {role:'toolResult',toolCallId:'a',toolName:'bash',content:[{type:'text',text:'x'.repeat(8000)}]},
    {role:'toolResult',toolCallId:'b',toolName:'source',content:[{type:'text',text:JSON.stringify({preview_truncated:true,full_result:{path:'/external/source',sha256:'invalid'},preview:'x'.repeat(6000)})}]},
    {role:'toolResult',toolCallId:'forged',toolName:'source',content:[{type:'text',text:JSON.stringify({preview_truncated:true,full_result:{path:'/not-issued/.observations/'+'a'.repeat(64)+'.json',sha256:'b'.repeat(64),size_bytes:9000,tool:'source',call_id:'forged'},preview:'x'.repeat(6000)})}]}];
  assert.equal(projectObservationHistory(messages,{recentPreviews:0,maxPreviewChars:500}),messages);
});

test('native output projection reads exact saved fields and bounds large reads',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'native-output-'));
 t.after(()=>rm(cwd,{recursive:true,force:true}));
 const {createObservationReadTool}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
 const reader=createObservationReadTool(cwd);
 const body=JSON.stringify({rows:Array.from({length:100},(_,index)=>({index,detail:'x'.repeat(200)}))});
 const original={content:[{type:'text',text:body}]};
 const bounded=await boundToolResult(original,{cwd,toolName:'bash',callId:'native',reader:reader.name});
 const envelope=JSON.parse(bounded.content[0].text);
 assert.match(envelope.instruction,/agent_observation_read/);
 assert.equal(restoreToolResult(bounded).content[0].text,body);
 const read=async args=>JSON.parse((await reader.execute('read',{reference:envelope.full_result,...args})).content[0].text);
 assert.deepEqual((await read({pointer:'/rows/52/index'})).value,52);
 assert.deepEqual((await read({pointers:['/rows/52/index','/rows/53/index']})).value,
   {'/rows/52/index':52,'/rows/53/index':53});
 assert.deepEqual(await read({pointers:['/rows/52/index','/missing']}),{
   complete:true,value:{'/rows/52/index':52},missing_pointers:['/missing']});
 assert.equal((await read({pointer:'/rows',offset:52,limit:2})).next_offset,54);
 assert.equal((await read({pointer:'/rows'})).complete,false);
 const page=await read({pointer:'/rows',fields:['index','missing'],offset:50,limit:25});
 assert.equal(page.next_offset,75);
 assert.deepEqual(page.value,Array.from({length:25},(_,i)=>({index:50+i})));
 assert.equal((await read({reference:{...envelope.full_result,sha256:'0'.repeat(64)}})).code,'observation_unavailable');
});

test('native read excludes binary decoded as text and preserves image and text handling',async()=>{
 const {projectNativeRead}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
 const binary={content:[{type:'text',text:'PK\u0003\u0004\0binary'}],details:{}};
 const projected=projectNativeRead(binary);
 assert.doesNotMatch(JSON.stringify(projected.content),/PK/);
 assert.match(projected.content[0].text,/binary/);
 assert.deepEqual(restoreToolResult(projected),binary);
 const text={content:[{type:'text',text:'文本和 emoji ✅'}]};
 assert.equal(projectNativeRead(text),text);
 const image={content:[{type:'text',text:'image'},{type:'image',data:'base64',mimeType:'image/png'}]};
 assert.equal(projectNativeRead(image),image);
});

test('historical gateway reads project exact pointers and reject unadmitted calls',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'historical-gateway-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const {createObservationReadTool}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const path=join(cwd,'original.json'), body=JSON.stringify({structuredContent:{
    data:{data_ref:'opaque',points:[1,2,3]},provenance:{request_id:'original'},
  }});
  await writeFile(path,body);
  const reader=createObservationReadTool(cwd,[{path,tool_call_id:'admitted',
    sha256:createHash('sha256').update(body).digest('hex')}]);
  const args={historical_call_id:'admitted',pointers:['/data/data_ref','/data/points','/provenance/request_id']};
  const result=await reader.execute('read',args);
  assert.deepEqual(JSON.parse(result.content[0].text).value,{
    '/data/data_ref':'opaque','/data/points':[1,2,3],'/provenance/request_id':'original',
  });
  const partial=await reader.execute('read',{...args,pointers:['/optional','/data/data_ref']});
  assert.deepEqual(JSON.parse(partial.content[0].text),{
    complete:true,value:{'/data/data_ref':'opaque'},missing_pointers:['/optional'],
  });
  const unknown=await reader.execute('read',{...args,historical_call_id:'attempt:admitted'});
  assert.equal(unknown.isError,true);
  assert.equal(JSON.parse(unknown.content[0].text).code,'historical_call_unavailable');
  const invalid=await reader.execute('read',{...args,pointers:['data.points']});
  assert.equal(invalid.isError,true);
  assert.match(JSON.parse(invalid.content[0].text).message,/slash-prefixed JSON pointers/);
  await writeFile(path,'{}');
  assert.equal((await reader.execute('read',args)).isError,true);
});

test('request prefix identity tracks ordered contracts and model within its observer scope',async()=>{
  const {observeModelContext}=await import('../../src/capstone_agent/resources/general-sdk.mjs');
  const runtime={streamSimple:()=>({result:async()=>({stopReason:'stop'})})};
  const receipts=[];
  const observe=()=>observeModelContext(runtime,'main',()=> 'ctx-1',event=>receipts.push(event));
  const model={id:'model-one',provider:'fixture',api:'fixture'};
  const context={systemPrompt:'Task policy',tools:[{name:'read',parameters:{type:'object'}},{name:'list'}]};
  const observer=observe();
  observer.streamSimple(model,context);
  observer.streamSimple(model,{...context,messages:[{role:'user',content:'New instruction'}]});
  observer.streamSimple(model,{...context,tools:[...context.tools].reverse()});
  observer.streamSimple({...model,id:'model-two'},context);
  observe().streamSimple(model,context);
  const fingerprints=receipts.map(event=>event.prefix_fingerprint);
  assert.match(fingerprints[0],/^[0-9a-f]{64}$/);
  assert.equal(fingerprints[1],fingerprints[0]);
  assert.equal(new Set(fingerprints).size,4);
});

test('unfit thin requests report capacity without provider dispatch',async()=>{
  const {observeModelContext}=await import('../../src/capstone_agent/resources/general-sdk.mjs');
  const runtime={streamSimple:()=>assert.fail('Oversized request reached provider')};
  const receipts=[], failures=[];
  const observer=observeModelContext(runtime,'main',()=> 'ctx-1',event=>receipts.push(event),
    false,undefined,undefined,undefined,undefined,true,error=>failures.push(error));
  assert.throws(()=>observer.streamSimple({id:'fixture',contextWindow:1200,maxTokens:200},{
    systemPrompt:'policy',messages:[{role:'user',content:'a'.repeat(5000)}],
  }),{code:'capacity_exceeded',dimension:'model_input_tokens',limit:950});
  assert.equal(failures.length,1);
  assert.equal(receipts.at(-1).state,'failed');
  assert.equal(receipts.at(-1).estimated_input.messages,1250);
  assert.equal(receipts.at(-1).encoding_allowance_tokens,50);
});

test('host follows historical gateway arguments exactly and rejects changed observations',async()=>{
 const {createHistoricalGatewayFollow}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
 const cwd=await mkdtemp(join(tmpdir(),'historical-gateway-follow-'));
 try{
  const path=join(cwd,'admitted.json');
  const args={offset:1,filters:null,order_by:null};
  const document={structuredContent:{status:'ok',data:{next:{tool:'published_read',arguments:args}}}};
  const body=JSON.stringify(document);
  await writeFile(path,body);
  const calls=[];
  const invoke=async(name,params)=>{calls.push([name,params]);return {content:[],details:{kind:'external_gateway_observation'}};};
  const admitted=[{tool_call_id:'first',path,sha256:createHash('sha256').update(body).digest('hex')}];
  const catalog={registered_read:{name:'published_read'},forbidden:{name:'other'}};
  const follow=createHistoricalGatewayFollow(admitted,catalog,['registered_read'],invoke);
  const selection={historical_call_id:'first',pointer:'/data/next'};
  const result=await follow.execute('second',selection);
  assert.deepEqual(calls,[['registered_read',args]]);
  assert.equal(result.details,undefined);
  const missing=await follow.execute('foreign',{...selection,historical_call_id:'unknown'});
  assert.equal(JSON.parse(missing.content[0].text).executed,false);
  await assert.rejects(follow.execute('edited',{...selection,arguments:{offset:2}}),/pointer|arguments/i);
  const denied=createHistoricalGatewayFollow(admitted,catalog,[],invoke);
  await assert.rejects(denied.execute('denied',selection),/admitted|registered/i);
  await writeFile(path,body.replace('"offset":1','"offset":2'));
  await assert.rejects(follow.execute('changed',selection),/digest/i);
  assert.equal(calls.length,1);
 }finally{await rm(cwd,{recursive:true,force:true});}
});

test('provider receives framed gateway data and the host retains original bytes and references',async()=>{
 const {observeModelContext}=await import('../../src/capstone_agent/resources/general-sdk.mjs');
 const sent=[];
 const observer=observeModelContext({streamSimple(_model,context){sent.push(context.messages);return {};}},
   'main',()=> 'ctx-1',()=>{});
 const text='{"structuredContent":{"status":"partial"}}';
 const reference={type:'text',text:'{"observation_ref":"one"}'};
 const source={role:'toolResult',toolCallId:'one',toolName:'data_gateway_source',content:[{type:'text',text},reference]};
 const other={...source,toolName:'other'};
 observer.streamSimple({}, {messages:[source,other]});
 const framed=sent[0][0].content;
 const match=framed[0].text.match(/BEGIN GATEWAY OBSERVATION ([0-9a-f]{32})\n(.*)\nEND GATEWAY OBSERVATION \1$/s);
 assert.equal(match?.[2],text);
 assert.equal(framed[1],reference);
 assert.equal(source.content[0].text,text);
 assert.equal(sent[0][1],other);
});

test('pressure projection reduces short text envelopes and preserves exact saved reads',async()=>{
 const {observeModelContext}=await import('../../src/capstone_agent/resources/general-sdk.mjs');
 const cwd=await mkdtemp(join(tmpdir(),'pressure-preview-'));
 try{
  const body='Retained synthetic evidence. '.repeat(210);
  const result=await boundToolResult({content:[{type:'text',text:body}]},
    {cwd,toolName:'bash',callId:'old',maxChars:4000,reader:'agent_observation_read'});
  const envelope=JSON.parse(result.content[0].text);
  assert.ok(JSON.stringify(envelope.preview).length<512);
  const old={role:'toolResult',toolCallId:'old',toolName:'bash',content:result.content};
  const recentResult=await boundToolResult({content:[{type:'text',text:body}]},
    {cwd,toolName:'bash',callId:'recent',maxChars:4000,reader:'agent_observation_read'});
  const recent={...old,toolCallId:'recent',content:recentResult.content};
  const sent=[],receipts=[];
  const observer=observeModelContext({streamSimple(_model,context){sent.push(context.messages);return {};}},
    'main',()=> 'ctx-1',event=>receipts.push(event),false,undefined,undefined,undefined,undefined,true);
  observer.streamSimple({contextWindow:768,maxTokens:256},{messages:[old,recent]});
  const compact=JSON.parse(sent[0][0].content[0].text);
  assert.deepEqual(compact.full_result,envelope.full_result);
  assert.equal(compact.structure,undefined);
  assert.equal(sent[0][1],recent);
  assert.equal(await readSavedObservation(compact.full_result,'',{cwd}),body);
  assert.ok(receipts[0].estimated_input_before_projection.tool_results>receipts[0].estimated_input.tool_results);
  observer.streamSimple({contextWindow:620,maxTokens:256},{messages:[old,recent]});
  assert.deepEqual(JSON.parse(sent[1][1].content[0].text).full_result,
    JSON.parse(recent.content[0].text).full_result);
  assert.equal(JSON.parse(sent[1][1].content[0].text).structure,undefined);
  assert.ok(receipts.find(event=>event.state==='started'&&event.input_ceiling_tokens===364)
    .estimated_input.tool_results<364);
 }finally{await rm(cwd,{recursive:true,force:true});}
});

test('boundToolResult with projectStructured deduplicates MCP text while keeping raw bytes on disk',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'project-structured-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const payload={status:'ok',data:{rows:Array.from({length:60},(_,i)=>({id:i,name:'station_'+i}))}};
  const rawBody=JSON.stringify({content:[{type:'text',text:JSON.stringify(payload)}],structuredContent:payload});
  assert.ok(rawBody.length>2000);
  const rawResult={content:[{type:'text',text:rawBody}],details:{kind:'external_gateway_observation'}};
  const bounded=await boundToolResult(rawResult,{cwd,toolName:'data_gateway_read',callId:'proj-1',
    maxChars:24000,retain:true,projectStructured:true});
  assert.equal(bounded.content.length,1);
  assert.equal(bounded.content[0].text,JSON.stringify(payload));
  assert.ok(bounded.content[0].text.length<rawBody.length);
  const {savedToolObservation}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const saved=savedToolObservation(bounded);
  assert.ok(saved?.reference?.path);
  assert.equal(await readFile(saved.reference.path,'utf8'),rawBody);
  assert.equal(restoreToolResult(bounded).content[0].text,rawBody);
});

test('createObservationReadTool resolves observation_ref, normalizes single pointer paging, auto-resolves single array, and fits budget via binary search',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'obs-read-wave1-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const {createObservationReadTool,savedToolObservation}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const {createGatewayUseLedger}=await import('../../src/capstone_agent/resources/gateway-tool-use.mjs');
  const rows=Array.from({length:20},(_,i)=>({id:i,note:'n'.repeat(120)}));
  const rawBody=JSON.stringify({structuredContent:{status:'ok',data:{rows}}});
  const bounded=await boundToolResult({content:[{type:'text',text:rawBody}]},{cwd,toolName:'data_gateway_read',callId:'call-ref-1',retain:true});
  const ledger=createGatewayUseLedger();
  ledger.record('data_gateway_read','call-ref-1',{...savedToolObservation(bounded),ok:true});
  const reader=createObservationReadTool(cwd,[],{useLedger:ledger,maxReadBytes:900});

  const normalized=await reader.execute('norm',{observation_ref:'call-ref-1',pointers:['/data/rows'],limit:2,offset:1});
  assert.equal(normalized.isError,false);
  const normBody=JSON.parse(normalized.content[0].text);
  assert.equal(normBody.value.length,2);
  assert.equal(normBody.value[0].id,1);

  const autoResolved=await reader.execute('auto',{observation_ref:'call-ref-1',pointer:'/data',limit:2,offset:0});
  assert.equal(autoResolved.isError,false);
  const autoBody=JSON.parse(autoResolved.content[0].text);
  assert.equal(autoBody.resolved_pointer,'/data/rows');
  assert.equal(autoBody.value.length,2);

  const trimmed=await reader.execute('trim',{observation_ref:'call-ref-1',pointer:'/data/rows',limit:20,offset:0});
  assert.equal(trimmed.isError,false);
  const trimBody=JSON.parse(trimmed.content[0].text);
  assert.equal(trimBody.budget_trimmed,true);
  assert.ok(trimBody.value.length>=1&&trimBody.value.length<20);
  assert.ok(Buffer.byteLength(trimmed.content[0].text)<=900);
});

test('createHistoricalGatewayFollow advances multi-step next_actions when max_steps > 1 and rejects extra keys',async t=>{
  const {createHistoricalGatewayFollow}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
  const cwd=await mkdtemp(join(tmpdir(),'historical-follow-steps-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const path=join(cwd,'initial.json');
  const initialDoc={structuredContent:{status:'ok',data:{state:'queued'},provenance:{next_actions:[{tool:'poll_job',arguments:{job:'j1',step:1}}]}}};
  const body=JSON.stringify(initialDoc);
  await writeFile(path,body);
  const calls=[];
  const invoke=async(name,params)=>{
    calls.push([name,params]);
    if(params.step===1){
      return {isError:false,content:[{type:'text',text:JSON.stringify({structuredContent:{
        status:'partial',data:{state:'running',poll_after_seconds:0.01},
        provenance:{next_actions:[{tool:'poll_job',arguments:{job:'j1',step:2}}]},
      }})}]};
    }
    return {isError:false,content:[{type:'text',text:JSON.stringify({structuredContent:{
      status:'ok',data:{state:'completed',rows:[1,2,3]},
    }})}]};
  };
  const admitted=[{tool_call_id:'call-init',path,sha256:createHash('sha256').update(body).digest('hex')}];
  const catalog={data_gateway_poll_job:{name:'poll_job'}};
  const follow=createHistoricalGatewayFollow(admitted,catalog,['data_gateway_poll_job'],invoke);
  const result=await follow.execute('loop',{historical_call_id:'call-init',pointer:'/provenance/next_actions/0',max_steps:3,max_wait_ms:1000});
  assert.equal(result.isError,false);
  assert.deepEqual(calls,[['data_gateway_poll_job',{job:'j1',step:1}],['data_gateway_poll_job',{job:'j1',step:2}]]);
  const meta=JSON.parse(result.content.at(-1).text);
  assert.equal(meta.steps_executed,2);
  await assert.rejects(follow.execute('bad',{historical_call_id:'call-init',pointer:'/provenance/next_actions/0',max_steps:2,arguments:{extra:1}}),
    /historical call ID and action pointer/i);
});

test('historical follow never chooses between alternatives or advances through a stop signal',async t=>{
  const {createHistoricalGatewayFollow}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
  const cwd=await mkdtemp(join(tmpdir(),'follow-choices-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const path=join(cwd,'start.json');
  const action=step=>({tool:'get',arguments:{step}});
  const body=JSON.stringify({status:'ok',data:{next_action:action(1)}});
  await writeFile(path,body);
  const admitted=[{tool_call_id:'start',path,sha256:createHash('sha256').update(body).digest('hex')}];
  const source={status:'partial',data:{has_more:true},provenance:{next_actions:[action(2)]}};
  for(const response of [
    {...source,provenance:{next_actions:[action(2),action(3)]}},
    {...source,provenance:{...source.provenance,agent_guidance:{next_actions:[action(3)]}}},
    {...source,data:{has_more:true,choice_points:[{kind:'scope'}]}},
    {...source,data:{has_more:true,requires_confirmation:true}},
    {...source,data:{has_more:true,retry_same_request:false}},
    {...source,data:{has_more:true,state:'needs_metric_disambiguation'}},
    {...source,provenance:{next_actions:[action(1)]}},
    {...source,provenance:{next_actions:[{tool:'get',arguments:{job_id:'other'}}]}},
    {...source,provenance:{next_actions:[{tool:'get',arguments:{preparation_ref:'new'}}]}},
    {...source,provenance:{next_actions:[{tool:'alternate',arguments:{step:2}}]}},
    {...source,data:{has_more:true,next_action:action(3)}},
    {...source,provenance:{next_actions:[{...action(2),requires_approval:true}]}},
    {...source,provenance:{...source.provenance,source_access_policy:{schema:'gateway-source-access/1',retryable:false}}},
    {...source,data:{complete:true}},
    {...source,data:{state:'needs_metric_disambiguation'}},
  ]){
    const calls=[];
    const follow=createHistoricalGatewayFollow(admitted,{read:{name:'get'},alt:{name:'alternate'}},['read','alt'],async(name,args)=>{
      calls.push(args.step);
      return {isError:false,content:[{type:'text',text:JSON.stringify({structuredContent:response})}]};
    });
    const result=await follow.execute('start',{historical_call_id:'start',pointer:'/data/next_action',max_steps:3});
    assert.deepEqual(calls,[1]);
    assert.deepEqual(JSON.parse(result.content[0].text).structuredContent,response);
  }
});

test('historical follow merges identical page pointers and honors waits before invoking',async t=>{
  const {createHistoricalGatewayFollow}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
  const cwd=await mkdtemp(join(tmpdir(),'follow-cursors-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const path=join(cwd,'saved.json');
  const action=(cursor,delay=0)=>({tool:'get',arguments:{cursor},not_before_seconds:delay});
  const body=JSON.stringify({status:'ok',data:{next:action(1),next_action:action(1,5)}});
  await writeFile(path,body);
  const admitted=[{tool_call_id:'start',path,sha256:createHash('sha256').update(body).digest('hex')}];
  const calls=[];
  const follow=createHistoricalGatewayFollow(admitted,{read:{name:'get'}},['read'],async(name,args)=>{
    calls.push(args.cursor);
    const response={status:'ok',data:{has_more:true,next:action(2)},
      provenance:{next_actions:[{...action(2),tool:'read'}],agent_guidance:{next_actions:[action(2)]}}};
    return {isError:false,content:[{type:'text',text:JSON.stringify(response)}]};
  });
  const input={historical_call_id:'start',pointer:'/data/next_action',max_steps:4,max_wait_ms:0};
  await assert.rejects(follow.execute('loop',input),/wait exceeds the follow budget/);
  assert.deepEqual(calls,[]);
  const result=await follow.execute('loop',{...input,pointer:'/data/next'});
  assert.deepEqual(calls,[1,2]);
  assert.equal(JSON.parse(result.content.at(-1).text).steps_executed,2);
});

test('createHistoricalGatewayFollow stops when step reaches state=succeeded despite optional next_actions',async t=>{
  const {createHistoricalGatewayFollow}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
  const cwd=await mkdtemp(join(tmpdir(),'historical-follow-terminal-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const path=join(cwd,'initial.json');
  const initialDoc={structuredContent:{status:'ok',data:{state:'queued'},provenance:{agent_guidance:{next_actions:[{tool:'poll_job',arguments:{job:'j1'}}]}}}};
  const body=JSON.stringify(initialDoc);
  await writeFile(path,body);
  const calls=[];
  const invoke=async(name,params)=>{
    calls.push([name,params]);
    return {isError:false,content:[{type:'text',text:JSON.stringify({structuredContent:{
      status:'ok',data:{state:'succeeded',hourly_summary:[{hour:'00',mean:10}]},
      provenance:{agent_guidance:{next_actions:[{tool:'read_points',arguments:{job:'j1'}}]}},
    }})}]};
  };
  const admitted=[{tool_call_id:'call-init',path,sha256:createHash('sha256').update(body).digest('hex')}];
  const catalog={data_gateway_poll_job:{name:'poll_job'},data_gateway_read_points:{name:'read_points'}};
  const follow=createHistoricalGatewayFollow(admitted,catalog,['data_gateway_poll_job','data_gateway_read_points'],invoke);
  const result=await follow.execute('loop-terminal',{historical_call_id:'call-init',pointer:'/provenance/agent_guidance/next_actions/0',max_steps:3,max_wait_ms:1000});
  assert.equal(result.isError,false);
  assert.deepEqual(calls,[['data_gateway_poll_job',{job:'j1'}]]);
  assert.equal(JSON.parse(result.content.at(-1).text).steps_executed,1);
});

test('boundToolResult truncated preview prioritizes summary, conflict, and guidance keys',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'observation-priority-keys-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const extraFields=Object.fromEntries(Array.from({length:20},(_,i)=>['extra_field_'+i,'v'.repeat(500)]));
  const payload={
    ...extraFields,
    table_object_conflict:true,
    aggregates:{count:1440},
    hourly_summary:[{hour:'00:00',mean:100.5}],
    batch_summary:{succeeded:3},
    by_data_source:{src_a:{total_points:60}},
    next_actions:[{tool:'next_step',arguments:{id:1}}],
  };
  const result=await boundToolResult({content:[{type:'text',text:JSON.stringify({structuredContent:payload})}]},{
    cwd,toolName:'data_gateway_query',callId:'priority-1',maxChars:6000,
  });
  const projected=JSON.parse(result.content[0].text);
  assert.equal(projected.preview_truncated,true);
  for(const key of ['table_object_conflict','aggregates','hourly_summary','batch_summary','by_data_source','next_actions']){
    assert.ok(Object.hasOwn(projected.preview,key),`missing priority key ${key}`);
  }
});

test('boundToolResult compacts heavy nested arrays while keeping by_data_source aggregates intact',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'observation-compact-heavy-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const makePoints=prefix=>Array.from({length:60},(_,i)=>({
    time:`2026-12-01T00:${String(i).padStart(2,'0')}:00+00:00`,
    value:`${prefix}.${i}`,
    series:`{"data_source_id":"${prefix}","metric_id":"51112001","object_id":"0101340000"}`,
    quality:'valid',
    source_metadata:{
      collect_time:`2026-12-01T00:${String(i).padStart(2,'0')}:00+08:00`,
      business_quality:'raw_telemetered_valid',
      description:`Detailed point metadata for ${prefix} sample index ${i} with extended diagnostic payload `.repeat(3),
    },
  }));
  const makeSource=id=>({
    data_source_id:id,
    state:'succeeded',
    total_points:60,
    non_empty:true,
    aggregates:[[{series_id:`{"data_source_id":"${id}"}`,count:60,invalid_count:0,min:'0.0',max:'12.5',mean:'3.2'}]],
    windows:[{start_time:'2026-12-01T00:00:00+08:00',end_time:'2026-12-01T01:00:00+08:00',result:{job_id:`job_${id}`,state:'succeeded',points:makePoints(id)}}],
  });
  const doc={structuredContent:{
    status:'ok',
    provenance:{
      provider_id:'epri-national-dispatch-bus',
      source_fingerprint:'national-sg-via-28.160.2.32-20261109',
      notes:Array.from({length:12},(_,i)=>`provenance-entry-${i}-`+'p'.repeat(300)),
    },
    gaps:[],
    data:{by_data_source:[makeSource('0021340000'),makeSource('0021990100')]},
  }};
  const body=JSON.stringify(doc);
  assert.ok(body.length>20000);
  const result=await boundToolResult({content:[{type:'text',text:body}]},{
    cwd,toolName:'data_gateway_sample',callId:'compact-1',maxChars:6000,
  });
  const projected=JSON.parse(result.content[0].text);
  assert.equal(projected.preview_truncated,true);
  const sources=projected.preview.data.by_data_source;
  assert.equal(sources.length,2);
  assert.equal(sources[0].data_source_id,'0021340000');
  assert.equal(sources[0].non_empty,true);
  assert.equal(sources[0].total_points,60);
  assert.equal(sources[0].aggregates[0][0].max,'12.5');
  assert.equal(sources[1].data_source_id,'0021990100');
  assert.equal(sources[1].aggregates[0][0].count,60);
  assert.equal(sources[0].windows.preview_type,'array');
  assert.equal(sources[0].windows.total_items,1);
});

test('projectObservationHistory compacts superseded Work-mode wrapped job polls',async()=>{
  const {projectObservationHistory}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
  const makeMsg=(node,completed,state='running')=>({
    role:'toolResult',
    toolCallId:`call-${node}`,
    toolName:'data_gateway_get_national_measurement_query',
    isError:false,
    content:[{
      type:'text',
      text:JSON.stringify({
        work_node:node,
        status:'partial',
        observation_ref:`obs-${node}`,
        output:{
          status:'partial',
          data:{
            job_id:'job-123',
            state,
            completed_shards:completed,
            total_shards:120,
            recent_attempts:Array.from({length:12},(_,i)=>({shard:i,state:'committed',note:'verbose-poll-data'})),
          },
        },
      }),
    }],
  });
  const messages=[makeMsg('t1_0',10),makeMsg('t2_0',30),makeMsg('t3_0',60)];
  const projected=projectObservationHistory(messages,{recentPreviews:1,maxPreviewChars:200});
  const firstOut=JSON.parse(projected[0].content[0].text);
  const secondOut=JSON.parse(projected[1].content[0].text);
  const latestOut=JSON.parse(projected[2].content[0].text);
  assert.equal(firstOut.output.superseded_by_newer_poll,true);
  assert.equal(firstOut.output.completed_shards,10);
  assert.equal(secondOut.output.superseded_by_newer_poll,true);
  assert.equal(secondOut.output.completed_shards,30);
  assert.equal(latestOut.output.superseded_by_newer_poll,undefined);
  assert.equal(latestOut.output.data.completed_shards,60);
});
