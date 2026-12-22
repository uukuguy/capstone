import { useEffect, useMemo, useRef, useState } from 'react'
import type { HttpThreadTransport } from './threadHttpTransport'
import {
  ADMITTED_CASE_ENGINES,
  admitCaseAction,
  type CapabilityTier,
  type CaseAction,
  type CaseKind,
} from './gridCasePolicy'
import WorkbenchShell from './WorkbenchShell'
import './gridCases.css'

export type { CapabilityTier, CaseAction, CaseKind } from './gridCasePolicy'

export type GridCaseQuery = {
  kind: CaseKind
  page: number
  grid?: string
  history_at?: string
}

type GridCaseBase = {
  case_id: string
  grid: string
  name: string
  observation_time: string
  demo_only: boolean
  power_flow_ready: boolean
  real_power_flow_ready: boolean
  engines: string[]
  capability_tier: CapabilityTier
  allowed_actions: CaseAction[]
}

export type TopologyCaseItem = GridCaseBase & {
  kind: 'topology'
  model_ref: string
  station_count?: number
  branch_count?: number
}

export type BranchCaseItem = GridCaseBase & {
  kind: 'branch'
  vn_kv: number
  ends: [string, string] | string[]
  node_ids: [string, string] | string[]
  measured: number[][]
  model_ref?: string
}

export type SectionCaseItem = GridCaseBase & {
  kind: 'section'
  member_count: number
  reported: number
}

export type FullCaseItem = GridCaseBase & {
  kind: 'full'
  model_ref?: string
  bus_count?: number
  branch_count?: number
}

export type GridCaseItem = TopologyCaseItem | BranchCaseItem | SectionCaseItem | FullCaseItem

export type GridCasePage = {
  cases: GridCaseItem[]
  more: boolean
  server_filtered: boolean
}

export type GridCaseSolveRequest = {
  caseItem: GridCaseItem
  action: 'run_ac_powerflow' | 'run_section_recalc'
  engine?: string
  prompt: string
}

export type GridCaseWorkspaceProps = {
  transport: HttpThreadTransport
  back: () => void
  onOpenTopology?: (item: GridCaseItem) => void
  onSolve?: (request: GridCaseSolveRequest) => void
  draft: (prompt: string) => void
  gatewayBound?: boolean
  admittedEngines?: readonly string[]
}

const TIER_LABELS: Record<CapabilityTier, string> = {
  topology_only: '仅拓扑模型',
  local_experiment: '局部计算实验',
  full_operating_case: '完整运行算例',
}

const GRID_FILTER_PATTERN = /^[\p{L}\p{N}_·（）().-]{1,160}$/u

function parseGridFilter(raw: string): { value?: string; invalid: boolean } {
  const trimmed = raw.trim()
  if (!trimmed) return { invalid: false }
  if (!GRID_FILTER_PATTERN.test(trimmed)) return { invalid: true }
  return { value: trimmed, invalid: false }
}

function normalizeHistoryAt(raw: string): { value?: string; invalid: boolean } {
  const trimmed = raw.trim()
  if (!trimmed) return { invalid: false }
  const match = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::00(?:\+08:00)?)?$/.exec(trimmed)
  if (!match) return { invalid: true }
  const [, year, month, day, hour, minute] = match
  const y = Number(year)
  const m = Number(month)
  const d = Number(day)
  const hh = Number(hour)
  const mm = Number(minute)
  if (m < 1 || m > 12 || d < 1 || d > 31 || hh > 23 || mm > 59) return { invalid: true }
  const probe = new Date(Date.UTC(y, m - 1, d, hh, mm))
  if (
    probe.getUTCFullYear() !== y ||
    probe.getUTCMonth() !== m - 1 ||
    probe.getUTCDate() !== d
  ) {
    return { invalid: true }
  }
  return { value: `${year}-${month}-${day}T${hour}:${minute}:00+08:00`, invalid: false }
}

function formatBeijingMinute(iso: string): string {
  return iso.slice(0, 16).replace('T', ' ')
}

function buildCasePrompt(
  item: GridCaseItem,
  action: CaseAction,
  options?: { engine?: string; canClaimFull?: boolean },
): string {
  const engine = action === 'run_ac_powerflow' ? options?.engine : undefined
  const args: Record<string, string> = {
    grid: item.grid,
    case_kind: item.kind,
    history_at: item.observation_time,
    expected_case_id: item.case_id,
    ...((item.kind === 'branch' || item.kind === 'full') && engine ? { engine } : {}),
  }
  if (action === 'run_section_recalc') {
    return `通过本会话数据网关调用 get_national_grid_case(${JSON.stringify(args)})。逐项复算成员有功之和并报告与断面上报值的差异。保留算例 ID、来源与时间。仅作断面成员复算，不执行交流潮流，不推断全网状态。`
  }
  if (action === 'open_topology') {
    const targetDesc =
      'model_ref' in item && typeof item.model_ref === 'string' && item.model_ref
        ? `拓扑模型 ${item.model_ref}`
        : `${item.grid} · ${item.name} 的拓扑对象`
    return `通过本会话数据网关调用 get_national_grid_case(${JSON.stringify(args)})。查看并核对${targetDesc}的拓扑结构、来源版本与时间。仅作拓扑审查，不得执行交流潮流或推断全网运行方式。`
  }
  const scopeNote =
    options?.canClaimFull === true
      ? '保留算例 ID、来源与时间，核对完整运行算例的潮流收敛与越限情况。'
      : '保留算例 ID、来源与时间。仅作局部实验，不推断全网状态。'
  const engineInstruction =
    engine === 'pypsa'
      ? '使用已授权的 PyPSA 工具读取 native 的 NetCDF，执行交流潮流。若当前环境不支持导入，说明缺口并停止。'
      : '用 artifact_ref 导入 pandapower，执行交流潮流，按元件映射对照双端量测并标注拓扑。'
  return `通过本会话数据网关调用 get_national_grid_case(${JSON.stringify(args)})。${engineInstruction}${scopeNote}`
}

function BranchDiagram({ item }: { item: BranchCaseItem }) {
  const [port, select] = useState(0)
  const rawMeasured = Array.isArray(item.measured) ? item.measured[port] : undefined
  const validMeasured =
    Array.isArray(rawMeasured) &&
    rawMeasured.length === 4 &&
    rawMeasured.every(value => typeof value === 'number' && Number.isFinite(value))
  const nodeId =
    Array.isArray(item.node_ids) &&
    typeof item.node_ids[port] === 'string' &&
    item.node_ids[port].trim()
      ? item.node_ids[port]
      : undefined
  const endId =
    Array.isArray(item.ends) &&
    typeof item.ends[port] === 'string' &&
    item.ends[port].trim()
      ? item.ends[port]
      : undefined
  const rows: ReadonlyArray<readonly [string, string | number]> = validMeasured
    ? [
        ['有功 P', rawMeasured[0]],
        ['无功 Q', rawMeasured[1]],
        ['电流 I', rawMeasured[2]],
        ['推算线电压', Number(rawMeasured[3].toFixed(3))],
      ]
    : [
        ['有功 P', '—'],
        ['无功 Q', '—'],
        ['电流 I', '—'],
        ['推算线电压', '—'],
      ]
  return (
    <section className="gc-branch" aria-label="实验线路拓扑">
      <div className="gc-diagram">
        <button type="button" aria-pressed={port === 0} onClick={() => select(0)}>
          送端
        </button>
        <span>{item.vn_kv} kV</span>
        <button type="button" aria-pressed={port === 1} onClick={() => select(1)}>
          受端
        </button>
      </div>
      <p>
        节点 {nodeId ?? '—'} · 端点 {endId ?? '—'}
      </p>
      {!validMeasured && (
        <p className="gc-hint" role="status">
          端点量测缺失，不补全默认值。
        </p>
      )}
      <dl>
        {rows.map(([k, value]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <small>
        端点量测原值。线电压由 P、Q 和电流推算，单位假设待核实。局部实验不代表省网运行方式。
      </small>
    </section>
  )
}

export default function GridCaseWorkspace({
  transport,
  back,
  onOpenTopology,
  onSolve,
  draft,
  gatewayBound = true,
  admittedEngines = ADMITTED_CASE_ENGINES,
}: GridCaseWorkspaceProps) {
  const [kind, setKind] = useState<CaseKind>('branch')
  const [page, setPage] = useState(1)
  const [gridFilter, setGridFilter] = useState('')
  const [historyAtFilter, setHistoryAtFilter] = useState('')
  const [appliedGrid, setAppliedGrid] = useState<string | undefined>(undefined)
  const [appliedHistoryAt, setAppliedHistoryAt] = useState<string | undefined>(undefined)
  const [data, setData] = useState<GridCasePage>()
  const [failed, setFailed] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [retry, setRetry] = useState(0)
  const [selection, setSelection] = useState('')
  const [engine, setEngine] = useState('')
  const requestSeq = useRef(0)
  const lastAppliedGrid = useRef<string | undefined>(undefined)
  const lastAppliedHistoryAt = useRef<string | undefined>(undefined)

  const gridParsed = useMemo(() => parseGridFilter(gridFilter), [gridFilter])
  const historyAtParsed = useMemo(() => normalizeHistoryAt(historyAtFilter), [historyAtFilter])

  useEffect(() => {
    if (gridParsed.invalid || gridParsed.value === lastAppliedGrid.current) return
    const timer = setTimeout(() => {
      lastAppliedGrid.current = gridParsed.value
      setPage(1)
      setAppliedGrid(gridParsed.value)
    }, 150)
    return () => clearTimeout(timer)
  }, [gridParsed.value, gridParsed.invalid])

  useEffect(() => {
    if (historyAtParsed.invalid || historyAtParsed.value === lastAppliedHistoryAt.current) return
    lastAppliedHistoryAt.current = historyAtParsed.value
    setPage(1)
    setAppliedHistoryAt(historyAtParsed.value)
  }, [historyAtParsed.value, historyAtParsed.invalid])

  useEffect(() => {
    const controller = new AbortController()
    const seq = ++requestSeq.current
    setFailed(false)
    setErrorMessage('')
    setData(undefined)
    setSelection('')
    setEngine('')
    const query: GridCaseQuery = {
      kind,
      page,
      ...(appliedGrid ? { grid: appliedGrid } : {}),
      ...(appliedHistoryAt ? { history_at: appliedHistoryAt } : {}),
    }
    transport
      .gridCasePage(query, controller.signal)
      .then(result => {
        if (controller.signal.aborted || requestSeq.current !== seq) return
        setData(result)
      })
      .catch(cause => {
        if (controller.signal.aborted || requestSeq.current !== seq) return
        setFailed(true)
        setErrorMessage(cause instanceof Error && cause.message ? cause.message : '')
      })
    return () => controller.abort()
  }, [transport, kind, page, appliedGrid, appliedHistoryAt, retry])

  const item = data?.cases.find(c => c.case_id === selection && c.kind === kind)

  function chooseCase(nextId: string) {
    setSelection(nextId)
    const found = data?.cases.find(c => c.case_id === nextId && c.kind === kind)
    if (!found) {
      setEngine('')
      return
    }
    const preferred = found.engines.find(e => admittedEngines.includes(e)) ?? found.engines[0] ?? ''
    setEngine(preferred)
  }

  const policy = useMemo(() => {
    if (!item) return undefined
    const hasDeclaredEngine = item.engines.length > 0
    const hasAdmittedEngine = item.engines.some(e => admittedEngines.includes(e))
    const selectedEngineDeclared = Boolean(engine && item.engines.includes(engine))
    const selectedEngineAdmitted = Boolean(engine && admittedEngines.includes(engine))

    const check = (action: CaseAction, useSelectedEngine = false) =>
      item.allowed_actions.includes(action) &&
      admitCaseAction({
        gatewayBound,
        caseKind: item.kind,
        demoOnly: item.demo_only,
        powerFlowReady: item.power_flow_ready,
        realPowerFlowReady: item.real_power_flow_ready,
        allowDemo: false,
        engineDeclared: useSelectedEngine ? selectedEngineDeclared : hasDeclaredEngine,
        engineAdmitted: useSelectedEngine ? selectedEngineAdmitted : hasAdmittedEngine,
        action,
      })

    const canOpenTopology = check('open_topology')
    const canRunAcPowerflow = check('run_ac_powerflow', true)
    const canRunSectionRecalc = check('run_section_recalc')
    const canClaimFull = check('claim_full_operating_case')

    let resolvedTier: CapabilityTier
    if (canClaimFull && item.capability_tier === 'full_operating_case') {
      resolvedTier = 'full_operating_case'
    } else if (
      item.kind === 'topology' ||
      (item.kind !== 'section' && !item.power_flow_ready)
    ) {
      resolvedTier = 'topology_only'
    } else {
      resolvedTier = 'local_experiment'
    }

    return {
      canOpenTopology,
      canRunAcPowerflow,
      canRunSectionRecalc,
      canClaimFull,
      resolvedTier,
      engineUnauthorized:
        (item.kind === 'branch' || item.kind === 'full') &&
        item.power_flow_ready &&
        selectedEngineDeclared &&
        !selectedEngineAdmitted,
      anyAdmitted: canOpenTopology || canRunAcPowerflow || canRunSectionRecalc,
    }
  }, [item, engine, gatewayBound, admittedEngines])

  function triggerSolve(action: 'run_ac_powerflow' | 'run_section_recalc') {
    if (!item || !policy) return
    const prompt = buildCasePrompt(item, action, {
      engine: action === 'run_ac_powerflow' ? engine : undefined,
      canClaimFull: policy.canClaimFull,
    })
    if (onSolve) {
      onSolve({
        caseItem: item,
        action,
        ...(action === 'run_ac_powerflow' ? { engine } : {}),
        prompt,
      })
    } else {
      draft(prompt)
    }
  }

  function prepareDraft() {
    if (!item || !policy?.anyAdmitted) return
    const action: CaseAction = policy.canRunAcPowerflow
      ? 'run_ac_powerflow'
      : policy.canRunSectionRecalc
        ? 'run_section_recalc'
        : 'open_topology'
    draft(
      buildCasePrompt(item, action, {
        engine: action === 'run_ac_powerflow' ? engine : undefined,
        canClaimFull: policy.canClaimFull,
      }),
    )
  }

  const hasActiveFilter = Boolean(appliedGrid || appliedHistoryAt)

  return (
    <WorkbenchShell
      className="gc-workspace"
      ariaLabel="真实电网算例"
      railOpen={false}
      topbar={
        <>
          <div className="gc-topbar-group">
            <button type="button" className="wb-btn" onClick={back}>
              返回电网模型
            </button>
            <select
              aria-label="算例类别"
              className="gc-kind-select"
              value={kind}
              onChange={e => {
                setData(undefined)
                setPage(1)
                setKind(e.target.value as CaseKind)
              }}
            >
              <option value="topology">电网拓扑</option>
              <option value="branch">单线潮流实验</option>
              <option value="section">输电断面复算</option>
              <option value="full">完整运行工况</option>
            </select>
          </div>
        </>
      }
    >
      <div className="gc-body">
        <div className="gc-header">
          <h3>真实电网算例</h3>
          <p className="gc-subtitle">
            由当前会话绑定的数据网关提供；全部能力门禁均经 Lean 策略表校验。
          </p>
        </div>

        <div className="gc-filters">
          <label className="gc-filter-field">
            电网筛选
            <input
              type="text"
              aria-label="电网筛选"
              value={gridFilter}
              placeholder="按电网名称筛选"
              onChange={e => setGridFilter(e.target.value)}
            />
          </label>
          <label className="gc-filter-field">
            北京时间筛选
            <input
              type="text"
              aria-label="北京时间筛选"
              value={historyAtFilter}
              placeholder="YYYY-MM-DD HH:MM"
              onChange={e => setHistoryAtFilter(e.target.value)}
            />
          </label>
          {(gridFilter || historyAtFilter) && (
            <button
              type="button"
              className="wb-btn gc-clear-btn"
              onClick={() => {
                lastAppliedGrid.current = undefined
                lastAppliedHistoryAt.current = undefined
                setGridFilter('')
                setHistoryAtFilter('')
                setAppliedGrid(undefined)
                setAppliedHistoryAt(undefined)
                setPage(1)
              }}
            >
              清除筛选
            </button>
          )}
        </div>

        {gridParsed.invalid && (
          <p className="gc-hint" role="status">
            电网名称仅支持中英文、数字及 ·（）().-_，不含空格。
          </p>
        )}

        {historyAtParsed.invalid && (
          <p className="gc-hint" role="status">
            请输入精确到分钟的北京时间（例如 2026-12-20 23:59 或 2026-12-20T23:59:00+08:00）。
          </p>
        )}

        {failed ? (
          <p role="alert" className="gc-alert">
            当前会话网关未提供可读的算例目录{errorMessage ? `：${errorMessage}` : '。'}
            <button type="button" className="wb-btn" onClick={() => setRetry(value => value + 1)}>
              重试
            </button>
          </p>
        ) : !data ? (
          <p role="status" className="gc-status">
            正在读取会话绑定的网关…
          </p>
        ) : (
          <>
            {hasActiveFilter && data.server_filtered === false && (
              <p className="gc-hint" role="status">
                当前网关未声明服务端筛选，已对当前页结果应用本地筛选。
              </p>
            )}
            {data.cases.length === 0 ? (
              <p className="gc-empty">当前筛选条件下暂无算例。</p>
            ) : (
              <label className="gc-picker">
                选择历史算例
                <select
                  aria-label="选择历史算例"
                  value={selection}
                  onChange={e => chooseCase(e.target.value)}
                >
                  <option value="">请选择算例</option>
                  {data.cases.map(c => (
                    <option key={c.case_id} value={c.case_id}>
                      {c.grid} · {c.name} · {formatBeijingMinute(c.observation_time)}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {(page > 1 || data.more) && (
              <nav className="gc-pagination" aria-label="算例分页">
                <button
                  type="button"
                  disabled={page === 1}
                  onClick={() => {
                    setData(undefined)
                    setPage(page - 1)
                  }}
                >
                  上一页
                </button>
                <span>第 {page} 页</span>
                <button
                  type="button"
                  disabled={!data.more}
                  onClick={() => {
                    setData(undefined)
                    setPage(page + 1)
                  }}
                >
                  下一页
                </button>
              </nav>
            )}

            {item && policy && (
              <article className="gc-detail">
                <div className="gc-detail-head">
                  <h4>{item.name}</h4>
                  {policy.anyAdmitted ? (
                    <span
                      className={`gc-tier is-${policy.resolvedTier}`}
                      data-tier={policy.resolvedTier}
                    >
                      {TIER_LABELS[policy.resolvedTier]}
                    </span>
                  ) : (
                    <span className="gc-tier is-blocked" data-tier="blocked">
                      策略阻断
                    </span>
                  )}
                </div>
                <p className="gc-meta">
                  {item.grid} · 北京时间 {formatBeijingMinute(item.observation_time)} · 算例{' '}
                  <code>{item.case_id.slice(0, 12)}</code>
                </p>

                {item.kind === 'topology' && (
                  <section className="gc-card" aria-label="拓扑模型摘要">
                    <dl className="gc-kv">
                      <div>
                        <dt>模型标识</dt>
                        <dd>{item.model_ref}</dd>
                      </div>
                      {item.station_count !== undefined && (
                        <div>
                          <dt>厂站数量</dt>
                          <dd>{item.station_count}</dd>
                        </div>
                      )}
                      {item.branch_count !== undefined && (
                        <div>
                          <dt>支路数量</dt>
                          <dd>{item.branch_count}</dd>
                        </div>
                      )}
                    </dl>
                    <small>
                      该条目仅含电网拓扑结构，不具备交流潮流求解条件，仅可打开电网拓扑或生成拓扑审查指令。
                    </small>
                  </section>
                )}

                {item.kind === 'branch' && (
                  <>
                    <BranchDiagram key={item.case_id} item={item} />
                    {item.engines.length > 0 && (
                      <label className="gc-engine-picker">
                        计算引擎
                        <select
                          aria-label="计算引擎"
                          value={engine}
                          onChange={e => setEngine(e.target.value)}
                        >
                          {item.engines.map(e => (
                            <option key={e} value={e}>
                              {e}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                  </>
                )}

                {item.kind === 'section' && (
                  <section className="gc-card" aria-label="输电断面摘要">
                    <dl className="gc-kv">
                      <div>
                        <dt>成员数量</dt>
                        <dd>{item.member_count}</dd>
                      </div>
                      <div>
                        <dt>断面上报有功</dt>
                        <dd>{item.reported}</dd>
                      </div>
                    </dl>
                    <small>
                      仅复算成员有功之和并对照断面上报值，不执行交流潮流，不打开单线拓扑。
                    </small>
                  </section>
                )}

                {item.kind === 'full' && (
                  <>
                    <section className="gc-card" aria-label="完整运行算例摘要">
                      <dl className="gc-kv">
                        {item.model_ref && (
                          <div>
                            <dt>模型标识</dt>
                            <dd>{item.model_ref}</dd>
                          </div>
                        )}
                        {item.bus_count !== undefined && (
                          <div>
                            <dt>母线数量</dt>
                            <dd>{item.bus_count}</dd>
                          </div>
                        )}
                        {item.branch_count !== undefined && (
                          <div>
                            <dt>支路数量</dt>
                            <dd>{item.branch_count}</dd>
                          </div>
                        )}
                      </dl>
                      <small>
                        {policy.canClaimFull
                          ? '该算例满足真实交流潮流就绪条件，支持打开电网拓扑及完整运行工况求解。'
                          : '该算例尚未满足完整运行算例的真实潮流校验门禁，已降级为局部能力视图。'}
                      </small>
                    </section>
                    {item.engines.length > 0 && (
                      <label className="gc-engine-picker">
                        计算引擎
                        <select
                          aria-label="计算引擎"
                          value={engine}
                          onChange={e => setEngine(e.target.value)}
                        >
                          {item.engines.map(e => (
                            <option key={e} value={e}>
                              {e}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                  </>
                )}

                {policy.engineUnauthorized && (
                  <p className="gc-hint" role="status">
                    当前选择的计算引擎未获本会话授权。
                  </p>
                )}

                {!policy.anyAdmitted ? (
                  <p role="alert" className="gc-alert">
                    策略阻断：当前算例未通过 Lean 能力门禁校验，已禁止打开拓扑或求解。
                  </p>
                ) : (
                  <div className="gc-actions">
                    {policy.canOpenTopology && (
                      <button
                        type="button"
                        className="gc-btn"
                        disabled={!onOpenTopology}
                        onClick={() => onOpenTopology?.(item)}
                      >
                        打开电网拓扑
                      </button>
                    )}
                    {policy.canRunAcPowerflow && (
                      <button
                        type="button"
                        className="gc-btn gc-draft"
                        onClick={() => triggerSolve('run_ac_powerflow')}
                      >
                        导入并执行交流潮流
                      </button>
                    )}
                    {policy.canRunSectionRecalc && (
                      <button
                        type="button"
                        className="gc-btn gc-draft"
                        onClick={() => triggerSolve('run_section_recalc')}
                      >
                        复算断面成员有功
                      </button>
                    )}
                    <button type="button" className="gc-btn" onClick={prepareDraft}>
                      生成分析指令草稿
                    </button>
                  </div>
                )}
              </article>
            )}
          </>
        )}
      </div>
    </WorkbenchShell>
  )
}
