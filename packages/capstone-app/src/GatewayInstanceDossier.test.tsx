import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import GatewayInstanceDossier from './GatewayInstanceDossier'
import type { HttpThreadTransport } from './threadHttpTransport'
import type { GatewayConnectionEntry } from './gatewayConnectionTypes'

afterEach(() => cleanup())

const sampleEntry: GatewayConnectionEntry = {
  id: 'conn_dky3',
  label: '三区试用网关',
  url: 'http://192.168.72.66:18765/mcp',
  status: 'connected',
  checked_at: '2026-12-20T01:00:00Z',
  contract: { available: true, revision: 'rev_20261219_01', checked_at: '2026-12-20T01:00:00Z' },
  identity: {
    available: true,
    instance_id: 'inst_dky3',
    instance_name: '三区试用网关',
    environment_label: '三区测试',
    data_source_label: '国调历史库',
    server_name: 'data-gateway',
    server_version: '0.9.0',
  },
}

function mockTransport() {
  return {
    workspaceName: 'enterprise',
    workspaceGatewayMapPage: vi.fn(async () => ({ nodes: [], edges: [], next_after: null })),
    gatewayKnowledgeDossier: vi.fn(async () => ({
      schema: 'capstone-gateway-dossier/1' as const,
      connection_id: 'conn_dky3',
      instance_id: 'inst_dky3',
      catalog_revision: 'rev_20261219_01',
      summary: { objects: 18, metrics: 42, object_types: 4, edges: 21, recipes: 1, quirks: 1, cards: 1 },
      atlas: {
        directory_available: true,
        workspace_only_count: 1,
        workspace_only_types: [{
          object_type: 'extra', label: '历史发现', source_table: '', description: '',
          objects_count: 0, metrics_count: 0, recipes_count: 0, relations: [],
        }],
        total_object_types: 2,
        explored_object_types: 1,
        total_type_relations: 2,
        object_types: [
          {
            object_type: 'substation',
            label: '变电站',
            source_table: 'SG_CON_SUBSTATION_B',
            description: '国调变电站主表',
            objects_count: 5,
            metrics_count: 12,
            recipes_count: 1,
            relations: [
              { relation: 'dispatch_grid_jurisdiction', target_type: 'pwrgrid', target_label: '电网', field: 'PG_ID' },
              { relation: 'administrative_region', target_type: 'region', target_label: '行政区划', field: 'REGION' },
            ],
          },
          {
            object_type: 'pwrgrid',
            label: '电网',
            source_table: 'SG_CON_PWRGRID_B',
            description: '调度电网层级',
            objects_count: 0,
            metrics_count: 0,
            recipes_count: 0,
            relations: [],
          },
        ],
      },
      recipes: [
        {
          id: 'rcp_anhui',
          kind: 'recipe' as const,
          title: '安徽电网新能源渗透率取数配方',
          tool: 'query_measurement_series',
          entity_anchors: [{ object_type: 'pwrgrid', object_id: '0101340000', label: '安徽电网' }],
          metric_bindings: [{ measurement_id: '16012001', label: '调度口径风电有功功率' }],
          parameter_template: { datasource_id: '0021340000', method: 'PwrgridConMeasure' },
          hit_count: 4,
          pinned: false,
          status: 'active' as const,
          catalog_revision: 'rev_20261219_01',
          last_verified_at: '2026-12-19T20:20:00Z',
        },
      ],
      quirks: [
        {
          id: 'qrk_5103',
          kind: 'quirk' as const,
          quirk_type: 'table_mismatch',
          target: '51032001',
          title: '指标 51032001 目录表不一致',
          summary: '定义表为 SG_DEV_GENERATOR_B，按 object_type_match 可正常查询。',
          observed_count: 3,
          status: 'active' as const,
        },
      ],
      cards: [
        {
          card_id: 'card_1',
          schema: 'capstone-alignment-card/1' as const,
          intent_summary: '国调新能源渗透率口径',
          decisions: [{ title: '分母口径', choice_labels: ['含低压分布式发受电'] }],
          anchors: [],
          source: { thread_id: 'thr_1', attempt_id: 'att_1', checkpoint_id: 'acp_12345678901234567890' },
          hit_count: 2,
          updated_at: '2026-12-19T20:00:00Z',
        },
      ],
    })),
    patchGatewayDossierItem: vi.fn(async () => ({ item: {} })),
    deleteGatewayDossierItem: vi.fn(async () => ({ deleted: 'rcp_anhui' })),
    deleteWorkspaceAlignmentCard: vi.fn(async () => ({ deleted: 'card_1' })),
    exportRecipeSliceViewProposal: vi.fn(async () => ({
      schema: 'gateway-slice-view-proposal/1',
      recipe: { recipe_id: 'rcp_anhui' },
    })),
  } as unknown as HttpThreadTransport
}

describe('GatewayInstanceDossier', () => {
  it('does not label workspace records as current when the directory cannot be read', async () => {
    const transport = mockTransport()
    const data = await transport.gatewayKnowledgeDossier('conn_dky3', 'inst_dky3')
    transport.gatewayKnowledgeDossier = vi.fn(async () => ({
      ...data, atlas: {
        ...data.atlas!, directory_available: false, object_types: [], total_object_types: 0,
      },
    }))
    render(<GatewayInstanceDossier transport={transport} entry={sampleEntry} onClose={vi.fn()} />)
    fireEvent.click(await screen.findByRole('tab', { name: '国调 Atlas 总览 (—)' }))
    expect(await screen.findByText('暂不可用，仅显示本空间记录的 1 个对象域')).toBeTruthy()
    expect(screen.getByText('历史发现')).toBeTruthy()
  })

  it('renders all 4 tabs and supports pinning recipes and exporting slice-view proposals', async () => {
    const transport = mockTransport()
    const onClose = vi.fn()
    render(<GatewayInstanceDossier transport={transport} entry={sampleEntry} onClose={onClose} />)

    await waitFor(() => expect(transport.gatewayKnowledgeDossier).toHaveBeenCalledWith('conn_dky3', 'inst_dky3', 'rev_20261219_01', expect.anything()))

    // Verify compact topbar stats & expandable instance details drawer
    expect(screen.getByLabelText('认知统计').textContent).toContain('18 对象 · 42 指标 · 1 配方 · 2 口径与特征')
    expect(screen.queryByRole('region', { name: '网关实例详情' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '展开实例详情' }))
    expect(screen.getByRole('region', { name: '网关实例详情' }).textContent).toContain('inst_dky3')
    fireEvent.click(screen.getByRole('button', { name: '收起实例详情' }))
    expect(screen.queryByRole('region', { name: '网关实例详情' })).toBeNull()

    // Verify all 4 tabs exist
    expect(screen.getByRole('tab', { name: /数据导图/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /已验证配方 \(1\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /口径与特征 \(2\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /国调 Atlas 总览/ })).toBeTruthy()

    // Switch to Recipes tab, pin & export proposal
    fireEvent.click(screen.getByRole('tab', { name: /已验证配方/ }))
    expect(screen.getByText('安徽电网新能源渗透率取数配方')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '置顶优先' }))
    await waitFor(() => expect(transport.patchGatewayDossierItem).toHaveBeenCalledWith('recipe', 'rcp_anhui', 'conn_dky3', 'inst_dky3', { pinned: true }))

    fireEvent.click(screen.getByRole('button', { name: '导出视图提案' }))
    await waitFor(() => expect(screen.getAllByText(/gateway-slice-view-proposal\/1/).length).toBeGreaterThanOrEqual(2))

    // Switch to Rules & Quirks tab
    fireEvent.click(screen.getByRole('tab', { name: /口径与特征/ }))
    expect(screen.getByText('国调新能源渗透率口径')).toBeTruthy()
    expect(screen.getByText('指标 51032001 目录表不一致')).toBeTruthy()

    // Switch to Gateway Atlas Overview tab
    fireEvent.click(screen.getByRole('tab', { name: /国调 Atlas 总览/ }))
    expect(screen.getByText('国调历史库')).toBeTruthy()
    expect(screen.getByRole('tab', { name: '国调 Atlas 总览 (2)' })).toBeTruthy()
    expect(screen.queryByText('历史发现')).toBeNull()
    fireEvent.click(screen.getByLabelText('查看本空间额外发现 (1)'))
    expect(screen.getByText('历史发现')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('查看本空间额外发现 (1)'))
    expect(screen.getByText('data-gateway 0.9.0')).toBeTruthy()
    expect(screen.getByText('基表：SG_CON_SUBSTATION_B')).toBeTruthy()
    expect(screen.getByText(/PG_ID dispatch_grid_jurisdiction → 电网/)).toBeTruthy()

    // Return button closes dossier
    fireEvent.click(screen.getByRole('button', { name: '返回会话' }))
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('displays gateway://instance-profile/v1 time coverage, unit conventions and verified view summary when available', async () => {
    const base = mockTransport()
    const baseData = await base.gatewayKnowledgeDossier('conn_dky3', 'inst_dky3')
    base.gatewayKnowledgeDossier = vi.fn(async () => ({
      ...baseData,
      instance_profile: {
        schema: 'gateway-instance-profile/1' as const,
        active_source: 'epri-national-dispatch-bus',
        catalog_revision: 'data-rev-v7',
        data_source_summary: '国调历史库只读接入（SG-D5000）',
        time_coverage: {
          earliest: '2025-01-01T00:00:00+08:00',
          latest: '2026-12-20T00:00:00+08:00',
          default_timezone: 'Asia/Shanghai',
          common_sample_seconds: [60, 900, 3600],
        },
        unit_conventions: [
          { domain: 'active_power', default_unit: 'MW', note: '国调有功功率业内缺省' },
          { domain: 'voltage', default_unit: 'kV' },
        ],
        entity_domains: [
          {
            object_type: 'pwrgrid',
            label: '电网',
            source_table: 'SG_CON_PWRGRID_B',
            approx_count: 2610,
            primary_capabilities: ['省网/区域分钟级新能源、负荷与发电时序查询'],
          },
        ],
        verified_view_summary: {
          total_views: 3,
          coverage_by_entity: [{ entity_type: 'substation', count: 2 }],
        },
      },
    }))

    render(<GatewayInstanceDossier transport={base} entry={sampleEntry} onClose={vi.fn()} />)
    await waitFor(() => expect(base.gatewayKnowledgeDossier).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('tab', { name: /国调 Atlas 总览/ }))

    expect(screen.getByText('单源 · epri-national-dispatch-bus')).toBeTruthy()
    expect(screen.getByText('业务目录版本').parentElement?.textContent).toContain('data-rev-v7')
    expect(screen.getByText('工具发布版本').parentElement?.textContent).toContain('rev_20261219_01')
    expect(screen.getByText('国调历史库只读接入（SG-D5000）')).toBeTruthy()
    expect(screen.getByText(/2025-01-01 ~ 2026-12-20 · Asia\/Shanghai（1m \/ 15m \/ 1h）/)).toBeTruthy()
    expect(screen.getByText(/3 项（substation×2）/)).toBeTruthy()
    expect(screen.getByText('active_power: MW')).toBeTruthy()
    expect(screen.getByText('voltage: kV')).toBeTruthy()
    expect(screen.getByText('约 2,610 条')).toBeTruthy()
    expect(screen.getByText('省网/区域分钟级新能源、负荷与发电时序查询')).toBeTruthy()
  })
})
