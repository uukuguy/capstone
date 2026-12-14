import {useEffect,useId,useRef,useState,type CSSProperties} from 'react'
import {ChevronDown, ChevronRight, ChevronUp, Code2, RotateCcw, Sparkles, X} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type {BriefReviewProps} from './BriefReview'
import './briefReview.css'
import {CapstoneCopilotPanel,CopilotScenes,resolveScene,useCopilotScenes,actionOffers,parseActionOffer,type CopilotHostEvent,
  type CopilotReceipt,type CopilotScene,type SceneChoice} from './copilot'

type Props=BriefReviewProps & {
  open:boolean
  quote:string
  clearQuote:()=>void
  registry?:CopilotScenes
  sessionScope?:string
  width?:number
  onResize?:(width:number)=>void
  onResetWidth?:()=>void
}

function restore(scope?:string):string[] {
  if(!scope)return []
  try {
    const ids:unknown=JSON.parse(sessionStorage.getItem('capstone.copilot.'+scope)??'[]')
    return Array.isArray(ids)?[...new Set(ids.filter((id):id is string=>
      typeof id==='string'&&/^thr_[a-z0-9_-]{1,60}$/.test(id)))].slice(-12):[]
  } catch {return []}
}

function receiptBadgeClass(status:CopilotReceipt['status']){
  if(status==='applied')return 'sg-badge sg-badge--verified'
  if(status==='unavailable')return 'sg-badge sg-badge--gap'
  return 'sg-badge sg-badge--blocked'
}

export default function WorkspaceCopilot(props:Props) {
  const [fallback]=useState(()=>new CopilotScenes())
  const [restored]=useState(()=>restore(props.sessionScope))
  const [sessions,setSessions]=useState(()=>restored.length?restored:[''])
  const [resetVersions,setResetVersions]=useState(()=> (restored.length?restored:['']).map(()=>0))
  const [active,setActive]=useState(0)
  const [visited,setVisited]=useState(()=>new Set([0]))
  const [debugOpen,setDebugOpen]=useState(false)
  const dragging=useRef(false)
  const dockWidth=props.width??420

  function activate(index:number){
    setVisited(previous=>new Set(previous).add(index))
    setActive(index)
  }

  function clearSlot(index:number){
    props.clearQuote()
    setSessions(previous=>previous.map((item,i)=>i===index?'':item))
    setResetVersions(previous=>previous.map((value,i)=>i===index?value+1:value))
  }

  useEffect(()=>{
    if(!props.sessionScope)return
    const ids=[sessions[active],...sessions.filter((_,index)=>index!==active).reverse()].filter(Boolean)
    try {sessionStorage.setItem('capstone.copilot.'+props.sessionScope,JSON.stringify(ids.slice(0,12)))}
    catch {/* The current in-memory session stays usable. */}
  },[sessions,props.sessionScope,active])

  const currentThread=sessions[active]??''

  return <aside
    className="workspace-copilot"
    aria-label="工作台副驾"
    hidden={!props.open}
    style={props.width!==undefined?{'--dock-width':`${props.width}px`} as CSSProperties:undefined}
  >
    {props.onResize&&<div
      className="workspace-copilot-separator"
      role="separator"
      aria-label="调整副驾宽度"
      aria-orientation="vertical"
      tabIndex={0}
      aria-valuemin={360}
      aria-valuemax={600}
      aria-valuenow={dockWidth}
      onDoubleClick={()=>props.onResetWidth?.()}
      onKeyDown={event=>{
        const delta=event.key==='ArrowLeft'?16:event.key==='ArrowRight'?-16:0
        if(delta||event.key==='Home'||event.key==='End'){
          event.preventDefault()
          props.onResize?.(event.key==='Home'?360:event.key==='End'?600:dockWidth+delta)
        }
      }}
      onPointerDown={event=>{
        if(event.button!==0)return
        event.preventDefault()
        dragging.current=true
        event.currentTarget.setPointerCapture?.(event.pointerId)
      }}
      onPointerMove={event=>{
        if(dragging.current)props.onResize?.(window.innerWidth-event.clientX)
      }}
      onPointerUp={event=>{
        dragging.current=false
        event.currentTarget.releasePointerCapture?.(event.pointerId)
      }}
      onPointerCancel={()=>{dragging.current=false}}
    />}
    <header className="dock-bar">
      <Sparkles size={16} aria-hidden="true"/>
      <select aria-label="切换副驾会话" value={active} onChange={event=>activate(Number(event.target.value))}>
        {sessions.map((id,index)=><option key={index} value={index}>副驾会话 {index+1} · {id?id.slice(-6):'新'}</option>)}
      </select>
      <div className="dock-bar-actions">
        <button type="button" onClick={()=>{
          const empty=sessions.indexOf('')
          if(empty<0){
            setSessions([...sessions,''])
            setResetVersions(previous=>[...previous,0])
          }
          activate(empty<0?sessions.length:empty)
        }}>新建</button>
        <button type="button" aria-label="清空副驾对话" title="清空当前对话与上下文覆盖" onClick={()=>clearSlot(active)}>
          <RotateCcw size={13} aria-hidden="true"/>清空
        </button>
        {currentThread&&<button type="button" onClick={()=>props.onOpenSession(currentThread)}>查看完整会话</button>}
        <button type="button" className="dock-icon-btn" aria-label="接入调试" title="接入调试"
          aria-pressed={debugOpen} onClick={()=>setDebugOpen(previous=>!previous)}>
          <Code2 size={15} aria-hidden="true"/>
        </button>
        <button type="button" className="dock-icon-btn" aria-label="收起副驾" title="收起副驾 · Esc" onClick={props.onClose}>
          <ChevronRight size={17} aria-hidden="true"/>
        </button>
      </div>
    </header>
    {sessions.map((id,index)=>visited.has(index)&&<Conversation
      key={`${index}:${resetVersions[index]??0}`}
      {...props}
      registry={props.registry??fallback}
      initialThread={resetVersions[index]===0?restored[index]:undefined}
      visible={active===index}
      open={props.open&&active===index}
      quote={active===index?props.quote:''}
      debugOpen={debugOpen}
      thread={id}
      created={thread=>setSessions(previous=>previous.map((item,i)=>i===index?thread:item))}
    />)}
  </aside>
}

function Conversation({open,visible,quote,clearQuote,registry,thread,created,initialThread,debugOpen,...host}:Props & {
  registry:CopilotScenes;visible:boolean;thread:string;initialThread?:string;debugOpen:boolean;created:(id:string)=>void
}) {
  const [notifications,setNotifications]=useState<CopilotHostEvent[]>([])
  const scenes=useCopilotScenes(registry)
  const [choices,setChoices]=useState<Record<string,SceneChoice>>({})
  const [receipt,setReceipt]=useState<CopilotReceipt>()
  const [busy,setBusy]=useState(false)
  const enabled=scenes.filter(scene=>scene.authorize('read'))
  const items=enabled.map(scene=>({scene,reference:resolveScene(scene,choices[scene.id])}))
  // Keep public event fields within the six-level app_context contract.
  const attached=items.flatMap(({scene,reference})=>reference?[{...reference.data,scene:scene.id,key:reference.key,label:reference.label}]:[])
  const hasPinned=enabled.some(scene=>Boolean(choices[scene.id]?.pin))
  const [handoff,setHandoff]=useState<{scene:CopilotScene;id:string;text:string}>()
  const offers=actionOffers(items)
  const draftTarget=items.find(({scene,reference})=>reference?.key===scene.current.key
    &&scene.actions.some(action=>action.input==='confirmed-draft'&&scene.authorize(action.permission)))
  const draftAction=draftTarget?.scene.actions.find(action=>action.input==='confirmed-draft'&&draftTarget.scene.authorize(action.permission))
  const [resolved,setResolved]=useState<Record<string,CopilotReceipt>>({})
  const [contextOpen,setContextOpen]=useState(false)
  const contextPanelId=useId()
  const contextSummary=attached.length?attached.map(item=>item.label).join(' · '):'已排除当前上下文'
  const sceneQuickActions=items.flatMap(({scene,reference})=>
    reference?scene.suggestions.map(item=>({...item,id:scene.id+'.'+item.id})):[])
  const panelQuickActions=quote
    ?[{id:'explain',label:'解释选段',behavior:'draft' as const,prompt:'请用通俗的语言解释引用中的关键内容。'},
      {id:'verify',label:'检查依据',behavior:'draft' as const,prompt:'请核对引用中的数字和结论，指出缺少的依据。'}]
    :(contextOpen?sceneQuickActions:[])
  async function invoke(scene:CopilotScene,id:string,draft?:string,messageId?:string){
    setBusy(true)
    try {
      const result=await registry.invoke(scene,id,draft)
      setReceipt(result)
      if(messageId)setResolved(previous=>({...previous,[messageId]:result}))
      if(result.status==='applied')setHandoff(undefined)
    }
    finally {setBusy(false)}
  }
  const dock=useRef<HTMLElement>(null)
  const context=quote||attached.length?{schema:'capstone-app-context/1' as const,
    source:attached.length?'capstone.workspace':'capstone.workspace-selection',
    ...(attached.length?{summary:'references 中的主任务与副驾自身执行相互独立。进度只依据所引用的执行编号、状态与公开事件。可选界面操作见 actions。仅当用户明确要求操作且目标唯一时，将 [[capstone:操作的token]] 作为正式回答正文内的最后一行，使用列表中完整的20位值。保持原有回答格式，正文结束标签之后不得输出任何字符。用户确认前不能声称已操作。没有匹配依据或存在歧义时请说明，不猜测。候选列表可能不完整。'}:{}),
    data:{...(quote?{text:quote}:{}),...(attached.length?{references:attached}:{}),
      ...(offers.length?{actions:offers.map(({token,action})=>({token,label:action.label}))}:{})}}:null
  const oversized=context&&new TextEncoder().encode(JSON.stringify(context)).length>16384
  const active=notifications.at(-1)
  useEffect(()=>{
    if(open) dock.current?.querySelector<HTMLTextAreaElement>('textarea')?.focus({preventScroll:true})
  },[open,quote])
  async function createThread(){
    const response=await host.transport.createSession({session_type:'general-chat'}) as {schema?:string;thread_id?:string}
    if(response?.schema!=='capstone-thread-snapshot/2'||typeof response.thread_id!=='string'
      ||!/^[a-z][a-z0-9_-]{0,63}$/.test(response.thread_id))throw new Error('Invalid session')
    created(response.thread_id)
    host.onCreated()
    return response.thread_id
  }
  return <section ref={dock} className="workspace-ask" hidden={!visible}>
      {!!items.length&&<div className={contextOpen?'dock-scenes':'dock-scenes is-collapsed'} aria-label="随问题发送的上下文">
        <div className="dock-context-bar">
          <span className={`sg-badge ${hasPinned?'sg-badge--knowledge-only':'sg-badge--verified'}`}>
            {hasPinned?'已固定上下文':'已对接当前上下文'}
          </span>
          <span className="dock-context-summary" title={contextSummary}>{contextSummary}</span>
          <button
            type="button"
            className="dock-context-toggle"
            aria-expanded={contextOpen}
            aria-controls={contextPanelId}
            onClick={()=>setContextOpen(previous=>!previous)}
          >
            {contextOpen?<><ChevronUp size={14} aria-hidden="true"/>收起</>:<><ChevronDown size={14} aria-hidden="true"/>展开</>}
          </button>
        </div>
        {contextOpen&&<div id={contextPanelId} className="dock-scene-list">
          {items.map(({scene,reference})=>{
            const choice=choices[scene.id]??{excluded:[]}
            const update=(next:SceneChoice)=>setChoices({...choices,[scene.id]:next})
            const follow=()=>update({excluded:choice.excluded.filter(key=>key!==scene.current.key)})
            const directActions=reference?.key===scene.current.key
              ?scene.actions.filter(action=>!action.candidate&&scene.authorize(action.permission))
              :[]
            return <div key={scene.id} className="dock-scene-card">
              {reference?<div className="dock-reference">
                <strong>{scene.render?.(reference)??reference.label}</strong>
                <button type="button" onClick={()=>choice.pin?follow():update({...choice,pin:reference.key})}>{choice.pin?'取消固定':'固定'}</button>
                <button type="button" onClick={()=>update({excluded:[...choice.excluded,reference.key]})}>移除</button>
              </div>:<button type="button" onClick={follow}>{choice.pin?'固定项不可用，跟随当前':'重新附带'} · {scene.current.label}</button>}
              {choice.pin&&reference&&choice.pin!==scene.current.key&&<small className="dock-scene-drift">当前选择 · {scene.current.label}</small>}
              {reference&&!choice.pin&&scene.picker}
              {!!directActions.length&&<div className="dock-scene-actions">
                {directActions.map(action=>
                  <button key={action.id} type="button" disabled={busy} onClick={()=>action.input?
                    setHandoff({scene,id:action.id,text:''}):void invoke(scene,action.id)}>{action.label}</button>)}
              </div>}
            </div>
          })}
        </div>}
        {handoff&&<div className="dock-handoff">
          <label>补充指令 · 仅追加到主会话草稿
            <textarea autoFocus value={handoff.text} onChange={event=>setHandoff({...handoff,text:event.target.value})}/>
          </label>
          <div className="dock-scene-actions">
            <button type="button" className="brief-primary" disabled={busy||!handoff.text.trim()||!items.some(item=>item.scene.id===handoff.scene.id
              &&item.reference?.key===handoff.scene.current.key&&item.scene.revision===handoff.scene.revision)}
              onClick={()=>void invoke(handoff.scene,handoff.id,handoff.text)}>确认追加</button>
            <button type="button" onClick={()=>setHandoff(undefined)}>取消</button>
          </div>
        </div>}
        {receipt&&<div className="dock-receipt">
          <small role="status" className={receiptBadgeClass(receipt.status)}>{receipt.message}</small>
        </div>}
      </div>}
      {quote&&<div className="dock-quote"><div><strong>随问题发送 · 移除后停止附带</strong><p>{quote}</p></div>
        <button type="button" aria-label="移除引用" onClick={clearQuote}><X size={16}/></button></div>}
      {oversized&&<p role="alert">上下文过长，请缩小选区或移除引用。</p>}
      <div className="dock-panel">
        <CapstoneCopilotPanel hideHeader threadId={initialThread??null} createThread={createThread} clientConfig={host.config} sendDisabled={!!oversized}
          title="副驾" workMode="standard" appContext={context}
          labels={{send:'发送',stop:'停止接收',apply:'确认',dismiss:'忽略'}}
          placeholder="直接提问，或选中工作台文字后点「问副驾」"
          emptyState={<div className="dock-welcome">
            <Sparkles size={22}/><h3>{quote?'想了解这段内容的哪一部分？':'有什么需要一起看的？'}</h3>
            <p>直接输入问题就能开始，按 Enter 发送、Shift + Enter 换行。选中工作台文字可带入原文。</p>
            <p>首次发送时创建独立会话；点顶部「清空」可重置当前对话并重新对接上下文。</p>
          </div>}
          quickActions={panelQuickActions}
          renderMessageContent={message=>{
            if(message.role!=='assistant'||message.status!=='done'){
              return message.content||(message.status==='streaming'?(
                <span className="capstone-copilot__streaming">
                  <span className="capstone-copilot__streaming-dot" aria-hidden="true"/>
                  正在处理…
                </span>
              ):'')
            }
            const request=parseActionOffer(message.content,message.offeredActions)
            const offer=request&&offers.find(item=>item.token===request.token)
            const text=request?.text??message.content.replace(/\[\[capstone:[a-f0-9]{20}\]\]\s*$/,'')
            return <div className="brief-answer"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
              components={{img:()=>null,a:({children})=><>{children}</>}}>{text}</ReactMarkdown>
              <div className="dock-answer-actions">
                {text&&draftTarget&&draftAction&&<button type="button" disabled={busy||!!handoff}
                  onClick={()=>setHandoff({scene:draftTarget.scene,id:draftAction.id,text})}>编辑后转交主会话</button>}
                {request&&(resolved[message.id]?<small className={receiptBadgeClass(resolved[message.id].status)}>{resolved[message.id].message}</small>:offer?
                  <button type="button" className="brief-primary" disabled={busy} onClick={()=>void invoke(offer.scene,offer.action.id,undefined,message.id)}>
                    确认{offer.action.label}
                  </button>:<small className="sg-badge sg-badge--gap">原操作已失效，请重新选择。</small>)}
              </div>
            </div>
          }}
          onHostEvent={event=>setNotifications(previous=>[...previous.slice(-39),event])}/>
      </div>
      {debugOpen&&<details className="dock-debug" open>
        <summary>接入调试 · {active?.type??'等待提问'}</summary>
        <p>下次提问附带的应用上下文</p>
        <pre>{context?JSON.stringify(context,null,2):'无引用'}</pre>
        {receipt&&<pre>{JSON.stringify(receipt,null,2)}</pre>}
        <p>最近 40 条宿主通知</p>
        {notifications.map((event,index)=><pre key={index}>{JSON.stringify(event,null,2)}</pre>)}
      </details>}
    </section>
}
