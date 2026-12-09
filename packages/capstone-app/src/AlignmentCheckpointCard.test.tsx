import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AlignmentCheckpointCard, { AlignmentAutoContinueSetting, AlignmentInteractionContext } from './AlignmentCheckpointCard'
import AlignmentModeToggle from './AlignmentModeToggle'
import MarkdownContent from './MarkdownContent'
import ContextWorkbench from './ContextWorkbench'
import type { AlignmentCheckpointPayload } from './alignmentCheckpoint'
import type { InputCatalog, InputDraft } from './threadInput'

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.useRealTimers()
})

const PAYLOAD: AlignmentCheckpointPayload = {
  schema: 'capstone-alignment-checkpoint/1',
  checkpoint_id: 'acp_' + 'b'.repeat(20),
  source_attempt_id: 'attempt_source_1',
  reason: 'ambiguity',
  summary: '已定位千松坝站，需要确认按调度省网还是行政省份口径汇总。',
  confirmed_anchors: [{ label: '站名', value: '千松坝站 · 500kV' }],
  estimated_scope: '1 省网 · 7 天',
  decisions: [
    {
      id: 'scope',
      title: '归属口径',
      multi_select: false,
      recommended: ['dispatch'],
      options: [
        { id: 'dispatch', label: '调度省网归属', hint: '国调运行常用口径' },
        { id: 'admin', label: '行政省份归属', hint: '按地理行政区划统计' },
      ],
    },
  ],
  remember_default: true,
}

describe('AlignmentCheckpointCard & AlignmentModeToggle', () => {
  it('preselects recommended options and submits in one click', async () => {
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond }}>
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    const radios = screen.getAllByRole('radio')
    expect(radios[0].getAttribute('aria-checked')).toBe('true')
    expect(radios[1].getAttribute('aria-checked')).toBe('false')
    expect((screen.getByRole('checkbox', { name: /记住此口径/ }) as HTMLInputElement).checked).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: /按此继续/ }))
    await waitFor(() => expect(respond).toHaveBeenCalledOnce())
    expect(respond).toHaveBeenCalledWith(
      PAYLOAD,
      [{ decision_id: 'scope', title: '归属口径', option_ids: ['dispatch'], option_labels: ['调度省网归属'] }],
      undefined,
      true,
    )
  })

  it('supports arrow-key radio navigation, note expansion, remember toggle, and Cmd+Enter', async () => {
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond }}>
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    const radiogroup = screen.getByRole('radiogroup', { name: '归属口径' })
    fireEvent.keyDown(radiogroup, { key: 'ArrowRight' })
    expect(screen.getAllByRole('radio')[1].getAttribute('aria-checked')).toBe('true')

    fireEvent.click(screen.getByRole('checkbox', { name: /记住此口径/ }))
    fireEvent.click(screen.getByRole('button', { name: /补充说明/ }))
    const note = screen.getByRole('textbox', { name: '补充说明' })
    fireEvent.change(note, { target: { value: '只看昨天 24 点前' } })
    fireEvent.keyDown(note, { key: 'Enter', metaKey: true })

    await waitFor(() => expect(respond).toHaveBeenCalledOnce())
    expect(respond).toHaveBeenCalledWith(
      PAYLOAD,
      [{ decision_id: 'scope', title: '归属口径', option_ids: ['admin'], option_labels: ['行政省份归属'] }],
      '只看昨天 24 点前',
      false,
    )
  })

  it('renders inactive historical checkpoints as a single compact collapsible bar', () => {
    render(
      <AlignmentInteractionContext.Provider value={{ activeCheckpointId: 'acp_' + 'c'.repeat(20), respond: vi.fn() }}>
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    const toggle = screen.getByRole('button', { name: /确认点 · 归属口径/ })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(screen.queryByRole('button', { name: /按此继续/ })).toBeNull()

    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByText(PAYLOAD.summary)).toBeTruthy()
  })

  it('integrates with MarkdownContent and preserves normal markdown verbatim', () => {
    const normal = render(<MarkdownContent>{'## 普通标题\n\n普通段落内容'}</MarkdownContent>)
    expect(normal.container.querySelector('.alignment-card')).toBeNull()
    expect(screen.getByText('普通标题')).toBeTruthy()
    normal.unmount()

    const invalidFence = `前导文字\n\n\`\`\`capstone-alignment-checkpoint\n{"bad":true}\n\`\`\``
    const fallback = render(<MarkdownContent>{invalidFence}</MarkdownContent>)
    expect(fallback.container.querySelector('.alignment-card')).toBeNull()
    expect(fallback.container.querySelector('.alignment-card-collapsed')).toBeNull()
    fallback.unmount()

    const md = `\`\`\`capstone-alignment-checkpoint\n${JSON.stringify(PAYLOAD)}\n\`\`\``
    render(
      <AlignmentInteractionContext.Provider value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond: vi.fn() }}>
        <MarkdownContent>{md}</MarkdownContent>
      </AlignmentInteractionContext.Provider>,
    )
    expect(screen.getByRole('button', { name: /按此继续/ })).toBeTruthy()
  })

  it('shows AlignmentModeToggle only when enabled and lights up active icon state cleanly', () => {
    const onToggle = vi.fn()
    const hidden = render(<AlignmentModeToggle enabled={false} active={false} onToggle={onToggle} />)
    expect(screen.queryByRole('button', { name: '协作对齐' })).toBeNull()
    hidden.unmount()

    const { rerender, container } = render(<AlignmentModeToggle enabled active={false} onToggle={onToggle} />)
    const button = screen.getByRole('button', { name: '协作对齐' })
    expect(button.getAttribute('aria-pressed')).toBe('false')
    expect(button.classList.contains('is-active')).toBe(false)
    expect(container.querySelector('.alignment-mode-toggle-dot')).toBeNull()
    fireEvent.click(button)
    expect(onToggle).toHaveBeenCalledWith(true)

    rerender(<AlignmentModeToggle enabled active onToggle={onToggle} />)
    expect(button.getAttribute('aria-pressed')).toBe('true')
    expect(button.classList.contains('is-active')).toBe(true)
    expect(container.querySelector('.alignment-mode-toggle-icon-wrap')).toBeTruthy()
    expect(container.querySelector('.alignment-mode-toggle-icon')).toBeTruthy()
    expect(container.querySelector('.alignment-mode-toggle-dot')).toBeTruthy()
  })

  it('lists and deletes alignment cards inside ContextWorkbench when expanded', async () => {
    const list = vi.fn(async () => [
      {
        schema: 'capstone-alignment-card/1' as const,
        card_id: 'card_1',
        intent_summary: '千松坝站归属查询',
        decisions: [{ title: '归属口径', choice_labels: ['调度省网归属'] }],
        anchors: [],
        source: { thread_id: 'thr_1', attempt_id: 'att_1', checkpoint_id: PAYLOAD.checkpoint_id },
        hit_count: 3,
        updated_at: '2026-12-08T00:00:00Z',
      },
    ])
    const remove = vi.fn(async () => {})
    const catalog: InputCatalog = {
      schema: 'capstone-thread-input-catalog/1',
      revision: 'rev',
      context_id: 'ctx',
      selection_revision: 'sel',
      objects: [],
      materials: [],
      resource_profiles: {},
      operations: [],
      alignment_mode: { enabled: true },
    }
    const draft: InputDraft = { mode: 'capstone', work_mode: 'aligned', context: { include_refs: [], exclude_refs: [] } }
    render(
      <ContextWorkbench
        lens="task"
        onLensChange={() => {}}
        catalog={catalog}
        draft={draft}
        taskContext={<div />}
        modelContext={<div />}
        alignmentCards={{ enabled: true, list, remove }}
      />,
    )

    fireEvent.click(screen.getByText('工作空间口径记忆'))
    await waitFor(() => expect(screen.getByText('千松坝站归属查询')).toBeTruthy())
    expect(list).toHaveBeenCalledOnce()

    fireEvent.click(screen.getByRole('button', { name: '删除口径卡' }))
    await waitFor(() => expect(remove).toHaveBeenCalledWith('card_1'))
    expect(screen.queryByText('千松坝站归属查询')).toBeNull()
  })

  it('auto-continues with recommended defaults after timeout without saving a card silently', async () => {
    vi.useFakeTimers()
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider
        value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond, defaultAutoContinueSeconds: 15 }}
      >
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    expect(screen.getByRole('status').textContent).toContain('15 秒后按推荐继续')
    await vi.advanceTimersByTimeAsync(15_200)
    expect(respond).toHaveBeenCalledOnce()
    expect(respond).toHaveBeenCalledWith(
      PAYLOAD,
      [{ decision_id: 'scope', title: '归属口径', option_ids: ['dispatch'], option_labels: ['调度省网归属'] }],
      undefined,
      false,
    )
  })

  it('pauses auto-continue on user interaction, note opening, or manual pause', async () => {
    vi.useFakeTimers()
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider
        value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond, defaultAutoContinueSeconds: 15 }}
      >
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    fireEvent.click(screen.getByRole('button', { name: '暂停' }))
    expect(screen.getByText('已暂停自动继续')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(20_000)
    expect(respond).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: '恢复' }))
    expect(screen.getByRole('status').textContent).toContain('15 秒后按推荐继续')
    fireEvent.click(screen.getByRole('radio', { name: /行政省份归属/ }))
    expect(screen.getByText('已暂停自动继续')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(20_000)
    expect(respond).not.toHaveBeenCalled()
  })

  it('persists configured wait time across card selector and settings control, and supports manual-only (0s)', async () => {
    vi.useFakeTimers()
    const respond = vi.fn(async () => {})
    render(
      <>
        <AlignmentAutoContinueSetting defaultSeconds={30} />
        <AlignmentInteractionContext.Provider
          value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond, defaultAutoContinueSeconds: 30 }}
        >
          <AlignmentCheckpointCard payload={PAYLOAD} />
        </AlignmentInteractionContext.Provider>
      </>,
    )

    const cardSelect = screen.getByLabelText('自动继续等待时间') as HTMLSelectElement
    const settingsSelect = screen.getByLabelText('确认卡自动继续等待时间') as HTMLSelectElement
    expect(cardSelect.value).toBe('30')
    expect(settingsSelect.value).toBe('30')

    fireEvent.change(cardSelect, { target: { value: '60' } })
    expect(localStorage.getItem('capstone.alignment.auto-continue-seconds')).toBe('60')
    expect(settingsSelect.value).toBe('60')

    fireEvent.change(settingsSelect, { target: { value: '0' } })
    expect(cardSelect.value).toBe('0')
    expect(screen.getByText('等待手动确认')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(120_000)
    expect(respond).not.toHaveBeenCalled()
  })

  it('starts paused for stale historical checkpoints', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-08T12:00:00Z'))
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider
        value={{
          activeCheckpointId: PAYLOAD.checkpoint_id,
          respond,
          defaultAutoContinueSeconds: 30,
          checkpointOccurredAt: Date.now() - 180_000,
        }}
      >
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    expect(screen.getByText('历史确认点 · 等待手动确认')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(respond).not.toHaveBeenCalled()
  })
})
