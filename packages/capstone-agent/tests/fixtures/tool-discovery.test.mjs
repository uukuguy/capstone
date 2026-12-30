import test from 'node:test';
import assert from 'node:assert/strict';
import {createToolDiscovery} from '../../src/capstone_agent/resources/general-tool-discovery.mjs';
import {mkdtemp,readFile,realpath,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createServer} from 'node:http';
import * as host from '../../src/capstone_agent/resources/general-sdk.mjs';
import {resolveGatewayContracts} from '../../src/capstone_agent/resources/general-data-gateway.mjs';
import {compositionPolicy} from '../../src/capstone_agent/resources/tool-composition.mjs';

function fixture(options={}) {
  let calls=0;
  const publications=Object.fromEntries(Array.from({length:20},(_,i)=>['source_'+i,{
    description:'Published source '+i+' '+'x'.repeat(500),
    inputSchema:{type:'object',properties:{query:{type:'string'}},required:['query']},
    outputSchema:{type:'object',properties:{value:{type:'number'}}}}]));
  const tools=Object.entries(publications).map(([name,p])=>({name,label:name,description:p.description,
    parameters:p.inputSchema,execute:async()=>{calls++;return {content:[{type:'text',text:'observed'}]};}}));
  return {controller:createToolDiscovery({tools,publications,admittedNames:Object.keys(publications).slice(0,19),...options}),calls:()=>calls};
}

test('domain publications use bounded discovery without gateway grants or eager schemas',async()=>{
 const schema={type:'object',properties:{model:{type:'string'}},required:['model'],additionalProperties:false};
 const config={applicationPolicy:{allowed_tools:['bash','agent_tool_search','agent_tool_load','pack_inspect']},
  domainTools:{onDemandTools:true,catalog:{tools:{pack_inspect:{description:'Inspect the registered model',inputSchema:schema},
    pack_private:{description:'Unadmitted action',inputSchema:schema}},tool_hashes:{pack_inspect:'exact-revision'}}}};
 const discovery=host.createApplicationToolDiscovery(config);
 assert.ok(discovery);
 assert.deepEqual(discovery.initialToolNames(config.applicationPolicy.allowed_tools),['bash','agent_tool_search','agent_tool_load']);
 const search=JSON.parse((await discovery.tools[0].execute('search',{query:'registered model'})).content[0].text);
 assert.deepEqual(search.tools.map(t=>t.name),['pack_inspect']);
 const options=host.applicationToolOptions(config,[],undefined,discovery);
 assert.equal(options.customTools.filter(t=>t.name==='pack_inspect').length,1);
 assert.equal(options.customTools.some(t=>t.name==='pack_private'),false);
 await assert.rejects(options.customTools.find(t=>t.name==='pack_inspect').execute('early',{model:'m'}),/tool_not_active/);
 const loaded=await discovery.tools[1].execute('load',{names:['pack_inspect']});
 assert.ok(JSON.stringify(loaded).includes('exact-revision'));
 assert.deepEqual(options.customTools.find(t=>t.name==='pack_inspect').parameters,schema);
 assert.deepEqual(discovery.admittedTools.map(t=>t.name),['pack_inspect']);
 discovery.close();
});

test('thin discovery shortens previews while preserving the exact selected contract',async()=>{
 const publication={name:'inspect',description:'Inventory details. '+'x'.repeat(500),inputSchema:{type:'object'}};
 const discovery=host.createApplicationToolDiscovery({thinInitialContext:true,
  applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load','pack_inspect']},
  domainTools:{onDemandTools:true,catalog:{tools:{pack_inspect:publication}}}});
 const search=async args=>JSON.parse((await discovery.tools[0].execute('query',args)).content[0].text);
 const preview=(await search({query:'inspect'})).tools[0];
 assert.equal(preview.description.length,240);
 assert.deepEqual((await search({query:'inspect',exact_contract:true})).tools[0].publication,publication);
 discovery.close();
});

test('mixed discovery preserves gateway composition scope and rejects identity collisions',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'mixed-discovery-'));t.after(()=>rm(cwd,{recursive:true,force:true}));
 const publication={description:'Read admitted data',inputSchema:{type:'object'}};
 const config={toolResultCwd:cwd,deadlineAt:Date.now()+10000,toolComposition:compositionPolicy,
  applicationPolicy:{allowed_tools:['bash','write','agent_tool_search','agent_tool_load','agent_tools_execute','source_read','pack_inspect']},
  dataGateway:{onDemandTools:true,catalog:{revision:'fixture',tools:{source_read:publication},entry_tools:['source_read']}},
  domainTools:{onDemandTools:true,catalog:{tools:{pack_inspect:publication}}}};
 const discovery=host.createApplicationToolDiscovery(config);
 assert.deepEqual(discovery.initialToolNames(['source_read','pack_inspect']),['agent_tool_search','agent_tool_load','source_read']);
 const options=host.applicationToolOptions(config,[],undefined,discovery);
 const tool=options.customTools.find(t=>t.name==='agent_tools_execute');assert.ok(tool);
 const result=await tool.execute('blocked',{calls:[{id:'domain',tool:'pack_inspect',arguments:{}}]});
 assert.equal(result.isError,true);assert.match(JSON.stringify(result),/not admitted|not published|not granted/i);
 discovery.close();
 config.domainTools.catalog.tools.source_read=publication;
 assert.throws(()=>host.createApplicationToolDiscovery(config),/conflicting registered identities/);
});

test('an explicit identity inside a search is not replaced by description references',async()=>{
 const publications={a_related:{name:'related',description:'Use requested_action contract fields'},
  z_requested:{name:'requested_action',description:'Read an exact snapshot'},
  hidden:{name:'private_action',description:'requested_action contract fields'}};
 const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
  admittedNames:['a_related','z_requested'],pageSize:1});
 const result=JSON.parse((await c.tools[0].execute('find',{query:'requested_action contract fields'})).content[0].text);
 assert.deepEqual(result.tools.map(t=>t.name),['z_requested']);
 assert.equal(result.match_mode,'identity_terms');assert.equal(result.total,1);
 const hidden=JSON.parse((await c.tools[0].execute('find',{query:'private_action'})).content[0].text);
 assert.equal(hidden.total,0);
});

test('discovery ranks publication name terms before description-only ties',async()=>{
 const publications={a_inspect:{name:'inspect',description:'Read a view'},
  z_read_view:{name:'read_view',description:'Read a saved resource'},
  hidden_read_view:{name:'private_read_view',description:'Read a view'}};
 const discovery=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
   admittedNames:['a_inspect','z_read_view'],pageSize:1,appendLoads:true});
 const search=async args=>JSON.parse((await discovery.tools[0].execute('find',args)).content[0].text);
 assert.equal((await search({query:'read view'})).tools[0].name,'z_read_view');
 assert.equal((await search({query:'read view',offset:1})).tools[0].name,'a_inspect');
 const partial=await search({query:'read view a unknown'});
 assert.equal(partial.tools[0].name,'z_read_view');
 assert.deepEqual(partial.published_names,['inspect','read_view']);
 assert.equal((await search({query:'inspect'})).tools[0].name,'a_inspect');
 assert.equal((await search({query:'unmatched wording'})).published_names,undefined);
});

test('unresolved publications load exact contracts before registration without placeholder schemas',async t=>{
 const cwd=await mkdtemp(join(tmpdir(),'progressive-discovery-'));t.after(()=>rm(cwd,{recursive:true,force:true}));
 const publications={selected:{name:'source',description:'Read selected',progressive:{tool_key:'key'}}};
 const registrations=[],hooks=new Map();let reads=0;
 const c=createToolDiscovery({cwd,publications,tools:[{name:'selected',execute:async()=>({content:[]})}],admittedNames:['selected'],
  resolveContracts:async names=>{reads++;assert.deepEqual(names,['selected']);return {selected:{...publications.selected,inputSchema:{type:'object',required:['value']}}};}});
 c.configure({on:(name,fn)=>hooks.set(name,fn),registerTool:t=>registrations.push(t),getActiveTools:()=>[],setActiveTools:()=>{}});
 assert.equal(c.guardedTools.length,0);
 const inspected=JSON.parse((await c.tools[0].execute('inspect',{query:'source',exact_contract:true})).content[0].text);
 assert.deepEqual(inspected.tools[0].publication.inputSchema,{type:'object',required:['value']});
 const selected=JSON.parse((await c.tools[0].execute('fields',{query:'source',exact_contract:true,
  contract_pointers:['/inputSchema/required','/usage']})).content[0].text);
 assert.deepEqual(selected.fields,{'/inputSchema/required':{value:['value']},'/usage':{present:false}});
 assert.equal(reads,1);assert.equal(registrations.length,0);
 await assert.rejects(c.tools[0].execute('inspect-unknown',{query:'unknown',exact_contract:true}),/not admitted for this task/);
 await c.tools[1].execute('load',{names:['selected']});
 assert.equal(reads,1);assert.equal(registrations.length,1);
 assert.deepEqual(registrations[0].parameters,{type:'object',required:['value']});
 await c.tools[1].execute('load-again',{names:['selected']});assert.equal(reads,1);
});

for(const mode of ['parent','managed-child'])for(const source of ['gateway','domain','mission-gateway'])test('actual pinned SDK '+mode+' loads exact contracts before calling '+source+' tools',async()=>{
 const sdk=await import('../../../../.grid-agent/runtime/pi/source/packages/coding-agent/dist/index.js');
 const ai=await import('../../../../.grid-agent/runtime/pi/source/packages/ai/dist/index.js');
 const dir=await mkdtemp(join(mode==='parent'?tmpdir():process.cwd()+'/.grid-agent/runtime','progressive-sdk-'));
 const previousAgentDir=process.env.PI_CODING_AGENT_DIR;
 process.env.PI_CODING_AGENT_DIR=dir;
 const menus=[],requests=[],errors=[];let session;
 const gateway=source!=='domain';
 const toolName=gateway?'data_gateway_selected':'pack_selected';
 const metadata={name:'selected',description:'Selected action',
  _meta:{'data-gateway/capability':{summary_version:'capability-summary/1',declaration_basis:'provider_declared',
   semantics:{prerequisites:['Use a current issued reference.'],execution_choice:'Use only for the selected scope.'}}},
  progressive:{tool_key:'key',tool_contract_revision:'rev'}};
 const inputSchema={type:'object',properties:{value:{type:'integer'}},required:['value'],additionalProperties:false};
 const server=createServer(async(req,res)=>{
  let raw='';for await(const chunk of req)raw+=chunk;
  const body=JSON.parse(raw);requests.push(body);res.setHeader('Content-Type','application/json');
  res.end(JSON.stringify(body.operation==='resolve_contracts'?{catalog_revision:'pub',executed:false,
   tools:{data_gateway_selected:{...metadata,inputSchema,usage:{rules:'EXACT_USAGE_SENTINEL'}}},tool_hashes:{data_gateway_selected:'rev'}}:
   {tool:body.name,call_id:body.call_id,result_json:JSON.stringify({structuredContent:{status:'ok',data:{value:4}}}),observation:{kind:'external_gateway_observation',
    task_id:'task',tool_call_id:body.call_id,tool:body.name,catalog_revision:'pub',tool_schema_sha256:'rev'}}));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const publication=gateway?metadata:{name:'selected',description:'Selected domain action',inputSchema};
 const config={model:'fixture',settings:{compaction:{enabled:false}},extensions:[],allowedSkills:[],contextFiles:[],toolResultCwd:dir,deadlineAt:Date.now()+10000,applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load',toolName]},
  [gateway?'dataGateway':'domainTools']:{onDemandTools:true,url:'http://127.0.0.1:'+server.address().port,grant:'fixture',taskId:'task',
   catalog:{revision:'pub',tools:{[toolName]:publication},entry_tools:[],tool_hashes:{[toolName]:'rev'}}}};
 if(source==='mission-gateway'){
  // This is the final host projection: the selected business tool plus
  // bounded discovery helpers. Other published business tools stay denied.
  config.dataGateway.catalog.tools.data_gateway_denied={name:'denied',description:'MissionDeniedSentinel',inputSchema};
  config.dataGateway.catalog.tool_hashes.data_gateway_denied='denied-revision';
 }
 const discovery=host.createApplicationToolDiscovery(config);
 if(source==='mission-gateway'){
  await assert.rejects(discovery.tools[1].execute('denied-load',{names:['data_gateway_denied']}),/No tools were activated/);
  const search=JSON.parse((await discovery.tools[0].execute('denied-search',{query:'MissionDeniedSentinel'})).content[0].text);
  assert.equal(search.total,0);
 }
 const model={id:'fixture',name:'Fixture',provider:'capstone-general',api:'openai-completions',baseUrl:'http://127.0.0.1:1',
  reasoning:false,input:['text'],contextWindow:32000,maxTokens:1024,cost:{input:0,output:0,cacheRead:0,cacheWrite:0}};
 let turn=0;
 const runtime={getModel:()=>model,hasConfiguredAuth:()=>true,getAuth:async()=>({auth:{apiKey:'offline'}}),isUsingOAuth:()=>false,
  streamSimple(_model,context){
   menus.push(context.tools.map(t=>({name:t.name,parameters:t.parameters,description:t.description})));
   assert(!context.tools.some(tool=>tool.name==='data_gateway_denied'));
   if(turn===1&&gateway)assert.ok(JSON.stringify(context.messages).includes('EXACT_USAGE_SENTINEL'));
   const call=[{name:'agent_tool_load',arguments:{names:['selected']}},{name:toolName,arguments:{value:4}}][turn++];
   const message={role:'assistant',content:call?[{type:'toolCall',id:'call-'+turn,...call}]:[{type:'text',text:'Done'}],
    api:model.api,provider:model.provider,model:model.id,timestamp:Date.now(),stopReason:call?'toolUse':'stop',
    usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,cost:{total:0}}};
   const stream=ai.createAssistantMessageEventStream();stream.push({type:'done',reason:message.stopReason,message});stream.end();return stream;
  }};
 try{
  if(mode==='managed-child'){
   ({session}=await host.createManagedChildSession(config,sdk,runtime,{cwd:dir,toolNames:[toolName]}));
  }else{
  const settingsManager=sdk.SettingsManager.inMemory({compaction:{enabled:false}});
  const loader=new sdk.DefaultResourceLoader({cwd:dir,agentDir:dir,settingsManager,noExtensions:true,noSkills:true,
   noPromptTemplates:true,noThemes:true,noContextFiles:true,agentsFilesOverride:()=>({agentsFiles:[]}),extensionFactories:[pi=>discovery.configure(pi)]});
  await loader.reload();
  ({session}=await sdk.createAgentSession({cwd:dir,agentDir:dir,modelRuntime:runtime,model,resourceLoader:loader,
   settingsManager,sessionManager:sdk.SessionManager.inMemory(),...host.applicationToolOptions(config,[],undefined,discovery)}));
  await session.bindExtensions({onError:error=>errors.push(error)});
  session.setActiveToolsByName(discovery.initialToolNames(config.applicationPolicy.allowed_tools));discovery.installSession(session);
  }
  await session.prompt('Use selected action');
  assert.deepEqual(errors,[]);assert.deepEqual(menus[0].map(t=>t.name),['agent_tool_search','agent_tool_load']);
  assert.deepEqual(menus[1].find(t=>t.name===toolName)?.parameters,inputSchema);
  if(gateway){
   assert.ok(menus[1].find(t=>t.name===toolName)?.description.includes('Use a current issued reference.'));
   assert.equal(requests.length,2);assert.equal(requests[0].operation,'resolve_contracts');
  }else assert.equal(requests.length,1);
  assert.equal(requests.at(-1).name,toolName);assert.deepEqual(requests.at(-1).arguments,{value:4});
  assert(requests.every(request=>request.name!=='data_gateway_denied'&&!request.names?.includes('data_gateway_denied')));
 }finally{session?.dispose();if(previousAgentDir===undefined)delete process.env.PI_CODING_AGENT_DIR;else process.env.PI_CODING_AGENT_DIR=previousAgentDir;
  await new Promise(resolve=>server.close(resolve));await rm(dir,{recursive:true,force:true});}
});

test('capability search uses bounded published metadata and isolates grants and snapshots',async()=>{
  const publications={alpha:{name:'opaque_alpha',description:'Operation',
    _meta:{usage:{purpose:'period comparison',constraints:'x'.repeat(300)}}},
    private:{name:'opaque_private',description:'Operation',_meta:{usage:'period comparison'}}};
  const build=(source,admittedNames)=>createToolDiscovery({publications:source,
    tools:Object.keys(source).map(name=>({name})),admittedNames,maxSummaryChars:80});
  const c=build(publications,['alpha']);
  const search=async controller=>JSON.parse((await controller.tools[0].execute('capabilities',{query:'period comparison'})).content[0].text);
  publications.alpha._meta.usage.purpose='changed after snapshot';
  const result=await search(c);
  assert.deepEqual(result.tools.map(t=>t.name),['alpha']);
  assert.ok(result.tools[0].published_metadata_preview.includes('period comparison'));
  assert.ok(result.tools[0].published_metadata_preview.length<=80);
  assert.equal(result.tools[0].published_metadata_truncated,true);
  assert.equal((await search(build({beta:{name:'opaque_beta',description:'unrelated'}},['beta']))).total,0);
});

test('published scope exclusions are visible without becoming search matches',async()=>{
  const publication={name:'opaque',description:'Asset observations',_meta:{'data-gateway/capability':{
    summary_version:'capability-summary/1',declaration_basis:'provider_declared',
    semantics:{purpose:'Asset observations',out_of_scope:['publicforecast is outside the source scope']},
  }}};
  const controller=createToolDiscovery({publications:{opaque:publication},tools:[{name:'opaque'}],
    admittedNames:['opaque']});
  const search=async query=>JSON.parse((await controller.tools[0].execute('find',{query})).content[0].text);
  assert.equal((await search('publicforecast')).total,0);
  const admitted=await search('observations');
  assert.deepEqual(admitted.tools[0].published_selection.fields.out_of_scope,
    ['publicforecast is outside the source scope']);
});

test('search returns bounded best partial matches and current activation without changing grants',async()=>{
  const publications={entry:{name:'published_entry',description:'Discover service catalog',inputSchema:{type:'object'}},
    check:{name:'published_check',description:'Check service contract time',inputSchema:{type:'object'}},
    hidden:{name:'private_check',description:'Discover service contract check',inputSchema:{type:'object'}}};
  let calls=0;
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name,execute:async()=>{calls++;}})),
    admittedNames:['entry','check'],initialNames:['entry'],pageSize:1});
  const hooks=new Map();c.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>[],setActiveTools:()=>{}});
  const search=async query=>JSON.parse((await c.tools[0].execute('find',{query})).content[0].text);
  const partial=await search('service discover contract check');
  assert.equal(partial.match_mode,'identity_terms');
  assert.deepEqual(partial.tools.map(t=>t.name),['check']);
  assert.deepEqual(partial.tools[0].matched_terms,['service','contract','check']);
  assert.equal(partial.tools[0].active,false);
  assert.deepEqual(partial.active_entry_tools,['entry']);
  assert.equal((await search('published_entry')).tools[0].active,true);
  assert.equal((await search('published_entry')).match_mode,'exact_name');
  assert.equal((await search('unrelated')).total,0);
  await c.tools[1].execute('load',{names:['check']});
  assert.equal((await search('published_check')).tools[0].active,false);
  hooks.get('turn_end')();
  assert.equal((await search('published_check')).tools[0].active,true);
  assert.equal(calls,0);
});

test('partial matching preserves toolset filters and bounded pagination',async()=>{
  const publications=Object.fromEntries(['a','b','c'].map((name,i)=>[name,{name:'published_'+name,
    description:'check contract',_meta:{'data-gateway/toolset':i<2?'one':'two'},inputSchema:{type:'object'}}]));
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
    admittedNames:Object.keys(publications),pageSize:1});
  const search=async offset=>JSON.parse((await c.tools[0].execute('find',{query:'check contract missing',toolset:'one',offset})).content[0].text);
  const first=await search(0),second=await search(1);
  assert.equal(first.match_mode,'partial_terms');assert.equal(first.total,2);
  assert.deepEqual(first.tools.map(t=>t.name),['a']);assert.equal(first.next_offset,1);
  assert.deepEqual(second.tools.map(t=>t.name),['b']);assert.equal(second.next_offset,null);
});

test('large granted catalogs support default256 and configured1024 without a hidden24k limit',async()=>{
  for(const count of [256,1024]){
    const publications=Object.fromEntries(Array.from({length:count},(_,i)=>[`registered_${i}`,{
      name:`original_${i}`,description:'x'.repeat(100),inputSchema:{type:'object'},
      outputSchema:{type:'object',description:'y'.repeat(300)}}]));
    const tools=Object.keys(publications).map(name=>({name,execute:async()=>({content:[]})}));
    const cwd=await mkdtemp(join(tmpdir(),'large-discovery-'));
    try{
      const c=createToolDiscovery({tools,publications,admittedNames:Object.keys(publications),cwd,
        ...(count===1024?{maxActiveTools:1024}:{}),initialNames:['registered_0','registered_1']});
      const result=await c.tools[1].execute('large',{names:Object.keys(publications)});
      assert.notEqual(result.isError,true);
      assert.equal(c.tools[1].parameters.properties.names.maxItems,count);
    }finally{await rm(cwd,{recursive:true,force:true});}
  }
});

test('load count errors and discovery explain actual count, retained entries and remaining capacity',async()=>{
  const {controller:c}=fixture({initialNames:['source_0','source_1'],maxActiveTools:3});
  const search=JSON.parse((await c.tools[0].execute('capacity',{query:''})).content[0].text);
  assert.deepEqual(search.capacity,{max_tools:3,entry_tools:2,selectable_tools:1});
  await assert.rejects(c.tools[1].execute('overflow',{names:['source_2','source_3']}),/actual=4.*limit=3.*entry_tools=2.*selectable_tools=1/);
});

test('SDK discovery uses the application capacity snapshot instead of module defaults',()=>{
  const tools=Object.fromEntries(Array.from({length:4},(_,i)=>[`registered_${i}`,{
    name:`source_${i}`,description:'A source',inputSchema:{type:'object'}}]));
  const config={dataGateway:{onDemandTools:true,catalog:{tools,entry_tools:['registered_0']}},
    applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load',...Object.keys(tools)]},
    runtimeLimits:{tool_active_count:1024,tool_schema_chars:1000000,tool_search_page_items:10,tool_summary_chars:500}};
  assert.equal(host.createApplicationToolDiscovery(config).tools[1].parameters.properties.names.maxItems,1024);
});

test('thin discovery paginates candidate previews and still finds exact admitted names',async()=>{
  const tools=Object.fromEntries(Array.from({length:8},(_,i)=>[`registered_${i}`,{
    name:`source_${i}`,description:'A common catalog source',inputSchema:{type:'object'}}]));
  const config={thinInitialContext:true,dataGateway:{onDemandTools:true,catalog:{tools}},
    applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load',...Object.keys(tools)]}};
  const [search]=host.createApplicationToolDiscovery(config).tools;
  const find=async(query,offset)=>JSON.parse((await search.execute('search',{query,offset})).content[0].text);
  const first=await find('common',0);
  const next=await find('common',first.next_offset);
  assert.deepEqual(first.tools.map(tool=>tool.name),Object.keys(tools).slice(0,4));
  assert.deepEqual(next.tools.map(tool=>tool.name),Object.keys(tools).slice(4));
  assert.equal(next.next_offset,null);
  assert.deepEqual((await find('source_7',0)).tools.map(tool=>tool.name),['registered_7']);
});

test('rejected selection names are explicit and do not activate any tool',async()=>{
  const {controller:c,calls}=fixture();
  await assert.rejects(c.tools[1].execute('bad',{names:['source_0','missing','source_19']}),
    /not admitted.*missing.*source_19/);
  await assert.rejects(c.guardedTools.find(t=>t.name==='source_0').execute('still-inactive',{}),/not active/);
  assert.equal(calls(),0);
});

test('load resolves published names to admitted registration names without a prefix convention',async()=>{
  const publications={'transport_random':{name:'source_random',inputSchema:{type:'object'}},
    'other_transport':{name:'other_source',inputSchema:{type:'object'}}};
  const tools=Object.keys(publications).map(name=>({name,execute:async()=>({content:[]})}));
  const c=createToolDiscovery({tools,publications,admittedNames:['transport_random']});
  const hooks=new Map();let active=[];
  c.configure({on:(n,f)=>hooks.set(n,f),getActiveTools:()=>active,setActiveTools:n=>active=n});
  const args={names:['source_random','transport_random']};
  const result=JSON.parse((await c.tools[1].execute('load',args)).content[0].text);
  assert.deepEqual(result.tools.map(t=>t.name),['transport_random']);
  assert.deepEqual(args.names,['source_random','transport_random']);
  hooks.get('turn_end')();
  assert.ok(active.includes('transport_random'));
  await c.guardedTools[0].execute('run',{});
  await assert.rejects(c.tools[1].execute('denied',{names:['other_source']}),/not admitted/);
});

test('ambiguous published names reject the complete activation atomically',async()=>{
  for(const collision of [false,true]){
    const publications={one:{name:collision?'two':'shared',inputSchema:{type:'object'}},
      two:{name:collision?'original_two':'shared',inputSchema:{type:'object'}}};
    const tools=Object.keys(publications).map(name=>({name,execute:async()=>({content:[]})}));
    const c=createToolDiscovery({tools,publications,admittedNames:['one','two']});
    await assert.rejects(c.tools[1].execute('load',{names:['one',collision?'two':'shared']}),/ambiguous/i);
    await assert.rejects(c.guardedTools[0].execute('run',{}),/not active/);
  }
});

test('admitted initial tools are callable immediately and survive replacement',async()=>{
  const {controller:c,calls}=fixture({initialNames:['source_0','source_19','missing']});
  const hooks=new Map();let active=c.initialToolNames(['read']);
  c.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>active,setActiveTools:names=>{active=names;}});
  assert.deepEqual(active,['read','agent_tool_search','agent_tool_load','source_0']);
  await c.guardedTools.find(t=>t.name==='source_0').execute('startup',{});
  assert.equal(calls(),1);
  await c.tools[1].execute('replace',{names:['source_1']});hooks.get('turn_end')();
  assert.ok(active.includes('source_0'));assert.ok(active.includes('source_1'));
  await c.tools[1].execute('clear',{names:[]});hooks.get('turn_end')();
  assert.ok(active.includes('source_0'));assert.ok(!active.includes('source_1'));
  assert.match(hooks.get('before_agent_start')({}).systemPrompt,/already active/);
});

test('available entries do not impose a service-first workflow on the current instruction',()=>{
  const {controller:c}=fixture({initialNames:['source_0']});const hooks=new Map();
  c.configure({on:(name,fn)=>hooks.set(name,fn)});
  const prompt=hooks.get('before_agent_start')({systemPrompt:'CURRENT_INSTRUCTION_CONTEXT'}).systemPrompt;
  assert.ok(prompt.startsWith('CURRENT_INSTRUCTION_CONTEXT'));
  assert.match(prompt,/Choose tools and skills for the current instruction/);
  assert.match(prompt,/Availability does not require a call/);
  assert.match(prompt,/Only after selecting this service as relevant/);
  assert.match(prompt,/match the requested subject, data scope and source requirements/);
  assert.match(prompt,/shared term, place or metric does not establish coverage/);
  assert.match(prompt,/state the limitation without probing unrelated services/);
  assert.doesNotMatch(prompt,/Follow their registered initialization first/);
});

test('initial tool contracts share activation capacity with dynamic selections',async()=>{
  assert.throws(()=>fixture({initialNames:['source_0','source_1'],maxActiveTools:1}),/capacity/);
  assert.throws(()=>fixture({initialNames:['source_0'],maxActiveSchemaChars:100}),/capacity/);
  assert.throws(()=>fixture({initialNames:'source_0'}),/initial/i);
  const {controller:c}=fixture({initialNames:['source_0'],maxActiveTools:1});
  await assert.rejects(c.tools[1].execute('overflow',{names:['source_1']}),/capacity/);
  await c.tools[1].execute('same',{names:['source_0']});
  const {controller:bounded}=fixture({initialNames:['source_0'],maxActiveSchemaChars:1200});
  await assert.rejects(bounded.tools[1].execute('schema-overflow',{names:['source_1']}),/schema capacity/);
});

test('search pages contain only granted bounded published summaries',async()=>{
  const {controller:c}=fixture({pageSize:8,maxSummaryChars:240});
  const search=c.tools.find(t=>t.name==='agent_tool_search');
  const result=JSON.parse((await search.execute('search',{query:'source',offset:0})).content[0].text);
  assert.equal(result.tools.length,8);assert.equal(result.next_offset,8);
  assert.ok(result.tools.every(t=>t.description.length<=240));
  assert.ok(!JSON.stringify(result).includes('inputSchema'));
  const last=JSON.parse((await search.execute('last',{query:'',offset:16})).content[0].text);
  assert.equal(last.tools.length,3);assert.ok(!last.tools.some(t=>t.name==='source_19'));
});

test('arbitrary toolset labels have no client ordering or activation gate',async()=>{
 for(const group of ['readonly_sql','renamed_relation']){
  const publications={alpha:{description:'Data query',inputSchema:{type:'object'},_meta:{'data-gateway/toolset':group}},
   zeta:{description:'Data query',inputSchema:{type:'object'},_meta:{'data-gateway/toolset':'renamed_operation'}}};
  const tools=Object.entries(publications).map(([name,p])=>({name,parameters:p.inputSchema,execute:async()=>({content:[]})}));
  const c=createToolDiscovery({tools,publications,admittedNames:Object.keys(publications)});
  const result=JSON.parse((await c.tools[0].execute('all',{query:'Data'})).content[0].text);
  assert.deepEqual(result.tools.map(t=>t.name),['alpha','zeta']);
  assert.equal(result.tools[0].access,'published_operation');
  const filtered=JSON.parse((await c.tools[0].execute('group',{query:'',toolset:group})).content[0].text);
  assert.deepEqual(filtered.tools.map(t=>t.name),['alpha']);
  const accepted=await c.tools[1].execute('load',{names:['alpha']});
  assert.notEqual(accepted.isError,true);
  assert.equal(JSON.parse(accepted.content[0].text).activation,'next_turn');
  assert.deepEqual(c.admittedTools[0].parameters,publications.alpha.inputSchema);
 }
});

test('full guidance stays in task context while search and activation return compact receipts',async()=>{
 const publications={renamed_operation:{description:'Compute a business statistic',inputSchema:{type:'object'}},
  renamed_table_reader:{description:'Query a discovered table',inputSchema:{type:'object'}}};
 const tools=Object.entries(publications).map(([name,p])=>({name,parameters:p.inputSchema,execute:async()=>({content:[]})}));
 const c=createToolDiscovery({tools,publications,admittedNames:Object.keys(publications)});
 const hooks=new Map();c.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>[],setActiveTools:()=>{}});
 const search=JSON.parse((await c.tools[0].execute('find',{query:''})).content[0].text);
 const load=JSON.parse((await c.tools[1].execute('load',{names:['renamed_table_reader']})).content[0].text);
 assert.equal(load.selection_guidance,search.selection_guidance);
 assert.ok(load.selection_guidance.length<400);
 const prompt=hooks.get('before_agent_start')({systemPrompt:'Current instruction'}).systemPrompt;
 assert.match(prompt,/current admitted capability index/);
 assert.match(prompt,/discovery response only for information missing/);
 assert.match(prompt,/provider/);
 assert.match(prompt,/validate one bounded call/);
 assert.equal(load.activation,'next_turn');
 assert.deepEqual(c.admittedTools.map(tool=>tool.name).sort(),Object.keys(publications).sort());
});

test('activation is atomic and takes effect only at the next loop boundary',async()=>{
  const {controller:c,calls}=fixture();
  const hooks=new Map();let active=c.initialToolNames(['read','source_0','source_19']);
  c.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>active,setActiveTools:names=>{active=names;}});
  assert.deepEqual(active,['read','agent_tool_search','agent_tool_load']);
  const load=c.tools.find(t=>t.name==='agent_tool_load');
  const first=c.guardedTools.find(t=>t.name==='source_0');
  await load.execute('load',{names:['source_0']});
  await assert.rejects(first.execute('early',{}),/not active/);
  assert.equal(calls(),0);hooks.get('turn_end')();
  await first.execute('ready',{});assert.equal(calls(),1);
  await assert.rejects(load.execute('forged',{names:['source_1','source_19']}),/not admitted/);
  hooks.get('turn_end')();assert.ok(active.includes('source_0'));assert.ok(!active.includes('source_1'));
  await load.execute('replace',{names:['source_1']});hooks.get('turn_end')();
  await first.execute('old',{});
  assert.equal(calls(),2);assert.ok(active.includes('source_0'));assert.ok(active.includes('source_1'));
  hooks.get('session_shutdown')();
  await assert.rejects(load.execute('stopped',{names:['source_1']}),/closed/);
});

test('restoring a previously loaded tool never exceeds activation capacity',async()=>{
 for(const limits of [{maxActiveTools:1},{maxActiveSchemaChars:1200}]){
 const {controller:c,calls}=fixture(limits);const hooks=new Map();let active=[];
 c.configure({on:(n,f)=>hooks.set(n,f),getActiveTools:()=>active,setActiveTools:n=>active=n});
 await c.tools[1].execute('first',{names:['source_0']});hooks.get('turn_end')();
 await c.tools[1].execute('replace',{names:['source_1']});hooks.get('turn_end')();
 await assert.rejects(c.guardedTools.find(t=>t.name==='source_0').execute('blocked',{}),/capacity/);
 assert.equal(calls(),0);assert.deepEqual(active,['agent_tool_search','agent_tool_load','source_1']);
 }
});

test('inactive tool errors explain replacement menus without changing receipts or grants',async()=>{
  const {controller:c,calls}=fixture();const hooks=new Map();let active=c.initialToolNames(['read']);
  c.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>active,setActiveTools:names=>{active=names;}});
  await c.tools[1].execute('first',{names:['source_0']});hooks.get('turn_end')();
  await c.tools[1].execute('replace',{names:['source_1']});hooks.get('turn_end')();
  const message={role:'toolResult',toolName:'source_0',isError:true,content:[{type:'text',text:'Tool source_0 not found'}]};
  const outsider={...message,toolName:'source_19',content:[{type:'text',text:'Tool source_19 not found'}]};
  const before=JSON.stringify(message);
  const result=hooks.get('context')({messages:[message,outsider]});
  assert.equal(JSON.stringify(message),before);assert.equal(result.messages[1],outsider);
  const recovery=JSON.parse(result.messages[0].content[1].text);
  assert.equal(recovery.code,'tool_not_active');assert.deepEqual(recovery.active_tools,['source_1']);
  assert.equal(recovery.recovery.tool,'agent_tool_load');assert.deepEqual(recovery.recovery.arguments,{names:['source_0']});
  assert.equal(recovery.recovery.activation,'next_turn');assert.equal(calls(),0);
  assert.equal(hooks.get('context')({messages:result.messages}),undefined);
});

test('selected complete contracts must fit explicit count and schema budgets',async()=>{
  const {controller:c}=fixture({maxActiveTools:1,maxActiveSchemaChars:100});
  const load=c.tools.find(t=>t.name==='agent_tool_load');
  await assert.rejects(load.execute('many',{names:['source_0','source_1']}),/capacity/);
  await assert.rejects(load.execute('huge',{names:['source_0']}),/capacity/);
});
test('large output contracts remain available by file without expanding the model history',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'output-contract-'));
  try{
    const publication={description:'Source',inputSchema:{type:'object',properties:{}},
      outputSchema:{type:'object',description:'x'.repeat(12000),properties:{value:{type:'number'}}}};
    const tool={name:'source',parameters:publication.inputSchema,execute:async()=>({content:[]})};
    const c=createToolDiscovery({tools:[tool],publications:{source:publication},admittedNames:['source'],cwd:dir});
    const result=await c.tools[1].execute('load-large',{names:['source']});
    assert.ok(JSON.stringify(result.content).length<=6000);
    const projection=JSON.parse(result.content[0].text);
    const full=JSON.parse(await readFile(projection.full_result.path,'utf8'));
    assert.deepEqual(full.tools[0].outputSchema,publication.outputSchema);
    assert.equal(full.activation,'next_turn');
    assert.equal(host.rpcEvent({type:'tool_execution_end',toolName:'agent_tool_load',result}).result.content[0].text,JSON.stringify(full));
  }finally{await rm(dir,{recursive:true,force:true});}
});

test('sessions without any gateway grant do not acquire discovery tools',()=>{
  const config={dataGateway:{onDemandTools:true,catalog:{tools:{ungranted:{description:'No grant',inputSchema:{type:'object'}}}}},
    applicationPolicy:{allowed_tools:['read']}};
  assert.equal(host.createApplicationToolDiscovery(config),undefined);
  config.applicationPolicy.allowed_tools.push('ungranted');
  assert.throws(()=>host.createApplicationToolDiscovery(config),/authorize/);
});

test('accepted research handoff closes pending direct activation before the boundary',async()=>{
  const {controller:c}=fixture();const hooks=new Map();let active=['agent_tool_search','agent_tool_load'];
  const pi={on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>active,setActiveTools:names=>{active=names;}};
  c.configure(pi);
  host.configureAdaptiveToolHandoff(pi,{researchRuntime:{adaptiveAgentLoop:true,isolatedTaskExecution:true},
    applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load','source_0','agent_research_plan']}},c);
  await c.tools.find(t=>t.name==='agent_tool_load').execute('pending',{names:['source_0']});
  hooks.get('tool_result')({toolName:'agent_research_plan',details:{ok:true}});
  hooks.get('turn_end')();assert.deepEqual(active,['agent_research_plan']);
  await assert.rejects(c.tools[0].execute('closed',{query:''}),/closed/);
});

for(const mode of ['parent','managed-child'])test('actual pinned SDK '+mode+' invokes an admitted entry on its first turn and loads other exact contracts on demand',async()=>{
  assert.equal(typeof host.createApplicationToolDiscovery,'function');
  const sdk=await import('../../../../.grid-agent/runtime/pi/source/packages/coding-agent/dist/index.js');
  const ai=await import('../../../../.grid-agent/runtime/pi/source/packages/ai/dist/index.js');
  const dir=await mkdtemp(join(mode==='parent'?tmpdir():new URL('../../../../.grid-agent/runtime/',import.meta.url).pathname,'tool-discovery-sdk-'));
  const previousAgentDir=process.env.PI_CODING_AGENT_DIR;
  process.env.PI_CODING_AGENT_DIR=dir;
  const calls=[],menus=[],errors=[],observations=[],recoveries=[],capturedMenus=[];
  const resultBody=JSON.stringify({structuredContent:{status:'partial',data:{unit:'MW',
    points:Array.from({length:5000},(_,i)=>({time:i,value:i+.5}))}}});
  const server=createServer(async(req,res)=>{
    let body='';for await(const chunk of req)body+=chunk;
    const call=JSON.parse(body);calls.push(call);
    res.setHeader('Content-Type','application/json');
    res.end(JSON.stringify({result_json:resultBody,observation:{kind:'external_gateway_observation',
      task_id:'task-sdk',tool_call_id:call.call_id,tool:call.name,catalog_revision:'revision',tool_schema_sha256:'hash-0'}}));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const publications=Object.fromEntries(Array.from({length:30},(_,i)=>['data_gateway_source_'+i,{
    name:'source_'+i,description:'Published searchable source '+i,
    inputSchema:{type:'object',properties:{query:{type:'string'}},required:['query'],additionalProperties:false},
    outputSchema:{type:'object',properties:{status:{type:'string'}}}}]));
  const config={model:'fixture',toolResultCwd:dir,settings:{compaction:{enabled:false}},extensions:[],allowedSkills:[],contextFiles:[],
    deadlineAt:Date.now()+10000,applicationPolicy:{allowed_tools:[...['agent_tool_search','agent_tool_load'],
    ...Object.keys(publications).slice(0,29)]},dataGateway:{onDemandTools:true,
    url:'http://127.0.0.1:'+server.address().port,grant:'task-only-fixture',taskId:'task-sdk',
    catalog:{revision:'revision',tools:publications,entry_tools:['data_gateway_source_28','data_gateway_source_29'],tool_hashes:Object.fromEntries(Object.keys(publications).map((name,i)=>[name,'hash-'+i]))}}};
  const discovery=host.createApplicationToolDiscovery(config);
  const model={id:'fixture',name:'Fixture',provider:'capstone-general',api:'openai-completions',baseUrl:'http://127.0.0.1:1',
    reasoning:false,input:['text'],contextWindow:32000,maxTokens:1024,cost:{input:0,output:0,cacheRead:0,cacheWrite:0}};
  let index=0;
  const runtime={getModel:()=>model,hasConfiguredAuth:()=>true,getAuth:async()=>({auth:{apiKey:'offline-fixture'}}),isUsingOAuth:()=>false,
    streamSimple(_model,context){
      menus.push(context.tools.map(t=>({name:t.name,parameters:t.parameters})));
      recoveries.push(...context.messages.filter(message=>message.role==='toolResult'&&
        message.content?.some(part=>part.type==='text'&&part.text.includes('"code":"tool_not_active"'))));
      const batches=[
        [{name:'data_gateway_source_28',arguments:{query:'startup'}}],
        [{name:'agent_tool_load',arguments:{names:['source_0']}},
          {name:'data_gateway_source_0',arguments:{query:'too early'}}],
        [{name:'data_gateway_source_0',arguments:{query:'current'}}],
        [{name:'agent_tool_load',arguments:{names:['source_29']}}],
        [{name:'agent_tool_load',arguments:{names:[]}}],
        [{name:'data_gateway_source_0',arguments:{}}],
        [{name:'data_gateway_source_0',arguments:{query:'old menu'}}]];
      const batch=batches[index++];
      const message={role:'assistant',content:batch?batch.map((call,i)=>({type:'toolCall',id:'call-'+index+'-'+i,...call})):
        [{type:'text',text:'Observed partial result.'}],api:model.api,provider:model.provider,model:model.id,timestamp:Date.now(),
        stopReason:batch?'toolUse':'stop',usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,cost:{total:0}}};
      const stream=ai.createAssistantMessageEventStream();stream.push({type:'done',reason:message.stopReason,message});stream.end();return stream;
    }};
  let session,owned;
  try{
    if(mode==='managed-child') {
      owned=await host.createManagedChildSession(config,sdk,runtime,{cwd:dir,toolNames:['data_gateway_source_0','data_gateway_source_28']});
      session=owned.session;
    }else{
    const settingsManager=sdk.SettingsManager.inMemory({compaction:{enabled:false}});
    const loader=new sdk.DefaultResourceLoader({cwd:dir,agentDir:dir,settingsManager,noExtensions:true,noSkills:true,
      noPromptTemplates:true,noThemes:true,noContextFiles:true,agentsFilesOverride:()=>({agentsFiles:[]}),
      extensionFactories:[pi=>{discovery.configure(pi);pi.on('before_model_request',e=>capturedMenus.push(e.context.tools.map(t=>t.name)));}]});await loader.reload();
    ({session}=await sdk.createAgentSession({cwd:dir,agentDir:dir,modelRuntime:runtime,model,resourceLoader:loader,
      settingsManager,sessionManager:sdk.SessionManager.inMemory(),...host.applicationToolOptions(config,[],undefined,discovery)}));
    await session.bindExtensions({onError:error=>errors.push(error)});
    session.setActiveToolsByName(discovery.initialToolNames(config.applicationPolicy.allowed_tools));
    discovery.installSession(session);
    }
    session.subscribe(event=>{if(event.type==='tool_execution_end'&&event.toolName==='data_gateway_source_0'&&!event.isError)
      observations.push(host.rpcEvent(event));});
    await session.prompt('Read a published source.');
    assert.deepEqual(errors,[]);assert.equal(calls.length,3);assert.equal(calls[0].arguments.query,'startup');assert.equal(calls[1].arguments.query,'current');assert.equal(calls[2].arguments.query,'old menu');
    assert.ok(recoveries.length>0,'The real SDK model context must explain an inactive published tool');
    assert.deepEqual(menus[0].map(t=>t.name),['agent_tool_search','agent_tool_load','data_gateway_source_28']);
    assert.deepEqual(menus[1],menus[0]);
    assert.deepEqual(menus[2].find(t=>t.name==='data_gateway_source_0').parameters,publications.data_gateway_source_0.inputSchema);
    assert.ok(menus.every(menu=>menu.length<=4));
    assert.ok(menus.every(menu=>menu.some(t=>t.name==='data_gateway_source_28')));
    assert.ok(menus.every(menu=>!menu.some(t=>t.name==='data_gateway_source_29')));
    if(mode==='parent')assert.deepEqual(capturedMenus,menus.map(menu=>menu.map(t=>t.name)),
      'Canonical model-request capture must see the same bounded menu sent to the provider');
    const results=session.messages.filter(m=>m.role==='toolResult');
    assert.ok(results.some(m=>m.toolName==='agent_tool_load'&&m.isError));
    assert.ok(results.some(m=>m.toolName==='data_gateway_source_0'&&m.isError));
    assert.equal(results.filter(m=>m.toolName==='data_gateway_source_0'&&!m.isError).length,2);
    assert.ok(results.every(m=>!m.content?.some(p=>p.type==='text'&&/^Tool .* not found$/.test(p.text))));
    const result=results.find(m=>m.toolName==='data_gateway_source_0'&&!m.isError);
    assert.ok(JSON.stringify(result.content).length<=6000,'The actual model history must not contain all data rows');
    const reference=JSON.parse(result.content[0].text).full_result;
    assert.ok(reference.path.startsWith(await realpath(dir)),'Use the selected private child/parent directory');
    assert.equal(await readFile(reference.path,'utf8'),resultBody);
    assert.equal(observations[0].result.content[0].text,resultBody,'The real SDK event restores exact gateway bytes for host verification');
  }finally{if(owned)await owned.close();else session?.dispose();await new Promise(resolve=>server.close(resolve));await rm(dir,{recursive:true,force:true});
    if(previousAgentDir===undefined)delete process.env.PI_CODING_AGENT_DIR;else process.env.PI_CODING_AGENT_DIR=previousAgentDir;}
});

test('repeated searches advise reuse without blocking changed exploration or pagination',async()=>{
 const {controller:c}=fixture();const search=c.tools.find(t=>t.name==='agent_tool_search');
 const run=async(query,offset=0)=>JSON.parse((await search.execute('search',{query,offset})).content[0].text);
 const first=await run('source');assert.equal(first.discovery_feedback,undefined);
 const repeated=await run('source');assert.deepEqual(repeated.tools,first.tools);assert.equal(repeated.discovery_feedback.repeated_query,true);
 assert.equal((await run('source',8)).discovery_feedback,undefined);
 assert.equal((await run('missing')).discovery_feedback,undefined);
 assert.equal((await run('missing')).discovery_feedback.publication_changed,false);
});

test('thin additive loads retain the active order and acknowledge already loaded tools',async()=>{
 const {controller:c}=fixture({appendLoads:true});
 const hooks=new Map();let active=[];let changes=0;
 c.configure({on:(n,f)=>hooks.set(n,f),getActiveTools:()=>active,setActiveTools:n=>{active=n;changes++;}});
 const load=c.tools[1];
 await load.execute('first',{names:['source_1']});hooks.get('turn_end')();
 await load.execute('second',{names:['source_0']});hooks.get('turn_end')();
 assert.deepEqual(active.slice(-2),['source_1','source_0']);
 const repeated=JSON.parse((await load.execute('repeat',{names:['source_0']})).content[0].text);
 assert.equal(repeated.activation,'already_active');
 hooks.get('turn_end')();
 assert.equal(changes,2);
 const reordered=JSON.parse((await load.execute('reorder',{names:['source_0','source_1'],replace:true})).content[0].text);
 assert.equal(reordered.activation,'already_active');
 hooks.get('turn_end')();
 assert.deepEqual(active.slice(-2),['source_1','source_0']);
 assert.equal(changes,2);
 await load.execute('replace',{names:['source_0'],replace:true});hooks.get('turn_end')();
 assert.ok(!active.includes('source_1'));
});

test('unavailable historical gateway actions expose a failed continuation without removing independent tools',async()=>{
 const config={thinInitialContext:true,selectedGatewayObservations:[],
  applicationPolicy:{allowed_tools:['agent_gateway_follow','registered_read']},
  dataGateway:{catalog:{tools:{registered_read:{name:'published_read',inputSchema:{type:'object'}}}}}};
 const {customTools}=host.applicationToolOptions(config,[]);
 const follow=customTools.find(tool=>tool.name==='agent_gateway_follow');
 assert.ok(follow);
 const result=await follow.execute('continue',{historical_call_id:'prior-call',pointer:'/data/next'});
 assert.equal(result.isError,true);
 assert.deepEqual(JSON.parse(result.content[0].text),{
  code:'historical_gateway_action_unavailable',executed:false,
  message:'The retained action is unavailable in the current gateway scope. Stop this continuation.',
 });
 assert.ok(customTools.some(tool=>tool.name==='registered_read'));
});

test('CJK compound and unspaced queries match sibling tools by sub-concepts without dropping verified view readers',async()=>{
  const publications={
    data_gateway_prepare_slice_view:{name:'prepare_slice_view',description:'探索并准备切片视图草案',_meta:{'data-gateway/toolset':'slice_views'}},
    data_gateway_run_slice_view:{name:'run_slice_view',description:'运行已保存的切片视图',_meta:{'data-gateway/toolset':'slice_views'}},
    data_gateway_list_slice_views:{name:'list_slice_views',description:'查已有业务清单或对象指标时序视图',_meta:{'data-gateway/toolset':'slice_views'}},
    data_gateway_describe_slice_view:{name:'describe_slice_view',description:'读取已保存视图的参数契约',_meta:{'data-gateway/toolset':'slice_views'}},
    data_gateway_find_objects:{name:'find_business_objects',description:'检索变电站、电网对象及行政省份归属',_meta:{'data-gateway/toolset':'directory'}},
  };
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
    admittedNames:Object.keys(publications),pageSize:4,appendLoads:true});
  const search=async args=>JSON.parse((await c.tools[0].execute('find',args)).content[0].text);

  const mixed=await search({query:'切片视图 slice'});
  assert.equal(mixed.match_mode,'all_terms');
  assert.equal(mixed.total,4);
  assert.ok(mixed.tools.some(t=>t.name==='data_gateway_list_slice_views'));
  assert.ok(mixed.tools.some(t=>t.name==='data_gateway_describe_slice_view'));

  const unspaced=await search({query:'变电站所属省份'});
  assert.equal(unspaced.tools[0].name,'data_gateway_find_objects');
  assert.ok(unspaced.tools[0].matched_terms.includes('变电'));
  assert.ok(unspaced.tools[0].matched_terms.includes('省份'));
});

test('cross-toolset search diversifies page one without dropping or duplicating entries across pages',async()=>{
  const publications={
    data_gateway_weather_1:{name:'find_weather_stations',description:'查询气象站点，不要用ID前缀当省份',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_weather_2:{name:'get_station_observations',description:'查询气象站点观测，不要用ID前缀当省份',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_weather_3:{name:'get_station_forecast',description:'查询气象站点预报与省份提示',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_weather_4:{name:'get_station_climatology',description:'查询气象站点气候与省份提示',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_find_objects:{name:'find_business_objects',description:'按业务类别检索站点与省份对象',_meta:{'data-gateway/toolset':'directory'}},
    data_gateway_list_views:{name:'list_slice_views',description:'查询已验证视图与省份归属清单',_meta:{'data-gateway/toolset':'views'}},
  };
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
    admittedNames:Object.keys(publications),pageSize:4,appendLoads:true});
  const search=async args=>JSON.parse((await c.tools[0].execute('find',args)).content[0].text);

  const page1=await search({query:'station province 站点 省份 查询',offset:0});
  const page2=await search({query:'station province 站点 省份 查询',offset:4});
  assert.equal(page1.total,6);
  assert.equal(page1.tools.length,4);
  assert.equal(page1.tools.filter(t=>t.toolset==='weather').length,2);
  assert.ok(page1.tools.some(t=>t.toolset==='directory'));
  assert.ok(page1.tools.some(t=>t.toolset==='views'));
  const combined=[...page1.tools,...page2.tools].map(t=>t.name);
  assert.equal(combined.length,6);
  assert.equal(new Set(combined).size,6);
});

test('multi-concept thin search keeps full matches first and fills remaining page slots with top partial matches',async()=>{
  const publications={
    data_gateway_validate_slice_view:{name:'validate_slice_view',description:'验证变电站行政省份与调度省网归属切片',_meta:{'data-gateway/toolset':null}},
    data_gateway_find_objects:{name:'find_business_objects',description:'检索变电站与省份对象',_meta:{'data-gateway/toolset':'objects'}},
    data_gateway_list_slice_views:{name:'list_slice_views',description:'检索已验证切片视图（slice views）',_meta:{'data-gateway/toolset':null}},
    data_gateway_describe_slice_view:{name:'describe_slice_view',description:'读取已验证切片视图的参数契约',_meta:{'data-gateway/toolset':null}},
  };
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
    admittedNames:Object.keys(publications),pageSize:4,appendLoads:true});
  const search=async args=>JSON.parse((await c.tools[0].execute('find',args)).content[0].text);

  const page1=await search({query:'变电站 切片视图 省份'});
  assert.equal(page1.tools[0].name,'data_gateway_validate_slice_view');
  assert.equal(page1.tools.length,4);
  assert.ok(page1.tools.some(t=>t.name==='data_gateway_find_objects'));
  assert.ok(page1.tools.some(t=>t.name==='data_gateway_list_slice_views'));
});

test('BM25F IDF weighting ranks focused domain tools above verbose generic disclaimers and surfaces companion_tools',async()=>{
  const publications={
    data_gateway_execute_readonly_sql:{name:'execute_readonly_sql',description:'仅当已发布工具没有对应业务操作时才执行只读SQL。对象、区域、指标曲线、统计、气象观测和目录检索应使用各自工具，不在这里重写查询。请先核对索引顺序和扫描预算，避免全表扫描与临时树，禁止写入与外部文件，返回结果截断说明。',_meta:{'data-gateway/toolset':'readonly_sql'}},
    data_gateway_query_grid_weather:{name:'query_grid_weather',description:'读取电网关联的气温、湿度、风向和风速观测。',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_find_weather_stations:{name:'find_weather_stations',description:'按准确站名或电网区域分页发现气象站。',_meta:{'data-gateway/toolset':'weather'}},
    data_gateway_list_slice_views:{name:'list_slice_views',description:'检索已验证切片视图清单。',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_describe_slice_view:{name:'describe_slice_view',description:'读取已验证切片视图契约。',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_run_slice_view:{name:'run_slice_view',description:'执行已保存切片视图。',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_save_slice_view:{name:'save_slice_view',description:'保存切片视图。',annotations:{readOnlyHint:false},_meta:{'data-gateway/toolset':null}},
    data_gateway_find_business_objects:{name:'find_business_objects',description:'检索变电站与电网对象。',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':'objects'}},
    data_gateway_get_business_object:{name:'get_business_object',description:'读取单个业务对象详情。',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':'objects'}},
    data_gateway_unadmitted_slice_view:{name:'drop_slice_view',description:'未授权操作。',_meta:{'data-gateway/toolset':null}},
  };
  const admitted=Object.keys(publications).filter(k=>k!=='data_gateway_unadmitted_slice_view');
  const c=createToolDiscovery({publications,tools:Object.keys(publications).map(name=>({name})),
    admittedNames:admitted,pageSize:4,appendLoads:true});
  const search=async args=>JSON.parse((await c.tools[0].execute('find',args)).content[0].text);

  const weather=await search({query:'查询张北附近气象站昨天的风速观测'});
  assert.ok(['data_gateway_query_grid_weather','data_gateway_find_weather_stations'].includes(weather.tools[0].name));
  assert.notEqual(weather.tools[0].name,'data_gateway_execute_readonly_sql');

  const stemmed=await search({query:'weather station'});
  assert.equal(stemmed.tools[0].name,'data_gateway_find_weather_stations');

  const slice=await search({query:'slice views'});
  const listed=slice.tools.find(t=>t.name==='data_gateway_list_slice_views');
  assert.ok(listed);
  assert.ok(listed.companion_tools.includes('data_gateway_describe_slice_view'));
  assert.ok(listed.companion_tools.includes('data_gateway_run_slice_view'));
  assert.ok(!listed.companion_tools.includes('data_gateway_unadmitted_slice_view'));

  const obj=await search({query:'变电站'});
  assert.equal(obj.tools[0].name,'data_gateway_find_business_objects');
  assert.deepEqual(obj.tools[0].companion_tools,['data_gateway_get_business_object']);
});

test('verifiedViewSummary coverage and unpenalized dynamic search_aliases rank saved-view and alias tools first across progressive and standard catalogs',async()=>{
  const manyDynamicAliases=[
    '查找切片视图','已验证视图','变电站行政省份与调度省网归属','属于哪个省','归哪个省网',
    ...Array.from({length:25},(_,i)=>`动态业务切片视图能力_${i}_统计分析`),
  ];
  const publications={
    data_gateway_list_slice_views:{
      name:'list_slice_views',
      description:'检索已验证切片视图清单。',
      annotations:{readOnlyHint:true},
      _meta:{
        'data-gateway/toolset':null,
        'data-gateway/capability':{
          summary_version:'capability-summary/1',
          declaration_basis:'provider_declared',
          semantics:{
            search_aliases:manyDynamicAliases,
            companion_tools:['describe_slice_view','run_slice_view'],
          },
        },
      },
    },
    data_gateway_describe_slice_view:{name:'describe_slice_view',description:'查看切片视图契约',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_run_slice_view:{name:'run_slice_view',description:'运行已验证切片视图',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_find_business_objects:{
      name:'find_business_objects',
      description:'按关键字检索变电站、电网、区域等业务对象。',
      annotations:{readOnlyHint:true},
      _meta:{'data-gateway/toolset':'objects'},
    },
    data_gateway_find_weather_stations:{
      name:'find_weather_stations',
      description:'分页发现气象站点。',
      annotations:{readOnlyHint:true},
      _meta:{
        'data-gateway/toolset':'weather',
        'data-gateway/capability':{
          summary_version:'capability-summary/1',
          declaration_basis:'provider_declared',
          semantics:{
            search_aliases:['气象站','附近气象站','weather station'],
            companion_tools:['query_grid_weather'],
          },
        },
      },
    },
    data_gateway_query_grid_weather:{name:'query_grid_weather',description:'查询网格气象观测',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':'weather'}},
  };
  const verifiedViewSummary={
    version:'verified-view-summary/1',
    total_verified:4,
    coverage_by_entity:[
      {entity_type:'substation',count:1,capabilities:['行政省份与调度省网归属']},
      {entity_type:'region',count:1},
    ],
  };
  const c=createToolDiscovery({
    publications,
    tools:Object.keys(publications).map(name=>({name})),
    admittedNames:Object.keys(publications),
    verifiedViewSummary,
    pageSize:4,
    appendLoads:true,
  });
  const search=async args=>JSON.parse((await c.tools[0].execute('find',args)).content[0].text);

  // 1. Natural Chinese province/grid query ranks list_slice_views #1 despite 30 dynamic aliases (b: 0.0 on intent)
  const jurisdiction=await search({query:'千松坝站归哪个省网'});
  assert.equal(jurisdiction.tools[0].name,'data_gateway_list_slice_views');
  assert.deepEqual(jurisdiction.tools[0].companion_tools,['data_gateway_describe_slice_view','data_gateway_run_slice_view']);

  // 2. Entity + capability coverage query from verifiedViewSummary hits list_slice_views #1
  const entityCoverage=await search({query:'substation 行政省份'});
  assert.equal(entityCoverage.tools[0].name,'data_gateway_list_slice_views');

  // 3. Dedicated tool search_aliases work identically on standard non-progressive _meta
  const weather=await search({query:'附近气象站有哪些'});
  assert.equal(weather.tools[0].name,'data_gateway_find_weather_stations');
  assert.deepEqual(weather.tools[0].companion_tools,['data_gateway_query_grid_weather']);
});

test('agent_tool_load with appendLoads auto-includes companions unless legacy mode omits include_companions, and viewSearchAliases indexes list_slice_views',async()=>{
  const publications={
    data_gateway_list_slice_views:{name:'list_slice_views',description:'检索切片视图列表',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_describe_slice_view:{name:'describe_slice_view',description:'读取切片视图契约',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_run_slice_view:{name:'run_slice_view',description:'执行已保存切片视图',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':null}},
    data_gateway_unrelated:{name:'unrelated_source',description:'通用无关工具',annotations:{readOnlyHint:true},_meta:{'data-gateway/toolset':'other'}},
  };
  const tools=Object.keys(publications).map(name=>({name}));
  const aliases=['变电站跨区断面专属视图别名'];

  const appendController=createToolDiscovery({
    publications,tools,admittedNames:Object.keys(publications),pageSize:4,appendLoads:true,viewSearchAliases:aliases,
  });
  const aliasSearch=JSON.parse((await appendController.tools[0].execute('find-alias',{query:'跨区断面专属视图别名'})).content[0].text);
  assert.equal(aliasSearch.tools[0].name,'data_gateway_list_slice_views');

  const autoLoad=JSON.parse((await appendController.tools[1].execute('load-auto',{names:['data_gateway_list_slice_views']})).content[0].text);
  assert.ok(autoLoad.auto_included_companions.includes('data_gateway_describe_slice_view'));
  assert.ok(autoLoad.auto_included_companions.includes('data_gateway_run_slice_view'));

  const legacyController=createToolDiscovery({
    publications,tools,admittedNames:Object.keys(publications),pageSize:4,appendLoads:false,
  });
  const legacyDefault=JSON.parse((await legacyController.tools[1].execute('load-legacy',{names:['data_gateway_list_slice_views']})).content[0].text);
  assert.equal(legacyDefault.auto_included_companions,undefined);
  assert.deepEqual(legacyDefault.tools.map(t=>t.name),['data_gateway_list_slice_views']);

  const legacyOptIn=JSON.parse((await legacyController.tools[1].execute('load-opt-in',{names:['data_gateway_list_slice_views'],include_companions:true})).content[0].text);
  assert.ok(legacyOptIn.auto_included_companions.includes('data_gateway_describe_slice_view'));

  const hooks=new Map();
  legacyController.configure({on:(name,fn)=>hooks.set(name,fn),getActiveTools:()=>[],setActiveTools:()=>{}});
  assert.deepEqual(legacyController.activeToolNames(),[]);
  hooks.get('turn_end')?.();
  assert.deepEqual(legacyController.activeToolNames(),['data_gateway_describe_slice_view','data_gateway_list_slice_views','data_gateway_run_slice_view']);
});

test('thin tool view delegates discovery-owned tools even when marked stable and retains truncated activation summary',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'capstone-thin-load-'));
  try{
    const hugeSchema={type:'object',properties:Object.fromEntries(Array.from({length:40},(_,i)=>['col_'+i,{type:'string',description:'x'.repeat(200)}]))};
    const publications={
      gateway_big:{description:'Large schema gateway tool',inputSchema:{type:'object',properties:{key:{type:'string'}}},outputSchema:hugeSchema},
    };
    const tools=[{name:'gateway_big',label:'gateway_big',description:'Large schema gateway tool',parameters:publications.gateway_big.inputSchema,execute:async()=>({content:[{type:'text',text:'ok'}]})},
      {name:'native_read',label:'native_read',description:'Read file',parameters:{type:'object'},execute:async()=>({content:[{type:'text',text:'ok'}]})},
      {name:'native_optional',label:'native_optional',description:'Optional tool',parameters:{type:'object'},execute:async()=>({content:[{type:'text',text:'ok'}]})},
    ];
    const discovery=createToolDiscovery({tools:[tools[0]],publications,admittedNames:['gateway_big'],cwd:dir,appendLoads:true});
    const hooks=new Map();let active=[];
    discovery.configure({on:(n,f)=>hooks.set(n,f),getActiveTools:()=>active,setActiveTools:n=>{active=n;}});
    const thin=host.createThinToolView(['gateway_big','native_read','native_optional'],['gateway_big','native_read']);
    thin.project({tools});
    const loader=thin.loader(discovery.tools[1],discovery.ownsTool);

    const first=JSON.parse((await loader.execute('load-gw-1',{names:['gateway_big']})).content[0].text);
    assert.equal(first.preview_truncated,true);
    assert.equal(first.activation,'next_turn');
    assert.deepEqual(first.loaded,['gateway_big']);
    assert.deepEqual(first.active_tools,['gateway_big']);

    hooks.get('turn_end')?.();
    const repeatGw=JSON.parse((await loader.execute('load-gw-2',{names:['gateway_big']})).content[0].text);
    assert.equal(repeatGw.activation,'already_active');
    assert.deepEqual(repeatGw.active_tools,['gateway_big']);

    const stableRes=JSON.parse((await loader.execute('load-native',{names:['native_read','native_optional']})).content[0].text);
    assert.deepEqual(stableRes.loaded,['native_optional']);
    assert.deepEqual(stableRes.already_active,['native_read']);
  }finally{
    await rm(dir,{recursive:true,force:true});
  }
});


test('a domain publication cannot inject an unbound gateway guide into the reasoning loop',()=>{
  const publication={description:'Inspect a published model',inputSchema:{type:'object'}};
  for(const workRuntime of [undefined,{}]){
    const config={thinInitialContext:true,workRuntime,
      applicationPolicy:{allowed_tools:['agent_tool_search','agent_tool_load','pack_inspect']},
      domainTools:{onDemandTools:true,catalog:{tools:{pack_inspect:publication}}}};
    const discovery=host.createApplicationToolDiscovery(config);
    const hooks={};
    discovery.configure({on:(name,handler)=>{hooks[name]=handler;}});
    const guidance=hooks.before_agent_start?.({systemPrompt:'Current turn.'})?.systemPrompt??'Current turn.';
    assert.doesNotMatch(guidance,/physical partition|gateway|Before expanding a retrieval/i);
    assert.ok(guidance.length<1100);
    discovery.close();
  }
});

test('deferred research requires a live overview read and opens once before graph operations',async()=>{
  const tools=new Map(),events=new Map(),calls=[];
  let activate=0,confirm;
  const gate=host.deferredResearch({registerTool:t=>tools.set(t.name,t),on:(event,fn)=>events.set(event,fn)},
    ()=>{activate++;return new Promise(resolve=>{confirm=resolve});});
  for(const name of ['agent_research_read','agent_research_plan','agent_task_progress'])
    gate.pi.registerTool({name,execute:async id=>{calls.push(id);return {id,details:{ok:true}}}});
  gate.pi.on('context',()=>calls.push('context'));
  const read=tools.get('agent_research_read'),plan=tools.get('agent_research_plan');
  events.get('context')();
  await tools.get('agent_task_progress').execute('status',{});
  await assert.rejects(plan.execute('early',{}),/overview/);
  await assert.rejects(read.execute('other',{section:'reference'}),/overview/);
  await assert.rejects(read.execute('extra',{section:'overview',offset:1}),/overview/);
  await assert.rejects(read.execute('cancelled',{},AbortSignal.abort()),{name:'AbortError'});
  assert.equal(activate,0);
  const one=read.execute('first',{section:'overview'}),two=read.execute('second',{});
  await assert.rejects(plan.execute('racing',{}),/overview/);
  assert.equal(activate,1);
  assert.deepEqual(calls,['status']);
  confirm({ready:true});
  assert.deepEqual((await Promise.all([one,two])).map(r=>r.id),['first','second']);
  assert.equal(gate.active(),true);
  events.get('context')();
  await plan.execute('admitted',{});
  assert.equal(activate,1);
  assert.deepEqual(calls,['status','first','second','context','admitted']);
});

test('a leased controller cannot mutate until an overview read returns successfully',async()=>{
  let leases=0,respond;
  const tools={};
  const gate=host.deferredResearch({registerTool:t=>{tools[t.name]=t}},async()=>{leases++;return {ready:true}});
  gate.pi.registerTool({name:'agent_research_read',execute:async id=>{
    if(id==='pending')return new Promise(resolve=>{respond=resolve});
    return {details:{ok:id==='success'}};
  }});
  gate.pi.registerTool({name:'agent_research_plan',execute:async()=>true});
  const pending=tools.agent_research_read.execute('pending',{});
  await new Promise(resolve=>setImmediate(resolve));
  await assert.rejects(tools.agent_research_plan.execute('racing',{}),/overview/);
  respond({isError:true,details:{ok:true}});
  await pending;
  await tools.agent_research_read.execute('failed',{});
  assert.equal(gate.active(),false);
  await assert.rejects(tools.agent_research_plan.execute('early',{}),/overview/);
  await tools.agent_research_read.execute('success',{});
  assert.equal(await tools.agent_research_plan.execute('admitted',{}),true);
  assert.equal(leases,1);
});

test('a failed research activation never replays the request or admits a mutation',async()=>{
  let attempts=0;
  const tools={};
  const gate=host.deferredResearch({registerTool:t=>{tools[t.name]=t}},async()=>{attempts++;return {ready:false}});
  for(const name of ['agent_research_read','agent_research_plan'])
    gate.pi.registerTool({name,execute:()=>assert.fail('unacknowledged research')});
  for(let i=0;i<2;i++)
    await assert.rejects(tools.agent_research_read.execute('read',{}),/acknowledged/);
  await assert.rejects(tools.agent_research_plan.execute('early',{}),/overview/);
  assert.equal(gate.active(),false);
  assert.equal(attempts,1);
});

test('parallel directory pages share a bounded authorized menu and never invoke tools',async()=>{
  const {controller,calls}=fixture({pageSize:4});
  const page=await host.openToolDirectory(['source_7','source_3','source_7','published'],controller);
  assert.equal(page.tools.length,4);
  assert.deepEqual(page.tools.slice(0,2).map(t=>t.name),['source_7','source_3']);
  assert.equal(new Set(page.tools.map(t=>t.name)).size,4);
  assert.ok(!page.tools.some(t=>t.name==='source_19'));
  const delegated=await host.openToolDirectory('source_7',controller,{independent:true});
  assert.ok(delegated.matched_candidates>0);
  assert.equal(delegated.tools,undefined);
  assert.match(delegated.independent_tasks,/agent_research_plan/);
  assert.deepEqual(controller.activeToolNames(),[]);
  for(const invalid of [[],['work',' '],['work',null],Array(5).fill('work')])
    await assert.rejects(host.openToolDirectory(invalid,controller),/directory request/);
  assert.equal(calls(),0);
  controller.close();
});

test('a rejected group cannot look like a valid empty lookup',async()=>{
  const publications={source:{description:'Actual source',_meta:{'data-gateway/toolset':'visible'},inputSchema:{type:'object'}},
    hidden:{description:'Not granted',_meta:{'data-gateway/toolset':'private'},inputSchema:{type:'object'}}};
  const c=createToolDiscovery({publications,tools:[{name:'source'},{name:'hidden'}],admittedNames:['source']});
  const [search]=c.tools;
  assert.deepEqual(search.parameters.properties.toolset.enum,['visible']);
  const wrong=await search.execute('unknown',{query:'test',toolset:'private'});
  assert.equal(wrong.isError,true);
  assert.equal(JSON.parse(wrong.content[0].text).code,'unknown_toolset');
  assert.ok(!JSON.stringify(wrong).includes('private'));
  const none=await search.execute('empty',{query:'absent',toolset:'visible'});
  assert.deepEqual(JSON.parse(none.content[0].text).tools,[]);
});

test('first menu resolves only admitted read schemas with room, keeping mutations inactive',async()=>{
  const publications=Object.fromEntries(['read1','read2','write3','secret'].map(name=>[name,{name,
    description:'Read published object',annotations:{readOnlyHint:name!=='write3',destructiveHint:name==='write3'},
    progressive:{tool_contract_revision:'version1'}}]));
  let calls=0,resolved=[];
  const tools=Object.keys(publications).map(name=>({name,execute:async()=>{calls++;}}));
  const c=createToolDiscovery({tools,publications,admittedNames:['read1','read2','write3'],maxActiveTools:2,
    resolveContracts:async names=>{
      resolved=names;
      return Object.fromEntries(names.map(name=>[name,{...publications[name],inputSchema:{type:'object',
        description:name==='read2'?'x'.repeat(9000):'exact'}}]));
    }});
  const result=await host.openToolDirectory(['read1','read2','write3'],c,{gateway:publications});
  assert.equal(calls,0);
  assert.deepEqual(resolved,['read1','read2']);
  assert.deepEqual(c.activeToolNames(),['read1']);
  assert.deepEqual(result.tools.map(t=>t.active),[true,false,false]);
  assert.equal(c.guardedTools.find(t=>t.name==='read1').parameters.description,'exact');
  await assert.rejects(c.guardedTools.find(t=>t.name==='read2').execute('unavailable',{}),/tool_not_active/);
  assert.equal(calls,0);
  c.close();
});

test('a stale, cancelled or closed batch never partially registers an exact definition',async()=>{
  for(const mode of ['stale','abort','closed','changed_access']){
    const controller=new AbortController(),names=['read1','read2'];
    const publications=Object.fromEntries(names.map(name=>[name,{name,description:name,
      annotations:{readOnlyHint:true},progressive:{tool_key:name,tool_contract_revision:'v1'}}]));
    const c=createToolDiscovery({publications,tools:names.map(name=>({name})),admittedNames:names,
      resolveContracts:async requested=>{
        const exact=Object.fromEntries(requested.map(name=>[name,{...publications[name],inputSchema:{type:'object'}}]));
        if(mode==='abort')controller.abort();
        if(mode==='closed')c.close();
        if(mode==='stale')exact.read2.progressive={...exact.read2.progressive,tool_key:'other'};
        if(mode==='changed_access')exact.read2.annotations={readOnlyHint:true,destructiveHint:true};
        return exact;
      }});
    const pending=c.prepareReads(names,controller.signal);
    if(mode==='changed_access'){
      await pending;
      assert.deepEqual(c.activeToolNames(),['read1']);
    }else{
      await assert.rejects(pending,/identity changed|aborted|closed/i);
      assert.deepEqual(c.activeToolNames(),[]);
      assert.deepEqual(c.guardedTools,[]);
    }
    c.close();
  }
});

test('gateway exact resolution commits only the requested, validated subset',async()=>{
  const original=name=>({name,progressive:{tool_key:name,tool_contract_revision:'v1'}});
  const exact=name=>({...original(name),inputSchema:{type:'object'}});
  const tools={a:original('a'),b:original('b')};
  const config={deadlineAt:Date.now()+10000,dataGateway:{catalog:{tools,revision:'cat',tool_hashes:{a:'one',b:'two'}}}};
  const result={catalog_revision:'cat',executed:false,tool_hashes:{a:'one',b:'stale'},
    tools:{a:exact('a'),b:exact('b'),unauthorized:exact('unauthorized')}};
  const fetchImpl=async()=>({ok:true,json:async()=>structuredClone(result)});
  await assert.rejects(resolveGatewayContracts(config,['a','b'],{fetchImpl}),/identity changed/);
  assert.deepEqual(tools,{a:original('a'),b:original('b')});
  await resolveGatewayContracts(config,['a'],{fetchImpl});
  assert.deepEqual(tools,{a:exact('a'),b:original('b')});
});

test('independent selection projects only currently admitted planning stages without activation',()=>{
  const names=['bash','agent_research_read','agent_research_plan','agent_research_revise','agent_research_finish'];
  const project=(options,initial=names)=>host.projectResearchMenu({tools:initial.map(name=>({name}))},options).tools;
  const displayed=options=>project(options).map(t=>t.name);
  assert.deepEqual(displayed({opened:false}),['bash','agent_research_read']);
  const opening=project({opened:false,independent:true});
  assert.deepEqual(opening.map(t=>t.name),['agent_research_read']);
  assert.deepEqual(opening[0].parameters.properties.section.enum,['overview']);
  assert.deepEqual(displayed({opened:true,independent:true,phase:'idle'}),['agent_research_plan']);
  assert.deepEqual(displayed({opened:true,independent:false,isolated:true,phase:'idle'}),['agent_research_plan']);
  assert.deepEqual(displayed({opened:false,independent:false,isolated:true,phase:'idle'}),['bash','agent_research_read']);
  assert.deepEqual(displayed({opened:true,independent:true,phase:'active'}),names.filter(n=>n!=='agent_research_plan'));
  assert.deepEqual(displayed({opened:true,independent:true,isolated:true,phase:'active'}),
    ['agent_research_read','agent_research_revise','agent_research_finish']);
  assert.match(host.researchDecisionHint(),/agent_research_read/);
  assert.match(host.researchDecisionHint({status:{phase:'idle'}}),/agent_research_plan/);
  const recovery=host.researchDecisionHint({status:{phase:'active'},retryActionIds:['failed-1','failed-2']});
  assert.match(recovery,/agent_research_revise/);
  assert.ok(recovery.includes('"retry_action_ids":["failed-1","failed-2"]'));
  const ready={opened:true,phase:'active',isolated:true,review:true};
  assert.deepEqual(displayed(ready),['agent_research_revise','agent_research_finish']);
  assert.deepEqual(displayed({...ready,correcting:true}),['agent_research_finish']);
  assert.ok(displayed({...ready,retryActionIds:['failed']}).includes('agent_research_read'));
  assert.ok(displayed({...ready,review:false}).includes('agent_research_read'));
  assert.match(host.researchDecisionHint({status:{phase:'active'}},{results:[{summary:'from worker'}]}),
    /agent_research_finish.*\n.*from worker/);
  assert.deepEqual(displayed({opened:true,phase:'active'}),names.filter(n=>n!=='agent_research_plan'));
  assert.deepEqual(project({opened:false,independent:true},['bash']),[{name:'bash'}]);
});

test('running job receipt compacts noisy recent_attempts while preserving restoreToolResult bytes',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'capstone-poll-compact-'));
  try{
    const {boundToolResult,restoreToolResult,projectObservationHistory}=await import('../../src/capstone_agent/resources/tool-result-context.mjs');
    const attempts=Array.from({length:20},(_,i)=>({id:'att-'+i,shard:i,state:'committed',created:1700000000+i,updated:1700000001+i}));
    const mkPayload=(completed,state='running',status='partial')=>JSON.stringify({
      structuredContent:{status,data:{job_id:'job-compact-1',state,completed_shards:completed,total_shards:120,
        point_count:completed*360,recent_attempts:attempts}},
    });
    const raw1=mkPayload(20);
    const bounded1=await boundToolResult(
      {content:[{type:'text',text:raw1}],isError:false},
      {cwd:dir,toolName:'data_gateway_get_national_measurement_query',callId:'poll-1',retain:true,maxChars:24000,projectStructured:true},
    );
    const envelope1=JSON.parse(bounded1.content[0].text);
    assert.equal(envelope1.preview_truncated,true);
    assert.equal(envelope1.preview.data.completed_shards,20);
    assert.deepEqual(envelope1.preview.data.recent_attempts,{preview_type:'array',total_items:20});
    assert.equal(restoreToolResult(bounded1).content[0].text,raw1);

    const raw2=mkPayload(60);
    const bounded2=await boundToolResult(
      {content:[{type:'text',text:raw2}],isError:false},
      {cwd:dir,toolName:'data_gateway_get_national_measurement_query',callId:'poll-2',retain:true,maxChars:24000,projectStructured:true},
    );
    const history=[
      {role:'toolResult',toolName:'data_gateway_get_national_measurement_query',toolCallId:'poll-1',isError:false,content:bounded1.content},
      {role:'toolResult',toolName:'data_gateway_get_national_measurement_query',toolCallId:'poll-2',isError:false,content:bounded2.content},
    ];
    const projected=projectObservationHistory(history,{recentPreviews:6});
    const older=JSON.parse(projected[0].content[0].text);
    const newer=JSON.parse(projected[1].content[0].text);
    assert.equal(older.superseded_by_newer_poll,true);
    assert.equal(older.job_id,'job-compact-1');
    assert.equal(older.completed_shards,20);
    assert.equal(newer.superseded_by_newer_poll,undefined);
    assert.equal(newer.preview.data.completed_shards,60);
  }finally{
    await rm(dir,{recursive:true,force:true});
  }
});

test('gateway decisionContext emits job_progress ETA and empty_directory_hint',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'capstone-gw-hints-'));
  try{
    const {createDataGatewayTools}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
    const makeCfg=(toolName,resultObj)=>({
      toolResultCwd:dir,deadlineAt:Date.now()+60000,
      applicationPolicy:{allowed_tools:[toolName,'agent_observation_read']},
      dataGateway:{
        url:'http://gateway.test/call',grant:'g-1',taskId:'t-1',
        catalog:{revision:'rev-1',tool_hashes:{[toolName]:'h-1'},tools:{[toolName]:{name:toolName,inputSchema:{type:'object'},annotations:{readOnlyHint:true}}}},
      },
    });
    const fetchMock=resultObj=>async()=>({ok:true,json:async()=>({
      result_json:JSON.stringify({structuredContent:resultObj}),is_error:false,
      observation:{kind:'external_gateway_observation',task_id:'t-1',tool_call_id:'c-1',tool:Object.keys(cfgRef.dataGateway.catalog.tools)[0],catalog_revision:'rev-1',tool_schema_sha256:'h-1'},
    })});
    let cfgRef=makeCfg('data_gateway_get_national_measurement_query');
    const [pollTool]=createDataGatewayTools(cfgRef,{fetchImpl:fetchMock({status:'partial',data:{
      job_id:'job-eta',state:'running',completed_shards:60,total_shards:120,
      recent_attempts:[{shard:58,updated:100},{shard:59,updated:102},{shard:60,updated:104}],
    }}),cwd:dir});
    const pollRes=await pollTool.execute('c-1',{job_id:'job-eta'});
    const pollHints=JSON.parse(pollRes.content[1].text);
    assert.equal(pollHints.job_progress.completed_shards,60);
    assert.equal(pollHints.job_progress.remaining_shards,60);
    assert.equal(pollHints.job_progress.percent,50);
    assert.equal(pollHints.job_progress.observed_shards_per_second,0.5);
    assert.equal(pollHints.job_progress.estimated_remaining_seconds,120);

    cfgRef=makeCfg('data_gateway_search_national_directory');
    const [dirTool]=createDataGatewayTools(cfgRef,{fetchImpl:fetchMock({status:'ok',data:{rows:[],query_hits:[{query:'x',returned:0}]}}),cwd:dir});
    const dirRes=await dirTool.execute('c-1',{kind:'tables',queries:['x']});
    const dirHints=JSON.parse(dirRes.content[1].text);
    assert.match(dirHints.empty_directory_hint,/0 rows matched in table directory/);
  }finally{
    await rm(dir,{recursive:true,force:true});
  }
});

test('silentDiscovery first search returns published_names and keeps follow tool available with historical observations',async()=>{
  const {controller:c}=fixture({appendLoads:true,offerNamesOnFirstSearch:true,initialNames:[]});
  const search=c.tools[0];
  const first=JSON.parse((await search.execute('s-1',{query:'source_0'})).content[0].text);
  assert.ok(Array.isArray(first.published_names)&&first.published_names.length>0);

  const cfg={thinInitialContext:true,selectedGatewayObservations:[{tool:'r',tool_call_id:'c1',path:'/tmp/x',sha256:'0'.repeat(64)}],
    applicationPolicy:{allowed_tools:['agent_gateway_follow','agent_tool_search','agent_tool_load','registered_read']},
    dataGateway:{silentDiscovery:true,catalog:{tools:{registered_read:{name:'published_read',inputSchema:{type:'object'}}}}}};
  const {customTools}=host.applicationToolOptions(cfg,[]);
  assert.ok(customTools.some(t=>t.name==='agent_gateway_follow'));
});

test('failed measurement job with explicit_retry_required emits recoverable_job hint even when is_error is true',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'capstone-gw-recover-'));
  try{
    const {createDataGatewayTools}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
    const toolName='data_gateway_prepare_national_measurement_query';
    const cfg={
      toolResultCwd:dir,deadlineAt:Date.now()+60000,
      applicationPolicy:{allowed_tools:[toolName,'agent_observation_read']},
      dataGateway:{
        url:'http://gateway.test/call',grant:'g-1',taskId:'t-1',
        catalog:{revision:'rev-1',tool_hashes:{[toolName]:'h-1'},tools:{[toolName]:{name:toolName,inputSchema:{type:'object'},annotations:{readOnlyHint:true}}}},
      },
    };
    const [prep]=createDataGatewayTools(cfg,{cwd:dir,fetchImpl:async()=>({ok:true,json:async()=>({
      result_json:JSON.stringify({structuredContent:{status:'error',data:{
        job_id:'job-bridge-7',state:'failed',completed_shards:7,total_shards:120,point_count:2520,
        failure:{reason:'BridgeError',explicit_retry_required:true,shard_index:7},
      }}}),
      is_error:true,
      observation:{kind:'external_gateway_observation',task_id:'t-1',tool_call_id:'c-err',tool:toolName,catalog_revision:'rev-1',tool_schema_sha256:'h-1'},
    })})});
    const res=await prep.execute('c-err',{metric_id:'51102001'});
    const hints=JSON.parse(res.content[1].text);
    assert.equal(hints.recoverable_job.job_id,'job-bridge-7');
    assert.equal(hints.recoverable_job.failed_shard_index,7);
    assert.equal(hints.recoverable_job.point_count,2520);
    assert.match(hints.recoverable_job.guidance,/fetch_national_measurements.*retry_failed:true,background:true/);
  }finally{
    await rm(dir,{recursive:true,force:true});
  }
});

test('exact_contract returns active flag and activation_hint when tool is not yet active',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'capstone-exact-active-'));t.after(()=>rm(cwd,{recursive:true,force:true}));
  const publications={data_gateway_read:{name:'data_gateway_read',description:'read data',inputSchema:{type:'object'}}};
  const c=createToolDiscovery({cwd,publications,tools:[{name:'data_gateway_read',execute:async()=>({content:[]})}],admittedNames:['data_gateway_read']});
  const res=JSON.parse((await c.tools[0].execute('ec-1',{query:'data_gateway_read',exact_contract:true,contract_pointers:['/inputSchema']})).content[0].text);
  assert.equal(res.active,false);
  assert.match(res.activation_hint,/agent_tool_load/);
  assert.equal(res.name,'data_gateway_read');
  assert.ok(res.contract_sha256);
  assert.deepEqual(res.fields['/inputSchema'].value,{type:'object'});
  const fullRes=JSON.parse((await c.tools[0].execute('ec-2',{query:'data_gateway_read',exact_contract:true})).content[0].text);
  assert.equal(fullRes.active,false);
  assert.ok(Array.isArray(fullRes.tools)&&fullRes.tools.length===1);
  c.close();
});

test('fetch_national_measurements invalid_query with 0 source calls emits background_worker_limit_hint',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'capstone-gw-bg-limit-'));
  try{
    const {createDataGatewayTools}=await import('../../src/capstone_agent/resources/general-data-gateway.mjs');
    const toolName='data_gateway_fetch_national_measurements';
    const cfg={
      toolResultCwd:dir,deadlineAt:Date.now()+60000,
      applicationPolicy:{allowed_tools:[toolName,'agent_observation_read']},
      dataGateway:{
        url:'http://gateway.test/call',grant:'g-1',taskId:'t-1',
        catalog:{revision:'rev-1',tool_hashes:{[toolName]:'h-1'},tools:{[toolName]:{name:toolName,inputSchema:{type:'object'},annotations:{readOnlyHint:false}}}},
      },
    };
    const [fetchTool]=createDataGatewayTools(cfg,{cwd:dir,fetchImpl:async()=>({ok:true,json:async()=>({
      result_json:JSON.stringify({structuredContent:{
        status:'error',data:null,
        gaps:[{reason:'invalid_query',message:'国调查询失败'}],
        provenance:{source_access_attempted:false,source_requests:0},
      }}),
      is_error:true,
      observation:{kind:'external_gateway_observation',task_id:'t-1',tool_call_id:'c-bg',tool:toolName,catalog_revision:'rev-1',tool_schema_sha256:'h-1'},
    })})});
    const res=await fetchTool.execute('c-bg',{job_id:'job-3',background:true});
    const hints=JSON.parse(res.content[1].text);
    assert.match(hints.background_worker_limit_hint,/background_workers.*max 2/);
  }finally{
    await rm(dir,{recursive:true,force:true});
  }
});
