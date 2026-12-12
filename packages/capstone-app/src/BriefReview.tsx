import {useEffect, useRef, useState} from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {ArrowRight, BookOpenCheck, Check, Code2, FileText, NotebookPen, X} from 'lucide-react'
import {CapstoneCopilotPanel, type CapstoneAppContext, type CapstoneCopilotClientConfig, type CopilotHostEvent} from './copilot'
import type {HttpThreadTransport} from './threadHttpTransport'
import './briefReview.css'

const sample = [
  '11 月共收到 240 张服务工单，其中 216 张在约定时间内办结。月报摘要称，按时办结率为 95%。',
  '10 月按时办结率为 85%。简报称，11 月比上月提升了 10 个百分点，已达到 92% 的月度目标。',
  '本月有 18 张工单需要跨组处理。团队计划为跨组工单增加一次到期前提醒，并在下月复盘。'
]
const actions = [
  {id:'check', label:'核对数字', prompt:'请逐项核对所选段落的数字和结论。按段落列出算式和更正建议，缺少依据时请说明。请控制在 300 字以内。'},
  {id:'gap', label:'查找缺口', prompt:'所选段落中哪些判断还缺少证据？请按段落列出需要补充的原始数据。'},
  {id:'rewrite', label:'改写摘要', prompt:'请根据所选段落写一段可替换的简报摘要。标明暂时无法核实的事项，不添加新事实。'},
].map(action=>({...action,behavior:'draft' as const}))
const statusText:Record<CopilotHostEvent['type'],string> = {
  history_loaded:'会话已连接',history_failed:'历史读取失败',sending:'正在发送',accepted:'已接收，正在执行',
  resumed:'正在续读',completed:'已完成',failed:'交互失败',detached:'已停止接收',
}
type Props = {
  open:boolean
  onClose:()=>void
  transport:Pick<HttpThreadTransport,'createSession'>
  config:CapstoneCopilotClientConfig
  onCreated:()=>void
  onOpenSession:(threadId:string)=>void
}
type Review = {threadId:string; context:CapstoneAppContext}
type Tab = 'material'|'notes'|'debug'

export default function BriefReview({open,onClose,transport,config,onCreated,onOpenSession}:Props) {
  const dialog=useRef<HTMLDialogElement>(null)
  const [tab,setTab]=useState<Tab>('material')
  const [showAssistant,setShowAssistant]=useState(false)
  const [custom,setCustom]=useState<string|null>(null)
  const [editing,setEditing]=useState(false)
  const [input,setInput]=useState('')
  const [selected,setSelected]=useState([0,1])
  const [session,setSession]=useState<Review>()
  const [creating,setCreating]=useState(false)
  const [error,setError]=useState('')
  const [notes,setNotes]=useState('')
  const [copied,setCopied]=useState(false)
  const [events,setEvents]=useState<CopilotHostEvent[]>([])
  const [connection,setConnection]=useState(0)
  const creatingRef=useRef(false)
  const paragraphs=custom===null ? sample : custom.split(/\n+/).map(line=>line.trim()).filter(Boolean)
  const context:CapstoneAppContext={
    schema:'capstone-app-context/1',source:'capstone.brief-review',
    summary:custom===null?'虚构的服务工单月报，仅供审读练习。':'用户选取的简报原文，仅供审读。',
    data:{paragraphs:paragraphs.flatMap((text,index)=>selected.includes(index)?[{number:index+1,text}]:[])},
  }
  const bytes=new TextEncoder().encode(JSON.stringify(context)).length
  const locked=creating||!!session
  const last=events.at(-1)
  const busy=last&&['sending','accepted','resumed'].includes(last.type)
  useEffect(()=>{
    const node=dialog.current
    if (!node || !open) return
    node.showModal()
    return ()=>node.close()
  },[open])
  function changeMaterial(value:string|null) {
    setCustom(value)
    setSelected(value===null?[0,1]:[0])
    setEditing(false)
    setError('')
  }
  async function start() {
    if (creatingRef.current || session || !selected.length || bytes>16384) return
    creatingRef.current=true
    setCreating(true)
    setError('')
    try {
      const snapshot=await transport.createSession({session_type:'general-chat'}) as {schema?:string;thread_id?:string}
      if (snapshot?.schema!=='capstone-thread-snapshot/2'||typeof snapshot.thread_id!=='string'
          || !/^[a-z][a-z0-9_-]{0,63}$/.test(snapshot.thread_id)) throw new Error('Invalid session')
      setSession({threadId:snapshot.thread_id,context})
      setEvents([])
      setShowAssistant(true)
      onCreated()
    } catch {
      setError('未能确认会话创建结果。选段已保留，请先检查会话列表再重试。')
    } finally {
      creatingRef.current=false
      setCreating(false)
    }
  }
  function selectTab(value:Tab) {
    setTab(value)
    setShowAssistant(false)
  }
  function excerpt(content:string) {
    if (!session) return
    const numbers=[...selected].sort((a,b)=>a-b).map(i=>i+1).join('、')
    const excerpt=`### 第 ${numbers} 段 · 副驾建议（待核实）\n\n会话 ${session.threadId}\n\n${content}`
    setNotes(previous=>[previous,excerpt].filter(Boolean).join('\n\n'))
    setCopied(false)
    selectTab('notes')
  }
  function downloadNotes() {
    const link=document.createElement('a')
    const url=URL.createObjectURL(new Blob([notes],{type:'text/markdown;charset=utf-8'}))
    link.href=url
    link.download='简报审读笔记.md'
    link.click()
    window.setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  function record(event:CopilotHostEvent) {
    if (event.threadId===session?.threadId) setEvents(history=>[...history.slice(-39),event])
  }
  return <dialog ref={dialog} className="brief-review" aria-labelledby="brief-title"
    onCancel={event=>{event.preventDefault();onClose()}}>
    <header className="brief-top">
      <BookOpenCheck size={22} aria-hidden="true"/><h2 id="brief-title">简报审读</h2><span>副驾集成示例</span>
      <button className="brief-close" aria-label="关闭简报审读" onClick={onClose}><X size={19}/></button>
    </header>
    <div className="brief-body" data-assistant={showAssistant}>
      <section className="brief-source">
        <nav aria-label="审读工具">
          <button aria-pressed={tab==='material'} onClick={()=>selectTab('material')}><FileText size={16}/>原文</button>
          <button aria-pressed={tab==='notes'} onClick={()=>selectTab('notes')}><NotebookPen size={16}/>笔记{notes&&<span aria-label="已有笔记">●</span>}</button>
          <button aria-pressed={tab==='debug'} onClick={()=>selectTab('debug')}><Code2 size={16}/>接入调试</button>
          {session&&<button className="brief-mobile" onClick={()=>setShowAssistant(true)}>副驾</button>}
        </nav>
        <div className="brief-scroll" key={tab}>
          {tab==='material' && (editing ? <div className="brief-editor">
            <h3>粘贴简报</h3>
            <p>每行作为一段。请勿粘贴密钥或未获授权的内容。</p>
            <textarea aria-label="简报正文" value={input} onChange={event=>setInput(event.target.value)} />
            <button onClick={()=>setEditing(false)}>取消</button>
            <button className="brief-primary" disabled={!input.trim()} onClick={()=>changeMaterial(input.trim())}>使用这份简报</button>
          </div> : <article>
            <div className="brief-kicker">{custom===null?'示例材料 · 虚构数据':'自备材料 · 本页暂存'}</div>
            <h3>{custom===null?'11 月服务工单简报':'我的简报'}</h3>
            <p>{session?'本次审读已固定选段。重新选段会保留原会话和笔记，清除未发送的草稿。':'开始审读会新建独立会话。发送问题时，仅附上勾选的段落。'}</p>
            {paragraphs.map((text,index)=><label key={index} className="brief-paragraph" data-selected={selected.includes(index)}>
              <input type="checkbox" aria-label={`第 ${index+1} 段`} disabled={locked} checked={selected.includes(index)}
                onChange={event=>setSelected(event.target.checked?[...selected,index]:selected.filter(id=>id!==index))}/>
              <span>{String(index+1).padStart(2,'0')}</span>{text}
            </label>)}
            {!locked&&<div className="brief-tools">
              <button onClick={()=>{setInput(custom??'');setEditing(true)}}>{custom===null?'粘贴我的简报':'编辑简报'}</button>
              {custom!==null&&<button onClick={()=>changeMaterial(null)}>恢复示例</button>}
            </div>}
          </article>)}
          {tab==='notes'&&<div className="brief-editor">
            <h3>审读笔记</h3>
            <p>点击回答下的「摘入笔记」后可继续编辑。笔记仅保留在当前页面，刷新前请下载或复制。</p>
            <textarea aria-label="审读笔记" value={notes} onChange={event=>{setNotes(event.target.value);setCopied(false)}}/>
            <button className="brief-primary" disabled={!notes.trim()} onClick={downloadNotes}>下载笔记</button>
            <button disabled={!notes.trim()} onClick={async()=>{
              try { await navigator.clipboard.writeText(notes);setCopied(true) }
              catch { setError('复制失败，请选中笔记后手动复制。') }
            }}>{copied?'已复制':'复制笔记'}</button>
          </div>}
          {tab==='debug'&&<section className="brief-debug">
            <h3>宿主 → 副驾</h3>
            {session&&<button onClick={()=>{onClose();onOpenSession(session.threadId)}}>在主工作台查看会话</button>}
            <p>{session?'已绑定的 app_context':'待发送的 app_context'} · {bytes} / 16384 字节</p>
            <pre>{JSON.stringify(session?.context??context,null,2)}</pre>
            <h3>副驾 → 宿主</h3>
            <p>最近 40 条通知，按接收顺序排列。停止接收不会取消后台执行。</p>
            {events.length===0?<p>暂无通知</p>:events.map((event,index)=><details key={index+'-'+event.type}>
              <summary>{statusText[event.type]} · {event.type}</summary><pre>{JSON.stringify(event,null,2)}</pre>
            </details>)}
          </section>}
        </div>
        {error&&<p role="alert">{error}</p>}
        {!editing&&<footer>
          <span>{bytes>16384?'选段超过 16 KiB，请减少内容':`已选 ${selected.length} / ${paragraphs.length} 段`}</span>
          {session?<button disabled={!!busy} onClick={()=>{
            setSession(undefined);setEvents([]);setError('');selectTab('material')
          }}>重新选段</button>:<button className="brief-primary" disabled={creating||!selected.length||bytes>16384}
            onClick={()=>void start()}>{creating?'正在连接…':'开始审读'}<ArrowRight size={15}/></button>}
        </footer>}
      </section>
      <section className="brief-assistant" aria-label="副驾区域">
        {session&&open?<CapstoneCopilotPanel key={session.threadId+':'+connection}
          threadId={session.threadId} clientConfig={config} appContext={session.context} workMode="standard"
          title="审读副驾" placeholder="追问所选段落中的数字或表述" quickActions={actions}
          labels={{send:'发送',stop:'停止接收',apply:'确认',dismiss:'忽略',attempt:'执行记录',selectAttempt:'选择执行记录'}}
          headerActions={<><span className="brief-status" role="status">{last?statusText[last.type]:'正在连接'}</span>
            <button className="brief-mobile" onClick={()=>selectTab('material')}>返回材料</button>
            <button disabled={!!busy} onClick={()=>setConnection(value=>value+1)}>重新连接</button></>}
          emptyState={<p>选择上方快捷问题，编辑后发送。也可以直接输入问题。</p>}
          renderMessageContent={message=><>{message.role==='assistant'&&message.status==='done'?
            <div className="brief-answer"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
              components={{img:()=>null,a:({children})=><>{children}</>}}>{message.content}</ReactMarkdown></div>
            :message.content||(message.status==='streaming'?'正在处理…':'')}
            {message.role==='assistant'&&message.status==='done'&&message.content&&
              <div><button onClick={()=>excerpt(message.content)}>摘入笔记</button></div>}</>}
          onHostEvent={record}/>:
          <div className="brief-intro">
            <BookOpenCheck size={32} strokeWidth={1.4}/><h3>对照原文，核实结论</h3>
            <p>{custom===null?'试着核对这份简报中的办结率、环比变化和目标达成情况。':'检查所选段落中的数字、依据和结论，保留需要回查的事项。'}</p>
            <ol><li>选段后，创建独立审读会话。</li><li>编辑问题并发送，调用当前工作空间的模型。</li><li>摘录有用的回答，整理成审读笔记。</li></ol>
            <p>会话会保存在工作空间。选段前后可在「接入调试」查看上下文和通知。</p>
          </div>}
      </section>
    </div>
  </dialog>
}
