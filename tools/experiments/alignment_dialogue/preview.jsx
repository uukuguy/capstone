import React, {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import CapstoneAssistantThread from './CapstoneAssistantThread'
import './sgai-tokens.css'
import './styles.css'
import './styles-light.css'
import './preview.css'
import data from './trials.json'

const samples = data['dialogue-grounded'].map(r => r.result.update)
const attempt = 'attempt_preview'
const thread = 'thread_preview'
const checkpoint = {
  schema:'capstone-alignment-checkpoint/2', checkpoint_id:'acp_'+'a'.repeat(20),
  source_attempt_id:attempt, reason:'ambiguity', summary:samples[3],
  decisions:[{id:'scope', title:'如何处理跨区交换电力？', multi_select:false,
    recommended:[], options:[{id:'include',label:'计入跨区交换电力'},
      {id:'exclude',label:'不计入跨区交换电力'}]}],
}
import question from './question.json'

function Preview() {
  const [stage,setStage] = useState(1)
  const [choice,setChoice] = useState('')
  const [changes,setChanges] = useState([])
  const [observed,setObserved] = useState(false)
  const [connected,setConnected] = useState(true)
  const [playing,setPlaying] = useState(false)
  const [generation,setGeneration] = useState(0)
  const [started,setStarted] = useState(Date.now)
  const events = []
  function event(eventType,payload) {
    const n = events.length+1
    events.push({eventType,eventSeq:n,eventId:'evt_'+n,eventVersion:1,threadId:thread,
      attemptId:attempt,runId:'demo',occurredAt:new Date(started+n).toISOString(),visibility:'public',payload})
  }
  let sequence = 0
  function note(kind,text,revision=1) {
    sequence++
    event('runtime_event',{native_type:'reader_update',reader_update:{schema:'capstone-reader-update/1',
      attempt_id:attempt,thread_id:thread,revision,id:'update-'+String(sequence).padStart(24,'0'),
      kind,author:kind==='intent'?'model':'host',sequence,text,
      ...(kind==='applied'?{instruction_id:'instruction_'+sequence}:{})}})
  }
  event('command_accepted',{kind:'send_auto',text:question,work_mode:'aligned'})
  event('attempt_started',{})
  event('runtime_action',{phase:'started'})
  note('intent','我会核对「电网含低压分布发受电电力」适用的范围。')
  event('runtime_action',{phase:'response_completed',response_kind:'tools',response_intent:'核对指标定义'})
  if (observed) note('progress','已收到 8 份读取结果。')
  let revision = 1
  for (const change of changes) {
    if (change === null) note('applied','已按你的补充更新任务。我会重新核对受影响的部分。',++revision)
  }
  if (stage === 5) event('attempt_completed',{alignment_checkpoint_id:checkpoint.checkpoint_id,answer:'```capstone-alignment-checkpoint\n'+JSON.stringify(checkpoint)+'\n```'})
  if (stage === 5 && choice) {
    const selected = checkpoint.decisions[0].options.find(option => option.label === choice)
    event('command_accepted',{work_mode:'aligned',alignment_choice:{
      source_attempt_id:attempt,checkpoint_id:checkpoint.checkpoint_id,
      decisions:selected?[{decision_id:'scope',option_ids:[selected.id]}]:[],
    }})
  }
  if (stage === 6) {
    note('limit','一次读取没有取得可用结果。我会检查这会影响哪些结论。',revision)
    event('attempt_completed',{answer:'本次模拟中，12 月 1 日的数据缺失，未计算渗透率峰值或对应功率。已保留核对记录。'})
  }
  if (stage === 7) event('attempt_cancelled',{})
  const running = stage < 5
  function reset() {
    setPlaying(false)
    setChoice('')
    setChanges([])
    setObserved(false)
    setConnected(true)
    setStarted(Date.now())
    setGeneration(v => v+1)
    setStage(1)
  }
  function next() {
    if(stage===1) setObserved(true)
    if(stage===2) setChanges([...changes,'只查 12 月 1 日，不用其他日期替代'])
    if(stage===3) setChanges([...changes,null])
    setStage(s=>s+1)
  }
  useEffect(()=>{
    if (!playing || !running) return
    const timer = setTimeout(next, 3000)
    return ()=>clearTimeout(timer)
  },[playing,stage])
  return <main className="thread-conversation-workspace preview" data-stage={stage}>
    <header><strong>协作对齐 · 离线回放</strong><span>模拟来源，不提交任务</span></header>
    <nav aria-label="回放控制">
      <button onClick={reset}>重新开始</button>
      {running && <button onClick={()=>setPlaying(!playing)}>{playing?'暂停回放':'自动回放'}</button>}
      <button disabled={!running} onClick={next}>{['','收到核验进展','模拟用户纠偏','收到生效回执','出现口径分歧'][stage] || (stage===5&&!choice?'等待确认':'回放结束')}</button>
      <button disabled={!running} onClick={()=>setStage(6)}>模拟数据缺失</button>
      <button disabled={!running} onClick={()=>setConnected(!connected)}>{connected?'模拟断线':'恢复连接'}</button>
    </nav>
    {choice && <div role="status">已选择「{choice}」。本次回放到此结束。</div>}
    <div className="thread-chat-pane">
      <CapstoneAssistantThread key={generation} events={events} activity={[]} isRunning={running}
        disabled={false} inlineExecution runtimeStatus="本地模拟" readOnly={!running}
        connectionState={connected?'live':'reconnecting'}
        composerStatus={running && changes.at(-1) && <p role="status">已排队 · {changes.at(-1)}</p>}
        activeAlignmentCheckpoint={stage===5&&!choice?checkpoint:undefined}
        alignmentCheckpointRespond={async (_,decisions)=>setChoice(decisions[0]?.option_labels[0] || '已补充说明')}
        onCancel={async()=>setStage(7)} allowConcurrentSend isAlignedRunning={running}
        composerMode="text" composerControls={()=> <button type="button" onClick={()=>setStage(7)}>停止回放</button>}
        onSend={async (_,text)=>{
          setPlaying(false)
          if(!text.trim() || text.length>140 || /[<>\r\n]/.test(text)) throw Error('请输入 140 字以内的单行补充')
          setChanges([...changes,text.trim()])
          setStage(3)
        }}
        composerPlaceholder="补充本轮要求（仅模拟收取和生效，不解析内容）" />
    </div>
  </main>
}
createRoot(document.querySelector('#root')).render(<Preview />)
