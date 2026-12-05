import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowUpRight,
  Clock3,
  Copy,
  Download,
  ExternalLink,
  GitBranch,
  Pause,
  Play,
  SlidersHorizontal,
} from 'lucide-react'
import WorkbenchShell from './WorkbenchShell'
import TaskPlanCriteriaList, { type TaskPlanCriterionItem } from './TaskPlanCriteriaList'
import ObjectiveDeliveryDownload from './ObjectiveDeliveryDownload'
import type { GoalControl, GoalMode } from './goalMode'
import type { SessionGoalPlan } from './threadWorkProtocol'
import type { HttpThreadTransport } from './threadHttpTransport'
import type { NativeArtifact } from './nativeArtifacts'
import {
  missionCriterionLabels,
  missionExecutionLabels,
  missionReasonLabels,
  missionTaskLabels,
  useMissionProgress,
  useMissionResume,
} from './MissionStatus'
import './taskPlanWorkbench.css'

const GOAL_STATE_LABELS: Record<string, string> = {
  ready: '等待执行',
  running: '执行中',
  waiting: '等待结果',
  paused: '已暂停',
  completed: '已完成',
  failed: '执行失败',
  cancelled: '已取消',
}

const GOAL_REASONS: Record<string, string> = {
  user_pause: '用户暂停',
  objective_revised: '目标已修改，请恢复执行',
  attempt_budget_exhausted: '已达到执行次数上限',
  deadline_elapsed: '已到截止时间',
  goal_planning_failed: '目标规划失败，可恢复后重新规划',
  goal_review_pending: '本步成果已保存，正在复盘',
  goal_review_invalid: '复盘结果未通过校验。已保存的回复和制品仍可查看。',
  goal_receipt_missing: '缺少有效进度回执',
  attempt_interrupted: '执行中断，需要检查后恢复',
  attempt_failed: '本次执行失败，可检查已有成果后恢复',
  attempt_cancelled: '执行已停止',
}

const GOAL_REVIEW_REASONS: Record<string, string> = {
  goal_review_unavailable: '复盘暂不可用。已保存成果，可以重新复盘。',
  goal_review_reference_unavailable: '复盘引用了无法核对的制品或证据。',
  goal_review_next_step_invalid: '复盘提出的下一步与保存的计划不匹配。',
  goal_review_criteria_incomplete: '复盘还没有逐项核实全部完成条件。',
  goal_review_criterion_unverified: '至少有一项完成条件缺少可核对的证据。',
}

const GOAL_CONTINUATION_REASONS: Record<string, string> = {
  goal_continuation_product_context_unavailable: '部分成果暂时无法绑定。',
  goal_continuation_authority_input_unavailable: '本步所需的来源暂时无法核对。',
  goal_continuation_worker_unavailable: '本步所需的执行器暂不可用。',
}

function goalStateBadgeClass(goal: GoalMode, stateLabel?: string): string {
  if (goal.state === 'failed' || goal.state === 'cancelled') return 'wb-badge is-danger'
  if (goal.state === 'paused' || goal.reason === 'goal_review_pending' || goal.reason === 'partial_delivery') return 'wb-badge is-brass'
  if (goal.state === 'completed' || stateLabel === '执行中') return 'wb-badge'
  return 'wb-badge is-slate'
}

function missionStateBadgeClass(state?: string, reason?: string): string {
  if (state === 'failed' || state === 'blocked' || state === 'cancelled') return 'wb-badge is-danger'
  if (state === 'paused' || state === 'waiting_review' || reason === 'partial_delivery') return 'wb-badge is-brass'
  if (state === 'delivered' || state === 'running') return 'wb-badge'
  return 'wb-badge is-slate'
}

function formatDeadline(iso?: string): string | null {
  if (!iso) return null
  const ms = Date.parse(iso)
  if (!Number.isFinite(ms)) return null
  return new Date(ms).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

/** Full-height Task Plan workbench unifying Goal planning and Mission orchestration on WorkbenchShell. */
export default function TaskPlanWorkbench({
  transport,
  goal,
  goalPlan,
  goalPlanning = false,
  goalObjective = '',
  goalDisabled = false,
  goalExecuting = false,
  onGoalControl,
  missionId,
  missionProgress,
  onCopyHandoff,
  onOpenChildSession,
  onOpenArtifact,
}: {
  transport: HttpThreadTransport
  goal?: GoalMode
  goalPlan?: SessionGoalPlan
  goalPlanning?: boolean
  goalObjective?: string
  goalDisabled?: boolean
  goalExecuting?: boolean
  onGoalControl?: (kind: GoalControl, payload: Record<string, string | number>) => void
  missionId?: string
  missionProgress?: ReturnType<typeof useMissionProgress>
  onCopyHandoff?: (id: string, revision: number) => void
  onOpenChildSession?: (threadId: string) => void
  onOpenArtifact?: (file: NativeArtifact) => void
}) {
  const [revised, setRevised] = useState(goal?.objective ?? goalObjective)
  const [highlightedTaskId, setHighlightedTaskId] = useState<string | null>(null)

  useEffect(() => {
    setRevised(goal?.objective ?? goalObjective)
  }, [goal?.objective, goalObjective])

  const dummyProgress: ReturnType<typeof useMissionProgress> = missionProgress ?? {
    mission: undefined,
    label: '',
    apply: () => {},
  }
  const { resume, resuming, resumeError, saveProduct, download, downloadError } = useMissionResume(
    transport,
    missionId,
    dummyProgress,
  )

  const mission = missionProgress?.mission
  const missionLabel = missionProgress?.label ?? ''

  // Goal derived state
  const reviewRetry = goal?.state === 'paused' && goal.reason?.startsWith('goal_review_')
  const inputRequired = goal?.state === 'paused' && goal.reason === 'goal_review_input_required'
  const resumeLimit =
    goal &&
    !reviewRetry &&
    (goal.attempts_admitted >= goal.max_attempts
      ? '原目标已用完执行次数。'
      : Date.parse(goal.deadline_at) <= Date.now()
        ? '原目标已到截止时间。'
        : undefined)
  const goalStateLabel =
    goal &&
    (goalPlanning && goal.state === 'ready'
      ? '正在规划'
      : goal.reason === 'goal_review_pending'
        ? '正在复盘'
        : goal.reason === 'partial_delivery'
          ? '部分完成'
          : GOAL_STATE_LABELS[goal.state])
  const goalReasonText =
    goal?.reason && goal.reason !== 'goal_review_pending' && goal.reason !== 'partial_delivery'
      ? (inputRequired && (goalPlan?.lastDecision || '等待补充信息')) ||
        GOAL_REVIEW_REASONS[goal.reason] ||
        GOAL_REASONS[goal.reason] ||
        (goal.reason.startsWith('goal_continuation_')
          ? `下一步已保留。${GOAL_CONTINUATION_REASONS[goal.reason] || '执行条件尚未满足。'}`
          : goal.reason)
      : undefined
  const goalCanPause = Boolean(goal && (['ready', 'running'].includes(goal.state) || goal.reason === 'goal_review_pending'))
  const goalCanResume = Boolean(
    goal && ['paused', 'waiting'].includes(goal.state) && goal.reason !== 'goal_review_pending' && !resumeLimit,
  )
  const goalStepPercent =
    goalPlan && goalPlan.steps.length > 0
      ? Math.round(((goalPlan.stepIndex + 1) / goalPlan.steps.length) * 100)
      : goal?.state === 'completed'
        ? 100
        : 0
  const goalDeadlineLabel = formatDeadline(goal?.deadline_at)
  const goalCriteriaItems: TaskPlanCriterionItem[] = (goalPlan?.criteria ?? []).map((label, index) => ({
    label,
    verdict: goalPlan?.criterionVerdicts?.[index] ?? 'unknown',
    references: goalPlan?.criterionReferences?.[index],
  }))

  // Mission derived state
  const tasks = mission?.tasks ?? []
  const missionHandoff =
    mission?.state === 'paused' && (mission.reason === 'agent_paused' || mission.reason === 'organizer_waiting_user')
  const missionCanResume = Boolean(
    missionId && (missionHandoff || (mission?.state === 'delivered' && mission.reason === 'partial_delivery')),
  )
  const taskPositions = new Map(tasks.map((task, index) => [task.id, index + 1]))
  const taskGaps = new Map(mission?.openItems?.map(item => [item.taskId, item.reason]))
  const openItems = mission?.openItems?.filter(item => item.kind !== 'organizer' && !taskPositions.has(item.taskId || '')) ?? []
  const verifiedProducts = [
    ...new Map((mission?.criteria ?? []).flatMap(criterion => (criterion.products ?? []).map(file => [file.artifact_id, file] as const))).values(),
  ]
  const verifiedCount = tasks.filter(task => task.state === 'verified').length
  const missionPercent =
    tasks.length > 0
      ? Math.round((verifiedCount / tasks.length) * 100)
      : mission?.state === 'delivered'
        ? 100
        : 0
  const missionCriteriaItems: TaskPlanCriterionItem[] = (mission?.criteria ?? []).map(criterion => ({
    label: criterion.label,
    verdict:
      criterion.status === 'met'
        ? 'met'
        : criterion.status === 'not_met'
          ? 'unmet'
          : 'unknown',
    explanation: criterion.explanation,
    products: criterion.products,
  }))

  const headerTitle = goal ? goal.objective : mission?.objective || missionId || '任务计划'
  const headerRevision = goal ? `v${goal.objective_revision}` : mission ? `v${mission.revision}` : undefined

  return (
    <WorkbenchShell
      ariaLabel="任务计划工作台"
      topbar={
        <div className="tp-topbar">
          <div className="tp-topbar-head">
            <div className="tp-topbar-title">
              <h3>{headerTitle}</h3>
              {headerRevision && <span className="wb-badge is-slate">{headerRevision}</span>}
              {goal && goalStateLabel && (
                <span className={goalStateBadgeClass(goal, goalStateLabel)}>{goalStateLabel}</span>
              )}
              {missionId && missionLabel && (
                <span className={missionStateBadgeClass(mission?.state, mission?.reason)}>
                  {missionLabel}
                </span>
              )}
            </div>
            <div className="tp-topbar-actions">
              {goalCanPause && onGoalControl && (
                <button
                  type="button"
                  className="wb-btn"
                  disabled={goalDisabled}
                  onClick={() => onGoalControl('pause_goal', {})}
                >
                  <Pause size={12} aria-hidden="true" />
                  暂停目标
                </button>
              )}
              {goalCanResume && onGoalControl && (
                <button
                  type="button"
                  className="wb-btn is-primary"
                  disabled={goalDisabled || goalExecuting}
                  onClick={() => onGoalControl('resume_goal', {})}
                >
                  <Play size={12} aria-hidden="true" />
                  {inputRequired ? '恢复目标并复盘' : reviewRetry ? '重新复盘已保存成果' : '继续原目标'}
                </button>
              )}
              {missionCanResume && (
                <button
                  type="button"
                  className="wb-btn is-primary"
                  disabled={resuming}
                  onClick={() => void resume()}
                >
                  <Play size={12} aria-hidden="true" />
                  {resuming ? '正在恢复 Mission' : '继续 Mission'}
                </button>
              )}
              {mission && onCopyHandoff && (
                <button
                  type="button"
                  className="wb-btn"
                  onClick={() => onCopyHandoff(mission.missionId, mission.revision)}
                >
                  <Copy size={12} aria-hidden="true" />
                  复制 Mission 续作引用
                </button>
              )}
            </div>
          </div>

          {(goal || tasks.length > 0) && (
            <div className="tp-progress-row">
              {goal && (
                <>
                  {goalPlan && (
                    <span>
                      第 {goalPlan.stepIndex + 1}/{goalPlan.steps.length} 步
                    </span>
                  )}
                  <span>
                    次数 {goal.attempts_admitted}/{goal.max_attempts} 次
                  </span>
                  {goalDeadlineLabel && (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      <Clock3 size={12} aria-hidden="true" />
                      截止 {goalDeadlineLabel}
                    </span>
                  )}
                </>
              )}
              {missionId && tasks.length > 0 && (
                <span>
                  子任务 {verifiedCount}/{tasks.length} 已核对
                </span>
              )}
              <div className="tp-progress-bar" aria-hidden="true">
                <i style={{ width: `${goal ? goalStepPercent : missionPercent}%` }} />
              </div>
            </div>
          )}
        </div>
      }
    >
      <div className="wb-inspector-body">
        <div className="tp-workbench-stack">
          {resumeError && <p role="alert">{resumeError}</p>}
          {goalReasonText && (
            <div className="tp-gap-note" role="status">
              <AlertTriangle size={13} aria-hidden="true" style={{ marginRight: 5, verticalAlign: '-2px' }} />
              {goalReasonText}
            </div>
          )}
          {goal && resumeLimit && ['paused', 'waiting'].includes(goal.state) && goal.reason !== 'goal_review_pending' && (
            <div className="tp-gap-note">
              {resumeLimit} 可在消息框用 <code>/goal resume</code> 指定新的总次数（<code>--max-attempts</code>）或 UTC 截止时间（<code>--deadline</code>）。
            </div>
          )}

          {/* Goal Steps & Settings */}
          {goal && (
            <>
              {goalPlan && (
                <section className="wb-card" aria-label="目标执行步骤">
                  <div className="wb-card-title">
                    <span>执行步骤流</span>
                    <span className="wb-badge is-slate">
                      第 {goalPlan.stepIndex + 1}/{goalPlan.steps.length} 步
                    </span>
                  </div>
                  <ol className="tp-step-list">
                    {goalPlan.steps.map((step, index) => {
                      const active = index === goalPlan.stepIndex
                      const unavailable = goalPlan.unavailableSteps?.includes(index)
                      return (
                        <li
                          key={`${index}:${step.instruction}`}
                          className="tp-step-card"
                          aria-current={active ? 'step' : undefined}
                        >
                          <div className="tp-step-head">
                            <div className="tp-step-title">
                              <span className="tp-step-index">{index + 1}</span>
                              <span>{step.instruction}</span>
                            </div>
                            <div className="tp-step-meta">
                              {active && <span className="wb-badge">当前步骤</span>}
                              {unavailable && <span className="wb-badge is-danger">未完成</span>}
                            </div>
                          </div>
                          <p className="tp-step-note">预期成果：{step.expectedResult}</p>
                        </li>
                      )
                    })}
                  </ol>
                </section>
              )}

              <TaskPlanCriteriaList ariaLabel="Goal 完成条件" title="完成条件核对" items={goalCriteriaItems} />

              {goal.state === 'completed' && goalPlan?.closureSummary && (
                <section className="wb-card" aria-label="目标交付">
                  <div className="wb-card-title">
                    <span>Goal 整体交付</span>
                    <span className="wb-badge">{goalStateLabel || '已完成'}</span>
                  </div>
                  <p className="tp-step-note" style={{ color: 'var(--wb-ink)' }}>
                    {goalPlan.closureSummary}
                  </p>
                  <ObjectiveDeliveryDownload
                    fileName={`goal-delivery-v${goal.objective_revision}.md`}
                    delivery={{
                      title: 'Goal 整体交付',
                      objective: goal.objective,
                      revision: goal.objective_revision,
                      status: goalStateLabel || '已完成',
                      summary: goalPlan.closureSummary,
                      criteria: goalPlan.criteria.map((label, index) => ({
                        label,
                        status:
                          goalPlan.criterionVerdicts?.[index] === 'met'
                            ? '已满足'
                            : goalPlan.criterionVerdicts?.[index] === 'unmet'
                              ? '未满足'
                              : '待核实',
                        references: goalPlan.criterionReferences?.[index],
                      })),
                    }}
                  />
                </section>
              )}

              {!['completed', 'failed', 'cancelled'].includes(goal.state) && onGoalControl && (
                <section className="wb-card" aria-label="目标设置">
                  <details className="goal-settings">
                    <summary className="wb-card-title" style={{ cursor: 'pointer', listStyle: 'none' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <SlidersHorizontal size={13} aria-hidden="true" />
                        修改或结束目标
                      </span>
                      <span className="wb-badge is-slate">展开设置</span>
                    </summary>
                    <div className="tp-settings-form">
                      <label>
                        <span>修改目标</span>
                        <input value={revised} onChange={event => setRevised(event.target.value)} />
                      </label>
                      <div className="tp-step-actions">
                        <button
                          type="button"
                          className="wb-btn is-primary"
                          disabled={goalDisabled || !revised.trim() || revised === goal.objective}
                          onClick={() => onGoalControl('revise_goal_objective', { objective: revised })}
                        >
                          保存目标修改
                        </button>
                        <button
                          type="button"
                          className="wb-btn"
                          disabled={goalDisabled}
                          onClick={() => onGoalControl('cancel_goal', {})}
                        >
                          取消目标
                        </button>
                      </div>
                    </div>
                  </details>
                </section>
              )}
            </>
          )}

          {/* Mission Subtasks, Criteria & Delivery */}
          {missionId && (
            <>
              {mission?.conclusionSummary && (
                <section className="wb-card" aria-label="Mission 整体交付">
                  <div className="wb-card-title">
                    <span>Mission 整体交付</span>
                    <span className={missionStateBadgeClass(mission.state, mission.reason)}>{missionLabel}</span>
                  </div>
                  <p className="tp-step-note" style={{ color: 'var(--wb-ink)' }}>
                    {mission.conclusionSummary}
                  </p>
                  {(mission.planConcluded || (mission.state === 'delivered' && mission.reason === 'partial_delivery')) && (
                    <ObjectiveDeliveryDownload
                      fileName={`mission-delivery-v${mission.revision}.md`}
                      delivery={{
                        title: 'Mission 整体交付',
                        objective: mission.objective,
                        revision: mission.revision,
                        status: missionLabel,
                        summary: mission.conclusionSummary,
                        criteria: (mission.criteria ?? []).map(criterion => ({
                          label: criterion.label,
                          status: missionCriterionLabels[criterion.status || 'unknown'],
                          explanation: criterion.explanation,
                          references: criterion.products?.map(file => `${file.file_name} · SHA-256 ${file.sha256}`),
                        })),
                      }}
                    />
                  )}
                </section>
              )}

              {tasks.length > 0 && (
                <section className="wb-card" aria-label="Mission 执行计划">
                  <div className="wb-card-title">
                    <span>Mission 子任务流</span>
                    <span className="wb-badge is-slate">{tasks.length} 项子任务</span>
                  </div>
                  <ol className="tp-step-list">
                    {tasks.map((task, index) => {
                      const dependencies = task.dependencies
                        .map(id => ({ id, pos: taskPositions.get(id) }))
                        .filter((dep): dep is { id: string; pos: number } => dep.pos !== undefined)
                      const reason = missionReasonLabels[taskGaps.get(task.id) || '']
                      const highlighted = highlightedTaskId === task.id
                      return (
                        <li
                          key={task.id}
                          className={`tp-step-card${highlighted ? ' is-highlighted' : ''}`}
                          aria-current={task.state === 'running' ? 'step' : undefined}
                        >
                          <div className="tp-step-head">
                            <div className="tp-step-title">
                              <span className="tp-step-index">{index + 1}</span>
                              <span>{task.objective}</span>
                            </div>
                            <div className="tp-step-meta">
                              <span className="wb-badge is-slate">{missionExecutionLabels[task.execution]}</span>
                              <span className={missionStateBadgeClass(task.state)}>
                                {missionTaskLabels[task.state] || '待处理'}
                              </span>
                              {task.revision > 1 && (
                                <span className="wb-badge is-brass">第 {task.revision} 版</span>
                              )}
                            </div>
                          </div>

                          {dependencies.length > 0 && (
                            <div className="tp-step-meta">
                              {dependencies.map(dep => (
                                <button
                                  key={dep.id}
                                  type="button"
                                  className="wb-btn"
                                  aria-pressed={highlightedTaskId === dep.id}
                                  onClick={() => setHighlightedTaskId(prev => (prev === dep.id ? null : dep.id))}
                                >
                                  <GitBranch size={11} aria-hidden="true" />
                                  依赖第 {dep.pos} 项
                                </button>
                              ))}
                            </div>
                          )}

                          {reason && <div className="tp-gap-note">{reason}</div>}

                          {(task.childThreadId || (task.products && task.products.length > 0)) && (
                            <div className="tp-step-actions">
                              {task.childThreadId && onOpenChildSession && (
                                <button
                                  type="button"
                                  className="wb-btn"
                                  onClick={() => onOpenChildSession(task.childThreadId!)}
                                >
                                  <ArrowUpRight size={12} aria-hidden="true" />
                                  打开子会话
                                </button>
                              )}
                              {task.products?.map(file => (
                                <button
                                  key={file.artifact_id}
                                  type="button"
                                  className="wb-btn"
                                  aria-label={`查看关联成果 ${file.file_name}`}
                                  onClick={() => onOpenArtifact?.(file)}
                                >
                                  <ExternalLink size={12} aria-hidden="true" />
                                  查看关联成果 · {file.file_name}
                                </button>
                              ))}
                            </div>
                          )}
                        </li>
                      )
                    })}
                  </ol>
                </section>
              )}

              {openItems.length > 0 && (
                <section className="wb-card" aria-label="Mission 未完成事项">
                  <div className="wb-card-title">
                    <span>未完成与缺口事项</span>
                    <span className="wb-badge is-brass">{openItems.length}</span>
                  </div>
                  <ul className="tp-criteria-list">
                    {openItems.map((item, index) => (
                      <li key={index} className="tp-gap-note">
                        {item.kind === 'mission_plan_incomplete'
                          ? '计划尚未完整'
                          : `${missionTaskLabels[item.state || ''] || '待处理'} · ${item.objective || '子任务'}`}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <TaskPlanCriteriaList
                ariaLabel="Mission 完成条件"
                title="完成条件核对"
                items={missionCriteriaItems}
                onOpenProduct={onOpenArtifact}
                onDownloadProduct={file => void saveProduct(file)}
                downloadingArtifactId={download}
              />

              {verifiedProducts.length > 0 && (
                <section className="wb-card" aria-label="已核验成果">
                  <div className="wb-card-title">
                    <span>已核验成果</span>
                    <span className="wb-badge">{verifiedProducts.length} 份</span>
                  </div>
                  <div className="tp-step-actions">
                    {verifiedProducts.map(file => (
                      <button
                        key={file.artifact_id}
                        type="button"
                        className="wb-btn"
                        disabled={Boolean(download)}
                        onClick={() => void saveProduct(file)}
                      >
                        <Download size={12} aria-hidden="true" />
                        {download === file.artifact_id ? '正在核验并下载' : `下载 ${file.file_name}`}
                      </button>
                    ))}
                  </div>
                  {downloadError && <p role="alert">{downloadError}</p>}
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </WorkbenchShell>
  )
}
