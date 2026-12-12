import type {CopilotAction, CopilotReference, CopilotScene} from './copilot'
import type {EventEnvelope, ModelContextSnapshot, ResultProjection} from './threadProtocol'
import type {WorkRecord} from './threadWorkProtocol'
import type {DiagramNetworkView} from './types'

export type TaskScope = {
  threadId:string
  runId:string
  attemptId:string
}

const statusLabels=new Map([
  ['completed','已完成'],['failed','失败'],['cancelled','已取消'],['interrupted','已中断'],
  ['queued','排队中'],['running','执行中'],['blocked','已阻塞'],['waiting','等待中'],
  ['created','已创建'],['accepted','已接收'],['committing','正在保存'],
])

export function taskScene(scope:TaskScope, work:WorkRecord|undefined, events:readonly EventEnvelope[],
  results:readonly ResultProjection[], locate:()=>Promise<boolean>, authorize:()=>boolean,
  appendDraft?:(text:string)=>void,phase?:string):CopilotScene {
  const visible=events.filter(event=>event.visibility==='public' && event.threadId===scope.threadId
    && event.runId===scope.runId && event.attemptId===scope.attemptId)
  const recent=visible.slice(-10)
  const toolSteps=visible.flatMap(event=>{
    const payload=event.payload
    const native=event.eventType==='runtime_event'&&payload.native_type==='tool_execution_end'
    if(!native&&event.eventType!=='tool_completed')return []
    const name=native?payload.tool_name:payload.capability
    const ok=native?(typeof payload.is_error==='boolean'?!payload.is_error:undefined):payload.ok
    return [{seq:event.eventSeq,name:typeof name==='string'?name.slice(0,96):undefined,
      status:ok===true?'ok':ok===false?'failed':'unknown'}]
  })
  const terminal=visible.reverse().find(event=>['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType))
  const key=JSON.stringify([scope.threadId,scope.runId,scope.attemptId])
  const status=terminal?.eventType.slice('attempt_'.length)??phase??work?.status
  const caption=statusLabels.get(status??'')??'状态待核实'
  const current={key,label:'主任务 · '+caption+' · '+(work?.goal.slice(0,60)||scope.attemptId.slice(-8)),data:{
    ...scope,workId:work?.workId,status,workStatus:work?.status,goal:work?.goal.slice(0,600),
    recentTools:toolSteps.slice(-6),failedTools:toolSteps.filter(step=>step.status==='failed').slice(-3),
    blocked:work?.blockedReason?.slice(0,250),
    events:recent.map(event=>({seq:event.eventSeq,type:event.eventType,time:event.occurredAt})),
    results:results.filter(item=>belongsTo(item,scope)).slice(-5).map(item=>({
      ref:item.resultRef,revision:item.modelRevision,model:item.modelId,status:item.status,
    })),
  }}
  const actions:CopilotAction[]=[{id:'locate',permission:'navigate',label:'定位原指令',run:async()=>{
    if(!await locate())throw new Error('Instruction unavailable')
    return '已定位原指令。'
  }}]
  if(appendDraft)actions.push({id:'draft',permission:'compose',label:'准备补充指令',input:'confirmed-draft',
    run:(_requestId,text)=>{
      if(!text)throw new Error('Missing draft')
      appendDraft(text)
      return '已追加到主会话草稿，请核对后发送。'
    }})
  const subject='仅分析随附 references 中的主任务执行 '+scope.attemptId+'。以该引用的状态和公开事件为准。副驾自身运行状态、工具和历史属于独立会话，不能用于判断主任务进度。引用不匹配或缺失时请说明。'
  return {id:'task',current,revision:JSON.stringify([key,work?.revision]),resolve:id=>id===key?current:undefined,authorize,
    tools:[],suggestions:[
      {id:'progress',behavior:'draft',label:'执行进度',prompt:subject+'请先报告该执行的登记状态，再简述已完成和待核实的工作。'},
      {id:'diagnose',behavior:'draft',label:'检查阻塞',prompt:subject+'哪些步骤有失败或等待记录？请说明已知影响和还需核实的信息。'},
    ],actions}
}

function belongsTo(result:ResultProjection,scope:TaskScope) {
  return result.threadId===scope.threadId && result.runId===scope.runId
    && result.attemptId===scope.attemptId && result.status!=='unavailable'
    && !!result.resultRef && result.evidenceRefs.length>0
}

/** Only accept an exact typed result in the active diagram. Never join by display name. */
export function lineReferences(scope:TaskScope, context:ModelContextSnapshot, view:DiagramNetworkView,
  results:readonly ResultProjection[]):CopilotReference[] {
  const {diagram,layer}=view
  if(diagram.model.id!==context.modelId || diagram.model.revision!==context.modelRevision
    || layer.model_revision!==context.modelRevision || layer.diagram_ref!==diagram.ref)return []
  const lines=new Map(diagram.branches.filter(item=>item.kind==='line').map(item=>[item.id,item]))
  const matches:CopilotReference[]=[]
  for(const result of results){
    if(!belongsTo(result,scope)||result.modelId!==context.modelId||result.modelRevision!==context.modelRevision
      ||result.modelContextId!==context.id||result.source.implementationFamily!==context.implementationFamily)continue
    const overlay=result.overlay?.sourceRef===result.resultRef?result.overlay:undefined
    const values=new Map(overlay?.values.map(item=>[item.elementId,item.value]))
    const ids=new Set(result.elementRefs.filter(ref=>ref.elementKind==='line').map(ref=>ref.elementId))
    if(overlay?.metric==='loading_percent')for(const id of values.keys())ids.add(id)
    for(const id of ids){
      const line=lines.get(id)
      if(!line)continue
      const value=values.get(id)
      const key=JSON.stringify([scope.threadId,scope.runId,scope.attemptId,context.id,context.modelRevision,result.resultRef,id])
      matches.push({key,label:[line.label,id,value===undefined?'':Number(value.toFixed(3))+' '+overlay?.unit].filter(Boolean).join(' · '),
        data:{...scope,modelId:context.modelId,modelRevision:context.modelRevision,contextId:context.id,
          elementId:id,kind:line.kind,from:line.from_bus,to:line.to_bus,resultRef:result.resultRef,
          evidence:result.evidenceRefs.slice(0,3),metric:overlay?.metric,value,unit:overlay?.unit}})
    }
  }
  return matches
}

export function gridScene(context:ModelContextSnapshot,view:DiagramNetworkView,lines:CopilotReference[],
  selection:string,actions:CopilotAction[],authorize:()=>boolean):CopilotScene {
  const base={key:JSON.stringify([context.id,context.modelRevision,view.diagram.ref]),
    label:'模型 · '+context.modelId,data:{modelId:context.modelId,modelRevision:context.modelRevision,
      contextId:context.id,diagram:view.diagram.ref,matchedLines:lines.length}}
  const resolve=(key:string)=>key===base.key?base:lines.find(item=>item.key===key)
  const current=resolve(selection)??base
  return {id:'grid',current,resolve,revision:JSON.stringify([base.key,current.key]),authorize,actions,tools:[],
    suggestions:[{id:'explain',label:'解读模型',behavior:'draft',
      prompt:'解释当前模型或选中线路的已知信息和来源。没有计算依据的部分请说明，勿推测运行状态。'}]}
}
