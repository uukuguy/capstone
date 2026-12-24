import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { HttpThreadTransport } from './threadHttpTransport'
import { admitCaseAction } from './gridCasePolicy'
import GridCaseWorkspace, { type GridCaseExecutionResult } from './GridCaseWorkspace'
import ElectricalModelWorkspace from './ElectricalModelWorkspace'
import ThreadModelPane from './ThreadModelPane'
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

it('executes zero-wake AC powerflow via transport.executeGridCase and displays Authority result card + recall/force-refresh', async () => {
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true })
  const deliveredRefresh: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 1,
    case_id: branchRow.case_id,
    observation_time: branchRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    artifact_ref: 'a'.repeat(64),
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-ac-1',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: false,
    metrics: { loss_mw: 1.6, max_loading_pct: 62.5 },
    gap: null,
    next_offers: ['inspect_results', 'open_topology'],
    model_wakes: 0,
  }
  const deliveredRecall: GridCaseExecutionResult = {
    ...deliveredRefresh,
    mode: 'recall',
  }
  const deliveredForcedRefresh: GridCaseExecutionResult = {
    ...deliveredRefresh,
    mode: 'refresh',
    revision: 2,
    run_ref: 'run-ac-2',
  }
  const executeGridCase = vi
    .fn()
    .mockResolvedValueOnce(deliveredRefresh)
    .mockResolvedValueOnce(deliveredRecall)
    .mockResolvedValueOnce(deliveredForcedRefresh)
  const transport = { gridCasePage, executeGridCase } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))

  await screen.findByText('registered:grid-simulator')
  expect(screen.getByText('run-ac-1')).toBeTruthy()
  expect(screen.getByText('converged')).toBeTruthy()
  expect(screen.getByText('1.6')).toBeTruthy()
  expect(screen.getByText(/零模型唤醒/)).toBeTruthy()
  expect(screen.getByText(/局部计算实验结果/)).toBeTruthy()
  expect(executeGridCase.mock.calls[0][0].force_refresh).toBeUndefined()

  // Repeat normal click reuses receipt (mode=recall, force_refresh omitted).
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await waitFor(() => expect(executeGridCase).toHaveBeenCalledTimes(2))
  expect(executeGridCase.mock.calls[1][0].force_refresh).toBeUndefined()
  expect(screen.getByText(/回执复用/)).toBeTruthy()

  // Explicit force refresh sends force_refresh: true and gets mode=refresh.
  fireEvent.click(screen.getByRole('button', { name: '强制刷新重算' }))
  await waitFor(() => expect(executeGridCase).toHaveBeenCalledTimes(3))
  expect(executeGridCase.mock.calls[2][0]).toMatchObject({ force_refresh: true })
  expect(screen.getByText('run-ac-2')).toBeTruthy()
  expect(screen.getByText(/实时求解/)).toBeTruthy()
})

it('syncs revision after stale_ignored so retry succeeds and offers fallback draft on authority_solver_unavailable', async () => {
  const gridCasePage = vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true })
  const staleRes: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'stale_ignored',
    mode: 'stale_ignored',
    revision: 5,
    case_id: branchRow.case_id,
    observation_time: branchRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    overlay_allowed: false,
    claim_full_operating_case: false,
    gap: 'stale_revision_rejected',
    next_offers: ['reload_current_case_state'],
    model_wakes: 0,
  }
  const unavailableRes: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'limited',
    mode: 'refresh',
    revision: 6,
    case_id: branchRow.case_id,
    observation_time: branchRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    solver_status: 'failed',
    converged: false,
    overlay_allowed: false,
    claim_full_operating_case: false,
    gap: 'authority_solver_unavailable',
    next_offers: ['inspect_topology', 'review_diagnostics'],
    model_wakes: 0,
  }
  const executeGridCase = vi
    .fn()
    .mockResolvedValueOnce(staleRes)
    .mockResolvedValueOnce(unavailableRes)
  const draft = vi.fn()
  const transport = { gridCasePage, executeGridCase } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={draft} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })

  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await screen.findByText('stale_revision_rejected')

  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await waitFor(() => expect(executeGridCase).toHaveBeenCalledTimes(2))
  // Revision synced from stale_ignored (5) so retry sends expected_revision: 5!
  expect(executeGridCase.mock.calls[1][0]).toMatchObject({ expected_revision: 5 })

  await screen.findByText('authority_solver_unavailable')
  fireEvent.click(screen.getByRole('button', { name: '生成专业求解器分析草稿' }))
  expect(draft).toHaveBeenCalledTimes(1)
})

it('shows explicit limited-delivery gap notice on non-converged solve and renders section recalc delta', async () => {
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'section' ? [sectionRow] : [branchRow], more: false, server_filtered: true })
  )
  const nonConverged: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'limited',
    mode: 'refresh',
    revision: 1,
    case_id: branchRow.case_id,
    observation_time: branchRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    artifact_ref: 'b'.repeat(64),
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-fail-1',
    solver_status: 'not_converged',
    converged: false,
    overlay_allowed: false,
    claim_full_operating_case: false,
    diagnostic_ref: 'diag:sha256:9999',
    evidence_ref: 'ev:sha256:8888',
    gap: 'ac_powerflow_diverged',
    next_offers: ['inspect_topology', 'review_diagnostics'],
    model_wakes: 0,
  }
  const sectionResult: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 2,
    case_id: sectionRow.case_id,
    observation_time: sectionRow.observation_time,
    action: 'run_section_recalc',
    authority_ref: 'deterministic:section-recalc',
    run_ref: 'section-recalc:333333333333:r2',
    solver_status: 'recalculated',
    overlay_allowed: false,
    claim_full_operating_case: false,
    section_recalc: {
      reported_mw: 1280.5,
      computed_sum_mw: 1281.4,
      delta_mw: 0.9,
      member_count: 4,
    },
    gap: null,
    next_offers: ['review_section_members'],
    model_wakes: 0,
  }
  const executeGridCase = vi
    .fn()
    .mockResolvedValueOnce(nonConverged)
    .mockResolvedValueOnce(sectionResult)
  const transport = { gridCasePage, executeGridCase } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))

  await screen.findByText('ac_powerflow_diverged')
  expect(screen.getByText('受限交付')).toBeTruthy()
  expect(screen.getByText('diag:sha256:9999')).toBeTruthy()
  expect(screen.getByText(/未允许潮流叠加/)).toBeTruthy()
  expect(screen.queryByText('潮流已收敛')).toBeNull()

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'section' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: sectionRow.case_id } })
  fireEvent.click(screen.getByRole('button', { name: '复算断面成员有功' }))

  await screen.findByText('1281.4')
  expect(screen.getByText('0.9')).toBeTruthy()
  expect(screen.getByText('deterministic:section-recalc')).toBeTruthy()
})

it('renders active gateway case result summary inside ThreadModelPane', () => {
  const snapshot = {
    schema: 'capstone-thread-snapshot/1',
    threadId: 'thr_1',
    runId: 'run_1',
    status: 'idle',
    activeModelContext: {
      id: 'ctx_1',
      modelId: 'ieee39',
      modelRevision: 'rev1',
      implementationFamily: 'pandapower',
      selectionRevision: 1,
    },
    latestEventSeq: 1,
    messages: [],
    pendingCommands: [],
  } as unknown as Parameters<typeof ThreadModelPane>[0]['snapshot']

  const caseResult: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'recall',
    revision: 3,
    case_id: fullRow.case_id,
    observation_time: fullRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-full-3',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: true,
    metrics: { loss_mw: 4.2 },
    gap: null,
    next_offers: ['inspect_results'],
    model_wakes: 0,
  }

  render(
    <ThreadModelPane
      snapshot={snapshot}
      viewedPage="page_1"
      activePage="page_1"
      gridPages={[]}
      isHistorical={false}
      projectionEventSeq={1}
      previewDiagram={null}
      modelOptions={[]}
      onSelectPage={vi.fn()}
      gridCaseResult={caseResult}
    />
  )

  expect(screen.getByLabelText('权威算例执行结果')).toBeTruthy()
  expect(screen.getByText('registered:grid-simulator')).toBeTruthy()
  expect(screen.getByText('run-full-3')).toBeTruthy()
  expect(screen.getByText('4.2')).toBeTruthy()
})

it('enforces Lean station_equivalent policy, hides entry on r38 gateways, and auto-selects reference minute with grouping on r39', async () => {
  // Lean policy table invariants for station_equivalent
  expect(
    admitCaseAction({
      gatewayBound: true,
      caseKind: 'station_equivalent',
      demoOnly: false,
      powerFlowReady: true,
      realPowerFlowReady: false,
      engineDeclared: true,
      engineAdmitted: true,
      action: 'open_topology',
    }),
  ).toBe(true)
  expect(
    admitCaseAction({
      gatewayBound: true,
      caseKind: 'station_equivalent',
      demoOnly: false,
      powerFlowReady: true,
      realPowerFlowReady: false,
      engineDeclared: true,
      engineAdmitted: true,
      action: 'run_ac_powerflow',
    }),
  ).toBe(true)
  expect(
    admitCaseAction({
      gatewayBound: true,
      caseKind: 'station_equivalent',
      demoOnly: false,
      powerFlowReady: true,
      realPowerFlowReady: false,
      engineDeclared: true,
      engineAdmitted: true,
      action: 'run_section_recalc',
    }),
  ).toBe(false)
  expect(
    admitCaseAction({
      gatewayBound: true,
      caseKind: 'station_equivalent',
      demoOnly: false,
      powerFlowReady: true,
      realPowerFlowReady: false,
      engineDeclared: true,
      engineAdmitted: true,
      action: 'claim_full_operating_case',
    }),
  ).toBe(false)

  // r38 gateway: does NOT publish station_equivalent -> option MUST be hidden
  const r38Transport = {
    gridCasePage: vi.fn().mockResolvedValue({
      cases: [branchRow],
      more: false,
      server_filtered: true,
      supported_case_kinds: ['topology', 'branch', 'section'],
    }),
  } as unknown as HttpThreadTransport

  const { rerender } = render(<GridCaseWorkspace transport={r38Transport} back={vi.fn()} draft={vi.fn()} />)
  await screen.findByRole('combobox', { name: /选择历史算例/ })
  expect(screen.queryByRole('option', { name: '多站等值实验' })).toBeNull()

  // r39 gateway: publishes station_equivalent -> option visible, groups by series_code/series_version,
  // and auto-selects reference_case=true (12:38 at index 1), NOT index 0 (12:00)!
  const se1200 = {
    case_id: '5'.repeat(63) + '0',
    grid: 'SGAI-AH4',
    kind: 'station_equivalent' as const,
    name: 'SGAI-AH4 四站500kV等值网架 12:00',
    observation_time: '2026-12-18T12:00:00+08:00',
    demo_only: false,
    power_flow_ready: true,
    real_power_flow_ready: false,
    engines: ['pandapower'],
    capability_tier: 'station_equivalent_experiment' as const,
    allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const],
    series_code: 'SGAI-AH4',
    series_version: 'r39-v1',
    reference_case: false,
    analysis: 'station_equivalent_ac_replay',
    limitations: ['当前不支持 PyPSA 或输电断面成员复算'],
    model_ref: 'grid:sgai-ah4',
    preview: {
      stations: ['站甲', '站乙', '站丙', '站丁'],
      buses: 4,
      lines: 6,
      voltage_kv: 500,
      boundaries: 27,
      model_ref: 'grid:sgai-ah4',
    },
  }
  const se1238 = {
    ...se1200,
    case_id: '5'.repeat(63) + '8',
    name: 'SGAI-AH4 四站500kV等值网架 12:38',
    observation_time: '2026-12-18T12:38:00+08:00',
    reference_case: true,
  }
  const se1259 = {
    ...se1200,
    case_id: '5'.repeat(63) + '9',
    name: 'SGAI-AH4 四站500kV等值网架 12:59',
    observation_time: '2026-12-18T12:59:00+08:00',
    reference_case: false,
  }

  const seResult1238: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 1,
    case_id: se1238.case_id,
    kind: 'station_equivalent',
    observation_time: se1238.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    artifact_ref: 'a'.repeat(64),
    model_revision: 'b'.repeat(64),
    selection_ref: 'sel:sgai-ah4:1238',
    source_snapshot_ref: 'snap:1238',
    scenario_revision: 'c'.repeat(64),
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-se-1238',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: false,
    metrics: {
      reference_slack_power_mw: 11.4,
      internal_line_active_loss_mw: 19.699,
      measurement_deviation: { station_a: { max_p_mw: 0.38, max_v_pu: 0.002 } },
    },
    baseline_review: {
      reference_slack_power_mw: 11.1,
      internal_line_active_loss_mw: 19.685,
      measurement_deviation: { station_a: { max_p_mw: 0.42 } },
    },
    gap: null,
    next_offers: ['inspect_results', 'open_topology'],
    model_wakes: 0,
  }

  const onExecutionResult = vi.fn()
  const r39Transport = {
    gridCasePage: vi.fn().mockImplementation((query: { kind: string; page: number }) =>
      Promise.resolve({
        cases:
          query.kind === 'station_equivalent'
            ? query.page === 1
              ? [se1200, se1238]
              : [se1259]
            : [branchRow],
        more: query.kind === 'station_equivalent' && query.page === 1,
        server_filtered: true,
        supported_case_kinds: ['topology', 'branch', 'section', 'station_equivalent'],
      }),
    ),
    executeGridCase: vi.fn().mockResolvedValue(seResult1238),
  } as unknown as HttpThreadTransport

  rerender(
    <GridCaseWorkspace
      transport={r39Transport}
      back={vi.fn()}
      draft={vi.fn()}
      onExecutionResult={onExecutionResult}
    />,
  )

  await screen.findByRole('option', { name: '多站等值实验' })
  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), {
    target: { value: 'station_equivalent' },
  })

  // Auto-selects reference_case=true (12:38), NOT index 0 (12:00)!
  const picker = (await screen.findByRole('combobox', { name: /选择历史算例/ })) as HTMLSelectElement
  await waitFor(() => expect(picker.value).toBe(se1238.case_id))
  expect(picker.querySelector('optgroup')?.getAttribute('label')).toBe('SGAI-AH4 · r39-v1')
  expect(screen.getByText('站甲')).toBeTruthy()
  expect(screen.getByText('站丁')).toBeTruthy()
  expect(screen.getByText('500 kV')).toBeTruthy()
  expect(screen.getByText('27')).toBeTruthy()
  expect(screen.getByText('station_equivalent_ac_replay')).toBeTruthy()
  expect(screen.getByText(/禁止宣称完整省网历史运行方式/)).toBeTruthy()

  // Execute pandapower AC powerflow -> displays separate Authority metrics & gateway baseline review
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await screen.findByLabelText('本次权威计算结果')
  const authoritySection = screen.getByLabelText('本次权威计算结果')
  const baselineSection = screen.getByLabelText('网关基准复算')
  expect(authoritySection.textContent).toContain('参考站额外平衡功率 (MW)')
  expect(authoritySection.textContent).toContain('11.4')
  expect(authoritySection.textContent).toContain('模型内部线路损耗 (MW)')
  expect(authoritySection.textContent).toContain('19.699')
  expect(authoritySection.textContent).toContain('量测偏差')
  expect(authoritySection.textContent).toContain('station_a')
  expect(authoritySection.textContent).toContain('0.38')
  expect(authoritySection.textContent).toContain('0.002')
  expect(authoritySection.textContent).not.toContain('[object Object]')
  expect(baselineSection.textContent).toContain('11.1')
  expect(baselineSection.textContent).toContain('19.685')
  expect(baselineSection.textContent).toContain('0.42')
  expect(baselineSection.textContent).not.toContain('[object Object]')
  expect(screen.getByText('sel:sgai-ah4:1238')).toBeTruthy()
  expect(screen.getByText('snap:1238')).toBeTruthy()

  // Switching minute immediately clears stale result card and notifies parent with null!
  onExecutionResult.mockClear()
  fireEvent.change(picker, { target: { value: se1200.case_id } })
  expect(screen.queryByLabelText('权威算例执行结果')).toBeNull()
  expect(onExecutionResult).toHaveBeenCalledWith(null)

  // Page 2 without reference_case=true does NOT blindly select index 0!
  fireEvent.click(screen.getByRole('button', { name: '下一页' }))
  const page2Picker = (await screen.findByRole('combobox', { name: /选择历史算例/ })) as HTMLSelectElement
  expect(page2Picker.value).toBe('')

  // Apply grid filter on r39, then switch back to r38 gateway:
  // filters reset and r38Transport must NEVER receive a transient station_equivalent or stale-filter fetch!
  fireEvent.change(screen.getByLabelText('电网筛选'), { target: { value: 'SGAI-AH4' } })
  await waitFor(() =>
    expect((r39Transport.gridCasePage as ReturnType<typeof vi.fn>).mock.calls.at(-1)?.[0]).toEqual({
      kind: 'station_equivalent',
      page: 1,
      grid: 'SGAI-AH4',
    }),
  )
  ;(r38Transport.gridCasePage as ReturnType<typeof vi.fn>).mockClear()
  rerender(
    <GridCaseWorkspace
      transport={r38Transport}
      back={vi.fn()}
      draft={vi.fn()}
      onExecutionResult={onExecutionResult}
    />,
  )
  await waitFor(() => expect(screen.queryByRole('option', { name: '多站等值实验' })).toBeNull())
  expect((screen.getByRole('combobox', { name: '算例类别' }) as HTMLSelectElement).value).toBe('branch')
  expect((screen.getByLabelText('电网筛选') as HTMLInputElement).value).toBe('')
  const r38Calls = (r38Transport.gridCasePage as ReturnType<typeof vi.fn>).mock.calls.map(c => c[0])
  expect(r38Calls.length).toBeGreaterThanOrEqual(1)
  expect(r38Calls.every(q => q.kind === 'branch' && q.grid === undefined && q.page === 1)).toBe(true)
})

it('does not re-hydrate stale controlled executionResult revision on transport switch before first new-transport execute', async () => {
  const staleResultRev7: GridCaseExecutionResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 7,
    case_id: branchRow.case_id,
    observation_time: branchRow.observation_time,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    artifact_ref: 'a'.repeat(64),
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-old-gw-7',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: false,
    metrics: { loss_mw: 1.5 },
    gap: null,
    next_offers: ['inspect_results'],
    model_wakes: 0,
  }
  const newGwResultRev1: GridCaseExecutionResult = {
    ...staleResultRev7,
    revision: 1,
    run_ref: 'run-new-gw-1',
  }
  const newGwResultRev2: GridCaseExecutionResult = {
    ...staleResultRev7,
    revision: 2,
    run_ref: 'run-new-gw-2',
  }

  const transportA = {
    gridCasePage: vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true }),
    executeGridCase: vi.fn().mockResolvedValue(staleResultRev7),
  } as unknown as HttpThreadTransport
  const transportB = {
    gridCasePage: vi.fn().mockResolvedValue({ cases: [branchRow], more: false, server_filtered: true }),
    executeGridCase: vi
      .fn()
      .mockResolvedValueOnce(newGwResultRev1)
      .mockResolvedValueOnce(newGwResultRev2),
  } as unknown as HttpThreadTransport

  const onExecutionResult = vi.fn()
  const { rerender } = render(
    <GridCaseWorkspace
      transport={transportA}
      back={vi.fn()}
      draft={vi.fn()}
      executionResult={staleResultRev7}
      onExecutionResult={onExecutionResult}
    />,
  )
  await screen.findByRole('combobox', { name: /选择历史算例/ })

  // Switch transport in the same commit while controlled executionResult is still non-null (revision: 7).
  // Even before the parent clears executionResult (or if it keeps passing staleResultRev7),
  // lastRevision must NOT be re-hydrated with revision 7.
  onExecutionResult.mockClear()
  rerender(
    <GridCaseWorkspace
      transport={transportB}
      back={vi.fn()}
      draft={vi.fn()}
      executionResult={staleResultRev7}
      onExecutionResult={onExecutionResult}
    />,
  )
  expect(onExecutionResult).toHaveBeenCalledWith(null)

  // Parent clears executionResult on subsequent render (normal controlled flow).
  rerender(
    <GridCaseWorkspace
      transport={transportB}
      back={vi.fn()}
      draft={vi.fn()}
      executionResult={null}
      onExecutionResult={onExecutionResult}
    />,
  )

  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), {
    target: { value: branchRow.case_id },
  })
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await screen.findByText('run-new-gw-1')

  const firstExecArgs = (transportB.executeGridCase as ReturnType<typeof vi.fn>).mock.calls[0][0]
  expect(firstExecArgs.expected_revision).toBeUndefined()
  expect('expected_revision' in firstExecArgs).toBe(false)

  // Subsequent execution on the new transport resumes normal revision tracking (expected_revision: 1).
  fireEvent.click(screen.getByRole('button', { name: '导入并执行交流潮流' }))
  await screen.findByText('run-new-gw-2')
  const secondExecArgs = (transportB.executeGridCase as ReturnType<typeof vi.fn>).mock.calls[1][0]
  expect(secondExecArgs.expected_revision).toBe(1)
})

it('displays injection_verified and thermal_rating_verified quality flags with overload notice', async () => {
  const fullWithFlags = {
    case_id: '7'.repeat(64),
    grid: '安徽电网',
    kind: 'full' as const,
    name: '安徽电网峰值运行断面',
    observation_time: '2026-12-18T12:38:00+08:00',
    demo_only: false,
    power_flow_ready: true,
    real_power_flow_ready: true,
    injection_verified: true,
    thermal_rating_verified: false,
    engines: ['pandapower'],
    capability_tier: 'full_operating_case' as const,
    allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const, 'claim_full_operating_case' as const],
    bus_count: 200,
    branch_count: 320,
  }
  const transport = {
    gatewayBound: true,
    gridCasePage: vi.fn().mockResolvedValue({
      cases: [fullWithFlags],
      more: false,
      server_filtered: true,
      supported_case_kinds: ['topology', 'branch', 'section', 'full'],
    }),
  } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} draft={vi.fn()} />)
  const kindSelect = await screen.findByRole('combobox', { name: /算例类别/ })
  fireEvent.change(kindSelect, { target: { value: 'full' } })
  const caseSelect = await screen.findByRole('combobox', { name: /选择历史算例/ })
  fireEvent.change(caseSelect, { target: { value: fullWithFlags.case_id } })

  const flags = await screen.findByTestId('gc-quality-flags')
  expect(flags.textContent).toContain('注入已核实')
  expect(flags.textContent).toContain('热稳定限额未核实（不可据此判定设备过载）')
})
