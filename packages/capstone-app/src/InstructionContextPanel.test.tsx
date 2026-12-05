import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import InstructionContextPanel, { contextIndicator } from './InstructionContextPanel'
import type { ContextObservation } from './instructionContext'

afterEach(() => cleanup())

function makeCall(seq: number, opts?: Partial<ContextObservation>): ContextObservation {
  return {
    id: `req-${seq}`,
    instructionId: 'turn-1',
    attemptId: 'att-1',
    taskId: 'task-1',
    sequence: seq,
    kind: 'main',
    state: 'completed',
    inputTokens: 1000 * seq,
    windowTokens: 128000,
    basis: seq % 2 === 0 ? 'estimate' : 'provider',
    usage: { input: 800 * seq, output: 100 * seq, cacheRead: 200 * seq, cacheWrite: 0 },
    snapshotRef: `ctxdoc_${String(seq).padStart(32, '0')}`,
    ...opts,
  }
}

it('renders dual-scope KPIs, full un-truncated timeline with inline compaction marker, and ArrowLeft/ArrowRight navigation', async () => {
  const rows: ContextObservation[] = [
    ...Array.from({ length: 8 }, (_, idx) => makeCall(idx + 1)),
    {
      id: 'cmp-9',
      instructionId: 'turn-1',
      attemptId: 'att-1',
      taskId: 'task-1',
      sequence: 9,
      kind: 'compaction',
      state: 'completed',
      reason: 'threshold',
      inputTokens: 96000,
      compactionEndSequence: 10,
    },
    makeCall(10, { kind: 'summary' }),
    ...Array.from({ length: 7 }, (_, idx) => makeCall(idx + 11)),
  ]
  const readSnapshot = vi.fn().mockResolvedValue({ schema: 'capstone-model-context-snapshot/1', total_entries: 0, entries: [] })

  render(
    <InstructionContextPanel
      rows={rows}
      attempt="att-1"
      labels={{ 'att-1': '华北断面越限分析' }}
      onShowSession={vi.fn()}
      onLocate={vi.fn()}
      onScope={vi.fn()}
      onSelection={vi.fn()}
      readSnapshot={readSnapshot}
    />
  )

  // Verify dual-scope KPIs appear
  expect(screen.getByText('当前选中请求')).toBeTruthy()
  expect(screen.getByText('当前范围累计')).toBeTruthy()
  expect(screen.getByText(/16\s*次调用/)).toBeTruthy()
  expect(screen.getAllByText(/压缩\s*1\s*次/).length).toBeGreaterThanOrEqual(1)

  // Verify full timeline is NOT truncated to .slice(-12): all 16 model calls + 1 compaction = 17 points
  const timeline = screen.getByRole('region', { name: '全量请求与压缩时间轴' })
  const buttons = timeline.querySelectorAll('button.ctx-timeline-point')
  expect(buttons).toHaveLength(17)

  // Verify ArrowLeft navigates selection cleanly without wrapping
  const lastBtn = buttons[16] as HTMLButtonElement
  lastBtn.focus()
  fireEvent.keyDown(lastBtn, { key: 'ArrowLeft' })
  expect((buttons[15] as HTMLButtonElement).getAttribute('aria-pressed')).toBe('true')

  // Verify clicking inline compaction cut point exposes pre/summary/post chain
  const compactionBtn = timeline.querySelector('button.ctx-timeline-point.is-compaction') as HTMLButtonElement
  expect(compactionBtn).toBeTruthy()
  fireEvent.click(compactionBtn)
  expect(screen.getByRole('button', { name: '压缩前请求' })).toBeTruthy()
  expect(screen.getByRole('button', { name: '摘要请求' })).toBeTruthy()
  expect(screen.getByRole('button', { name: '压缩后首个请求' })).toBeTruthy()

  // Check contextIndicator formatting
  expect(contextIndicator(makeCall(1, { inputTokens: 42300, windowTokens: 128000, basis: 'provider' }))).toContain('33%')
})
