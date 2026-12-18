import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AlignmentCheckpointCard, { AlignmentInteractionContext } from './AlignmentCheckpointCard'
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
  schema: 'capstone-alignment-checkpoint/2',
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
  it('requires a choice and keeps memory off even when a suggestion exists', async () => {
    const respond = vi.fn(async () => {})
    render(
      <AlignmentInteractionContext.Provider value={{ activeCheckpointId: PAYLOAD.checkpoint_id, respond }}>
        <AlignmentCheckpointCard payload={PAYLOAD} />
      </AlignmentInteractionContext.Provider>,
    )

    const radios = screen.getAllByRole('radio')
    expect(radios[0].getAttribute('aria-checked')).toBe('false')
    expect(radios[1].getAttribute('aria-checked')).toBe('false')
    expect((screen.getByRole('checkbox', { name: /记住此口径/ }) as HTMLInputElement).checked).toBe(false)
    const submit = screen.getByRole('button',{name:/按此继续/}) as HTMLButtonElement
    expect(submit.disabled).toBe(true)
    fireEvent.keyDown(radios[0],{key:'Enter',metaKey:true})
    expect(respond).not.toHaveBeenCalled()
    fireEvent.click(radios[0])

    fireEvent.click(screen.getByRole('button', { name: /按此继续/ }))
    await waitFor(() => expect(respond).toHaveBeenCalledOnce())
    expect(respond).toHaveBeenCalledWith(
      PAYLOAD,
      [{ decision_id: 'scope', title: '归属口径', option_ids: ['dispatch'], option_labels: ['调度省网归属'] }],
      undefined,
      false,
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
      true,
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

  it.each(['ambiguity','cost_scope','gap_fallback'] as const)('never accepts %s after an idle period', reason => {
    vi.useFakeTimers()
    localStorage.setItem('capstone.alignment.auto-continue-seconds','30')
    const respond = vi.fn()
    const payload = {...PAYLOAD,reason,decisions:[{...PAYLOAD.decisions[0],recommended:[]}]}
    render(<AlignmentInteractionContext.Provider value={{activeCheckpointId:payload.checkpoint_id,respond}}>
      <AlignmentCheckpointCard payload={payload} />
    </AlignmentInteractionContext.Provider>)
    vi.advanceTimersByTime(1_800_000)
    expect(screen.getAllByRole('radio').every(radio=>radio.getAttribute('aria-checked')==='false')).toBe(true)
    fireEvent.click(screen.getAllByRole('radio')[1])
    vi.advanceTimersByTime(1_800_000)
    expect(respond).not.toHaveBeenCalled()
  })

  it('unlocks on failure and never duplicates a submission', async () => {
    const respond = vi.fn().mockRejectedValueOnce(new Error('发送失败')).mockResolvedValue(undefined)
    render(<AlignmentInteractionContext.Provider value={{activeCheckpointId:PAYLOAD.checkpoint_id,respond}}>
      <AlignmentCheckpointCard payload={PAYLOAD} />
    </AlignmentInteractionContext.Provider>)
    fireEvent.click(screen.getAllByRole('radio')[0])
    fireEvent.click(screen.getByRole('button',{name:/按此继续/}))
    expect((await screen.findByRole('alert')).textContent).toBe('发送失败')
    const button = screen.getByRole('button',{name:/按此继续/})
    fireEvent.click(button)
    fireEvent.click(button)
    await screen.findByText('已提交')
    fireEvent.keyDown(button,{key:'Enter',metaKey:true})
    expect(respond).toHaveBeenCalledTimes(2)
  })

  it('can clear all optional selections and cannot carry them to a different question', () => {
    const show = (id: string) => <AlignmentInteractionContext.Provider value={{activeCheckpointId:id,respond:vi.fn()}}>
      <AlignmentCheckpointCard payload={{...PAYLOAD,checkpoint_id:id,decisions:[{...PAYLOAD.decisions[0],multi_select:true}]}} />
    </AlignmentInteractionContext.Provider>
    const view = render(show(PAYLOAD.checkpoint_id))
    const enabled = () => !(screen.getByRole('button',{name:/按此继续/}) as HTMLButtonElement).disabled
    const option = screen.getByRole('checkbox',{name:/行政省份归属/})
    fireEvent.click(option)
    expect(enabled()).toBe(true)
    fireEvent.click(option)
    expect(enabled()).toBe(false)
    fireEvent.click(option)
    view.rerender(show('acp_'+'e'.repeat(20)))
    expect(enabled()).toBe(false)
  })

  it.each([true,false])('replays the admitted response without guessing from recommendations (%s)', selected => {
    const choices = new Map(selected ? [['scope',['admin']]] : [])
    const receipts = new Map([[PAYLOAD.source_attempt_id+'-'+PAYLOAD.checkpoint_id,choices]])
    render(<AlignmentInteractionContext.Provider value={{activeCheckpointId:PAYLOAD.checkpoint_id,receipts,respond:vi.fn()}}>
      <AlignmentCheckpointCard payload={PAYLOAD} />
    </AlignmentInteractionContext.Provider>)
    fireEvent.click(screen.getByRole('button',{name:/确认点 · 归属口径/}))
    expect(screen.getByText(selected ? '已确认' : '已补充说明')).toBeTruthy()
    expect(screen.queryByText(/已选择「调度省网归属」/)).toBeNull()
    expect(!!screen.queryByText(/已选择「行政省份归属」/)).toBe(selected)
    expect(screen.queryByRole('radio')).toBeNull()
  })
})
