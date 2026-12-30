import assert from 'node:assert/strict';
import test from 'node:test';
import {installWorkLoop} from '../src/capstone_agent/resources/native-work.mjs';

const instruction='Explain the previous wording without fetching anything.';
async function decision(active,gatewayPriorVisible=false,session_work){
  const agent={};
  installWorkLoop({agent},{
    request:async()=>({action:'model',session_work,view:{
      instruction,reason:'instruction',eligible_refs:[],index:{},observations:{},decision_need:{pending:[],new:[]},
    }}),
    steering:{workPending:()=>false},activeTools:()=>active,
    gatewayTools:{data_gateway_read:{}},gatewayPriorVisible,
    gatewayKnowledge:{prior:'advisory-marker',catalog_revision:'r1'},
    gatewayOnDemandContext:[{path:'gateway-contract-context',content:'contract-marker'}],
  });
  return (await agent.transformContext([])).flatMap(message=>message.content.map(item=>item.text));
}

test('silent decisions offer direct replies and keep the user instruction last',async()=>{
  for(const tools of [[],['bash']]){
    const text=await decision(tools);
    assert.equal(text.at(-1),instruction);
    assert.match(text.at(-2),/Answer directly in <capstone-answer>/);
    assert.doesNotMatch(text.join(' '),/advisory-marker|contract-marker/);
  }
});

test('a guessed worker tool rejects the whole planning batch before work selection',async()=>{
  const agent={},operations=[];
  const planner={enabled:true,brief:()=>'untrusted worker text',correction:()=>'plan independent work'};
  installWorkLoop({agent},{
    request:async op=>{
      operations.push(op);
      return {action:'model',view:{instruction,reason:'instruction',eligible_refs:[],index:{},observations:{},
        capabilities:{worker_only:'not-for-planner'},decision_need:{pending:[],new:[]}}};
    },
    steering:{workPending:()=>false},planner,
    prepare:()=>assert.fail('no preparation for rejected batches'),
  });
  const text=(await agent.transformContext([])).flatMap(m=>m.content.map(item=>item.text));
  assert.equal(text.at(-1),instruction);
  assert.equal(text.at(-2),planner.brief());
  assert.doesNotMatch(text.join(' '),/not-for-planner/);
  planner.offered=new Set(['agent_research_plan']);
  const content=['agent_research_plan','agent_tool_load'].map(name=>({type:'toolCall',name,arguments:{}}));
  const message={content};
  const before=operations.slice();
  for(const toolCall of content){
    const response=await agent.beforeToolCall({assistantMessage:message,toolCall});
    assert.equal(response.block,true);
    assert.match(response.reason,/plan independent work/);
    assert.doesNotMatch(response.reason,/untrusted worker text/);
  }
  assert.deepEqual(operations,before);
  await agent.shouldStopAfterTurn({message,toolResults:[]});
  assert.deepEqual(operations.slice(before.length),['invalid']);
});

test('session history keeps the current retrieval limits and the option to answer directly',async()=>{
  const text=await decision([],false,[{outcome:'complete'}]);
  assert.equal(text.at(-1),instruction);
  assert.match(text.at(-2),/Explain or rewrite existing material directly/);
  assert.match(text.at(-2),/only if authorized/);
  assert.doesNotMatch(text.join(' '),/advisory-marker|contract-marker/);
});

test('active or preselected gateways project one advisory prior per decision',async()=>{
  for(const visible of [false,true]){
    const text=(await decision(['data_gateway_read'],visible)).join(' ');
    assert.equal(text.match(/advisory-marker/g)?.length,1);
    assert.equal(text.match(/contract-marker/g)?.length,1);
    assert.match(text,/"authority_evidence":false/);
  }
  const beforeLoad=(await decision([],true)).join(' ');
  assert.equal(beforeLoad.match(/advisory-marker/g)?.length,1);
  assert.doesNotMatch(beforeLoad,/contract-marker/);
});

test('projectWorkTools removes opened resource_id even when compact is false',async()=>{
  const {projectWorkTools}=await import('../src/capstone_agent/resources/native-work.mjs');
  const ctx={tools:[
    {name:'agent_work',parameters:{type:'object',properties:{decision:{type:'string'}}}},
    {name:'agent_resource_open',description:'Open one file.',parameters:{type:'object',properties:{resource_id:{type:'string',enum:['r1','r2']}}}},
  ]};
  const out=projectWorkTools(ctx,()=>false,{},false,new Map(),{},{compact:false,opened:new Set(['r1']),materialCount:2});
  const openTool=out.tools.find(t=>t.name==='agent_resource_open');
  assert.deepEqual(openTool.parameters.properties.resource_id.enum,['r2']);
  assert.match(openTool.description,/already-opened files are omitted/);
});

test('automaticContinuation accepts paused job when background_running is true',async()=>{
  const {automaticContinuation}=await import('../src/capstone_agent/resources/observed-action.mjs');
  const source={
    status:'partial',
    data:{job_id:'job-p1',state:'paused',background_running:true},
    provenance:{next_actions:[{tool:'get_job',arguments:{job_id:'job-p1',wait_seconds:15}}]},
  };
  const next=automaticContinuation(source,name=>'data_gateway_'+name,{job:true});
  assert.equal(next?.name,'data_gateway_get_job');
  assert.deepEqual(next?.args,{job_id:'job-p1',wait_seconds:15});
  const stopped=automaticContinuation({...source,data:{job_id:'job-p1',state:'paused',background_running:false}},name=>'data_gateway_'+name,{job:true});
  assert.equal(stopped,null);
});

test('projectWorkTools hides agent_work on replan unless an exclusive handle is active',async()=>{
  const {projectWorkTools}=await import('../src/capstone_agent/resources/native-work.mjs');
  const makeCtx=()=>({tools:[
    {name:'agent_work',parameters:{type:'object',properties:{
      deliver:{type:'string'},basis:{type:'array'},
      findings:{type:'array',items:{type:'object',required:['refs'],properties:{text:{type:'string'},refs:{type:'array'}}}},
      questions:{type:'array'},addresses:{type:'array'},decision:{type:'string'},reader:{type:'object'},
    }}},
    {name:'read',parameters:{type:'object',properties:{path:{type:'string'}}}},
  ]});
  const hidden=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,recoveryStage:'replan',indexed:1,hasBasis:true});
  assert.equal(hidden.tools.some(t=>t.name==='agent_work'),false);
  const keptDeferred=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,recoveryStage:'replan',deferred:true,indexed:1,hasBasis:true});
  assert.equal(keptDeferred.tools.some(t=>t.name==='agent_work'),true);
  const keptAdvance=projectWorkTools(makeCtx(),()=>false,{n1:{tool:'poll'}},false,new Map(),{},{compact:true,recoveryStage:'replan',indexed:1,hasBasis:true});
  assert.equal(keptAdvance.tools.some(t=>t.name==='agent_work'),true);
});

test('projectWorkTools hides agent_work for deferResearchDisabled after turn 0 unless exclusive handle exists',async()=>{
  const {projectWorkTools}=await import('../src/capstone_agent/resources/native-work.mjs');
  const makeCtx=()=>({tools:[
    {name:'agent_work',parameters:{type:'object',properties:{
      deliver:{type:'string'},basis:{type:'array'},
      findings:{type:'array',items:{type:'object',required:['refs'],properties:{text:{type:'string'},refs:{type:'array'}}}},
      questions:{type:'array'},addresses:{type:'array'},decision:{type:'string'},reader:{type:'object'},
    }}},
    {name:'read',parameters:{type:'object',properties:{path:{type:'string'}}}},
  ]});
  // Turn 0 keeps agent_work but prunes questions/addresses/reader.
  const turn0=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,deferResearchDisabled:true,indexed:0,hasBasis:false});
  const wt0=turn0.tools.find(t=>t.name==='agent_work');
  assert.ok(wt0);
  for(const k of ['questions','addresses','reader'])assert.equal(k in wt0.parameters.properties,false);
  // Turn 1+ hides agent_work when no exclusive handle exists.
  const turn1=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,deferResearchDisabled:true,indexed:1,hasBasis:true});
  assert.equal(turn1.tools.some(t=>t.name==='agent_work'),false);
  // Restored when deferred focus or recheck appears.
  const restoredDeferred=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,deferResearchDisabled:true,indexed:1,deferred:true,hasBasis:true});
  assert.equal(restoredDeferred.tools.some(t=>t.name==='agent_work'),true);
  const restoredRecheck=projectWorkTools(makeCtx(),()=>false,{},false,new Map(),{},{compact:true,deferResearchDisabled:true,indexed:1,recheck:{},hasBasis:true});
  assert.equal(restoredRecheck.tools.some(t=>t.name==='agent_work'),true);
});

test('projectWorkTools strips planning-only keys when already planned without exclusive handle',async()=>{
  const {projectWorkTools}=await import('../src/capstone_agent/resources/native-work.mjs');
  const ctx={tools:[
    {name:'agent_work',parameters:{type:'object',properties:{
      deliver:{type:'string'},basis:{type:'array'},
      findings:{type:'array',items:{type:'object',required:['refs'],properties:{text:{type:'string'},refs:{type:'array'}}}},
      questions:{type:'array'},addresses:{type:'array'},decision:{type:'string'},reader:{type:'object'},
    }}},
  ]};
  const out=projectWorkTools(ctx,()=>false,{},false,new Map(),{},{compact:true,planned:true,indexed:1,hasBasis:true});
  const wt=out.tools.find(t=>t.name==='agent_work');
  assert.ok(wt);
  for(const k of ['questions','addresses','decision','reader'])assert.equal(k in wt.parameters.properties,false);
  assert.ok('deliver' in wt.parameters.properties);
});

test('projectWorkTools rewrites agent_tool_search and agent_runtime_tools guidance when agent_tool_load is hidden',async()=>{
  const {projectWorkTools}=await import('../src/capstone_agent/resources/native-work.mjs');
  const ctx={tools:[
    {name:'agent_work',parameters:{type:'object',properties:{deliver:{type:'string'}}}},
    {name:'agent_tool_load',parameters:{type:'object',properties:{names:{type:'array',items:{type:'string'}}}}},
    {name:'agent_tool_search',parameters:{type:'object',properties:{
      query:{type:'string'},
      exact_contract:{type:'boolean',description:'Inspect an exact contract without activating the tool. For a tool you intend to execute, agent_tool_load already obtains its exact schema.'},
    }}},
    {name:'agent_runtime_tools',description:'Read selected indexed history or list authorized native tools. Use agent_tool_load to activate a listed tool.',parameters:{type:'object',properties:{guide:{type:'boolean'}}}},
  ]};
  const out=projectWorkTools(ctx,()=>false,{},false,new Map(),{},{compact:true,published:false,catalogSearched:false,loadable:[]});
  assert.equal(out.tools.some(t=>t.name==='agent_tool_load'),false);
  const search=out.tools.find(t=>t.name==='agent_tool_search');
  assert.match(search.parameters.properties.exact_contract.description,/unlocks on the next turn after search/);
  assert.doesNotMatch(search.parameters.properties.exact_contract.description,/already obtains its exact schema/);
  const rt=out.tools.find(t=>t.name==='agent_runtime_tools');
  assert.match(rt.description,/Search business tools with agent_tool_search first/);
  assert.doesNotMatch(rt.description,/Use agent_tool_load to activate a listed tool/);
});

test('capability and agent_tool_load repair briefs omit answerViewHint and transformContext activates gateway context after search',async()=>{
  // 1. capability brief after agent_tool_search (not loaded yet) injects gatewayOnDemand & gatewayPrior and omits answerViewHint
  const agentSearch={};
  installWorkLoop({agent:agentSearch},{
    request:async()=>({action:'model',view:{
      instruction:'Fetch metric series',reason:'capability',eligible_refs:['t1_0'],
      index:{t1_0:{tool:'agent_tool_search',status:'ok'}},
      observations:{t1_0:{tool:'agent_tool_search',status:'ok',ref:'c1'}},
      grants:[],
      decision_need:{pending:[],new:['t1_0'],capabilities:['t1_0']},
    }}),
    steering:{workPending:()=>false},activeTools:()=>[],
    gatewayTools:{data_gateway_read:{}},gatewayPriorVisible:false,
    gatewayKnowledge:{prior:'advisory-marker',catalog_revision:'r1'},
    gatewayOnDemandContext:[{path:'gateway-contract-context',content:'contract-marker'}],
  });
  const searchTexts=(await agentSearch.transformContext([])).flatMap(m=>m.content.map(i=>i.text));
  assert.match(searchTexts.join(' '),/advisory-marker/);
  assert.match(searchTexts.join(' '),/contract-marker/);
  assert.match(searchTexts.at(-2),/NOT active yet/);
  assert.match(searchTexts.at(-2),/agent_tool_load/);
  assert.doesNotMatch(searchTexts.at(-2),/capstone-answer-view\/1/);

  // 2. capability brief after agent_tool_load also omits answerViewHint
  const agentLoad={};
  installWorkLoop({agent:agentLoad},{
    request:async()=>({action:'model',view:{
      instruction:'Fetch metric series',reason:'capability',eligible_refs:['t2_0'],
      index:{t2_0:{tool:'agent_tool_load',status:'ok'}},
      observations:{t2_0:{tool:'agent_tool_load',status:'ok',ref:'c2'}},
      grants:[],
      decision_need:{pending:[],new:['t2_0'],capabilities:['t2_0']},
    }}),
    steering:{workPending:()=>false},activeTools:()=>['data_gateway_read'],
    gatewayTools:{data_gateway_read:{}},gatewayPriorVisible:false,
  });
  const loadTexts=(await agentLoad.transformContext([])).flatMap(m=>m.content.map(i=>i.text));
  assert.match(loadTexts.at(-2),/Activated tool contracts are now available/);
  assert.doesNotMatch(loadTexts.at(-2),/capstone-answer-view\/1/);

  // 3. repair brief for hidden agent_tool_load diagnostic directs agent_tool_search without exact_contract
  const agentRepair={};
  installWorkLoop({agent:agentRepair},{
    request:async()=>({action:'model',view:{
      instruction:'Fetch metric series',reason:'repair',
      diagnostic:'Validation failed for tool "agent_tool_load": names required',
      eligible_refs:[],index:{},observations:{},
      decision_need:{pending:[],new:[]},
    }}),
    steering:{workPending:()=>false},activeTools:()=>[],
    gatewayTools:{data_gateway_read:{}},gatewayPriorVisible:false,
  });
  const repairTexts=(await agentRepair.transformContext([])).flatMap(m=>m.content.map(i=>i.text));
  assert.match(repairTexts.at(-2),/agent_tool_search\(\{query:"\.\.\."\}\)/);
  assert.match(repairTexts.at(-2),/omit exact_contract/);
});
