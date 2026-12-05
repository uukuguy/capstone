import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import TaskPlanWorkbench from './TaskPlanWorkbench'
import type { Mission } from './missions'
import type { NativeArtifact } from './nativeArtifacts'
import { HttpThreadTransport } from './threadHttpTransport'

afterEach(cleanup)

const childArtifact: NativeArtifact = {
  schema: 'capstone-process-artifact/1',
  scope: 'instruction',
  thread_id: 'thr_child_1',
  run_id: 'run_c',
  turn_id: 'turn_c',
  attempt_id: 'att_c1',
  work_id: 'work_c1',
  task_snapshot_id: null,
  goal_revision: null,
  task_id: 'task_collect',
  artifact_id: 'art_grid',
  executor_identity_sha256: 'c'.repeat(64),
  source_status: 'completed',
  file_name: 'grid_sections.csv',
  media_type: 'text/csv',
  size_bytes: 1024,
  sha256: 'd'.repeat(64),
  download_url: '/api/v1/threads/thr_child_1/attempts/att_c1/artifacts/art_grid/content',
}

it('renders Goal mode in WorkbenchShell with sticky progress bar, step cards, criteria checklist, and collapsible settings', () => {
  const onGoalControl = vi.fn()
  render(
    <TaskPlanWorkbench
      transport={new HttpThreadTransport('', '', vi.fn(), '/api/v1/threads', '2')}
      goal={{
        schema: 'capstone-work-goal/1',
        objective: '梳理华东 500kV 主变负载率',
        objective_revision: 2,
        generation: 1,
        state: 'running',
        reason: null,
        max_attempts: 8,
        attempts_admitted: 3,
        deadline_at: '2099-01-01T00:00:00Z',
        last_settled_attempt_id: 'att_2',
      }}
      goalPlan={{
        stepIndex: 1,
        criteria: ['输出主变重载明细表', '核验 N-1 校验结论'],
        criterionVerdicts: { 0: 'met', 1: 'unknown' },
        unavailableSteps: [0],
        steps: [
          { instruction: '读取主变台账', expectedResult: '生成台账 JSON' },
          { instruction: '运行基态潮流计算', expectedResult: '生成负载率报告' },
        ],
      }}
      goalObjective="梳理华东 500kV 主变负载率"
      goalDisabled={false}
      onGoalControl={onGoalControl}
    />,
  )

  expect(screen.getByRole('region', { name: '任务计划工作台' })).toBeTruthy()
  expect(screen.getByText('v2')).toBeTruthy()
  expect(screen.getByText('执行中')).toBeTruthy()
  expect(screen.getAllByText(/第 2\/2 步/).length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText(/3\/8 次/)).toBeTruthy()

  // Step cards
  const stepTwoCard = screen.getByText('运行基态潮流计算').closest('li')
  expect(stepTwoCard?.getAttribute('aria-current')).toBe('step')
  expect(screen.getByText('未完成')).toBeTruthy()
  expect(screen.getByText('已满足')).toBeTruthy()
  expect(screen.getByText('待核实')).toBeTruthy()

  // Pause goal from sticky topbar
  fireEvent.click(screen.getByRole('button', { name: '暂停目标' }))
  expect(onGoalControl).toHaveBeenCalledWith('pause_goal', {})

  // Expand collapsible settings drawer and save revised objective
  const settingsToggle = screen.getByText('修改或结束目标')
  fireEvent.click(settingsToggle)
  fireEvent.change(screen.getByLabelText('修改目标'), { target: { value: '梳理华东 500kV 主变与断面负载率' } })
  fireEvent.click(screen.getByRole('button', { name: '保存目标修改' }))
  expect(onGoalControl).toHaveBeenCalledWith('revise_goal_objective', { objective: '梳理华东 500kV 主变与断面负载率' })
})

it('renders Mission subtasks with dependency jump, child session open, artifact open, and verified downloads', () => {
  const onOpenChildSession = vi.fn()
  const onOpenArtifact = vi.fn()
  const onCopyHandoff = vi.fn()

  const mission: Mission = {
    missionId: 'mis_1',
    objective: '列出国网省间断面全量清单',
    state: 'delivered',
    revision: 3,
    planRevision: 2,
    planComplete: true,
    planConcluded: true,
    allTasksVerified: true,
    conclusionSummary: '已完成全部 121 条省间断面核验与清单交付。',
    origin: { thread_id: 'thr_parent' },
    tasks: [
      {
        id: 'task_collect',
        objective: '采集直流与交流联络线台账',
        state: 'verified',
        execution: 'single',
        dependencies: [],
        revision: 1,
        childThreadId: 'thr_child_1',
        products: [childArtifact],
      },
      {
        id: 'task_merge',
        objective: '交叉核对并生成最终清单',
        state: 'verified',
        execution: 'direct',
        dependencies: ['task_collect'],
        revision: 2,
      },
    ],
    criteria: [
      {
        label: '交流与直流断面字段完整',
        status: 'met',
        explanation: '经过源表 PG1/PG2 实取核对',
        products: [childArtifact],
      },
    ],
  }

  render(
    <TaskPlanWorkbench
      transport={new HttpThreadTransport('', '', vi.fn(), '/api/v1/threads', '2')}
      missionId="mis_1"
      missionProgress={{ mission, label: '成果可用', apply: vi.fn() }}
      onOpenChildSession={onOpenChildSession}
      onOpenArtifact={onOpenArtifact}
      onCopyHandoff={onCopyHandoff}
    />,
  )

  expect(screen.getByRole('region', { name: '任务计划工作台' })).toBeTruthy()
  expect(screen.getAllByText('成果可用').length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText('子会话 Instruction')).toBeTruthy()
  expect(screen.getByText('主会话直办')).toBeTruthy()

  // Click dependency chip highlights referenced subtask card
  fireEvent.click(screen.getByRole('button', { name: /依赖第 1 项/ }))
  const targetCard = screen.getByText('采集直流与交流联络线台账').closest('li')
  expect(targetCard?.className).toContain('is-highlighted')

  // Open child session & artifact jumps
  fireEvent.click(screen.getByRole('button', { name: /打开子会话/ }))
  expect(onOpenChildSession).toHaveBeenCalledWith('thr_child_1')

  fireEvent.click(screen.getAllByRole('button', { name: /查看关联成果|查看成果 grid_sections\.csv/ })[0])
  expect(onOpenArtifact).toHaveBeenCalledWith(childArtifact)

  // Handoff copy button
  fireEvent.click(screen.getByRole('button', { name: '复制 Mission 续作引用' }))
  expect(onCopyHandoff).toHaveBeenCalledWith('mis_1', 3)
})
