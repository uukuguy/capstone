import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ArtifactCopilotOutcomeCard, useArtifactCopilotScene } from './ArtifactCopilotScene'
import { CopilotSceneContext, CopilotScenes, useCopilotScenes } from './copilot/scenes'
import type { InteractiveArtifactRecord } from './artifactStudioClient'

afterEach(() => cleanup())

const sampleArtifacts: InteractiveArtifactRecord[] = [
  {
    artifact_id: 'art_1',
    workspace_id: 'enterprise',
    thread_id: 'thr_1',
    folder_id: null,
    artifact_type: 'page',
    title: '华北电网运行简报',
    source_file_name: 'report.html',
    origin_channel: 'main_thread',
    lifecycle_state: 'draft',
    pinned: false,
    working_revision: 3,
    latest_published_rev: 0,
    pending_comment_count: 1,
    updated_at: '2026-12-14T08:00:00Z',
  },
  {
    artifact_id: 'art_2',
    workspace_id: 'enterprise',
    thread_id: 'thr_1',
    folder_id: null,
    artifact_type: 'slides',
    title: '汇报演示稿',
    source_file_name: 'deck.oa.zip',
    origin_channel: 'copilot',
    lifecycle_state: 'published',
    pinned: false,
    working_revision: 1,
    latest_published_rev: 2,
    pending_comment_count: 0,
    updated_at: '2026-12-14T08:10:00Z',
  },
]

function Harness({
  role = 'editor',
  selectedId = 'art_1',
  onSelect = () => {},
  onEscalate = () => {},
}: {
  role?: 'owner' | 'editor' | 'viewer'
  selectedId?: string
  onSelect?: (a: InteractiveArtifactRecord) => void
  onEscalate?: (draft: string) => void
}) {
  const selected = sampleArtifacts.find(item => item.artifact_id === selectedId) ?? sampleArtifacts[0]
  useArtifactCopilotScene({
    active: true,
    artifacts: sampleArtifacts,
    selected,
    role,
    anchorLabel: 'table#bus-voltages',
    onSelectArtifact: onSelect,
    onCreateArtifact: async () => sampleArtifacts[1],
    onPublishSelected: async () => 1,
    onEscalateToMainThread: onEscalate,
  })
  return <SceneInspector />
}

function SceneInspector() {
  const scenes = useCopilotScenes(testRegistry)
  const scene = scenes.find(item => item.id === 'artifact-editor')
  if (!scene) return <div>no-scene</div>
  return (
    <div>
      <div data-testid="chip-wrap">{scene.render?.(scene.current)}</div>
      <div>{scene.picker}</div>
      <div data-testid="can-write">{String(scene.authorize('write'))}</div>
    </div>
  )
}

let testRegistry = new CopilotScenes()

describe('ArtifactCopilotScene', () => {
  it('registers Single Focus Chip, switches focused artifact via picker, and enforces viewer write denial', async () => {
    testRegistry = new CopilotScenes()
    const onSelect = vi.fn()
    const onEscalate = vi.fn()

    const view = render(
      <CopilotSceneContext.Provider value={testRegistry}>
        <Harness role="editor" onSelect={onSelect} onEscalate={onEscalate} />
      </CopilotSceneContext.Provider>,
    )

    expect(screen.getByTestId('artifact-focus-chip').textContent).toContain('华北电网运行简报')
    expect(screen.getByTestId('artifact-focus-chip').textContent).toContain('草稿 rev 3')
    expect(screen.getByTestId('artifact-focus-chip').textContent).toContain('table#bus-voltages')
    expect(screen.getByTestId('can-write').textContent).toBe('true')

    fireEvent.change(screen.getByLabelText('切换副驾聚焦制品'), { target: { value: 'art_2' } })
    expect(onSelect).toHaveBeenCalledWith(sampleArtifacts[1])

    const scene = testRegistry.snapshot().find(item => item.id === 'artifact-editor')!
    const escalateReceipt = await testRegistry.invoke(scene, 'escalate-main-thread', '请按最新模型重算 N-1')
    expect(escalateReceipt.status).toBe('applied')
    expect(onEscalate).toHaveBeenCalledWith('请按最新模型重算 N-1')

    view.rerender(
      <CopilotSceneContext.Provider value={testRegistry}>
        <Harness role="viewer" onSelect={onSelect} />
      </CopilotSceneContext.Provider>,
    )
    expect(screen.getByTestId('can-write').textContent).toBe('false')
    const viewerScene = testRegistry.snapshot().find(item => item.id === 'artifact-editor')!
    const denied = await testRegistry.invoke(viewerScene, 'create-artifact')
    expect(denied.status).toBe('unavailable')
  })

  it('renders all three copilot outcome cards and wires actions', () => {
    const onLocate = vi.fn()
    const onUndo = vi.fn()
    const onOpenArtifact = vi.fn()
    const onEscalateMainThread = vi.fn()

    render(
      <>
        <ArtifactCopilotOutcomeCard
          card={{
            kind: 'edit-receipt',
            artifactId: 'art_1',
            title: '华北电网运行简报',
            workingRevision: 4,
            summary: '已重排越限母线对比表',
            anchorLabel: 'sec-2',
          }}
          onLocate={onLocate}
          onUndo={onUndo}
        />
        <ArtifactCopilotOutcomeCard
          card={{ kind: 'new-artifact', artifactId: 'art_2', artifactType: 'slides', title: '汇报演示稿' }}
          onOpenArtifact={onOpenArtifact}
        />
        <ArtifactCopilotOutcomeCard
          card={{ kind: 'escalate-main-thread', reason: '缺少断面历史峰值记录', draftInstruction: '查询昨日 18:00 断面功率' }}
          onEscalateMainThread={onEscalateMainThread}
        />
      </>,
    )

    fireEvent.click(screen.getByRole('button', { name: /定位/ }))
    expect(onLocate).toHaveBeenCalledWith('art_1', 'sec-2')
    fireEvent.click(screen.getByRole('button', { name: /撤回/ }))
    expect(onUndo).toHaveBeenCalledWith('art_1', 4)
    fireEvent.click(screen.getByRole('button', { name: /在右侧打开/ }))
    expect(onOpenArtifact).toHaveBeenCalledWith('art_2')
    fireEvent.click(screen.getByRole('button', { name: /转交主会话草稿/ }))
    expect(onEscalateMainThread).toHaveBeenCalledWith('查询昨日 18:00 断面功率')
  })
})
