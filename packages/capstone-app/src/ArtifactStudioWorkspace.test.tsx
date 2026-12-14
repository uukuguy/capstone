import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ArtifactStudioWorkspace from './ArtifactStudioWorkspace'
import { orderResourceViews } from './ThreadWorkAdapter'

afterEach(() => cleanup())

describe('ArtifactStudioWorkspace', () => {
  it('stays lazy until opened and cancels/resets when threadId changes', async () => {
    const listArtifacts = vi.fn(async (threadId: string) => [
      {
        artifact_id: `art_${threadId}`,
        workspace_id: 'enterprise',
        thread_id: threadId,
        folder_id: null,
        artifact_type: 'docs' as const,
        title: `报告-${threadId}`,
        source_file_name: 'report.md',
        origin_channel: 'main_thread' as const,
        lifecycle_state: 'draft' as const,
        pinned: false,
        working_revision: 1,
        latest_published_rev: 0,
        pending_comment_count: 2,
        updated_at: '2026-12-14T00:00:00Z',
      },
    ])
    const issueSessionToken = vi.fn(async (_t: string, artifactId: string) => ({
      artifact_id: artifactId,
      role: 'editor' as const,
      token: 'tok_1',
      embed_url: `/artifacts-ui/a/${artifactId}?embed=capstone&ask=0`,
      expires_in_seconds: 600,
    }))
    const client = { listArtifacts, listFolders: vi.fn(async () => []), createArtifact: vi.fn(), issueSessionToken }

    const view = render(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={false} />)
    expect(listArtifacts).not.toHaveBeenCalled()

    view.rerender(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={true} />)
    await waitFor(() => expect(screen.getByTitle('报告-thr_a')).toBeTruthy())
    expect(screen.getByTitle('报告-thr_a').getAttribute('sandbox')).toBe('allow-scripts allow-forms allow-downloads')

    fireEvent.click(screen.getByRole('button', { name: /完整管理/ }))
    expect(screen.getByRole('button', { name: /简洁版/ })).toBeTruthy()

    view.rerender(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_b" active={true} />)
    await waitFor(() => expect(screen.getByTitle('报告-thr_b')).toBeTruthy())
  })

  it('keeps legacy products tab intact and mounts artifacts tab beside it only when enabled', () => {
    const baseArgs = {
      supportsProductIndex: true,
      taskViews: [],
      contextViews: [],
      taskDiagramViews: [],
      formalModelPanel: null,
      productsPanel: <div>legacy-products</div>,
      processPanel: null,
      nativeChat: false,
      sourceTopologyView: null,
      debugView: null,
    }
    const withoutArtifacts = orderResourceViews(baseArgs)
    expect(withoutArtifacts.map(v => v.id)).toEqual(['products'])

    const withArtifacts = orderResourceViews({
      ...baseArgs,
      artifactsView: { id: 'artifacts', label: '制品工坊', content: <div>studio</div>, description: '交互制品编辑' },
    })
    expect(withArtifacts.map(v => v.id)).toEqual(['products', 'artifacts'])
  })
})
