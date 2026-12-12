import {useEffect,useRef,useState} from 'react'
import {ChevronRight, Sparkles, X} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type {BriefReviewProps} from './BriefReview'
import './briefReview.css'
import {CapstoneCopilotPanel,CopilotScenes,resolveScene,useCopilotScenes,actionOffers,parseActionOffer,type CopilotHostEvent,
  type CopilotReceipt,type CopilotScene,type SceneChoice} from './copilot'

type Props=BriefReviewProps & {open:boolean;quote:string;clearQuote:()=>void;registry?:CopilotScenes;sessionScope?:string}

function restore(scope?:string):string[] {
  if(!scope)return []
  try {
    const ids:unknown=JSON.parse(sessionStorage.getItem('capstone.copilot.'+scope)??'[]')
    return Array.isArray(ids)?[...new Set(ids.filter((id):id is string=>
      typeof id==='string'&&/^thr_[a-z0-9_-]{1,60}$/.test(id)))].slice(-12):[]
  } catch {return []}
}

export default function WorkspaceCopilot(props:Props) {
  const [fallback]=useState(()=>new CopilotScenes())
  const [restored]=useState(()=>restore(props.sessionScope))
  const [sessions,setSessions]=useState(()=>restored.length?restored:[''])
  const [active,setActive]=useState(0)
  const [visited,setVisited]=useState(()=>new Set([0]))
  function activate(index:number){
    setVisited(previous=>new Set(previous).add(index))
    setActive(index)
  }
  useEffect(()=>{
    if(!props.sessionScope)return
    const ids=[sessions[active],...sessions.filter((_,index)=>index!==active).reverse()].filter(Boolean)
    try {sessionStorage.setItem('capstone.copilot.'+props.sessionScope,JSON.stringify(ids.slice(0,12)))}
    catch {/* The current in-memory session stays usable. */}
  },[sessions,props.sessionScope,active])
  return <aside className="workspace-copilot" aria-label="工作台副驾" hidden={!props.open}>
    <header className="dock-bar">
      <Sparkles size={18} aria-hidden="true"/>
      <select aria-label="切换副驾会话" value={active} onChange={event=>activate(Number(event.target.value))}>
        {sessions.map((id,index)=><option key={index} value={index}>副驾会话 {index+1} · {id?id.slice(-6):'新'}</option>)}
      </select>
      <button onClick={()=>{
        const empty=sessions.indexOf('')
        if(empty<0)setSessions([...sessions,''])
        activate(empty<0?sessions.length:empty)
      }}>新建</button>
      <button aria-label="收起副驾" title="收起副驾 · Esc" onClick={props.onClose}><ChevronRight size={18}/></button>
    </header>
    {sessions.map((id,index)=>visited.has(index)&&<Conversation key={index} {...props} registry={props.registry??fallback}
      initialThread={restored[index]}
      visible={active===index} open={props.open&&active===index} quote={active===index?props.quote:''}
      thread={id} created={thread=>setSessions(previous=>previous.map((item,i)=>i===index?thread:item))}/>)}
  </aside>
}

function Conversation({open,visible,quote,clearQuote,registry,thread,created,initialThread,...host}:Props & {
  registry:CopilotScenes;visible:boolean;thread:string;initialThread?:string;created:(id:string)=>void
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
  const [handoff,setHandoff]=useState<{scene:CopilotScene;id:string;text:string}>()
  const offers=actionOffers(items)
  const draftTarget=items.find(({scene,reference})=>reference?.key===scene.current.key
    &&scene.actions.some(action=>action.input==='confirmed-draft'&&scene.authorize(action.permission)))
  const draftAction=draftTarget?.scene.actions.find(action=>action.input==='confirmed-draft'&&draftTarget.scene.authorize(action.permission))
  const [resolved,setResolved]=useState<Record<string,CopilotReceipt>>({})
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
      {!!items.length&&<div className="dock-scenes" aria-label="随问题发送的上下文">
        {items.map(({scene,reference})=>{
          const choice=choices[scene.id]??{excluded:[]}
          const update=(next:SceneChoice)=>setChoices({...choices,[scene.id]:next})
          const follow=()=>update({excluded:choice.excluded.filter(key=>key!==scene.current.key)})
          return <div key={scene.id}>
            {reference?<div className="dock-reference">
              <strong>{scene.render?.(reference)??reference.label}</strong>
              <button onClick={()=>choice.pin?follow():update({...choice,pin:reference.key})}>{choice.pin?'取消固定':'固定'}</button>
              <button onClick={()=>update({excluded:[...choice.excluded,reference.key]})}>移除</button>
            </div>:<button onClick={follow}>{choice.pin?'固定项不可用，跟随当前':'重新附带'} · {scene.current.label}</button>}
            {choice.pin&&reference&&choice.pin!==scene.current.key&&<small>当前选择 · {scene.current.label}</small>}
            {reference&&!choice.pin&&scene.picker}
            {reference?.key===scene.current.key&&scene.actions.filter(action=>!action.candidate&&scene.authorize(action.permission)).map(action=>
              <button key={action.id} disabled={busy} onClick={()=>action.input?
                setHandoff({scene,id:action.id,text:''}):void invoke(scene,action.id)}>{action.label}</button>)}
          </div>
        })}
        {handoff&&<div>
          <label>补充指令 · 仅追加到主会话草稿
            <textarea autoFocus value={handoff.text} onChange={event=>setHandoff({...handoff,text:event.target.value})}/>
          </label>
          <button disabled={busy||!handoff.text.trim()||!items.some(item=>item.scene.id===handoff.scene.id
            &&item.reference?.key===handoff.scene.current.key&&item.scene.revision===handoff.scene.revision)}
            onClick={()=>void invoke(handoff.scene,handoff.id,handoff.text)}>确认追加</button>
          <button onClick={()=>setHandoff(undefined)}>取消</button>
        </div>}
        {receipt&&<small role="status">{receipt.message}</small>}
      </div>}
      {quote&&<div className="dock-quote"><div><strong>随问题发送 · 移除后停止附带</strong><p>{quote}</p></div>
        <button aria-label="移除引用" onClick={clearQuote}><X size={16}/></button></div>}
      {oversized&&<p role="alert">上下文过长，请缩小选区或移除引用。</p>}
      <div className="dock-panel">
        <CapstoneCopilotPanel threadId={initialThread??null} createThread={createThread} clientConfig={host.config} sendDisabled={!!oversized}
          title="副驾" workMode="standard" appContext={context}
          labels={{send:'发送',stop:'停止接收',apply:'确认',dismiss:'忽略'}}
          placeholder="直接提问，或选中工作台文字后点「问副驾」"
          headerActions={thread&&<button onClick={()=>{host.onClose();host.onOpenSession(thread)}}>查看完整会话</button>}
          emptyState={<div className="dock-welcome">
            <Sparkles size={24}/><h3>{quote?'想了解这段内容的哪一部分？':'有什么需要一起看的？'}</h3>
            <p>直接输入问题就能开始。选中工作台中的文字，点击「问副驾」即可带入原文。</p>
            <p>首次发送时创建独立会话。发送前可移除上方引用，已发送的内容保留在会话中。</p>
          </div>}
          quickActions={quote?[{id:'explain',label:'解释选段',behavior:'draft',prompt:'请用通俗的语言解释引用中的关键内容。'},
            {id:'verify',label:'检查依据',behavior:'draft',prompt:'请核对引用中的数字和结论，指出缺少的依据。'}]:
            items.flatMap(({scene,reference})=>reference?scene.suggestions.map(item=>({...item,id:scene.id+'.'+item.id})):[])}
          renderMessageContent={message=>{
            if(message.role!=='assistant'||message.status!=='done')return message.content||(message.status==='streaming'?'正在处理…':'')
            const request=parseActionOffer(message.content,message.offeredActions)
            const offer=request&&offers.find(item=>item.token===request.token)
            const text=request?.text??message.content.replace(/\[\[capstone:[a-f0-9]{20}\]\]\s*$/,'')
            return <div className="brief-answer"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
              components={{img:()=>null,a:({children})=><>{children}</>}}>{text}</ReactMarkdown>
              {text&&draftTarget&&draftAction&&<button disabled={busy||!!handoff}
                onClick={()=>setHandoff({scene:draftTarget.scene,id:draftAction.id,text})}>编辑后转交主会话</button>}
              {request&&(resolved[message.id]?<small>{resolved[message.id].message}</small>:offer?
                <button disabled={busy} onClick={()=>void invoke(offer.scene,offer.action.id,undefined,message.id)}>
                  确认{offer.action.label}
                </button>:<small>原操作已失效，请重新选择。</small>)}
            </div>
          }}
          onHostEvent={event=>setNotifications(previous=>[...previous.slice(-39),event])}/>
      </div>
      <details className="dock-debug">
        <summary>接入调试 · {active?.type??'等待提问'}</summary>
        <p>下次提问附带的应用上下文</p>
        <pre>{context?JSON.stringify(context,null,2):'无引用'}</pre>
        {receipt&&<pre>{JSON.stringify(receipt,null,2)}</pre>}
        <p>最近 40 条宿主通知</p>
        {notifications.map((event,index)=><pre key={index}>{JSON.stringify(event,null,2)}</pre>)}
      </details>
    </section>
}
