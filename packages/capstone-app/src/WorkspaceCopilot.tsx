import {useEffect,useRef,useState} from 'react'
import {ChevronRight, Sparkles, X} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import BriefReview,{type BriefReviewProps} from './BriefReview'
import {CapstoneCopilotPanel,type CopilotHostEvent} from './copilot'

type Props=BriefReviewProps & {open:boolean;quote:string;clearQuote:()=>void}

export default function WorkspaceCopilot({open,quote,clearQuote,...host}:Props) {
  const [example,setExample]=useState(false)
  const [notifications,setNotifications]=useState<CopilotHostEvent[]>([])
  const [thread,setThread]=useState('')
  const dock=useRef<HTMLElement>(null)
  const context=quote?{schema:'capstone-app-context/1' as const,source:'capstone.workspace-selection',data:{text:quote}}:null
  const oversized=context&&new TextEncoder().encode(JSON.stringify(context)).length>16384
  const active=notifications.at(-1)
  useEffect(()=>{
    if(quote)setExample(false)
  },[quote])
  useEffect(()=>{
    if(open&&!example) dock.current?.querySelector<HTMLTextAreaElement>('.workspace-ask textarea')?.focus({preventScroll:true})
  },[open,example,quote])
  async function createThread(){
    const response=await host.transport.createSession({session_type:'general-chat'}) as {schema?:string;thread_id?:string}
    if(response?.schema!=='capstone-thread-snapshot/2'||typeof response.thread_id!=='string'
      ||!/^[a-z][a-z0-9_-]{0,63}$/.test(response.thread_id))throw new Error('Invalid session')
    setThread(response.thread_id)
    host.onCreated()
    return response.thread_id
  }
  return <aside ref={dock} className="workspace-copilot" aria-label="工作台副驾" hidden={!open}>
    <header className="dock-bar">
      <Sparkles size={18} aria-hidden="true"/>
      <button aria-pressed={!example} onClick={()=>setExample(false)}>随手问</button>
      <button aria-pressed={example} onClick={()=>setExample(true)}>简报审读示例</button>
      <button aria-label="收起副驾" title="收起副驾 · Esc" onClick={host.onClose}><ChevronRight size={18}/></button>
    </header>
    <section className="workspace-ask" hidden={example}>
      {quote&&<div className="dock-quote"><div><strong>随问题发送 · 移除后停止附带</strong><p>{quote}</p></div>
        <button aria-label="移除引用" onClick={clearQuote}><X size={16}/></button></div>}
      {oversized&&<p role="alert">选段过长，请缩小选区或移除引用。</p>}
      <div className="dock-panel">
        <CapstoneCopilotPanel threadId={null} createThread={createThread} clientConfig={host.config} sendDisabled={!!oversized}
          title="副驾" workMode="standard" appContext={context}
          labels={{send:'发送',stop:'停止接收',apply:'确认',dismiss:'忽略'}}
          placeholder="直接提问，或选中工作台文字后点「问副驾」"
          headerActions={thread&&<button onClick={()=>{host.onClose();host.onOpenSession(thread)}}>查看完整会话</button>}
          emptyState={<div className="dock-welcome">
            <Sparkles size={24}/><h3>{quote?'想了解这段内容的哪一部分？':'有什么需要一起看的？'}</h3>
            <p>直接输入问题就能开始。选中工作台中的文字，点击「问副驾」即可带入原文。</p>
            <p>首次发送时创建独立会话。副驾不会自动读取主对话。</p>
          </div>}
          quickActions={quote?[{id:'explain',label:'解释选段',behavior:'draft',prompt:'请用通俗的语言解释引用中的关键内容。'},
            {id:'verify',label:'检查依据',behavior:'draft',prompt:'请核对引用中的数字和结论，指出缺少的依据。'}]:[]}
          renderMessageContent={message=>message.role==='assistant'&&message.status==='done'?
            <div className="brief-answer"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
              components={{img:()=>null,a:({children})=><>{children}</>}}>{message.content}</ReactMarkdown></div>:
              message.content||(message.status==='streaming'?'正在处理…':'')}
          onHostEvent={event=>setNotifications(previous=>[...previous.slice(-39),event])}/>
      </div>
      <details className="dock-debug">
        <summary>接入调试 · {active?.type??'等待提问'}</summary>
        <p>下次提问附带的应用上下文</p>
        <pre>{context?JSON.stringify(context,null,2):'无选段'}</pre>
        <p>最近 40 条宿主通知</p>
        {notifications.map((event,index)=><pre key={index}>{JSON.stringify(event,null,2)}</pre>)}
      </details>
    </section>
    <div className="dock-example" hidden={!example}><BriefReview {...host}/></div>
  </aside>
}
