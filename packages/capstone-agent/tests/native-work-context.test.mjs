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
