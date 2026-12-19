import {afterEach, expect, it, vi} from 'vitest'
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react'
import {parseAnswerView} from './AnswerResultView'
import CapstoneAssistantThread from './CapstoneAssistantThread'
import type {EventEnvelope} from './threadProtocol'

afterEach(() => {cleanup(); localStorage.clear(); sessionStorage.clear()})

const sampleView = {
  schema: 'capstone-answer-view/1' as const,
  verdict: '2026-12-01 安徽电网新能源出力渗透率最大 64.7909%（12:53）。',
  metrics: [
    {label: '渗透率最大值', value: '64.7909%', note: '12:53（北京时间）'},
    {label: '最大值时新能源总出力', value: '28845.16407', note: '风电 940.19507 + 光伏 27904.969'},
    {label: '最大值时发受电电力', value: '44520.38', note: '含低压分布式口径'},
  ],
  findings: ['新能源总出力全天最大 28924.2433（12:48），非渗透率最大时刻。'],
  limits: ['源未声明单位，数值为原始读数。'],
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

it('renders completed structured answer folded by default and expands full basis on click', async () => {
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
  // Default state is folded even for a single completed answer.
  const answerCard = document.querySelector('.capstone-answer') as HTMLElement
  expect(answerCard.dataset.answerState).toBe('collapsed')
  expect(screen.getByText(sampleView.verdict)).toBeTruthy()
  expect(screen.getByText('64.7909%')).toBeTruthy()
  expect(screen.getByText('源未声明单位，数值为原始读数。')).toBeTruthy()
  // Findings & technical basis stay hidden while folded.
  expect(screen.queryByText('口径与依据')).toBeNull()
  expect(screen.queryByText('0101340000')).toBeNull()

  // Expanding reveals findings and full basis.
  fireEvent.click(screen.getByRole('button', {name: '展开完整回答'}))
  expect(answerCard.dataset.answerState).toBe('expanded')
  expect(screen.getByText('补充发现')).toBeTruthy()
  expect(screen.getByText('口径与依据')).toBeTruthy()
  expect(screen.getByText('安徽电网（0101340000）')).toBeTruthy()

  // Copy action copies clean deterministic formal Markdown.
  fireEvent.click(screen.getByRole('button', {name: '复制回答'}))
  await waitFor(() => expect(copy).toHaveBeenCalledWith(formalMarkdown))
})
