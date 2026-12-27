/** Replay model-checker witnesses and Lean decisions against the deployed reducer. */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {projectResearchMenu} from '../../packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs';
import {planningBatchAllowed} from '../../packages/capstone-agent/src/capstone_agent/resources/native-work.mjs';
import {compositionSelection,gatewayUseLedger} from '../../packages/capstone-agent/src/capstone_agent/resources/gateway-tool-use.mjs';
import {reduceEnterpriseGraph,graphReadyForSuccess} from '../../packages/capstone-agent/src/capstone_agent/resources/enterprise-graph-state.mjs';

const limits={maxNodes:6,maxItems:12,maxText:512,maxExecutions:8,snapshotBytes:500000,publicBytes:100000};
const owner={thread_id:'t',work_id:'w',research_id:'r',goal_revision:1};
const context={owner,attempt_id:'test',sources:[{ref:'source',revision:'v1'}],receipts:[],products:[]};
const node=(id,depends_on=[])=>({id,purpose:id,questions:[id],checks:[],depends_on,expected_outputs:[id],
  mode:'execute',execution:'delegated',instruction:id,source_refs:['source'],
  outputs:[{slot:'slot',kind:'observation',description:id}],inputs:[]});
const apply=(s,op,input,host=context,bounds=limits)=>reduceEnterpriseGraph(s,op,input,host,bounds).state;
const begin=(s,id)=>apply(s,'start',{step_id:id});
const action=(s,id)=>s.node_states[id].execute_action_id;
const settle=(s,id,status)=>apply(s,'execution_settled',{action_id:action(s,id),status});
function succeed(s,id){
  const action_id=action(s,id), ref='obs-'+id;
  const executed=settle(s,id,'completed');
  const recorded=apply(executed,'record',{action_id,outcome:'completed',limitations:[],
    outputs:[{slot:'slot',observation_refs:[ref],artifact_refs:[],summary:id,scope:id}]},
    {...context,receipts:[{owner,action_id,attempt_id:'test',ref,status:'completed'}]});
  return apply(recorded,'assess',{action_id:recorded.node_states[id].assess_action_id,
    outcome:'success',checks:[],summary:id});
}
function initial(){
  const plan=apply(null,'plan',{goal:'test',output_mode:'text',nodes:[node('P'),node('A',['P']),node('B')],
    source_refs:['source']});
  return begin(begin(succeed(begin(plan,'P'),'P'),'A'),'B');
}
const running=initial(),original=action(running,'A');
const selection={reason:'Interrupted',retry_action_ids:[original]};
const failed=settle(running,'A','failed');
const retry=s=>apply(s,'retry',selection);

function decision(name,args){
  if(name==='planning'){
    const selected=new Set(['plan','align']);
    return planningBatchAllowed(args.map((yes,i)=>({name:yes?(i%2?'plan':'align'):'unoffered'})),selected);
  }
  if(name==='review'){
    const [opened,isolated,active,review,retry,finish,revise]=args;
    const names=['agent_research_read',...(finish?['agent_research_finish']:[]),...(revise?['agent_research_revise']:[])];
    const menu=projectResearchMenu({tools:names.map(name=>({name}))},{opened,isolated,review,
      phase:active?'active':'idle',retryActionIds:retry?['failed']:[]});
    return !menu.tools.some(tool=>tool.name==='agent_research_read');
  }
  if(name==='receipt'){
    const [child,parentIssued,childIssued]=args;
    const parent={workRuntime:{},workRevision:1,workReceipts:new Set(parentIssued?['id']:[])};
    const worker={...parent};
    if(childIssued)gatewayUseLedger(worker).record('read','id',{reference:{sha256:'example'}});
    return compositionSelection(child?worker:parent,child?{execution_revision:2}:undefined)().receipts.has('id');
  }
  if(name==='ready'){
    const [success,current,known,drained]=args;
    const state=succeed(success?succeed(running,'A'):failed,'B');
    if(!current)state.node_states.B.applicability='stale';
    if(!known)state.executions.push({settled_status:'unknown'});
    return graphReadyForSuccess(state,!drained);
  }
  assert.equal(name,'retry');
  const [confirmed,exact,sources,stable,budget]=args;
  let s=confirmed?failed:settle(running,'A','unknown');
  if(!stable)s=apply(s,'revise',{reason:'Changed upstream basis',nodes:s.nodes,rerun:[{step_id:'P',
    reason:{kind:'source_changed',refs:['source']},supersedes:s.node_states.P.output_bindings.map(b=>b.result_ref)}]});
  try{
    const next=apply(s,'retry',{...selection,retry_action_ids:exact?[original]:['action:stale']},
      sources?context:{...context,sources:[]},budget?limits:{...limits,maxExecutions:s.executions.length});
    return next.node_states.A.execution_revision===2;
  }catch(error){
    if(!['invalid_enterprise_cycle','research_capacity_exceeded'].includes(error.code))throw error;
    return false;
  }
}

function replay(fault,trace){
  const pre=trace.at(-2),post=trace.at(-1);
  let state=pre.original==='unknown'?settle(running,'A','unknown'):failed;
  if(pre.sibling)state=succeed(state,'B');
  if(fault==='unconfirmed'){
    assert.equal(pre.original,'unknown');
    assert.throws(()=>retry(state),/confirmed failed/);
  }else if(['premature','skip_failed'].includes(fault)){
    assert.ok(post.reviewed);
    assert.equal(graphReadyForSuccess(state,false),false);
  }else{
    const next=retry(state);
    assert.equal(next.node_states.A.execution_revision,2);
    assert.deepEqual(next.executions,state.executions);
    if(fault==='lose_sibling'){
      assert.ok(pre.sibling&&!post.sibling);
      assert.deepEqual(next.node_states.B,state.node_states.B);
      return;
    }
    const active=begin(next,'A');
    if(fault==='late'){
      assert.ok(post.evidence<post.revision);
      assert.throws(()=>apply(active,'execution_settled',{action_id:original,status:'completed'}),/current node/);
    }else if(fault==='replay'){
      assert.ok(post.starts>post.revision);
      assert.throws(()=>retry(active),/current node/);
      assert.deepEqual(begin(active,'A').executions,active.executions);
    }else{
      assert.equal(fault,'stuck');
      assert.equal(post.phase,'committed');
      // Re-dispatch from the acknowledged checkpoint, settle in either order.
      for(const order of [['A','B'],['B','A']]){
        let complete=active;
        for(const id of order)if(complete.node_states[id].phase==='executing')complete=succeed(complete,id);
        assert.ok(graphReadyForSuccess(complete,false));
      }
    }
  }
}

const {checks,traces}=JSON.parse(readFileSync(0,'utf8'));
if(checks){
  assert.equal(checks.length,192);
  assert.equal(planningBatchAllowed([],new Set()),false);
  for(const [name,args,expected] of checks)assert.equal(decision(name,args),expected,JSON.stringify([name,args]));
}
if(traces){
  assert.equal(Object.keys(traces).length,7);
  for(const [fault,trace] of Object.entries(traces))replay(fault,trace);
  console.log('Seven research recovery counterexamples checked against the graph reducer and delivery gate.');
}
