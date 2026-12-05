import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import TaskPlanCriteriaList from './TaskPlanCriteriaList'
import type { NativeArtifact } from './nativeArtifacts'

const artifact: NativeArtifact = {
  schema: 'capstone-process-artifact/1',
  scope: 'instruction',
  thread_id: 'thr_child',
  run_id: 'run_1',
  turn_id: 'turn_1',
  attempt_id: 'att_1',
  work_id: 'work_child',
  task_snapshot_id: null,
  goal_revision: null,
  task_id: 'task_1',
  artifact_id: 'art_summary',
  executor_identity_sha256: 'b'.repeat(64),
  source_status: 'completed',
  file_name: 'summary.md',
  media_type: 'text/markdown',
  size_bytes: 512,
  sha256: 'a'.repeat(64),
  download_url: '/api/v1/threads/thr_child/attempts/att_1/artifacts/art_summary/content',
}

it('renders criterion verdicts with Lucide icons, explanations, and clickable product links', () => {
  const onOpenProduct = vi.fn()
  const onDownloadProduct = vi.fn()

  render(
    <TaskPlanCriteriaList
      ariaLabel="Mission 完成条件"
      items={[
        { label: '输出完整省间断面表', verdict: 'met', explanation: '已核对 121 条交流/直流记录', products: [artifact] },
        { label: '导出合规性复核表', verdict: 'unmet', explanation: '缺少蒙西断面附注', references: ['sec-2-note'] },
        { label: '人工终审确认', verdict: 'unknown' },
      ]}
      onOpenProduct={onOpenProduct}
      onDownloadProduct={onDownloadProduct}
    />,
  )

  expect(screen.getByRole('region', { name: 'Mission 完成条件' })).toBeTruthy()
  expect(screen.getByText('输出完整省间断面表')).toBeTruthy()
  expect(screen.getByText('已满足')).toBeTruthy()
  expect(screen.getByText('已核对 121 条交流/直流记录')).toBeTruthy()
  expect(screen.getByText('未满足')).toBeTruthy()
  expect(screen.getByText('缺少蒙西断面附注')).toBeTruthy()
  expect(screen.getByText('sec-2-note')).toBeTruthy()
  expect(screen.getByText('待核实')).toBeTruthy()

  // SVG vector icons rendered (zero emojis)
  expect(document.querySelectorAll('.tp-criteria-card svg').length).toBeGreaterThanOrEqual(3)

  fireEvent.click(screen.getByRole('button', { name: /查看成果 summary\.md/ }))
  expect(onOpenProduct).toHaveBeenCalledWith(artifact)

  fireEvent.click(screen.getByRole('button', { name: /下载 summary\.md/ }))
  expect(onDownloadProduct).toHaveBeenCalledWith(artifact)
})
