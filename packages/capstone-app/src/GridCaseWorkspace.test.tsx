import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { HttpThreadTransport } from './threadHttpTransport'
import { admitCaseAction } from './gridCasePolicy'
import GridCaseWorkspace from './GridCaseWorkspace'
import ElectricalModelWorkspace from './ElectricalModelWorkspace'
import { ELECTRICAL_STREAMS } from './electricalModelView'

afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.clearAllMocks()
})

const topologyRow = {
  case_id: '1'.repeat(64),
  grid: '测试省网',
  kind: 'topology' as const,
  name: '测试省网 220kV 拓扑模型',
  observation_time: '2026-12-20T23:59:00+08:00',
  demo_only: false,
  power_flow_ready: false,
  real_power_flow_ready: false,
  engines: [],
  capability_tier: 'topology_only' as const,
  allowed_actions: ['open_topology' as const],
  model_ref: 'grid:test-province',
  station_count: 18,
  branch_count: 34,
}

const branchRow = {
  case_id: '2'.repeat(64),
  grid: '测试省网',
  kind: 'branch' as const,
  name: '线路甲',
  observation_time: '2026-12-20T23:59:00+08:00',
  demo_only: false,
  power_flow_ready: true,
  real_power_flow_ready: false,
  engines: ['pandapower', 'pypsa'],
  capability_tier: 'local_experiment' as const,
  allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const],
  vn_kv: 220,
  ends: ['11', '12'],
  node_ids: ['21', '22'],
  measured: [[10, 2, 3, 4], [-9, 5, 6, 7]],
}

const sectionRow = {
  case_id: '3'.repeat(64),
  grid: '测试省网',
  kind: 'section' as const,
  name: '省际送电断面甲',
  observation_time: '2026-12-20T23:59:00+08:00',
  demo_only: false,
  power_flow_ready: false,
  real_power_flow_ready: false,
  engines: [],
  capability_tier: 'local_experiment' as const,
  allowed_actions: ['run_section_recalc' as const],
  member_count: 4,
  reported: 1280.5,
}

const fullRow = {
  case_id: '4'.repeat(64),
  grid: '测试省网',
  kind: 'full' as const,
  name: '测试省网 23:59 全网运行方式',
  observation_time: '2026-12-20T23:59:00+08:00',
  demo_only: false,
  power_flow_ready: true,
  real_power_flow_ready: true,
  engines: ['pandapower', 'pypsa'],
  capability_tier: 'full_operating_case' as const,
  allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const, 'claim_full_operating_case' as const],
  model_ref: 'grid:test-province',
  bus_count: 240,
  branch_count: 380,
}

it('enforces Lean policy: disables AC solve on topology-only cases and enables solve on ready branch cases', async () => {
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'topology' ? [topologyRow] : [branchRow], more: false, server_filtered: true })
  )
  const onOpenTopology = vi.fn()
  const onSolve = vi.fn()
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onOpenTopology={onOpenTopology} onSolve={onSolve} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })
  expect(screen.getByText('局部计算实验')).toBeTruthy()
  expect((screen.getByRole('button', { name: '导入并执行交流潮流' }) as HTMLButtonElement).disabled).toBe(false)

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'topology' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: topologyRow.case_id } })
  expect(screen.getByText('仅拓扑模型')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '导入并执行交流潮流' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '打开电网拓扑' }))
  expect(onOpenTopology).toHaveBeenCalledWith(topologyRow)
})

it('filters by grid and history_at minute timestamp and supports pagination', async () => {
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [branchRow], more: true, server_filtered: false })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  await screen.findByRole('combobox', { name: /选择历史算例/ })
  expect(gridCasePage.mock.calls[0][0]).toEqual({ kind: 'branch', page: 1 })

  fireEvent.click(screen.getByRole('button', { name: '下一页' }))
  await waitFor(() => expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({ kind: 'branch', page: 2 }))

  fireEvent.change(screen.getByLabelText('电网筛选'), { target: { value: '测试省网' } })
  await waitFor(() => expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({ kind: 'branch', page: 1, grid: '测试省网' }))

  fireEvent.change(screen.getByLabelText('北京时间筛选'), { target: { value: '2026-12' } })
  expect(screen.getByText(/精确到分钟/)).toBeTruthy()

  fireEvent.change(screen.getByLabelText('北京时间筛选'), { target: { value: '2026-12-20 23:59' } })
  await waitFor(() =>
    expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({
      kind: 'branch',
      page: 1,
      grid: '测试省网',
      history_at: '2026-12-20T23:59:00+08:00',
    })
  )
  expect(screen.getByText(/本地筛选/)).toBeTruthy()
})

it('enables section recalc only on section cases and triggers onSolve', async () => {
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'section' ? [sectionRow] : [branchRow], more: false, server_filtered: true })
  )
  const onSolve = vi.fn()
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onSolve={onSolve} draft={vi.fn()} />)
  await screen.findByRole('combobox', { name: /选择历史算例/ })

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'section' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: sectionRow.case_id } })

  expect(screen.getByText('局部计算实验')).toBeTruthy()
  expect(screen.getByText('1280.5')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '打开电网拓扑' })).toBeNull()
  expect(screen.queryByRole('button', { name: '导入并执行交流潮流' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '复算断面成员有功' }))
  expect(onSolve).toHaveBeenCalledTimes(1)
  expect(onSolve.mock.calls[0][0]).toMatchObject({
    caseItem: sectionRow,
    action: 'run_section_recalc',
  })
})

it('shows full operating case badge only when Lean admits claim_full_operating_case and switches solver engine', async () => {
  const overclaimedFull = {
    ...fullRow,
    case_id: '5'.repeat(64),
    name: '未实测完整算例',
    real_power_flow_ready: false,
  }
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'full' ? [fullRow, overclaimedFull] : [branchRow], more: false, server_filtered: true })
  )
  const onSolve = vi.fn()
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onSolve={onSolve} onOpenTopology={vi.fn()} draft={vi.fn()} />)
  await screen.findByRole('combobox', { name: /选择历史算例/ })

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'full' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: fullRow.case_id } })

  expect(screen.getByText('完整运行算例')).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: '计算引擎' }), { target: { value: 'pypsa' } })
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  expect(onSolve).toHaveBeenCalledWith(
    expect.objectContaining({
      caseItem: fullRow,
      action: 'run_ac_powerflow',
      engine: 'pypsa',
    })
  )

  fireEvent.change(screen.getByRole('combobox', { name: /选择历史算例/ }), { target: { value: overclaimedFull.case_id } })
  expect(screen.queryByText('完整运行算例')).toBeNull()
  expect(screen.getByText('局部计算实验')).toBeTruthy()
})

it('toggles BranchDiagram between sending and receiving terminals with exact measured values', async () => {
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })

  const sendBtn = screen.getByRole('button', { name: '送端' })
  const recvBtn = screen.getByRole('button', { name: '受端' })
  expect(sendBtn.getAttribute('aria-pressed')).toBe('true')
  expect(recvBtn.getAttribute('aria-pressed')).toBe('false')
  expect(screen.getByText('节点 21 · 端点 11')).toBeTruthy()

  fireEvent.click(recvBtn)
  expect(sendBtn.getAttribute('aria-pressed')).toBe('false')
  expect(recvBtn.getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByText('节点 22 · 端点 12')).toBeTruthy()
  expect(screen.getByText('-9')).toBeTruthy()
})

it('aborts in-flight requests and ignores stale responses when filters switch', async () => {
  let resolveFirst: (value: unknown) => void = () => {}
  let firstSignal: AbortSignal | undefined
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }, signal?: AbortSignal) => {
    if (query.kind === 'branch') {
      firstSignal = signal
      return new Promise(resolve => {
        resolveFirst = resolve
      })
    }
    return Promise.resolve({ cases: [topologyRow], more: false, server_filtered: true })
  })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  await waitFor(() => expect(firstSignal).toBeDefined())

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'topology' } })
  expect(firstSignal!.aborted).toBe(true)
  await screen.findByRole('option', { name: /测试省网 220kV 拓扑模型/ })

  await act(async () => {
    resolveFirst({ cases: [branchRow], more: false, server_filtered: true })
    await Promise.resolve()
  })
  expect(screen.queryByRole('option', { name: /线路甲/ })).toBeNull()
  expect(screen.getByRole('option', { name: /测试省网 220kV 拓扑模型/ })).toBeTruthy()
})

describe('admitCaseAction Lean policy table', () => {
  it('enforces unbound, demo, contradiction, kind, and engine invariants', () => {
    expect(
      admitCaseAction({
        gatewayBound: false,
        caseKind: 'full',
        demoOnly: false,
        powerFlowReady: true,
        realPowerFlowReady: true,
        engineDeclared: true,
        engineAdmitted: true,
        action: 'run_ac_powerflow',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'branch',
        demoOnly: true,
        powerFlowReady: true,
        realPowerFlowReady: false,
        allowDemo: false,
        engineDeclared: true,
        engineAdmitted: true,
        action: 'run_ac_powerflow',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'full',
        demoOnly: false,
        powerFlowReady: false,
        realPowerFlowReady: true,
        engineDeclared: true,
        engineAdmitted: true,
        action: 'claim_full_operating_case',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'topology',
        demoOnly: false,
        powerFlowReady: false,
        realPowerFlowReady: false,
        engineDeclared: false,
        engineAdmitted: false,
        action: 'open_topology',
      })
    ).toBe(true)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'topology',
        demoOnly: false,
        powerFlowReady: true,
        realPowerFlowReady: false,
        engineDeclared: true,
        engineAdmitted: true,
        action: 'run_ac_powerflow',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'section',
        demoOnly: false,
        powerFlowReady: false,
        realPowerFlowReady: false,
        engineDeclared: false,
        engineAdmitted: false,
        action: 'run_section_recalc',
      })
    ).toBe(true)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'section',
        demoOnly: false,
        powerFlowReady: false,
        realPowerFlowReady: false,
        engineDeclared: false,
        engineAdmitted: false,
        action: 'open_topology',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'branch',
        demoOnly: false,
        powerFlowReady: true,
        realPowerFlowReady: false,
        engineDeclared: true,
        engineAdmitted: false,
        action: 'run_ac_powerflow',
      })
    ).toBe(false)

    expect(
      admitCaseAction({
        gatewayBound: true,
        caseKind: 'full',
        demoOnly: false,
        powerFlowReady: true,
        realPowerFlowReady: true,
        engineDeclared: true,
        engineAdmitted: true,
        action: 'claim_full_operating_case',
      })
    ).toBe(true)
  })
})

it('switches from ElectricalModelWorkspace to GridCaseWorkspace and opens topology model_ref seamlessly', async () => {
  const ready = {
    schema: 'gateway-electrical-view/1',
    model_ref: 'grid:test-province',
    model_revision: 'r1',
    selection_ref: 's1',
    source_snapshot_ref: 'snap1',
    view_ref: 'root',
    state: 'ready',
    representation: 'source_node_breaker',
    target: null,
    capture: { source_transaction_consistency_verified: false },
    streams: Object.fromEntries(ELECTRICAL_STREAMS.map(s => [s, { total_count: 0 }])),
  }
  const electricalOpen = vi.fn().mockResolvedValue(ready)
  const electricalRead = vi.fn().mockResolvedValue({
    schema: 'gateway-electrical-view/1',
    model_ref: 'grid:test-province',
    model_revision: 'r1',
    selection_ref: 's1',
    source_snapshot_ref: 'snap1',
    view_ref: 'root',
    stream: 'groups',
    records: [],
    returned_count: 0,
    total_count: 0,
    next_cursor: null,
    complete: true,
  })
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'topology' ? [topologyRow] : [branchRow], more: false, server_filtered: true })
  )
  const transport = {
    electricalModels: vi.fn().mockResolvedValue({
      scopes: [{ model_ref: 'grid:test-province', name: '测试省网' }],
    }),
    electricalOpen,
    electricalRead,
    gridCasePage,
  } as unknown as HttpThreadTransport

  render(<ElectricalModelWorkspace transport={transport} draftCase={vi.fn()} />)
  await screen.findByRole('option', { name: '测试省网' })
  fireEvent.click(screen.getByRole('button', { name: '真实电网算例' }))

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'topology' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: topologyRow.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '打开电网拓扑' }))

  await waitFor(() => expect(electricalOpen).toHaveBeenCalledTimes(1))
  expect(electricalOpen.mock.calls[0][0]).toMatchObject({ model_ref: 'grid:test-province' })
})

it('blocks all UI actions when a row is demo_only or gatewayBound is false', async () => {
  const demoBranch = {
    ...branchRow,
    case_id: '6'.repeat(64),
    demo_only: true,
  }
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [demoBranch], more: false, server_filtered: true })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onOpenTopology={vi.fn()} onSolve={vi.fn()} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: demoBranch.case_id } })

  expect(screen.getByText('策略阻断')).toBeTruthy()
  expect(screen.queryByText('局部计算实验')).toBeNull()
  expect(screen.getByRole('alert').textContent).toMatch(/策略阻断/)
  expect(screen.queryByRole('button', { name: '导入并执行交流潮流' })).toBeNull()
  expect(screen.queryByRole('button', { name: '打开电网拓扑' })).toBeNull()
  expect(screen.queryByRole('button', { name: '生成分析指令草稿' })).toBeNull()
})

it('does not draft AC powerflow or overclaim full operating case when Lean policy withholds them', async () => {
  const unreadyBranch = {
    ...branchRow,
    case_id: '7'.repeat(64),
    name: '未授权引擎线路',
    power_flow_ready: false,
    engines: [],
    capability_tier: 'topology_only' as const,
    allowed_actions: ['open_topology' as const],
  }
  const restrictedFull = {
    ...fullRow,
    case_id: '8'.repeat(64),
    name: '未获全网声明算例',
    allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const],
  }
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({
      cases: query.kind === 'full' ? [restrictedFull] : [unreadyBranch],
      more: false,
      server_filtered: true,
    })
  )
  const draft = vi.fn()
  const onSolve = vi.fn()
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onOpenTopology={vi.fn()} onSolve={onSolve} draft={draft} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: unreadyBranch.case_id } })
  expect(screen.queryByRole('button', { name: '导入并执行交流潮流' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '生成分析指令草稿' }))
  expect(draft).toHaveBeenCalledTimes(1)
  const branchDraft = draft.mock.calls[0][0] as string
  expect(branchDraft).toContain('不得执行交流潮流')
  expect(branchDraft).not.toContain('导入 pandapower')

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'full' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: restrictedFull.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  expect(onSolve).toHaveBeenCalledTimes(1)
  expect(onSolve.mock.calls[0][0].prompt).toContain('仅作局部实验')
  expect(onSolve.mock.calls[0][0].prompt).not.toContain('核对完整运行算例')
})

it('keeps local-filter notice and pagination visible on empty filtered pages', async () => {
  const gridCasePage = vi.fn().mockImplementation((query: { page: number }) =>
    Promise.resolve({ cases: [], more: query.page === 1, server_filtered: false })
  )
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  await screen.findByText('当前筛选条件下暂无算例。')

  fireEvent.change(screen.getByLabelText('电网筛选'), { target: { value: '测试省网' } })
  await waitFor(() => expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({ kind: 'branch', page: 1, grid: '测试省网' }))
  expect(screen.getByText(/本地筛选/)).toBeTruthy()
  expect(screen.getByRole('button', { name: '下一页' })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '下一页' }))
  await waitFor(() => expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({ kind: 'branch', page: 2, grid: '测试省网' }))
  expect((screen.getByRole('button', { name: '上一页' }) as HTMLButtonElement).disabled).toBe(false)
})

it('never fabricates zeros or substitutes terminal 0 when receiving terminal telemetry is missing', async () => {
  const missingRecvBranch = {
    ...branchRow,
    case_id: '9'.repeat(64),
    ends: ['11'],
    node_ids: ['21'],
    measured: [[10, 2, 3, 4]],
  }
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [missingRecvBranch], more: false, server_filtered: true })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: missingRecvBranch.case_id } })

  fireEvent.click(screen.getByRole('button', { name: '受端' }))
  expect(screen.getByText('节点 — · 端点 —')).toBeTruthy()
  expect(screen.getByText('端点量测缺失，不补全默认值。')).toBeTruthy()
  expect(screen.queryByText('10')).toBeNull()
  expect(screen.queryByText('0')).toBeNull()
})

it('skips fetches when grid or history_at filter input is invalid', async () => {
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true })
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  await screen.findByRole('combobox', { name: /选择历史算例/ })
  const initialCalls = gridCasePage.mock.calls.length

  fireEvent.change(screen.getByLabelText('电网筛选'), { target: { value: '非法 空格' } })
  expect(screen.getByText(/不含空格/)).toBeTruthy()

  fireEvent.change(screen.getByLabelText('北京时间筛选'), { target: { value: '2026-12-20 23:59' } })
  await waitFor(() =>
    expect(gridCasePage.mock.calls.at(-1)?.[0]).toEqual({
      kind: 'branch',
      page: 1,
      history_at: '2026-12-20T23:59:00+08:00',
    })
  )
  const callsAfterValidTime = gridCasePage.mock.calls.length
  expect(callsAfterValidTime).toBe(initialCalls + 1)

  fireEvent.change(screen.getByLabelText('北京时间筛选'), { target: { value: '2026-12-20 23:5' } })
  expect(screen.getByText(/精确到分钟/)).toBeTruthy()
  await new Promise(resolve => setTimeout(resolve, 200))
  expect(gridCasePage).toHaveBeenCalledTimes(callsAfterValidTime)
})

it('shows an error without clearing state when opening topology from a case with no matching model', async () => {
  const unmatchedBranch = {
    ...branchRow,
    case_id: 'a'.repeat(64),
    grid: '未知省网',
  }
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [unmatchedBranch], more: false, server_filtered: true })
  const transport = {
    electricalModels: vi.fn().mockResolvedValue({
      scopes: [{ model_ref: 'grid:other', name: '其他省网' }],
    }),
    electricalOpen: vi.fn(),
    electricalRead: vi.fn(),
    gridCasePage,
  } as unknown as HttpThreadTransport

  render(<ElectricalModelWorkspace transport={transport} draftCase={vi.fn()} />)
  await screen.findByRole('option', { name: '其他省网' })
  fireEvent.click(screen.getByRole('button', { name: '真实电网算例' }))
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: unmatchedBranch.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '打开电网拓扑' }))

  await waitFor(() => expect(screen.getByRole('alert').textContent).toMatch(/未知省网/))
})


