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
