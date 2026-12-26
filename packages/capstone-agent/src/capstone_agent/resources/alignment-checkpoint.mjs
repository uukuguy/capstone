// Collaborative alignment mode: advisory workspace memory and one user checkpoint.
// Prior knowledge is a hint. It is never Authority evidence.
import {createHash} from 'node:crypto';

export const workspaceMemoryToolName='agent_workspace_memory';
export const alignmentToolNames=Object.freeze([workspaceMemoryToolName,'agent_align_checkpoint']);
const discoveryTools=new Set(['agent_tool_search','agent_tool_load','agent_runtime_tools','agent_workspace_memory']);
const IDENTIFIER=/^[a-z0-9_-]{1,32}$/;
const CONTROL=/[\u0000-\u001f\u007f-\u009f]/;
const MEMORY_BYTES=8192;
const reply=(value,isError=false)=>({isError,content:[{type:'text',text:JSON.stringify(value)}]});
const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);

function clean(value,name,max,min=1){
  if(typeof value!=='string')throw new Error(`${name} must be text`);
  const text=value.trim();
  if(text.length<min||text.length>max||CONTROL.test(text)||text.includes('```'))
    throw new Error(`${name} must be clean text of ${min} to ${max} characters`);
  return text;
}
function exactKeys(value,name,required,optional=[]){
  if(!object(value)||required.some(key=>!Object.hasOwn(value,key))||Object.keys(value).some(key=>![...required,...optional].includes(key)))
    throw new Error(`${name} has unexpected fields`);
}
function identifier(value,name){
  if(typeof value!=='string'||!IDENTIFIER.test(value))throw new Error(`${name} is invalid`);
  return value;
}

export function checkedCheckpointArguments(args){
  exactKeys(args,'checkpoint',['reason','summary','decisions'],['confirmed_anchors','estimated_scope','remember_default']);
  if(!['ambiguity','cost_scope','gap_fallback'].includes(args.reason))throw new Error('reason is invalid');
  const payload={reason:args.reason,summary:clean(args.summary,'summary',180,10)};
  const anchors=args.confirmed_anchors??[];
  if(!Array.isArray(anchors)||anchors.length>6)throw new Error('confirmed_anchors must have at most 6 items');
  payload.confirmed_anchors=anchors.map(item=>{
    exactKeys(item,'anchor',['label','value'],['source_ref']);
    return {label:clean(item.label,'anchor label',20),value:clean(item.value,'anchor value',60),
      ...(item.source_ref===undefined?{}:{source_ref:clean(item.source_ref,'source_ref',128)})};
  });
  if(args.estimated_scope!==undefined)payload.estimated_scope=clean(args.estimated_scope,'estimated_scope',80);
  if(!Array.isArray(args.decisions)||args.decisions.length<1||args.decisions.length>3)
    throw new Error('decisions must have 1 to 3 items');
  const decisionIds=new Set();
  payload.decisions=args.decisions.map(item=>{
    exactKeys(item,'decision',['id','title','options'],['multi_select','recommended']);
    const id=identifier(item.id,'decision id');
    if(decisionIds.has(id))throw new Error('decision ids must be unique');
    decisionIds.add(id);
    if(item.multi_select!==undefined&&typeof item.multi_select!=='boolean')throw new Error('multi_select must be a boolean');
    if(!Array.isArray(item.options)||item.options.length<2||item.options.length>5)throw new Error('each decision needs 2 to 5 options');
    const options=item.options.map(option=>{
      exactKeys(option,'option',['id','label'],['hint']);
      return {id:identifier(option.id,'option id'),label:clean(option.label,'option label',40),
        ...(option.hint===undefined?{}:{hint:clean(option.hint,'option hint',80)})};
    });
    if(new Set(options.map(option=>option.id)).size!==options.length)throw new Error('option ids must be unique');
    const recommended=item.recommended===undefined?[]:item.recommended;
    if(!Array.isArray(recommended)||recommended.length>5
        ||new Set(recommended).size!==recommended.length
        ||recommended.some(rec=>!options.some(option=>option.id===rec)))
      throw new Error('recommended must name existing options');
    if(item.multi_select!==true&&recommended.length>1)throw new Error('a single choice permits at most one recommended option');
    return {id,title:clean(item.title,'decision title',40),multi_select:item.multi_select===true,
      recommended:[...recommended],options};
  });
  if(args.remember_default!==undefined&&typeof args.remember_default!=='boolean')throw new Error('remember_default must be a boolean');
  payload.remember_default=false;
  return payload;
}

export function checkpointMarkdown(payload){
  const lines=payload.decisions.map(decision=>{
    const labels=decision.recommended.map(id=>decision.options.find(option=>option.id===id).label);
    return labels.length?`- ${decision.title}（建议选「${labels.join('、')}」）`:`- ${decision.title}`;
  });
  return `**需要确认方向**：${payload.summary}\n\n${lines.join('\n')}\n\n请明确选择，或在输入框补充要求。等待期间不会自动选择。\n\n`
    +'```capstone-alignment-checkpoint\n'+JSON.stringify(payload)+'\n```';
}

function tokens(text){
  const lowered=String(text??'').toLowerCase(),out=new Set();
  for(const match of lowered.matchAll(/[a-z0-9]+/g))if(match[0].length>=2)out.add(match[0]);
  for(const match of lowered.matchAll(/[\u4e00-\u9fff]+/g))
    for(let index=0;index<match[0].length-1;index++)out.add(match[0].slice(index,index+2));
  return out;
}
const overlap=(query,text)=>{let count=0;for(const token of tokens(text))if(query.has(token))count++;return count;};
const nodeView=node=>({id:node.id,kind:node.kind,label:node.label,
  ...(node.type_label?{type_label:node.type_label}:{}),...(node.unit?{unit:node.unit}:{}),
  ...(Array.isArray(node.identity)?{identity:node.identity}:{}),
  ...(node.description?{description:String(node.description).slice(0,160)}:{}),confirmed:!node.candidate});
const cardView=card=>({card_id:card.card_id,intent_summary:card.intent_summary,decisions:card.decisions,
  anchors:card.anchors,hit_count:card.hit_count??0});
const recipeView=recipe=>({id:recipe.id,kind:'recipe',title:recipe.title,tool:recipe.tool,
  entity_anchors:recipe.entity_anchors??[],metric_bindings:recipe.metric_bindings??[],
  parameter_template:recipe.parameter_template??{},hit_count:recipe.hit_count??1,
  pinned:Boolean(recipe.pinned),status:recipe.status??'active',
  ...(recipe.user_note?{user_note:recipe.user_note}:{})});
const quirkView=quirk=>({id:quirk.id,kind:'quirk',quirk_type:quirk.quirk_type,target:quirk.target,
  title:quirk.title,summary:quirk.summary,tool:quirk.tool,status:quirk.status??'active',
  ...(quirk.user_note?{user_note:quirk.user_note}:{})});
function bounded(base,matches){
  const build=list=>({...base,matches:list,...(list.length<matches.length?{truncated:true}:{})});
  const kept=[...matches];
  while(kept.length&&Buffer.byteLength(JSON.stringify(build(kept)))>MEMORY_BYTES)kept.pop();
  return build(kept);
}

function memoryTool(config){
  const base={advisory_prior_knowledge:true,authority_evidence:false,
    note:'Workspace instance hints only (recipes, quirks, cards, map). Verify current values through the gateway.'};
  return {name:'agent_workspace_memory',label:'Look up workspace memory',
    description:'Look up what this workspace already learned for this gateway instance: verified query recipes, data quirks/pitfalls, objects, metrics, relations and confirmed alignment cards. Local and instant. Results are advisory hints, not evidence.',
    parameters:{type:'object',additionalProperties:false,required:['operation'],properties:{
      operation:{type:'string',enum:['search','neighbors']},
      query:{type:'string',minLength:1,maxLength:120},
      kind:{type:'string',enum:['object','metric','object_type','card','recipe','quirk','all']},
      node_id:{type:'string',minLength:1,maxLength:256},
      limit:{type:'integer',minimum:1,maximum:20}}},
    async execute(_callId,args){
      const snapshot=config.gatewayKnowledge?.snapshot??config.alignment?.snapshot??{nodes:[],edges:[],cards:[],recipes:[],quirks:[]};
      if(!object(args)||Object.keys(args).some(key=>!['operation','query','kind','node_id','limit'].includes(key)))
        return reply({code:'memory_arguments_invalid'},true);
      const limit=args.limit===undefined?8:args.limit;
      if(!Number.isInteger(limit)||limit<1||limit>20)return reply({code:'memory_arguments_invalid'},true);
      if(args.operation==='neighbors'){
        if(typeof args.node_id!=='string'||!args.node_id)return reply({code:'memory_arguments_invalid',message:'node_id is required'},true);
        const byId=new Map((snapshot.nodes??[]).map(node=>[node.id,node]));
        const related=[];
        for(const edge of snapshot.edges??[]){
          const other=edge.source===args.node_id?edge.target:edge.target===args.node_id?edge.source:undefined;
          if(other&&byId.has(other))related.push({relation:edge.relation??edge.kind,...nodeView(byId.get(other))});
        }
        return reply(bounded({...base,operation:'neighbors',node_id:args.node_id},related.slice(0,limit)));
      }
      if(args.operation!=='search'||typeof args.query!=='string'||!args.query.trim())
        return reply({code:'memory_arguments_invalid',message:'query is required for search'},true);
      const query=tokens(args.query),kind=args.kind??'all',found=[];
      if(!['card','recipe','quirk'].includes(kind))for(const node of snapshot.nodes??[]){
        if(kind!=='all'&&node.kind!==kind)continue;
        const score=3*overlap(query,node.label)+overlap(query,[node.type_label,node.unit,node.description,...(Array.isArray(node.identity)?node.identity:[])].join(' '));
        if(score)found.push([score*(node.candidate?1:1.5),nodeView(node)]);
      }
      if(kind==='card'||kind==='all')for(const card of snapshot.cards??[]){
        const text=[card.intent_summary,...(card.decisions??[]).flatMap(item=>[item.title,...(item.choice_labels??[])]),...(card.anchors??[]).flatMap(item=>[item.label,item.value])].join(' ');
        const score=overlap(query,text);
        if(score)found.push([score,{kind:'card',...cardView(card)}]);
      }
      if(kind==='recipe'||kind==='all')for(const recipe of snapshot.recipes??[]){
        const text=[recipe.title,recipe.tool,recipe.user_note??'',
          ...(recipe.entity_anchors??[]).flatMap(a=>[a.label,a.object_id]),
          ...(recipe.metric_bindings??[]).flatMap(m=>[m.label,m.measurement_id])].join(' ');
        const score=overlap(query,text);
        if(score)found.push([score*(recipe.pinned?2:1.5)*(recipe.status==='needs_revalidation'?0.6:1),recipeView(recipe)]);
      }
      if(kind==='quirk'||kind==='all')for(const quirk of snapshot.quirks??[]){
        const text=[quirk.title,quirk.summary,quirk.target,quirk.tool,quirk.user_note??''].join(' ');
        const score=overlap(query,text);
        if(score)found.push([score*(quirk.pinned?1.5:1.1),quirkView(quirk)]);
      }
      found.sort((a,b)=>b[0]-a[0]);
      return reply(bounded({...base,operation:'search',query:args.query},found.slice(0,limit).map(item=>item[1])));
    }};
}

function checkpointTool(config,state){
  return {name:'agent_align_checkpoint',label:'Confirm direction with the user',
    description:'Ask once when materially different options remain after verification, or a costly scope requires consent. Supply concrete options. Recommend only with a verified basis. Omit recommended if no option is preferable. A spelling variation or unavailable source alone does not require a choice.',
    parameters:{type:'object',additionalProperties:false,required:['reason','summary','decisions'],properties:{
      reason:{type:'string',enum:['ambiguity','cost_scope','gap_fallback']},
      summary:{type:'string',minLength:10,maxLength:180},
      confirmed_anchors:{type:'array',maxItems:6,items:{type:'object',additionalProperties:false,required:['label','value'],
        properties:{label:{type:'string',minLength:1,maxLength:20},value:{type:'string',minLength:1,maxLength:60},source_ref:{type:'string',minLength:1,maxLength:128}}}},
      estimated_scope:{type:'string',minLength:1,maxLength:80},
      decisions:{type:'array',minItems:1,maxItems:3,items:{type:'object',additionalProperties:false,required:['id','title','options'],properties:{
        id:{type:'string',pattern:'^[a-z0-9_-]{1,32}$'},title:{type:'string',minLength:1,maxLength:40},multi_select:{type:'boolean'},
        recommended:{type:'array',minItems:0,maxItems:5,items:{type:'string',pattern:'^[a-z0-9_-]{1,32}$'}},
        options:{type:'array',minItems:2,maxItems:5,items:{type:'object',additionalProperties:false,required:['id','label'],
          properties:{id:{type:'string',pattern:'^[a-z0-9_-]{1,32}$'},label:{type:'string',minLength:1,maxLength:40},hint:{type:'string',minLength:1,maxLength:80}}}}}}},
      remember_default:{type:'boolean'}}},
    async execute(callId,args){
      if(state.committed)
        return reply({code:'checkpoint_already_shown',message:'A checkpoint was already shown in this task. Wait for the user to choose.'},true);
      if(config.alignment.response?.decisions?.length&&args?.reason!=='gap_fallback')
        return reply({code:'checkpoint_not_allowed',message:'The user already confirmed a direction for this task. Continue with it. Ask again only for a new catalog gap, with reason gap_fallback.'},true);
      let payload;
      try{payload=checkedCheckpointArguments(args);}
      catch(error){return reply({code:'checkpoint_invalid',message:String(error.message)},true);}
      const question={schema:'capstone-alignment-checkpoint/2',source_attempt_id:config.alignment.attemptId,...payload};
      const checkpointId='acp_'+createHash('sha256')
        .update(JSON.stringify([config.taskId,callId,question])).digest('hex').slice(0,20);
      const checkpoint={...question,checkpoint_id:checkpointId};
      state.committed={outcome:'needs_alignment',summary:checkpointMarkdown(checkpoint),checkpoint};
      return {content:[{type:'text',text:'Checkpoint shown to the user. Stop now.'}],
        details:{ok:true,result:{delivery:state.committed}},terminate:true};
    }};
}

const registry=new WeakMap();
/** One object per task alignment state, so shallow config copies share it. */
export function alignmentFor(config){
  if(!config?.alignment)return undefined;
  let value=registry.get(config.alignment);
  if(!value){
    const state={committed:undefined};
    value={tools:[memoryTool(config),checkpointTool(config,state)],delivery:()=>state.committed};
    registry.set(config.alignment,value);
  }
  return value;
}
const memoryRegistry=new WeakMap();
/** Read-only workspace instance memory for standard (non-aligned) tasks bound to a gateway. */
export function workspaceMemoryFor(config){
  if(!config?.gatewayKnowledge||config?.alignment)return undefined;
  let value=memoryRegistry.get(config.gatewayKnowledge);
  if(!value){
    value={tools:[memoryTool(config)]};
    memoryRegistry.set(config.gatewayKnowledge,value);
  }
  return value;
}
export const createAlignmentTools=alignmentFor;

const HINT='Several discovery steps have not reached data retrieval. If the direction depends on a user choice, consider one agent_align_checkpoint; otherwise proceed.';
/** Soft hint only. It never blocks a tool or forces a question. */
export function alignmentHintObserver(pi){
  let streak=0,hinted=false;
  pi.on('tool_result',event=>{
    if(event.toolName==='agent_align_checkpoint')return;
    if(!discoveryTools.has(event.toolName)&&event.isError!==true){streak=0;return;}
    streak++;
    if(streak>=4&&!hinted&&Array.isArray(event.content)){
      hinted=true;
      return {content:[...event.content,{type:'text',text:JSON.stringify({alignment_hint:HINT})}]};
    }
  });
}
