import {afterEach, expect, it, vi} from 'vitest'
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react'
import AnswerResultView, {parseAnswerView} from './AnswerResultView'
import CapstoneAssistantThread, {projectAssistantMessages} from './CapstoneAssistantThread'
import type {EventEnvelope} from './threadProtocol'

afterEach(() => {cleanup(); localStorage.clear(); sessionStorage.clear()})

it.each(['attempt_completed', 'attempt_delivery_recovered'] as const)(
  'keeps unreadable %s resumable even with a stale complete task and summary', eventType => {
    for (const invalid of [
      {}, {answer: null}, {answer: ''},
      {answer: '{"answer":"PRIVATE"'},
      {answer: '请核对已保存的文件。', delivery_status: 'limited', limitation_code: 'reader_answer_unconfirmed'},
    ]) {
      const [message] = projectAssistantMessages([{
        eventId: 'e1', eventSeq: 1, eventType, threadId: 'thr', attemptId: 'run1',
        eventVersion: 1, runId: 'r', occurredAt: '2026-12-27T00:00:00Z', visibility: 'public',
        payload: {...invalid, answer_core_summary: 'OLD', result_refs: ['saved'], work: {task_state: {
          schema: 'capstone-task-state/1', revision_ref: 'run1', fulfillment: {outcome: 'complete', gap_count: 0},
        }}},
      }])
      const custom = (message.metadata as {custom: Record<string, unknown>}).custom
      expect(custom.taskOutcome).toBe('limited')
      expect(custom.resultRefs).toEqual(['saved'])
      expect(custom.coreReply).toBeUndefined()
      expect(custom.answerView).toBeUndefined()
      expect(JSON.stringify(message.content)).not.toMatch(/PRIVATE|OLD/)
    }
  },
)

it('renders the submitted alarm labels in the expanded structured list and table', () => {
  const labels = ['接入层', '检测算法·在线', '告警分级', '态势展示方式', '处置建议自动生成', '闭环验证']
  const entries = labels.map((s, i) => i % 2 ? '** 【' + s + '】 ** 说明' : '**【' + s + '】**说明')
  const view = {...sampleView, verdict: '** 【摘要】 ** 已核对', items: {entries},
    table: {columns: ['项目'], rows: [['** 【频率】 ** 峰值']]}}
  const {container, rerender} = render(<AnswerResultView view={view} folded />)
  expect(screen.getByText('【摘要】').tagName).toBe('STRONG')
  rerender(<AnswerResultView view={view} folded={false} />)
  for (const label of [...labels, '频率']) expect(screen.getByText('【' + label + '】').tagName).toBe('STRONG')
  expect(container.textContent).not.toContain('**')
})

it('shows bold labels in structured fields without activating HTML or changing literal expressions', () => {
  const view = {...sampleView, verdict: '**结论**', summaryPoints: ['**简报**'],
    metrics: [{label: '结果', value: '**数值**', note: 'x ** 2 + y ** 2'}],
    items: {entries: ['**【接入层】** 通过接口', '**【检测算法·在线】** 继续 **复核**', '<img src=x>']},
    table: {columns: ['**标题**'], rows: [['**表格**']]},
    limits: ['未闭合**', '`**字面值**`', '\\**保留**']}
  const {container, rerender} = render(<AnswerResultView view={view} folded={false} />)
  for (const label of ['结论','数值','【接入层】','【检测算法·在线】','复核','标题','表格'])
    expect(screen.getByText(label).tagName).toBe('STRONG')
  expect(container.querySelector('img')).toBeNull()
  for (const literal of [...view.limits, view.metrics[0].note, '<img src=x>'])
    expect(screen.getByText(literal)).toBeTruthy()
  rerender(<AnswerResultView view={view} folded />)
  expect(screen.getByText('简报').tagName).toBe('STRONG')
})

const sampleView = {
  schema: 'capstone-answer-view/1' as const,
  verdict: '2026-12-01 安徽电网新能源出力渗透率最大 64.7909%（12:53）。',
  metrics: [
    {label: '全天均值', value: '20.10%', primary: false},
    {label: '渗透率最大值', value: '64.7909%', note: '12:53（北京时间）', primary: true},
    {label: '最大值时新能源总出力', value: '28845.16407', note: '风电 940.19507 + 光伏 27904.969', primary: true},
    {label: '最大值时发受电电力', value: '44520.38', note: '含低压分布式口径', primary: true},
  ],
  table: {
    title: '分项对比',
    columns: ['分项', '12:53 数值'],
    rows: [['风电', '940.19507'], ['光伏', '27904.969']],
  },
  items: {
    title: '工程说明',
    entries: ['渗透率比值与同源量纲无关。'],
  },
  findings: ['新能源总出力全天最大 28924.2433（12:48），非渗透率最大时刻。'],
  limits: ['源接口未显式返回单位字段；按国调有功功率常规量纲一般为 MW，计算采用同源原值。'],
  basis: [
    {label: '对象', value: '安徽电网（0101340000）'},
    {label: '数据源与口径', value: '0021340000 · PwrgridConMeasure'},
  ],
}

it('validates capstone-answer-view/1 strictly and ignores invalid payloads', () => {
  expect(parseAnswerView(sampleView)?.verdict).toContain('64.7909%')
  expect(parseAnswerView({schema: 'other', verdict: 'x'})).toBeUndefined()
  expect(parseAnswerView({schema: 'capstone-answer-view/1', verdict: ''})).toBeUndefined()
  expect(parseAnswerView('plain text')).toBeUndefined()
})

it('renders completed structured answer folded by default with primary metrics and text toggle', async () => {
  const formalMarkdown = '**2026-12-01 安徽电网新能源出力渗透率最大 64.7909%（12:53）。**\n\n| 指标 | 结果 |\n| :--- | ---: |\n| 渗透率最大值 | **64.7909%** |'
  const copy = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: copy}})
  const events: EventEnvelope[] = [
    {eventId: 'e1', eventSeq: 1, eventType: 'attempt_started', threadId: 'thr', attemptId: 'run1', eventVersion: 1, runId: 'r', occurredAt: '2026-12-19T12:00:00Z', visibility: 'public', payload: {}},
    {eventId: 'e2', eventSeq: 2, eventType: 'attempt_completed', threadId: 'thr', attemptId: 'run1', eventVersion: 1, runId: 'r', occurredAt: '2026-12-19T12:00:33Z', visibility: 'public', payload: {
      answer: formalMarkdown,
      answer_core_summary: '**2026-12-01 安徽电网新能源出力渗透率最大 64.7909%（12:53）。**',
      answer_view: sampleView,
    }},
  ]
  render(<CapstoneAssistantThread disabled={false} isRunning={false} activity={[]} events={events} inlineExecution onSend={async () => {}} onCancel={async () => {}} />)
  // Default state is folded with explicit visible toggle label and only primary metrics.
  const answerCard = document.querySelector('.capstone-answer') as HTMLElement
  expect(answerCard.dataset.answerState).toBe('collapsed')
  const expandBtn = screen.getByRole('button', {name: '展开完整回答'})
  expect(expandBtn.textContent).toBe('展开完整回答')
  expect(screen.getByText(sampleView.verdict)).toBeTruthy()
  expect(screen.getByText('64.7909%')).toBeTruthy()
  expect(screen.getByText('44520.38')).toBeTruthy()
  // Secondary metric, table, items, findings, limits & basis stay hidden while folded.
  expect(screen.queryByText('全天均值')).toBeNull()
  expect(screen.queryByText('分项对比')).toBeNull()
  expect(screen.queryByText(/源接口未显式返回单位字段/)).toBeNull()
  expect(screen.queryByText('口径与依据')).toBeNull()

  // Expanding reveals secondary metrics, composable table/items, findings, limits, basis, and text toggle.
  fireEvent.click(expandBtn)
  expect(answerCard.dataset.answerState).toBe('expanded')
  expect(screen.getByRole('button', {name: '折叠回答'}).textContent).toBe('折叠完整回答')
  expect(screen.getByText('全天均值')).toBeTruthy()
  expect(screen.getByText('分项对比')).toBeTruthy()
  expect(screen.getByText('工程说明')).toBeTruthy()
  expect(screen.getByText('补充发现')).toBeTruthy()
  expect(screen.getByText(/源接口未显式返回单位字段/)).toBeTruthy()
  expect(screen.getByText('口径与依据')).toBeTruthy()
  expect(screen.getByText('安徽电网（0101340000）')).toBeTruthy()

  // Copy action copies clean deterministic formal Markdown.
  fireEvent.click(screen.getByRole('button', {name: '复制回答'}))
  await waitFor(() => expect(copy).toHaveBeenCalledWith(formalMarkdown))
})

it('renders concise structured answer directly without a redundant fold toggle', () => {
  const conciseView = {
    schema: 'capstone-answer-view/1' as const,
    verdict: 'SGAI-L02 交流潮流收敛，总网损 0.0889 MW。',
    metrics: [
      {label: '总有功网损', value: '0.0889 MW', primary: true},
      {label: '节点电压范围', value: '1.0008 pu', primary: true},
    ],
    findings: [],
    limits: [],
    basis: [],
  }
  const events: EventEnvelope[] = [
    {eventId: 'e1', eventSeq: 1, eventType: 'attempt_started', threadId: 'thr', attemptId: 'run-concise', eventVersion: 1, runId: 'r', occurredAt: '2026-12-24T05:00:00Z', visibility: 'public', payload: {}},
    {eventId: 'e2', eventSeq: 2, eventType: 'attempt_completed', threadId: 'thr', attemptId: 'run-concise', eventVersion: 1, runId: 'r', occurredAt: '2026-12-24T05:00:10Z', visibility: 'public', payload: {
      answer: '**SGAI-L02 交流潮流收敛，总网损 0.0889 MW。**',
      answer_core_summary: '**SGAI-L02 交流潮流收敛，总网损 0.0889 MW。**',
      answer_view: conciseView,
    }},
  ]
  render(<CapstoneAssistantThread disabled={false} isRunning={false} activity={[]} events={events} inlineExecution onSend={async () => {}} onCancel={async () => {}} />)
  expect(screen.getByText(conciseView.verdict)).toBeTruthy()
  expect(screen.getByText('0.0889 MW')).toBeTruthy()
  expect(screen.queryByRole('button', {name: '展开完整回答'})).toBeNull()
  expect(screen.queryByRole('button', {name: '折叠回答'})).toBeNull()
})

it.each([
  JSON.stringify(sampleView) + '\n\n| index | check |\n| --- | --- |\n| 0 | test |',
  '{"schema":"capstone-answer-view/1","verdict":"UNPUBLISHED","table":{"rows":[]',
])('leaves recovery of raw protocol text to the server and never publishes a stale card', (answer) => {
  const events: EventEnvelope[] = [
    {eventId:'e1', eventSeq:1, eventType:'attempt_completed', threadId:'thr', attemptId:'run2',
      eventVersion:1, runId:'r', occurredAt:'2026-12-19T12:00:00Z', visibility:'public',
      payload:{answer, answer_view:sampleView}},
  ]
  const {container} = render(<CapstoneAssistantThread disabled={false} isRunning={false} activity={[]}
    events={events} inlineExecution onSend={async () => {}} onCancel={async () => {}} />)
  expect(screen.getByText(/答复格式异常/)).toBeTruthy()
  expect(container.textContent).not.toContain(sampleView.verdict)
  expect(container.textContent).not.toMatch(/UNPUBLISHED|capstone-answer-view|schema|index/)
  expect(container.querySelector('[data-answer-view]')).toBeNull()
})

it('keeps protocols out of every projected card and table field', () => {
  for (const field of ['{"answer":"UNPUBLISHED"}', '{"verdict":', '["UNPUBLISHED"]', '<capstone-work>UNPUBLISHED']) {
    expect(parseAnswerView({...sampleView, verdict:field})).toBeUndefined()
    const view = parseAnswerView({...sampleView, findings:[field], limits:[field], summary_points:[field],
      items:{entries:[field]}, metrics:[{label:'项目', value:field}],
      table:{columns:['数值'], rows:[[field]]}, basis:[{label:'版本',value:field}]})
    expect(view?.verdict).toBe(sampleView.verdict)
    expect(JSON.stringify(view)).not.toContain('UNPUBLISHED')
    expect(view?.metrics).toEqual([])
    expect(view?.table?.rows).toEqual([['—']])
  }
})
