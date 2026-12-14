import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ArtifactSourcesDrawer } from './ArtifactSourcesDrawer'
import type { ArtifactSourcesReport } from './artifactStudioClient'

afterEach(() => cleanup())

const sampleReport: ArtifactSourcesReport = {
  schema: 'capstone-artifact-sources/1',
  artifact_id: 'art_1',
  edit_layer_trust: 'human_or_copilot_edited',
  has_stale_sources: true,
  stale_count: 1,
  sources: [
    {
      source_id: 'src_grid',
      kind: 'grid_authority',
      trust: 'verified',
      editable: false,
      immutable_fingerprint: 'abcdef1234567890abcdef1234567890',
      display_label: 'IEEE39 潮流越限断面',
      model_id: 'ieee39',
      model_revision: 'rev_1',
      result_id: 'res_ac_1',
      evidence_refs: ['ev_1'],
      freshness: 'stale',
      stale_reason: '电网模型修订已更新',
      latest_ref: 'rev_2',
    },
    {
      source_id: 'src_gb',
      kind: 'reviewed_retrieval',
      trust: 'verified',
      editable: false,
      immutable_fingerprint: '11223344556677889900aabbccddeeff',
      display_label: '2 GiB 全网母线量测日志',
      resource_id: 'res_2gb',
      version: 3,
      digest: 'd'.repeat(64),
      bounded_slice: {
        total_bytes: 2 * 1024 * 1024 * 1024,
        slice_bytes: 2048,
        total_rows: 5000000,
        slice_rows: 200,
        truncated: true,
        pointer_only: false,
      },
      freshness: 'current',
    },
  ],
}

describe('ArtifactSourcesDrawer', () => {
  it('displays immutable verified provenance, GB-scale bounded slice, staleness alert, and rebind/escalate actions', () => {
    const onRebind = vi.fn()
    const onEscalate = vi.fn()

    const view = render(
      <ArtifactSourcesDrawer
        report={sampleReport}
        artifactTitle="华北潮流专题报告"
        readOnly={false}
        onRebind={onRebind}
        onEscalateRecalculate={onEscalate}
      />,
    )

    expect(screen.getByText(/上游权威只读 · 指纹不可篡改/)).toBeTruthy()
    expect(screen.getByText(/展示与编排层可编辑 · 不回写 Authority/)).toBeTruthy()
    expect(screen.getByText(/verified · abcdef123456/)).toBeTruthy()
    expect(screen.getByText(/已截取有界切片：200 \/ 5000000 行 · 原文件 2\.00 GiB 不载入编辑器/)).toBeTruthy()
    expect(screen.getByText(/上游数据已更新（当前引用版本已过期）/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /重绑最新数据/ }))
    expect(onRebind).toHaveBeenCalledWith(sampleReport.sources[0])

    fireEvent.click(screen.getByRole('button', { name: /发给主会话重算/ }))
    expect(onEscalate).toHaveBeenCalledWith(expect.stringContaining('res_ac_1'))

    // Viewer cannot rebind verified sources
    view.rerender(
      <ArtifactSourcesDrawer
        report={sampleReport}
        artifactTitle="华北潮流专题报告"
        readOnly
        onRebind={onRebind}
        onEscalateRecalculate={onEscalate}
      />,
    )
    expect(screen.queryByRole('button', { name: /重绑最新数据/ })).toBeNull()
  })
})
