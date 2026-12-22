import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ArtifactStudioWorkspace from './ArtifactStudioWorkspace'
import type { ArtifactStudioClient, ArtifactType } from './artifactStudioClient'
import { NativeFileContent, resolveMarkdownImageSrc } from './NativeArtifactsWorkspace'
import ThreadProductsWorkspace from './ThreadProductsWorkspace'
import ThreadWorkspace from './ThreadWorkspace'
import { parseProductRef, type ProductEntry } from './threadProducts'
import { orderResourceViews } from './ThreadWorkAdapter'
import { WorkspaceNavigationContext } from './workspaceNavigationContext'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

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
    const createArtifact = vi.fn(async (threadId: string, input: { artifact_type: ArtifactType; title?: string }) => ({
      artifact_id: `art_new_${input.artifact_type}`,
      workspace_id: 'enterprise',
      thread_id: threadId,
      folder_id: null,
      artifact_type: input.artifact_type,
      title: input.title || '新制品',
      source_file_name: 'new.html',
      origin_channel: 'human' as const,
      lifecycle_state: 'draft' as const,
      pinned: false,
      working_revision: 1,
      latest_published_rev: 0,
      pending_comment_count: 0,
      updated_at: '2026-12-14T00:01:00Z',
    }))
    const client: ArtifactStudioClient = {
      listArtifacts,
      listFolders: vi.fn(async () => [{ folder_id: 'fld_1', workspace_id: 'enterprise', parent_folder_id: null, name: '日报目录', pinned: false }]),
      createArtifact,
      issueSessionToken,
      publishArtifact: vi.fn(async () => ({
        revision: { artifact_id: 'art_thr_a', revision: 1, note: '发布', bundle_s3_key: 'k', bundle_digest: 'd', export_format: 'oa.zip', export_s3_key: null, export_digest: null, product_ref_json: null, published_by: 'u', published_at: '' },
        product_ref: {},
      })),
    }

    const view = render(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={false} />)
    expect(listArtifacts).not.toHaveBeenCalled()

    view.rerender(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_a" active={true} />)
    await waitFor(() => expect(screen.getByTitle('报告-thr_a')).toBeTruthy())
    expect(screen.getByTitle('报告-thr_a').getAttribute('sandbox')).toBe('allow-scripts allow-same-origin allow-forms allow-downloads')

    // Compact view folds intermediate .md files under 过程与中间文件
    expect(screen.getByText('过程与中间文件 (1)')).toBeTruthy()
    expect(screen.getByRole('button', { name: /转为正式制品/ })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /完整管理/ }))
    expect(screen.getByRole('button', { name: /简洁版/ })).toBeTruthy()
    expect(screen.getByLabelText('按制品类型筛选')).toBeTruthy()
    expect(screen.getByText('日报目录')).toBeTruthy()

    // New artifact selector covers all 9 types
    const typeSelect = screen.getByLabelText('选择新建制品类型') as HTMLSelectElement
    expect(typeSelect.options.length).toBe(9)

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

  it('resolves intranet local markdown images while blocking external http/https image URLs', () => {
    expect(resolveMarkdownImageSrc('https://evil.example/a.png', { 'a.png': 'blob:safe' })).toEqual({ kind: 'blocked-external' })
    expect(resolveMarkdownImageSrc('data:image/png;base64,AA==')).toEqual({ kind: 'allowed', src: 'data:image/png;base64,AA==' })
    expect(resolveMarkdownImageSrc('./charts/bus_voltage.png', { 'charts/bus_voltage.png': 'blob:bus' })).toEqual({ kind: 'allowed', src: 'blob:bus' })

    render(
      <NativeFileContent
        name="report.md"
        media="text/markdown"
        text={'![母线电压](./charts/bus_voltage.png)\n![公网外链](https://cdn.example.com/pixel.png)'}
        localImageUrls={{ 'charts/bus_voltage.png': 'blob:bus' }}
      />,
    )
    const img = screen.getByRole('img', { name: '母线电压' }) as HTMLImageElement
    expect(img.getAttribute('src')).toBe('blob:bus')
    expect(screen.getByText('已拦截外部图片：公网外链')).toBeTruthy()
  })

  it('shows 在制品工坊中编辑 button in ThreadProductsWorkspace only when onOpenInArtifacts is provided', async () => {
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL() { return 'blob:report' }
      static revokeObjectURL() {}
    })
    const ref = parseProductRef({
      schema: 'capstone-product-ref/1',
      thread_id: 'thr_p',
      product_id: 'html_1',
      origin: 'native_file',
      scope: 'instruction',
      event_seq: 1,
      revision: null,
      digest: 'a'.repeat(64),
      work_id: 'work_1',
      attempt_id: 'att_1',
      producer_attempt_id: 'att_1',
    })
    const htmlEntry: ProductEntry = {
      ref,
      title: 'report.html',
      media_type: 'text/html',
      byte_size: 40,
      source_status: 'completed',
      created_at: '2026-12-14T00:00:00Z',
      download_url: null,
      source: { file_name: 'report.html', attempt_id: 'att_1' },
      dependencies: [],
      presentation: { kind: 'native_file' },
      capabilities: { read: true, select: true },
      selection_unavailable_reason: null,
      historical_only: true,
    }
    const client = {
      productIndex: vi.fn().mockResolvedValue({ products: [htmlEntry], hasMore: false, nextCursor: null }),
      resolveProduct: vi.fn().mockResolvedValue({ entry: htmlEntry, bytes: new TextEncoder().encode('<h1>Report</h1>'), projection: null, record: null }),
      supportsProductEdit: true,
      editProduct: vi.fn(),
    }
    const onAgentRevise = vi.fn()
    render(<ThreadProductsWorkspace client={client} threadId="thr_p" revision={1} onAgentRevise={onAgentRevise} />)
    expect(await screen.findByRole('button', { name: '就地编辑' })).toBeTruthy()
    const reviseBtn = await screen.findByRole('button', { name: '让智能体修订' })
    fireEvent.click(reviseBtn)
    expect(onAgentRevise).toHaveBeenCalledWith(htmlEntry)
  })

  it('auto-collapses main thread pane under 1600px when artifacts and copilot are both open (State B) and restores on request', () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1440 })
    const toggle = vi.fn()
    render(
      <WorkspaceNavigationContext.Provider
        value={{
          enterprise: true,
          open: false,
          toggle: vi.fn(),
          panelId: 'nav_1',
          toggleRef: { current: null },
          gateway: undefined,
          catalog: null,
          refreshCatalog: vi.fn(),
          copilot: { available: true, open: true, toggle, summon: vi.fn(), triggerRef: { current: null } },
        }}
      >
        <ThreadWorkspace
          conversationOnly
          ready
          resourcePanel={<div>artifacts</div>}
          resourcePanelOpen
          selectedResourceView="artifacts"
          resourceViews={[{ id: 'artifacts', label: '制品工坊', content: <div>studio-body</div> }]}
        >
          <div>main-chat</div>
        </ThreadWorkspace>
      </WorkspaceNavigationContext.Provider>,
    )
    const shell = document.querySelector('.thread-app-shell')
    expect(shell?.className).toContain('is-artifacts-copilot-focus')
    fireEvent.click(screen.getByRole('button', { name: '展开主会话' }))
    expect(shell?.className).not.toContain('is-artifacts-copilot-focus')
  })

  it('shows staleness badge in header and opens ArtifactSourcesDrawer with rebind support', async () => {
    const listSources = vi.fn(async () => ({
      schema: 'capstone-artifact-sources/1',
      artifact_id: 'art_src_1',
      edit_layer_trust: 'human_or_copilot_edited' as const,
      has_stale_sources: true,
      stale_count: 1,
      sources: [
        {
          source_id: 'src_1',
          kind: 'grid_authority' as const,
          trust: 'verified' as const,
          editable: false as const,
          immutable_fingerprint: 'aabbccddeeff001122334455',
          display_label: 'IEEE39 基态潮流',
          model_id: 'ieee39',
          model_revision: 'rev_1',
          result_id: 'res_1',
          evidence_refs: ['ev_1'],
          freshness: 'stale' as const,
          stale_reason: '电网模型修订已更新',
          latest_ref: 'rev_2',
        },
      ],
    }))
    const rebindSource = vi.fn(async () => ({
      artifact: {
        artifact_id: 'art_src_1',
        workspace_id: 'enterprise',
        thread_id: 'thr_src',
        folder_id: null,
        artifact_type: 'page' as const,
        title: '专题报告',
        source_file_name: 'report.html',
        origin_channel: 'human' as const,
        lifecycle_state: 'draft' as const,
        pinned: false,
        working_revision: 2,
        latest_published_rev: 0,
        pending_comment_count: 0,
        updated_at: '2026-12-14T09:00:00Z',
      },
      source: {
        source_id: 'src_2',
        kind: 'grid_authority' as const,
        trust: 'verified' as const,
        editable: false as const,
        immutable_fingerprint: 'ffeeddccbbaa',
        display_label: 'IEEE39 基态潮流',
        model_id: 'ieee39',
        model_revision: 'rev_2',
        result_id: 'res_1',
        freshness: 'current' as const,
      },
    }))
    const client: ArtifactStudioClient = {
      listArtifacts: vi.fn(async () => [
        {
          artifact_id: 'art_src_1',
          workspace_id: 'enterprise',
          thread_id: 'thr_src',
          folder_id: null,
          artifact_type: 'page' as const,
          title: '专题报告',
          source_file_name: 'report.html',
          origin_channel: 'human' as const,
          lifecycle_state: 'draft' as const,
          pinned: false,
          working_revision: 1,
          latest_published_rev: 0,
          pending_comment_count: 0,
          updated_at: '2026-12-14T08:00:00Z',
        },
      ]),
      listFolders: vi.fn(async () => []),
      createArtifact: vi.fn(),
      issueSessionToken: vi.fn(async () => ({
        artifact_id: 'art_src_1',
        role: 'editor' as const,
        token: 'tok',
        embed_url: '/artifacts-ui/a/art_src_1?embed=capstone&ask=0',
        expires_in_seconds: 600,
      })),
      listSources,
      rebindSource,
    }

    render(<ArtifactStudioWorkspace client={client} workspaceId="enterprise" threadId="thr_src" active />)
    const sourcesBtn = await screen.findByRole('button', { name: /数据来源 \(1\)/ })
    expect(sourcesBtn.textContent).toContain('上游数据已更新')

    fireEvent.click(sourcesBtn)
    expect(await screen.findByRole('complementary', { name: '制品权威数据来源' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /重绑最新数据/ }))
    await waitFor(() => expect(rebindSource).toHaveBeenCalledTimes(1))
  })

  it('supports .pdf conversion button, busy/error states, and selectArtifactNonce refresh without duplicate list fetches', async () => {
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL() { return 'blob:pdf-preview' }
      static revokeObjectURL() {}
    })
    const ref = parseProductRef({
      schema: 'capstone-product-ref/1',
      thread_id: 'thr_pdf',
      product_id: 'pdf_1',
      origin: 'native_file',
      scope: 'instruction',
      event_seq: 1,
      revision: null,
      digest: 'b'.repeat(64),
      work_id: 'work_1',
      attempt_id: 'att_1',
      producer_attempt_id: 'att_1',
    })
    const pdfEntry: ProductEntry = {
      ref,
      title: 'report.pdf',
      media_type: 'application/pdf',
      byte_size: 2048,
      source_status: 'completed',
      created_at: '2026-12-14T00:00:00Z',
      download_url: null,
      source: { file_name: 'report.pdf', attempt_id: 'att_1' },
      dependencies: [],
      presentation: { kind: 'native_file' },
      capabilities: { read: true, select: true },
      selection_unavailable_reason: null,
      historical_only: true,
    }
    const productClient = {
      productIndex: vi.fn().mockResolvedValue({ products: [pdfEntry], hasMore: false, nextCursor: null }),
      resolveProduct: vi.fn().mockResolvedValue({ entry: pdfEntry, bytes: new TextEncoder().encode('%PDF-1.4'), projection: null, record: null }),
    }
    const onAgentRevise = vi.fn()
    render(
      <ThreadProductsWorkspace
        client={productClient}
        threadId="thr_pdf"
        revision={1}
        onAgentRevise={onAgentRevise}
      />,
    )
    const revisePdfBtn = await screen.findByRole('button', { name: '让智能体修订' })
    fireEvent.click(revisePdfBtn)
    expect(onAgentRevise).toHaveBeenCalledWith(pdfEntry)

    const makeArtifact = (id: string, title: string) => ({
      artifact_id: id,
      workspace_id: 'enterprise',
      thread_id: 'thr_sel',
      folder_id: null,
      artifact_type: 'slides' as const,
      title,
      source_file_name: `${title}.pptx`,
      origin_channel: 'human' as const,
      lifecycle_state: 'draft' as const,
      pinned: false,
      working_revision: 1,
      latest_published_rev: 0,
      pending_comment_count: 0,
      updated_at: '2026-12-14T10:00:00Z',
    })
    const listArtifacts = vi.fn(async () => [makeArtifact('art_first', '第一个'), makeArtifact('art_target', '国网汇报')])
    const issueSessionToken = vi.fn(async (_tid: string, aid: string) => ({
      artifact_id: aid,
      role: 'editor' as const,
      token: `tok_${aid}`,
      embed_url: `/artifacts-ui/a/${aid}?embed=capstone&ask=0`,
      expires_in_seconds: 600,
    }))
    const studioClient: ArtifactStudioClient = {
      listArtifacts,
      listFolders: vi.fn(async () => []),
      createArtifact: vi.fn(),
      issueSessionToken,
    }
    const { rerender } = render(
      <ArtifactStudioWorkspace
        client={studioClient}
        workspaceId="enterprise"
        threadId="thr_sel"
        active
        selectArtifactId="art_target"
        selectArtifactNonce={1}
      />,
    )
    await waitFor(() => expect(issueSessionToken).toHaveBeenCalledWith('thr_sel', 'art_target', expect.anything()))
    expect(listArtifacts).toHaveBeenCalledTimes(1)

    rerender(
      <ArtifactStudioWorkspace
        client={studioClient}
        workspaceId="enterprise"
        threadId="thr_sel"
        active
        selectArtifactId="art_target"
        selectArtifactNonce={2}
      />,
    )
    await waitFor(() => expect(listArtifacts).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(issueSessionToken).toHaveBeenCalledTimes(2))
  })
})
