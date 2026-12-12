import {useMemo,useRef,useState} from 'react'
import {usePublishCopilotScene,type CopilotAction} from './copilot/scenes'
import {gridScene,lineReferences} from './workspaceScenes'
import type {ThreadSnapshot} from './threadProtocol'
import type {DiagramNetworkView} from './types'

/** Both Thread presentations use the same identity checks and host actions. */
export function useCopilotGrid(snapshot:ThreadSnapshot|null|undefined,attemptId:string|null|undefined,
  view:DiagramNetworkView|null|undefined,authorize:()=>boolean,open:()=>void,selectedId?:string) {
  const [choice,setChoice]=useState('')
  const [focus,setFocus]=useState('')
  const pane=useRef<HTMLElement>(null)
  const lines=useMemo(()=>snapshot&&view&&attemptId?lineReferences({
    threadId:snapshot.threadId,attemptId,runId:snapshot.run.runId,
  },snapshot.activeModelContext,view,snapshot.resultProjections??[]):[],[snapshot,attemptId,view])
  const selected=lines.filter(item=>item.data.elementId===selectedId)
  const chosen=lines.find(item=>item.key===choice)??(selected.length===1?selected[0]:lines.length===1?lines[0]:undefined)
  const focused=lines.find(item=>item.key===focus)
  const actions:CopilotAction[]=[]
  if(view&&snapshot){
    const ref=view.diagram.ref
    const confirm=async(id?:string)=>{
      await new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()))
      const element=pane.current
      if(!element?.isConnected||element.dataset.diagram!==ref||!element.getClientRects().length
        ||(id&&element.dataset.focus!==id))throw new Error('Model view did not confirm focus')
    }
    actions.push({id:'open',permission:'navigate',label:'打开电气拓扑',run:async()=>{
      open();await confirm();return '已打开当前模型。'
    }})
    const highlight=async(item:typeof lines[number])=>{
      open();setFocus(item.key)
      await confirm(String(item.data.elementId))
      return '已高亮 '+item.label
    }
    if(chosen)actions.push({id:'highlight',permission:'navigate',label:'高亮线路',run:()=>highlight(chosen)})
    else lines.slice(0,48).forEach((item,index)=>actions.push({
      id:'line-'+index,permission:'navigate',candidate:item.key,
      label:'高亮 '+item.label,run:()=>highlight(item),
    }))
    if(focused)actions.push({id:'restore',permission:'navigate',label:'恢复原图层',run:async()=>{
      setFocus('');open();await confirm();return '已恢复原图层。'
    }})
  }
  const scene=snapshot&&view?gridScene(snapshot.activeModelContext,view,lines,chosen?.key??'',actions,authorize):null
  if(scene)scene.render=reference=><span title={reference.label}>{reference.label}
    {reference.data.matchedLines!==undefined&&<small>{!attemptId?'当前模型':lines.length?
      lines.length+' 条候选线路，请指定编号或在拓扑中选择':'没有匹配当前版本的线路结果'}</small>}
  </span>
  function linePicker(inDock:boolean){
    return <select aria-label={inDock?'副驾选择结果线路':'任务结果线路'} value={chosen?.key??''}
      onChange={event=>{setChoice(event.target.value);setFocus('')}}>
      {lines.length>1&&<option value="">请选择线路</option>}
      {lines.map(item=><option key={item.key} value={item.key} title={String(item.data.resultRef)}>
        {item.label} · 来源 {String(item.data.resultRef).slice(-8)}
      </option>)}
    </select>
  }
  if(scene&&lines.length>1)scene.picker=linePicker(true)
  usePublishCopilotScene(scene)
  const picker=scene&&<div className="copilot-grid-picker">
    {lines.length?<label>任务结果线路{linePicker(false)}</label>:attemptId?<small>当前任务没有可匹配此模型版本的线路结果。</small>:null}
  </div>
  return {picker,pane,elementId:focused?String(focused.data.elementId):undefined,
    projection:focused?snapshot?.resultProjections?.find(item=>item.resultRef===focused.data.resultRef
      &&item.attemptId===attemptId&&item.modelContextId===snapshot.activeModelContext.id):undefined}
}
