import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import ContextWorkbench, { resolveContextEntryLens, type ContextLens } from './ContextWorkbench'
import TaskContextPanel from './TaskContextPanel'
import InstructionContextPanel from './InstructionContextPanel'
import type { ContextObservation } from './instructionContext'
import type { InputCatalog, InputDraft } from './threadInput'
import type { ProductRef } from './threadProducts'
import type { EventEnvelope } from './threadProtocol'

const productRef: ProductRef = {
  schema: 'capstone-product-ref/1',
  thread_id: 'thr_1',
  product_id: 'prod_grid_case39',
  origin: 'domain_result',
  scope: 'instruction',
  event_seq: 4,
  revision: null,
  digest: 'a'.repeat(64),
  work_id: 'work_1',
  attempt_id: 'att_1',
  producer_attempt_id: 'att_1',
}

const sampleCatalog: InputCatalog = {
  schema: 'capstone-thread-input-catalog/1',
  revision: 'rev_1',
  context_id: 'ctx_1',
  selection_revision: 'sel_1',
  objects: [
    {
      object_id: 'obj_case39',
      model_id: 'ieee_39_bus',
      model_revision: 'r2',
      implementation_family: 'pandapower',
    },
  ],
  materials: [
    {
      material_id: 'material_' + 'b'.repeat(32),
      display_name: 'load_profile.csv',
      size_bytes: 2048,
      media_type: 'text/csv',
    },
  ],
  resource_profiles: {},
  operations: [],
  data_gateway: {
    available: true,
    connection_name: '华东网省主站',
    instance_name: 'grid-gw-01',
    data_source_label: 'CIM/E 实时库',
    environment_label: 'cloud-dev',
  },
  llm_profiles: {
    default_profile_id: 'deepseek-reasoner',
    profiles: [
      {
        id: 'deepseek-reasoner',
        label: 'DeepSeek R1',
        model: 'deepseek-reasoner',
        available: true,
      },
    ],
  },
}

const initialDraft: InputDraft = {
  mode: 'capstone',
  llm_profile_id: 'deepseek-reasoner',
  context: { include_refs: [], exclude_refs: [] },
  material_refs: [],
  context_product_refs: [
    {
      ref: productRef,
      purpose: 'historical-context',
      excerpt: { max_bytes: 4096 },
    },
  ],
}

const sampleObs: ContextObservation = {
  id: 'call_1',
  kind: 'main',
  sequence: 1,
  attemptId: 'att_1',
  instructionId: 'turn_1',
  state: 'completed',
  basis: 'provider',
  inputTokens: 12000,
  windowTokens: 128000,
  usage: { input: 9000, cacheRead: 3000, cacheWrite: 0, output: 600 },
}

const taskStateBefore = {
  schema: 'capstone-task-state/1',
  task: { thread_id: 'thr_1', work_id: 'work_1' },
  revision_ref: 'att_0',
  previous_revision_ref: null,
  open_items: [],
}
const taskStateAfter = {
  ...taskStateBefore,
  revision_ref: 'att_1',
  previous_revision_ref: 'att_0',
  business_report: { completed: ['完成 39 节点潮流基态校核'] },
}
const taskEvents: EventEnvelope[] = [
  {
    eventId: 'ev_1',
    eventSeq: 1,
    eventType: 'attempt_completed',
    eventVersion: 1,
    threadId: 'thr_1',
    runId: 'run_1',
    attemptId: 'att_0',
    occurredAt: '2026-12-05T12:00:00Z',
    visibility: 'public',
    payload: { work_id: 'work_1', work: { task_state: taskStateBefore } },
  },
]

it('resolves smart entry lenses for tab, composer indicator, and trace icon', () => {
  expect(resolveContextEntryLens('tab')).toBe('task')
  expect(resolveContextEntryLens('composer_indicator')).toBe('model')
  expect(resolveContextEntryLens('trace_icon')).toBe('model')
})

it('renders Task Context inputs, read-only environment, embedded TaskContextPanel, and switches to Model Request lens', () => {
  const onRemoveMaterial = vi.fn()
  const onOpenProductRef = vi.fn()

  function Harness() {
    const [lens, setLens] = useState<ContextLens>('task')
    const [draft, setDraft] = useState<InputDraft>(initialDraft)
    return (
      <ContextWorkbench
        lens={lens}
        onLensChange={setLens}
        catalog={sampleCatalog}
        draft={draft}
        onDraftChange={setDraft}
        onRemoveMaterial={onRemoveMaterial}
        onOpenProductRef={onOpenProductRef}
        taskContext={
          <TaskContextPanel
            events={taskEvents}
            workId="work_1"
            work={{ task_state: taskStateAfter }}
            labels={{ att_0: '加载电网', att_1: '潮流计算' }}
            onLocate={vi.fn()}
          />
        }
        modelContext={
          <InstructionContextPanel
            rows={[sampleObs]}
            labels={{ att_1: '潮流计算' }}
            onShowSession={vi.fn()}
            onLocate={vi.fn()}
            onScope={vi.fn()}
            onSelection={vi.fn()}
          />
        }
      />
    )
  }

  render(<Harness />)

  expect(screen.getByRole('region', { name: '上下文双视角工作台' })).toBeTruthy()
  expect(screen.getByRole('tab', { name: /任务上下文/ }).getAttribute('aria-selected')).toBe('true')
  expect(screen.getByRole('tab', { name: /模型请求/ }).getAttribute('aria-selected')).toBe('false')

  // Uploaded materials: check and remove
  const matCheckbox = screen.getByRole('checkbox', { name: '读取资料 load_profile.csv' }) as HTMLInputElement
  expect(matCheckbox.checked).toBe(false)
  fireEvent.click(matCheckbox)
  expect(matCheckbox.checked).toBe(true)

  fireEvent.click(screen.getByRole('button', { name: '移除资料 load_profile.csv' }))
  expect(onRemoveMaterial).toHaveBeenCalledWith('material_' + 'b'.repeat(32))

  // Model object include / exclude / auto
  const includeBtn = screen.getByRole('button', { name: '包含模型对象 ieee_39_bus' })
  fireEvent.click(includeBtn)
  expect(includeBtn.getAttribute('aria-pressed')).toBe('true')

  // Historical product ref: open in Products tab and remove
  expect(screen.getByText('prod_grid_case39')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '查看引用成果 prod_grid_case39' }))
  expect(onOpenProductRef).toHaveBeenCalledWith(productRef)
  fireEvent.click(screen.getByRole('button', { name: '取消引用 prod_grid_case39' }))
  expect(screen.queryByText('prod_grid_case39')).toBeNull()

  // Read-only environment summary
  expect(screen.getByText(/华东网省主站/)).toBeTruthy()
  expect(screen.getByText(/DeepSeek R1/)).toBeTruthy()

  // Embedded TaskContextPanel content
  expect(screen.getByText('完成 39 节点潮流基态校核')).toBeTruthy()

  // Switch to Model Request lens
  fireEvent.click(screen.getByRole('tab', { name: /模型请求/ }))
  expect(screen.getByRole('tab', { name: /模型请求/ }).getAttribute('aria-selected')).toBe('true')
  expect(screen.getByRole('region', { name: '上下文观察' })).toBeTruthy()
  expect(screen.queryByText('当前组装输入（下轮发送生效）')).toBeNull()
})
