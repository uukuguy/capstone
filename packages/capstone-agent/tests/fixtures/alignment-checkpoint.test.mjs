import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {alignmentFor,alignmentHintObserver,checkedCheckpointArguments,checkpointMarkdown} from '../../src/capstone_agent/resources/alignment-checkpoint.mjs';

const snapshot={
  nodes:[
    {id:'n1',kind:'object',identity:['inst','substation','S001'],label:'千松坝站',type_label:'变电站'},
    {id:'n2',kind:'metric',identity:['inst','station','M1'],label:'有功功率',unit:'MW'},
    {id:'n3',kind:'object',label:'候选站',candidate:true,type_label:'变电站'},
  ],
  edges:[{source:'n1',target:'n2',kind:'metric',relation:'含指标'}],
  cards:[{card_id:'card_a',intent_summary:'千松坝站归属口径',decisions:[{title:'归属口径',choice_labels:['调度省网归属']}],anchors:[{label:'站',value:'千松坝站'}],hit_count:2}],
};
const config=(extra={})=>({taskId:'task-1',alignment:{mode:'aligned',attemptId:'attempt-1',prior:'',snapshot,response:null,...extra}});
const tools=value=>Object.fromEntries(alignmentFor(value).tools.map(tool=>[tool.name,tool]));
const parse=result=>JSON.parse(result.content[0].text);
const valid=(extra={})=>({reason:'ambiguity',summary:'已匹配千松坝站及两套口径，需要确认归属口径。',
  confirmed_anchors:[{label:'站',value:'千松坝站'}],estimated_scope:'1 省网 · 7 天',
  decisions:[{id:'scope',title:'归属口径',recommended:['dispatch'],
    options:[{id:'dispatch',label:'调度省网归属',hint:'国调常用'},{id:'admin',label:'行政省份归属'}]}],...extra});

test('standard config has no alignment object or tools',()=>{
  assert.equal(alignmentFor({taskId:'t'}),undefined);
  assert.equal(alignmentFor(undefined),undefined);
});

test('a shallow config copy shares tools and delivery with the original',async()=>{
  const original=config(),copy={...original};
  assert.equal(alignmentFor(copy),alignmentFor(original));
  const result=await tools(copy).agent_align_checkpoint.execute('call-1',valid());
  assert.notEqual(result.isError,true);
  assert.equal(alignmentFor(original).delivery().outcome,'needs_alignment');
});

test('checkpoint returns terminate with an exact fenced payload and a committed delivery',async()=>{
  const c=config(),result=await tools(c).agent_align_checkpoint.execute('call-1',valid());
  assert.equal(result.terminate,true);
  assert.equal(result.details.ok,true);
  const delivery=result.details.result.delivery;
  assert.deepEqual(alignmentFor(c).delivery(),delivery);
  assert.equal(delivery.outcome,'needs_alignment');
  assert.match(delivery.checkpoint.checkpoint_id,/^acp_[a-f0-9]{20}$/);
  assert.equal(delivery.checkpoint.source_attempt_id,'attempt-1');
  assert.equal(delivery.checkpoint.schema,'capstone-alignment-checkpoint/2');
  assert.equal(delivery.checkpoint.remember_default,false);
  const fence=/```capstone-alignment-checkpoint\n(.*)\n```$/s.exec(delivery.summary);
  assert.deepEqual(JSON.parse(fence[1]),delivery.checkpoint);
  assert.match(delivery.summary,/- 归属口径（建议选「调度省网归属」）/);
  assert.equal(checkpointMarkdown(delivery.checkpoint),delivery.summary);
});

test('a consequential choice can remain entirely neutral and never requests silent memory',async()=>{
  const c=config(),args=valid({remember_default:true});
  delete args.decisions[0].recommended;
  const result=await tools(c).agent_align_checkpoint.execute('manual',args);
  const {checkpoint,summary}=result.details.result.delivery;
  assert.deepEqual(checkpoint.decisions[0].recommended,[]);
  assert.equal(checkpoint.remember_default,false);
  assert.doesNotMatch(summary,/建议选|推荐/);
  assert.match(summary,/不会自动选择/);
});

test('only one checkpoint is allowed per task',async()=>{
  const c=config(),t=tools(c);
  assert.notEqual((await t.agent_align_checkpoint.execute('call-1',valid())).isError,true);
  const again=await t.agent_align_checkpoint.execute('call-2',valid({reason:'gap_fallback'}));
  assert.equal(again.isError,true);
  assert.equal(parse(again).code,'checkpoint_already_shown');
});

test('a written clarification grants no option and leaves unresolved choices available',async()=>{
  const response={checkpoint_id:'acp_'+'a'.repeat(20),decisions:[],note:'先解释两种口径的差异。'};
  const next=await tools(config({response})).agent_align_checkpoint.execute('call-1',valid());
  assert.equal(next.terminate,true);
});

test('a resumed task with a confirmed choice may ask again only for a catalog gap',async()=>{
  const response={checkpoint_id:'acp_'+'a'.repeat(20),decisions:[{decision_id:'scope',option_ids:['dispatch']}]};
  const denied=await tools(config({response})).agent_align_checkpoint.execute('call-1',valid());
  assert.equal(denied.isError,true);
  assert.equal(parse(denied).code,'checkpoint_not_allowed');
  assert.equal(alignmentFor(config({response})).delivery(),undefined);
  const gap=await tools(config({response})).agent_align_checkpoint.execute('call-2',valid({reason:'gap_fallback'}));
  assert.notEqual(gap.isError,true);
  assert.equal(gap.details.result.delivery.checkpoint.remember_default,false);
});

for(const [name,mutate] of [
  ['short summary',v=>({...v,summary:'太短'})],
  ['no decisions',v=>({...v,decisions:[]})],
  ['four decisions',v=>({...v,decisions:Array.from({length:4},(_,i)=>({...v.decisions[0],id:'d'+i}))})],
  ['one option',v=>({...v,decisions:[{...v.decisions[0],options:[v.decisions[0].options[0]]}]})],
  ['six options',v=>({...v,decisions:[{...v.decisions[0],options:Array.from({length:6},(_,i)=>({id:'o'+i,label:'选项'+i})),recommended:['o0']}]})],
  ['unknown recommended',v=>({...v,decisions:[{...v.decisions[0],recommended:['missing']}]})],
  ['two recommended in a single choice',v=>({...v,decisions:[{...v.decisions[0],recommended:['dispatch','admin']}]})],
  ['duplicate option ids',v=>({...v,decisions:[{...v.decisions[0],options:[{id:'a',label:'甲'},{id:'a',label:'乙'}],recommended:['a']}]})],
  ['bad id',v=>({...v,decisions:[{...v.decisions[0],id:'Bad Id'}]})],
  ['fence in text',v=>({...v,summary:'这里有 ``` 围栏，会破坏确认卡的格式。'})],
  ['unknown field',v=>({...v,extra:true})],
  ['bad reason',v=>({...v,reason:'curiosity'})],
  ['seven anchors',v=>({...v,confirmed_anchors:Array.from({length:7},(_,i)=>({label:'a'+i,value:'v'}))})],
]){
  test('checkpoint rejects '+name,async()=>{
    const c=config(),result=await tools(c).agent_align_checkpoint.execute('call-1',mutate(valid()));
    assert.equal(result.isError,true);
    assert.equal(parse(result).code,'checkpoint_invalid');
    assert.equal(alignmentFor(c).delivery(),undefined);
  });
}

test('multi select accepts several recommended options and keeps remember_default override',()=>{
  const payload=checkedCheckpointArguments(valid({remember_default:false,decisions:[{id:'scope',title:'范围',multi_select:true,
    recommended:['a','b'],options:[{id:'a',label:'甲'},{id:'b',label:'乙'},{id:'c',label:'丙'}]}]}));
  assert.equal(payload.decisions[0].multi_select,true);
  assert.equal(payload.remember_default,false);
});

test('workspace memory searches the snapshot, boosts confirmed nodes and labels results as advisory',async()=>{
  const memory=tools(config()).agent_workspace_memory;
  const found=parse(await memory.execute('m1',{operation:'search',query:'千松坝站 有功功率'}));
  assert.equal(found.advisory_prior_knowledge,true);
  assert.equal(found.authority_evidence,false);
  assert.deepEqual(found.matches.map(item=>item.label).slice(0,2),['千松坝站','有功功率']);
  const cards=parse(await memory.execute('m2',{operation:'search',query:'归属口径',kind:'card'}));
  assert.equal(cards.matches[0].card_id,'card_a');
  const metrics=parse(await memory.execute('m3',{operation:'search',query:'功率',kind:'metric'}));
  assert.deepEqual(metrics.matches.map(item=>item.id),['n2']);
  const near=parse(await memory.execute('m4',{operation:'neighbors',node_id:'n1'}));
  assert.deepEqual(near.matches.map(item=>[item.relation,item.id]),[['含指标','n2']]);
});

test('workspace memory rejects malformed calls and bounds its output',async()=>{
  const memory=tools(config()).agent_workspace_memory;
  for(const args of [{operation:'search'},{operation:'neighbors'},{operation:'search',query:'x y',limit:99},{operation:'drop'},{operation:'search',query:'站',extra:1}]){
    const result=await memory.execute('m',args);
    assert.equal(result.isError,true,JSON.stringify(args));
  }
  const many=Array.from({length:400},(_,i)=>({id:'n'+i,kind:'object',label:'变电站'+i,description:'说明'.repeat(60)}));
  const big=tools(config({snapshot:{nodes:many,edges:[],cards:[]}})).agent_workspace_memory;
  const result=await big.execute('m',{operation:'search',query:'变电站',limit:20});
  assert.ok(Buffer.byteLength(result.content[0].text)<=8192);
});

test('discovery streak adds one soft hint on the fourth result and never blocks',()=>{
  const handlers=[];
  alignmentHintObserver({on:(name,handler)=>{assert.equal(name,'tool_result');handlers.push(handler);}});
  const fire=(toolName,extra={})=>handlers[0]({toolName,content:[{type:'text',text:'x'}],...extra});
  assert.equal(fire('agent_tool_search'),undefined);
  assert.equal(fire('agent_tool_load'),undefined);
  assert.equal(fire('agent_runtime_tools'),undefined);
  const hinted=fire('agent_workspace_memory');
  assert.equal(hinted.content.length,2);
  assert.match(hinted.content[1].text,/alignment_hint/);
  assert.equal(hinted.isError,undefined);
  assert.equal(fire('agent_tool_search'),undefined);
  assert.equal(fire('agent_tool_search'),undefined);
});

test('a data tool resets the streak and errors count toward it',()=>{
  const handlers=[];
  alignmentHintObserver({on:(_name,handler)=>handlers.push(handler)});
  const fire=(toolName,extra={})=>handlers[0]({toolName,content:[{type:'text',text:'x'}],...extra});
  fire('agent_tool_search');fire('agent_tool_load');fire('agent_tool_search');
  assert.equal(fire('data_gateway_read'),undefined);
  fire('agent_tool_search');fire('agent_tool_load');fire('agent_tool_search');
  assert.match(fire('data_gateway_read',{isError:true}).content[1].text,/alignment_hint/);
});

test('thin initial context retains workspace-alignment-policy, alignment system directive, and skips graph wrap',()=>{
  const sdkSource=readFileSync(new URL('../../src/capstone_agent/resources/general-sdk.mjs',import.meta.url),'utf8');
  assert.match(sdkSource,/'selected-gateway-recovery','workspace-alignment-policy'\]\.includes\(file\.path\)/);
  assert.match(sdkSource,/'published-domain-tools','unavailable-domain-tools'/);
  assert.match(sdkSource,/config\.alignment\?\(config\.alignment\.response/);
  assert.match(sdkSource,/alignmentToolNames\.includes\(tool\.name\)/);
});
