import {Layers} from 'lucide-react'
import ResultRowTable,{type RowSelectionControls} from './ResultRowTable'
import { receiptDuration, parseToolBatch, parseToolDispatchReceipt, parseToolExecutionReceipt, type ToolExecutionReceipt } from './toolExecutionReceipt'
import {parseServiceBusCalls,serviceBusSummary,type ServiceBusCalls} from './serviceBusCalls'
import ServiceBusCallDetails from './ServiceBusCallDetails'
import {serverNow} from './serverClock'
import WelcomeConnections from './WelcomeConnections'
import {instructionProductScopes,instructionProductLabel,type InstructionProductScope} from './instructionProducts'
import ResearchProgressSummary from './ResearchProgressSummary'
import ReaderProgress from './ReaderProgress'
import AnswerResultView, {parseAnswerView, type AnswerView} from './AnswerResultView'
import {readerUpdate, readerUpdates, type ReaderUpdate} from './readerUpdates'
import {applicationCapacity,observeCapacity} from './applicationCapacity'
import {capacityFailureNotice} from './capacityFailure'
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode,type RefObject } from 'react'
import {consumeAnswerArrival, hasAnswerArrival} from './answerRenderTiming'
import {useSessionViewState,useHasSavedSessionPosition} from './workspaceSessionCache'
import { createPortal } from 'react-dom'
import ProductReferenceChips,{type ProductReferenceReader} from './ProductReferenceChips'
import {productSelectionKey,parseContextProductRefs,type ContextProductRef} from './threadProducts'
import { readDraft, writeDraft } from './threadSessionState'
import ThreadCommandMenu from './ThreadCommandMenu'
import InstructionAttachments,{bindInstructionAttachments,type InstructionFile,type InstructionFileReader,type InstructionFileSaver} from './InstructionAttachments'
import { buildInputSubmission, composerSubmission, emptyInputDraft, nextInputDraft, readInputDraft, writeInputDraft, inputDraftError, type InputCatalog, type InputDraft, type InputSubmission } from './threadInput'
import ThreadSettingsMenu, { useCloseThreadSettings } from './ThreadSettingsMenu'
import ThreadSystemNotice from './ThreadSystemNotice'
import { projectSystemNotices, type ThreadSystemNotice as SystemNotice } from './threadSystemNotices'
import { answerEvidenceState, evidenceStateCopy, type AnswerEvidenceState } from './threadEvidenceState'
import InferenceEvidencePanel, { type FailureEvidence, type ToolExecutionRecord } from './InferenceEvidencePanel'
import ResearchEvidence, { parseResearchSnapshot, type ResearchSnapshot } from './ResearchEvidence'
import { projectTaskProgress, projectTaskStepDiagnostics, projectResearchBranches, type TaskProgress, type TaskStepDiagnostic, type ResearchBranch } from './taskProgress'
import TaskStepProcess, { RecordedResult, StepErrorDetails, projectTaskSteps, ResearchBranchItems, readStepOpen, saveStepOpen, toolExecutionMs, type StepFoldCommand, type TaskStep } from './TaskStepProcess'
import ExecutionGraphProcess, { graphTraceIssues, type GraphTraceFocus } from './ExecutionGraphProcess'
import {projectProcessCompactions,type ProcessCompaction} from './processCompactions'
import ProcessCallTrace, { modelCallMs, type ProcessModelCall } from './ProcessCallTrace'
import { projectProcessModelRequests } from './processModelRequests'
import {scriptOpeningIntent} from './executionIntent'
import {summarizeLlmPoolCalls} from './processLlmPool'
import {summarizeModelRequestPool,uniqueModelRequests} from './processModelRequestPool'
import {isExecutionLifecycleStep} from './executionLifecycle'
import {nativeGraphFocus} from './nativeGraphFocus'
import {projectInitialThinking,type InitialThinking} from './ThinkingProcess'
import type {ThinkingPreview} from './thinkingPreview'
import { projectExecutionGraph, type ExecutionGraph } from './executionGraph'
import ResultExplorer from './ResultExplorer'
import { taskResultCollections, type TaskResultCollection } from './taskResultCollections'
import InstructionMarkers from './InstructionMarkers'
import AnswerDetailSheet from './AnswerDetailSheet'
import AttemptRecordPanel, { type AttemptRecordReader } from './AttemptRecordPanel'
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  MessagePartPrimitive,
  MessagePrimitive,
  ThreadPrimitive,
  type ThreadMessageLike,
  useAui,
  useAuiState,
  useExternalStoreRuntime,
} from '@assistant-ui/react'
import { AlertTriangle, Activity, ArrowUp, Check, ChevronDown, ChevronUp, Copy, FileCheck2, FileText, ListTree, Network, RotateCcw, SlidersHorizontal, Square, MessageCircle, Maximize2, ChevronsUpDown, ChevronsDownUp, X } from 'lucide-react'
import MarkdownContent from './MarkdownContent'
import {progressLine, readerMessage} from './readerAdmission'
import generatedProgressPolicy from './progressPolicy.generated.json'
import { AlignmentInteractionContext } from './AlignmentCheckpointCard'
import { alignmentChoices, type AlignmentCheckpointPayload, type AlignmentResponseDecision } from './alignmentCheckpoint'
import type { EventEnvelope, ResultProjection, RuntimeMode } from './threadProtocol'
import type { CaseActionSnapshot, CaseExecutionSnapshot } from './threadProtocol'
import type { ThreadTransportState } from './threadClient'
import {projectNativeArtifacts,type NativeArtifact} from './nativeArtifacts'
import InstructionFiles from './InstructionFiles'
import type { ThreadCatalogCase } from './threadCatalog'
import { attemptFailureCopy, toolFailureCopy, toolFailureReason } from './threadFeedback'

type SendMode = 'automatic' | 'ordinary' | 'professional'

const InstructionProductsContext=createContext<{scopes:Map<string,InstructionProductScope>;open?:(scope:InstructionProductScope)=>void}>({scopes:new Map()})
const AnswerReadingContext = createContext<{
  connected?: boolean
  silentThrough?: number
  collapsed: ReadonlySet<string>
  toggle: (id: string, control: HTMLButtonElement) => void
  restoreAnchor: (id: string) => void
  preserveControl: (id: string, element: HTMLElement) => void
  finishedAttempt?: {id:string;sequence:number}
}>({ collapsed: new Set(), toggle: () => {}, restoreAnchor: () => {}, preserveControl: () => {} })

const ChatMessageContext = createContext<Parameters<typeof ChatMessage>[0] | null>(null)
const AttemptRecordsContext = createContext<AttemptRecordReader | undefined>(undefined)
const HistoricalProcessContext = createContext<((attemptId: string) => void) | undefined>(undefined)

function ThreadChatMessage() {
  const props = useContext(ChatMessageContext)
  return props ? <ChatMessage {...props} /> : null
}

const EMPTY_PROMPTS = [
  '有哪些 PyPSA 的电网模型？',
  '有哪些 pandapower 的电网模型？',
  'IEEE-39 有哪些母线和线路？',
  '对 IEEE-39 执行一次交流潮流。',
  '筛查负载率最高的三条线路。',
] as const

export type ChatActivity = {
  toolBatch?: import('./toolExecutionReceipt').ToolBatch
  dispatchReceipt?: import('./toolExecutionReceipt').ToolDispatchReceipt
  skillName?: string
  executionReceipt?: ToolExecutionReceipt
  serviceBusCalls?: ServiceBusCalls
  id: string
  label: string
  source: string
  status: 'running' | 'completed' | 'failed' | 'cancelled'
  startedAt?: string
  finishedAt?: string
  durationMs?: number
  taskStepId?: string
  taskStepNumber?: number
  stepToolNumber?: number
  failure?: { code?: string; message?: string; summary?: string }
  operation?: string
  outputExcerpt?: string
  warning?: string
  /** Registered tool id. `label` may be the call's purpose sentence. */
  toolName?: string
}

const TOOL_LABELS: Record<string, string> = {
  agent_skill: '技能',
  agent_tool_search: '查找可用工具',
  agent_tool_load: '加载工具',
  agent_resource_open: '读取引用资料',
  agent_research_read: '读取已保存的研究记录',
  agent_research_update: '保存研究进展与待解决问题',
  agent_research_depth: '调整后续推理深度',
  agent_task_progress: '记录任务进展',
  agent_mission_read: '读取 Mission 状态',
  agent_mission_prepare_task: '准备子任务',
  agent_mission_update_plan: '更新任务计划',
  agent_mission_bind_origin_execution: '登记主会话直办',
  agent_mission_ready: '提交任务执行',
  agent_mission_wait: '等待后续指令',
  agent_mission_conclude: '核对任务成果',
  agent_tools_execute: '执行多步数据处理',
  agent_task_records_read: '读取原任务记录',
  grid_model_list: '读取模型目录',
  grid_context_get: '读取模型上下文',
  grid_context_open: '打开模型上下文',
  grid_model_element_get: '读取模型元件',
  grid_topology_branch_endpoints: '解析线路端点',
  grid_model_constraints_describe: '获取模型约束',
  grid_model_dataset_list: '获取模型数据集',
  grid_model_dataset_query: '查询模型数据',
  grid_model_dataset_describe: '读取模型数据字段',
  grid_result_dataset_query: '查询计算结果',
  grid_result_dataset_describe: '读取计算结果字段',
  grid_analysis_powerflow_ac: '计算交流潮流',
  grid_analysis_operation_list: '读取可用分析操作',
  grid_environment_describe: '读取运行环境',
  grid_guide_open: '读取分析指南',
}

function toolName(event: EventEnvelope): string {
  return typeof event.payload.tool_name === 'string'
    ? event.payload.tool_name
    : typeof event.payload.capability === 'string' ? event.payload.capability : event.eventType
}

function activityId(event: EventEnvelope): string {
  return typeof event.payload.tool_call_id === 'string' ? event.payload.tool_call_id : toolName(event)
}

function activitySource(event: EventEnvelope): string {
  const name = toolName(event)
  const binding = typeof event.payload.binding_id === 'string' ? event.payload.binding_id
    : name.startsWith('grid_') ? 'grid' : name.startsWith('pypsa_') ? 'pypsa' : 'capstone'
  const capability = typeof event.payload.capability === 'string' ? event.payload.capability : toolName(event)
  return `${binding} · ${capability}`
}

/** Native observations stay distinct from Authority semantic tool events. */
function nativeToolActivity(event:EventEnvelope) {
  if(event.visibility!=='public'||event.eventType!=='runtime_event'||!event.attemptId)return
  const text=(value:unknown):value is string=>typeof value==='string'&&value.length>0&&value.length<=256&&value.trim()===value&&!/[\u0000-\u001f\u007f]/.test(value)
  const object=(value:unknown)=>value&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:undefined
  const payload=event.payload
  let task=payload.task_id,name=payload.tool_name,call=payload.tool_call_id
  let phase:'running'|'completed'='completed'
  let failed=payload.is_error===true
  let activity=object(payload.activity)
  if(payload.native_type==='tool_execution_start'||payload.native_type==='tool_execution_end') {
    phase=payload.native_type==='tool_execution_start'?'running':'completed'
  }else{
    const reference=object(payload.reference),metadata=object(reference?.metadata)
    if(payload.external_reference_kind!=='sources'||reference?.kind!=='native_tool_observation'
      ||reference.parent_attempt_id!==event.attemptId||(task!==undefined&&reference.task_id!==task)||!metadata)return
    task=reference.task_id;name=metadata.tool_name;call=metadata.tool_call_id;failed=metadata.is_error===true
    activity=object(metadata.activity)
  }
  if(!text(task)||!text(call)||!text(name))return
  let operation=typeof activity?.operation==='string'?activity.operation.slice(0,241):undefined
  if(name==='bash'&&typeof activity?.input_excerpt==='string'){
    try{
      const input=JSON.parse(activity.input_excerpt)
      if(typeof input?.command==='string'){
        const purpose=scriptOpeningIntent(input.command)
        if(purpose)operation=`# ${purpose}\n${operation??''}`
      }
    }catch{/* A bounded input excerpt can end before its JSON closes. */}
  }
  const rawOutput=typeof activity?.output_excerpt==='string'?activity.output_excerpt:undefined
  const outputExcerpt=rawOutput&&/(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|authorization|password|secret)["']?\s*[:=]/i.test(rawOutput)?'输出包含受保护配置或凭据信息，已隐藏。':rawOutput?.slice(0,601)
  const rawWarning=typeof activity?.warning==='string'?activity.warning:undefined
  const warning=rawWarning&&/(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|authorization|password|secret)["']?\s*[:=]/i.test(rawWarning)?'警告包含受保护信息，已隐藏。':rawWarning?.slice(0,241)
  const receipt = parseToolExecutionReceipt(activity?.execution_receipt,call)
  const skill=object(payload.skill_activity)
  const declaredSkill=typeof skill?.name==='string'?skill.name:operation?.match(/^([a-z0-9][a-z0-9_-]{0,127}) · (?:已加载|模型报告)$/)?.[1]
  const skillName=name==='agent_skill'&&declaredSkill&&/^[a-z0-9][a-z0-9_-]{0,127}$/.test(declaredSkill)?declaredSkill:undefined
  return {skillName,serviceBusCalls:parseServiceBusCalls(activity?.service_bus_calls),executionReceipt:receipt?.task_id===task?receipt:undefined,id:`native:${JSON.stringify([event.threadId,event.attemptId,task,call])}`,name,phase,failed,operation,outputExcerpt,warning}
}

export function projectAssistantActivity(events: readonly EventEnvelope[]): ChatActivity[] {
  const grouped = new Map<string, ChatActivity>()
  const dispatches=new Map<string,import('./toolExecutionReceipt').ToolDispatchReceipt>()
  const batches=new Map<string,import('./toolExecutionReceipt').ToolBatch>()
  for(const event of events){
    if(event.visibility==='public'&&event.eventType==='runtime_event'&&event.payload.native_type==='tool_batch'&&event.attemptId&&typeof event.payload.task_id==='string'){
      const batch=parseToolBatch(event.payload.tool_batch,event.payload.task_id)
      if(batch)for(const call of batch.call_ids)batches.set(`native:${JSON.stringify([event.threadId,event.attemptId,batch.task_id,call])}`,batch)
    }
    if(event.visibility!=='public'||event.eventType!=='runtime_event'||event.payload.native_type!=='tool_dispatch'||!event.attemptId)continue
    const payload=event.payload
    if(typeof payload.tool_call_id!=='string'||typeof payload.task_id!=='string')continue
    const receipt=parseToolDispatchReceipt(payload.dispatch_receipt,payload.tool_call_id)
    if(receipt?.task_id===payload.task_id)dispatches.set(`native:${JSON.stringify([event.threadId,event.attemptId,payload.task_id,payload.tool_call_id])}`,receipt)
  }
  for (const event of events) {
    const native=nativeToolActivity(event)
    if(native){
      const previous=grouped.get(native.id)
      const startedAt=previous?.startedAt||(native.phase==='running'?event.occurredAt:undefined)
      const finishedAt=previous?.finishedAt||(native.phase==='completed'?event.occurredAt:undefined)
      const skillName=native.skillName??previous?.skillName
      grouped.set(native.id,{id:native.id,toolName:native.name,skillName,label:skillName?skillName:(native.name==='agent_tools_execute'&&(native.operation||previous?.operation))||TOOL_LABELS[native.name] || native.name,source:`pi · ${native.name}`,
        serviceBusCalls:native.serviceBusCalls??previous?.serviceBusCalls,
        taskStepId:typeof event.payload.task_step_id==='string'?event.payload.task_step_id:previous?.taskStepId,
        taskStepNumber:typeof event.payload.task_step_number==='number'?event.payload.task_step_number:previous?.taskStepNumber,
        stepToolNumber:typeof event.payload.step_tool_number==='number'?event.payload.step_tool_number:previous?.stepToolNumber,
        toolBatch:batches.get(native.id),dispatchReceipt:dispatches.get(native.id),executionReceipt:native.executionReceipt??previous?.executionReceipt,operation:native.operation||previous?.operation,outputExcerpt:native.outputExcerpt||previous?.outputExcerpt,warning:native.warning||previous?.warning,
        ...(native.failed&&native.outputExcerpt?{failure:{summary:native.outputExcerpt}}:previous?.failure?{failure:previous.failure}:{}),
        status:native.failed||previous?.status==='failed'?'failed':finishedAt?'completed':native.phase,
        ...(startedAt?{startedAt}:{}),...(finishedAt?{finishedAt}:{}),
        ...(startedAt&&finishedAt?{durationMs:durationBetween(startedAt,finishedAt)}:{})})
      continue
    }
    if (event.eventType === 'research_step_resumed') {
      grouped.set(event.eventId, { id: event.eventId, label: '推理等待达到时限，继续当前会话',
        source: 'capstone · research', status: 'completed', finishedAt: event.occurredAt })
      continue
    }
    if (!['tool_started', 'tool_completed', 'tool_failed', 'tool_cancelled'].includes(event.eventType)) continue
    const id = activityId(event)
    const previous = grouped.get(id)
    const status = event.eventType === 'tool_started'
      ? 'running'
      : event.eventType === 'tool_failed' || event.payload.ok === false ? 'failed' : event.eventType === 'tool_cancelled' ? 'cancelled' : 'completed'
    const startedAt = previous?.startedAt || (event.eventType === 'tool_started' ? event.occurredAt : undefined)
    const failure = event.payload.failure && typeof event.payload.failure === 'object' && !Array.isArray(event.payload.failure) ? event.payload.failure as Record<string, unknown> : undefined
    grouped.set(id, {
      id,
      toolName: toolName(event),
      label: typeof event.payload.tool_name === 'string' || typeof event.payload.capability === 'string' ? TOOL_LABELS[toolName(event)] || toolName(event).replaceAll('_', ' ') : previous?.label || toolName(event),
      source: typeof event.payload.binding_id === 'string' || typeof event.payload.capability === 'string' ? activitySource(event) : previous?.source || activitySource(event),
      status,
      ...(failure ? { failure: { code: typeof failure.code === 'string' ? failure.code : undefined, message: typeof failure.message === 'string' ? failure.message : undefined, summary: typeof failure.summary === 'string' ? failure.summary : undefined } } : previous?.failure ? { failure: previous.failure } : {}),
      taskStepId: typeof event.payload.task_step_id === 'string' ? event.payload.task_step_id : previous?.taskStepId,
      taskStepNumber: typeof event.payload.task_step_number === 'number' ? event.payload.task_step_number : previous?.taskStepNumber,
      stepToolNumber: typeof event.payload.step_tool_number === 'number' ? event.payload.step_tool_number : previous?.stepToolNumber,
      ...(startedAt ? { startedAt } : {}),
      ...((event.eventType === 'tool_started' ? previous?.finishedAt : event.occurredAt) ? { finishedAt: event.eventType === 'tool_started' ? previous?.finishedAt : event.occurredAt } : {}),
      ...((event.eventType === 'tool_started' ? previous?.durationMs : durationBetween(startedAt, event.occurredAt)) !== undefined ? { durationMs: event.eventType === 'tool_started' ? previous?.durationMs : durationBetween(startedAt, event.occurredAt) } : {}),
    })
  }
  const terminal = [...events].reverse().find((event) => ['attempt_failed', 'attempt_cancelled', 'attempt_interrupted', 'attempt_completed'].includes(event.eventType))
  if (terminal && terminal.eventType !== 'attempt_completed') {
    const terminalStatus = terminal.eventType === 'attempt_cancelled' || terminal.eventType === 'attempt_interrupted' ? 'cancelled' : 'failed'
    for (const [id, item] of grouped) {
      if (item.status === 'running') grouped.set(id, { ...item, status: terminalStatus, finishedAt: terminal.occurredAt, durationMs: durationBetween(item.startedAt, terminal.occurredAt) })
    }
  }
  return [...grouped.values()]
}

function payloadText(event: EventEnvelope, nested = false): string {
  const source = nested && event.payload.payload && typeof event.payload.payload === 'object' && !Array.isArray(event.payload.payload)
    ? event.payload.payload as Record<string, unknown>
    : event.payload
  const value = source.text
  return typeof value === 'string' ? value : ''
}

function commandMode(event: EventEnvelope): SendMode {
  if (event.payload.kind === 'send_professional') return 'professional'
  if (event.payload.kind === 'send_auto') return 'automatic'
  return 'ordinary'
}

function stringRefs(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item.length > 0) : []
}

function formatDuration(durationMs: number): string {
  if (durationMs < 1000) return `${Math.max(0, Math.round(durationMs))}ms`
  const seconds = durationMs / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}m ${(seconds - minutes * 60).toFixed(0).padStart(2, '0')}s`
}

function caseStatusLabel(execution: CaseExecutionSnapshot): string {
  if (execution.status === 'completed') {
    const duration = execution.steps.reduce((total, step) => total + (step.durationMs || 0), 0)
    return `案例已完成 · ${execution.completedSteps} / ${execution.totalSteps} 步${duration > 0 ? ` · 总运行时长 ${formatDuration(duration)}` : ''}`
  }
  if (execution.status === 'cancelled') return `案例已停止 · ${execution.completedSteps} / ${execution.totalSteps} 步`
  if (execution.status === 'blocked') return `案例执行受阻 · ${execution.completedSteps} / ${execution.totalSteps} 步`
  if (execution.status === 'idle') return '准备开始案例'
  return `案例执行中 · ${execution.completedSteps} / ${execution.totalSteps}`
}

function caseStepDuration(step: CaseExecutionSnapshot['steps'][number], running: boolean): number | undefined {
  if (step.durationMs !== null) return step.durationMs
  if (!running) return undefined
  const details = step.details
  const started = typeof details.startedAt === 'string' ? details.startedAt : typeof details.started_at === 'string' ? details.started_at : undefined
  return started ? durationBetween(started, new Date().toISOString()) : undefined
}

function CaseStepDuration({ step, running }: { step: CaseExecutionSnapshot['steps'][number]; running: boolean }) {
  const [, tick] = useState(0)
  useEffect(() => {
    if (!running || step.durationMs !== null) return undefined
    const timer = window.setInterval(() => tick((value) => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [running, step.durationMs])
  const elapsed = caseStepDuration(step, running)
  return elapsed === undefined ? null : <small className="thread-case-step-duration">{running ? '运行中' : '运行'} {formatDuration(elapsed)}</small>
}

export type ThreadCaseProgressProps = {
  execution: CaseExecutionSnapshot
  connection?: ThreadTransportState | 'connecting'
  onAction: (actionId: CaseActionSnapshot['actionId']) => void
}

/** Compact, shared Case lifecycle projection for the Thread conversation. */
export function ThreadCaseProgress({ execution, connection = 'live', onAction }: ThreadCaseProgressProps) {
  const [detailsOpen, setDetailsOpen] = useState(false)
  const resync = connection === 'resync_required'
  const connectionReason = resync ? '先重新同步 Thread 后才能操作案例' : undefined
  const currentStep = execution.currentStep === null ? undefined : execution.steps[execution.currentStep - 1]
  return <section className={`thread-case-progress is-${execution.status}${resync ? ' is-resync' : ''}`} aria-label="案例执行">
    <div className="thread-case-heading"><div><span className="eyebrow">CASE</span><strong>{execution.displayName}</strong></div><span className="thread-case-status">{caseStatusLabel(execution)}</span></div>
    {execution.status === 'blocked' && currentStep && <div className="thread-case-blocked" role="alert"><strong>步骤 {currentStep.ordinal} 未完成</strong><span>运行被中断</span>{execution.disabledReasons.map((reason) => <span key={reason}>{reason}</span>)}</div>}
    {resync && <div className="thread-case-blocked" role="status"><strong>需要重新同步</strong><span>{connectionReason}</span></div>}
    <ol className="thread-case-steps">
      {execution.steps.map((step) => <li key={step.ordinal} className={`is-${step.status}${step.ordinal === execution.currentStep ? ' is-current' : ''}`}>
        <span className="thread-case-step-mark" aria-hidden="true">{step.status === 'completed' ? '✓' : step.status === 'running' ? '●' : step.status === 'failed' || step.status === 'interrupted' ? '!' : '○'}</span>
        <span className="thread-case-step-copy"><strong>{step.title}</strong><CaseStepDuration step={step} running={step.status === 'running'} /></span>
      </li>)}
    </ol>
    {execution.disabledReasons.length > 0 && execution.status !== 'blocked' && <div className="thread-case-disabled-reasons" aria-label="案例不可用原因">{execution.disabledReasons.map((reason) => <span key={reason}>{reason}</span>)}</div>}
    <div className="thread-case-actions" aria-label="案例操作">
      {execution.actions.map((action) => <button key={action.actionId} type="button" className="thread-case-action" disabled={!action.enabled || resync} title={resync ? connectionReason : undefined} onClick={() => { if (action.actionId === 'view_case_details') setDetailsOpen(true); onAction(action.actionId) }}>{action.label}</button>)}
    </div>
    {execution.status === 'completed' && detailsOpen && <div className="thread-case-details"><div className="thread-case-detail-panel" role="region" aria-label="案例过程详情">{execution.steps.map((step) => <article key={step.ordinal}><strong>步骤 {step.ordinal} · {step.title}</strong><dl>{Object.entries(step.details).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{typeof value === 'string' ? value : JSON.stringify(value)}</dd></div>)}</dl></article>)}</div></div>}
  </section>
}

export type ThreadCasePickerProps = {
  cases: readonly ThreadCatalogCase[]
  disabled?: boolean
  onStart: (caseId: string, caseVersion: string) => void
}

export function ThreadCasePicker({ cases, disabled = false, onStart }: ThreadCasePickerProps) {
  const [selected, setSelected] = useState(cases[0] ? `${cases[0].caseId}@${cases[0].caseVersion}` : '')
  useEffect(() => {
    if (!cases.some((item) => `${item.caseId}@${item.caseVersion}` === selected)) setSelected(cases[0] ? `${cases[0].caseId}@${cases[0].caseVersion}` : '')
  }, [cases, selected])
  const current = cases.find((item) => `${item.caseId}@${item.caseVersion}` === selected)
  if (cases.length === 0) return null
  return <section className="thread-case-picker" aria-label="注册案例"><div><span className="eyebrow">REGISTERED CASES</span><strong>选择一个案例开始</strong></div><select aria-label="注册案例" value={selected} disabled={disabled} onChange={(event) => setSelected(event.target.value)}>{cases.map((item) => <option key={`${item.caseId}@${item.caseVersion}`} value={`${item.caseId}@${item.caseVersion}`}>{item.displayName}</option>)}</select>{current && <small>{current.summary} · {current.stepCount} 步</small>}<button type="button" className="thread-case-action thread-case-start" disabled={disabled || !current} onClick={() => current && onStart(current.caseId, current.caseVersion)}>开始案例</button></section>
}

function durationBetween(startedAt: string | undefined, finishedAt: string | undefined): number | undefined {
  if (!startedAt || !finishedAt) return undefined
  const start = Date.parse(startedAt)
  const finish = Date.parse(finishedAt)
  if (!Number.isFinite(start) || !Number.isFinite(finish)) return undefined
  return Math.max(0, finish - start)
}

function terminalDetail(event: EventEnvelope): string | undefined {
  const candidates = [event.payload.message, event.payload.error, event.payload.reason]
  const detail = candidates.find((value): value is string => typeof value === 'string' && value.trim().length > 0)
  return detail && readerMessage(detail.trim())
}



const missingReaderMessage = '答复格式异常，无法确认正式正文。已保存的制品仍可查看。'

function terminalContent(event: EventEnvelope): string {
  if (event.eventType === 'attempt_failed') {
    const capacity=capacityFailureNotice(event.payload)
    if(capacity)return capacity
    const detail = terminalDetail(event)
    const code = typeof event.payload.error_code === 'string' ? event.payload.error_code : undefined
    return `**执行失败**\n\n${detail || attemptFailureCopy(code)}${detail && code ? `\n\n诊断代码：${code}` : ''}`
  }
  if (event.eventType === 'attempt_cancelled' && event.payload.reason === 'superseded_by_instruction') return '**已中止，切换到新指令。**'
  if (event.eventType === 'attempt_cancelled') return '**本次 Attempt 已取消**\n\n可以修改指令后重新发送。'
  const code = event.payload.error_code
  const answer = event.payload.answer
  if (event.eventType === 'attempt_interrupted' && typeof code === 'string' && typeof answer === 'string') {
    const title = code === 'terminal_write_failed' ? '执行结果结算失败' : '执行已中断'
    return `**${title}**\n\n${readerMessage(answer) || missingReaderMessage}\n\n诊断代码：${code}`
  }
  return '**本次 Attempt 已中断**\n\n可以查看执行过程，并在确认模型上下文后重新运行。'
}

type TaskIssue = {label: string; text: string}
type TaskOutcome = 'complete' | 'reported' | 'limited' | 'needs_input'
const progressPolicy: Readonly<Record<string, boolean | string>> = generatedProgressPolicy
const displayOutcomes = {completed:'complete', answered:'reported', resume:'limited', confirm:'needs_input'} as const
const taskLabels: Record<TaskOutcome, string> = {
  complete: '已完成', reported: '已答复', limited: '部分完成', needs_input: '待确认',
}

function taskDelivery(work: unknown, attemptId?: string): {taskOutcome?: TaskOutcome; taskIssues?: TaskIssue[]} {
  const state = (work as {task_state?: {schema?: unknown; revision_ref?: unknown;
    fulfillment?: {outcome?: unknown; gap_count?: unknown};
    business_report_source?: unknown; business_report?: Record<string, unknown>}} | undefined)?.task_state
  if (!attemptId || state?.schema !== 'capstone-task-state/1' || state.revision_ref !== attemptId) return {}
  const issues: TaskIssue[] = []
  let taskOutcome: TaskOutcome | undefined
  if ('fulfillment' in state) {
    const count = state.fulfillment?.gap_count
    const verdict = state.fulfillment?.outcome
    // Unknown or malformed receipts cannot promote a report to a verified result.
    taskOutcome = 'reported'
    if (typeof count === 'number' && Number.isSafeInteger(count) && count >= 0 && typeof verdict === 'string') {
      const display = progressPolicy[`${count === 0}|${verdict}`]
      if (display === 'completed' || display === 'answered' || display === 'resume' || display === 'confirm') {
        taskOutcome = displayOutcomes[display]
      }
    }
  }
  // A gap can describe a dependency. Only this attempt's public entries describe work for the reader.
  const current = state.business_report_source === attemptId
  if (state.business_report) {
    for (const [field, label] of [['completed', '已完成'], ['open', '下一步'], ['defects', '需复核'], ['blockers', '所需条件']] as const) {
      const items = state.business_report?.[field]
      if (Array.isArray(items)) for (const value of items.slice(0, 8)) {
        const text = current ? progressLine(value) : ''
        if (progressPolicy[`entry|${current}|${Boolean(text)}`] === true) issues.push({label, text})
      }
    }
  }
  if (taskOutcome === 'needs_input' && !issues.some(item => item.label === '下一步' || item.label === '所需条件')) {
    issues.push({label: '待确认', text: '请补充本轮所需的信息后继续。'})
  }
  return {taskOutcome, taskIssues: issues.length ? issues : undefined}
}

type ProgressFollowup = {id: string; description: string}

function progressFollowup(query: EventEnvelope, terminal?: EventEnvelope): ProgressFollowup | undefined {
  if (!terminal || terminal.visibility !== 'public' || terminal.eventSeq <= query.eventSeq
      || terminal.threadId !== query.threadId || terminal.runId !== query.runId
      || !terminal.attemptId || terminal.attemptId !== query.payload.source_attempt_id
      || typeof query.payload.work_id !== 'string' || !query.payload.work_id
      || terminal.payload.work_id !== query.payload.work_id) return
  const outcome = terminal.payload.delivery_status === 'limited' ? 'limited'
    : taskDelivery(terminal.payload.work, terminal.attemptId).taskOutcome
  const description = terminal.eventType === 'attempt_failed' ? '原任务随后执行失败。'
    : terminal.eventType === 'attempt_cancelled' ? '原任务随后已停止。'
    : terminal.eventType === 'attempt_interrupted' ? '原任务随后中断。'
    : outcome === 'limited' ? '原任务已有进展记录，可接着处理。'
    : outcome === 'needs_input' ? '原任务还有待确认的内容。' : '原任务随后已有答复。'
  return {id: `assistant-${terminal.attemptId}`, description}
}

export function projectAssistantMessages(events: readonly EventEnvelope[], instructionModels: readonly { contextId: string; modelId: string }[] = [], previews:readonly ThinkingPreview[]=[], details:readonly EventEnvelope[] = []): ThreadMessageLike[] {
  const models = new Map(instructionModels.map(model => [model.contextId, model.modelId]))
  // The selected Attempt's records supply detail panels. The paged history
  // supplies message identities, text and order in the conversation.
  const processEvents = details.length
    ? [...new Map([...details,...events].map(event=>[event.eventSeq,event])).values()].sort((a,b)=>a.eventSeq-b.eventSeq)
    : events
  const recoveredSummaries = new Map(events.flatMap(event =>
    event.visibility === 'public' && event.eventType === 'answer_summary_recovered'
      && event.attemptId && typeof event.payload.answer_core_summary === 'string'
      ? [[event.attemptId, readerMessage(event.payload.answer_core_summary.trim())] as const] : []))
  const runtimeModes = new Map<string, RuntimeMode>()
  const eventsByAttempt = new Map<string | undefined, EventEnvelope[]>()
  const toolCounts = new Map<string | undefined, number>()
  const nativeAttempts = new Set(processEvents.filter(event => ['native_conversation','pi','direct_pi'].includes(String(event.payload.source))).map(event => event.attemptId || event.turnId))
  for (const event of processEvents) {
    const history = eventsByAttempt.get(event.attemptId)
    if (history) history.push(event)
    else eventsByAttempt.set(event.attemptId, [event])
    if (event.eventType.startsWith('tool_')) toolCounts.set(event.attemptId, (toolCounts.get(event.attemptId) ?? 0) + 1)
    const attempt = event.attemptId || event.turnId
    if (event.eventType === 'command_accepted' && attempt) {
      runtimeModes.set(attempt, event.payload.runtime_mode === 'pi_reference' ? 'pi_reference' : 'capstone')
    }
    for (const key of ['model_context', 'previous_context', 'restored_context']) {
      const context = event.payload[key]
      if (context && typeof context === 'object' && !Array.isArray(context)) {
        const document = context as Record<string, unknown>
        if (typeof document.id === 'string' && typeof document.model_id === 'string') models.set(document.id, document.model_id)
      }
    }
  }
  const messages: ThreadMessageLike[] = []
  // Only a terminal in the displayed history can be a navigation target.
  const terminals = new Map(events.flatMap(event =>
    event.attemptId && event.visibility === 'public' &&
    ['attempt_completed','attempt_delivery_recovered','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType)
      ? [[event.attemptId,event] as const] : []))
  const assistantByAttempt = new Map<string, ThreadMessageLike & { content: string }>()
  const instructionByAttempt = new Map<string, { text: string; mode: SendMode; messageId: string }>()
  const instructionByTurn = new Map<string, { text: string; mode: SendMode; messageId: string }>()
  const startedAtByAttempt = new Map<string, string>()
  const contextByAttempt = new Map<string, { modelContextId?: string; selectionRevision?: string }>()
  const ensureAssistant = (key: string, startedAt?: string) => {
    if (startedAt) startedAtByAttempt.set(key, startedAt)
    const existing = assistantByAttempt.get(key)
    if (existing) {
      if (startedAt) {
        const metadata = existing.metadata as { custom?: Record<string, unknown> } | undefined
        ;(existing as unknown as { metadata?: unknown }).metadata = { custom: { ...(metadata?.custom || {}), startedAt } }
      }
      return existing
    }
    const message = { id: `assistant-${key}`, role: 'assistant' as const, content: '', status: { type: 'running' as const }, metadata: { custom: { attemptId: key, source: 'capstone-harness', ...(startedAt ? { startedAt } : {}) } } }
    assistantByAttempt.set(key, message)
    messages.push(message)
    return message
  }
  for (const event of events) {
    if (event.eventType === 'work_progress_reported') {
      const {schema, text, answer, through} = event.payload
      if (event.visibility !== 'public' || event.attemptId || event.turnId || schema !== 'work-progress/1'
          || through !== event.eventSeq - 1 || typeof text !== 'string' || typeof answer !== 'string'
          || !text.trim() || !answer.trim() || readerMessage(answer) !== answer) continue
      messages.push({ id: `user-${event.eventId}`, role: 'user', content: text,
        metadata: {custom: {eventId: event.eventId, sentAt: event.occurredAt}} })
      const source = event.payload.source_attempt_id
      const followup = typeof source === 'string' ? progressFollowup(event, terminals.get(source)) : undefined
      messages.push({ id: `progress-${event.eventId}`, role: 'assistant', content: answer,
        status: {type:'complete', reason:'stop'},
        metadata: {custom: {eventId: event.eventId, instruction: text, progressAt: event.occurredAt,
          ...(followup ? {progressFollowup: followup} : {})}} })
      continue
    }
    const eventKey = event.attemptId || event.turnId
    if (eventKey && (event.modelContextId || event.selectionRevision)) {
      const previous = contextByAttempt.get(eventKey)
      contextByAttempt.set(eventKey, {
        modelContextId: event.modelContextId || previous?.modelContextId,
        selectionRevision: event.selectionRevision || previous?.selectionRevision,
      })
    }
    if(event.eventType==='mission_review_requested'&&event.visibility==='public'&&event.attemptId&&typeof event.payload.mission_id==='string'&&typeof event.payload.review_id==='string'){
      const message=ensureAssistant(event.attemptId,event.occurredAt)
      ;(message as unknown as {metadata:unknown}).metadata={custom:{...message.metadata?.custom,instruction:'根据任务结果调整计划',missionReview:{missionId:event.payload.mission_id,reviewId:event.payload.review_id,eventId:event.eventId,boundary:event.payload.boundary,sourceOrigin:event.payload.source_origin}}}
      continue
    }
    if (event.eventType === 'command_accepted' && (event.payload.kind === 'send_auto' || event.payload.kind === 'send_ordinary' || event.payload.kind === 'send_professional')) {
      const text = payloadText(event, true)
      if (text) {
        const key = event.attemptId || event.turnId
        const instruction = { text, mode: commandMode(event), messageId: `user-${event.eventId}` }
        if (key) instructionByAttempt.set(key, instruction)
        if (event.turnId) instructionByTurn.set(event.turnId, instruction)
        messages.push({ id: `user-${event.eventId}`, role: 'user', content: text, metadata: { custom: { mode: commandMode(event), eventId: event.eventId, attemptId: key, attachmentRefs:stringRefs(event.payload.attachment_refs), modelId: event.modelContextId ? models.get(event.modelContextId) : undefined, sentAt: event.occurredAt, receipt: `${commandMode(event)} · accepted` } } })
      }
      const key=event.attemptId||event.turnId
      if(key)ensureAssistant(key)
      continue
    }
    if (event.eventType === 'attempt_started') {
      const key = event.attemptId || event.turnId
      if (key) ensureAssistant(key, event.occurredAt)
      continue
    }
    if (event.attemptId && event.threadId === events[0]?.threadId && readerUpdate(event)) {
      ensureAssistant(event.attemptId)
      continue
    }
    if(event.eventType==='native_artifact_published'&&projectNativeArtifacts([event]).length){
      ensureAssistant(event.attemptId!)
      continue
    }
    if (event.eventType === 'assistant_text_delta') {
      if (event.visibility !== 'public') continue
      const key = event.attemptId || event.turnId || `event-${event.eventId}`
      ensureAssistant(key).content += payloadText(event)
      continue
    }
    if(event.visibility==='public'&&event.eventType==='assistant_thinking_delta'&&event.attemptId&&typeof event.payload.text==='string') {
      ensureAssistant(event.attemptId)
      continue
    }
    const recoveredDelivery = event.visibility === 'public' && event.eventType === 'attempt_delivery_recovered'
    if (recoveredDelivery || event.eventType === 'attempt_completed' || event.eventType === 'attempt_failed' || event.eventType === 'attempt_cancelled' || event.eventType === 'attempt_interrupted') {
      const key = event.attemptId || event.turnId
      let message = key ? assistantByAttempt.get(key) : undefined
      const completed = recoveredDelivery || event.eventType === 'attempt_completed'
      const delivered = completed ||
        (event.eventType === 'attempt_failed' && typeof event.payload.outcome === 'object' && event.payload.outcome !== null)
      // Legacy streams may seal public deltas without repeating a body. An
      // explicit invalid field must never revive an earlier draft or brief.
      const body = completed && !('answer' in event.payload) ? message?.content : event.payload.answer
      const answer = delivered && typeof body === 'string'
        ? readerMessage(body) || missingReaderMessage
        : completed ? missingReaderMessage : ''
      const unconfirmed = completed && (answer === missingReaderMessage ||
        event.payload.limitation_code === 'reader_answer_unconfirmed')
      const terminalAnswer = delivered ? answer : terminalContent(event)
      const capacityNotice=event.eventType==='attempt_failed'?capacityFailureNotice(event.payload):undefined
      if (!message && key) message = ensureAssistant(key, key ? startedAtByAttempt.get(key) : undefined)
      if (message && !completed && typeof message.content === 'string') message.content = readerMessage(message.content, true)
      const partialText = !completed ? message?.content : undefined
      if (message && terminalAnswer && (delivered || !message.content)) {
        message.content = terminalAnswer
      } else if (message && !completed) {
        message.content += `\n\n${terminalAnswer}`
      }
      if (message) {
        const instruction = (key ? instructionByAttempt.get(key) : undefined) || (event.turnId ? instructionByTurn.get(event.turnId) : undefined)
        const status = completed
          ? { type: 'complete' as const, reason: 'stop' as const }
          : { type: 'incomplete' as const, reason: event.eventType === 'attempt_cancelled' ? 'cancelled' as const : event.eventType === 'attempt_failed' ? 'error' as const : 'other' as const }
        ;(message as unknown as { status?: ThreadMessageLike['status'] }).status = status
        const custom = ((message.metadata as { custom?: Record<string, unknown> } | undefined)?.custom || {})
        const relatedTools = toolCounts.get(key) ?? 0
        const task = event.visibility === 'public' ? taskDelivery(event.payload.work, event.attemptId) : {}
        if (unconfirmed || (completed && event.payload.delivery_status === 'limited')) {
          task.taskOutcome = 'limited'
          if (unconfirmed && task.taskIssues) {
            const retained = task.taskIssues.filter(item => item.label !== '已完成')
            task.taskIssues = retained.length ? retained : undefined
          }
        }
        ;(message as unknown as { metadata?: unknown }).metadata = {
          custom: {
            ...custom,
            ...task,
            resultRefs: stringRefs(event.payload.result_refs),
            evidenceRefs: stringRefs(event.payload.evidence_refs),
            admission: event.payload.admission,
            coreReply: event.visibility === 'public' && completed && answer && !unconfirmed
              ? (typeof event.payload.answer_core_summary === 'string' ? readerMessage(event.payload.answer_core_summary.trim()) : '')
                || (key ? recoveredSummaries.get(key) : undefined) : undefined,
            answerView: event.visibility === 'public' && completed && answer && !unconfirmed
              ? parseAnswerView(event.payload.answer_view)
              : undefined,
            toolCount: relatedTools,
            modelContextId: event.modelContextId || (key ? contextByAttempt.get(key)?.modelContextId : undefined),
            selectionRevision: event.selectionRevision || (key ? contextByAttempt.get(key)?.selectionRevision : undefined),
            instruction: instruction?.text??custom.instruction,
            instructionMessageId: instruction?.messageId,
            terminalPhase: completed ? 'completed' : event.eventType.replace(/^attempt_/, ''),
            recoveredDelivery,
            completionSequence: event.eventSeq,
            ...(recoveredDelivery ? { terminalNotice: undefined, partialText: undefined }
              : capacityNotice ? { terminalNotice: capacityNotice, partialText: delivered ? answer : partialText }
              : !delivered ? { terminalNotice: terminalAnswer, partialText } : {}),
            errorCode: typeof event.payload.error_code === 'string' ? event.payload.error_code : undefined,
            startedAt: custom.startedAt || (key ? startedAtByAttempt.get(key) : undefined),
            finishedAt: event.occurredAt,
            durationMs: durationBetween(typeof custom.startedAt === 'string' ? custom.startedAt : key ? startedAtByAttempt.get(key) : undefined, event.occurredAt),
          },
        }
      }
    }
  }
  for (const event of events) {
    if (!['attempt_failed', 'attempt_cancelled', 'attempt_interrupted'].includes(event.eventType)) continue
    const key = event.attemptId || event.turnId
    if (!key || assistantByAttempt.has(key)) continue
    const label = event.eventType === 'attempt_failed' ? '失败' : event.eventType === 'attempt_cancelled' ? '已取消' : '已中断'
    const message = {
      id: `assistant-${key}`,
      role: 'assistant' as const,
      content: event.eventType === 'attempt_interrupted' && typeof event.payload.answer === 'string'
        && typeof event.payload.error_code === 'string' ? terminalContent(event)
        : `本次 Attempt ${label}。可以查看执行过程，并在确认模型上下文后重新运行。`,
      status: { type: 'incomplete' as const, reason: event.eventType === 'attempt_failed' ? 'error' as const : event.eventType === 'attempt_cancelled' ? 'cancelled' as const : 'other' as const },
      metadata: { custom: { attemptId: key, source: 'capstone-harness', toolCount: toolCounts.get(key) ?? 0, instruction: instructionByAttempt.get(key)?.text, modelContextId: event.modelContextId || contextByAttempt.get(key)?.modelContextId, selectionRevision: event.selectionRevision || contextByAttempt.get(key)?.selectionRevision, terminalPhase: event.eventType.replace(/^attempt_/, ''), startedAt: startedAtByAttempt.get(key), finishedAt: event.occurredAt, durationMs: durationBetween(startedAtByAttempt.get(key), event.occurredAt) } },
    }
    messages.push(message)
    assistantByAttempt.set(key, message)
  }
  return messages.map((message) => {
    if (message.role !== 'assistant' || message.id?.startsWith('progress-')) return message
    const custom = ((message.metadata as { custom?: Record<string, unknown> } | undefined)?.custom || {})
    const attemptId = typeof custom.attemptId === 'string' ? custom.attemptId : undefined
    const attemptEvents = eventsByAttempt.get(attemptId) ?? []
    const updates = attemptId ? readerUpdates(attemptEvents, events[0]?.threadId, attemptId) : []
    const runtimeMode = attemptId ? runtimeModes.get(attemptId) || 'capstone' : 'capstone'
    const activities = attemptId ? projectAssistantActivity(attemptEvents) : []
    const acceptedContext = attemptEvents.find(event => event.eventType === 'turn_plan_created')?.payload.accepted_context
    const failureResults = attemptEvents.filter((event) => (event.eventType === 'tool_completed' && event.payload.ok === false) ||
       (event.eventType === 'validation_observation' && event.payload.status === 'failed'))
      .map((event) => {
        const failure = event.payload.failure && typeof event.payload.failure === 'object'
          ? event.payload.failure as Record<string, unknown> : event.payload
        return { id: event.eventId, kind: event.eventType === 'tool_completed' ? 'execution' : 'validation',
        tool: typeof event.payload.tool_name === 'string' ? event.payload.tool_name : '',
        message: typeof failure.message === 'string' ? failure.message : '',
        code: typeof failure.code === 'string' ? failure.code : '',
        phase: typeof failure.phase === 'string' ? failure.phase : '',
        sequence: event.eventSeq }
      })
    const toolExecutions: ToolExecutionRecord[] = attemptEvents.filter(event => event.eventType === 'tool_completed' && typeof event.payload.ok === 'boolean' &&
      typeof event.payload.capability === 'string' && event.payload.request_parameters &&
      typeof event.payload.request_parameters === 'object' && !Array.isArray(event.payload.request_parameters))
      .map(event => ({ id: typeof event.payload.tool_call_id === 'string' ? event.payload.tool_call_id : event.eventId,
        tool: typeof event.payload.tool_name === 'string' ? event.payload.tool_name : '',
        capability: event.payload.capability as string, ok: event.payload.ok as boolean,
        parameters: event.payload.request_parameters as Record<string, unknown>,
        resultRefs: stringRefs(event.payload.result_refs), evidenceRefs: stringRefs(event.payload.evidence_refs), sequence: event.eventSeq }))
    const research = attemptEvents.filter(event => event.eventType === 'research_state_updated').at(-1)
    const retainedResearchGoal = typeof research?.payload.goal === 'string' ? research.payload.goal : undefined
    const parsedResearch = parseResearchSnapshot(research?.payload.research_snapshot)
    const researchSnapshot = parsedResearch && parsedResearch.research_id === research?.payload.research_id &&
      parsedResearch.revision === research.payload.research_revision && parsedResearch.goal === research.payload.goal ? parsedResearch : undefined
    const taskProgress = attemptId ? projectTaskProgress(attemptEvents, attemptId) : []
    const taskSteps = attemptId ? projectTaskSteps(attemptEvents, attemptId) : []
    const stepDiagnostics = attemptId ? projectTaskStepDiagnostics(attemptEvents, attemptId) : []
    const researchBranches = attemptId ? projectResearchBranches(attemptEvents, attemptId) : []
    const executionGraph = attemptId ? projectExecutionGraph(attemptEvents, attemptId) : undefined
    const researchGoal=executionGraph?.current.goal??taskProgress.find(item=>item.kind==='goal')?.text
    const modelRequests = attemptId ? projectProcessModelRequests(attemptEvents, attemptId) : []
    const compactions = attemptId ? projectProcessCompactions(attemptEvents, attemptId) : []
    const firstCheckpoint=executionGraph?.checkpoints[0]?.checkpoint.ref
    const organizationEvent=attemptId?attemptEvents.find(event=>{
      if(event.visibility!=='public')return false
      if(projectTaskSteps([event],attemptId).some(step=>!isExecutionLifecycleStep(step.id)))return true
      const progress=event.payload.research_graph as {checkpoint?:{ref?:unknown}}|undefined
      return Boolean(firstCheckpoint&&progress?.checkpoint?.ref===firstCheckpoint)
    }):undefined
    const executionEvent=attemptId?attemptEvents.find(event=>{
      if(event.visibility!=='public')return false
      if(event===organizationEvent)return true
      if(['tool_started','tool_completed','tool_failed','tool_cancelled'].includes(event.eventType)&&toolName(event)!=='agent_task_progress')return true
      const native=nativeToolActivity(event)
      return Boolean(native&&native.name!=='agent_task_progress')
    }):undefined
    const initialProjection=attemptId?projectInitialThinking(processEvents,attemptId,executionEvent?.eventSeq,organizationEvent?.eventSeq??Infinity):undefined
    const activeCalls=modelRequests.filter(call=>!call.settled&&!call.thinkingSettled)
    const call=activeCalls.length===1?activeCalls[0]:undefined
    const callBoundary=call?attemptEvents.find(event=>event.eventId===call.id):undefined
    const previewText=previews.filter(preview=>preview.attempt_id===attemptId&&preview.thread_id===events[0]?.threadId&&
      Object.entries(preview.payload??{}).every(([key,value])=>key==='runtime_mode'?value===runtimeMode:callBoundary?.payload[key]===value)&&
      !attemptEvents.some(event=>['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType)||
        (Array.isArray(event.payload.preview_batch_ids)&&event.payload.preview_batch_ids.includes(preview.batch_id)))).map(preview=>preview.text).join('')
    if(previewText){
      if(call)call.thinking=(call.thinking??'')+previewText
      else if(initialProjection&&!initialProjection.handedOff)initialProjection.text+=previewText
    }
    const initialThinking=nativeAttempts.has(attemptId)&&initialProjection?.handedOff&&modelRequests.some(call=>call.thinking)?undefined:initialProjection
    const withMetadata = { ...message, metadata: { custom: { ...custom, readerUpdates: updates, activities, modelRequests, compactions, initialThinking, nativeGraphFocus: nativeGraphFocus(executionGraph) ?? (nativeAttempts.has(attemptId) ? 'tools' : undefined), runtimeMode, acceptedContext, failureResults, researchGoal, retainedResearchGoal, researchSnapshot, toolExecutions, taskProgress, taskSteps, stepDiagnostics, researchBranches, executionGraph, stepStorageKey: `${events[0]?.threadId ?? ''}:${attemptId ?? ''}` } } }
    return typeof message.content === 'string'
      ? { ...withMetadata, content: [{ type: 'text' as const, text: readerMessage(message.content, !custom.terminalPhase) }] }
      : withMetadata
  })
}

function messageText(message: { content: unknown }): string {
  if (typeof message.content === 'string') return message.content
  if (!Array.isArray(message.content)) return ''
  return message.content.map((part) => {
    if (part && typeof part === 'object' && 'text' in part && typeof part.text === 'string') return part.text
    return ''
  }).join('')
}

export const MarkdownMessage = MarkdownContent

function answerSummaryMarkdown(summary: string) {
  if (summary.includes('\n') || summary.length < 100) return summary
  const sentences = summary.split(/(?<=[。！？；])\s*(?=[^。！？；])/u)
  return sentences.join('\n\n')
}


async function copyToClipboard(value: string): Promise<boolean> {
  if (!value) return false
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value)
    return true
  }
  const textarea = document.createElement('textarea')
  textarea.value = value
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  const copied = document.execCommand('copy')
  textarea.remove()
  return copied
}

function IconAction({ label, description, evidenceState, onClick, disabled = false, expanded, pressed, children }: { label: string; description?: string; evidenceState?: AnswerEvidenceState; onClick?: () => void; disabled?: boolean; expanded?: boolean; pressed?: boolean; children: ReactNode }) {
  return <button type="button" className="capstone-chat-action" aria-label={label} title={description || (disabled ? `${label}（当前不可用）` : label)} data-evidence-state={evidenceState} disabled={disabled} onClick={onClick} {...(expanded === undefined ? {} : { 'aria-expanded': expanded })} {...(pressed === undefined ? {} : { 'aria-pressed': pressed })}>{children}</button>
}

function ChatActions({ evidenceOpen = false, onShowEvidence, onShowNetwork, role, text, evidenceRefs, evidenceState = 'not_applicable', contextId, selectionRevision, toolCount, processAvailable, resultAvailable, resultOpen, onShowResult, onRegenerate, onShowActivity, activityOpen, showActivity, attemptId = '', resultRefs = [], projections = [], failures = [], executions = [], researchSnapshot, onSelectResult, answerLabel = '本次回答', onCloseEvidence, productAction }: { productAction?:ReactNode; answerLabel?: string; onCloseEvidence?: () => void; evidenceOpen?: boolean; onShowEvidence?: () => void; networkSelected?: boolean; onShowNetwork?: () => void; role: string; text: string; evidenceRefs: string[]; evidenceState?: AnswerEvidenceState; contextId?: string; selectionRevision?: string; toolCount: number; processAvailable?: boolean; resultAvailable?: boolean; resultOpen?: boolean; onShowResult?: () => void; onRegenerate?: () => Promise<void>; onShowActivity?: () => void; activityOpen?: boolean; showActivity?: boolean; attemptId?: string; resultRefs?: string[]; projections?: readonly ResultProjection[]; failures?: readonly FailureEvidence[]; executions?: readonly ToolExecutionRecord[]; researchSnapshot?: ResearchSnapshot; onSelectResult?: (resultId: string) => void }) {
  const [copied, setCopied] = useState(false)
  const readRecords = useContext(AttemptRecordsContext)
  const evidenceAvailable = evidenceState === 'available' && evidenceRefs.length > 0
  const copy = async () => {
    if (await copyToClipboard(text)) {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1400)
    }
  }
  if (role === 'user') {
    return <div className="capstone-chat-actions" aria-label="消息操作"><IconAction label={copied ? '已复制' : '复制指令'} onClick={() => void copy()}>{copied ? <Check /> : <Copy />}</IconAction>{productAction}</div>
  }
  return <>
  <div className="capstone-chat-actions" aria-label="回答操作">
    <IconAction label={copied ? '已复制' : '复制回答'} onClick={() => void copy()}>{copied ? <Check /> : <Copy />}</IconAction>{productAction}
    {onShowNetwork && <IconAction label="查看此指令电网图" onClick={onShowNetwork}><Network /></IconAction>}
    {resultAvailable && onShowResult && <IconAction label="查看计算结果" expanded={resultOpen} onClick={onShowResult}><Activity /></IconAction>}
    {evidenceAvailable && onShowEvidence && <IconAction label="查看推演证据" description={researchSnapshot && evidenceState !== 'available' ? '查看已保存的研究判断与工作记录' : failures.length > 0 && evidenceState !== 'available' ? '查看已保存的执行或核验失败记录' : evidenceStateCopy[evidenceState]} evidenceState={evidenceState} expanded={evidenceOpen} onClick={onShowEvidence}><FileCheck2 /></IconAction>}
    {showActivity !== false && (toolCount > 0 || processAvailable || Boolean(readRecords && attemptId)) && onShowActivity && <IconAction label="查看执行过程" expanded={activityOpen} onClick={onShowActivity}><ListTree /></IconAction>}
    {onRegenerate && <IconAction label="重试本次指令" onClick={() => void onRegenerate()}><RotateCcw /></IconAction>}
  </div>
  {evidenceAvailable && evidenceOpen && <AnswerDetailSheet title="推演依据" answerLabel={answerLabel} onClose={() => onCloseEvidence?.()}>
    {readRecords && attemptId && <AttemptRecordPanel key={attemptId} attemptId={attemptId} read={readRecords} />}
    <ResearchEvidence snapshot={researchSnapshot} />
    <InferenceEvidencePanel attemptId={attemptId} admitted={evidenceState === 'available'} resultRefs={resultRefs}
      evidenceRefs={evidenceRefs} projections={projections} failures={failures} executions={executions} onSelectResult={onSelectResult} />
    {contextId && <details className="capstone-evidence-trace"><summary>任务身份</summary>
      <p>模型上下文 {contextId}{selectionRevision ? ` · selection ${selectionRevision}` : ''}</p></details>}
  </AnswerDetailSheet>}
  </>
}

function RunDuration({ startedAt, durationMs, running }: { startedAt?: string; durationMs?: number; running: boolean }) {
  const [now, setNow] = useState(() => serverNow())
  useEffect(() => {
    if (!running) return undefined
    const timer = window.setInterval(() => setNow(serverNow()), 1000)
    return () => window.clearInterval(timer)
  }, [running])
  const liveDuration = startedAt ? durationBetween(startedAt, new Date(now).toISOString()) : undefined
  const elapsed = running ? liveDuration : durationMs
  if (elapsed === undefined) return null
  return <span className={`capstone-chat-duration${running ? ' is-running' : ''}`} aria-live="polite">{running ? '运行中' : '运行'} {formatDuration(elapsed)}</span>
}

function ToolDiagnostic({ diagnostic }: { diagnostic: string }) {
  const [hovered, setHovered] = useState(false)
  const [pinned, setPinned] = useState(false)
  const open = hovered || pinned
  const trigger = useRef<HTMLButtonElement>(null)
  const tooltip = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState({ left: 12, top: 12 })
  useLayoutEffect(() => {
    if (!open || !trigger.current || !tooltip.current) return
    const anchor = trigger.current.getBoundingClientRect()
    const box = tooltip.current.getBoundingClientRect()
    const left = Math.max(12, Math.min(anchor.left, window.innerWidth - box.width - 12))
    const below = anchor.bottom + 6
    const top = below + box.height <= window.innerHeight - 12 ? below
      : Math.max(12, anchor.top - box.height - 6)
    setPosition({ left, top })
  }, [open, diagnostic])
  useEffect(() => {
    if (!open) return
    const close = (event: Event) => {
      if (event.target instanceof Node && tooltip.current?.contains(event.target)) return
      setHovered(false); setPinned(false)
    }
    window.addEventListener('scroll', close, true)
    window.addEventListener('resize', close)
    return () => { window.removeEventListener('scroll', close, true); window.removeEventListener('resize', close) }
  }, [open])
  return <span className="capstone-tool-diagnostic" onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}>
    <button ref={trigger} type="button" aria-label="查看原始诊断" aria-expanded={open}
      onFocus={() => setHovered(true)} onBlur={() => setHovered(false)}
      onClick={() => setPinned((current) => !current)}
      onKeyDown={(event) => { if (event.key === 'Escape') { setPinned(false); setHovered(false) } }}>原始诊断</button>
    {open && createPortal(<div ref={tooltip} role="tooltip" className="capstone-tool-diagnostic-popover"
      style={position}>{diagnostic}</div>, document.body)}
  </span>
}

function ActivityItems({ activities }: { activities: ChatActivity[] }) {
  return <div className="capstone-chat-activity-list">{activities.map((item) => {
    const [owner, ...detail] = item.source.split(' · ')
    const executionMs = receiptDuration(item.executionReceipt,'execution_started','execution_ended')
    const reason = toolFailureReason(item.failure)
    const diagnostic = [reason, item.failure?.code ? `诊断：${item.failure.code}` : '',
      item.failure?.message ? `原文：${item.failure.message}` : ''].filter(Boolean).join('\n')
    return <div key={item.id} className={`capstone-chat-activity-item is-${item.status}${item.toolName==='agent_skill'?' is-skill':''}`}>
      <span className="capstone-chat-activity-icon" aria-hidden="true" />
      <div className="capstone-tool-call-content">
        <div className="capstone-tool-call-heading">
          {item.toolName==='agent_skill'&&<span className="capstone-skill-badge">技能</span>}<strong>{item.taskStepNumber !== undefined && item.stepToolNumber !== undefined ? `${String(item.taskStepNumber).padStart(2, '0')}.${item.stepToolNumber} ` : ''}{item.label}</strong>
          <small>{item.status === 'running' ? '执行中' : item.status === 'failed' ? '失败' : item.status === 'cancelled' ? '已停止' : '完成'}</small>

        </div>
        <small><span className="capstone-chat-activity-source" data-owner={owner}>{owner.toUpperCase()}</span> {detail.join(' · ')} · {executionMs===undefined?'实际执行未知':`工具执行 ${formatDuration(executionMs)}`}{item.durationMs === undefined ? '' : ` · ${formatDuration(item.durationMs)}`}</small>
        {item.operation && <div className="capstone-tool-operation">{item.operation}</div>}
        {item.serviceBusCalls&&<details className="capstone-tool-output"><summary>服务总线调用 · {item.serviceBusCalls.attempt_count??'未知'}</summary><ServiceBusCallDetails calls={item.serviceBusCalls}/></details>}
        {item.outputExcerpt && <details className="capstone-tool-output"><summary>查看返回摘要</summary><p>{item.outputExcerpt}</p><small>此处为有限长度摘要，可能截断。</small></details>}
        {owner==='pi'&&!item.operation&&!item.outputExcerpt&&<small>此调用回执未提供操作与返回摘要。</small>}
        {item.status === 'failed' && <div className="capstone-tool-failure-line">
          <span className="capstone-tool-failure-reason" title={diagnostic}>{reason ? reason.length > 180 ? reason.slice(0, 180) + '…' : reason : toolFailureCopy(item.failure?.code)}</span>
          {item.failure?.message && <ToolDiagnostic diagnostic={diagnostic} />}
        </div>}
      </div>
    </div>
  })}</div>
}

function TaskProgressItems({ items }: { items: readonly TaskProgress[] }) {
  const labels = { goal: '目标', observation: '观察', adjustment: '调整', limitation: '限制' }
  return <div className="capstone-task-progress" aria-label="任务进展">{items.map(item => <section key={item.id} data-sequence={item.sequence}>
    <p>{item.kind && item.kind !== 'observation' && <small>{labels[item.kind]}： </small>}{item.text}</p>
    {item.refs.length > 0 && <details><summary>关联引用 · {item.refs.length} 条</summary><small>记录中的引用不等于结论核验通过。</small>{item.refs.map(ref => <code key={ref}>{ref}</code>)}</details>}
  </section>)}</div>
}

function AttemptActivity({ readerActive = false, onOpenDetails, modelContextAction, activities, modelRequests = [], compactions = [], initialThinking, nativeGraphFocus: selectedGraphFocus, executionGraph, diagnostics: legacyDiagnostics = [], branches: legacyBranches = [], progress: legacyProgress = [], steps: legacySteps = [], stepStorageKey = '', goal, running, phase, open, onOpenChange, startedAt, durationMs, detailsRef, auxiliary, hasAuxiliary = false }: { readerActive?: boolean; onOpenDetails?: () => void; modelContextAction?:(dispatchId:string,close:()=>void)=>ReactNode; activities: ChatActivity[]; modelRequests?: ProcessModelCall[]; compactions?: ProcessCompaction[]; initialThinking?: InitialThinking; nativeGraphFocus?: 'tools' | 'tasks'; executionGraph?: ExecutionGraph; diagnostics?: readonly TaskStepDiagnostic[]; branches?: readonly ResearchBranch[]; progress?: readonly TaskProgress[]; steps?: readonly TaskStep[]; stepStorageKey?: string; goal?: string; running: boolean; phase?: string; open: boolean; onOpenChange: (open: boolean) => void; startedAt?: string; durationMs?: number; detailsRef: React.RefObject<HTMLDetailsElement | null>; auxiliary?: ReactNode; hasAuxiliary?: boolean }) {
  const steps = executionGraph ? [] : legacySteps.filter(step=>!isExecutionLifecycleStep(step.id))
  const lifecycleSteps = executionGraph ? [] : legacySteps.filter(step=>isExecutionLifecycleStep(step.id))
  const branches = executionGraph ? [] : legacyBranches
  const progress = executionGraph ? [] : legacyProgress
  const diagnostics = executionGraph ? [] : legacyDiagnostics
  const [reading, setReading] = useState(false)
  const wasRunning=useRef(running)
  useEffect(()=>{if(wasRunning.current&&!running)setReading(false);wasRunning.current=running},[running])
  const [inlineToolsOpen,setInlineToolsOpen]=useState(false),[readerToolsOpen,setReaderToolsOpen]=useState(true)
  const [disclosureStates,setDisclosureStates]=useState([{canExpand:false,canCollapse:false},{canExpand:false,canCollapse:false}])
  const embeddedScroll = useRef(0)
  const restoreEmbeddedScroll = useRef(false)
  const readerContent = useRef<HTMLDivElement>(null)
  const openReader = () => { onOpenDetails?.(); embeddedScroll.current = processViewport.current?.scrollTop ?? 0; setReaderToolsOpen(true);setReading(true) }
  const closeReader = () => { restoreEmbeddedScroll.current = true; setReading(false) }
  const foldTools=(expanded:boolean,value:boolean)=>{
    const root=expanded?readerContent.current:processViewport.current
    root?.querySelectorAll<HTMLDetailsElement>('details.capstone-call-tool').forEach(node=>{node.open=value})
    root?.querySelectorAll<HTMLButtonElement>('.capstone-thinking-trigger').forEach(button=>{
      if(button.getAttribute('aria-expanded')!==String(value))button.click()
    })
    if(expanded)setReaderToolsOpen(value);else setInlineToolsOpen(value)
  }
  const toolControls=(expanded:boolean)=><span className="capstone-process-controls" role="group" aria-label="思考与工具详情显示"><button type="button" aria-label="展开工具详情" disabled={!disclosureStates[+expanded].canExpand} title="展开全部 Thinking 与工具详情" onClick={event=>{event.preventDefault();event.stopPropagation();foldTools(expanded,true)}}><ChevronsUpDown aria-hidden="true"/></button><button type="button" aria-label="折叠工具详情" disabled={!disclosureStates[+expanded].canCollapse} title="折叠全部 Thinking 与工具详情" onClick={event=>{event.preventDefault();event.stopPropagation();foldTools(expanded,false)}}><ChevronsDownUp aria-hidden="true"/></button></span>
  const toolActivities = executionGraph || selectedGraphFocus === 'tools' ? activities : activities.filter(item => !item.source.includes('agent_task_progress') || item.status === 'failed')
  const taskGoal = executionGraph?.current.goal ?? progress.find(item => item.kind === 'goal')?.text ?? goal
  const graphToolIds = new Set(executionGraph?.executions.flatMap(execution => execution.tools.map(tool => tool.id)))
  const callId = (activity: ChatActivity): string => {
    if (!activity.id.startsWith('native:')) return activity.id
    try { const parts: unknown = JSON.parse(activity.id.slice('native:'.length)); return Array.isArray(parts) && typeof parts[3] === 'string' ? parts[3] : activity.id } catch { return activity.id }
  }
  const graphUnassignedTools = toolActivities.filter(activity => !graphToolIds.has(callId(activity)))
  const toolCount = executionGraph ? graphToolIds.size + graphUnassignedTools.length : toolActivities.length
  const busSummary=serviceBusSummary([...toolActivities.map(item=>({id:callId(item),serviceBusCalls:item.serviceBusCalls})),...(executionGraph?.executions.flatMap(execution=>execution.tools)??[])])
  const busStatistics=(busSummary.count!==undefined||busSummary.unknown>0)&&<span title="只统计本轮已返回工具调用的服务总线尝试次数。历史复用不重复计数，后台任务累计值不计入。"> · 服务总线 {busSummary.count===undefined?'—':`${busSummary.unknown?'≥ ':''}${busSummary.count} 次`}{busSummary.unknown?`（${busSummary.unknown} 次工具未提供统计）`:''}</span>
  const focus = selectedGraphFocus === 'tools' && !executionGraph ? (toolCount > 0 ? 'tools' : 'thinking') : executionGraph && selectedGraphFocus ? selectedGraphFocus : executionGraph || steps.length > 0 || branches.length > 0 ? 'tasks' : toolCount > 0 ? 'tools' : 'thinking'
  const followLightweight=running&&!readerActive&&!['completed','failed','cancelled','interrupted'].includes(phase??'')&&(selectedGraphFocus==='tools'||focus==='thinking')
  const processOpen=open||followLightweight
  const processWasOpened=useRef(false)
  useLayoutEffect(()=>{if(processOpen)processWasOpened.current=true},[processOpen])
  const processViewport = useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>{
    const roots=[processViewport.current,readerContent.current]
    const measure=()=>{
      const next=roots.map(root=>{
        const states=[...(root?.querySelectorAll<HTMLDetailsElement>('details.capstone-call-tool')??[])].map(node=>node.open)
        states.push(...[...(root?.querySelectorAll<HTMLButtonElement>('.capstone-thinking-trigger')??[])].map(node=>node.getAttribute('aria-expanded')==='true'))
        return {canExpand:states.some(value=>!value),canCollapse:states.some(Boolean)}
      })
      setDisclosureStates(previous=>previous.every((state,index)=>state.canExpand===next[index].canExpand&&state.canCollapse===next[index].canCollapse)?previous:next)
    }
    measure()
    const observer=new MutationObserver(measure)
    roots.forEach(root=>{if(root)observer.observe(root,{subtree:true,childList:true,attributes:true,attributeFilter:['open','aria-expanded']})})
    return()=>observer.disconnect()
  })
  const followProcess = useRef(true)
  const tailLatched = useRef(false)
  useLayoutEffect(() => {
    const node = processViewport.current
    const viewport = node?.closest<HTMLElement>('.capstone-chat-viewport')
    if (!node || !viewport) return
    const isAtTail = () => viewport.clientHeight > 0 && viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 20
    const measure = () => {
      const bounds = viewport.getBoundingClientRect()
      const bottom = Math.min(bounds.bottom, window.innerHeight)
      const available = Math.max(0, bottom - node.getBoundingClientRect().top - 12)
      const maximum = Math.max(80, Math.min(bounds.height * .72, window.innerHeight * .65))
      if (!running) tailLatched.current = false
      else if (isAtTail()) tailLatched.current = true
      // At the live tail, content growth can move the outer viewport down.
      // Do not pin the process to the small space below its initial position.
      const atTail = isAtTail() || (running && tailLatched.current)
      const next = `${running && atTail ? maximum : Math.min(maximum, Math.max(80, available))}px`
      if (node.style.maxHeight !== next) node.style.maxHeight = next
    }
    const onViewportScroll = () => {
      tailLatched.current = isAtTail()
      measure()
    }
    measure()
    const frame = window.requestAnimationFrame(measure)
    const observer = typeof ResizeObserver === 'undefined' ? undefined : new ResizeObserver(measure)
    observer?.observe(viewport)
    observer?.observe(node)
    if (node.parentElement) observer?.observe(node.parentElement)
    viewport.addEventListener('scroll', onViewportScroll, { passive: true })
    window.addEventListener('resize', measure)
    return () => {
      window.cancelAnimationFrame(frame)
      observer?.disconnect()
      viewport.removeEventListener('scroll', onViewportScroll)
      window.removeEventListener('resize', measure)
    }
  }, [running, activities, progress, steps, open, processOpen, modelRequests, compactions, executionGraph])
  const observeProcessScroll = (event: React.UIEvent<HTMLDivElement>) => {
    const node = event.currentTarget
    followProcess.current = node.scrollHeight - node.clientHeight - node.scrollTop < 20
  }
  useLayoutEffect(() => {
    const node = processViewport.current
    if (!reading && node && restoreEmbeddedScroll.current) { node.scrollTop = embeddedScroll.current; restoreEmbeddedScroll.current = false; followProcess.current = false; return }
    if (!reading && running && node && followProcess.current) node.scrollTop = Math.max(0, node.scrollHeight - node.clientHeight)
  }, [running, activities, progress, steps, open, processOpen, modelRequests, compactions, executionGraph, reading])
  const [traceFocus, setTraceFocus] = useState<GraphTraceFocus>()
  const traceIssues = executionGraph ? graphTraceIssues(executionGraph, phase) : []
  const [foldCommand, setFoldCommand] = useState<StepFoldCommand>()
  const foldSteps = executionGraph ? executionGraph.current.nodes : steps
  const [stepOpenStates, setStepOpenStates] = useState<Record<string, boolean>>({})
  const reportFold = useCallback((id: string, value: boolean) => {
    const key = `${stepStorageKey}:${id}`
    setStepOpenStates(previous => previous[key] === value ? previous : { ...previous, [key]: value })
  }, [stepStorageKey])
  const isStepOpen = (id: string) => stepOpenStates[`${stepStorageKey}:${id}`] ?? readStepOpen(stepStorageKey, id)
  const foldAll = (value: boolean) => {
    const updates: Record<string, boolean> = {}
    for (const step of foldSteps) { saveStepOpen(stepStorageKey, step.id, value); updates[`${stepStorageKey}:${step.id}`] = value }
    setStepOpenStates(previous => ({ ...previous, ...updates }))
    setFoldCommand(previous => ({ open: value, revision: (previous?.revision ?? 0) + 1 }))
  }
  const [now, setNow] = useState(() => serverNow())
  useEffect(() => {
    if (!running) return undefined
    const timer = window.setInterval(() => setNow(serverNow()), 1000)
    return () => window.clearInterval(timer)
  }, [running])
  const liveDuration = startedAt ? durationBetween(startedAt, new Date(now).toISOString()) : undefined
  const elapsed = running ? liveDuration : durationMs
  const hasProcess = compactions.length > 0 || Boolean(initialThinking) || running || modelRequests.length > 0 || !!startedAt || !!executionGraph || activities.length > 0 || progress.length > 0 || steps.length > 0 || lifecycleSteps.length > 0 || diagnostics.length > 0 || branches.length > 0
  const queued = running && initialThinking?.phase === 'queued'
  const parentModels=modelRequests.filter(call=>!call.requestPoolOnly)
  const modelMs = parentModels.reduce((sum,call)=>sum+(call.finishedAt ? call.ms : running&&!call.settled ? modelCallMs(call,now) : 0),0)
  const incompleteModelTime = parentModels.some(call=>!call.finishedAt&&(!running||call.settled))
  const pooled=modelRequests.flatMap(call=>call.poolCalls??[]),poolSummary=summarizeLlmPoolCalls(pooled)
  const actualRequests=uniqueModelRequests(modelRequests.flatMap(call=>call.requestPool??[])),requestSummary=summarizeModelRequestPool(actualRequests,now)
  const modelSummary = actualRequests.length > 0 ? <span title="统计主链及分析请求的实际执行区间，不含排队和依赖等待。并发只依据模型请求区间，不含工具并行；运行包含等待取消释放的请求。"> · LLM {requestSummary.started} 次 · 累计 {formatDuration(requestSummary.executionMs)}{requestSummary.maxConcurrency>1?` · 峰值并发 ${requestSummary.maxConcurrency}`:''}{requestSummary.reserved>0?` · 运行 ${requestSummary.reserved}`:''}{requestSummary.queued>0?` · 排队 ${requestSummary.queued}`:''}</span> : modelRequests.length > 0 ? <>{parentModels.length>0&&<span title="累计父模型响应区间，包含请求等待与生成；不含子调用，不等于整轮总耗时。"> · LLM {parentModels.length} 次 · 累计 {incompleteModelTime?'≥ ':''}{formatDuration(modelMs)}</span>}{pooled.length>0&&<span title="只累计子调用实际报告的模型响应；不含排队和依赖等待，不计入父模型耗时。"> · {poolSummary.maxConcurrency>1?'并行分析 · ':''}子 LLM {poolSummary.responses??'—'} 次{poolSummary.maxConcurrency>1?` · 峰值并发 ${poolSummary.maxConcurrency}`:''} · 响应累计 {poolSummary.responseMs===undefined?'未完整记录':formatDuration(poolSummary.responseMs)}</span>}</> : null
  if (!hasProcess && !hasAuxiliary) return null
  const incompleteCalls = toolActivities.some(tool => tool.status !== 'completed') ||
    executionGraph?.executions.some(execution => execution.tools.some(tool => tool.status !== 'completed'))
  const terminalLabel = phase === 'awaiting_choice' ? '等待确认 ·' : phase === 'failed' ? '执行失败 ·' : phase === 'cancelled' ? '已取消 ·' : phase === 'interrupted' ? '已中断 ·' : incompleteCalls ? '已记录' : '已完成'
  const terminalClass = phase === 'failed' || phase === 'interrupted' ? ` is-${phase}` : phase === 'cancelled' ? ' is-cancelled' : ''
  const lastWork = !running && !open && ['failed', 'interrupted', 'cancelled'].includes(phase ?? '')
    ? progress.filter(item => item.kind !== 'goal').at(-1) : undefined
  const graphProcess = (expandedResearch = false) => executionGraph && <><ExecutionGraphProcess attemptStartedAt={startedAt} attemptDurationMs={durationMs} overallTools={toolActivities.map(activity=>({...activity,id:callId(activity),name:activity.source,
    failure:toolFailureReason(activity.failure)||activity.failure?.summary,status:activity.status==='cancelled'?'failed':activity.status,origin:'parent' as const}))} traceFocus={traceFocus} graph={executionGraph} storageKey={expandedResearch ? `${stepStorageKey}:reader` : stepStorageKey} attemptPhase={phase} expandedResearch={expandedResearch} showFoldControls={expandedResearch} foldCommand={expandedResearch ? undefined : foldCommand} onFoldChange={expandedResearch ? undefined : reportFold} now={running ? now : undefined} />
    {graphUnassignedTools.length > 0 && <details className="capstone-graph-control-tools"><summary>图控制与未归属工具 · {graphUnassignedTools.length} 次</summary>{graphUnassignedTools.map(activity => {
      const control = executionGraph.controlCalls.find(control => control.callId === callId(activity))
      return <div key={activity.id}>{control ? <p>图控制 · <code>{control.graphRef}</code> · 检查点 v{control.checkpoint.revision}</p> : <p>未记录确切图版本关联</p>}<ActivityItems activities={[activity]} /></div>
    })}</details>}</>
  const process = (expandedResearch = false) => {
    if (focus === 'thinking') return <>
      {(modelRequests.length > 0 || compactions.length > 0) && <ProcessCallTrace modelContextAction={id=>modelContextAction?.(id,()=>setReading(false))} compactions={compactions} models={modelRequests} tools={[]} now={running ? now : undefined} active={running} />}
      {running&&modelRequests.length===0&&compactions.length===0&&<p role="status">{queued?'任务已接收，等待执行。':'准备执行本轮指令…'}</p>}
    </>
    if (focus === 'tools' && executionGraph) return <>
      <section aria-label="工具调用过程">
        {executionGraph.executions.map(execution=><ProcessCallTrace key={execution.action.id} models={[]} tools={execution.tools} active={running&&!execution.nativeStatus} now={running?now:undefined} renderToolDetails={tool=>{
          const record=execution.tools.find(item=>item.id===tool.id)
          return record?.output&&<RecordedResult text={record.output} title={record.name}/>
        }}/>) }
        <ActivityItems activities={graphUnassignedTools.filter(activity=>!executionGraph.controlCalls.some(control=>control.callId===callId(activity)))} />
      </section>
      <details className="capstone-native-tool-calls"><summary>任务组织记录</summary>{graphProcess(expandedResearch)}</details>
    </>
    if (focus === 'tools') {
      if(!modelRequests.length&&!compactions.length)return <section aria-label="工具调用过程"><ActivityItems activities={toolActivities} /></section>
      const activitiesByCall=new Map<string,ChatActivity>()
      const tools=toolActivities.map(activity=>{
        const id=callId(activity)
        if(!activitiesByCall.has(id))activitiesByCall.set(id,activity)
        return {id,kind:activity.toolName==='agent_skill'?'skill' as const:undefined,name:activity.toolName==='agent_skill'?activity.label:activity.toolName==='agent_tools_execute'?activity.toolName:activity.toolName?(TOOL_LABELS[activity.toolName]||activity.toolName):activity.label,status:activity.status,startedAt:activity.startedAt,finishedAt:activity.finishedAt,durationMs:activity.durationMs,toolBatch:activity.toolBatch,dispatchReceipt:activity.dispatchReceipt,executionReceipt:activity.executionReceipt,serviceBusCalls:activity.serviceBusCalls,operation:activity.operation,warning:activity.warning,failure:toolFailureReason(activity.failure)||activity.failure?.summary}
      })
      return <section aria-label="工具调用过程"><ProcessCallTrace modelContextAction={id=>modelContextAction?.(id,()=>setReading(false))} compactions={compactions} compact expandedThinking={expandedResearch} expandedTools={expandedResearch?readerToolsOpen:inlineToolsOpen} models={modelRequests} tools={tools} now={running ? now : undefined} active={running} renderToolDetails={tool=>{
      const activity=activitiesByCall.get(tool.id)
      return <>{activity?.failure&&<p className="capstone-tool-failure-line">{toolFailureReason(activity.failure)||toolFailureCopy(activity.failure.code)}</p>}{activity?.outputExcerpt&&<p className="capstone-tool-operation">{activity.outputExcerpt}</p>}</>
      }}/></section>
    }
    if (executionGraph) return graphProcess(expandedResearch)
    const readerTools = (items: ChatActivity[]) => <>
      {items.filter(item => item.status === 'failed').map(item => <StepErrorDetails key={item.id} label={`${item.label}：调用失败`} reason={item.failure?.summary || item.failure?.message || '未记录具体原因，可展开工具明细查看。'} />)}
      <details className="capstone-native-tool-calls capstone-unassigned-tool"><summary>工具明细 · 未归属步骤</summary><ActivityItems activities={items} /></details>
    </>
    if(steps.length === 0)return <>
      <TaskProgressItems items={progress.filter(item=>item.stepId||item.kind==='goal')} />
      <p className="capstone-task-goal">当前记录未提供任务计划。</p>
      {expandedResearch ? readerTools(toolActivities) : <details className="capstone-native-tool-calls"><summary>工具调用明细 · {toolActivities.length}</summary><ActivityItems activities={toolActivities}/></details>}
    </>
    const entries = [
      ...steps.map(step => ({ id: `step:${step.id}`, at: step.startedAt, step, activity: undefined as ChatActivity | undefined })),
      ...toolActivities.filter(item => !item.taskStepId).map(activity => ({ id: `tool:${activity.id}`, at: activity.startedAt, step: undefined as TaskStep | undefined, activity })),
    ].sort((left, right) => (left.at ? Date.parse(left.at) : Infinity) - (right.at ? Date.parse(right.at) : Infinity))
    return <>{entries.map(entry => entry.step ?
      <TaskStepProcess key={entry.id} steps={[entry.step]} branches={branches} storageKey={expandedResearch ? `${stepStorageKey}:reader` : stepStorageKey} running={running} expandedResearch={expandedResearch}
        stepNumbers={Object.fromEntries(steps.map(step => [step.id, step.number]))}
        foldCommand={expandedResearch ? undefined : foldCommand} onFoldChange={expandedResearch ? undefined : reportFold}
        toolCount={stepId => toolActivities.filter(item => item.taskStepId === stepId).length}
        toolMs={stepId => toolExecutionMs(toolActivities.filter(item => item.taskStepId === stepId))}
        renderProgress={stepId => <><TaskProgressItems items={progress.filter(item => item.stepId === stepId && item.phase !== 'started' && !(item.kind === 'goal' && item.text === taskGoal))} />{toolActivities.filter(item => item.taskStepId === stepId && item.status === 'failed').map(item => <StepErrorDetails key={item.id} label={`${item.label}：调用失败`} reason={item.failure?.summary || item.failure?.message || '未记录具体原因，可展开工具明细查看。'} />)}</>}
        renderTools={stepId => <ActivityItems activities={toolActivities.filter(item => item.taskStepId === stepId)} />} /> :
      <div key={entry.id} title="未归属任务步骤">{expandedResearch ? readerTools(entry.activity ? [entry.activity] : []) : <ActivityItems activities={entry.activity ? [entry.activity] : []} />}</div>)}</>
  }
  return <>{reading && <AnswerDetailSheet title="执行过程" showAnswerLabel={false} headerActions={focus==='tools'&&toolCount>0?toolControls(true):undefined} answerLabel="当前指令" className="capstone-process-reader" onClose={closeReader} metadata={<span className="capstone-process-reader-status">{running ? '执行中' : phase === 'failed' ? '执行失败' : phase === 'cancelled' ? '已取消' : phase === 'interrupted' ? '已中断' : phase === 'completed' ? '已完成' : '执行状态未记录'}{toolCount>0?` · ${toolCount} 次工具调用`:''}{busStatistics}{modelSummary}{elapsed === undefined ? '' : ` · 总耗时 ${formatDuration(elapsed)}`}</span>}>
    <div ref={readerContent} className="capstone-chat-activity-frame">
      {steps.length > 1 && <nav className="capstone-process-directory" aria-label="任务步骤目录">{steps.map(step => <button type="button" key={step.id} title={step.title} onClick={() => {
        const node = [...(readerContent.current?.querySelectorAll<HTMLElement>('[data-step-id]') ?? [])].find(node => node.dataset.stepId === step.id)
        node?.scrollIntoView({ block: 'start', behavior: 'smooth' })
      }}>{String(step.number).padStart(2, '0')} {step.title}</button>)}</nav>}
      <TaskProgressItems items={progress.filter(item => !item.stepId && item.kind !== 'goal')} />
      {process(true)}
      {branches.some(branch => !steps.some(step => step.id === branch.parentStepId)) && <ResearchBranchItems expandedResearch branches={branches.filter(branch => !steps.some(step => step.id === branch.parentStepId))} storageKey={`${stepStorageKey}:reader`} />}
      {hasAuxiliary && <aside className="capstone-process-auxiliary">{auxiliary}</aside>}
    </div>
  </AnswerDetailSheet>}{!hasProcess ? <button type="button" className="capstone-process-auxiliary-entry" aria-label="放大阅读执行过程" title="查看任务资料与记录" onClick={openReader}><Maximize2 aria-hidden="true" />任务资料与记录</button> : <div className={`capstone-chat-activity-frame${running ? ' is-running' : ' is-settled'}`} aria-busy={running}>{branches.some(branch => !steps.some(step => step.id === branch.parentStepId)) && <div aria-label="父步骤未在当前记录中的子分支"><ResearchBranchItems branches={branches.filter(branch => !steps.some(step => step.id === branch.parentStepId))} storageKey={stepStorageKey} /></div>}<details ref={detailsRef} className={`capstone-chat-activity capstone-chat-activity-attached${terminalClass}`} open={processOpen} onToggle={event=>{if(followLightweight&&!event.currentTarget.open){event.currentTarget.open=true;return}if(event.currentTarget.open===processOpen)return;onOpenChange(event.currentTarget.open)}}>
    <summary onClick={event=>{const target=event.target;if(target instanceof Element&&target.closest('button,a'))return;event.preventDefault();if(!followLightweight)onOpenChange(!open)}}><Activity aria-hidden="true" /><span title={toolCount===0?'当前记录未提供可核对的工具调用数量，可查看执行过程。':undefined}>{queued ? '排队中' : running ? '正在执行' : terminalLabel} {focus === 'thinking' ? (queued?'等待开始':running&&parentModels.length===0?'准备执行':'思考状态') : <>{focus === 'tasks' && foldSteps.length > 0 ? `${foldSteps.length} 个任务步骤 · ` : ''}{toolCount>0?`${toolCount} 次工具调用`:'工具调用数未记录'}</>}{busStatistics}{modelSummary}{elapsed === undefined ? '' : ` · 总耗时 ${formatDuration(elapsed)}`}</span>{traceIssues.length > 0 && <button type="button" className="capstone-process-trace-warning" aria-label="定位工具记录缺失" onClick={event => { event.preventDefault(); event.stopPropagation(); openReader(); setTraceFocus(previous => ({ ...traceIssues[0], revision: (previous?.revision ?? 0) + 1 })) }}><AlertTriangle aria-hidden="true" />工具记录缺失 · {traceIssues.reduce((sum, issue) => sum + issue.missingToolIds.length, 0)}项</button>}{!open && <small>查看执行过程</small>}<span className="capstone-process-toolbar">{processOpen&&focus==='tools'&&toolCount>0&&toolControls(false)}{open && focus === 'tasks' && foldSteps.length > 0 && <span className="capstone-process-controls" role="group" aria-label="步骤显示"><button type="button" aria-label="展开步骤" title="展开全部步骤" disabled={foldSteps.every(step => isStepOpen(step.id))} onClick={event => { event.preventDefault(); event.stopPropagation(); foldAll(true) }}><ChevronsUpDown aria-hidden="true" /></button><button type="button" aria-label="折叠步骤" title="折叠全部步骤" disabled={foldSteps.every(step => !isStepOpen(step.id))} onClick={event => { event.preventDefault(); event.stopPropagation(); foldAll(false) }}><ChevronsDownUp aria-hidden="true" /></button></span>}<button type="button" className="capstone-process-enlarge" title="放大阅读执行过程" aria-label="放大阅读执行过程" onClick={event => { event.preventDefault(); event.stopPropagation(); openReader() }}><Maximize2 aria-hidden="true" /></button></span></summary>
    {(processOpen || (!running && processWasOpened.current)) && <div ref={processViewport} onScroll={observeProcessScroll} className="capstone-complete-process"><TaskProgressItems items={progress.filter(item => !item.stepId && item.kind !== 'goal')} />{process()}</div>}
  </details>{executionGraph&&<ResearchProgressSummary nodes={executionGraph.current.nodes} limitations={[...progress.filter(item=>item.kind==='limitation').map(item=>item.text),...executionGraph.executions.flatMap(item=>item.tools.flatMap(tool=>tool.returnLimitations?.notes??[]))]} running={running}/ >}{lastWork && <div className="capstone-chat-activity-preview" aria-label="中断前的工作记录"><p className="capstone-task-goal">中断前的工作记录（不代表任务已完成）</p><TaskProgressItems items={[lastWork]} /></div>}{running && !readerActive && !processOpen && !executionGraph && <div ref={processViewport} onScroll={observeProcessScroll} className="capstone-chat-activity-preview" aria-label="执行过程预览"><TaskProgressItems items={progress.filter(item => !item.stepId && item.kind !== 'goal')} />{process()}</div>}</div>}</>
}

function LegacyActivity({ activities, running }: { activities: ChatActivity[]; running: boolean }) {
  const [open, setOpen] = useState(false)
  const detailsRef = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    if (!running) setOpen(false)
  }, [running])
  return <AttemptActivity activities={activities} running={running} open={open} onOpenChange={setOpen} detailsRef={detailsRef} />
}

function resultCell(value: string | number | boolean | null): string {
  if (value === null) return '—'
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : value.toFixed(3)
  return String(value)
}

export function ResultProjectionCard({ projection, tableId, onFocusElement, rowSelection }: { rowSelection?:RowSelectionControls; projection: ResultProjection; tableId?: string; onFocusElement?: (projection: ResultProjection, elementId: string) => boolean | void }) {
  const statusLabel = projection.status === 'completed' ? '已完成' : projection.status === 'partial' ? '部分结果' : '暂不可用'
  return <section className={`capstone-result-card is-${projection.status}`} aria-label="结构化计算结果" data-result-id={projection.resultId} tabIndex={-1}>
    <div className="capstone-result-heading"><div><Activity aria-hidden="true" /><strong>计算结果</strong><span>{statusLabel}</span></div><small>{projection.source.capabilityId}</small></div>
    {projection.unavailableReason && <p className="capstone-result-reason">{projection.unavailableReason}</p>}
    {projection.summary.length > 0 && <div className="capstone-result-metrics">{projection.summary.map((metric) => <div key={metric.metricId}><span>{metric.label}</span><strong>{resultCell(metric.value)}{metric.unit ? ` ${metric.unit}` : ''}</strong></div>)}</div>}
    {projection.tables.filter(table => !tableId || table.tableId === tableId).map(table=><ResultRowTable key={table.tableId} table={table} projection={projection} selection={rowSelection} onFocusElement={onFocusElement}/>)}
  </section>
}

function answerViewHasHiddenDetail(view: AnswerView): boolean {
  if (view.table || view.items || view.findings.length > 0 || view.limits.length > 0 || view.basis.length > 0) return true
  const primaryCount = view.metrics.filter(metric => metric.primary === true).length
  return primaryCount > 0 ? view.metrics.length > primaryCount : view.metrics.length > 4
}

function FoldableAnswer({ id, attemptId, text, author, finishedAt, summary, answerView, toolbar }: { id: string; attemptId: string; text: string; author: string; finishedAt?: string; summary?: string; answerView?: AnswerView; toolbar?: ReactNode }) {
  const body = useRef<HTMLDivElement>(null)
  const { collapsed, toggle } = useContext(AnswerReadingContext)
  const viewFoldable = answerView !== undefined && answerViewHasHiddenDetail(answerView)
  // The zero-layout fallback is used by server/test rendering. Browsers use the
  // actual Markdown height, including tables, headings and wrapped short text.
  // Keep concise prose replies expanded directly without needless 3-line truncation.
  const hasMarkdownTable = /^\s*\|.+\|\s*\n\s*\|[\s:|-]+\|/m.test(text)
  const [foldable, setFoldable] = useState((hasMarkdownTable && text.split('\n').length > 3) || text.length > 360 || text.split('\n').filter(line => line.trim()).length > 6)
  const [previewHeight, setPreviewHeight] = useState(85.25)
  useLayoutEffect(() => {
    if (summary !== undefined || answerView !== undefined) return
    const node = body.current
    if (!node) return
    const measure = () => {
      if (node.scrollHeight === 0) return
      const lineHeight = Number.parseFloat(getComputedStyle(node).lineHeight) || 17.05
      const threshold = lineHeight * 7
      setPreviewHeight(lineHeight * 5)
      setFoldable(node.scrollHeight > threshold + 1)
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? undefined : new ResizeObserver(measure)
    observer?.observe(node)
    window.addEventListener('resize', measure)
    return () => { observer?.disconnect(); window.removeEventListener('resize', measure) }
  }, [text, summary, answerView])
  const canFold = answerView !== undefined ? viewFoldable : (summary !== undefined || foldable)
  const folded = canFold && collapsed.has(id)
  useLayoutEffect(() => {
    if (!hasAnswerArrival(attemptId) || !body.current || folded || document.visibilityState !== 'visible') return
    let secondFrame: number | undefined
    const frame = requestAnimationFrame(() => {
      secondFrame = requestAnimationFrame(() => {
        const node = body.current
        if (!node?.isConnected || document.visibilityState !== 'visible') return
        const bounds = node.getBoundingClientRect()
        if (bounds.bottom <= 0 || bounds.top >= window.innerHeight) return
        const start = consumeAnswerArrival(attemptId)
        if (start === undefined) return
        const name = 'capstone:terminal-sse-to-answer-frame'
        performance.clearMeasures(name)
        performance.measure(name, {start})
      })
    })
    return () => {
      cancelAnimationFrame(frame)
      if (secondFrame !== undefined) cancelAnimationFrame(secondFrame)
    }
  }, [attemptId, folded])
  return <div className={`capstone-answer${folded ? ' is-collapsed' : ''}`} data-answer-state={folded ? 'collapsed' : 'expanded'}>
    <div className="capstone-answer-header"><span className="capstone-chat-role">{author}</span>
      {finishedAt && <InstructionTime value={finishedAt} completion />}
      {canFold && <button type="button" className={`capstone-answer-toggle${folded ? ' is-collapsed' : ''}`} aria-label={folded ? '展开完整回答' : '折叠回答'} title={folded ? '展开完整回答' : '收起回答'} aria-expanded={!folded} aria-controls={`${id}-content`} onClick={(event) => toggle(id, event.currentTarget)}><span className="capstone-answer-toggle-label">{folded ? '展开完整回答' : '折叠完整回答'}</span>{folded ? <ChevronDown aria-hidden="true" /> : <ChevronUp aria-hidden="true" />}</button>}
    </div>
    {toolbar}
    <div className="capstone-answer-body">
      {answerView ? (
        <div ref={folded ? undefined : body} id={`${id}-content`} className={folded ? 'capstone-answer-summary' : 'capstone-answer-content'} aria-label={folded ? '答复摘要' : undefined}>
          <AnswerResultView view={answerView} folded={folded} />
        </div>
      ) : folded && summary !== undefined ? <div id={`${id}-content`} className="capstone-answer-summary" aria-label="答复摘要">
        <MarkdownMessage>{answerSummaryMarkdown(summary)}</MarkdownMessage>
      </div> : <div ref={body} id={`${id}-content`} className={`capstone-answer-content${folded ? ' is-collapsed' : ''}`} style={folded ? { maxHeight: previewHeight } : undefined} aria-hidden={folded || undefined} inert={folded || undefined}>
        <MarkdownMessage>{text}</MarkdownMessage>
      </div>}
    </div>
    {folded && summary === undefined && !answerView && <span className="visually-hidden">{text.slice(0, 220)}…</span>}
  </div>
}

function HistoryAnswerActions({ disabled, onFold, onUnfold }: { disabled: boolean; onFold: () => void; onUnfold: () => void }) {
  const close = useCloseThreadSettings()
  return <div className="thread-history-actions" role="group" aria-label="历史回答整理">
    <button type="button" className="thread-settings-item" disabled={disabled} onClick={() => { onFold(); close() }}>折叠历史回答</button>
    <button type="button" className="thread-settings-item" disabled={disabled} onClick={() => { onUnfold(); close() }}>展开历史回答</button>
  </div>
}

function ChatMessage({ requestLocation, onOpenInstructionContext, resolveRequestContext, contextAttempts, linkedContextAttempt, linkedContextOrigin, linkedContextLabel, linkedContextDispatch, inlineExecution = false, selectedNetworkAttempt, networkAttemptIds = [], onShowNetwork, onRegenerate, canRerunCompleted, modelSummary, showActivity = true, resultProjections, onFocusElement, onOpenTaskResults, nativeArtifacts = [], onOpenNativeArtifact, readInstructionFile, saveInstructionFile }: { requestLocation?:CapstoneAssistantThreadProps['requestLocation']; onOpenInstructionContext?:(attemptId:string,contextId?:string)=>void; resolveRequestContext?:(attemptId:string,dispatchId:string)=>string|undefined; contextAttempts?:ReadonlySet<string>; linkedContextAttempt?:string; linkedContextOrigin?:string; linkedContextLabel?:string; linkedContextDispatch?:string; inlineExecution?: boolean; nativeArtifacts?:readonly NativeArtifact[]; onOpenNativeArtifact?:(artifact:NativeArtifact)=>void; readInstructionFile?:InstructionFileReader; saveInstructionFile?:InstructionFileSaver; onOpenTaskResults?: (product: TaskResultCollection) => void; onOpenResultProduct?: (result: ResultProjection) => void; selectedNetworkAttempt?: string; networkAttemptIds?: readonly string[]; onShowNetwork?: (attemptId: string) => void; onRegenerate?: (attemptId: string, instruction?: string) => Promise<void>; onFollowup?: (attemptId: string) => void; canRerunCompleted: boolean; modelSummary?: { modelId: string; implementationFamily: string; modelRevision: string; contextId: string }; showActivity?: boolean; resultProjections?: readonly ResultProjection[]; onFocusElement?: (projection: ResultProjection, elementId: string) => boolean | void }) {
  const activityRef = useRef<HTMLDetailsElement>(null)
  const focusedRequest = useRef<number>(undefined)
  const readRecords = useContext(AttemptRecordsContext)
  const openHistoricalProcess = useContext(HistoricalProcessContext)
  const role = useAuiState((state) => state.message.role)
  const content = useAuiState((state) => state.message.content)
  const id = useAuiState((state) => state.message.id)
  const { restoreAnchor, preserveControl, finishedAttempt, connected = true, silentThrough = 0 } = useContext(AnswerReadingContext)
  const footerRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => restoreAnchor(id), [id, restoreAnchor])
  const status = useAuiState((state) => state.message.status)
  const custom = useAuiState((state) => state.message.metadata?.custom) as Record<string, unknown> | undefined
  const taskIssues = custom?.taskIssues as TaskIssue[] | undefined
  const updates = Array.isArray(custom?.readerUpdates) ? custom.readerUpdates as ReaderUpdate[] : []
  const author = custom?.runtimeMode === 'pi_reference' ? 'Pi' : 'CAPSTONE'
  const rawText=messageText({content})
  const text=role==='assistant'&&rawText.split(/\r?\n/,1)[0].trim().startsWith('//')
    ?rawText.split(/\r?\n/).slice(1).join('\n').trimStart():rawText
  const hasText = text.trim().length > 0
  const attemptId = typeof custom?.attemptId==='string'?custom.attemptId:id.replace(/^assistant-/, '')
  const attemptResultProjections = resultProjections?.filter((item) => item.attemptId === attemptId) ?? []
  const attemptFiles=nativeArtifacts.filter(file=>file.attempt_id===attemptId)
  const instructionProducts=useContext(InstructionProductsContext)
  const productScope=instructionProducts.scopes.get(attemptId)
  const productAction=productScope&&instructionProducts.open?<IconAction label={`查看${instructionProductLabel(productScope)}的制品`} onClick={()=>instructionProducts.open?.(productScope)}><FileCheck2 /></IconAction>:undefined
  const failureResults = (Array.isArray(custom?.failureResults) ? custom.failureResults : []) as {
    id: string; kind: string; tool: string; message: string; code: string; phase: string; sequence: number;
  }[]
  const hasResults = attemptResultProjections.length > 0 || failureResults.length > 0
  const acceptedObjects = custom?.acceptedContext && typeof custom.acceptedContext === 'object' ? (custom.acceptedContext as { objects?: unknown }).objects : undefined
  const hasAuxiliary = Boolean(readRecords) || Boolean(Array.isArray(acceptedObjects) && acceptedObjects.length) || Boolean(parseResearchSnapshot(custom?.researchSnapshot)) || failureResults.length > 0 || Boolean(Array.isArray(custom?.toolExecutions) && custom.toolExecutions.length)
  const evidenceRefs = stringRefs(custom?.evidenceRefs)
  const resultRefs = stringRefs(custom?.resultRefs)
  const admission = custom?.admission
  const evidenceState = answerEvidenceState(
    typeof custom?.terminalPhase === 'string' ? custom.terminalPhase : status?.type === 'running' ? 'running' : undefined,
    admission, evidenceRefs, typeof custom?.errorCode === 'string' ? custom.errorCode : undefined,
  )
  const instruction = typeof custom?.instruction === 'string' ? custom.instruction : undefined
  const debugInput=role==='user'?text:instruction
  const debugTurn=debugInput?.match(/^研发调查 (inv_[0-9a-f]{32})\n[\s\S]*?\n本轮指令：([\s\S]*?)\n请列出观测依据/)

  const startedAt = typeof custom?.startedAt === 'string' ? custom.startedAt : undefined
  const durationMs = typeof custom?.durationMs === 'number' ? custom.durationMs : undefined
  const finishedAt = typeof custom?.finishedAt === 'string' ? custom.finishedAt : undefined
  const toolCount = typeof custom?.toolCount === 'number' ? custom.toolCount : 0
  const contextId = typeof custom?.modelContextId === 'string' ? custom.modelContextId : undefined
  const selectionRevision = typeof custom?.selectionRevision === 'string' ? custom.selectionRevision : undefined
  const answerModel = contextId === modelSummary?.contextId ? modelSummary : undefined
  const activities = Array.isArray(custom?.activities) ? custom.activities as ChatActivity[] : []
  const coreReply = role === 'assistant' && hasText && typeof custom?.coreReply === 'string'
    ? custom.coreReply.trim() || undefined : undefined
  const processStorageKey = `capstone-process-open:${typeof custom?.stepStorageKey === 'string' ? custom.stepStorageKey : attemptId}`
  const [activityOpen, setActivityOpen] = useState(() => {
    try { return localStorage.getItem(processStorageKey) === 'true' } catch { return false }
  })
  const rememberProcessOpen = (next: boolean) => {
    try { localStorage.setItem(processStorageKey, String(next)) } catch { /* Retain state in this page. */ }
    setActivityOpen(next)
  }
  useEffect(() => {
    try { localStorage.setItem(processStorageKey, String(activityOpen)) } catch { /* Retain state in this page. */ }
  }, [activityOpen, processStorageKey])
  const detail = useContext(AnswerDetailContext)
  const [processPanel, setProcessPanel] = useState<'process' | null>(() => activityOpen ? 'process' : null)
  const activePanel = detail.selected?.messageId === id ? detail.selected.panel : processPanel
  const resultOpen = activePanel === 'result'
  const selectPanel = (panel: 'process' | 'result' | 'evidence' | null) => {
    if (panel && status?.type !== 'running') openHistoricalProcess?.(attemptId)
    if (activityRef.current) activityRef.current.open = panel === 'process'
    rememberProcessOpen(panel === 'process')
    setProcessPanel(panel === 'process' ? 'process' : null)
    if (panel === 'result' || panel === 'evidence') detail.select({messageId:id, panel})
    else detail.select(undefined)
  }
  const togglePanel = (panel: 'process' | 'result' | 'evidence') => selectPanel(activePanel === panel ? null : panel)
  const [pendingResultId, setPendingResultId] = useState<string | null>(null)
  const terminalWithoutText = role === 'assistant' && !hasText && status?.type !== 'running'
  const toggleActivity = () => togglePanel('process')
  useEffect(()=>{
    if(!inlineExecution&&role==='assistant'&&finishedAttempt?.id===attemptId){
      setActivityOpen(false);setProcessPanel(null)
      if(activityRef.current)activityRef.current.open=false
    }
  },[inlineExecution,finishedAttempt?.sequence,attemptId,role])
  useEffect(()=>{
    if(role!=='assistant'||!requestLocation||requestLocation.attemptId!==attemptId||focusedRequest.current===requestLocation.nonce)return
    if(!activityOpen){
      setActivityOpen(true)
      setProcessPanel('process')
      return
    }
    const frame=requestAnimationFrame(()=>{
      const target=Array.from(activityRef.current?.querySelectorAll<HTMLButtonElement>('[data-context-request]')??[])
        .find(button=>button.dataset.contextRequest===requestLocation.dispatchId)
      if(!target)return
      focusedRequest.current=requestLocation.nonce
      target.scrollIntoView?.({block:'center'})
      target.focus({preventScroll:true})
    })
    return ()=>cancelAnimationFrame(frame)
  },[requestLocation,role,attemptId,activityOpen])
  const messageState = status?.type === 'running' ? 'running' : typeof custom?.terminalPhase === 'string' ? custom.terminalPhase : status?.type
  const alignment = useContext(AlignmentInteractionContext)
  const pendingChoice = role === 'assistant' && Boolean(attemptId && alignment.sourceAttemptId === attemptId && alignment.activeCheckpointId)
  const outcome = custom?.taskOutcome as TaskOutcome | undefined
  const completedLabel = outcome ? taskLabels[outcome] : '已完成'
  const statusLabel = pendingChoice ? '待确认' : {running:'执行中',completed:completedLabel,failed:'执行失败',cancelled:'已停止',interrupted:'执行中断'}[String(messageState) as 'running'|'completed'|'failed'|'cancelled'|'interrupted']
  const retryable = ['failed', 'cancelled', 'interrupted'].includes(String(custom?.terminalPhase)) ||
    (!pendingChoice && custom?.terminalPhase === 'completed' && canRerunCompleted && instruction?.trim() &&
      (!modelSummary || contextId === modelSummary.contextId))
  const notice = custom?.systemNotice as SystemNotice | undefined
  const onSystemAction = useContext(SystemActionContext)
  if (role === 'assistant' && typeof custom?.progressAt === 'string') {
    const link = custom.progressFollowup as ProgressFollowup | undefined
    const jump = () => {
      const viewport = footerRef.current?.closest('.capstone-chat-viewport')
      const target = Array.from(viewport?.querySelectorAll<HTMLElement>('[data-message-id]') ?? [])
        .find(node => node.dataset.messageId === link?.id)
      target?.scrollIntoView?.({block:'start'})
      target?.querySelector<HTMLElement>('button')?.focus({preventScroll:true})
    }
    return <MessagePrimitive.Root data-message-id={id} aria-label="进度查询记录" className="capstone-chat-message is-system">
      <div ref={footerRef}>
        <ThreadSystemNotice action={link ? '查看原任务答复' : undefined} onAction={jump}>
          查询时的进度 <InstructionTime value={custom.progressAt} completion/>
          <MarkdownMessage>{text}</MarkdownMessage>
          {link && <strong>{link.description}</strong>}
        </ThreadSystemNotice>
      </div>
    </MessagePrimitive.Root>
  }
  if (notice) return <MessagePrimitive.Root data-message-id={id} tabIndex={-1} aria-label="系统提示" className="capstone-chat-message is-system">
    <ThreadSystemNotice tone={notice.tone} instruction={notice.instruction} action={notice.action === 'resync' ? '重新同步' : notice.action === 'reconnect' ? '重新连接' : undefined} onAction={notice.action ? () => onSystemAction?.(notice.action!) : undefined}>{notice.text}</ThreadSystemNotice>
  </MessagePrimitive.Root>
  const terminalNotice = typeof custom?.terminalNotice === 'string' ? custom.terminalNotice : undefined
  const completedAnswer = !pendingChoice && !terminalNotice && hasText && role === 'assistant' && status?.type === 'complete'
  const processContent = <>
    {role === 'assistant' && (showActivity || status?.type === 'running' || hasAuxiliary) && <AttemptActivity readerActive={updates.length > 0} onOpenDetails={status?.type !== 'running' ? () => openHistoricalProcess?.(attemptId) : undefined} modelContextAction={(dispatchId,close)=>{
      const contextId=attemptId&&resolveRequestContext?.(attemptId,dispatchId)
      return contextId&&onOpenInstructionContext?<button type="button" className="capstone-request-context-action" data-context-request={dispatchId} aria-pressed={linkedContextAttempt===attemptId&&linkedContextDispatch===dispatchId} aria-label="查看此请求上下文" title="查看此请求上下文" onClick={()=>{close();onOpenInstructionContext(attemptId,contextId)}}><Layers size={15} aria-hidden="true"/></button>:null
    }} activities={activities} compactions={Array.isArray(custom?.compactions) ? custom.compactions as ProcessCompaction[] : []} modelRequests={Array.isArray(custom?.modelRequests) ? custom.modelRequests as ProcessModelCall[] : []} initialThinking={custom?.initialThinking as InitialThinking|undefined} nativeGraphFocus={custom?.nativeGraphFocus === 'tools' || custom?.nativeGraphFocus === 'tasks' ? custom.nativeGraphFocus : undefined} executionGraph={custom?.executionGraph as ExecutionGraph | undefined} diagnostics={Array.isArray(custom?.stepDiagnostics) ? custom.stepDiagnostics as TaskStepDiagnostic[] : []} branches={Array.isArray(custom?.researchBranches) ? custom.researchBranches as ResearchBranch[] : []} steps={Array.isArray(custom?.taskSteps) ? custom.taskSteps as TaskStep[] : []} stepStorageKey={typeof custom?.stepStorageKey === 'string' ? custom.stepStorageKey : attemptId} progress={Array.isArray(custom?.taskProgress) ? custom.taskProgress as TaskProgress[] : []} goal={typeof custom?.researchGoal === 'string' ? custom.researchGoal : undefined} phase={pendingChoice ? 'awaiting_choice' : typeof custom?.terminalPhase === 'string' ? custom.terminalPhase : undefined} running={status?.type === 'running'} open={activityOpen} onOpenChange={(open) => { if (open) selectPanel('process'); else if (activePanel === 'process') selectPanel(null) }} startedAt={startedAt} durationMs={durationMs} detailsRef={activityRef} hasAuxiliary={hasAuxiliary} auxiliary={<>
      <AcceptedContextDetails value={custom?.acceptedContext} />
      {readRecords && <AttemptRecordPanel key={attemptId} attemptId={attemptId} read={readRecords} />}
      <ResearchEvidence snapshot={parseResearchSnapshot(custom?.researchSnapshot)} />
      {(failureResults.length > 0 || Array.isArray(custom?.toolExecutions) && custom.toolExecutions.length > 0) && <InferenceEvidencePanel title="执行记录" attemptId={attemptId} admitted={false} resultRefs={[]} evidenceRefs={[]} projections={[]} failures={failureResults} executions={(custom?.toolExecutions || []) as ToolExecutionRecord[]} />}
    </>} />}
  </>
  const toolbar = role === 'assistant' ? (<div ref={footerRef} className="capstone-chat-footer" onClickCapture={() => { if (footerRef.current) preserveControl(id, footerRef.current) }}>
      {attemptId&&attemptId===linkedContextAttempt&&<span className="context-linked-label">{linkedContextLabel||'关联上下文'}</span>}
      {inlineExecution && statusLabel && <span className="capstone-answer-status" title={outcome === 'limited' && !pendingChoice && messageState === 'completed' ? '部分项未完成，可在本会话补充要求或发送「继续」处理' : undefined}>{statusLabel}</span>}
      <RunDuration startedAt={startedAt} durationMs={durationMs} running={status?.type === 'running'} />
      {attemptId&&(contextAttempts?.has(attemptId)||openHistoricalProcess)&&onOpenInstructionContext&&
        <IconAction label="查看本条指令上下文" onClick={()=>onOpenInstructionContext(attemptId)}><Layers/></IconAction>}
      {(hasText || terminalWithoutText) && <ChatActions productAction={productAction} answerLabel={instruction || text.slice(0, 100) || '本次回答'} onCloseEvidence={() => selectPanel(null)} networkSelected={selectedNetworkAttempt === attemptId} onShowNetwork={networkAttemptIds.includes(attemptId) && onShowNetwork ? () => onShowNetwork(attemptId) : undefined} role={role} text={text} evidenceRefs={evidenceState === 'available' ? evidenceRefs : []} evidenceState={evidenceState} resultAvailable={hasResults} resultOpen={resultOpen} onShowResult={() => togglePanel('result')} evidenceOpen={activePanel === 'evidence'} onShowEvidence={() => togglePanel('evidence')} contextId={contextId} selectionRevision={selectionRevision} toolCount={activities.length || toolCount} activityOpen={activityOpen} showActivity={showActivity} onShowActivity={toggleActivity} onRegenerate={retryable && onRegenerate ? () => onRegenerate(attemptId, instruction) : undefined}
        attemptId={attemptId} resultRefs={resultRefs} projections={attemptResultProjections} failures={failureResults} researchSnapshot={parseResearchSnapshot(custom?.researchSnapshot)} executions={(Array.isArray(custom?.toolExecutions) ? custom.toolExecutions : []) as ToolExecutionRecord[]}
        processAvailable={Boolean(startedAt) || (Array.isArray(custom?.modelRequests) && custom.modelRequests.length > 0) || Boolean(custom?.executionGraph) || (Array.isArray(custom?.taskSteps) && custom.taskSteps.length > 0) || Boolean(custom?.researchSnapshot) || failureResults.length > 0 || Boolean(readRecords)}
        onSelectResult={(resultId) => { selectPanel('result'); setPendingResultId(resultId) }} />}
    </div>) : null
  const linkedContext=Boolean(attemptId&&attemptId===linkedContextAttempt
    ||role==='user'&&linkedContextOrigin&&linkedContextOrigin===attemptId)
  return <MessagePrimitive.Root data-context-linked={linkedContext||undefined} data-message-id={id} data-execution-id={role==='assistant'?attemptId:undefined} data-attempt-id={attemptId} data-run-phase={role==='assistant'?(status?.type==='running'?'running':typeof custom?.terminalPhase==='string'?custom.terminalPhase:undefined):undefined}
    data-run-label={role==='assistant' && messageState==='completed' ? statusLabel : undefined} data-run-duration-ms={role==='assistant'?durationMs:undefined} data-run-started-at={role==='assistant'?startedAt:undefined} tabIndex={-1} aria-label={role === 'user' ? '用户指令' : '智能体回答'} className={`capstone-chat-message is-${role}${messageState ? ` is-${messageState}` : ''}`}>
    <AlignmentInteractionContext.Provider value={pendingChoice ? alignment : {
      receipts: role === 'assistant' && attemptId ? alignment.receipts : undefined,
    }}>
    {!(inlineExecution && completedAnswer) && toolbar}
    <div className="capstone-chat-body">
      {debugTurn&&<span className="capstone-goal-instruction-label">调试</span>}
      {role==='user'&&typeof custom?.goalStep==='string'&&<span className="capstone-goal-instruction-label">Goal 指令 · {custom.goalStep}</span>}
      {role==='user'&&Array.isArray(custom?.instructionFiles)&&<InstructionAttachments files={custom.instructionFiles as InstructionFile[]} readFile={readInstructionFile} saveFile={saveInstructionFile}/>}
      {!completedAnswer && <span className="capstone-chat-role">{role === 'user' ? '你' : author}</span>}
      {role === 'assistant' && typeof custom?.retainedResearchGoal === 'string' && <details className="capstone-task-research">
        <summary>研究记录中的目标</summary>
        <p>{custom.retainedResearchGoal}</p>
      </details>}
      {custom?.recoveredDelivery === true && <ThreadSystemNotice tone="info">执行中断后已恢复交付。</ThreadSystemNotice>}
      {role === 'assistant' && <ReaderProgress rows={updates} connected={connected} silentThrough={silentThrough} startedAt={startedAt}
        state={messageState === 'running' ? 'running' : completedAnswer || pendingChoice ? 'complete' : 'stopped'}/>}
      {terminalNotice ? <>
        {typeof custom?.partialText === 'string' && custom.partialText && <MarkdownMessage>{custom.partialText}</MarkdownMessage>}
        <ThreadSystemNotice tone={custom?.terminalPhase === 'failed' ? 'error' : 'info'}><MarkdownMessage>{terminalNotice}</MarkdownMessage></ThreadSystemNotice>
      </> : completedAnswer ? <FoldableAnswer id={id} attemptId={attemptId} text={text} author={author} finishedAt={finishedAt}
        summary={inlineExecution ? coreReply : undefined} answerView={inlineExecution ? (custom?.answerView as AnswerView | undefined) : undefined} toolbar={inlineExecution ? toolbar : undefined} /> : hasText
        ? role==='assistant'?<MarkdownMessage>{text}</MarkdownMessage>:debugTurn?<><p>/debug {debugTurn[2]}</p><details><summary>查看本轮调查输入</summary><pre>{text}</pre></details></>:<MessagePrimitive.Parts components={{Text:()=> <MessagePartPrimitive.Text smooth={false} component="p" />}}/>
        : role === 'assistant' && (!updates.length || terminalWithoutText) && <span className={`capstone-chat-placeholder${terminalWithoutText ? ' is-terminal' : ''}`}>{terminalWithoutText ? 'Attempt 已结束，暂无可显示的回答。' : (custom?.initialThinking as InitialThinking|undefined)?.phase==='queued'?'等待执行…':'正在生成回答…'}</span>}
    </div>
    {role === 'assistant' && !!taskIssues?.length && <aside className="capstone-task-issues" aria-label="本轮进展">
      <strong>本轮进展</strong>
      <ul>{taskIssues.map(({label, text}, index) => <li key={index}><strong>{label}</strong><MarkdownContent>{text}</MarkdownContent></li>)}</ul>
    </aside>}
    {processContent}
    {completedAnswer && onOpenTaskResults && <div className="capstone-result-products">{taskResultCollections(attemptResultProjections, attemptId).map(collection => <button key={collection.id} type="button" className="capstone-result-product" onClick={() => onOpenTaskResults(collection)} aria-label={`打开${collection.title}`}><Activity aria-hidden="true" /><span><strong>{collection.title}</strong><small>本次指令 · {collection.results.length} 项分析结果</small></span><span aria-hidden="true">↗</span></button>)}</div>}
    {role==='assistant'&&onOpenNativeArtifact&&attemptFiles.length>0&&<InstructionFiles files={attemptFiles} onOpen={onOpenNativeArtifact}/>}
    {role === 'assistant' && hasResults && resultOpen && <AnswerDetailSheet title="结果明细" answerLabel={instruction || text.slice(0, 100) || '本次回答'} onClose={() => selectPanel(null)}><ResultExplorer projections={attemptResultProjections} failures={failureResults}
      initialResultId={pendingResultId} onClose={() => { if (footerRef.current) preserveControl(id, footerRef.current); selectPanel(null) }} renderResult={(projection, tableId) =>
        <ResultProjectionCard projection={projection} tableId={tableId} onFocusElement={(value, elementId) => { if (onFocusElement?.(value, elementId) === true) selectPanel(null) }} />} /></AnswerDetailSheet>}
    {role === 'user' && hasText && <div className="capstone-instruction-meta">
      <ChatActions productAction={productAction} role={role} text={text} evidenceRefs={[]} toolCount={0} />
      {typeof custom?.modelId === 'string' && <span className="capstone-instruction-model">{instructionModelName(custom.modelId)}</span>}
      {typeof custom?.sentAt === 'string' && Number.isFinite(Date.parse(custom.sentAt)) && <InstructionTime value={custom.sentAt} />}
    </div>}

    </AlignmentInteractionContext.Provider>
  </MessagePrimitive.Root>
}

function instructionModelName(modelId: string): string {
  const known: Record<string, string> = { ieee39: 'IEEE-39', pypsa39: 'PyPSA-39', case24_ieee_rts: 'RTS-24' }
  return known[modelId] || modelId.split('/').at(-1) || modelId
}

function AcceptedContextDetails({ value }: { value: unknown }) {
  const context = value as { objects?: { object_id: string; display_name: string; version: string }[]; materials?: unknown[] }
  if (!Array.isArray(context?.objects) || context.objects.length === 0) return null
  return <details className="capstone-chat-activity capstone-accepted-context"><summary>本轮业务对象 · {context.objects.length} 个对象</summary>
    {context.objects.length ? <ul>{context.objects.map(object => <li key={object.object_id}>{object.display_name} · {object.version}</li>)}</ul> : <p>本轮未采用业务对象。</p>}
    <p>此处仅列业务对象，资料读取情况见本轮执行记录。</p>
  </details>
}

function InstructionTime({ value, completion = false }: { value: string; completion?: boolean }) {
  const date = new Date(value)
  const now = new Date()
  const clock = date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })
  const day = date.toLocaleDateString('zh-CN', { ...(date.getFullYear() !== now.getFullYear() ? { year: 'numeric' as const } : {}), month: '2-digit', day: '2-digit' })
  const full = date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZoneName: 'short' })
  return <time className={completion ? 'capstone-answer-time' : 'capstone-instruction-time'} dateTime={value} title={full} aria-label={`${completion ? '回答完成时间' : '指令发出时间'}：${full}`}>
    {date.toDateString() === now.toDateString() ? clock : `${day} ${clock}`}
  </time>
}

type AcceptedDraft = { text: string; commandId: string; submission?: InputSubmission }

function ComposerSurface({ initialRestoreError, productReferenceReader, disabled, isRunning, acceptedDraft, leadingControls, actionControls, controls, contextTriggerRef, onRemoveMaterial, onManageContext, storageKey, inputDraft, onInputChange, inputCatalog, inputCatalogLoading, onRefreshInputCatalog, inputControlsDisabled, onBeforeInputChange, onBeforeSend, textOnly = false, recovery = false, placeholder, label = 'Thread 指令', sendLabel = '发送指令', initialText, injectedDraft, onDraftChange, lockDraft = false, canCancel = true, cancelLabel = '停止生成', cancelDisabled = false }: { initialRestoreError?:string; productReferenceReader?:ProductReferenceReader;contextTriggerRef?:RefObject<HTMLButtonElement|null>;onRemoveMaterial?:(id:string)=>Promise<void>;onManageContext?:()=>void;canCancel?: boolean; cancelLabel?: string; cancelDisabled?: boolean; textOnly?: boolean; recovery?: boolean; placeholder?: string; label?: string; sendLabel?: string; initialText?: string; injectedDraft?: { text: string; nonce: number }; onDraftChange?: (text: string) => void; lockDraft?: boolean; disabled: boolean; isRunning: boolean; acceptedDraft?: AcceptedDraft; leadingControls?: ReactNode; actionControls?: ReactNode; controls?: ReactNode; storageKey?: string; inputDraft: InputDraft; onInputChange: (value: InputDraft) => void; inputCatalog?: InputCatalog; inputCatalogLoading?: boolean; onRefreshInputCatalog?: () => void; inputControlsDisabled?: boolean; onBeforeInputChange?: () => boolean; onBeforeSend?: () => boolean }) {
  const aui = useAui()
  const isEmpty = useAuiState((state) => state.composer.isEmpty)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const [storageError,setStorageError]=useState('')
  const resolvedCommand = useRef<string | undefined>(undefined)
  const lastInjectedNonce = useRef<number | undefined>(undefined)
  const draftInitialized = useRef(!initialText&&!initialRestoreError)
  const text = useAuiState((state) => state.composer.text)
  useEffect(() => {
    if (!injectedDraft || injectedDraft.nonce === lastInjectedNonce.current) return
    lastInjectedNonce.current = injectedDraft.nonce
    const current = aui.composer.getState().text
    const next = current.trim() ? `${current.trimEnd()}\n${injectedDraft.text}` : injectedDraft.text
    aui.composer.setText(next)
    inputRef.current?.focus()
  }, [aui, injectedDraft])
  useEffect(() => {
    if (!draftInitialized.current && !text) return
    draftInitialized.current = true
    try{writeDraft(storageKey, text);setStorageError('')}catch(error){setStorageError(error instanceof Error?error.message:'草稿暂时无法保存。')}
    onDraftChange?.(text)
  }, [text, storageKey, onDraftChange])
  useEffect(() => {
    if (acceptedDraft && resolvedCommand.current !== acceptedDraft.commandId) {
      resolvedCommand.current = acceptedDraft.commandId
      if (aui.composer.getState().text.trim() === acceptedDraft.text.trim()) {
        try {
          // The accepted receipt may predate a capability change. Compare
          // its declared mode without using it to enable the next send.
          const current = buildInputSubmission(acceptedDraft.text.trim(), inputDraft,
            acceptedDraft.submission?.work_mode === 'aligned' ? true
              : acceptedDraft.submission?.work_mode === 'standard' ? false
              : inputCatalog?.alignment_mode?.enabled ?? null)
          if (!acceptedDraft.submission || JSON.stringify(composerSubmission(current))===JSON.stringify(composerSubmission(acceptedDraft.submission))) {
            aui.composer.setText('')
            onInputChange(nextInputDraft(inputDraft))
          }
        } catch { /* Keep an edited or incompatible next draft. */ }
      }
    }
  }, [aui, acceptedDraft, inputDraft, onInputChange, inputCatalog?.alignment_mode?.enabled])
  useEffect(() => {
    const input = inputRef.current
    if (input && !input.disabled) input.focus()
  }, [disabled, isRunning])
  const reserveSend = () => !observeCapacity(text.length,'input_text_chars','composer.submit') && !disabled && !isEmpty && text.length<=applicationCapacity('input_text_chars') && (textOnly || recovery || !inputDraftError(inputDraft, inputCatalog)) && onBeforeSend?.() !== false
  const selectedMaterials = (inputDraft.material_refs ?? []).map(id => {
    const matched = inputCatalog?.materials.find(item => item.material_id === id)
    return { material_id: id, display_name: matched?.display_name || id.slice(0, 14) }
  })
  const productRefs = inputDraft.context_product_refs || []
  const hasObjectOverrides = (inputDraft.context.include_refs.length + inputDraft.context.exclude_refs.length) > 0
  const hasActiveContext = selectedMaterials.length > 0 || productRefs.length > 0 || hasObjectOverrides
  const surface = (inputTools?: ReactNode, openContextManager?: () => void) => <>
    {hasActiveContext && (
      <section className="composer-active-strip" aria-label="当前活跃上下文">
        <div className="composer-active-chips">
          {selectedMaterials.map(item => (
            <span className="composer-material-chip" key={item.material_id} title={item.display_name}>
              <FileText size={12} aria-hidden="true" />
              <span>{item.display_name}</span>
              {!lockDraft && (
                <button
                  type="button"
                  aria-label={`取消挂载资料 ${item.display_name}`}
                  onClick={() => onInputChange({
                    ...inputDraft,
                    material_refs: (inputDraft.material_refs || []).filter(id => id !== item.material_id),
                  })}
                >
                  <X size={11} aria-hidden="true" />
                </button>
              )}
            </span>
          ))}
          {hasObjectOverrides && (
            <span className="composer-material-chip">
              <span>对象范围 · +{inputDraft.context.include_refs.length}/-{inputDraft.context.exclude_refs.length}</span>
            </span>
          )}
          <ProductReferenceChips selections={productRefs} read={productReferenceReader} disabled={lockDraft} onRemove={key=>onInputChange({...inputDraft,context_product_refs:productRefs.filter(item=>productSelectionKey(item)!==key)})}/>
        </div>
        <button
          type="button"
          className="composer-manage-context"
          aria-label="管理上下文"
          onClick={() => {
            if (onManageContext && (typeof window === 'undefined' || window.innerWidth >= 768)) onManageContext()
            else openContextManager?.()
          }}
        >
          <SlidersHorizontal size={12} aria-hidden="true" />
          <span>管理上下文</span>
        </button>
      </section>
    )}
    <ComposerPrimitive.Root className="capstone-composer-root" data-running={isRunning ? 'true' : 'false'} data-empty={isEmpty ? 'true' : 'false'}
      onClickCapture={event => { if (event.target instanceof Element && event.target.closest('.capstone-chat-send') && !reserveSend()) { event.preventDefault(); event.stopPropagation() } }}
      onKeyDownCapture={event => { if (event.target instanceof HTMLTextAreaElement && event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229 && !reserveSend()) { event.preventDefault(); event.stopPropagation() } }}>
      {storageError&&<p role="alert">{storageError}</p>}
      <ComposerPrimitive.Input ref={inputRef} autoFocus aria-label={label} placeholder={recovery ? '可暂存草稿。返回当前对话后可发送新指令。' : textOnly ? placeholder ?? '描述目标、已有资料与期望交付…' : isRunning ? '可先写下一条任务，完成后发送…' : disabled ? '可继续编辑草稿，当前操作完成后发送…' : placeholder ?? '描述你的任务，或输入 / 查看操作…'} disabled={lockDraft} submitMode="enter" />
      <div className="capstone-composer-footer"><div className="capstone-composer-toolbar" aria-label="输入工具栏">{leadingControls}{inputTools}{controls}</div><div className="capstone-composer-actions">
        {actionControls}
        {isRunning && canCancel ? <ComposerPrimitive.Cancel className="capstone-chat-stop" aria-label={cancelLabel} title={cancelLabel} disabled={cancelDisabled} onMouseDown={(event) => event.preventDefault()}><Square aria-hidden="true" /></ComposerPrimitive.Cancel> : <ComposerPrimitive.Send className="capstone-chat-send" aria-label={sendLabel} title={sendLabel} disabled={disabled || isEmpty || (!textOnly && !recovery && Boolean(inputDraftError(inputDraft, inputCatalog)))} onMouseDown={(event) => event.preventDefault()}><ArrowUp aria-hidden="true" /></ComposerPrimitive.Send>}
      </div></div>
    </ComposerPrimitive.Root>
  </>
  return <ThreadCommandMenu passthrough={textOnly || recovery} contextTriggerRef={contextTriggerRef} onRemoveMaterial={onRemoveMaterial} onManageContext={onManageContext} catalog={inputCatalog} loading={inputCatalogLoading} onRefresh={onRefreshInputCatalog} draft={inputDraft} onChange={onInputChange} disabled={textOnly || inputControlsDisabled} onBeforeChange={onBeforeInputChange}>{surface}</ThreadCommandMenu>
}

function EmptyThreadState({ disabled }: { disabled: boolean }) {
  const aui = useAui()
  return <div className="capstone-chat-empty"><strong>围绕当前电网模型开始对话</strong><div className="capstone-chat-suggestions" aria-label="示例问题">
    {EMPTY_PROMPTS.map((prompt) => <button key={prompt} type="button" className="capstone-chat-suggestion" disabled={disabled} onClick={() => { aui.composer.setText(prompt); aui.composer.send() }}>{prompt}</button>)}
  </div></div>
}

export type CapstoneAssistantThreadProps = {
  thinkingPreviews?:readonly ThinkingPreview[]
  /** Application projection of persisted messages; no synthetic runtime events. */
  productReferenceReader?:ProductReferenceReader
  requestedProductReference?:{selection:ContextProductRef;nonce:number}
  projectedMessages?: readonly ThreadMessageLike[]
  emptyState?: ReactNode
  welcomeGateway?: import('./threadInput').GatewayConnectionStatus
  runtimeStatus?: ReactNode
  connectionState?: string
  resultHistoryNotice?: string
  inlineExecution?: boolean
  composerMode?: 'contextual' | 'text' | 'recovery'
  composerLabel?: string
  composerPlaceholder?: string
  sendLabel?: string
  initialText?: string
  injectedDraft?: { text: string; nonce: number }
  onDraftChange?: (text: string) => void
  lockDraft?: boolean
  canCancel?: boolean
  cancelLabel?: string
  cancelDisabled?: boolean
  readOnly?: boolean
  runtimeMode?: RuntimeMode
  onReadAttemptRecords?: AttemptRecordReader
  onOpenHistoryDetails?: (attemptId: string) => void
  systemNotices?: readonly SystemNotice[]
  onSystemAction?: (action: 'reconnect' | 'resync') => void
  storageKey?: string
  hasOlderHistory?: boolean
  historyLoading?: boolean
  onLoadOlder?: () => Promise<void>
  prefetchOlderOnScroll?: boolean
  historyAtLatest?: boolean
  onReturnLatest?: () => void
  linkedContextDispatch?:string
  requestLocation?: { attemptId:string; dispatchId:string; nonce:number }
  instructionLocation?: { attemptId: string; nonce: number }
  events: readonly EventEnvelope[]
  disabled: boolean
  isRunning: boolean
  allowConcurrentSend?:boolean
  composerStatus?:ReactNode
  transcriptStatus?:ReactNode
  acceptedDraft?: AcceptedDraft
  activity: readonly (ChatActivity | string)[]
  onSend: (mode: SendMode, text: string, input?: InputSubmission) => Promise<void>
  inputCatalog?: InputCatalog
  inputCatalogLoading?: boolean
  onRefreshInputCatalog?: () => void
  inputControlsDisabled?: boolean
  onBeforeInputChange?: () => boolean
  onBeforeSend?: () => boolean
  onInputDraftObserved?: (draft: InputDraft) => void
  externalDraftPatch?: { draft: InputDraft; nonce: number }
  onManageContext?: () => void
  onCancel: () => Promise<void>
  onRegenerate?: (attemptId: string, instruction?: string) => Promise<void>
  onOpenInstructionContext?: (attemptId:string,contextId?:string)=>void
  resolveRequestContext?: (attemptId:string,dispatchId:string)=>string|undefined
  contextAttempts?: ReadonlySet<string>
  linkedContextAttempt?:string
  linkedContextOrigin?:string
  linkedContextLabel?:string
  onFollowup?: (attemptId: string) => void
  canRerunCompleted?: boolean
  modelSummary?: { modelId: string; implementationFamily: string; modelRevision: string; contextId: string }
  instructionModels?: readonly { contextId: string; modelId: string }[]
  composerLeadingControls?: (inputActions:{addMaterial:(id:string)=>void}) => ReactNode
  composerControls?: (historyActions: ReactNode,inputActions:{addMaterial:(id:string)=>void}) => ReactNode
  contextTriggerRef?:RefObject<HTMLButtonElement|null>
  onRemoveMaterial?:(id:string)=>Promise<void>
  showActivity?: boolean
  caseExecution?: CaseExecutionSnapshot | null
  caseCatalog?: readonly ThreadCatalogCase[]
  caseStartDisabledReason?: string
  caseConnection?: ThreadTransportState | 'connecting'
  onCaseAction?: (actionId: CaseActionSnapshot['actionId']) => void
  onCaseStart?: (caseId: string, caseVersion: string) => void
  resultProjections?: readonly ResultProjection[]
  onOpenResultProduct?: (result: ResultProjection) => void
  onOpenTaskResults?: (product: TaskResultCollection) => void
  instructionProductScopes?:Map<string,InstructionProductScope>
  onOpenInstructionProducts?: (scope:InstructionProductScope)=>void
  onOpenNativeArtifact?: (artifact:NativeArtifact)=>void
  readInstructionFile?: InstructionFileReader
  saveInstructionFile?: InstructionFileSaver
  nativeArtifactProjections?:readonly NativeArtifact[]
  onOpenAnswerDetail?: () => void
  onFocusElement?: (projection: ResultProjection, elementId: string) => boolean | void
  networkAttemptIds?: readonly string[]
  selectedNetworkAttempt?: string
  onShowNetwork?: (attemptId: string) => void
  activeAlignmentCheckpoint?: AlignmentCheckpointPayload
  alignmentCheckpointRespond?: (
    payload: AlignmentCheckpointPayload,
    decisions: AlignmentResponseDecision[],
    note: string | undefined,
    remember: boolean,
  ) => Promise<void>
  alignmentReplyDismissed?: boolean
  onDismissAlignmentReply?: () => void
  composerActions?: ReactNode
}

/** Assistant-ui is the presentation runtime; Capstone projection remains authoritative. */
type AnswerDetailSelection = { messageId: string; panel: 'result' | 'evidence' } | undefined
const AnswerDetailContext = createContext<{ selected: AnswerDetailSelection; select: (selection: AnswerDetailSelection) => void }>({selected:undefined, select:()=>{}})

export function restoreVisibleConversation(viewport:HTMLElement){
  const last=[...viewport.querySelectorAll<HTMLElement>('[data-message-id]')].at(-1)
  if(!last||!viewport.clientHeight)return
  const top=viewport.getBoundingClientRect().top,bottom=last.getBoundingClientRect().bottom
  if(bottom<top+40)viewport.scrollTop=Math.max(0,viewport.scrollTop+bottom-top-80)
}
const SystemActionContext = createContext<CapstoneAssistantThreadProps['onSystemAction']>(undefined)

export default function CapstoneAssistantThread({ onOpenInstructionContext, resolveRequestContext, contextAttempts, linkedContextAttempt, linkedContextOrigin, linkedContextLabel, linkedContextDispatch, thinkingPreviews, nativeArtifactProjections, productReferenceReader,requestedProductReference,projectedMessages, emptyState, welcomeGateway, runtimeStatus, connectionState, resultHistoryNotice, inlineExecution = false, composerMode = 'contextual', composerLabel, composerPlaceholder, sendLabel, initialText, injectedDraft, onDraftChange, lockDraft, canCancel = true, cancelLabel, cancelDisabled, readOnly = false, onReadAttemptRecords, onOpenHistoryDetails, events, runtimeMode = 'capstone', systemNotices = [], onSystemAction, disabled, isRunning, allowConcurrentSend = false, composerStatus, transcriptStatus, acceptedDraft, activity, onSend, onCancel, onRegenerate, onFollowup, canRerunCompleted = !disabled, modelSummary, instructionModels, composerLeadingControls, composerControls, contextTriggerRef, onRemoveMaterial, showActivity = true, caseExecution, caseCatalog = [], caseStartDisabledReason, caseConnection = 'live', onCaseAction, onCaseStart, resultProjections = [], onOpenResultProduct, onOpenTaskResults, onOpenNativeArtifact, readInstructionFile, saveInstructionFile, onOpenInstructionProducts, instructionProductScopes:providedInstructionScopes, onOpenAnswerDetail, onFocusElement, selectedNetworkAttempt, networkAttemptIds = [], onShowNetwork, activeAlignmentCheckpoint, alignmentCheckpointRespond, alignmentReplyDismissed = false, onDismissAlignmentReply, composerActions, storageKey, requestLocation, hasOlderHistory = false, historyLoading = false, onLoadOlder, prefetchOlderOnScroll = false, historyAtLatest = true, onReturnLatest, instructionLocation, inputCatalog, inputCatalogLoading, onRefreshInputCatalog, inputControlsDisabled, onBeforeInputChange, onBeforeSend, onInputDraftObserved, externalDraftPatch, onManageContext }: CapstoneAssistantThreadProps) {
  const [answerDetail, setAnswerDetail] = useState<AnswerDetailSelection>()
  const nativeArtifacts=useMemo(()=>[...new Map([...projectNativeArtifacts(events),...(nativeArtifactProjections||[])].map(file=>[`${file.thread_id}:${file.attempt_id}:${file.artifact_id}`,file])).values()],[events,nativeArtifactProjections])
  const [restoredInput]=useState(()=>{try{return {draft:readInputDraft(storageKey)||emptyInputDraft(runtimeMode),error:''}}catch(error){return {draft:emptyInputDraft(runtimeMode),error:error instanceof Error?error.message:'输入草稿无法恢复。'}}})
  const [inputDraft, setInputDraft] = useState<InputDraft>(restoredInput.draft)
  useEffect(()=>{
    const profile=inputCatalog?.llm_profiles?.default_profile_id
    if(profile)setInputDraft(current=>current.llm_profile_id===undefined?{...current,llm_profile_id:profile}:current)
  },[inputCatalog?.llm_profiles?.default_profile_id])
  const [productReferenceError,setProductReferenceError]=useState(restoredInput.error)
  useEffect(()=>{
    if(!requestedProductReference)return
    try{
      const selection=parseContextProductRefs([requestedProductReference.selection])[0]
      const items=inputDraft.context_product_refs||[]
      const exists=items.some(item=>productSelectionKey(item)===productSelectionKey(selection))
      if(items.length>=applicationCapacity('product_reference_count')&&!exists){setProductReferenceError(`本轮最多引用 ${applicationCapacity('product_reference_count')} 项成果，请先移除一项。`);return}
      setProductReferenceError('')
      setInputDraft(current=>({...current,context_product_refs:exists?items.map(item=>productSelectionKey(item)===productSelectionKey(selection)?selection:item):[...items,selection]}))
    }catch{setProductReferenceError('成果引用无效，请重新选择。')}
  },[requestedProductReference?.nonce])
  const activeInput = { ...inputDraft, llm_profile_id:inputDraft.llm_profile_id??inputCatalog?.llm_profiles?.default_profile_id, mode: runtimeMode }
  const lastExternalPatchNonce = useRef<number | undefined>(undefined)
  useEffect(() => {
    if (!externalDraftPatch || externalDraftPatch.nonce === lastExternalPatchNonce.current) return
    lastExternalPatchNonce.current = externalDraftPatch.nonce
    setInputDraft(externalDraftPatch.draft)
  }, [externalDraftPatch])
  const lastObservedDraftJson = useRef('')
  const serializedActiveInput = JSON.stringify(activeInput)
  useEffect(() => {
    if (!onInputDraftObserved || serializedActiveInput === lastObservedDraftJson.current) return
    lastObservedDraftJson.current = serializedActiveInput
    onInputDraftObserved(activeInput)
  }, [onInputDraftObserved, serializedActiveInput])
  useEffect(() => { if(restoredInput.error&&inputDraft===restoredInput.draft)return; try{writeInputDraft(storageKey, activeInput)}catch(error){setProductReferenceError(error instanceof Error?error.message:'输入草稿暂时无法保存。')} }, [storageKey, inputDraft, runtimeMode,activeInput.llm_profile_id])
  const [submittingThinking,setSubmittingThinking]=useState<{id:string;text:string;afterSeq:number;at:string}>()
  const submitSequence=useRef(0)
  const allMessages = useMemo(() => {
    const rows=bindInstructionAttachments(projectedMessages ? [...projectedMessages] : projectSystemNotices(projectAssistantMessages(events, instructionModels,thinkingPreviews), events, systemNotices, historyAtLatest),inputCatalog?.stored_resources||[])
    if(!submittingThinking||events.some(event=>event.eventType==='command_accepted'&&event.eventSeq>submittingThinking.afterSeq&&payloadText(event,true)===submittingThinking.text))return rows
    return [...rows,{id:`user-${submittingThinking.id}`,role:'user' as const,content:submittingThinking.text,metadata:{custom:{source:'optimistic-submit'}}},{id:submittingThinking.id,role:'assistant' as const,content:'',status:{type:'running' as const},metadata:{custom:{source:'optimistic-submit',initialThinking:{text:'',phase:'queued',handedOff:false,startedAt:submittingThinking.at} satisfies InitialThinking,stepStorageKey:submittingThinking.id}}}]
  }, [thinkingPreviews, projectedMessages, events, instructionModels, systemNotices, historyAtLatest,submittingThinking,inputCatalog?.stored_resources])
  const firstPublicEventSeq = useMemo(() => events.reduce((first, event) => event.visibility === 'public' ? Math.min(first, event.eventSeq) : first, Number.POSITIVE_INFINITY), [events])
  const [foldState, setFoldState] = useSessionViewState<{ thread: string | undefined; ids: string[]; through?: number; expanded?: string[]; mode?: 'default' | 'folded' | 'unfolded' }>('conversation.folds',{ thread: storageKey, ids: [] })
  const completedAnswers = allMessages.filter((message) => message.role === 'assistant' && message.status?.type === 'complete' && !message.metadata?.custom?.systemNotice)
  const isSameFoldThread = foldState.thread === storageKey
  const foldMode = isSameFoldThread ? (foldState.mode ?? 'default') : 'default'
  const collapsedAnswers = new Set(isSameFoldThread ? foldState.ids : [])
  const expandedAnswers = new Set(isSameFoldThread ? foldState.expanded : [])
  if (foldMode === 'default') {
    for (const message of completedAnswers) {
      if (message.id && !expandedAnswers.has(message.id)) collapsedAnswers.add(message.id)
    }
  } else if (isSameFoldThread && foldState.through !== undefined) {
    for (const message of allMessages) {
      const sequence = message.metadata?.custom?.completionSequence
      if (message.id && message.status?.type === 'complete' && typeof sequence === 'number' &&
          sequence <= foldState.through && !expandedAnswers.has(message.id)) collapsedAnswers.add(message.id)
    }
  }
  const viewportRef = useRef<HTMLDivElement>(null)
  const readingAbove = useRef(false)
  const [readerNotice, setReaderNotice] = useState(false)
  const lastUpdate = useMemo(() => {
    for (let i = allMessages.length - 1; i >= 0; i--) {
      const reply = allMessages[i]
      if (reply.role !== 'assistant') continue
      const rows = reply.metadata?.custom?.readerUpdates as ReaderUpdate[] | undefined
      return rows?.at(-1)
    }
  }, [allMessages])
  const noticeCursor = useRef({key: storageKey, through: lastUpdate?.eventSeq ?? 0})
  // The message store can deliver restored metadata after the connection
  // becomes live. Use the owner's sequence before handing it to that store.
  const connected = !connectionState || connectionState === 'live'
  const replay = useRef({connected:false, key:storageKey, through:0})
  const silentThrough = connected && replay.current.connected && replay.current.key === storageKey
    ? replay.current.through : lastUpdate?.eventSeq ?? 0
  useLayoutEffect(() => {
    replay.current = {connected, key:storageKey, through:silentThrough}
  }, [connected, storageKey, silentThrough])
  useEffect(() => {
    const previous = noticeCursor.current
    const through = lastUpdate?.eventSeq ?? 0
    if (previous.key !== storageKey) {
      readingAbove.current = false
      setReaderNotice(false)
      noticeCursor.current = {key: storageKey, through}
      return
    }
    if (through > previous.through) {
      previous.through = through
      if (readingAbove.current && historyAtLatest && through > silentThrough) setReaderNotice(true)
    }
  }, [lastUpdate, storageKey, historyAtLatest, silentThrough])
  const savedPosition=useHasSavedSessionPosition('conversation')
  const [restoringSessionPosition,setRestoringSessionPosition]=useState(savedPosition)
  useLayoutEffect(()=>{if(savedPosition)setRestoringSessionPosition(true)},[savedPosition])
  const terminals=events.filter(event=>event.visibility==='public'&&['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted'].includes(event.eventType))
  const terminalCursor=useRef({key:storageKey,seq:Math.max(0,...terminals.map(event=>event.eventSeq))})
  const [finishedAttempt,setFinishedAttempt]=useState<{id:string;sequence:number}>()
  useEffect(()=>{
    const latest=terminals.reduce<EventEnvelope|undefined>((last,event)=>!last||event.eventSeq>last.eventSeq?event:last,undefined)
    if(terminalCursor.current.key!==storageKey){terminalCursor.current={key:storageKey,seq:latest?.eventSeq??0};setFinishedAttempt(undefined);return}
    if(!latest?.attemptId||latest.eventSeq<=terminalCursor.current.seq)return
    terminalCursor.current.seq=latest.eventSeq
    setFinishedAttempt({id:latest.attemptId,sequence:latest.eventSeq})
    requestAnimationFrame(()=>{
      if (readingAbove.current && lastUpdate) return
      const viewport=viewportRef.current
      const answer=[...viewport?.querySelectorAll<HTMLElement>('[aria-label="智能体回答"]')??[]].find(node=>node.dataset.attemptId===latest.attemptId)
      const instruction=answer&&[...viewport?.querySelectorAll<HTMLElement>('[aria-label="用户指令"]')??[]].filter(node=>Boolean(node.compareDocumentPosition(answer)&Node.DOCUMENT_POSITION_FOLLOWING)).at(-1)
      if(!viewport||!instruction)return
      const bounds=viewport.getBoundingClientRect(),question=instruction.getBoundingClientRect()
      if(question.top>=bounds.top&&question.bottom<=bounds.bottom)return
      const target=viewport.scrollTop+question.top-bounds.top-8
      viewport.scrollTop=Math.max(0,Math.min(target,Math.max(0,viewport.scrollHeight-viewport.clientHeight)))
    })
  },[events,storageKey])
  const [readingLayoutChanging, setReadingLayoutChanging] = useState(false)
  const [readingTailSpace, setReadingTailSpace] = useSessionViewState('conversation.tail-space',0)
  // Saved padding must never create an entire empty viewport after a resize.
  useLayoutEffect(()=>{
    const viewport=viewportRef.current
    if(!viewport)return
    let frame=0
    const repair=()=>{
      if(!viewport.clientHeight)return
      setReadingTailSpace(space=>Math.min(space,Math.max(0,viewport.clientHeight-80)))
      cancelAnimationFrame(frame)
      frame=requestAnimationFrame(()=>{
        restoreVisibleConversation(viewport)
      })
    }
    const observer=typeof ResizeObserver==='undefined'?undefined:new ResizeObserver(repair)
    observer?.observe(viewport)
    repair()
    return()=>{observer?.disconnect();cancelAnimationFrame(frame)}
  },[storageKey,readingTailSpace])
  type ReadingAnchor = { id: string; top: number; control?: HTMLButtonElement; instructionId?: string; element?: HTMLElement; mode?: 'control' | 'history' }
  const scrollAnchor = useRef<ReadingAnchor | null>(null)
  const historyAnchor = useRef<ReadingAnchor | null>(null)
  const historyLoadToken = useRef(0)
  const [historyAnchorRevision, setHistoryAnchorRevision] = useState(0)
  const pendingHistoryAnchor = useRef<{ token: number; baselineFirstEventSeq: number; settled: boolean } | null>(null)
  const olderRequest = useRef(false)
  const readingScroll = useRef({ engaged: false, top: 0 })
  const returnLatestScrollPending = useRef(false)
  const returnLatestScrollToken = useRef(0)
  const scrollOnNextRunRef = useRef(false)
  const [latestScrollNonce, setLatestScrollNonce] = useState(0)
  function scrollViewportToLatest() {
    const viewport = viewportRef.current
    if (viewport) viewport.scrollTop = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
  }
  function requestLatestScroll() {
    returnLatestScrollPending.current = true
    returnLatestScrollToken.current += 1
    scrollAnchor.current = null
    historyAnchor.current = null
    pendingHistoryAnchor.current = null
  }
  function cancelReadingScrollIntent() {
    if (returnLatestScrollPending.current) {
      returnLatestScrollPending.current = false
      returnLatestScrollToken.current += 1
    }
    scrollOnNextRunRef.current = false
    scrollAnchor.current = null
    historyAnchor.current = null
    pendingHistoryAnchor.current = null
  }
  function cancelReadingScrollIntentForKey(event: ReactKeyboardEvent) {
    if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) cancelReadingScrollIntent()
    const viewport = viewportRef.current
    if (!viewport || event.target !== viewport || event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault()
      viewport.scrollTop = event.key === 'Home' ? 0 : viewport.scrollHeight - viewport.clientHeight
    } else if (event.key === 'PageUp' || event.key === 'PageDown') {
      event.preventDefault()
      viewport.scrollTop += (event.key === 'PageUp' ? -1 : 1) * viewport.clientHeight
    }
    if (['Home', 'PageUp', 'ArrowUp'].includes(event.key) || (event.key === ' ' && event.shiftKey)) {
      engageReadingScroll(viewport)
      prefetchOlder(viewport)
    }
  }
  function captureScrollAnchor(id: string, control: HTMLButtonElement) {
    const viewport = viewportRef.current
    if (!viewport) return
    setReadingLayoutChanging(true)
    scrollAnchor.current = { id, top: control.getBoundingClientRect().top, control, mode: 'control' }
  }
  function preserveControl(id: string, element: HTMLElement) {
    if (!viewportRef.current) return
    scrollAnchor.current = { id, top: element.getBoundingClientRect().top, element, mode: 'control' }
    historyAnchor.current = null
    setReadingLayoutChanging(true)
  }
  function captureHistoryAnchor(options: { revealInstructionForAnswer?: boolean; preferAnswerToggle?: boolean; reusePrevious?: boolean } = {}) {
    const viewport = viewportRef.current
    if (!viewport) return
    const view = viewport.getBoundingClientRect()
    const nodes = Array.from(viewport.querySelectorAll<HTMLElement>('[data-message-id]'))
    const { revealInstructionForAnswer = true, preferAnswerToggle = true, reusePrevious = true } = options
    const previous = historyAnchor.current
    const previousNode = reusePrevious
      ? previous?.element?.isConnected ? previous.element : nodes.find((node) => node.dataset.messageId === previous?.id)
      : undefined
    // Reuse the reading subject through consecutive actions. Re-select only
    // after the user moves it, or its message leaves the rendered window.
    if (previous && previousNode && Math.abs(previousNode.getBoundingClientRect().top - previous.top) < 2) {
      scrollAnchor.current = previous
    } else {
      const visible = nodes.filter((node) => { const rect = node.getBoundingClientRect(); return rect.bottom > view.top && rect.top < view.bottom })
      const question = visible.find((node) => node.classList.contains('is-user'))
      const message = question || visible[0]
      if (!message?.dataset.messageId) return
      const instructionId = allMessages.find((item) => item.id === message.dataset.messageId)?.metadata?.custom?.instructionMessageId
      const instructionIndex = typeof instructionId === 'string' ? allMessages.findIndex((item) => item.id === instructionId) : -1
      const instruction = nodes.find((node) => node.dataset.messageId === instructionId)
      // During fold actions, a reply may collapse away from the current view.
      // Restore its instruction once; paging keeps the visible message itself.
      const revealInstruction = revealInstructionForAnswer && !question && instructionIndex >= 0
      const element = !question && !revealInstruction && preferAnswerToggle ? message.querySelector<HTMLElement>('.capstone-answer-toggle') ?? undefined : undefined
      const anchor = { id: revealInstruction ? instructionId as string : message.dataset.messageId,
        top: revealInstruction ? view.top + 8 : (element || message).getBoundingClientRect().top, element }
      scrollAnchor.current = anchor
      historyAnchor.current = anchor
    }
    setReadingLayoutChanging(true)
  }
  function restoreReadingAnchor(id?: string) {
    const anchor = scrollAnchor.current
    if (!anchor || (id && anchor.id !== id)) return
    const viewport = viewportRef.current
    const nodes = Array.from(viewport?.querySelectorAll<HTMLElement>('[data-message-id]') || [])
    const answer = nodes.find((item) => item.dataset.messageId === anchor.id)
    const control = anchor.control?.isConnected ? anchor.control : anchor.control ? answer?.querySelector<HTMLButtonElement>('.capstone-answer-toggle') : undefined
    const node = control || (anchor.element?.isConnected ? anchor.element : answer)
    if (anchor && node && viewport) {
      let desired = Math.max(0, viewport.scrollTop + node.getBoundingClientRect().top - anchor.top)
      const instruction = anchor.mode !== 'control'
        ? nodes.find((item) => item.dataset.messageId === anchor.instructionId)
        : undefined
      if (instruction) {
        const view = viewport.getBoundingClientRect()
        const question = instruction.getBoundingClientRect()
        const upper = viewport.scrollTop + question.top - view.top - 8
        const lower = viewport.scrollTop + question.bottom - view.bottom + 8
        // Keep both ends of the associated instruction in view for bulk history actions.
        desired = lower <= upper ? Math.min(upper, Math.max(lower, desired)) : upper
      }
      const maximum = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
      // Collapsing a reply near the bottom can remove the scroll range required
      // to keep its control pinned under the cursor. Add only the exact deficit,
      // and reclaim surplus tail space smoothly without snapping.
      if (desired > maximum + 1) {
        const maxAllowedTail = Math.max(0, viewport.clientHeight - 80)
        const nextTail = Math.min(maxAllowedTail, readingTailSpace + Math.ceil(desired - maximum))
        viewport.scrollTop = maximum
        if (nextTail > readingTailSpace) setReadingTailSpace(nextTail)
      } else {
        viewport.scrollTop = desired
        if (readingTailSpace > 0) {
          const surplus = Math.floor(maximum - desired)
          if (surplus > 0) setReadingTailSpace(Math.max(0, readingTailSpace - surplus))
        }
      }
      control?.focus({ preventScroll: true })
    }
  }
  useLayoutEffect(() => restoreReadingAnchor(), [foldState, readingTailSpace])
  useLayoutEffect(() => {
    const pending = pendingHistoryAnchor.current
    if (pending?.settled && firstPublicEventSeq < pending.baselineFirstEventSeq) {
      setReadingLayoutChanging(true)
    }
  }, [firstPublicEventSeq, historyAnchorRevision])
  useEffect(() => {
    if (!readingLayoutChanging) return
    // Pause auto-scroll and re-pin the active control across paint + late layout resizes.
    let second: number | undefined
    const viewport = viewportRef.current
    const anchor = scrollAnchor.current
    const targetMessage = anchor && viewport
      ? viewport.querySelector<HTMLElement>(`[data-message-id="${anchor.id}"]`)
      : null
    const resizeObserver = targetMessage && typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => restoreReadingAnchor())
      : undefined
    if (targetMessage && resizeObserver) resizeObserver.observe(targetMessage)
    const first = window.requestAnimationFrame(() => {
      restoreReadingAnchor()
      second = window.requestAnimationFrame(() => {
        restoreReadingAnchor()
        const currentAnchor = scrollAnchor.current
        if (currentAnchor && historyAnchor.current === currentAnchor) {
          const nodes = Array.from(viewportRef.current?.querySelectorAll<HTMLElement>('[data-message-id]') || [])
          const node = currentAnchor.element?.isConnected ? currentAnchor.element : nodes.find((item) => item.dataset.messageId === currentAnchor.id)
          // At a scroll boundary, the browser rounds the requested position.
          // Hold its actual landing point during the next history action.
          if (node) historyAnchor.current = { ...currentAnchor, top: node.getBoundingClientRect().top }
        }
        const pending = pendingHistoryAnchor.current
        const waitingForHistory = pending && (!pending.settled || firstPublicEventSeq >= pending.baselineFirstEventSeq)
        if (pending && !waitingForHistory) pendingHistoryAnchor.current = null
        if (!waitingForHistory) scrollAnchor.current = null
        setReadingLayoutChanging(false)
      })
    })
    return () => {
      resizeObserver?.disconnect()
      window.cancelAnimationFrame(first)
      if (second !== undefined) window.cancelAnimationFrame(second)
    }
  }, [readingLayoutChanging, foldState, readingTailSpace, firstPublicEventSeq])
  const previousStorageKey=useRef(storageKey)
  useEffect(() => {
    if(previousStorageKey.current===storageKey)return
    previousStorageKey.current=storageKey
    setFoldState((state) => state.thread === storageKey ? state : { thread: storageKey, ids: [] })
    setReadingTailSpace(0)
    historyAnchor.current = null
  }, [storageKey])
  function toggleAnswer(id: string, control: HTMLButtonElement) {
    historyAnchor.current = null
    cancelReadingScrollIntent()
    control.focus({ preventScroll: true })
    captureScrollAnchor(id, control)
    setFoldState((state) => {
      const ids = new Set(state.thread === storageKey ? state.ids : [])
      const expanded = new Set(state.thread === storageKey ? state.expanded : [])
      if (collapsedAnswers.has(id)) { ids.delete(id); expanded.add(id) }
      else { ids.add(id); expanded.delete(id) }
      return { thread: storageKey, ids:[...ids], expanded:[...expanded],
        through: state.thread === storageKey ? state.through : undefined,
        mode: state.thread === storageKey ? (state.mode ?? 'default') : 'default' }
    })
  }
  function organizeHistory(fold: boolean) {
    if (completedAnswers.some((message) => message.id && collapsedAnswers.has(message.id) !== fold)) {
      captureHistoryAnchor()
      setReadingTailSpace(0)
    }
    const ids = fold ? completedAnswers.flatMap((message) => message.id ? [message.id] : []) : []
    const through = fold ? events.reduce((seq, event) => Math.max(seq, event.eventSeq), 0) : undefined
    setFoldState({ thread: storageKey, ids, through, mode: fold ? 'folded' : 'unfolded' })
  }
  const messages = allMessages
  const [locatingInstruction, setLocatingInstruction] = useState(false)
  const currentLocation = useRef(instructionLocation)
  currentLocation.current = instructionLocation
  const handledLocation = useRef<CapstoneAssistantThreadProps['instructionLocation']>(undefined)
  const locationHighlight = useRef<{ node: HTMLElement; timer: number }>(undefined)
  useEffect(() => () => {
    if (locationHighlight.current) { window.clearTimeout(locationHighlight.current.timer); locationHighlight.current.node.classList.remove('is-located-instruction') }
  }, [])
  useLayoutEffect(() => {
    if (!instructionLocation) { setLocatingInstruction(false); return }
    if (handledLocation.current === instructionLocation) return
    const index = allMessages.findIndex(message => message.role === 'user' && message.metadata?.custom?.attemptId === instructionLocation.attemptId)
    if (index < 0) return
    setLocatingInstruction(true)
    const viewport = viewportRef.current
    const instruction = Array.from(viewport?.querySelectorAll<HTMLElement>('[data-message-id]') || [])
      .find(node => node.dataset.messageId === allMessages[index].id)
    if (!instruction) {
      setLocatingInstruction(false)
      return
    }
    if (!viewport) return
    handledLocation.current = instructionLocation
    if (locationHighlight.current) { window.clearTimeout(locationHighlight.current.timer); locationHighlight.current.node.classList.remove('is-located-instruction') }
    const initialView = viewport.getBoundingClientRect()
    const initialQuestion = instruction.getBoundingClientRect()
    const needsAlignment = initialQuestion.top < Math.max(0, initialView.top) || initialQuestion.bottom > Math.min(window.innerHeight, initialView.bottom)
    if (needsAlignment) {
      const desired = viewport.scrollTop + initialQuestion.top - initialView.top - 16
      const missingSpace = desired - Math.max(0, viewport.scrollHeight - viewport.clientHeight)
      if (missingSpace > 0) setReadingTailSpace(space => space + missingSpace)
    }
    const locate = () => {
      if (currentLocation.current !== instructionLocation || !instruction.isConnected) return
      const view = viewport.getBoundingClientRect()
      const question = instruction.getBoundingClientRect()
      if (needsAlignment) {
        viewport.scrollTop += question.top - view.top - 16
      }
      const visible = instruction.getBoundingClientRect()
      if (visible.top < 0 || visible.bottom > window.innerHeight) instruction.scrollIntoView?.({ block: 'start' })
    }
    locate()
    window.requestAnimationFrame(() => {
      if (currentLocation.current !== instructionLocation) return
      locate()
      window.requestAnimationFrame(() => {
        if (currentLocation.current !== instructionLocation) return
        locate()
        setLocatingInstruction(false)
      })
    })
    instruction.classList.add('is-located-instruction')
    const timer = window.setTimeout(() => instruction.classList.remove('is-located-instruction'), 1200)
    locationHighlight.current = { node: instruction, timer }
  }, [instructionLocation, allMessages])
  const [historyError, setHistoryError] = useState<string | null>(null)
  async function olderMessages() {
    if (!hasOlderHistory || !onLoadOlder || historyLoading || olderRequest.current) return
    olderRequest.current = true
    readingScroll.current.engaged = false
    setHistoryError(null)
    captureHistoryAnchor({ revealInstructionForAnswer: false, preferAnswerToggle: false, reusePrevious: false })
    const token = scrollAnchor.current ? historyLoadToken.current + 1 : undefined
    if (token !== undefined) {
      historyLoadToken.current = token
      pendingHistoryAnchor.current = { token, baselineFirstEventSeq: firstPublicEventSeq, settled: false }
    }
    try {
      await onLoadOlder()
      if (token !== undefined && pendingHistoryAnchor.current?.token === token) {
        pendingHistoryAnchor.current = { ...pendingHistoryAnchor.current, settled: true }
        setHistoryAnchorRevision((value) => value + 1)
      }
    } catch (cause) {
      if (token !== undefined && pendingHistoryAnchor.current?.token === token) pendingHistoryAnchor.current = null
      setHistoryError(cause instanceof Error ? cause.message : '更早消息暂不可用')
    } finally {
      olderRequest.current = false
    }
  }
  function engageReadingScroll(viewport: HTMLElement) {
    readingScroll.current = { engaged: true, top: viewport.scrollTop }
  }
  function prefetchOlder(viewport: HTMLElement) {
    if (prefetchOlderOnScroll && !historyError && viewport.scrollTop <= Math.min(240, viewport.clientHeight / 3)) {
      void olderMessages()
    }
  }
  const readerEvents = {
    onWheel: (event: React.WheelEvent<HTMLElement>) => {
      // A wheel pulse against the top boundary cannot move the reader.
      // Keep the active anchor while an earlier page is still arriving.
      if (olderRequest.current && event.deltaY < 0 && event.currentTarget.scrollTop <= 1) return
      cancelReadingScrollIntent()
      engageReadingScroll(event.currentTarget)
      if (event.deltaY < 0) prefetchOlder(event.currentTarget)
    },
    onTouchStart: (event: React.TouchEvent<HTMLElement>) => {
      cancelReadingScrollIntent()
      engageReadingScroll(event.currentTarget)
    },
    onPointerDown: (event: React.PointerEvent<HTMLElement>) => engageReadingScroll(event.currentTarget),
    onScroll: (event: React.UIEvent<HTMLElement>) => {
      const position = readingScroll.current
      const target = event.currentTarget
      const top = target.scrollTop
      if (position.engaged) {
        readingAbove.current = target.scrollHeight - target.clientHeight - top > 48
        if (!readingAbove.current) setReaderNotice(false)
        if (readingTailSpace > 0 && top + target.clientHeight <= target.scrollHeight - readingTailSpace) {
          setReadingTailSpace(0)
        }
      }
      if (position.engaged && top < position.top) prefetchOlder(target)
      position.top = top
    },
    onKeyDown: cancelReadingScrollIntentForKey,
  }
  function returnToLatest() {
    readingAbove.current = false
    setReaderNotice(false)
    setRestoringSessionPosition(false)
    setHistoryError(null)
    requestLatestScroll()
    if (!historyAtLatest) {
      onReturnLatest?.()
      return
    }
    scrollViewportToLatest()
    setLatestScrollNonce(value => value + 1)
  }
  useLayoutEffect(() => {
    const resumeRunPending = scrollOnNextRunRef.current && Boolean(isRunning)
    if (!historyAtLatest || (!returnLatestScrollPending.current && !resumeRunPending)) return
    const token = returnLatestScrollToken.current
    let second: number | undefined
    const restore = () => {
      if (returnLatestScrollToken.current !== token) return false
      if (!returnLatestScrollPending.current && !(scrollOnNextRunRef.current && isRunning)) return false
      scrollViewportToLatest()
      return true
    }
    restore()
    const first = window.requestAnimationFrame(() => {
      if (!restore()) return
      second = window.requestAnimationFrame(() => {
        if (restore()) {
          returnLatestScrollPending.current = false
          if (resumeRunPending) scrollOnNextRunRef.current = false
        }
      })
    })
    return () => { window.cancelAnimationFrame(first); if (second !== undefined) window.cancelAnimationFrame(second) }
  }, [historyAtLatest, latestScrollNonce, isRunning, messages.length])
  const [restoredText] = useState(() => {try{return {text:initialText??readDraft(storageKey),error:''}}catch(error){return {text:'',error:error instanceof Error?error.message:'指令草稿无法恢复。'}}})
  const initialDraft=restoredText.text
  const normalizedActivity = activity.map((item) => typeof item === 'string' ? { id: item, label: item, source: 'capstone-harness', status: 'completed' as const } : item)
  const legacyActivity = activity.some((item) => typeof item === 'string')
  const waitingForAlignment = composerMode !== 'text' && inputCatalogLoading === true && !inputCatalog &&
    activeInput.work_mode !== 'standard' && activeInput.work_mode !== 'answer_only' && !lockDraft
  const runtime = useExternalStoreRuntime<ThreadMessageLike>({
    messages,
    convertMessage: (message) => message,
    isSendDisabled: disabled || waitingForAlignment || (composerMode !== 'text' && Boolean(inputDraftError(activeInput, inputCatalog))),
    isRunning: isRunning && !allowConcurrentSend,
    onNew: async (message) => {
      const text = messageText(message)
      if (text.trim()) {
        setRestoringSessionPosition(false)
        setReadingTailSpace(0)
        const submissionId=`assistant-submitting-${++submitSequence.current}`
        if (!/^\/debug(?:\s|$)/.test(text.trim())) setSubmittingThinking({id:submissionId,text:text.trim(),afterSeq:Math.max(0,...events.map(event=>event.eventSeq)),at:new Date().toISOString()})
        try {
        if (composerMode === 'text') {
          const sent=inputDraft
          if(activeInput.context_product_refs?.length){await onSend('automatic',text.trim(),buildInputSubmission(text.trim(),{...emptyInputDraft(runtimeMode),context_product_refs:activeInput.context_product_refs},null));setInputDraft(current=>current===sent?{...current,context_product_refs:[]}:current)}
          else await onSend('automatic', text.trim())
          returnToLatest()
          return
        }
        const sent = inputDraft
        const baseMetadata = buildInputSubmission(text.trim(), activeInput, inputCatalog?.alignment_mode?.enabled ?? null)
        const replyToCheckpoint = activeInput.work_mode !== 'answer_only' && Boolean(activeAlignmentCheckpoint && !alignmentReplyDismissed && !isRunning)
        const metadata: InputSubmission = replyToCheckpoint && activeAlignmentCheckpoint
          ? {
              ...baseMetadata,
              work_mode: 'aligned',
              alignment_response: {
                checkpoint_id: activeAlignmentCheckpoint.checkpoint_id,
                decisions: [],
                note: text.trim().slice(0, 300),
              },
            }
          : baseMetadata
        if(runtimeMode==='capstone'||metadata.llm_profile_id!==undefined||metadata.work_mode!==undefined||metadata.alignment_response!==undefined||inputDraft.skill||inputDraft.literal||inputDraft.excluded_session_skills?.length||inputDraft.context.include_refs.length||inputDraft.context.exclude_refs.length||inputDraft.material_refs!==undefined||inputDraft.context_product_refs!==undefined)await onSend('automatic', text.trim(), metadata)
        else await onSend('automatic',text.trim())
        setInputDraft(current => current === sent ? nextInputDraft(activeInput) : current)
        returnToLatest()
        } finally { setSubmittingThinking(current=>current?.id===submissionId?undefined:current) }
      }
    },
    onEdit: async (message) => {
      const text = messageText(message)
      if (text.trim()) await onSend('automatic', text.trim())
    },
    onCancel,
  })
  useEffect(() => {
    const stop = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented || event.repeat || event.isComposing || !isRunning || !canCancel || cancelDisabled) return
      if (document.querySelector('[role="dialog"], [role="menu"], [role="listbox"]')) return
      event.preventDefault()
      void onCancel().catch(() => { /* The command owner retains recovery feedback. */ })
    }
    document.addEventListener('keydown', stop)
    return () => document.removeEventListener('keydown', stop)
  }, [isRunning, canCancel, cancelDisabled, onCancel])
  useEffect(() => {
    if (initialDraft) runtime.thread.composer.setText(initialDraft)
  }, [runtime, initialDraft])

  const handleAlignmentCheckpointRespond: CapstoneAssistantThreadProps['alignmentCheckpointRespond'] = alignmentCheckpointRespond
    ? async (payload, decisions, note, remember) => {
        setRestoringSessionPosition(false)
        setReadingTailSpace(0)
        requestLatestScroll()
        scrollOnNextRunRef.current = true
        scrollViewportToLatest()
        setLatestScrollNonce(value => value + 1)
        try {
          await alignmentCheckpointRespond(payload, decisions, note, remember)
          returnToLatest()
        } catch (error) {
          scrollOnNextRunRef.current = false
          returnLatestScrollPending.current = false
          throw error
        }
      }
    : undefined

  const choiceReceipts = useMemo(() => alignmentChoices(events), [events])
  return <AlignmentInteractionContext.Provider value={{
    sourceAttemptId: activeAlignmentCheckpoint?.source_attempt_id,
    receipts: choiceReceipts,
    activeCheckpointId: !isRunning ? activeAlignmentCheckpoint?.checkpoint_id : undefined,
    respond: handleAlignmentCheckpointRespond,
    disabled: disabled || isRunning,
  }}><AssistantRuntimeProvider runtime={runtime}>
    <AnswerDetailContext.Provider value={{selected:answerDetail, select:selection=>{setAnswerDetail(selection);if(selection)onOpenAnswerDetail?.()}}}>
    <SystemActionContext.Provider value={onSystemAction}>
    <AttemptRecordsContext.Provider value={onReadAttemptRecords}>
    <HistoricalProcessContext.Provider value={onOpenHistoryDetails}>
    <AnswerReadingContext.Provider value={{ collapsed: collapsedAnswers, toggle: toggleAnswer, restoreAnchor: restoreReadingAnchor, preserveControl,finishedAttempt, connected, silentThrough }}>
    <InstructionProductsContext.Provider value={{scopes:providedInstructionScopes??instructionProductScopes(allMessages),open:onOpenInstructionProducts}}>
    <ChatMessageContext.Provider value={{ requestLocation, onOpenInstructionContext, resolveRequestContext, contextAttempts, linkedContextAttempt, linkedContextOrigin, linkedContextLabel, linkedContextDispatch, inlineExecution, selectedNetworkAttempt, networkAttemptIds, onShowNetwork, onRegenerate: isRunning ? undefined : onRegenerate, onFollowup: isRunning ? undefined : onFollowup, canRerunCompleted, modelSummary, showActivity, resultProjections, onFocusElement, onOpenResultProduct, onOpenTaskResults, nativeArtifacts, onOpenNativeArtifact, readInstructionFile, saveInstructionFile }}>
    <div className="capstone-assistant-thread" data-testid="assistant-ui-chat" onClickCapture={event => {
      const summary = event.target instanceof Element ? event.target.closest('summary') : null
      const message = summary?.closest<HTMLElement>('[data-message-id]')
      if (summary instanceof HTMLElement && message?.dataset.messageId) {
        preserveControl(message.dataset.messageId, summary)
      }
    }}>
      <div className="capstone-assistant-runtime-label">{runtimeMode === 'capstone'&&<span role="img" aria-label={connectionState==='live'?'会话实时连接已连接':'会话实时连接未连接'} title={connectionState==='live'?'会话实时连接已连接':'会话实时连接未连接'} className={`assistant-live-dot${connectionState==='live'?' is-live':''}`}/>}{runtimeMode === 'pi_reference' ? 'Pi' : 'CAPSTONE'}{runtimeMode === 'capstone' && <span>· HARNESS</span>}<small>{runtimeStatus??'实时响应'}</small></div>
      <ThreadPrimitive.Root className="capstone-chat-runtime">
        {(!historyAtLatest || historyError) && <div className="capstone-chat-history-controls" aria-label="消息历史">
          {!historyAtLatest && <button type="button" onClick={returnToLatest}>返回最新对话</button>}
          {historyError && <span role="alert">{historyError}</span>}
        </div>}
        {!caseExecution && caseCatalog.length > 0 && <><ThreadCasePicker cases={caseCatalog} disabled={disabled || Boolean(caseStartDisabledReason) || caseConnection === 'resync_required'} onStart={(caseId, caseVersion) => onCaseStart?.(caseId, caseVersion)} />{caseStartDisabledReason && <small>{caseStartDisabledReason}</small>}</>}
        {caseExecution && <ThreadCaseProgress execution={caseExecution} connection={caseConnection} onAction={(actionId) => onCaseAction?.(actionId)} />}
        {typeof ResizeObserver === 'undefined' ? <div ref={viewportRef} data-reading-key="conversation" className="capstone-chat-viewport" role="region" aria-label="会话内容" tabIndex={0} {...readerEvents}>
          {messages.length === 0 && <>{emptyState ?? <EmptyThreadState disabled={disabled} />}{(inputCatalog||inputCatalogLoading)&&<WelcomeConnections catalog={inputCatalog} gateway={welcomeGateway} profileId={activeInput.llm_profile_id} loading={inputCatalogLoading}/>}</>}
          <ThreadPrimitive.Messages components={{ Message: ThreadChatMessage }} />
          {historyAtLatest && transcriptStatus}
          {readingTailSpace > 0 && <div aria-hidden="true" style={{ height: readingTailSpace, flexShrink: 0 }} />}
        </div> : <ThreadPrimitive.Viewport ref={viewportRef} data-reading-key="conversation" className="capstone-chat-viewport" role="region" aria-label="会话内容" tabIndex={0} autoScroll={isRunning&&!restoringSessionPosition&&!readingLayoutChanging&&!locatingInstruction} scrollToBottomOnInitialize={false} scrollToBottomOnRunStart={false} {...readerEvents}>
          {messages.length === 0 && <>{emptyState ?? <EmptyThreadState disabled={disabled} />}{(inputCatalog||inputCatalogLoading)&&<WelcomeConnections catalog={inputCatalog} gateway={welcomeGateway} profileId={activeInput.llm_profile_id} loading={inputCatalogLoading}/>}</>}
          <ThreadPrimitive.Messages components={{ Message: ThreadChatMessage }} />
          {historyAtLatest && transcriptStatus}
          {readingTailSpace > 0 && <div aria-hidden="true" style={{ height: readingTailSpace, flexShrink: 0 }} />}
        </ThreadPrimitive.Viewport>}
        {resultHistoryNotice&&<p role="status">{resultHistoryNotice}</p>}
        <InstructionMarkers viewportRef={viewportRef} />
        {legacyActivity && normalizedActivity.length > 0 && <LegacyActivity activities={normalizedActivity} running={isRunning} />}
        {!readOnly && <div className="capstone-chat-composer">
          {readerNotice && historyAtLatest && <button type="button" className="reader-jump" onClick={returnToLatest}>
            {isRunning ? '有新进展' : '查看最新回复'} ↓
          </button>}
          {(productReferenceError||restoredText.error)&&<p role="alert">{productReferenceError||restoredText.error}</p>}
          {activeAlignmentCheckpoint && !alignmentReplyDismissed && !isRunning && (
            <div className="alignment-reply-chip-bar">
              <span className="alignment-reply-chip">
                <span>回复确认点：{activeAlignmentCheckpoint.decisions[0]?.title ?? '方向确认'}</span>
                <button
                  type="button"
                  aria-label="取消关联确认点"
                  onClick={() => onDismissAlignmentReply?.()}
                >
                  <X size={12} aria-hidden="true" />
                </button>
              </span>
            </div>
          )}
          {composerStatus}
          {(() => {
            const inputActions = { addMaterial: (id: string) => setInputDraft(current => current.material_refs === undefined ? current : { ...current, material_refs: [...new Set([...current.material_refs, id])] }) }
            const historyActions = <HistoryAnswerActions disabled={completedAnswers.length === 0} onFold={() => organizeHistory(true)} onUnfold={() => organizeHistory(false)} />
            return <ComposerSurface actionControls={<>
              {composerActions}
              {isRunning && allowConcurrentSend && canCancel && <button type="button" className="capstone-chat-stop"
                aria-label={cancelLabel ?? '停止生成'} title={cancelLabel ?? '停止生成'} disabled={cancelDisabled}
                onMouseDown={event => event.preventDefault()} onClick={() => void onCancel().catch(() => {})}>
                <Square aria-hidden="true" />
              </button>}
            </>} initialRestoreError={restoredText.error} productReferenceReader={productReferenceReader} contextTriggerRef={contextTriggerRef} onRemoveMaterial={onRemoveMaterial} onManageContext={onManageContext} cancelLabel={cancelLabel} cancelDisabled={cancelDisabled} canCancel={canCancel} textOnly={composerMode === 'text'} recovery={composerMode === 'recovery'} label={composerLabel} placeholder={composerPlaceholder} sendLabel={sendLabel} initialText={initialText} injectedDraft={injectedDraft} onDraftChange={onDraftChange} lockDraft={lockDraft} disabled={disabled || waitingForAlignment} isRunning={isRunning && !allowConcurrentSend} acceptedDraft={acceptedDraft} leadingControls={composerLeadingControls?.(inputActions)} controls={composerControls ? composerControls(historyActions, inputActions) : <ThreadSettingsMenu>{historyActions}</ThreadSettingsMenu>} storageKey={storageKey} inputDraft={activeInput} onInputChange={setInputDraft} inputCatalog={inputCatalog} inputCatalogLoading={inputCatalogLoading} onRefreshInputCatalog={onRefreshInputCatalog} inputControlsDisabled={inputControlsDisabled} onBeforeInputChange={onBeforeInputChange} onBeforeSend={onBeforeSend} />
          })()}
        </div>}
      </ThreadPrimitive.Root>
    </div>
    </ChatMessageContext.Provider>
    </InstructionProductsContext.Provider>
    </AnswerReadingContext.Provider>
    </HistoricalProcessContext.Provider>
    </AttemptRecordsContext.Provider>
    </SystemActionContext.Provider>
    </AnswerDetailContext.Provider>
  </AssistantRuntimeProvider></AlignmentInteractionContext.Provider>
}
