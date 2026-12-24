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
  injection_verified?: boolean
  thermal_rating_verified?: boolean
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

export type StationEquivalentPreview = {
  stations: string[]
  buses: number
  lines: number
  voltage_kv: number
  boundaries: number
  model_ref?: string
}

export type StationEquivalentCaseItem = GridCaseBase & {
  kind: 'station_equivalent'
  preview: StationEquivalentPreview
  model_ref?: string
  series_code?: string
  series_version?: string
  reference_case?: boolean
  analysis?: string
  limitations?: string | string[]
}

export type FullCaseItem = GridCaseBase & {
  kind: 'full'
  model_ref?: string
  bus_count?: number
  branch_count?: number
}

export type GridCaseItem =
  | TopologyCaseItem
  | BranchCaseItem
  | SectionCaseItem
  | StationEquivalentCaseItem
  | FullCaseItem

export type GridCasePage = {
  cases: GridCaseItem[]
  more: boolean
  server_filtered: boolean
  supported_case_kinds?: CaseKind[]
}

export type GridCaseSolveRequest = {
  caseItem: GridCaseItem
  action: 'run_ac_powerflow' | 'run_section_recalc'
  engine?: string
  prompt: string
}

export type GridCaseExecuteRequest = {
  case_item: GridCaseItem
  action: 'open_topology' | 'run_ac_powerflow' | 'run_section_recalc'
  engine?: string
  force_refresh?: boolean
  expected_revision?: number
}

export type GridCaseSectionRecalc = {
  reported_mw: number
  computed_sum_mw: number
  delta_mw: number
  member_count: number
  members?: Array<{ id: string; p_mw: number }>
}

export type GridCaseMetricScalar = string | number | boolean | null
export type GridCaseMetricLeafMap = Record<string, GridCaseMetricScalar>
export type GridCaseMetricValue =
  | GridCaseMetricScalar
  | Record<string, GridCaseMetricScalar | GridCaseMetricLeafMap>

export type GridCaseExecutionResult = {
  schema: 'capstone-grid-case-execution/1'
  status: 'delivered' | 'limited' | 'blocked' | 'stale_ignored'
  mode: 'refresh' | 'recall' | 'blocked' | 'stale_ignored'
  revision: number
  case_id: string | null
  kind?: CaseKind | null
  observation_time: string | null
  action: string | null
  engine?: string | null
  input_ref?: string | null
  artifact_ref?: string | null
  model_revision?: string | null
  selection_ref?: string | null
  source_snapshot_ref?: string | null
  scenario_revision?: string | null
  authority_ref?: string | null
  run_ref?: string | null
  solver_status?: string | null
  converged?: boolean
  overlay_allowed: boolean
  claim_full_operating_case: boolean
  metrics?: Record<string, GridCaseMetricValue>
  baseline_review?: Record<string, GridCaseMetricValue> | null
  section_recalc?: GridCaseSectionRecalc | null
  diagnostic_ref?: string | null
  evidence_ref?: string | null
  gap: string | null
  next_offers: string[]
  model_wakes: number
  recalled_from_revision?: number
}

export type GridCaseWorkspaceProps = {
  transport: HttpThreadTransport
  back: () => void
  onOpenTopology?: (item: GridCaseItem) => void
  onSolve?: (request: GridCaseSolveRequest) => void
  draft: (prompt: string) => void
  gatewayBound?: boolean
  admittedEngines?: readonly string[]
  executionResult?: GridCaseExecutionResult | null
  onExecutionResult?: (result: GridCaseExecutionResult | null) => void
}

const DEFAULT_SUPPORTED_KINDS: CaseKind[] = ['topology', 'branch', 'section', 'full']

const TIER_LABELS: Record<CapabilityTier, string> = {
  topology_only: '仅拓扑模型',
  local_experiment: '局部计算实验',
  station_equivalent_experiment: '多站等值实验',
  full_operating_case: '完整运行算例',
}

const METRIC_LABELS: Record<string, string> = {
  reference_slack_power_mw: '参考站额外平衡功率 (MW)',
  internal_line_active_loss_mw: '模型内部线路损耗 (MW)',
  measurement_deviation: '量测偏差',
  total_active_loss_mw: '总有功网损 (MW)',
  total_line_active_loss_mw: '线路总有功损耗 (MW)',
}

function formatMetricValue(value: GridCaseMetricValue | unknown, depth = 0): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(Number(value.toFixed(4))) : '—'
  }
  if (typeof value === 'boolean' || typeof value === 'string') {
    return String(value)
  }
  if (typeof value === 'object' && !Array.isArray(value)) {
    if (depth >= 2) return '…'
    const entries = Object.entries(value as Record<string, unknown>).filter(
      ([, nested]) => nested !== undefined && nested !== null,
    )
    if (entries.length === 0) return '—'
    return entries
      .map(([k, nested]) => {
        const formatted = formatMetricValue(nested, depth + 1)
        return typeof nested === 'object' && nested !== null
          ? `${k}(${formatted})`
          : `${k}: ${formatted}`
      })
      .join(' · ')
  }
  return '—'
}

function normalizeLimitations(raw?: string | string[]): string[] {
  if (!raw) return []
  if (Array.isArray(raw)) return raw.filter(item => typeof item === 'string' && item.trim().length > 0)
  return raw.trim() ? [raw.trim()] : []
}

function stationGroupLabel(item: StationEquivalentCaseItem): string {
  const series = item.series_code?.trim() || item.grid
  return item.series_version?.trim() ? `${series} · ${item.series_version.trim()}` : series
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
    ...((item.kind === 'branch' || item.kind === 'station_equivalent' || item.kind === 'full') && engine
      ? { engine }
      : {}),
    ...(item.kind === 'station_equivalent' ? { purpose: 'open' } : {}),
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
      : item.kind === 'station_equivalent'
        ? '保留算例 ID、来源与时间。仅作多站等值实验，禁止宣称完整省网历史运行方式或生产安全结论。'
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

function formatExecutionStatus(result: GridCaseExecutionResult): string {
  if (result.status === 'delivered') {
    if (result.solver_status === 'converged') return '潮流已收敛'
    if (result.solver_status === 'recalculated') return '断面复算完成'
    if (result.solver_status === 'opened') return '拓扑已打开'
    return '权威已交付'
  }
  if (result.status === 'limited') return '受限交付'
  if (result.status === 'stale_ignored') return '过期结果已忽略'
  return '策略阻断'
}

function formatExecutionMode(mode: GridCaseExecutionResult['mode']): string {
  if (mode === 'recall') return '回执复用 (recall)'
  if (mode === 'refresh') return '实时求解 (refresh)'
  if (mode === 'stale_ignored') return '版本过期 (stale_ignored)'
  return '门禁阻断 (blocked)'
}

export function GridCaseResultCard({
  result,
  compact = false,
  busy = false,
  onForceRefresh,
  onFallbackDraft,
  onDismiss,
}: {
  result: GridCaseExecutionResult
  compact?: boolean
  busy?: boolean
  onForceRefresh?: () => void
  onFallbackDraft?: () => void
  onDismiss?: () => void
}) {
  const metricEntries =
    result.status === 'delivered' && result.metrics
      ? Object.entries(result.metrics).filter(([, value]) => value !== undefined && value !== null)
      : []
  const baselineReviewEntries =
    result.baseline_review
      ? Object.entries(result.baseline_review).filter(([, value]) => value !== undefined && value !== null)
      : []

  return (
    <section
      className={`gc-result-card is-${result.status}${compact ? ' is-compact' : ''}`}
      aria-label="权威算例执行结果"
      data-status={result.status}
      data-mode={result.mode}
    >
      <div className="gc-result-head">
        <strong>{formatExecutionStatus(result)}</strong>
        <div className="gc-result-badges">
          <span className="gc-result-badge">{formatExecutionMode(result.mode)}</span>
          <span className="gc-result-badge">
            {result.model_wakes === 0 ? '零模型唤醒 (0)' : `模型唤醒 ${result.model_wakes}`}
          </span>
          <span className="gc-result-badge">rev {result.revision}</span>
          {onDismiss && (
            <button type="button" className="gc-btn" onClick={onDismiss}>
              关闭
            </button>
          )}
        </div>
      </div>

      <dl className="gc-kv gc-result-meta">
        {result.case_id && (
          <div>
            <dt>算例 ID</dt>
            <dd>
              <code>{result.case_id.slice(0, 16)}</code>
            </dd>
          </div>
        )}
        {result.observation_time && (
          <div>
            <dt>观测时间</dt>
            <dd>{result.observation_time}</dd>
          </div>
        )}
        {result.engine && (
          <div>
            <dt>计算引擎</dt>
            <dd>{result.engine}</dd>
          </div>
        )}
        {result.authority_ref && (
          <div>
            <dt>权威来源</dt>
            <dd>
              <code>{result.authority_ref}</code>
            </dd>
          </div>
        )}
        {result.run_ref && (
          <div>
            <dt>运行回执</dt>
            <dd>
              <code>{result.run_ref}</code>
            </dd>
          </div>
        )}
        {result.artifact_ref && (
          <div>
            <dt>工件引用</dt>
            <dd>
              <code>{result.artifact_ref.slice(0, 16)}</code>
            </dd>
          </div>
        )}
        {result.model_revision && (
          <div>
            <dt>模型版本</dt>
            <dd>
              <code>{result.model_revision.slice(0, 16)}</code>
            </dd>
          </div>
        )}
        {result.selection_ref && (
          <div>
            <dt>选择引用</dt>
            <dd>
              <code>{result.selection_ref}</code>
            </dd>
          </div>
        )}
        {result.source_snapshot_ref && (
          <div>
            <dt>快照引用</dt>
            <dd>
              <code>{result.source_snapshot_ref}</code>
            </dd>
          </div>
        )}
        {result.scenario_revision && (
          <div>
            <dt>场景版本</dt>
            <dd>
              <code>{result.scenario_revision.slice(0, 16)}</code>
            </dd>
          </div>
        )}
        {result.solver_status && (
          <div>
            <dt>求解状态</dt>
            <dd>{result.solver_status}</dd>
          </div>
        )}
      </dl>

      {result.status === 'delivered' && result.section_recalc && (
        <dl className="gc-kv gc-result-metrics" aria-label="断面复算指标">
          <div>
            <dt>断面上报有功 (MW)</dt>
            <dd>{result.section_recalc.reported_mw}</dd>
          </div>
          <div>
            <dt>成员累加有功 (MW)</dt>
            <dd>{result.section_recalc.computed_sum_mw}</dd>
          </div>
          <div>
            <dt>复算差值 (MW)</dt>
            <dd>{Number(result.section_recalc.delta_mw.toFixed(4))}</dd>
          </div>
          <div>
            <dt>成员数量</dt>
            <dd>{result.section_recalc.member_count}</dd>
          </div>
        </dl>
      )}

      {result.status === 'delivered' && !result.section_recalc && metricEntries.length > 0 && (
        <section className="gc-result-section" aria-label="本次权威计算结果">
          <p className="gc-result-section-title">本次权威计算结果</p>
          <dl className="gc-kv gc-result-metrics" aria-label="潮流计算指标">
            {metricEntries.map(([key, value]) => (
              <div key={key}>
                <dt>{METRIC_LABELS[key] ?? key}</dt>
                <dd>{formatMetricValue(value)}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {baselineReviewEntries.length > 0 && (
        <section className="gc-result-section gc-baseline-review" aria-label="网关基准复算">
          <p className="gc-result-section-title">网关基准复算（参考基线，与本次权威求解分离）</p>
          <dl className="gc-kv">
            {baselineReviewEntries.map(([key, value]) => (
              <div key={key}>
                <dt>{METRIC_LABELS[key] ?? key}</dt>
                <dd>{formatMetricValue(value)}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {result.status === 'delivered' && result.action === 'run_ac_powerflow' && !result.claim_full_operating_case && (
        <small className="gc-result-scope">
          {result.kind === 'station_equivalent'
            ? '多站等值实验结果，禁止宣称完整省网历史运行方式或生产安全结论。'
            : '局部计算实验结果，不代表全网运行工况。'}
        </small>
      )}

      {result.status !== 'delivered' && (
        <div className="gc-result-gap" role="alert">
          <p>
            <strong>缺口说明：</strong>
            <code>{result.gap ?? 'execution_limited'}</code>
            {!result.overlay_allowed && ' · 未允许潮流叠加，不作收敛结论。'}
          </p>
          {(result.diagnostic_ref || result.evidence_ref) && (
            <p className="gc-result-refs">
              {result.diagnostic_ref && (
                <span>
                  诊断引用 <code>{result.diagnostic_ref}</code>
                </span>
              )}
              {result.evidence_ref && (
                <span>
                  证据引用 <code>{result.evidence_ref}</code>
                </span>
              )}
            </p>
          )}
        </div>
      )}

      {result.next_offers.length > 0 && (
        <div className="gc-offers" aria-label="允许后续操作">
          <span>允许后续：</span>
          {result.next_offers.map(offer => (
            <span key={offer} className="gc-offer-chip">
              {offer}
            </span>
          ))}
        </div>
      )}

      {(onForceRefresh || onFallbackDraft) && (
        <div className="gc-actions">
          {onFallbackDraft && result.status === 'limited' && result.gap === 'authority_solver_unavailable' && (
            <button type="button" className="gc-btn gc-draft" onClick={onFallbackDraft}>
              生成专业求解器分析草稿
            </button>
          )}
          {onForceRefresh && (
            <button type="button" className="gc-btn" disabled={busy} onClick={onForceRefresh}>
              强制刷新重算
            </button>
          )}
        </div>
      )}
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
  executionResult: controlledExecutionResult,
  onExecutionResult,
}: GridCaseWorkspaceProps) {
  const [kind, setKind] = useState<CaseKind>('branch')
  const [supportedKinds, setSupportedKinds] = useState<CaseKind[]>(DEFAULT_SUPPORTED_KINDS)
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
  const [localExecResult, setLocalExecResult] = useState<GridCaseExecutionResult | null>(null)
  const [execBusy, setExecBusy] = useState(false)
  const [execError, setExecError] = useState('')
  const requestSeq = useRef(0)
  const execSeq = useRef(0)
  const execController = useRef<AbortController | null>(null)
  const lastRevision = useRef<number | undefined>(controlledExecutionResult?.revision)
  const lastAppliedGrid = useRef<string | undefined>(undefined)
  const lastAppliedHistoryAt = useRef<string | undefined>(undefined)
  const prevTransport = useRef(transport)
  const pendingTransportReset = useRef(false)
  const revisionResetPendingRef = useRef(false)
  const mounted = useRef(false)
  const onExecutionResultRef = useRef(onExecutionResult)
  onExecutionResultRef.current = onExecutionResult
  const admittedEnginesRef = useRef(admittedEngines)
  admittedEnginesRef.current = admittedEngines

  useEffect(() => () => execController.current?.abort(), [])

  // Switching gateway / thread immediately resets capability discovery, filters, revision cursor, and stale results.
  useEffect(() => {
    if (prevTransport.current === transport) return
    prevTransport.current = transport
    execController.current?.abort()
    execSeq.current += 1
    lastRevision.current = undefined
    revisionResetPendingRef.current = true
    lastAppliedGrid.current = undefined
    lastAppliedHistoryAt.current = undefined
    if (kind === 'station_equivalent' || appliedGrid !== undefined || appliedHistoryAt !== undefined || page !== 1) {
      pendingTransportReset.current = true
    }
    setExecBusy(false)
    setExecError('')
    setLocalExecResult(null)
    onExecutionResultRef.current?.(null)
    setSupportedKinds(DEFAULT_SUPPORTED_KINDS)
    setGridFilter('')
    setHistoryAtFilter('')
    setAppliedGrid(undefined)
    setAppliedHistoryAt(undefined)
    setSelection('')
    setEngine('')
    setKind(prev => (prev === 'station_equivalent' ? 'branch' : prev))
    setPage(1)
  }, [transport, kind, appliedGrid, appliedHistoryAt, page])

  useEffect(() => {
    if (!gatewayBound) {
      execController.current?.abort()
      execSeq.current += 1
      setExecBusy(false)
      setExecError('')
      setLocalExecResult(null)
      onExecutionResultRef.current?.(null)
    }
  }, [gatewayBound])

  const activeExecResult = localExecResult ?? controlledExecutionResult ?? null

  useEffect(() => {
    if (controlledExecutionResult == null) {
      revisionResetPendingRef.current = false
      return
    }
    if (revisionResetPendingRef.current) return
    if (controlledExecutionResult.revision >= 0) {
      lastRevision.current = Math.max(lastRevision.current ?? 0, controlledExecutionResult.revision)
    }
  }, [controlledExecutionResult, transport])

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
    if (pendingTransportReset.current) {
      if (kind === 'station_equivalent' || appliedGrid !== undefined || appliedHistoryAt !== undefined || page !== 1) {
        return
      }
      pendingTransportReset.current = false
    }
    const controller = new AbortController()
    const seq = ++requestSeq.current
    execController.current?.abort()
    execSeq.current += 1
    setExecBusy(false)
    setExecError('')
    if (mounted.current) {
      setLocalExecResult(null)
      onExecutionResultRef.current?.(null)
    }
    mounted.current = true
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
        if (Array.isArray(result.supported_case_kinds) && result.supported_case_kinds.length > 0) {
          setSupportedKinds(result.supported_case_kinds)
          if (kind === 'station_equivalent' && !result.supported_case_kinds.includes('station_equivalent')) {
            setKind('branch')
            setPage(1)
            return
          }
        } else if (kind === 'station_equivalent') {
          setSupportedKinds(prev => (prev.includes('station_equivalent') ? prev : [...prev, 'station_equivalent']))
        }
        setData(result)
        if (kind === 'station_equivalent') {
          const refCase = result.cases.find(
            (c): c is StationEquivalentCaseItem => c.kind === 'station_equivalent' && c.reference_case === true,
          )
          if (refCase) {
            setSelection(refCase.case_id)
            const allowed = admittedEnginesRef.current
            const preferred = refCase.engines.find(e => allowed.includes(e)) ?? refCase.engines[0] ?? ''
            setEngine(preferred)
          }
        }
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
    execController.current?.abort()
    execSeq.current += 1
    setExecBusy(false)
    setExecError('')
    if (nextId !== selection) {
      setLocalExecResult(null)
      onExecutionResult?.(null)
    }
    setSelection(nextId)
    const found = data?.cases.find(c => c.case_id === nextId && c.kind === kind)
    if (!found) {
      setEngine('')
      return
    }
    const preferred = found.engines.find(e => admittedEngines.includes(e)) ?? found.engines[0] ?? ''
    setEngine(preferred)
  }

  const stationGroups = useMemo(() => {
    if (kind !== 'station_equivalent' || !data) return []
    const map = new Map<string, StationEquivalentCaseItem[]>()
    for (const c of data.cases) {
      if (c.kind !== 'station_equivalent') continue
      const label = stationGroupLabel(c)
      const list = map.get(label)
      if (list) list.push(c)
      else map.set(label, [c])
    }
    return Array.from(map.entries())
  }, [kind, data])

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
    if (item.kind === 'station_equivalent') {
      resolvedTier = 'station_equivalent_experiment'
    } else if (canClaimFull && item.capability_tier === 'full_operating_case') {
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
        (item.kind === 'branch' || item.kind === 'station_equivalent' || item.kind === 'full') &&
        item.power_flow_ready &&
        selectedEngineDeclared &&
        !selectedEngineAdmitted,
      anyAdmitted: canOpenTopology || canRunAcPowerflow || canRunSectionRecalc,
    }
  }, [item, engine, gatewayBound, admittedEngines])

  function runZeroWakeExecute(
    targetItem: GridCaseItem,
    action: 'run_ac_powerflow' | 'run_section_recalc',
    options?: { forceRefresh?: boolean; engineOverride?: string },
  ) {
    if (typeof transport.executeGridCase !== 'function') return
    execController.current?.abort()
    const controller = new AbortController()
    execController.current = controller
    const seq = ++execSeq.current
    setExecBusy(true)
    setExecError('')
    const selectedEngine = action === 'run_ac_powerflow' ? (options?.engineOverride ?? engine) : undefined
    transport
      .executeGridCase(
        {
          case_item: targetItem,
          action,
          ...(selectedEngine ? { engine: selectedEngine } : {}),
          ...(options?.forceRefresh ? { force_refresh: true } : {}),
          ...(lastRevision.current !== undefined ? { expected_revision: lastRevision.current } : {}),
        },
        controller.signal,
      )
      .then(result => {
        if (controller.signal.aborted || execSeq.current !== seq) return
        revisionResetPendingRef.current = false
        // Always sync to the server's latest revision (including on stale_ignored) so retry succeeds cleanly.
        lastRevision.current = Math.max(lastRevision.current ?? 0, result.revision)
        setLocalExecResult(result)
        onExecutionResult?.(result)
      })
      .catch(cause => {
        if (controller.signal.aborted || execSeq.current !== seq) return
        setExecError(cause instanceof Error && cause.message ? cause.message : '权威算例执行失败。')
      })
      .finally(() => {
        if (!controller.signal.aborted && execSeq.current === seq) {
          setExecBusy(false)
        }
      })
  }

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
    } else if (typeof transport.executeGridCase === 'function') {
      runZeroWakeExecute(item, action)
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
              {supportedKinds.includes('station_equivalent') && (
                <option value="station_equivalent">多站等值实验</option>
              )}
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
                  {kind === 'station_equivalent'
                    ? stationGroups.map(([groupLabel, groupRows]) => (
                        <optgroup key={groupLabel} label={groupLabel}>
                          {groupRows.map(c => (
                            <option key={c.case_id} value={c.case_id}>
                              {formatBeijingMinute(c.observation_time)} · {c.name}
                              {c.reference_case ? '（参考分钟）' : ''}
                            </option>
                          ))}
                        </optgroup>
                      ))
                    : data.cases.map(c => (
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
                {(item.injection_verified !== undefined || item.thermal_rating_verified !== undefined) && (
                  <p className="gc-hint" data-testid="gc-quality-flags" role="status">
                    {item.injection_verified !== undefined && (
                      <span>{item.injection_verified ? '注入已核实' : '注入未核实'}</span>
                    )}
                    {item.injection_verified !== undefined && item.thermal_rating_verified !== undefined && ' · '}
                    {item.thermal_rating_verified !== undefined && (
                      <span>
                        {item.thermal_rating_verified
                          ? '热稳定限额已核实'
                          : '热稳定限额未核实（不可据此判定设备过载）'}
                      </span>
                    )}
                  </p>
                )}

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

                {item.kind === 'station_equivalent' && (
                  <>
                    <section className="gc-card gc-station-equiv" aria-label="多站等值网架摘要">
                      <dl className="gc-kv">
                        {item.series_code && (
                          <div>
                            <dt>算例系列</dt>
                            <dd>
                              {item.series_code}
                              {item.series_version ? ` · ${item.series_version}` : ''}
                            </dd>
                          </div>
                        )}
                        {item.analysis && (
                          <div>
                            <dt>分析类型</dt>
                            <dd>
                              <code>{item.analysis}</code>
                            </dd>
                          </div>
                        )}
                        {item.reference_case !== undefined && (
                          <div>
                            <dt>参考分钟</dt>
                            <dd>{item.reference_case ? '是（默认参考时刻）' : '否'}</dd>
                          </div>
                        )}
                        {item.model_ref && (
                          <div>
                            <dt>模型标识</dt>
                            <dd>{item.model_ref}</dd>
                          </div>
                        )}
                        <div>
                          <dt>等值节点</dt>
                          <dd>{item.preview.buses}</dd>
                        </div>
                        <div>
                          <dt>内部线路</dt>
                          <dd>{item.preview.lines}</dd>
                        </div>
                        <div>
                          <dt>电压等级</dt>
                          <dd>{item.preview.voltage_kv} kV</dd>
                        </div>
                        <div>
                          <dt>等值边界</dt>
                          <dd>{item.preview.boundaries}</dd>
                        </div>
                      </dl>
                      <div className="gc-station-chips" aria-label="等值厂站列表">
                        {item.preview.stations.map(station => (
                          <span key={station} className="gc-station-chip">
                            {station}
                          </span>
                        ))}
                      </div>
                      {normalizeLimitations(item.limitations).length > 0 && (
                        <ul className="gc-limitations" aria-label="算例限制说明">
                          {normalizeLimitations(item.limitations).map((limitation, idx) => (
                            <li key={idx}>{limitation}</li>
                          ))}
                        </ul>
                      )}
                      <small className="gc-scope-warning">
                        多站等值实验仅用于历史分钟等值网架潮流复现，禁止宣称完整省网历史运行方式、输电断面成员复算或生产安全结论。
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
                        disabled={execBusy}
                        onClick={() => triggerSolve('run_ac_powerflow')}
                      >
                        导入并执行交流潮流
                      </button>
                    )}
                    {policy.canRunSectionRecalc && (
                      <button
                        type="button"
                        className="gc-btn gc-draft"
                        disabled={execBusy}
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

                {execBusy && (
                  <p role="status" className="gc-status">
                    正在执行权威算例计算（零模型唤醒）…
                  </p>
                )}

                {execError && (
                  <p role="alert" className="gc-alert">
                    {execError}
                  </p>
                )}

                {activeExecResult && activeExecResult.case_id === item.case_id && (
                  <GridCaseResultCard
                    result={activeExecResult}
                    busy={execBusy}
                    onFallbackDraft={
                      activeExecResult.status === 'limited' &&
                      activeExecResult.gap === 'authority_solver_unavailable'
                        ? prepareDraft
                        : undefined
                    }
                    onForceRefresh={
                      typeof transport.executeGridCase === 'function' &&
                      (activeExecResult.action === 'run_ac_powerflow' ||
                        activeExecResult.action === 'run_section_recalc')
                        ? () =>
                            runZeroWakeExecute(
                              item,
                              activeExecResult.action as 'run_ac_powerflow' | 'run_section_recalc',
                              {
                                forceRefresh: true,
                                engineOverride: activeExecResult.engine ?? undefined,
                              },
                            )
                        : undefined
                    }
                  />
                )}
              </article>
            )}
          </>
        )}
      </div>
    </WorkbenchShell>
  )
}
