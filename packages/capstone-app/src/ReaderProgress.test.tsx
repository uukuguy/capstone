import {afterEach, expect, it, vi} from 'vitest'
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react'
import {readerUpdates, type ReaderUpdate} from './readerUpdates'
import type {EventEnvelope} from './threadProtocol'
import CapstoneAssistantThread, {projectAssistantMessages} from './CapstoneAssistantThread'

afterEach(() => {cleanup(); localStorage.clear(); sessionStorage.clear()})

function envelope(seq:number, type:string, payload:Record<string,unknown>={}, occurredAt='2026-12-18T12:00:00Z'):EventEnvelope {
  return {eventId:'e'+seq,eventSeq:seq,eventType:type,threadId:'thr',attemptId:'run1',eventVersion:1,runId:'r',
    occurredAt,visibility:'public',payload}
}
function note(seq:number, text:string, kind:ReaderUpdate['kind']='intent', revision=1, extra:Record<string,unknown>={}, occurredAt='2026-12-18T12:00:00Z'){
  return envelope(seq,'runtime_event',{native_type:'reader_update',reader_update:{
    schema:'capstone-reader-update/1',id:'update-'+String(seq).padStart(24,'0'),sequence:seq,thread_id:'thr',attempt_id:'run1',
    revision,kind,author:kind==='intent'?'model':'host',text,...(kind==='applied'?{instruction_id:'u1'}:{}),...extra}},occurredAt)
}
const start=envelope(1,'attempt_started')
const finished=envelope(10,'attempt_completed',{answer:'正式答复。'})
const props={disabled:false,activity:[],onSend:async()=>{},onCancel:async()=>{},inlineExecution:true}

it('accepts only same-thread, current, ordered public paragraphs and ends at the first terminal',()=>{
  const first=note(2,'可见')
  const events=[finished,note(11,'终态后'),note(9,'旧范围','intent',1),note(8,'已采纳','applied',2),
    note(7,'已撤回','intent',1,{sequence:1}),note(6,'含有内部字段','intent',1,{debug:'raw'}),
    note(5,'<b>无效</b>'),note(4,'伪造数量','progress',1,{author:'model'}),note(3,'异源','limit',1,{attempt_id:'other'}),
    {...first,threadId:'other'}, first, {...first,eventSeq:4}, {...note(6,'调试'),visibility:'diagnostic' as const},
    envelope(7,'assistant_process_delta',{text:'不公开'}),envelope(8,'assistant_thinking_delta',{text:'不公开'})]
  expect(readerUpdates(events,'thr','run1').map(row=>row.text)).toEqual(['可见','已采纳'])
  expect(readerUpdates(events,'other','run1')).toEqual([])
})

it('keeps all current-scope updates visible with timestamps without moving keyboard focus',async()=>{
  const initial=[start,note(2,'已检查第一项。'),note(3,'本次缺少部分资料。','limit'),note(4,'收到八份。','progress')]
  const {container,rerender}=render(<CapstoneAssistantThread {...props} isRunning events={initial}/>)
  const live=()=>container.querySelector('.reader-progress-live')?.textContent
  expect(live()).toBe('')
  const input=screen.getByLabelText('Thread 指令')
  act(()=>input.focus())
  const latest=[...initial,note(5,'已收到十六份。','progress'),note(6,'接下来核对单位。')]
  rerender(<CapstoneAssistantThread {...props} isRunning events={latest}/>)
  const section=screen.getByLabelText('关键进展')
  expect(section.querySelectorAll(':scope > .reader-update')).toHaveLength(5)
  expect(section.querySelectorAll(':scope > .reader-update time.reader-update-time')).toHaveLength(5)
  expect(section.querySelector(':scope > .reader-update time.reader-update-time')?.textContent).toMatch(/^\+\d+\.\ds$/)
  expect(section.querySelector(':scope > [data-kind=limit]')?.textContent).toContain('本次缺少')
  expect(section.textContent).toContain('收到八份。')
  expect(section.textContent).toContain('已收到十六份。')
  expect(document.activeElement).toBe(input)
  expect(container.querySelector('.capstone-chat-placeholder')).toBeNull()
  await waitFor(()=>expect(live()).toBe('已收到十六份。 接下来核对单位。'))
  rerender(<CapstoneAssistantThread {...props} isRunning connectionState="reconnecting" events={latest}/>)
  expect(section.textContent).toContain('正在同步进展')
  rerender(<CapstoneAssistantThread {...props} isRunning connectionState="live" events={[...latest,note(7,'补齐历史。')]}/>)
  await waitFor(()=>expect(live()).toBe(''))
  expect(section.textContent).toContain('补齐历史。')
  expect(document.activeElement).toBe(input)
  rerender(<CapstoneAssistantThread {...props} isRunning connectionState="live"
    events={[...latest,note(7,'补齐历史。'),note(8,'新的核对方向。')]}/>)
  await waitFor(()=>expect(live()).toBe('新的核对方向。'))
})

it('leaves the trace available on demand and does not preview diagnostics under an update',()=>{
  const events = [start, envelope(2,'runtime_action',{phase:'started'}), note(3,'检查范围。'), envelope(4,'runtime_action',{
    phase:'response_completed',response_kind:'tools',response_intent:'核对指标定义',
  })]
  const {container}=render(<CapstoneAssistantThread {...props} isRunning events={events}/>)
  const trace = container.querySelector<HTMLDetailsElement>('details.capstone-chat-activity')!
  expect(trace.open).toBe(false)
  expect(screen.queryByLabelText('执行过程预览')).toBeNull()
  expect(screen.queryByText('核对指标定义')).toBeNull()
  fireEvent.click(trace.querySelector('summary')!)
  expect(trace.open).toBe(true)
  expect(screen.getByText('核对指标定义')).toBeTruthy()
  fireEvent.click(trace.querySelector('summary')!)
  expect(trace.open).toBe(false)
  expect(screen.queryByLabelText('执行过程预览')).toBeNull()
})

it('keeps current progress visible after completion and copies only the answer',async()=>{
  const events=[start,note(2,'检查范围。'),finished,note(11,'过期更新。')]
  const copy=vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:copy}})
  const messages=projectAssistantMessages(events)
  expect(messages).toHaveLength(1)
  expect(messages[0].content).toEqual([{type:'text',text:'正式答复。'}])
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events}/>)
  const section=screen.getByLabelText('关键进展')
  expect(section.querySelector('details')).toBeNull()
  expect(section.querySelectorAll(':scope > .reader-update')).toHaveLength(1)
  expect(section.textContent).toContain('检查范围。')
  expect(section.querySelector('time.reader-update-time')?.textContent).toMatch(/^\+\d+\.\ds$/)
  expect(section.textContent).not.toContain('过期更新')
  fireEvent.click(screen.getByRole('button',{name:'复制回答'}))
  await waitFor(()=>expect(copy).toHaveBeenCalledWith('正式答复。'))
})

it('keeps the corrected scope after interruption without restoring a stale limit',()=>{
  const events=[start,note(2,'旧限制','limit'),note(3,'按新范围核对','applied',2),note(4,'新月份','intent',2),
    envelope(5,'attempt_cancelled',{answer:'已停止。'})]
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events}/>)
  const section=screen.getByLabelText('关键进展')
  expect(section.dataset.state).toBe('stopped')
  expect(section.querySelector(':scope > [data-kind=limit]')).toBeNull()
  expect(section.querySelector('details')?.textContent).toContain('旧限制')
  expect(section.querySelector(':scope > [data-kind=applied]')?.textContent).toContain('按新范围核对')
  expect(section.querySelector(':scope > [data-kind=intent]')?.textContent).toContain('新月份')
})

it('keeps the reading position and offers a jump when a live update arrives below it',()=>{
  const {rerender}=render(<CapstoneAssistantThread {...props} isRunning events={[start]}/>)
  const panel=screen.getByRole('region',{name:'会话内容'})
  Object.defineProperties(panel,{clientHeight:{value:250},scrollHeight:{value:1500}})
  panel.scrollTop=250
  fireEvent.wheel(panel,{deltaY:-25})
  panel.scrollTop=225
  fireEvent.scroll(panel)
  rerender(<CapstoneAssistantThread {...props} isRunning events={[start,note(2,'新记录')]}/>)
  expect(panel.scrollTop).toBe(225)
  fireEvent.click(screen.getByRole('button',{name:/有新进展/}))
  expect(panel.scrollTop).toBe(1250)
})

it('merges state-view steps in place with cumulative elapsed timing and no boilerplate prefixes', () => {
  const events = [
    envelope(1, 'attempt_started', {}, '2026-12-19T12:00:00.000Z'),
    note(2, '检索已验证切片视图', 'step', 1, {step: 1, phase: 'active', action: '检索已验证切片视图', wake_reason: 'instruction'}, '2026-12-19T12:00:01.200Z'),
    note(3, '检索已验证切片视图 · 返回 8 项', 'step', 1, {step: 1, phase: 'done', action: '检索已验证切片视图', outcome: '返回 8 项', wake_reason: 'instruction'}, '2026-12-19T12:00:04.500Z'),
    note(4, '执行本地多序列对齐计算', 'step', 1, {step: 2, phase: 'active', action: '执行本地多序列对齐计算', wake_reason: 'results'}, '2026-12-19T12:01:02.000Z'),
    note(5, '执行本地多序列对齐计算 · 对齐 1440 点', 'step', 1, {step: 2, phase: 'done', action: '执行本地多序列对齐计算', outcome: '对齐 1440 点', wake_reason: 'results'}, '2026-12-19T12:01:04.200Z'),
  ]
  render(<CapstoneAssistantThread {...props} isRunning events={events} />)
  const section = screen.getByLabelText('关键进展')
  const rows = section.querySelectorAll(':scope > .reader-update')
  expect(rows).toHaveLength(2)
  expect(rows[0].querySelector('time')?.textContent).toBe('+4.5s')
  expect(rows[0].textContent).toContain('检索已验证切片视图')
  expect(rows[0].textContent).toContain('返回 8 项')
  expect(rows[1].querySelector('time')?.textContent).toBe('+1m 04s')
  expect(rows[1].textContent).toContain('对齐 1440 点')
  expect(section.textContent).not.toContain('读取进展')
  expect(section.textContent).not.toContain('步骤')
  expect(section.textContent).not.toContain('目的：')
  expect(section.textContent).not.toContain('结果：')
})

it('groups identical finished searches without hiding changed results', () => {
  const events = [
    envelope(1, 'attempt_started', {}, '2026-12-19T12:00:00.000Z'),
    ...[6, 6, 13].map((n, i) => note(i + 2, `检索指标 · 返回 ${n} 项`, 'step', 1,
      {step: i + 1, phase: 'done', action: '检索指标', outcome: `返回 ${n} 项`},
      `2026-12-19T12:00:0${i + 1}.000Z`)),
  ]
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events} />)
  const rows = screen.getByLabelText('关键进展').querySelectorAll(':scope > .reader-update')
  expect(rows).toHaveLength(2)
  expect(rows[0].textContent).toContain('返回 6 项 ×2')
  expect(rows[1].textContent).toContain('返回 13 项')
})

it('coalesces consecutive identical limited retry steps into a single counted row', () => {
  const events = [
    envelope(1, 'attempt_started', {}, '2026-12-19T12:00:00.000Z'),
    note(2, '重查参数 · 受限待调整', 'step', 1, {step: 1, phase: 'limited', action: '重查参数', outcome: '受限待调整'}, '2026-12-19T12:00:02.000Z'),
    note(3, '重查参数 · 受限待调整', 'step', 1, {step: 2, phase: 'limited', action: '重查参数', outcome: '受限待调整'}, '2026-12-19T12:00:05.000Z'),
    note(4, '重查参数 · 受限待调整', 'step', 1, {step: 3, phase: 'limited', action: '重查参数', outcome: '受限待调整'}, '2026-12-19T12:00:08.000Z'),
    note(5, '运行基准潮流 · 观测到未收敛（已记录）', 'step', 1, {step: 4, phase: 'done', action: '运行基准潮流', outcome: '观测到未收敛（已记录）'}, '2026-12-19T12:00:12.000Z'),
  ]
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events} />)
  const section = screen.getByLabelText('关键进展')
  const rows = section.querySelectorAll(':scope > .reader-update')
  expect(rows).toHaveLength(2)
  expect(rows[0].textContent).toContain('受限待调整 ×3')
  expect(rows[1].textContent).toContain('观测到未收敛（已记录）')
})

it('allows folding and unfolding the progress timeline while keeping a compact summary visible', () => {
  const events = [
    envelope(1, 'attempt_started', {}, '2026-12-19T12:00:00.000Z'),
    note(2, '核对指标来源 · 返回 8 项', 'step', 1, {step: 1, phase: 'done', action: '核对指标来源', outcome: '返回 8 项'}, '2026-12-19T12:00:04.200Z'),
    note(3, '本地多序列对齐计算 · 对齐 1440 点', 'step', 1, {step: 2, phase: 'done', action: '本地多序列对齐计算', outcome: '对齐 1440 点'}, '2026-12-19T12:00:16.400Z'),
    finished,
  ]
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events} />)
  const section = screen.getByLabelText('关键进展')
  expect(section.dataset.collapsed).toBe('false')
  expect(section.querySelectorAll(':scope > .reader-update')).toHaveLength(2)

  // Fold timeline.
  const collapseBtn = screen.getByRole('button', {name: '收起执行进展'})
  expect(collapseBtn.getAttribute('aria-expanded')).toBe('true')
  fireEvent.click(collapseBtn)
  expect(section.dataset.collapsed).toBe('true')
  expect(section.querySelectorAll(':scope > .reader-update')).toHaveLength(0)
  const expandBtn = screen.getByRole('button', {name: '展开执行进展'})
  expect(expandBtn.getAttribute('aria-expanded')).toBe('false')
  expect(expandBtn.textContent).toContain('2 步')
  expect(expandBtn.textContent).toContain('+16.4s')
  expect(expandBtn.textContent).toContain('本地多序列对齐计算')

  // Unfold timeline again.
  fireEvent.click(expandBtn)
  expect(section.dataset.collapsed).toBe('false')
  expect(section.querySelectorAll(':scope > .reader-update')).toHaveLength(2)
})

it('renders a collapsed instance prior row and expands inline to show experience and Atlas details', () => {
  const priorPayload = {
    gateway: '本机联调',
    counts: {recipes: 1, cards: 0, quirks: 1, atlas: 2},
    experience: [
      {
        kind: 'recipe',
        title: '安徽电网新能源出力查询',
        detail: '工具 query_object_measure_series · 对象 安徽电网(0101340000) · 指标 16012001:调度口径风电有功功率',
        status: 'active',
        hit_count: 3,
      },
      {
        kind: 'quirk',
        title: '单位未显式返回',
        detail: '16012001 源端未显式返回 unit，行业常规为 MW',
        status: 'stale',
      },
    ],
    atlas: [
      {kind: 'object', title: '安徽电网', detail: '电网 · id=0101340000'},
      {kind: 'metric', title: '调度口径风电有功功率', detail: 'id=16012001 · SG_CON_PWRGRID_B'},
    ],
  }
  const events = [
    envelope(1, 'attempt_started', {}, '2026-12-20T12:00:00.000Z'),
    note(2, '载入实例先验（本机联调）：1 条配方 · 1 条特征 · 2 项 Atlas 锚点', 'prior', 1, {prior: priorPayload}, '2026-12-20T12:00:00.100Z'),
    note(3, '查询安徽电网时序 · 返回 1440 点', 'step', 1, {step: 1, phase: 'done', action: '查询安徽电网时序', outcome: '返回 1440 点'}, '2026-12-20T12:00:03.200Z'),
    finished,
  ]
  render(<CapstoneAssistantThread {...props} isRunning={false} events={events} />)
  const section = screen.getByLabelText('关键进展')
  const priorRow = section.querySelector(':scope > [data-kind="prior"]')
  expect(priorRow).toBeTruthy()
  expect(priorRow?.textContent).toContain('载入实例先验')
  expect(priorRow?.textContent).toContain('本机联调')
  expect(priorRow?.textContent).toContain('1 配方 · 1 特征 · 2 Atlas 锚点')
  // Collapsed by default: detail panel not rendered yet
  expect(screen.queryByRole('region', {name: '本轮载入的实例先验详情'})).toBeNull()

  // Expand inline detail panel
  const toggleBtn = screen.getByRole('button', {name: '展开实例先验详情'})
  expect(toggleBtn.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(toggleBtn)
  const panel = screen.getByRole('region', {name: '本轮载入的实例先验详情'})
  expect(panel.textContent).toContain('本空间已验证经验')
  expect(panel.textContent).toContain('安徽电网新能源出力查询')
  expect(panel.textContent).toContain('复用 3 次')
  expect(panel.textContent).toContain('待重验')
  expect(panel.textContent).toContain('国调 Atlas 目录底座')
  expect(panel.textContent).toContain('SG_CON_PWRGRID_B')
  expect(panel.textContent).toContain('非本轮权威证据')

  // Collapse again
  fireEvent.click(screen.getByRole('button', {name: '收起实例先验详情'}))
  expect(screen.queryByRole('region', {name: '本轮载入的实例先验详情'})).toBeNull()

  // Reject malformed prior payload (e.g. HTML injection)
  const badEvent = note(2, '载入实例先验', 'prior', 1, {
    prior: {...priorPayload, gateway: '<img onerror=1>'},
  })
  expect(readerUpdates([envelope(1, 'attempt_started'), badEvent], 'thr', 'run1')).toEqual([])
})
