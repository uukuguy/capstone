import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {checkCapacity,runtimeLimits} from '../src/capstone_agent/resources/runtime-limits.mjs';

for(const mode of ['normal','debug'])test(`managed SDK repairs oversized tool input in the same ${mode} task`,async()=>{
  const root=resolve('.grid-agent/runtime/pi/source/packages');
  const sdk=await import(pathToFileURL(resolve(root,'coding-agent/dist/index.js')).href);
  const ai=await import(pathToFileURL(resolve(root,'ai/dist/index.js')).href);
  const adapter=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const cwd=await mkdtemp(resolve(tmpdir(),'capacity-repair-')),previous=process.env.PI_CODING_AGENT_DIR,previousCwd=process.cwd();
  const limits=runtimeLimits({command_bytes:8},{mode}),executed=[];
  const boundedSdk={...sdk,createCodingTools:()=>[{name:'bash',label:'Bounded command',description:'Execute a bounded command',
    parameters:{type:'object',properties:{command:{type:'string'}},required:['command']},
    async execute(_id,args){checkCapacity(limits,'command_bytes',Buffer.byteLength(args.command),'bytes','tool_arguments');
      executed.push(args.command);return {content:[{type:'text',text:'Saved'}],details:{}};}}]};
  const model={id:'capacity-offline',name:'Offline',provider:'capstone-general',api:'openai-completions',baseUrl:'http://127.0.0.1:1',reasoning:false,input:['text'],contextWindow:32000,maxTokens:1024,cost:{input:0,output:0,cacheRead:0,cacheWrite:0}};
  let turn=0,owned;
  const diagnostics=[],write=process.stderr.write;
  const runtime={getModel:()=>model,hasConfiguredAuth:()=>true,getAuth:async()=>({auth:{apiKey:'offline-fixture'}}),isUsingOAuth:()=>false,
    streamSimple(_model,context){
      const results=context.messages.filter(message=>message.role==='toolResult');
      if(turn===1){assert.equal(results.at(-1).isError,true);assert.match(JSON.stringify(results.at(-1)),/command_bytes/);assert.deepEqual(executed,[]);}
      if(turn===2)assert.equal(results.at(-1).isError,false);
      const content=turn<2?[{type:'toolCall',id:`call-${turn}`,name:'bash',arguments:{command:turn===0?'x'.repeat(9):'valid'}}]:[{type:'text',text:'Completed.'}];
      const message={role:'assistant',content,api:model.api,provider:model.provider,model:model.id,timestamp:Date.now(),stopReason:turn++<2?'toolUse':'stop',usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,cost:{input:0,output:0,cacheRead:0,cacheWrite:0,total:0}}};
      const stream=ai.createAssistantMessageEventStream();stream.push({type:'done',reason:message.stopReason,message});stream.end();return stream;
    }};
  const originalStream=runtime.streamSimple;
  try{
    process.stderr.write=function(chunk,...args){
      if(String(chunk).includes('"type":"capacity_diagnostic"')){diagnostics.push(String(chunk));return true;}
      return write.call(this,chunk,...args);
    };
    process.chdir(cwd);
    process.env.PI_CODING_AGENT_DIR=resolve(cwd,'agent');await mkdir(process.env.PI_CODING_AGENT_DIR);
    const config={model:model.id,runtimeLimitMode:mode,settings:{packages:[],extensions:[],skills:[]},extensions:[],allowedSkills:[],contextFiles:[],systemPrompt:'Use the bounded tool.',applicationPolicy:{allowed_tools:['bash']}};
    owned=await adapter.createManagedChildSession(config,boundedSdk,runtime,{toolNames:['bash'],cwd});
    await owned.session.prompt('Save the result.');
    assert.equal(turn,3);assert.deepEqual(executed,['valid']);assert.equal(runtime.streamSimple,originalStream);
    assert.equal(diagnostics.length,mode==='debug'?1:0);
    if(mode==='debug'){
      assert.ok(Buffer.byteLength(diagnostics[0])<1024);
      assert.deepEqual(JSON.parse(diagnostics[0]),{type:'capacity_diagnostic',code:'capacity_exceeded',mode:'debug',dimension:'command_bytes',actual:9,limit:8,unit:'bytes',phase:'tool_arguments'});
    }
    await owned.close();
    assert.throws(()=>checkCapacity(limits,'command_bytes',9,'bytes','after_close'));
    assert.equal(diagnostics.length,mode==='debug'?1:0);
  }finally{await owned?.close();process.stderr.write=write;process.chdir(previousCwd);if(previous===undefined)delete process.env.PI_CODING_AGENT_DIR;else process.env.PI_CODING_AGENT_DIR=previous;await rm(cwd,{recursive:true,force:true});}
});

test('native prompt frame accepts configured capacity above old fixed frame bound', async () => {
  const {validatePromptFrame} = await import('../src/capstone_agent/resources/general-sdk.mjs');
  const text = '字'.repeat(100000);
  const line = JSON.stringify({type: 'prompt', message: text});
  const frame = validatePromptFrame(line, {input: {kind: 'text', text},
    runtimeLimits: {rpc_frame_bytes: 400000, input_text_chars: 100000}});
  assert.equal(frame.message, text);
});

test('native prompt frame applies exact bytes and Unicode input character overrides', async () => {
  const {validatePromptFrame} = await import('../src/capstone_agent/resources/general-sdk.mjs');
  const text = '🙂'.repeat(11);
  const line = JSON.stringify({type: 'prompt', message: text});
  assert.throws(() => validatePromptFrame(line, {input: {kind: 'text', text},
    runtimeLimits: {rpc_frame_bytes: Buffer.byteLength(line) - 1, input_text_chars: 20}}),
  error => error.capacity.dimension === 'rpc_frame_bytes' && error.capacity.actual === Buffer.byteLength(line));
  assert.throws(() => validatePromptFrame(line, {input: {kind: 'text', text},
    runtimeLimits: {rpc_frame_bytes: 1000, input_text_chars: 10}}),
  error => error.capacity.dimension === 'input_text_chars' && error.capacity.actual === 11 && error.capacity.limit === 10);
  assert.equal(validatePromptFrame(line, {input: {kind: 'text', text},
    runtimeLimits: {rpc_frame_bytes: Buffer.byteLength(line), input_text_chars: 11}}).message, text);
});

test('admitted guides preserve first-load order before interaction',async()=>{
  const {createGuideProjection}=await import('../src/capstone_agent/resources/model-context-input.mjs');
  const projection=createGuideProjection({presentation:'PPT guide.',capacity:'Capacity guide.'});
  const original={systemPrompt:'Stable rules.',messages:[{role:'user',content:'Question'}]};
  assert.equal(projection.project(original),original);
  assert.equal(projection.load('unknown'),false);
  assert.equal(projection.load('capacity'),true);
  const first=projection.project(original);
  assert.equal(first.systemPrompt,'Stable rules.\n\nCapacity guide.');
  projection.load('presentation');
  projection.load('capacity');
  const second=projection.project(original);
  assert.equal(second.systemPrompt,first.systemPrompt+'\n\nPPT guide.');
  assert.equal(second.messages,original.messages);
});

test('gateway guide is a zero-argument reader limited to the granted tool',async()=>{
  const {applicationToolOptions}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const name='agent_gateway_guide';
  let loaded=0;
  const cfg={loadGatewayGuide:()=>{loaded++;},applicationPolicy:{allowed_tools:[]}};
  assert.ok(!applicationToolOptions(cfg,[]).customTools.some(tool=>tool.name===name));
  cfg.applicationPolicy.allowed_tools.push(name);
  const tool=applicationToolOptions(cfg,[]).customTools.find(tool=>tool.name===name);
  assert.deepEqual(tool.parameters,{type:'object',properties:{},additionalProperties:false});
  await tool.execute('read',{},new AbortController().signal);
  assert.equal(loaded,1);
});

test('thin runtime exposes only resident and explicitly loaded admitted contracts',async()=>{
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const a={name:'write',label:'Write a task file',description:'Save a relative path.',parameters:{type:'object'}};
  const b={name:'run',label:'Run a task command',description:'Execute a fixed operation.',parameters:{type:'object'}};
  const search={name:'agent_tool_search',parameters:{type:'object'}};
  const runtimeTools={name:'agent_runtime_tools',parameters:{type:'object'}};
  const view=createThinToolView(['agent_runtime_tools','agent_tool_search','write'],['agent_tool_search']);
  assert.deepEqual(view.project({tools:[search,a,b]}).tools,[search]);
  const catalogue=await view.tool.execute('catalog',{});
  assert.match(catalogue.content[0].text,/Write a task file/);
  assert.doesNotMatch(catalogue.content[0].text,/Run a task command/);
  const seen=[];
  const loader=view.loader({
    name:'agent_tool_load',label:'Loader',parameters:{},
    async execute(_id,args){
      seen.push(args.names);
      if(args.names.includes('run'))return {isError:true};
      return {content:[{type:'text',text:'Remote contract ready.'}]};
    },
  });
  assert.ok(!Object.hasOwn(view.tool.parameters.properties,'names'));
  const resident=await loader.execute('resident',{names:['agent_tool_search']});
  assert.deepEqual(JSON.parse(resident.content[0].text),{
    loaded:[],newly_loaded:[],already_active:['agent_tool_search'],
    activation:'already_active',guidance:'All requested tools are already active in your tool list. Call them directly now; do not call agent_tool_load for them again.',
  });
  assert.deepEqual(seen,[]);
  const denied=await loader.execute('denied',{names:['write','run']});
  assert.equal(denied.isError,true);
  assert.deepEqual(view.project({tools:[search,a,b]}).tools,[search]);
  await loader.execute('load',{names:['write','data_gateway_existing']});
  assert.deepEqual(seen,[['run'],['data_gateway_existing']]);
  const repeated=await loader.execute('local',{names:['write']});
  assert.deepEqual(JSON.parse(repeated.content[0].text),{
    loaded:['write'],newly_loaded:[],already_active:['write'],
    activation:'already_active',guidance:'All requested tools are already active in your tool list. Call them directly now; do not call agent_tool_load for them again.',
  });
  assert.deepEqual(view.project({tools:[search,a,b]}).tools,[search,a]);
  assert.deepEqual(view.project({tools:[a,search,runtimeTools]}).tools,[runtimeTools,search,a]);
  assert.deepEqual(view.project({tools:[search,runtimeTools,a]}).tools,[runtimeTools,search,a]);
  const revised={...a,parameters:{type:'object',required:['path']}};
  assert.deepEqual(view.project({tools:[search,revised,b]}).tools,[search]);
  await loader.execute('reload',{names:['write']});
  assert.deepEqual(view.project({tools:[search,revised,b]}).tools,[search,revised]);
  assert.deepEqual(view.project({tools:[search]}).tools,[search]);
  assert.deepEqual(view.project({tools:[search,revised]}).tools,[search]);
});

test('one referenced input keeps analysis active and defers alternate reads until discovery',async()=>{
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const names=['agent_runtime_tools','agent_tool_load','agent_resource_read','agent_series_analyze','agent_tool_search'];
  const [directory,loader,range,analysis,search]=names.map(name=>({name,parameters:{type:'object'}}));
  const view=createThinToolView(names,names.slice(2));
  const tools=[directory,loader,range,analysis,{name:'ungranted'}];
  const hiddenSearch=createThinToolView(names,[range.name,analysis.name]);
  assert.deepEqual(hiddenSearch.project({tools:[...tools,search]},true).tools,[analysis,directory,loader]);
  assert.deepEqual(hiddenSearch.availableForLoad(),[]);
  const open={name:'agent_resource_open',parameters:{type:'object'}};
  const deferred=createThinToolView([...names,open.name],[range.name,analysis.name,open.name]);
  const expanded={tools:[...tools,open]};
  assert.deepEqual(deferred.project(expanded,true,true).tools,[analysis,directory,loader]);
  assert.deepEqual(deferred.availableForLoad(),[]);
  await deferred.tool.execute('catalog',{});
  assert.deepEqual(deferred.availableForLoad(),[range.name,open.name]);
  await deferred.loader().execute('open-input',{names:[open.name]});
  assert.deepEqual(deferred.project(expanded,true,true).tools,[analysis,directory,loader,open]);
  assert.deepEqual(deferred.project(expanded).tools,[directory,loader,range,analysis,open]);
  const shell={name:'bash',parameters:{type:'object'}},write={name:'write',parameters:{type:'object'}};
  const target=createThinToolView([...names,open.name,'bash','write'],[analysis.name,open.name,'bash','write']);
  const scoping={tools:[...tools,open,shell,write]};
  assert.deepEqual(target.project(scoping,true,true,true).tools,[analysis,directory,loader]);
  await target.tool.execute('catalog',{});
  assert.ok(target.availableForLoad().includes('bash')&&target.availableForLoad().includes('write'));
  await target.loader().execute('select-shell',{names:['bash']});
  assert.deepEqual(target.project(scoping,true,true,true).tools,[analysis,directory,loader,shell]);
  assert.deepEqual(target.project(scoping,true,true,false).tools,[analysis,shell,write,directory,loader]);
  assert.deepEqual(view.project({tools},true).tools,[analysis,directory,loader]);
  assert.deepEqual(view.availableForLoad(),[]);
  await view.tool.execute('guide',{guide:true});
  assert.deepEqual(view.availableForLoad(),[]);
  await view.tool.execute('list',{});
  assert.deepEqual(view.availableForLoad(),[range.name]);
  assert.deepEqual(view.project({tools:[directory,loader,analysis]},true).tools,[analysis,directory,loader]);
  assert.deepEqual(view.availableForLoad(),[]);
  assert.deepEqual(view.project({tools:[...tools,search]},true).tools,[directory,loader,analysis,search]);
  assert.deepEqual(view.availableForLoad(),[range.name]);
  assert.deepEqual(view.project({tools}).tools,[directory,loader,range,analysis]);
  assert.deepEqual(view.availableForLoad(),[]);
  assert.deepEqual(view.project({tools:[directory,range,analysis]},true).tools,[directory,range,analysis]);
});

test('thin tool replacement frees native slots and rejects unadmitted residents',async()=>{
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const tools=['write','read','denied'].map(name=>({name}));
  const view=createThinToolView(['write','read'],['denied'],undefined,1);
  assert.deepEqual(view.project({tools}).tools,[]);
  const loader=view.loader();
  await loader.execute('first',{names:['write']});
  assert.equal((await loader.execute('oversize',{names:['read']})).isError,true);
  assert.equal((await loader.execute('unknown',{names:['denied'],replace:true})).isError,true);
  assert.deepEqual(view.project({tools}).tools,[tools[0]]);
  const replaced=await loader.execute('replace',{names:['read'],replace:true});
  assert.equal(replaced.isError,undefined);
  assert.deepEqual(view.project({tools}).tools,[tools[1]]);
});

test('append-only guides deduplicate only while their exact observation remains in active history',async()=>{
  const {createGuideReader}=await import('../src/capstone_agent/resources/model-context-input.mjs');
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  let messages=[];
  const read=createGuideReader({'runtime-guide':'Use the actual task paths.'},()=>messages);
  const history=Array.from({length:6},(_,index)=>({role:'user',content:'record '+index,internal:'hidden'}));
  const view=createThinToolView([],[],()=>read('runtime-guide'),16,history);
  const earlier=await view.tool.execute('history',{history_index:1});
  assert.deepEqual(JSON.parse(earlier.content[0].text),{history_index:1,record:{role:'user',content:'record 1'}});
  assert.equal((await view.tool.execute('outside',{history_index:4})).isError,true);
  const batch=await view.tool.execute('batch',{history_indexes:[3,0]});
  assert.deepEqual(batch.content.map(part=>JSON.parse(part.text)),[
    {history_index:3,record:{role:'user',content:'record 3'}},
    {history_index:0,record:{role:'user',content:'record 0'}},
  ]);
  assert.equal((await view.tool.execute('bad-batch',{history_indexes:[0,4]})).isError,true);
  const page=await view.tool.execute('older-page',{history_before:2});
  assert.deepEqual(JSON.parse(page.content[0].text),{earlier_records:[
    {index:0,role:'user',preview:'record 0'},{index:1,role:'user',preview:'record 1'},
  ],next_before:null});
  const found=await view.tool.execute('history-search',{history_query:'record 3',history_role:'user'});
  assert.deepEqual(JSON.parse(found.content[0].text),{earlier_records:[
    {index:3,role:'user',preview:'record 3'},
  ],next_before:null});
  assert.deepEqual(JSON.parse((await view.tool.execute('no-match',{history_query:'record 5'})).content[0].text),
    {earlier_records:[],next_before:null});
  const request={systemPrompt:'Stable',messages,tools:[]};
  const first=await view.tool.execute('first',{guide:true});
  assert.match(first.content[0].text,/Use the actual task paths\./);
  assert.match(first.content[0].text,/runtime-guide@sha256:[a-f0-9]{64}/);
  assert.deepEqual(view.project(request),request);
  messages=[{role:'toolResult',content:first.content}];
  const repeated=await view.tool.execute('repeat',{guide:true});
  assert.match(repeated.content[0].text,/already in active history/);
  assert.doesNotMatch(repeated.content[0].text,/actual task paths/);
  messages=[];
  assert.deepEqual(await view.tool.execute('after-compaction',{guide:true}),first);
  const both=await view.tool.execute('both',{guide:true,include_tools:true});
  assert.deepEqual(both.content,[...first.content,...(await view.tool.execute('catalog',{})).content]);
});

for(const summaryFailure of [false,true])test(`managed thin parent preserves completed tool work when summary ${summaryFailure?'fails':'succeeds'}`,async()=>{
  const {Readable}=await import('node:stream');
  const root=resolve('.grid-agent/runtime/pi/source/packages');
  const sdk=await import(pathToFileURL(resolve(root,'coding-agent/dist/index.js')).href);
  const ai=await import(pathToFileURL(resolve(root,'ai/dist/index.js')).href);
  const {runManagedSession}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const cwd=await mkdtemp(resolve(tmpdir(),'thin-parent-'));
  const previousCwd=process.cwd(), previousAgent=process.env.PI_CODING_AGENT_DIR;
  const stdin=Object.getOwnPropertyDescriptor(process,'stdin');
  const model={id:'thin-fixture',name:'Offline',provider:'capstone-general',api:'openai-completions',
    baseUrl:'http://127.0.0.1:1',reasoning:false,input:['text'],contextWindow:32000,maxTokens:1024};
  const requests=[], events=[];
  const stdoutWrite=process.stdout.write;
  let writes=0;
  const runtime={getModel:()=>model,hasConfiguredAuth:()=>true,
    getAuth:async()=>({auth:{apiKey:'offline-fixture'}}),isUsingOAuth:()=>false,
    streamSimple(_model,context){
      requests.push(context);
      const contents=[
        {type:'toolCall',id:'load',name:'agent_tool_load',arguments:{names:['edit']}},
        {type:'toolCall',id:'save',name:'edit',arguments:{}},
        {type:'text',text:'Summary: the product was saved.'},
        {type:'text',text:'Saved the product.'},
      ];
      const stopReason=requests.length<3?'toolUse':'stop';
      const inputTokens=requests.length===2?31500:100;
      const message={role:'assistant',content:[contents[requests.length-1]],api:model.api,
        provider:model.provider,model:model.id,timestamp:Date.now(),stopReason,
        usage:{input:inputTokens,output:0,cacheRead:0,cacheWrite:0,
          totalTokens:inputTokens,cost:{total:0}}};
      const stream=ai.createAssistantMessageEventStream();
      if(summaryFailure&&requests.length===3){
        stream.push({type:'error',reason:'error',error:{...message,content:[],stopReason:'error',
          errorMessage:'Injected summary service failure'}});
      }else stream.push({type:'done',reason:stopReason,message});
      stream.end();
      return stream;
    }};
  const write={name:'write',label:'Write',description:'Save the product.',parameters:{type:'object'},
    async execute(){writes++;await writeFile('product.txt','Product saved.\n');return {content:[{type:'text',text:'Product saved.'}]};}};
  try{
    process.stdout.write=function(chunk,...args){
      const line=String(chunk);
      if(!line.startsWith('{"type":'))return stdoutWrite.call(this,chunk,...args);
      events.push(JSON.parse(line));
      return true;
    };
    process.chdir(cwd);
    process.env.PI_CODING_AGENT_DIR=resolve(cwd,'agent');
    await mkdir(process.env.PI_CODING_AGENT_DIR);
    Object.defineProperty(process,'stdin',{value:Readable.from(['{"type":"prompt","message":"trigger"}\n']),configurable:true});
    await runManagedSession({model:model.id,thinInitialContext:true,settings:{compaction:{enabled:true,reserveTokens:1024,keepRecentTokens:16}},
      extensions:[],allowedSkills:[],contextFiles:[
        {path:'/inputs/materials/material_1/coverage.csv',kind:'staged_material',content:'Selected material descriptor fixture'},
        {path:'/inputs/materials/other/unselected.csv',content:'Unselected descriptor fixture'},
        {path:'admitted-gateway-operations',content:'Host-admitted operation fixture-ref'},
        {path:'gateway-contract-context',content:'Host-admitted contract index'},
        {path:'registered-gateway-progressive-discovery',content:'Use the existing negotiated gateway index'},
      ],systemPrompt:'Save the requested product.',
      applicationPolicy:{allowed_tools:['agent_runtime_tools','agent_tool_load','bash','write','edit']},
      input:{kind:'text',text:'Save the product.'}}, {...sdk,createCodingTools:()=>[write,{...write,name:'bash'},{...write,name:'edit'}]},runtime);
    assert.deepEqual(requests.map(request=>request.tools?.some(tool=>tool.name==='edit')??false),[false,true,false,true]);
    assert.ok(requests[0].tools.some(tool=>tool.name==='write'));
    assert.equal(writes,1);
    assert.ok(requests[0].tools.some(tool=>tool.name==='bash'));
    assert.match(requests[0].systemPrompt,/capstone-workspace-products\/1/);
    assert.match(requests[0].systemPrompt,/Host-admitted operation fixture-ref/);
    assert.match(requests[0].systemPrompt,/Selected material descriptor fixture/);
    assert.doesNotMatch(requests[0].systemPrompt,/Unselected descriptor fixture/);
    assert.match(requests[0].systemPrompt,/Host-admitted contract index/);
    assert.match(requests[0].systemPrompt,/Use the existing negotiated gateway index/);
    const summaryState=summaryFailure?'failed':'completed';
    assert.ok(events.some(event=>event.type==='compaction_end'&&event.reason==='threshold'&&event.status===summaryState));
    assert.ok(events.some(event=>event.type==='model_context_usage'&&event.kind==='summary'&&event.state===summaryState));
    assert.match(JSON.stringify(requests[3].messages),summaryFailure?/Product saved\./:/Summary: the product was saved/);
    assert.match(JSON.stringify(events.findLast(event=>event.type==='agent_end')),/Saved the product\./);
    assert.match(JSON.stringify(requests[2].messages),/Save the product/);
    model.contextWindow=2048;
    const oversized='a'.repeat(12000);
    Object.defineProperty(process,'stdin',{value:Readable.from([
      JSON.stringify({type:'prompt',message:oversized})+'\n',
    ]),configurable:true});
    await assert.rejects(runManagedSession({
      model:model.id,thinInitialContext:true,settings:{compaction:{enabled:true,reserveTokens:1024,keepRecentTokens:16}},
      extensions:[],allowedSkills:[],contextFiles:[],systemPrompt:'Use the current instruction.',
      applicationPolicy:{allowed_tools:['agent_runtime_tools','agent_tool_load']},
      input:{kind:'text',text:oversized},
    },sdk,runtime),{code:'capacity_exceeded',dimension:'model_input_tokens',limit:972});
    assert.equal(requests.length,4);
    assert.equal(writes,1);
    assert.equal(await readFile('product.txt','utf8'),'Product saved.\n');
  }finally{
    process.stdout.write=stdoutWrite;
    Object.defineProperty(process,'stdin',stdin);
    process.chdir(previousCwd);
    if(previousAgent===undefined)delete process.env.PI_CODING_AGENT_DIR;
    else process.env.PI_CODING_AGENT_DIR=previousAgent;
    await rm(cwd,{recursive:true,force:true});
  }
});

test('history previews page backward without repeating or omitting an indexed record',async()=>{
  const {historyIndexPage}=await import('../src/capstone_agent/resources/general-context.mjs');
  const history=Array.from({length:31},(_,index)=>({role:'user',content:'record '+index}));
  const newest=historyIndexPage(history);
  const older=historyIndexPage(history,newest.next_before);
  const oldest=historyIndexPage(history,older.next_before);
  assert.deepEqual([newest,older,oldest].map(page=>page.earlier_records.length),[12,12,5]);
  assert.equal(oldest.next_before,null);
  assert.deepEqual([oldest,older,newest].flatMap(page=>page.earlier_records.map(row=>row.index)),
    Array.from({length:29},(_,index)=>index));
});

test('explicit admitted message IDs displace unrelated recent bodies',async()=>{
  const {historyInlineSelection,historyIndexPage}=await import('../src/capstone_agent/resources/general-context.mjs');
  const history=Array.from({length:5},(_,index)=>({message_id:'msg-'+index,role:'user',content:'record '+index}));
  const selected=historyInlineSelection(history,'Read msg-0 exactly');
  assert.equal(selected.reason,'explicit_message_reference');
  assert.deepEqual([...selected.inline],[0]);
  assert.deepEqual(historyIndexPage(history,undefined,undefined,undefined,selected.inline).earlier_records.map(row=>row.index),[1,2,3,4]);
  assert.deepEqual([...historyInlineSelection(history,'Read msg-01 and unknown').inline],[]);
});

test('distinctive instruction terms prioritize an older matching record',async()=>{
  const {historyInlineSelection}=await import('../src/capstone_agent/resources/general-context.mjs');
  const history=[
    {role:'user',content:'北区变电站设备验收记录，附件包含验收编码。'},
    {role:'assistant',content:'南区配电线路施工情况。'},
    {role:'user',content:'独立算术问题。'},
  ];
  assert.deepEqual([...historyInlineSelection(history,'核对北区变电站设备验收编码').inline],[0]);
  assert.deepEqual([...historyInlineSelection(history,'多少？').inline],[]);
});

test('overlapping wording alone does not inline a different pair of numeric inputs',async()=>{
  const {historyInlineSelection}=await import('../src/capstone_agent/resources/general-context.mjs');
  const history=[{message_id:'msg-older',role:'user',content:'北区变电站有功负荷 830 MW，基准 800 MW。计算差值。'}];
  assert.equal(historyInlineSelection(history,'仅用北区变电站有功负荷 410 MW，基准 400 MW，计算差值。').reason,
    'history_previews_only');
  assert.deepEqual([...historyInlineSelection(history,'用 msg-older 的北区变电站有功负荷与 410 MW、400 MW 对比。').inline],[0]);
});

test('createThinToolView truncates oversized history_indexes batches to budget and keeps agent_tools_execute resident',async()=>{
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const history=Array.from({length:6},(_,index)=>({role:'user',content:`item-${index}-`+'x'.repeat(260)}));
  const view=createThinToolView(['agent_tools_execute','agent_runtime_tools'],['agent_tools_execute'],()=>{},16,history,undefined,700);
  const projected=view.project({tools:[{name:'agent_runtime_tools'},{name:'agent_tools_execute'},{name:'other'}]});
  assert.deepEqual(projected.tools.map(tool=>tool.name),['agent_runtime_tools','agent_tools_execute']);
  const batch=await view.tool.execute('batch',{history_indexes:[0,1,2,3]});
  assert.equal(batch.isError,undefined);
  const parsed=batch.content.map(part=>JSON.parse(part.text));
  const marker=parsed.at(-1);
  assert.equal(marker.truncated_to_budget,true);
  assert.deepEqual(marker.remaining_indexes,[2,3]);
  assert.deepEqual(parsed.slice(0,-1).map(row=>row.history_index),[0,1]);
});


test('work history exposes record positions first and reads unselected text only on demand',async()=>{
  const {historyInlineSelection,historyIndexPage}=await import('../src/capstone_agent/resources/general-context.mjs');
  const {createThinToolView}=await import('../src/capstone_agent/resources/general-sdk.mjs');
  const history=[
    {role:'user',message_id:'m-1',content:'Verify seasonal feeder active power'},
    {role:'assistant',message_id:'m-2',content:'Seasonal feeder active power was 91.87 in the old result.'},
  ];
  const query='Explain seasonal feeder active power';
  const decision=historyInlineSelection(history,query,true);
  assert.equal(decision.reason,'work_history_index');
  assert.deepEqual([...decision.inline],[]);
  const brief=historyIndexPage(history,undefined,undefined,undefined,decision.inline,false);
  assert.deepEqual(brief.earlier_records,[{index:0,role:'user'},{index:1,role:'assistant'}]);
  assert.equal(JSON.stringify(brief).includes('91.87'),false);
  const reader=createThinToolView([],[],undefined,16,history,query,24576,[],true).tool;
  const result=await reader.execute('source',{history_index:1});
  assert.equal(JSON.parse(result.content[0].text).record.content,history[1].content);
  const selected=historyInlineSelection(history,'Please use m-2',true);
  assert.equal(selected.reason,'explicit_message_reference');
  assert.deepEqual([...selected.inline],[1]);
});


test('saved display accepts exactly the current issued result without a file or process',async()=>{
  const {savedResultTool,showName,projectWorkTools,workToolName}=await import('../src/capstone_agent/resources/native-work.mjs');
  const workCalculations=new Map(),tool=savedResultTool({workCalculations});
  const result_ref='result_'+'1'.repeat(32),variable='CAPSTONE_INPUT_2',sha256='a'.repeat(64);
  const body=JSON.stringify({schema:'sampled-series/2',sha256});
  const bound={request:'one',role:'result',route:'saved',result_ref,body,variable,selection:{input:variable},material:{sha256}};
  const menu=results=>projectWorkTools({tools:[{name:workToolName},tool]},()=>false,{},false,null,{},{results})
    .tools.find(t=>t.name===showName);
  assert.equal(menu([]),undefined);
  assert.equal(menu([{result_ref,show:showName}]),undefined);
  const issued={result_ref,available:true,show:showName};
  assert.deepEqual(menu([issued]).parameters.required,[]);
  assert.deepEqual(menu([issued,{...issued,result_ref:'result_'+'2'.repeat(32)}]).parameters.required,['result_ref']);
  for(const [edits,args] of [[{request:'two'},{}],[{route:'evaluate'},{}],[{role:'replacement'},{}],
    [{selection:{input:variable,fresh:true}},{}],[{material:{sha256:'b'.repeat(64)}},{}],
    [{},{fresh:true}],[{},{result_ref:'result_'+'2'.repeat(32)}]]){
    workCalculations.set('one',{...bound,...edits});
    await assert.rejects(tool.execute('one',args));
    assert.equal(workCalculations.size,0);
  }
  workCalculations.set('one',bound);
  const {content,details}=await tool.execute('one',{result_ref});
  assert.equal(content[0].text,body);
  assert.deepEqual(details.effects,['lookup']);
  await assert.rejects(tool.execute('one',{result_ref}));
});

test('closed opens disappear from both the active and deferred choices without mutating grants',async()=>{
  const {projectWorkTools,workToolName}=await import('../src/capstone_agent/resources/native-work.mjs');
  const opener='agent_resource_open',reader='agent_resource_read',loader='agent_tool_load';
  const field={type:'string',enum:['A','B']};
  const tools=[{name:workToolName},{name:opener,parameters:{properties:{resource_id:field}}},
    {name:reader,parameters:{properties:{resource_id:field}}},
    {name:loader,parameters:{properties:{names:{type:'array',items:{type:'string'}}}}}];
  const menu=(closedOpens,opened=[],loadable=[opener,reader])=>Object.fromEntries(
    projectWorkTools({tools},()=>false,{},false,null,{},
      {compact:true,materialCount:2,closedOpens,opened:new Set(opened),loadable})
      .tools.map(t=>[t.name,t.parameters?.properties]));
  // A closed action may be an unresolved request. Do not invent a binding.
  assert.deepEqual(menu(['B'])[opener].resource_id.enum,['A']);
  assert.deepEqual(menu(['A'])[opener].resource_id.enum,['B']);
  const both=menu(['A','B']);
  assert.equal(both[opener],undefined);
  assert.deepEqual(both[loader].names.items.enum,[reader]);
  assert.deepEqual(both[reader].resource_id.enum,['A','B']);
  assert.equal(menu(['A','B'],[],[opener])[loader],undefined);
  const staged=menu([],['A','B']);
  for(const name of [opener,reader,loader])assert.equal(staged[name],undefined);
  assert.deepEqual(menu([])[opener].resource_id.enum,['A','B']);
});

test('multiple opened inputs require a choice among the issued variables',async()=>{
  const {projectWorkTools,workToolName,seriesName}=await import('../src/capstone_agent/resources/native-work.mjs');
  const target='CAPSTONE_INPUT_2',variables=['CAPSTONE_INPUT_1',target];
  const tools=[{name:workToolName},{name:seriesName,parameters:{properties:{
    input:{type:'string'},scope_ref:{type:'string'},time_column:{type:'integer'},delivery:{type:'string'},
  }}}];
  const base={compact:true,materialCount:2,opened:new Set(['A','B']),variables,timestamped:true,indexed:true};
  const menu=state=>projectWorkTools({tools},()=>false,{},false,null,{},state)
    .tools.find(t=>t.name===seriesName).parameters;
  const offered=menu({...base,previousScope:{scope_ref:'issued',resource_id:'B',variable:target}});
  assert.deepEqual(offered.properties.input.enum,variables);
  assert.deepEqual(offered.properties.scope_ref.enum,['issued','current']);
  assert.deepEqual(offered.required,['scope_ref','input']);
  assert.equal(offered.properties.time_column,undefined);
  assert.deepEqual(menu(base).properties.input.enum,variables);
  assert.deepEqual(menu(base).required,['input']);
  assert.ok(menu({...base,timestamped:false}).properties.time_column);
  assert.deepEqual(tools[1].parameters.properties.input,{type:'string'});
});

test('a current bound choice keeps history available by index and defers phrase search until navigation',async()=>{
  const {projectWorkTools,workToolName}=await import('../src/capstone_agent/resources/native-work.mjs');
  const names=['guide','history_role','history_query','history_index','history_indexes','history_before'];
  const properties=Object.fromEntries(names.map(k=>[k,{type:'string'}]));
  const tools=[{name:workToolName},{name:'agent_runtime_tools',parameters:{type:'object',properties}}];
  const choice={scope_ref:'offered',resource_id:'new'};
  const menu=extra=>projectWorkTools({tools},()=>false,{},false,null,{},
    {compact:true,history:4,previousScope:choice,...extra}).tools
      .find(t=>t.name==='agent_runtime_tools').parameters.properties;
  assert.deepEqual(Object.keys(menu({})),names.filter(n=>n!=='history_query'));
  assert.deepEqual(menu({indexed:true}),properties);
  assert.deepEqual(menu({previousScope:null}),properties);
  assert.deepEqual(menu({compact:false}),properties);
  assert.deepEqual(Object.keys(menu({history:0})),['guide']);
  assert.deepEqual(Object.keys(properties),names);
});
