import {usePublishCopilotScene} from './copilot/scenes'
import {taskScene} from './workspaceScenes'
import {useCopilotGrid} from './useCopilotGrid'
import GatewayMap from './GatewayMap'
import {notifyWorkspace} from './workspaceEvents'
import type { DebugProgressReport } from './threadHttpTransport'
import TaskContextPanel from './TaskContextPanel'
import ContextWorkbench, { resolveContextEntryLens, type ContextLens } from './ContextWorkbench'
import {DebugCommandAvailable, WorkProgressAvailable, isProgressQuery} from './ThreadCommandMenu'
import DebugWorkspace from './DebugWorkspace'
import MarkdownContent from './MarkdownContent'
import InstructionContextPanel, {contextIndicator} from './InstructionContextPanel'
import {contextPercent,contextToolExcerpt,projectInstructionContexts} from './instructionContext'
import GoalControls from './GoalControls'
import {useMissionProgress} from './MissionStatus'
import TaskPlanWorkbench from './TaskPlanWorkbench'
import {missionObjectiveFromInput,type MissionCreate} from './missions'
import InstructionStatus from './InstructionStatus'
import {NetworkView} from './NetworkView'
import {parseNetworkView} from './networkValidation'
import {goalCommand,goalControlFromInput,goalObjectiveFromInput} from './goalMode'
import ProductReferenceChips from './ProductReferenceChips'
import {instructionProductScopesFromEvents,type InstructionProductScope} from './instructionProducts'
import {isWorkspaceActive} from './workspaceName'
import { applicationCapacity,rethrowDebugCapacity } from './applicationCapacity'
import { buildAlignmentCardCandidate, buildAlignmentReplyText, pendingCheckpoint, type AlignmentCheckpointPayload, type AlignmentResponseDecision } from './alignmentCheckpoint'
import { lazy, startTransition, Suspense, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import { isArtifactsEnabled, subscribeThreadLaneInfo } from './threadAccess'
import { currentWorkspaceName } from './workspaceName'
import { createHttpArtifactStudioClient } from './artifactStudioClient'

const ArtifactStudioWorkspace = lazy(() => import('./ArtifactStudioWorkspace'))
import { MessageNotSentError } from '@assistant-ui/react'
import { Bug, ChevronDown, Clock3, Plus, RefreshCw } from 'lucide-react'
import ThreadWorkspace from './ThreadWorkspace'
import type { WorkspaceProductView } from './WorkspaceProducts'
import {useWorkspaceNavigation} from './workspaceNavigationContext'
import {WorkspaceGatewayStatus,SessionConnectionStatus} from './WorkspaceConnectionStatus'
import WorkspaceStatusBanner from './WorkspaceStatusBanner'
import {resultProjectionHistoryText} from './threadSystemNotices'
import CapstoneAssistantThread, { projectAssistantActivity } from './CapstoneAssistantThread'
import { commandKey } from './commandKey'
import { commandRejectionCopy } from './threadFeedback'
import { type TaskHandoff, buildWorkCommand, buildStartWorkCommand, buildCancelWorkCommand, buildSendMessageCommand, buildInstructionTakeoverCommand, instructionTakeoverActive, takeoverInstruction, handoffInstruction, parseStoredWorkCommand, parseWorkSnapshot, type WorkCommand, type WorkSnapshot } from './threadWorkProtocol'
import { HttpThreadTransport,ThreadTransportError } from './threadHttpTransport'
import type { ThreadListPage } from './threadManagement'
import { CapstoneThreadClient } from './threadClient'
import { ThreadProjectionStore } from './threadProjectionStore'
import { canReconnect, readPendingCommands, reconnectDelay, writePendingCommands } from './threadSessionState'
import { projectWorkConversation } from './threadWorkMessages'
import SessionNavigation,{SessionAdjacentControls,navigateSession,sessionName} from './SessionNavigation'
import {sessionManagement} from './sessionManagement'
import {useSessionCatalog,mergeSessionPage} from './sessionCatalog'
import {readWorkspacePanels} from './workspaceEntry'
import ThreadProductsWorkspace,{type ProductRequest} from './ThreadProductsWorkspace'
import type {ContextProductRef, ProductEntry} from './threadProducts'
import AnswerDetailSheet from './AnswerDetailSheet'
import AttemptRecordPanel from './AttemptRecordPanel'
import SessionNewPopover from './SessionNewPopover'
import type {InputCatalog,InputDraft,InputSubmission,GatewayConnectionStatus} from './threadInput'
import {composerSubmission} from './threadInput'
import {sessionTypeNames} from './SessionEntry'
import ProcessProductWorkspace from './ProcessProductWorkspace'
import type {ProcessProduct} from './processProducts'
import SessionHeading from './SessionHeading'
import {displaySessionTitle} from './sessionTitle'
import {parseCommandReceipt,type EventEnvelope} from './threadProtocol'
import NativeArtifactsWorkspace from './NativeArtifactsWorkspace'
import TaskDeliveriesWorkspace from './TaskDeliveriesWorkspace'
import {parseNativeArtifact,projectNativeArtifacts,type NativeArtifact} from './nativeArtifacts'
import ThreadMaterialUpload from './ThreadMaterialUpload'
import type {StoredResource} from './resourceUploads'
import ThreadSettingsMenu from './ThreadSettingsMenu'
import {useSessionViewState,useSessionViewRef} from './workspaceSessionCache'
import ThreadModelDirectory, { modelUnavailableCopy } from './ThreadModelDirectory'
import ThreadModelPane from './ThreadModelPane'
import type { GridCaseExecutionResult } from './GridCaseWorkspace'
import { parseModelControl, type ModelWorkspace } from './threadModelWorkspace'
import { resolveThreadModelReference } from './threadCatalog'
import {buildModelWorkspaceCommand} from './threadWorkProtocol'
import GridSourceWorkspace from './GridSourceWorkspace'
import ElectricalModelWorkspace from './ElectricalModelWorkspace'
import type {GridSourceView} from './gridSource'
import {parseThreadDisplayRequest,selectInstructionModelPage,selectThreadViewProposal,type ThreadDisplayRequest} from './threadViewRouting'

const statusCopy: Record<string, string> = { ready: '已保存，待执行', queued: '已排队', running: '执行中', completed: '已完成', failed: '执行失败', cancelled: '已取消', interrupted: '执行已中断', blocked: '执行不可用' }
class CommandRejectedError extends Error {}
type InstructionViewState={attemptId:string|null;manual:boolean;appliedSeq:number;automatic:'source'|'model'|'task-diagram'|'products'|null;requestedSource?:ThreadDisplayRequest;requestNonce:number}
const reasonCopy: Record<string, string> = { execution_unavailable: '当前任务的执行能力尚未接通，仍可保存目标和资料。', model_context_required: '当前任务没有专业模型，仍可保存资料。', capability_required: '当前任务尚未启用执行所需的业务能力，仍可保存目标和资料。', attempt_in_progress: '当前会话已有任务正在执行。', case_execution_active: '当前会话已有案例正在执行。', case_context_locked: '当前案例正在使用任务上下文，请等待其完成。', context_change_pending: '任务上下文正在更新，请稍后重试。', thread_archived: '此会话已归档。', run_not_open: '当前运行已关闭。' }

export function orderResourceViews({
  supportsProductIndex,
  taskViews,
  contextViews,
  taskDiagramViews,
  formalModelPanel,
  productsPanel,
  processPanel,
  nativeChat,
  supportsProcessProducts = false,
  nativeFilesView = null,
  deliveriesView = null,
  artifactsView = null,
  sourceTopologyView,
  debugView,
}: {
  supportsProductIndex: boolean
  taskViews: WorkspaceProductView[]
  contextViews: WorkspaceProductView[]
  taskDiagramViews: WorkspaceProductView[]
  formalModelPanel: ReactNode
  productsPanel: ReactNode
  processPanel: ReactNode
  nativeChat: boolean
  supportsProcessProducts?: boolean
  nativeFilesView?: WorkspaceProductView | null
  deliveriesView?: WorkspaceProductView | null
  artifactsView?: WorkspaceProductView | null
  sourceTopologyView: WorkspaceProductView | null
  debugView: WorkspaceProductView | null
}): WorkspaceProductView[] {
  if (supportsProductIndex) {
    return [
      { id: 'products', label: '制品', content: productsPanel, description: '任务交付与指令制品。' },
      ...taskViews,
      ...contextViews,
      ...taskDiagramViews,
      ...(formalModelPanel ? [{ id: 'model', label: '电气拓扑', content: formalModelPanel, description: '注册计算模型的母线与支路；来源和修订保持实际绑定。' }] : []),
      ...(artifactsView ? [artifactsView] : []),
      ...(sourceTopologyView ? [sourceTopologyView] : []),
      ...(debugView ? [debugView] : []),
    ]
  }
  if (nativeChat) {
    return [
      ...taskViews,
      ...contextViews,
      ...(supportsProcessProducts ? [{ id: 'process-products', label: '过程制品', content: processPanel, description: '指令执行结果与未完成记录，保留原始归属。' }] : [{ id: 'process-products', label: '过程制品', content: processPanel, description: '指令执行结果与未完成记录，保留原始归属。' }]),
      ...(nativeFilesView ? [nativeFilesView] : []),
      ...(deliveriesView ? [deliveriesView] : []),
      ...(artifactsView ? [artifactsView] : []),
      ...(sourceTopologyView ? [sourceTopologyView] : []),
      ...(debugView ? [debugView] : []),
    ]
  }
  return [...taskViews, ...contextViews, ...(debugView ? [debugView] : [])]
}

/** Data adapter for the existing workspace and assistant-ui presentation. */
export default function ThreadWorkAdapter({ transport, threadId, namespace, recoveryOnly = false,preparedStore }: {
  transport: HttpThreadTransport; threadId: string; namespace: string; recoveryOnly?: boolean
  preparedStore?:ThreadProjectionStore
}) {
  const sharedNavigation=useWorkspaceNavigation()
  const [localId, setCurrentId] = useState(threadId)
  const currentId=recoveryOnly?threadId:localId
  const [localSessions,setSessions]=useSessionCatalog(namespace)
  const sessions=sharedNavigation?.catalog??localSessions
  useEffect(()=>setCurrentId(threadId),[threadId])
  useEffect(() => {
    if(recoveryOnly)return
    const navigate = () => { const id = new URLSearchParams(window.location.search).get('thread'); if (id) setCurrentId(id) }
    window.addEventListener('popstate', navigate)
    return () => window.removeEventListener('popstate', navigate)
  }, [recoveryOnly])
  return <WorkThreadSession key={currentId} transport={transport} threadId={currentId} namespace={namespace} onNavigate={setCurrentId} recoveryOnly={recoveryOnly} sessions={sessions} setSessions={setSessions} preparedStore={currentId===threadId?preparedStore:undefined}/>
}

function usesConversation(snapshot: WorkSnapshot | null | undefined): boolean {
  return !!snapshot && (snapshot.sessionType === 'general-chat' || snapshot.sessionType === 'enterprise-research'
    || snapshot.works.some(work => work.conversationMode) || (!snapshot.modelContext && snapshot.nativeExecution !== undefined))
}

function defaultConversationWork(snapshot: WorkSnapshot | null | undefined, selected: string, explicitNew: boolean, newDraft?: string) {
  if (!snapshot || !usesConversation(snapshot) || snapshot.works.some(work => work.workId === selected)
      || (selected === 'new' && explicitNew)) return undefined
  const work = snapshot.works.find(item => item.conversationMode || item.goalMode) ?? snapshot.works.at(-1)
  return selected === 'new' && !work?.conversationMode && !work?.goalMode && newDraft ? undefined : work
}

function WorkThreadSession({ transport: baseTransport, threadId: currentId, namespace, onNavigate, recoveryOnly,sessions,setSessions,preparedStore }: {
  transport: HttpThreadTransport; threadId: string; namespace: string; onNavigate: (id: string) => void; recoveryOnly: boolean
  sessions:ThreadListPage|null;setSessions:Dispatch<SetStateAction<ThreadListPage|null>>
  preparedStore?:ThreadProjectionStore
}) {
  const sharedNavigation=useWorkspaceNavigation()
  const readOnlyViewer=sharedNavigation?.myRole==='viewer'
  const transport=useMemo(()=>baseTransport.forThread(currentId),[baseTransport,currentId])
  const mounted = useRef(true)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  const commandStorageKey = `${namespace}.${currentId}`
  const client=useMemo(()=>new CapstoneThreadClient(transport),[transport])
  const store = useMemo(() => preparedStore??new ThreadProjectionStore(client, commandStorageKey, { protocolVersion: '2', onDemandHistory: true }), [client, commandStorageKey,preparedStore])
  useEffect(() => () => store.dispose(), [store])
  const [projection, setProjection] = useState(store.state)
  const [pageVisible,setPageVisible]=useState(()=>document.visibilityState!=='hidden')
  useEffect(()=>{
    const changed=()=>setPageVisible(document.visibilityState!=='hidden')
    document.addEventListener('visibilitychange',changed)
    return()=>document.removeEventListener('visibilitychange',changed)
  },[])
  // Let the conversation mount before optional tools compete for connections.
  // The first StrictMode pass and an immediately hidden session start no work.
  const [bindingsFor, setBindingsFor] = useState<string>()
  useEffect(() => {
    const timer = setTimeout(() => setBindingsFor(currentId), 0)
    return () => clearTimeout(timer)
  }, [currentId])
  const bindingsReady = bindingsFor === currentId && pageVisible
  const snapshot = projection.workSnapshot
  const professional = snapshot
    ? snapshot.modelContext && projection.snapshot &&
      JSON.stringify(snapshot.modelContext)===JSON.stringify(projection.snapshot.activeModelContext)
      ? projection.snapshot : snapshot.professionalSnapshot??null
    : projection.snapshot
  const nativeChat=usesConversation(snapshot)
  const conversationExecutionAvailable=Boolean(snapshot?.modelContext)||snapshot?.nativeExecution?.available===true
  const [modelWorkspace,setModelWorkspace]=useState<ModelWorkspace|null>(null)
  const [modelTarget,setModelTarget]=useState('')
  const [modelViewIssue,setModelViewIssue]=useState<string|null>(null)
  const [activeCaseResult,setActiveCaseResult]=useState<GridCaseExecutionResult|null>(null)
  useEffect(()=>{setActiveCaseResult(null)},[currentId])
  const modelRefreshChain=useRef(Promise.resolve())
  const modelPageGeneration=useRef(0)
  useEffect(()=>{
    const context=professional?.activeModelContext
    if(!context)return
    let live=true
    const generation=++modelPageGeneration.current
    setModelViewIssue(null)
    // A reopened Context can have the same model/revision as an old view.
    // Restore its own admitted page even when the store retains another view.
    modelRefreshChain.current=modelRefreshChain.current.catch(()=>{}).then(async()=>{
      if(!live||store.state.snapshot?.activeModelContext.id!==context.id)return
      try{
        await store.restoreHistoricalNetwork(context.id)
        if(!live||store.state.snapshot?.activeModelContext.id!==context.id)return
        await store.refreshModels()
      }catch(cause){
        rethrowDebugCapacity(cause)
        if(live&&generation===modelPageGeneration.current&&store.state.snapshot?.activeModelContext.id===context.id)setModelViewIssue('电气拓扑暂时无法恢复；当前模型选择已保留，请重新连接后重试。')
      }
    })
    return()=>{live=false}
  },[store,currentId,professional?.activeModelContext.id,professional?.activeModelContext.modelRevision])
  useEffect(()=>{
    if(!bindingsReady||!nativeChat||!snapshot)return
    const controller=new AbortController()
    void client.models(currentId,controller.signal).then(workspace=>{
      if(controller.signal.aborted)return
      const entry=workspace?.models.find(model=>model.entryId===workspace.currentEntryId)
      const context=snapshot.modelContext
      if(workspace?.runId!==snapshot.runId || (context ? !entry||entry.modelId!==context.modelId||entry.modelRevision!==context.modelRevision||entry.implementationFamily!==context.implementationFamily : Boolean(entry))) {
        setModelWorkspace(null);return
      }
      setModelWorkspace(workspace)
    }).catch(cause=>{rethrowDebugCapacity(cause);if(!controller.signal.aborted)setModelWorkspace(null)})
    return()=>controller.abort()
  },[bindingsReady,client,currentId,nativeChat,snapshot?.lastEventSeq,snapshot?.modelContext?.id])
  const [professionalEdit,setProfessionalEdit]=useState(false)
  const canResumeProfessional=snapshot?.sessionType==='grid-analysis'&&!!snapshot.modelContext&&snapshot.works.some(work=>!work.conversationMode)
  const recovery=recoveryOnly&&!nativeChat&&!professionalEdit
  const materialRevision=Math.max(0,...store.publicEvents.filter(event=>['material_uploaded','material_removed'].includes(event.eventType)).map(event=>event.eventSeq))
  const [inputCatalog,setInputCatalog]=useState<InputCatalog>()
  const [welcomeGateway,setWelcomeGateway]=useState<GatewayConnectionStatus>()
  const [catalogLoading,setCatalogLoading]=useState(false)
  const [catalogReload,setCatalogReload]=useState(0)
  const [gatewayEpoch,setGatewayEpoch]=useState(0)
  const electricalStorageKey=`${namespace}.${currentId}.electrical-view`
  const gridSourceTransport=useMemo(
    ()=>gatewayEpoch===0?transport:baseTransport.forThread(currentId),
    [transport,baseTransport,currentId,gatewayEpoch],
  )
  const resetGatewayWorkspace=useCallback(()=>{
    setActiveCaseResult(null)
    try{sessionStorage.removeItem(electricalStorageKey)}catch{/* Keep gateway reset best-effort. */}
    setGatewayEpoch(value=>value+1)
  },[electricalStorageKey])
  useEffect(()=>{
    const changed=()=>{
      setCatalogReload(value=>value+1)
      resetGatewayWorkspace()
    }
    const jump=(event:Event)=>{
      const detail=(event as CustomEvent<{view?:string}>).detail
      if(detail?.view)selectResourceView(detail.view)
    }
    window.addEventListener('capstone-gateway-changed',changed)
    window.addEventListener('capstone-workbench-jump',jump)
    return()=>{
      window.removeEventListener('capstone-gateway-changed',changed)
      window.removeEventListener('capstone-workbench-jump',jump)
    }
  },[resetGatewayWorkspace])
  const [uploadBusy,setUploadBusy]=useState(false)
  const [attachments,setAttachments]=useState<StoredResource[]>([])
  const [attachmentsLoading,setAttachmentsLoading]=useState(true)
  const [attachmentReload,setAttachmentReload]=useState(0)
  useEffect(()=>setUploadBusy(false),[currentId])
  const [productsOpen,setProductsOpen]=useSessionViewState('resource.open',()=>readWorkspacePanels(currentId).resource??false)
  const [shownTaskDiagram,setShownTaskDiagram]=useSessionViewState<string|undefined>('resource.task-diagram',undefined)
  const [taskViewRequest,setTaskViewRequest]=useState(0)
  const [restoredTaskDiagram,setRestoredTaskDiagram]=useState<{threadId:string;attemptId:string;view:NonNullable<ReturnType<typeof parseNetworkView>>}>()
  const diagramRequest=useRef<AbortController | undefined>(undefined)
  const historicalDiagrams=useRef(new Map<string,NonNullable<ReturnType<typeof parseNetworkView>>>())
  const [taskDiagramLoad,setTaskDiagramLoad]=useState<'loading'|'unavailable'>()
  const [linkedContext,setLinkedContext]=useState<{attemptId:string;label:string;dispatchId?:string}>()
  const [requestedContext,setRequestedContext]=useState<{id:string;nonce:number}>()
  const [contextAttempt,setContextAttempt]=useSessionViewState<string|undefined>('context.attempt',undefined)
  const [contextLens,setContextLens]=useSessionViewState<ContextLens>('context.lens','task')
  const [observedInputDraft,setObservedInputDraft]=useState<InputDraft>()
  const [externalDraftPatch,setExternalDraftPatch]=useState<{draft:InputDraft;nonce:number}>()
  const draftPatchNonceRef=useRef(0)
  const applyContextDraftChange=useCallback((next:InputDraft)=>{
    setObservedInputDraft(next)
    setExternalDraftPatch({draft:next,nonce:++draftPatchNonceRef.current})
  },[])
  const [storedResourceView,setResourceView]=useSessionViewState('resource.view',client.supportsProductIndex?'products':'process-products')
  const resourceView = storedResourceView === 'task-context'
    ? 'instruction-context'
    : (storedResourceView === 'gateway-map' || (client.supportsProductIndex && (storedResourceView === 'process-products' || storedResourceView === 'deliveries')) ? 'products' : storedResourceView)
  const [debugThread,setDebugThread]=useState('')
  const [allowDebugExport,setAllowDebugExport]=useState(false)
  const [allowDebugSessionExport,setAllowDebugSessionExport]=useState(false)
  const [canReviewDebugExport,setCanReviewDebugExport]=useState(false)
  const [debugFinding,setDebugFinding]=useState('')
  const [debugActivity,setDebugActivity]=useState<{thread:string; text:string; objective?:string; completed?:boolean; report?:DebugProgressReport; interrupted?:boolean}>()
  const debugCard = useRef<HTMLElement>(null)
  const revealDebugCard = useRef(false)
  useEffect(()=>{
    if (revealDebugCard.current && debugCard.current) {
      revealDebugCard.current = false
      debugCard.current.scrollIntoView?.({block:'nearest'})
    }
  },[debugActivity])
  const [debugSource,setDebugSource]=useState('')
  const [sourceQuery,setSourceQuery]=useState(0)
  const selectedGateway=sharedNavigation?.gateway??welcomeGateway
  const gatewayInstanceId=selectedGateway?.instance_id
  const lastGatewayInstanceId=useRef<string|undefined>(gatewayInstanceId)
  useEffect(()=>{
    if(gatewayInstanceId===undefined){
      if(lastGatewayInstanceId.current!==undefined){
        resetGatewayWorkspace()
      }
      return
    }
    if(lastGatewayInstanceId.current!==undefined&&lastGatewayInstanceId.current!==gatewayInstanceId){
      resetGatewayWorkspace()
    }
    lastGatewayInstanceId.current=gatewayInstanceId
  },[gatewayInstanceId,resetGatewayWorkspace])
  useEffect(()=>{
    if(debugThread!==currentId||resourceView!=='debug')return
    let current=true
    setDebugSource('')
    void transport.debugSourceVersion(currentId).then(value=>{if(current)setDebugSource(value)})
      .catch(()=>{if(current)setDebugSource('网关源码版本暂时无法核对。')})
    return ()=>{current=false}
  },[transport,currentId,debugThread,resourceView,sourceQuery,selectedGateway?.instance_id,selectedGateway?.connection_name])
  const debugRequest=useRef<{thread:string;objective:string;key:string}|null>(null)
  const debugGeneration=useRef(0)
  useEffect(()=>{
    const restore = new AbortController()
    const generation = debugGeneration.current
    setDebugThread('')
    if(bindingsReady&&nativeChat&&typeof transport.debugStatus==='function'){
      void transport.debugStatus(currentId,restore.signal).then(async access=>{
        if (restore.signal.aborted) return
        setDebugThread(currentId)
        setAllowDebugExport(access.timelineExport)
        setAllowDebugSessionExport(access.sessionHandoffExport)
        setCanReviewDebugExport(access.canReviewExport)
        setDebugFinding(access.finding)
        if (!access.investigationId || !access.diagnosisStatus || debugGeneration.current !== generation ||
            debugRequest.current?.thread === currentId || typeof transport.watchDebugDiagnosis !== 'function') return
        let report: DebugProgressReport | undefined
        const show = (text:string, completed = false, interrupted = false) => {
          if (!restore.signal.aborted && debugGeneration.current === generation && debugRequest.current?.thread !== currentId)
            setDebugActivity({thread: currentId, text, completed, report, interrupted, objective: access.objective || undefined})
        }
        try {
          const answer = await transport.watchDebugDiagnosis(currentId, access.investigationId, (text, history) => {
            report = history
            show(text)
          }, {signal:restore.signal})
          show(answer, true)
        } catch (error) {
          show(error instanceof Error ? error.message : '诊断状态暂不可读。', false, true)
        }
      }).catch(()=>{})
    }
    return ()=>restore.abort()
  },[bindingsReady,nativeChat,transport,currentId])
  const [instructionView,setInstructionView]=useSessionViewState<InstructionViewState>('resource.instruction-view',{attemptId:null,manual:false,appliedSeq:0,automatic:null,requestNonce:0})
  const instructionViewRef=useRef(instructionView);instructionViewRef.current=instructionView
  const saveInstructionView=useCallback((value:InstructionViewState)=>{instructionViewRef.current=value;setInstructionView(value)},[setInstructionView])
  const [requestedProduct,setRequestedProduct]=useState<ProductRequest>()
  const [storedInstructionProductScope,setInstructionProductScope]=useSessionViewState<InstructionProductScope|undefined>('products.instruction-scope',undefined)
  const [requestedReference,setRequestedReference]=useState<{selection:ContextProductRef;nonce:number}>()
  const [inspectedProductAttempt,setInspectedProductAttempt]=useState<string>()
  const [requestedArtifact,setRequestedArtifact]=useState<{attemptId:string;artifactId:string;nonce:number}>()
  const [selectedDeliveryFile,setSelectedDeliveryFile]=useState<NativeArtifact>()
  const [indexedArtifacts,setIndexedArtifacts]=useState<NativeArtifact[]>([])
  const artifactBaseline=useRef<number|null>(null)
  const artifactOpened=useSessionViewRef('resource.touched',false)
  const [processReference,setProcessReference]=useState<ProcessProduct>()
  const [dismissedCheckpointId,setDismissedCheckpointId]=useState<string>()
  const [requestLocation,setRequestLocation]=useState<{attemptId:string;dispatchId:string;nonce:number}>()
  const [instructionLocation,setInstructionLocation]=useState<{attemptId:string;nonce:number}>()
  const locationGeneration=useRef(0)
  const instructionRead=useRef<AbortController>(undefined)
  const [locatingInstruction,setLocatingInstruction]=useState(false)
  useEffect(()=>()=>instructionRead.current?.abort(),[])
  const [reload, setReload] = useState(0)
  const [takeoverReload,setTakeoverReload]=useState(0)
  const [takeover,setTakeover]=useState<Awaited<ReturnType<HttpThreadTransport['getInstructionTakeover']>>>(null)
  useEffect(()=>{
    if(!bindingsReady||currentId==='new'||!snapshot)return
    const controller=new AbortController()
    let timer:ReturnType<typeof setTimeout>|undefined
    let tracking=false
    async function refresh(){
      try{
        const state=await transport.getInstructionTakeover(currentId,controller.signal)
        if(controller.signal.aborted)return
        setTakeover(state)
        tracking=!!state&&instructionTakeoverActive(state.phase)
        if(tracking)timer=setTimeout(()=>void refresh(),1500)
      }catch{if(tracking&&!controller.signal.aborted)timer=setTimeout(()=>void refresh(),4000)}
    }
    void refresh()
    return ()=>{controller.abort();clearTimeout(timer)}
  },[bindingsReady,transport,currentId,snapshot?.threadId,reload,takeoverReload])
  const [selected, setSelected] = useState('new')
  const [initialText, setInitialText] = useState('')
  const [restoredKey, setRestoredKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [connectionError,setConnectionError]=useState<string>()
  const [connectionRecovering,setConnectionRecovering]=useState(false)
  const [notice, setNotice] = useState('')
  const [acceptedDraft,setAcceptedDraft]=useState<{text:string;commandId:string;submission?:InputSubmission}>()
  const pendingCommand = projection.pendingCommands.find(item => !item.receipt)?.command
  const pending = pendingCommand?.schema === 'capstone-command/2' ? pendingCommand : undefined
  const pendingGoalControl = pending?.kind === 'start_goal' || pending?.kind === 'pause_goal' || pending?.kind === 'resume_goal' || pending?.kind === 'revise_goal_objective' ? pending : undefined
  const pendingMessage = pendingGoalControl || (pending?.kind === 'work_message' || pending?.kind === 'revise_goal' || pending?.kind === 'send_message' || pending?.kind==='queue_instruction' ? pending : undefined)
  const drafts = useRef<Record<string, string>>({})
  const explicitNew=useRef(false)
  const [sessionError, setSessionError] = useState(false)
  const [listReload,setListReload]=useState(0)
  const writing = useRef(false)
  const key = `${namespace}.${currentId}.work-draft`
  type MissionSubmission={body:MissionCreate;text:string;submission?:InputSubmission;command?:WorkCommand}
  const missionStorageKey=`${namespace}.${currentId}.mission-submission`
  const [missionPending,setMissionPending]=useState<MissionSubmission|undefined>(()=>{
    try{const saved=JSON.parse(sessionStorage.getItem(missionStorageKey)||'null');if(saved?.body?.schema!=='capstone-control-mission-create/1'||saved.body.origin?.thread_id!==currentId||typeof saved.text!=='string'||missionObjectiveFromInput(saved.text)!==saved.body.objective)return;return {...saved,...(saved.command?{command:parseStoredWorkCommand(saved.command,currentId)}:{})}}catch{return undefined}
  })
  function rememberMission(value:MissionSubmission|undefined){
    if(value)sessionStorage.setItem(missionStorageKey,JSON.stringify(value));else sessionStorage.removeItem(missionStorageKey)
    setMissionPending(value)
  }
  const persist = useCallback((target: string) => {
    if (!mounted.current) return
    try { sessionStorage.setItem(key, JSON.stringify({ selected: target, drafts: drafts.current,explicit_new:explicitNew.current })) }
    catch (cause) { rethrowDebugCapacity(cause); /* Keep the current session draft in memory. */ }
  }, [key])
  const onDraftChange = useCallback((text: string) => {
    if (!mounted.current || store.state.pendingCommands.some(item => !item.receipt && ['work_message', 'revise_goal','send_message','queue_instruction'].includes(item.command.kind))) return
    drafts.current[selected] = text
    persist(selected)
  }, [selected, persist, store])
  useEffect(()=>{
    if(!nativeChat)return
    const controller=new AbortController()
    setAttachmentsLoading(true)
    void transport.readStoredResources(currentId,controller.signal,true).then(files=>{
      if(!controller.signal.aborted){setAttachments(files);setAttachmentsLoading(false)}
    }).catch(cause=>{if(!controller.signal.aborted)setError(`待发送附件读取失败：${cause.message}`)})
    return()=>controller.abort()
  },[transport,currentId,nativeChat,attachmentReload])
  useEffect(()=>{
    if(restoredKey!==key||pending||readPendingCommands(commandStorageKey,currentId).length)return
    const target=defaultConversationWork(snapshot,selected,explicitNew.current,drafts.current.new)
    if(!target)return
    setSelected(target.workId)
    setInitialText(drafts.current[target.workId]||(target.conversationMode||target.goalMode?drafts.current.new:'')||'')
    persist(target.workId)
  },[snapshot,selected,pending,persist,restoredKey,key,commandStorageKey,currentId,projection.pendingCommands])
  useEffect(()=>{
    if(!bindingsReady||!nativeChat)return
    const controller=new AbortController()
    const {signal}=controller
    setCatalogLoading(true)
    void client.inputCatalog(currentId,signal).then(value=>{
      if(signal.aborted)return
      setInputCatalog(value)
      if(!value)return
      // Published files enrich the menu but never gate the input catalog.
      void transport.readStoredResources(currentId,signal).then(resources=>{
        if(!signal.aborted)setInputCatalog({...value,stored_resources:resources})
      }).catch(rethrowDebugCapacity)
    }).catch(cause=>{rethrowDebugCapacity(cause);if(!signal.aborted)setInputCatalog(undefined)}).finally(()=>{if(!signal.aborted)setCatalogLoading(false)})
    return()=>controller.abort()
  },[bindingsReady,client,transport,currentId,nativeChat,catalogReload,materialRevision,snapshot?.sessionSkills?.revision])
  useEffect(() => {
    const refresh=()=>setListReload(value=>value+1)
    window.addEventListener('capstone-session-renamed',refresh)
    return()=>window.removeEventListener('capstone-session-renamed',refresh)
  },[])
  useEffect(() => {
    setError(null); setNotice('')
    let target = 'new'
    drafts.current = {}
    explicitNew.current=false
    try {
      const saved = JSON.parse(sessionStorage.getItem(key) || 'null')
      if (saved?.drafts && typeof saved.drafts === 'object') {
        drafts.current = Object.fromEntries(Object.entries(saved.drafts).filter((entry): entry is [string, string] => typeof entry[1] === 'string'))
      }
      if (typeof saved?.selected === 'string') target = saved.selected
      explicitNew.current=target==='new'&&saved?.explicit_new===true
      if (saved?.pending && !readPendingCommands(commandStorageKey, currentId).length) writePendingCommands(commandStorageKey, [parseStoredWorkCommand(saved.pending, currentId)])
      const command = readPendingCommands(commandStorageKey, currentId)[0]
      if (command?.schema === 'capstone-command/2') {
        target = command.target.id
        if (command.kind === 'work_message' || command.kind === 'revise_goal'||command.kind==='send_message'||command.kind==='queue_instruction') drafts.current[target] = String(command.payload.text)
      }
      // When the workspace already loaded the ledger, select its conversation
      // before mounting the composer and messages together.
      const work = !command ? defaultConversationWork(preparedStore?.state.workSnapshot,target,explicitNew.current,drafts.current.new) : undefined
      if(work){
        target=work.workId
        if((work.conversationMode||work.goalMode)&&drafts.current.new&&!drafts.current[target]) drafts.current[target]=drafts.current.new
        persist(target)
      }
    } catch { /* Invalid local state cannot create or submit a command. */ }
    setSelected(target); setInitialText(drafts.current[target] || ''); setRestoredKey(key)
  }, [key, currentId, commandStorageKey, preparedStore, persist])
  useEffect(() => {
    if(sharedNavigation)return
    const controller = new AbortController()
    void transport.listThreads(false, undefined, controller.signal).then(page => {
      if (!controller.signal.aborted) { setSessions(previous=>mergeSessionPage(previous,page)); setSessionError(false) }
    }).catch(() => { if (!controller.signal.aborted) setSessionError(true) })
    return () => controller.abort()
  }, [transport, currentId,listReload,snapshot?.sessionTitle?.revision,!!sharedNavigation])
  useEffect(() => {
    if (currentId === 'new') return
    if(!pageVisible)return
    let live = true
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0
    const unsubscribe = store.subscribe(reason => {
      if (!live) return
      const next = { ...store.state }
      if (reason === 'history') startTransition(() => setProjection(next))
      else setProjection(next)
    })
    async function connect() {
      try {
        if(!preparedStore||reload>0)await store.load(currentId,controller.signal)
        if (!live) return
        store.startBindings(controller.signal)
        if(!store.readsConversationOnDemand){
          const historyTimer=setTimeout(()=>{
            void store.restoreConversationHistory(controller.signal).catch(()=>{
              if(!controller.signal.aborted)setNotice('部分历史正文暂未读取完成，刷新会话可重试。')
            })
          },0)
          controller.signal.addEventListener('abort',()=>clearTimeout(historyTimer),{once:true})
        }
        if(artifactBaseline.current===null)artifactBaseline.current=store.state.eventSeq
        await store.catchUp(false,controller.signal)
        if (!live) return
        setConnectionError(undefined)
        setConnectionRecovering(false)
        if (store.canStreamEvents) await store.consumeEvents(controller.signal)
      } catch (cause) {
        if (!live || controller.signal.aborted) return
        setConnectionError(cause instanceof Error ? cause.message : '实时连接暂不可用。')
        setConnectionRecovering(canReconnect(cause))
        if (canReconnect(cause)) timer = setTimeout(() => { if (live) void connect() }, reconnectDelay(failures++))
      }
    }
    void connect()
    return () => { live = false; controller.abort(); if (timer) clearTimeout(timer); unsubscribe() }
  }, [store, currentId, reload,pageVisible])
  function selectWork(target: string) {
    if (pending || writing.current) return
    explicitNew.current=target==='new'
    persist(target); setSelected(target); setInitialText(drafts.current[target] || '')
  }
  const selectWorkRef=useRef(selectWork);selectWorkRef.current=selectWork
  useEffect(()=>{
    if(!sharedNavigation)return
    const select=(event:WindowEventMap['capstone-work-selected'])=>{const detail=event.detail;if(detail?.threadId===currentId)selectWorkRef.current(detail.workId)}
    window.addEventListener('capstone-work-selected',select)
    return()=>window.removeEventListener('capstone-work-selected',select)
  },[currentId,!!sharedNavigation])
  async function create() {
    if (writing.current) return
    writing.current = true; setBusy(true); setError(null)
    try {
      const next = parseWorkSnapshot(await transport.createWorkThread())
      if (!mounted.current||!isWorkspaceActive(transport.workspaceName)) return
      const url = new URL(window.location.href)
      url.searchParams.set('workspace', transport.workspaceName); url.searchParams.set('thread', next.threadId)
      window.history.pushState({}, '', url); onNavigate(next.threadId)
    } catch (cause) { setError(cause instanceof Error ? cause.message : '创建失败，请重试。') }
    finally { writing.current = false; setBusy(false) }
  }
  async function prepareSourceQuestion(view: GridSourceView, question: string) {
    if(writing.current)throw new Error('请等待当前操作完成。')
    writing.current=true;setBusy(true)
    let createdId: string | undefined
    try {
      const next=parseWorkSnapshot(await transport.createSession({session_type:'enterprise-research'}))
      createdId=next.threadId
      if(!mounted.current||!isWorkspaceActive(transport.workspaceName))return
      const material={schema:'capstone-grid-source-observation/1',purpose:'frozen_source_observation',
        source_id:view.page.source_id,view_ref:view.page.view_ref,scope:view.page.scope,
        selection:view.page.selection,source_snapshot:view.page.source_snapshot,provenance:view.page.provenance,
        display_grouping_only:view.page.display_grouping_only,electrical_equivalence_performed:false,
        node_kind_counts:view.nodes.reduce<Record<string,number>>((counts,item)=>{counts[item.kind]=(counts[item.kind]||0)+1;return counts},{}),
        edge_kind_counts:view.edges.reduce<Record<string,number>>((counts,item)=>{counts[item.kind]=(counts[item.kind]||0)+1;return counts},{}),
        total_nodes:view.page.total_nodes,total_edges:view.page.total_edges,complete_view_loaded:view.complete,
        source_gaps:view.page.source_gaps,gaps:view.page.gaps,boundary_object_ids:view.page.boundary_object_ids,
        unresolved_endpoint_count:view.unresolvedEndpoints.length,
        record_sample_only:true,sample_limit_per_kind:50,nodes:view.nodes.slice(0,50),edges:view.edges.slice(0,50),
        limitations:['This source display is not a calculation model.','Record samples cannot establish rankings or full connectivity.']}
      await transport.uploadThreadMaterial(next.threadId,new File([JSON.stringify(material,null,2)],'grid-source-observation.json',{type:'application/json'}))
      if(!mounted.current||!isWorkspaceActive(transport.workspaceName))return
      const text=`${question}\n\n请依据所附 grid-source-observation.json 的冻结来源摘要回答；区分完整视图总数与抽样对象，说明源质量缺口，不推断未提供的潮流或电气连通性。`
      sessionStorage.setItem(`${namespace}.${next.threadId}.work-draft`,JSON.stringify({selected:'new',drafts:{new:text}}))
      const url=new URL(window.location.href);url.searchParams.set('workspace',transport.workspaceName);url.searchParams.set('thread',next.threadId)
      setProductsOpen(false);setResourceView('products')
      window.history.pushState({},'',url);onNavigate(next.threadId)
    } catch(cause) {
      throw new Error(`${cause instanceof Error?cause.message:'源资料准备失败。'}${createdId?` 已创建会话 ${createdId}，可从历史会话继续。`:''}`)
    } finally {writing.current=false;if(mounted.current)setBusy(false)}
  }
  const selectedWork = snapshot?.works.find(work => work.workId === selected)
  const viewingLegacy=nativeChat&&!!selectedWork&&!selectedWork.conversationMode&&!selectedWork.goalMode
  const liveConversation=nativeChat&&!viewingLegacy
  const legacyWorks=nativeChat?snapshot?.works.filter(work=>!work.conversationMode&&!work.goalMode):snapshot?.works
  const active = selectedWork?.status === 'queued' || selectedWork?.status === 'running'
  const currentAttempt=snapshot?.currentAttempt||professional?.currentAttempt
  const currentAttemptEvents = currentAttempt ? store.publicEvents.filter(event =>
    event.attemptId === currentAttempt.attemptId).reverse() : []
  const ownerStart = currentAttemptEvents.find(event => event.eventType === 'attempt_started')?.eventSeq ?? 0
  const contactDelayed = currentAttemptEvents.some(event =>
    event.eventSeq > ownerStart && event.eventType === 'attempt_contact_delayed')
  const nativeOutcome = currentAttemptEvents.find(event =>
    event.eventSeq > ownerStart && event.eventType === 'attempt_native_result_observed')?.payload.status


  const canStop = active && selectedWork.latestAttemptId === currentAttempt?.attemptId
  const queueAvailable=liveConversation&&selectedWork?.instructionQueueAvailable===true
  const concurrentSend=queueAvailable&&active&&!selectedWork?.cancelRequested
  async function openIndependentConversation() {
    if (writing.current || (nativeOutcome !== 'unknown' && nativeOutcome !== 'admitted')) return
    writing.current = true
    setBusy(true)
    setError(null)
    try {
      const sessionType = snapshot?.sessionType === 'enterprise-research' ? 'enterprise-research' : 'general-chat'
      const draft = pendingMessage || missionPending ? '' : drafts.current[selected] || ''
      const next = parseWorkSnapshot(await transport.createSession({session_type:sessionType}))
      if (!mounted.current || !isWorkspaceActive(transport.workspaceName)) return
      if (draft) {
        sessionStorage.setItem(`${namespace}.${next.threadId}.work-draft`,
          JSON.stringify({selected:'new',drafts:{new:draft}}))
      }
      navigateSession(next.threadId)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '无法创建独立会话。')
    } finally {
      writing.current = false
      if (mounted.current) setBusy(false)
    }
  }
  async function dispatch(command: WorkCommand) {
    if ((recovery||viewingLegacy) && !(pending && JSON.stringify(command) === JSON.stringify(pending)) && !(command.kind === 'cancel_work' && canStop && !pending)) throw new Error('此入口只可确认原请求或停止已有执行。')
    if (writing.current) throw new Error('请等待当前操作完成。')
    writing.current = true; setBusy(true); setError(null); setNotice('')
    try {
      const receipt = await store.dispatch(command)
      if (!mounted.current) return
      if (receipt.status === 'rejected') {
        if (receipt.rejection === 'revision_conflict' || receipt.rejection === 'task_state_revision_conflict') await store.refreshWorkSnapshot().catch(() => undefined)
        throw new CommandRejectedError(receipt.rejection === 'product_context_unavailable' ? '引用的制品暂时无法加入本轮资料。指令未执行，请检查引用后重试。' : commandRejectionCopy(receipt.rejection))
      }
      if (receipt.status !== 'accepted') throw new Error('操作结果待确认，请重试原请求。')
      if(command.kind==='queue_instruction'){
        const refs=command.payload.attachment_refs
        if(Array.isArray(refs))setAttachments(files=>files.filter(file=>!refs.includes(file.resource_id)))
        setAcceptedDraft({text:String(command.payload.text),commandId:command.command_id})
      }
      if(command.kind==='send_message'){
        const payload=command.payload as {text:string}&Partial<InputSubmission>
        setAttachments(files=>files.filter(file=>!payload.attachment_refs?.includes(file.resource_id)))
        setCatalogReload(value=>value+1)
        const submission=composerSubmission(payload)
        setAcceptedDraft({text:payload.text,commandId:command.command_id,submission})
      }
      if(command.kind==='inspect_work')setAcceptedDraft({text:String(command.payload.text),commandId:command.command_id})
      if (command.kind === 'work_message' || command.kind === 'revise_goal'||command.kind==='send_message'||command.kind==='queue_instruction'||command.kind==='inspect_work') { drafts.current[selected] = ''; persist(selected) }
      setNotice(command.kind==='queue_instruction'||command.kind==='inspect_work'?'':command.kind==='withdraw_instruction'?'撤回已确认。':command.target.kind==='model_workspace'?'模型选择已更新。':command.kind==='send_message'?'':command.kind === 'start_work' ? '执行请求已接收；排队、执行与结果以实际任务状态为准。' : command.kind === 'cancel_work' ? active ? '停止请求已接收，正在等待实际执行停止。' : '停止请求已确认。' : '任务已保存。保存资料不会自动启动分析。')
      if (command.kind === 'pause_goal') setNotice('目标已暂停。')
      if (command.kind === 'start_goal') setNotice('')
      if (command.kind === 'resume_goal') setNotice('恢复请求已接收。')
      if (command.kind === 'revise_goal_objective') setNotice('目标修订已保存。')
      if (command.kind === 'record_task_decision') setNotice('已记录本轮结果的验收决定。')
      if (command.kind === 'send_message' && activeAlignmentCheckpoint) {
        const sent = command.payload as Partial<InputSubmission> & {source_attempt_id?: string}
        const reply = sent.alignment_response
        if (reply?.remember_card && reply.decisions.length && reply.checkpoint_id === activeAlignmentCheckpoint.checkpoint_id &&
            sent.source_attempt_id === activeAlignmentCheckpoint.source_attempt_id) {
          try {
            await transport.saveAlignmentCard(currentId,buildAlignmentCardCandidate(currentId,activeAlignmentCheckpoint,reply.decisions,reply.note))
          } catch {
            if (mounted.current) setNotice('已接收本次选择。保存口径卡失败。')
          }
        }
      }
      await store.refreshWorkSnapshot().catch(cause => { if (mounted.current) setError(cause.message) })
      if (!mounted.current) return
      if (command.target.kind==='work' && selected === 'new' && typeof receipt.target?.id === 'string' && receipt.target.id !== 'new') {
        const id = receipt.target.id; setSelected(id); setInitialText(drafts.current[id] || ''); persist(id)
      }
    } catch (cause) {
      if (mounted.current) setError(cause instanceof Error ? cause.message : '操作结果待确认，请重试原请求。')
      if (mounted.current && !(cause instanceof CommandRejectedError) && canReconnect(cause)) setReload(value => value + 1)
      throw cause
    } finally { writing.current = false; if (mounted.current) setBusy(false) }
  }
  async function changeModel(kind:'open_model'|'activate_model'|'close_model',payload:Record<string,string>): Promise<boolean> {
    if(!snapshot||!modelWorkspace)throw new Error('请先同步算例目录。')
    try{
      await dispatch(buildModelWorkspaceCommand(currentId,snapshot.runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,modelWorkspace.eventSeq,kind,payload))
      markManualView()
      if(kind==='open_model'||kind==='activate_model'){
        artifactOpened.current=true;setResourceView('model');setProductsOpen(true)
        if(store.state.snapshot)store.viewGridPage(store.state.snapshot.activeGridPageId)
      }
      return true
    }
    catch{/* dispatch retains the error and exact request for recovery. */ return false}
  }
  async function submitMission(text:string,submission?:InputSubmission){
    if(!liveConversation||((active||currentAttempt)&&!missionPending?.command)||recovery)throw new MessageNotSentError('请在当前执行结束后，使用 /mission 创建 Mission。草稿保留。')
    if(attachmentsLoading)throw new MessageNotSentError('正在确认附件，请稍后发送。')
    if(writing.current)throw new MessageNotSentError('请等待当前请求完成。')
    let operation=missionPending
    if(!operation){
      const objective=missionObjectiveFromInput(text)
      if(!objective)throw new MessageNotSentError('请在 /mission 后描述你想完成的事情；暂时不需要任务清单。')
      operation={text,body:{schema:'capstone-control-mission-create/1',operation_id:`op_${commandKey()}`,objective,origin:{thread_id:currentId,...(selectedWork?{work_id:selectedWork.workId}:{})}},submission:{...(submission||{input:{kind:'text',text},context_selection:{include_refs:[],exclude_refs:[]}}),attachment_refs:attachments.map(file=>file.resource_id)}}
    }
    try{
      rememberMission(operation)
      writing.current=true;setBusy(true);setError(null)
      const mission=await transport.createMission(operation.body).catch(cause=>{
        const detail=cause instanceof ThreadTransportError&&cause.status===409&&cause.body&&typeof cause.body==='object'&&'detail' in cause.body?cause.body.detail:undefined
        if(detail&&typeof detail==='object'&&'code' in detail&&detail.code==='mission_already_active'){
          rememberMission(undefined)
          throw new Error('当前对话已有进行中的 Mission，请继续当前任务或新建对话。')
        }
        throw cause
      })
      await store.refreshWorkSnapshot()
      const fresh=store.state.workSnapshot
      if(!fresh?.missionRefs?.some(ref=>ref.missionId===mission.missionId))throw new Error('Mission 已创建，来源关联尚待确认。请重试原请求。')
      if(!operation.command){
        operation={...operation,command:buildSendMessageCommand(currentId,fresh.runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,selected, fresh.works.find(work=>work.workId===selected)?.revision||0,operation.text,operation.submission)}
        rememberMission(operation)
      }
    }catch(cause){setError(cause instanceof Error?cause.message:'Mission 创建结果待确认。');throw new MessageNotSentError(cause instanceof Error?cause.message:'Mission 创建结果待确认。')}
    finally{writing.current=false;setBusy(false)}
    try{await dispatch(operation.command!);rememberMission(undefined)}catch(cause){if(cause instanceof CommandRejectedError)rememberMission({...operation,command:undefined});throw new MessageNotSentError(cause instanceof Error?cause.message:'规划请求结果待确认。请重试原请求。')}
  }
  async function sendToWork(text: string, submission: InputSubmission | undefined, sendInstruction: boolean,
                            sourceAttemptIdOverride?: string, source?: TaskHandoff) {
    const freshSnapshot=store.state.workSnapshot??snapshot
    const freshWork=freshSnapshot?.works.find(work=>work.workId===selected)??selectedWork
    const runId = freshSnapshot?.runId ?? professional?.run.runId
    if (!runId) throw new MessageNotSentError('请先连接会话。')
    const resolvedSourceAttemptId=sourceAttemptIdOverride??(submission?.alignment_response&&activeAlignmentCheckpoint?.checkpoint_id===submission.alignment_response.checkpoint_id?activeAlignmentCheckpoint.source_attempt_id:processReference?.threadId===currentId?processReference.attemptId:undefined)
    try {
      await dispatch(pendingMessage || (sendInstruction?buildSendMessageCommand(currentId,runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,selected,freshWork?.revision||0,text,submission,resolvedSourceAttemptId,source):buildWorkCommand(currentId, runId, `cmd_${commandKey()}`, `idem_${commandKey()}`, selected, freshWork?.revision || 0, text,'work_message',submission?.context_product_refs)))
    } catch (cause) { throw new MessageNotSentError(cause instanceof Error ? cause.message : '保存结果待确认。') }
  }
  async function send(text: string,submission?:InputSubmission,sourceAttemptIdOverride?:string) {
    if (submission?.work_mode === 'answer_only' || (pending?.kind === 'send_message' && pending.payload.work_mode === 'answer_only')) {
      // A text question cannot become a slash command, workspace change or
      // steering input on an existing tool-enabled attempt.
      if (!nativeChat || active || concurrentSend || selectedWork?.goalMode || processReference ||
          attachments.length || attachmentsLoading || sourceAttemptIdOverride || missionPending ||
          pending && (pending.kind !== 'send_message' || pending.payload.work_mode !== 'answer_only' || pending.payload.text !== text))
        throw new MessageNotSentError('工具已禁用，请移除附件和执行引用，等会话空闲后发送。')
      return sendToWork(text, submission, true)
    }
    if(submission?.alignment_response && pendingMessage){
      const previous = pendingMessage.payload as Partial<InputSubmission> & {source_attempt_id?: string}
      if(pendingMessage.kind !== 'send_message' || previous.source_attempt_id !== activeAlignmentCheckpoint?.source_attempt_id ||
         JSON.stringify(previous.alignment_response) !== JSON.stringify(submission.alignment_response))
        throw new MessageNotSentError('上次发送的结果尚未确认，请先重试原请求。')
    }
    try{
      if(isProgressQuery(text)){
        if(!snapshot||!selectedWork)throw new Error('请先选择要查看的任务。')
        if(attachments.length||attachmentsLoading||processReference||submission?.input.kind==='skill_invocation'||submission?.alignment_response)
          throw new Error('进度查询只读取当前状态。请保留附件或引用，另行发送。')
        if(pending&&(pending.kind!=='inspect_work'||pending.payload.text!==text))
          throw new Error('请先确认上次发送的结果。')
        await dispatch(pending??{schema:'capstone-command/2',thread_id:currentId,run_id:snapshot.runId,
          command_id:`cmd_${commandKey()}`,idempotency_key:`idem_${commandKey()}`,kind:'inspect_work',
          target:{kind:'work',id:selectedWork.workId,expected_revision:selectedWork.revision},payload:{text}})
        return
      }
      const start=/^\/debug\s+([\s\S]+)$/.exec(text)
      if(start&&!/^(status|stop|close|report|compare|replay)(?:\s|$)/.test(start[1].trim())){
        if(!snapshot||concurrentSend)throw new Error('请在会话空闲时发起调查。')
        if(pending)throw new Error('请先结算待确认的会话指令。')
        debugGeneration.current++
        const objective=start[1].trim()
        let request=debugRequest.current
        if(!request||request.thread!==currentId||request.objective!==objective){
          request={thread:currentId,objective,key:commandKey()}
          debugRequest.current=request
        }
        let report: DebugProgressReport | undefined
        const updateDebugActivity = (message: string, completed = false, interrupted = false) => {
          if (debugRequest.current === request) setDebugActivity({thread:currentId,text:message,objective,completed,report,interrupted})
        }
        revealDebugCard.current = true
        updateDebugActivity('正在登记调查…')
        try {
          const investigationId=await transport.startDebugInvestigation(currentId,objective,request.key)
          const diagnosis = await transport.runDebugDiagnosis(currentId, investigationId, (message, history) => {
            report = history
            updateDebugActivity(message)
          })
          if (debugRequest.current === request) {
            updateDebugActivity(diagnosis, true)
            setDebugFinding(diagnosis)
            debugRequest.current=null
          }
        } catch (error) {
          updateDebugActivity(error instanceof Error ? error.message : '诊断执行失败。', false, true)
        }
        return
      }
      if(/^\/debug\s+status\s*$/.test(text)){
        const status=await transport.debugStatus(currentId)
        setDebugFinding(status.finding)
        const phases: Record<string,string> = {queued:'排队中', running:'执行中', completed:'已完成',
          failed:'失败', cancelled:'已停止', unknown:'结果未知'}
        const phase = phases[status.diagnosisStatus ?? ''] ?? '待执行'
        setNotice(status.objective?`最近登记的调查（${phase}） ${status.objective} ${status.finding}`:'当前会话尚未登记调查。')
        return
      }
      if (/^\/debug\s+stop\s*$/.test(text)) {
        const {investigationId} = await transport.debugStatus(currentId)
        if (!investigationId) throw new Error('当前会话尚无调查。')
        const result = await transport.stopDebugDiagnosis(currentId, investigationId)
        setNotice(result.status === 'cancelled' ? '已停止诊断。' : '诊断状态：' + result.status)
        return
      }
      if (/^\/debug(?:\s|$)/.test(text)) {
        throw new Error('请输入 /debug 和调查问题，或使用 /debug status、/debug stop。')
      }
      if(pendingGoalControl){
        await dispatch(pendingGoalControl)
        if(pendingGoalControl.kind==='start_goal'){
          setResourceView('task-plan')
          setProductsOpen(true)
        }
        return
      }
      const control=!pending?goalControlFromInput(text):null
      if(control){
        if(!snapshot||!selectedWork?.goalMode)throw new Error('当前会话没有可操作的持续目标。')
        if(attachments.length||attachmentsLoading||processReference||submission?.input.kind==='skill_invocation'){
          throw new Error('请移除附件、执行引用或技能，再发送目标控制命令。')
        }
        await dispatch(goalCommand(currentId,snapshot.runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,
          selectedWork.workId,selectedWork.revision,control.kind,control.payload))
        return
      }
    }catch(cause){throw new MessageNotSentError(cause instanceof Error?cause.message:'目标控制请求待确认。')}
    const pendingTakeover=pending?.kind==='reserve_instruction_takeover'||pending?.kind==='takeover_instruction'||pending?.kind==='continue_instruction_takeover'?pending:undefined
    try{
      const source=pendingTakeover?null:takeoverInstruction(text)
      const received=takeover&&(!snapshot?.works.some(work=>work.conversationMode)||instructionTakeoverActive(takeover.phase))?takeover:null
      if(pendingTakeover||source||received){
        if(!snapshot||recovery||attachments.length||attachmentsLoading||processReference||submission?.input.kind==='skill_invocation'){
          throw new Error('接管仅支持文本指令，请移除附件、引用或技能。')
        }
        const cmd=pendingTakeover??buildInstructionTakeoverCommand(currentId,snapshot.runId,
          `cmd_${commandKey()}`,`idem_${commandKey()}`,
          source?'reserve_instruction_takeover':instructionTakeoverActive(received!.phase)?'takeover_instruction':'continue_instruction_takeover',
          source??received!.source,source?undefined:text)
        await dispatch(cmd)
        setTakeoverReload(n=>n+1)
        return
      }
    }catch(cause){throw new MessageNotSentError(cause instanceof Error?cause.message:'接管请求待确认。')}

    if((missionPending||missionObjectiveFromInput(text)!==null)&&(!pendingMessage||missionPending))return submitMission(text,submission)

    let handoff
    try { handoff = pendingMessage ? null : handoffInstruction(text) }
    catch (cause) { throw new MessageNotSentError(cause instanceof Error ? cause.message : '续作引用无效。') }
    if (handoff) {
      if (concurrentSend || processReference || submission?.input.kind === 'skill_invocation')
        throw new MessageNotSentError('请在会话空闲时发送续作指令，并移除另选的执行记录或技能。')
      text = handoff.text
      if (submission) submission = {...submission,input:{kind:'text',text}}
    }
    if(pendingMessage?.kind==='queue_instruction'){
      try{await dispatch(pendingMessage);return}catch(cause){throw new MessageNotSentError(cause instanceof Error?cause.message:'发送结果待确认。')}
    }
    if(concurrentSend&&selectedWork&&snapshot){
      if(attachmentsLoading||processReference||submission?.input.kind==='skill_invocation'||submission?.resource_profile||submission?.context_selection.include_refs.length||submission?.context_selection.exclude_refs.length||submission?.context_product_refs?.length||submission?.material_refs?.length||submission?.excluded_session_skills?.length){
        throw new MessageNotSentError('执行中可补充文字和已上传附件。请确认附件上传完成，或等待执行结束后发送引用或技能；草稿保留。')
      }
      try{
        await dispatch({schema:'capstone-command/2',thread_id:currentId,run_id:snapshot.runId,command_id:`cmd_${commandKey()}`,idempotency_key:`idem_${commandKey()}`,kind:'queue_instruction',target:{kind:'work',id:selectedWork.workId,expected_revision:selectedWork.revision},payload:{text,...(attachments.length?{attachment_refs:attachments.map(file=>file.resource_id)}:{})}})
        return
      }catch(cause){throw new MessageNotSentError(cause instanceof Error?cause.message:'发送结果待确认。')}
    }
    const objective=handoff ? null : goalObjectiveFromInput(text)
    if(objective!==null){
      if(!objective)throw new MessageNotSentError('请在 /goal 后写明目标。')
      if(attachments.length||attachmentsLoading||processReference||submission?.input.kind==='skill_invocation'){
        throw new MessageNotSentError('请移除附件、执行引用或技能，再发送目标指令。')
      }
      try {
        if(pendingMessage?.kind==='work_message')await dispatch(pendingMessage)
        await submitGoalControl('start_goal',{
          objective,max_attempts:8,deadline_at:new Date(Date.now()+3600000).toISOString(),
        })
      } catch(cause) {
        throw new MessageNotSentError(cause instanceof Error?cause.message:'目标规划请求待确认。')
      }
      setResourceView('task-plan')
      setProductsOpen(true)
      return
    }
    const sendInstruction=nativeChat||!!selectedWork?.goalMode||!!handoff
    if(!pendingMessage&&!concurrentSend&&!handoff&&!submission?.resource_profile&&!submission?.alignment_response&&modelWorkspace&&projection.catalog){
      const parsedControl=parseModelControl(text)
      const control=parsedControl&&(
        parsedControl.openedOnly||parsedControl.kind==='close_model'||
        resolveThreadModelReference(projection.catalog,parsedControl.reference).kind!=='unknown'
      )?parsedControl:null
      if(control){
        const openedCatalog={...projection.catalog,models:modelWorkspace.models.map(model=>({...model,
          authorityModelRef:model.authorityModelRef||model.modelId,diagramProviderId:model.diagramProviderId||model.implementationFamily}))}
        const openedResolution=resolveThreadModelReference(openedCatalog,control.reference)
        const opened=openedResolution.kind==='resolved'?modelWorkspace.models.filter(entry=>entry.modelId===openedResolution.model.modelId):[]
        let kind:'open_model'|'activate_model'|'close_model'=control.kind
        let payload:Record<string,string>
        if(openedResolution.kind==='ambiguous'||opened.length>1){
          throw new MessageNotSentError('已打开算例名称不唯一，请从电网算例目录选择。')
        }
        if(control.openedOnly||kind==='close_model'||opened.length){
          if(!opened.length){
            throw new MessageNotSentError('这个算例尚未在当前会话中打开，请从电网算例目录选择或先打开它。')
          }
          kind=kind==='close_model'?kind:'activate_model'
          payload={entry_id:opened[0].entryId}
        }else{
          const resolution=resolveThreadModelReference(projection.catalog,control.reference)
          if(resolution.kind!=='resolved'){
            throw new MessageNotSentError(resolution.kind==='ambiguous'?'算例名称不唯一，请从电网算例目录选择。':'未找到这个注册算例，请从电网算例目录选择。')
          }
          if(resolution.model.available===false){
            throw new MessageNotSentError(`${resolution.model.displayName}：${modelUnavailableCopy(resolution.model.unavailableReason)}。`)
          }
          kind='open_model'
          payload={model_id:resolution.model.modelId}
        }
        const changed=await changeModel(kind,payload)
        if(!changed)throw new MessageNotSentError('算例操作未完成，请重试。')
        if(!control.task)return
        text=control.task
        if(submission)submission={...submission,input:{...submission.input,text}}
      }
    }
    if(sendInstruction&&!pendingMessage){
      if(attachmentsLoading)throw new MessageNotSentError('正在确认待发送附件，请稍后发送。')
      submission={...(submission||{input:{kind:'text',text},context_selection:{include_refs:[],exclude_refs:[]}}),attachment_refs:attachments.map(file=>file.resource_id)}
    }
    return sendToWork(text, submission, sendInstruction, sourceAttemptIdOverride, handoff?.source)
  }
  const handoffAvailable = selectedWork?.taskStateRevision && !['queued','running'].includes(selectedWork.status)
  const activeTakeoverSource=selectedWork?.conversationMode&&!selectedWork.goalMode&&snapshot?.currentAttempt?.workId===selectedWork.workId
    &&instructionTakeoverActive(snapshot.currentAttempt.phase)?selectedWork:null
  async function copyTakeover(){
    if(!activeTakeoverSource||!currentAttempt)return
    try{
      await navigator.clipboard.writeText(`/takeover-from ${[currentId,activeTakeoverSource.workId,activeTakeoverSource.revision,currentAttempt.attemptId].join('/')}`)
      setNotice('已复制接管引用。请在另一会话粘贴并发送。')
    }catch{setNotice('浏览器未能复制接管引用。')}
  }
  async function copyHandoff(missionId?:string, missionRevision?:number) {
    if (!handoffAvailable || !selectedWork) return
    const source = [currentId,selectedWork.workId,selectedWork.revision,selectedWork.taskStateRevision]
    if (missionId && missionRevision) source.push(missionId,missionRevision)
    try {
      await navigator.clipboard.writeText(`/continue-from ${source.join('/')}`)
      setNotice('已复制续作引用。请粘贴到另一会话，在下一行写新指令。')
    } catch {
      setNotice('浏览器未能复制续作引用。')
    }
  }
  async function start() {
    if (!selectedWork || !snapshot || ((recovery||nativeChat) && pending?.kind !== 'start_work')) return
    try {
      await dispatch(pending?.kind === 'start_work' ? pending : buildStartWorkCommand(currentId, snapshot.runId, `cmd_${commandKey()}`, `idem_${commandKey()}`, selectedWork.workId, selectedWork.revision))
    } catch { /* The shared store retains uncertain requests for explicit retry. */ }
  }
  async function cancel() {
    if (!selectedWork || !snapshot || (pending?.kind !== 'cancel_work' && !canStop)) return
    try {
      await dispatch(pending?.kind === 'cancel_work' ? pending : buildCancelWorkCommand(currentId, snapshot.runId, `cmd_${commandKey()}`, `idem_${commandKey()}`, selectedWork.workId, selectedWork.revision))
    } catch { /* The original cancel request remains recoverable through the shared command store. */ }
  }
  async function recoverLegacyCommand() {
    if (!pendingCommand || pendingCommand.schema !== 'capstone-command/1' || writing.current) return
    writing.current = true; setBusy(true)
    try {
      const receipt = await store.dispatch(pendingCommand)
      if (!mounted.current) return
      if (receipt.status === 'pending') {
        setNotice('原请求仍在处理中，请稍后再核对。')
        return
      }
      setNotice(receipt.status === 'rejected' ? '原对话请求未获接收，请核对历史记录。' : '原对话请求已确认。')
      await store.refreshWorkSnapshot()
    } catch (cause) {
      if (mounted.current) { setError(cause instanceof Error ? cause.message : '原请求结果待确认。'); if (canReconnect(cause)) setReload(value => value + 1) }
    } finally { writing.current = false; if (mounted.current) setBusy(false) }
  }
  const sessionEvents=useMemo(()=>store.conversationEvents,[store,projection])
  const historyComplete=store.conversationHistoryReady
  const instructionScopes=useMemo(()=>instructionProductScopesFromEvents(sessionEvents,historyComplete),[sessionEvents,historyComplete])
  const instructionProductScope=storedInstructionProductScope&&(instructionScopes.get(storedInstructionProductScope.attemptId)??storedInstructionProductScope)
  const thinkingPreviews=useMemo(()=>store.thinkingPreviews,[store,projection])
  const selectedAttemptEvents = store.conversationAttemptEvents
  const conversation = useMemo(()=>projectWorkConversation(sessionEvents, selectedWork, snapshot?.works, !snapshot,thinkingPreviews,selectedAttemptEvents),
    [sessionEvents,selectedWork,snapshot?.works,snapshot,thinkingPreviews,selectedAttemptEvents])
  const latestAcceptedInstruction=useMemo(()=>store.publicEvents.reduce<EventEnvelope|undefined>((latest,event)=>
    event.eventType==='command_accepted'&&event.attemptId&&['send_message','send_auto','send_ordinary','send_professional'].includes(String(event.payload.kind))&&(!latest||event.eventSeq>latest.eventSeq)?event:latest,undefined),[store,projection])
  const activeAlignmentCheckpoint=useMemo<AlignmentCheckpointPayload|undefined>(()=>{
    if(active)return undefined
    const last=conversation.messages.at(-1)
    if(!last||last.role!=='assistant'||last.status?.type!=='complete')return undefined
    const text=typeof last.content==='string'?last.content:Array.isArray(last.content)?last.content.map(part=>part&&typeof part==='object'&&'text' in part&&typeof part.text==='string'?part.text:'').join(''):''
    return pendingCheckpoint(text,last.metadata?.custom?.attemptId,conversation.events)
  },[active,conversation.messages,conversation.events])
  const respondToAlignmentCheckpoint=useCallback(async(payload:AlignmentCheckpointPayload,decisions:AlignmentResponseDecision[],note:string|undefined,remember:boolean)=>{
    if(!activeAlignmentCheckpoint || payload.checkpoint_id!==activeAlignmentCheckpoint.checkpoint_id ||
       payload.source_attempt_id!==activeAlignmentCheckpoint.source_attempt_id)
      throw new MessageNotSentError('确认点已变更，请查看最新回复。')
    const text=buildAlignmentReplyText(decisions,note)
    await send(text,{
      input:{kind:'text',text},
      context_selection:observedInputDraft?.context??{include_refs:[],exclude_refs:[]},
      work_mode:'aligned',
      alignment_response:{
        checkpoint_id:payload.checkpoint_id,
        decisions,
        ...(note?.trim()?{note:note.trim().slice(0,300)}:{}),
        remember_card:remember,
      },
      ...(observedInputDraft?.llm_profile_id?{llm_profile_id:observedInputDraft.llm_profile_id}:{}),
      ...(observedInputDraft?.material_refs?{material_refs:observedInputDraft.material_refs}:{}),
    },payload.source_attempt_id)
  },[activeAlignmentCheckpoint,observedInputDraft,send])
  const declaredAttemptId=selectedWork?.latestAttemptId||currentAttempt?.attemptId
  const latestInstructionAttempt=latestAcceptedInstruction&&(!declaredAttemptId||latestAcceptedInstruction.eventSeq>(snapshot?.lastEventSeq??0))?latestAcceptedInstruction.attemptId:declaredAttemptId
  const viewProposal=useMemo(()=>selectThreadViewProposal({events:store.publicEvents,networkTasks:store.networkTasks,attemptId:latestInstructionAttempt,currentContext:professional?.activeModelContext}),[store,projection,latestInstructionAttempt,professional?.activeModelContext])
  // Reconstruct associations from admitted events, including loaded history.
  // Selecting a saved presentation never dispatches a business command.
  const instructionViews=useMemo(()=>{
    const events=store.publicEvents
    const tasks=store.networkTasks
    const attempts=new Set(events.map(event=>event.attemptId).filter((id):id is string=>!!id))
    const completed=new Map(store.conversationEvents.filter(event=>event.eventType==='attempt_completed')
      .map(event=>[event.attemptId,event]))
    const contexts=new Map(tasks.map(task=>[task.attemptId,task.context]))
    return new Map([...attempts].flatMap(attemptId=>{
      const terminal=completed.get(attemptId)
      const candidate=contexts.get(attemptId)
      const context=candidate&&candidate.id===terminal?.modelContextId
        &&candidate.selectionRevision===terminal.selectionRevision?candidate:professional?.activeModelContext
      const proposal=selectThreadViewProposal({events,networkTasks:tasks,attemptId,currentContext:context})
      return proposal?[[attemptId,proposal] as const]:[]
    }))
  },[store,projection,professional?.activeModelContext])
  const instructionModelPages=useMemo(()=>{
    if(!sharedNavigation?.enterprise)return new Map<string,string>()
    const attempts=new Set(store.publicEvents.flatMap(event=>event.attemptId&&event.eventType==='attempt_completed'?[event.attemptId]:[]))
    return new Map([...attempts].flatMap(attemptId=>{
      const pageId=selectInstructionModelPage(store.publicEvents,projection.gridPages,attemptId)
      return pageId?[[attemptId,pageId] as const]:[]
    }))
  },[store,projection,sharedNavigation?.enterprise])
  const taskDiagramSources=useMemo(()=>{
    return new Map(store.conversationEvents.flatMap(event=>
      event.visibility==='public'&&event.eventType==='attempt_completed'&&!event.modelContextId&&event.attemptId&&
      Array.isArray(event.payload.authority_references)&&event.payload.authority_references.length>0
        ?[[event.attemptId,{eventSeq:event.eventSeq,refs:[event.payload.result_refs,event.payload.evidence_refs]
          .flatMap(refs=>Array.isArray(refs)?refs.filter((ref):ref is string=>typeof ref==='string'):[]),
          receipts:event.payload.authority_references}] as const]:[]))
  },[store,projection])
  const taskDiagrams=useMemo(()=>{
    const diagrams=new Map<string,unknown>()
    const views=new Map<string,NonNullable<ReturnType<typeof parseNetworkView>>>()
    for(const event of store.conversationEvents){
      const attemptId=event.attemptId
      if(event.visibility!=='public'||!attemptId||event.modelContextId)continue
      const source=taskDiagramSources.get(attemptId)
      if(!source)continue
      if(event.eventType==='network_diagram')diagrams.set(attemptId,event.payload.diagram)
      if(event.eventType==='network_layer'){
        if(event.payload.projection_version!==2&&source.receipts.some(receipt=>
          receipt?.capability_id==='result.dataset.query')&&source.receipts.some(receipt=>
          receipt?.capability_id==='result.branches.rank'))continue
        const view=parseNetworkView({schema:'capstone-network-view/2.0',ordinal:1,
          diagram:diagrams.get(attemptId),layer:event.payload.layer},1,source.refs)
        if(view)views.set(attemptId,view)
      }
    }
    return views
  },[store,projection,taskDiagramSources])
  const shownDiagram=shownTaskDiagram?(taskDiagrams.get(shownTaskDiagram)??
    (restoredTaskDiagram?.threadId===currentId&&restoredTaskDiagram.attemptId===shownTaskDiagram?restoredTaskDiagram.view:undefined)):undefined
  useEffect(()=>()=>{diagramRequest.current?.abort();historicalDiagrams.current.clear()},[currentId])
  function openTaskDiagram(attemptId:string){
    setShownTaskDiagram(attemptId)
    setTaskViewRequest(value=>value+1)
    setResourceView('task-diagram')
    setProductsOpen(true)
  }
  function showInstructionNetwork(attemptId:string){
    diagramRequest.current?.abort()
    const proposal=instructionViews.get(attemptId)
    const showView=(view:NonNullable<ReturnType<typeof parseNetworkView>>)=>{
      setRestoredTaskDiagram({threadId:currentId,attemptId,view})
      setTaskDiagramLoad(undefined)
      markManualView()
      openTaskDiagram(attemptId)
    }
    if(proposal?.kind==='model'){
      showView(proposal.view)
      return
    }
    const modelPage=instructionModelPages.get(attemptId)
    if(proposal?.kind!=='source'&&!modelPage){
      const source=taskDiagramSources.get(attemptId)
      if(!source)return
      const cacheKey=`${currentId}:${attemptId}`
      const saved=taskDiagrams.get(attemptId)??historicalDiagrams.current.get(cacheKey)
      if(saved){
        showView(saved)
        return
      }
      markManualView()
      setTaskDiagramLoad('loading')
      openTaskDiagram(attemptId)
      const request=new AbortController()
      diagramRequest.current=request
      void transport.readTaskDiagram(currentId,attemptId,request.signal).then(value=>{
        if(request.signal.aborted)return
        const view=parseNetworkView(value,1,source.refs)
        if(!view)throw new Error('模型拓扑无法验证')
        const cache=historicalDiagrams.current
        cache.set(cacheKey,view)
        if(cache.size>8)cache.delete(cache.keys().next().value!)
        setRestoredTaskDiagram({threadId:currentId,attemptId,view})
        setTaskDiagramLoad(undefined)
      }).catch(()=>{if(!request.signal.aborted)setTaskDiagramLoad('unavailable')})
      return
    }
    markManualView()
    if(proposal?.kind==='source'){
      saveInstructionView({...instructionViewRef.current,requestedSource:proposal.request,requestNonce:instructionViewRef.current.requestNonce+1})
      setResourceView('source-topology')
    }else if(modelPage){
      store.viewGridPage(modelPage);setResourceView('model')
    }
    setProductsOpen(true)
  }
  function markManualView(){
    saveInstructionView({...instructionViewRef.current,attemptId:latestInstructionAttempt??null,manual:true,automatic:null})
    artifactOpened.current=true
  }
  function selectResourceView(id:string){
    if(id==='instruction-context')setContextLens(resolveContextEntryLens('tab'))
    markManualView();setResourceView(id);setProductsOpen(true)
  }
  function browseElectricalModels(){
    markManualView()
    saveInstructionView({...instructionViewRef.current,requestedSource:undefined,requestNonce:instructionViewRef.current.requestNonce+1})
  }
  const readingGatewayMap=productsOpen&&resourceView==='gateway-map'
  function setResourcePanelOpen(open:boolean){markManualView();setProductsOpen(open)}
  useEffect(()=>{
    if(readingGatewayMap||!liveConversation||!latestInstructionAttempt)return
    let state=instructionViewRef.current
    if(state.attemptId!==latestInstructionAttempt){
      // Refresh can first replay an older history page. It is not a new instruction.
      if(latestAcceptedInstruction&&latestAcceptedInstruction.eventSeq<=state.appliedSeq)return
      // Reading and background model downloads outlive one agent instruction.
      // Reset proposal ownership without closing the user's current resource.
      state={...state,attemptId:latestInstructionAttempt,manual:state.attemptId===null&&state.manual,appliedSeq:0,automatic:null}
      setRequestedProduct(undefined)
      saveInstructionView(state)
    }
    const completed=taskDiagramSources.get(latestInstructionAttempt)
    const terminalSeq=viewProposal?store.publicEvents.find(event=>
      event.attemptId===latestInstructionAttempt&&event.eventType==='attempt_completed')?.eventSeq:undefined
    const readySeq=completed&&taskDiagrams.has(latestInstructionAttempt)?completed.eventSeq:terminalSeq
    if(client.supportsProductIndex&&readySeq&&readySeq>state.appliedSeq){
      diagramRequest.current?.abort()
      if(viewProposal?.kind==='source'){
        const identical=state.automatic==='source'&&JSON.stringify(state.requestedSource)===JSON.stringify(viewProposal.request)
        saveInstructionView({...state,appliedSeq:readySeq,automatic:'source',manual:false,
          requestedSource:viewProposal.request,requestNonce:state.requestNonce+(identical?0:1)})
        setResourceView('source-topology')
        setProductsOpen(true)
      }else{
        if(viewProposal?.kind==='model')
          setRestoredTaskDiagram({threadId:currentId,attemptId:latestInstructionAttempt,view:viewProposal.view})
        saveInstructionView({...state,appliedSeq:readySeq,automatic:'task-diagram',manual:false})
        setTaskDiagramLoad(undefined)
        openTaskDiagram(latestInstructionAttempt)
      }
      artifactOpened.current=true
      return
    }
    if(state.manual||state.automatic==='products'||state.automatic==='task-diagram'||!viewProposal||viewProposal.eventSeq<=state.appliedSeq)return
    if(viewProposal.kind==='source'){
      const identical=state.automatic==='source'&&JSON.stringify(state.requestedSource)===JSON.stringify(viewProposal.request)
      saveInstructionView({...state,appliedSeq:viewProposal.eventSeq,automatic:'source',requestedSource:viewProposal.request,requestNonce:state.requestNonce+(identical?0:1)})
      setResourceView('source-topology')
    }else{
      saveInstructionView({...state,appliedSeq:viewProposal.eventSeq,automatic:'model'})
      store.viewGridPage(viewProposal.pageId);setResourceView('model')
    }
    artifactOpened.current=true;setProductsOpen(true)
  },[readingGatewayMap,liveConversation,latestInstructionAttempt,latestAcceptedInstruction,viewProposal,taskDiagrams,taskDiagramSources,store,saveInstructionView,client.supportsProductIndex,currentId])
  const requestedSourceView=parseThreadDisplayRequest(instructionView.requestedSource)??undefined
  const contextEvents=selectedAttemptEvents.length
    ? [...new Map([...selectedAttemptEvents,...sessionEvents].map(event=>[event.eventSeq,event])).values()]
    : sessionEvents
  const contexts=projectInstructionContexts(contextEvents)
  const latestContext=contexts.filter(row=>row.kind==='main').at(-1)
  const contextAttempts=new Set(contexts.map(row=>row.attemptId))
  function openHistoryDetails(attemptId: string) {
    void store.loadConversationAttemptDetails(attemptId).catch(cause => {
      rethrowDebugCapacity(cause)
      if (mounted.current) setNotice('执行明细暂时无法读取，可重新打开执行过程。')
    })
  }
  function openContext(attempt?:string,id?:string) {
    if (attempt) openHistoryDetails(attempt)
    setRequestedContext(id?{id,nonce:Date.now()}:undefined)
    setContextAttempt(attempt)
    setContextLens(resolveContextEntryLens(attempt||id?'trace_icon':'composer_indicator'))
    markManualView()
    setResourceView('instruction-context')
    setProductsOpen(true)
  }
  const nativeFiles=projectNativeArtifacts(conversation.events)
  const attemptLabels=Object.fromEntries(sessionEvents.filter(event=>event.eventType==='command_accepted'&&event.attemptId).flatMap(event=>{
    const nested=event.payload.payload as Record<string,unknown>|undefined
    const text=typeof event.payload.text==='string'?event.payload.text:typeof nested?.text==='string'?nested.text:undefined
    return text?[[event.attemptId!,`${new Date(event.occurredAt).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})} · ${text}`]]:[]
  }))
  const nativeAttemptIds=[...new Set([...nativeFiles.map(file=>file.attempt_id),...conversation.events.filter(event=>event.attemptId&&!event.modelContextId).map(event=>event.attemptId!),...(selectedWork?.conversationMode&&selectedWork.latestAttemptId?[selectedWork.latestAttemptId]:[])])]
  const autoProductScope=useSessionViewRef<string|undefined>('products.auto-scope',undefined)
  useEffect(()=>{
    const attempt=selectedWork?.status==='running'?selectedWork.latestAttemptId:undefined
    if(!attempt||autoProductScope.current===attempt)return
    const scope=instructionScopes.get(attempt)
    if(!scope)return
    autoProductScope.current=attempt
    if(readingGatewayMap||instructionViewRef.current.manual)return
    setInstructionProductScope(scope);setRequestedProduct(undefined);setRequestedArtifact(undefined)
    saveInstructionView({...instructionViewRef.current,attemptId:attempt,manual:false,automatic:'products'})
    setResourceView(client.supportsProductIndex?'products':'native-files')
  },[readingGatewayMap,selectedWork?.status,selectedWork?.latestAttemptId,instructionScopes,currentId])
  function openArtifact(file:NativeArtifact,manual=true) {
    if(manual){markManualView();setInstructionProductScope(undefined)}
    artifactOpened.current=true
    setRequestedArtifact({attemptId:file.attempt_id,artifactId:file.artifact_id,nonce:Date.now()})
    setRequestedProduct({origin:'native_file',attemptId:file.attempt_id,artifactId:file.artifact_id,workId:file.work_id,nonce:Date.now()});setResourceView(client.supportsProductIndex?'products':'native-files');setProductsOpen(true)
  }
  useEffect(()=>{
    // The completed index ranks the final primary set. An early publication may
    // be a CSV; passing it as a request would pin it like a manual selection.
    if(client.supportsProductIndex||!nativeChat||artifactOpened.current||artifactBaseline.current===null)return
    const newFiles=projectNativeArtifacts(conversation.events.filter(event=>event.eventSeq>artifactBaseline.current!))
    const primary=newFiles.find(file=>file.presentation_role==='primary')
    if(primary)openArtifact(primary,false)
  },[client.supportsProductIndex,nativeChat,projection.eventSeq,selected])
  async function locateInstruction(attemptId:string,keepPanel=false) {
    const generation=++locationGeneration.current
    instructionRead.current?.abort()
    const controller=new AbortController()
    instructionRead.current=controller
    const active=()=>mounted.current&&!controller.signal.aborted&&generation===locationGeneration.current
    setLocatingInstruction(true)
    try{
      let admission=await store.revealInstruction(attemptId,controller.signal)
      if(!client.supportsAttemptRecords){
        for(let page=0;!admission&&active()&&store.state.hasOlderHistory&&page<applicationCapacity('artifact_initial_pages');page++){
          await store.loadOlderHistory()
          admission=await store.revealInstruction(attemptId,controller.signal)
        }
      }
      if(!active())return
      if(!admission){setNotice('原指令暂未找到。');return}
      const workId=admission.payload.work_id
      if(typeof workId==='string'&&workId!==selected&&snapshot?.works.some(work=>work.workId===workId))selectWork(workId)
      markManualView()
      setInstructionLocation({attemptId,nonce:generation})
      if(!keepPanel)setProductsOpen(false)
      return true
    }catch(cause){if(active()){rethrowDebugCapacity(cause);setError('原指令暂时无法定位，请重试。')}}
    finally{if(active())setLocatingInstruction(false)}
  }
  const startReason = selectedWork?.startUnavailableReason || selectedWork?.blockedReason
  const terminalRevision=Math.max(0,...store.publicEvents.filter(event=>['attempt_completed','attempt_failed','attempt_cancelled','attempt_interrupted','native_artifact_published','delivery_published'].includes(event.eventType)).map(event=>event.eventSeq))
  const artifactsEnabled = useSyncExternalStore(subscribeThreadLaneInfo, isArtifactsEnabled, isArtifactsEnabled)
  const artifactWorkspace = currentWorkspaceName()
  const artifactClient = useMemo(
    () => createHttpArtifactStudioClient(import.meta.env.VITE_API_ORIGIN || '', artifactWorkspace),
    [artifactWorkspace],
  )
  const [pendingArtifactRequest, setPendingArtifactRequest] = useState<{ artifactId: string; nonce: number } | null>(null)
  const [convertingProduct, setConvertingProduct] = useState(false)
  const [artifactConvertError, setArtifactConvertError] = useState<string | null>(null)
  useEffect(() => {
    setPendingArtifactRequest(null)
    setConvertingProduct(false)
    setArtifactConvertError(null)
  }, [currentId])
  const openProductInArtifacts = useCallback(async (entry: ProductEntry) => {
    if (!artifactClient.createFromProduct || convertingProduct) return
    const fileName = (typeof entry.source.file_name === 'string' && entry.source.file_name) || entry.title
    setConvertingProduct(true)
    setArtifactConvertError(null)
    let textContent: string | undefined
    try {
      const origin = entry.ref.origin
      if (origin !== 'native_file' && origin !== 'task_delivery') {
        try {
          const resolved = await client.resolveProduct(entry.ref)
          if (resolved.bytes && resolved.bytes.byteLength <= 1024 * 1024) {
            const media = entry.media_type?.split(';')[0].trim().toLowerCase() || ''
            if (media.startsWith('text/') || media === 'application/json' || /\.(html?|md|markdown|csv|tsv|json|txt)$/i.test(fileName)) {
              textContent = new TextDecoder('utf-8').decode(resolved.bytes)
            }
          }
        } catch {/* Backend product_resolver still resolves verified refs when available. */}
      }
      const created = await artifactClient.createFromProduct(currentId, {
        file_name: fileName,
        title: entry.title,
        content: textContent,
        product_ref: entry.ref as unknown as Record<string, unknown>,
      })
      markManualView()
      setPendingArtifactRequest({ artifactId: created.artifact.artifact_id, nonce: Date.now() })
      setResourceView('artifacts')
      setProductsOpen(true)
    } catch (err: unknown) {
      setArtifactConvertError(err instanceof Error ? err.message : '转入制品工坊失败，请重试。')
    } finally {
      setConvertingProduct(false)
    }
  }, [artifactClient, client, convertingProduct, currentId])
  const draftFromGatewayMap=useCallback((promptText:string)=>{
    const trimmed=promptText.trim()
    if(!trimmed)return
    setInjectedDraft({text:trimmed,nonce:++draftNonceRef.current})
  },[])
  const reviseProductWithAgent=useCallback((entry:ProductEntry,hint?:string)=>{
    const fileName=(typeof entry.source.file_name==='string'&&entry.source.file_name)||entry.title
    if(entry.capabilities.select){
      setRequestedReference({selection:{ref:entry.ref,purpose:'historical-context'},nonce:Date.now()})
    }else if(entry.capabilities.select_excerpt){
      setRequestedReference({selection:{ref:entry.ref,purpose:'historical-context',excerpt:{max_bytes:applicationCapacity('product_excerpt_bytes')}},nonce:Date.now()})
    }
    const versionSuffix=entry.ref.revision?` (v${entry.ref.revision})`:''
    const targetPart=hint?`的${hint}`:''
    setInjectedDraft({
      text:`请基于制品《${fileName}${versionSuffix}》${targetPart}进行修订：`,
      nonce:++draftNonceRef.current,
    })
  },[])
  const artifactsView = artifactsEnabled ? {
    id: 'artifacts',
    label: '制品工坊',
    description: '交互式制品编辑、目录管理与版本发布。',
    content: (
      <Suspense fallback={<div className="thread-loading">正在加载制品工坊…</div>}>
        <ArtifactStudioWorkspace
          client={artifactClient}
          workspaceId={artifactWorkspace}
          threadId={currentId}
          active={resourceView === 'artifacts' && productsOpen}
          selectArtifactId={pendingArtifactRequest?.artifactId ?? null}
          selectArtifactNonce={pendingArtifactRequest?.nonce}
          onSendToCopilot={quote => sharedNavigation?.copilot?.summon(quote)}
          onSendToMainThread={draftFromGatewayMap}
        />
      </Suspense>
    ),
  } : null
  const processPanel=<ProcessProductWorkspace client={client} threadId={currentId} revision={terminalRevision} onReference={setProcessReference} onLocate={attemptId=>void locateInstruction(attemptId)} />
  const filesPanel=<NativeArtifactsWorkspace client={client} threadId={currentId} attemptIds={instructionProductScope?[instructionProductScope.attemptId]:nativeAttemptIds} instructionScope={instructionProductScope} onClearInstructionScope={()=>{markManualView();setInstructionProductScope(undefined);setRequestedArtifact(undefined)}} revision={terminalRevision} requestedArtifact={requestedArtifact} attemptLabels={attemptLabels} onAdopt={file=>{markManualView();setSelectedDeliveryFile(file);setResourceView('deliveries');setProductsOpen(true)}}/>
  const productsPanel=<ThreadProductsWorkspace key={currentId} client={client} threadId={currentId} workId={selectedWork?.workId} revision={terminalRevision} requested={requestedProduct} instructionScope={instructionProductScope} onClearInstructionScope={()=>{markManualView();setInstructionProductScope(undefined);setRequestedProduct(undefined)}}
    onIndexLoaded={entries=>{
      const files=entries.flatMap(entry=>{
        if(entry.ref.origin!=='native_file'||!entry.ref.attempt_id||entry.ref.thread_id!==currentId||entry.ref.work_id!==selectedWork?.workId)return []
        try{const file=parseNativeArtifact(entry.source,currentId,entry.ref.attempt_id);return file.sha256===entry.ref.digest&&file.work_id===entry.ref.work_id?[file]:[]}catch{return []}
      })
      setIndexedArtifacts(previous=>JSON.stringify(previous)===JSON.stringify(files)?previous:files)
    }}
    primaryAttemptId={selectedWork&&['running','completed'].includes(selectedWork.status)?selectedWork.latestAttemptId||undefined:undefined}
    runningAttemptId={selectedWork?.status==='running'?selectedWork.latestAttemptId||undefined:undefined}
    followAvailable={!(resourceView!=='products'&&instructionView.manual&&instructionView.attemptId===latestInstructionAttempt)}
    onPrimaryReady={entry=>{
      const attempt=entry.ref.attempt_id
      if(readingGatewayMap||resourceView==='task-diagram'||!attempt||resourceView!=='products'&&instructionViewRef.current.manual&&instructionViewRef.current.attemptId===latestInstructionAttempt)return
      artifactOpened.current=true
      if(requestedProduct&&(requestedProduct.ref?.attempt_id??requestedProduct.attemptId)===attempt)setRequestedProduct(undefined)
      setResourceView('products');setProductsOpen(true)
    }}
    onReference={(entry,excerpt,local,row)=>setRequestedReference({selection:{ref:entry.ref,purpose:'historical-context',...(excerpt?{excerpt}:{}),...(local?{local_selection:local}:{}),...(row?{row_selection:row}:{})},nonce:Date.now()})}
    onAdopt={file=>{markManualView();setSelectedDeliveryFile(file);setResourceView('deliveries');setProductsOpen(true)}} onPublishedDelivery={()=>{notifyWorkspace('capstone-session-renamed')}} onLocate={attemptId=>void locateInstruction(attemptId)} onBrowse={entry=>{if(entry.ref.attempt_id!==latestInstructionAttempt)markManualView();else setRequestedProduct(undefined)}} onInspect={setInspectedProductAttempt}
    onAgentRevise={reviseProductWithAgent}
    fallback={<><details open={requestedProduct?.origin==='native_file'}><summary>指令文件</summary>{filesPanel}</details><details><summary>任务交付</summary><TaskDeliveriesWorkspace client={client} threadId={currentId} revision={terminalRevision}/></details><details><summary>过程记录</summary>{processPanel}</details></>}/>
  const materials=inputCatalog?.materials||[]
  const remainingMaterialBytes=Math.max(0,applicationCapacity('inline_material_bytes')-materials.reduce((sum,item)=>sum+(item.size_bytes||0),0))
  const activeModelPage=professional?.activeGridPageId
  const viewedModelPage=projection.viewedGridPageId||activeModelPage
  // A stale page with the active page ID is not an intentional history view.
  const modelGridPages=projection.gridPages.filter(page=>page.pageId!==activeModelPage
    ||page.context.id===professional?.activeModelContext.id)
  const historicalModel=Boolean(professional&&viewedModelPage!==activeModelPage)
  const automaticModelView=instructionView.automatic==='model'&&!instructionView.manual&&instructionView.attemptId===latestInstructionAttempt&&viewProposal?.kind==='model'?viewProposal:undefined
  const currentModelView=automaticModelView?.view||(professional?modelGridPages.find(page=>
    page.context.id===professional.activeModelContext.id&&page.pageId===activeModelPage)?.networkView:null)
  const displayedModelPage=modelGridPages.find(page=>page.pageId===viewedModelPage)
  const displayedModelView=historicalModel?displayedModelPage?.networkView:currentModelView
  const displayedModelContext=historicalModel?displayedModelPage?.context:professional?.activeModelContext
  // Ordinal 1 also belongs to taskless base diagrams. Only an exact admitted
  // task/view identity can associate the displayed layer with an Attempt.
  const displayedModelTask=displayedModelView?store.networkTasks.find(task=>
    task.presentationSource!=='historical_baseline'&&task.context.id===displayedModelContext?.id&&task.pageId===viewedModelPage&&task.view===displayedModelView):undefined
  async function selectModelPage(pageId:string){
    markManualView()
    const generation=++modelPageGeneration.current
    store.viewGridPage(pageId);setModelViewIssue(null)
    const page=store.state.gridPages.find(item=>item.pageId===pageId)
    if(!page||page.networkView)return
    try{
      const restoredPage=await store.restoreHistoricalNetwork(page.context.id)
      if(mounted.current&&generation===modelPageGeneration.current&&store.state.viewedGridPageId===pageId)store.viewGridPage(restoredPage)
    }
    catch(cause){
      rethrowDebugCapacity(cause)
      if(mounted.current&&generation===modelPageGeneration.current)setModelViewIssue('该历史模型没有可验证的电气拓扑，请重新连接后重试。')
    }
  }
  const taskAttempt=selectedWork?.latestAttemptId||latestInstructionAttempt
  const taskRun=snapshot?.runId??professional?.run.runId
  const scope=taskAttempt&&taskRun?{threadId:currentId,attemptId:taskAttempt,runId:taskRun}:null
  const authorized=()=>mounted.current&&!readOnlyViewer&&isWorkspaceActive(transport.workspaceName)
    &&store.state.connection==='live'&&!store.state.resyncRequired
  const grid=useCopilotGrid(professional,taskAttempt,historicalModel?null:currentModelView,authorized,()=>{
    markManualView();setResourceView('model');setProductsOpen(true)
  })
  const formalModelPanel=professional&&activeModelPage&&viewedModelPage?<>
    {grid.picker}
    {modelGridPages.length>1&&<label>电气拓扑视图<select aria-label="电气拓扑视图" value={viewedModelPage} onChange={event=>void selectModelPage(event.target.value)}>
      {modelGridPages.map(page=><option key={page.pageId} value={page.pageId}>{projection.catalog?.models.find(model=>model.modelId===page.context.modelId)?.displayName||page.context.modelId}{page.context.id===professional.activeModelContext.id?' · 当前模型':' · 历史只读'}</option>)}
    </select></label>}
    <ThreadModelPane snapshot={professional} activePage={activeModelPage} viewedPage={viewedModelPage}
      paneRef={grid.pane} focusedElementId={grid.elementId} resultProjection={grid.projection} gridCaseResult={activeCaseResult}
      gridPages={modelGridPages} workingPages={store.modelWorkingPages} isHistorical={historicalModel}
      projectionEventSeq={projection.eventSeq} previewDiagram={null} networkView={currentModelView}
      instructionLabel={displayedModelTask?'已保存任务图层':'模型基础拓扑'} networkTaskId={displayedModelTask?.attemptId}
      cameraStorageKey={`${commandStorageKey}.network-cameras`} modelOptions={projection.catalog?.models||[]}
      onSelectPage={pageId=>void selectModelPage(pageId)} feedback={modelViewIssue}
      modelBusy={busy||active||!!currentAttempt||projection.connection!=='live'}
      onOpenHistoricalModel={(modelId,revision)=>void changeModel('open_model',{model_id:modelId,model_revision:revision})}/>
  </>:null
  const hasGatewayTopology = Boolean(requestedSourceView) || resourceView==='source-topology'
  const taskDiagramViews=resourceView!=='source-topology'&&(shownDiagram||taskDiagramLoad||resourceView==='task-diagram')?[{id:'task-diagram',label:hasGatewayTopology?'指令电网图':'电网图',content:shownDiagram?<NetworkView compact
    view={shownDiagram} modelName={(shownDiagram.schema==='capstone-network-view/2.0'?shownDiagram.diagram:shownDiagram).model.id} focusKey={shownTaskDiagram!} returnTaskRequest={taskViewRequest}
    instructionLabel={shownDiagram.schema==='capstone-network-view/2.0'
      && !shownDiagram.layer.focus_ids.length && !shownDiagram.layer.annotations
      ? '模型全图 · 无已保存焦点' : '本次指令的关注视图'}/>:<p role="status">{taskDiagramLoad==='loading'?'正在载入指令电网图…':taskDiagramLoad==='unavailable'?'此指令没有可用的电网图。':'选择一条指令查看电网图。'}</p>,description:'本次执行使用的注册模型和版本。'}]:[]
  const missionRef=snapshot?.missionRefs?.filter(ref=>!ref.workId||ref.workId===selectedWork?.workId).at(-1)
  const missionProgress=useMissionProgress(transport,currentId,missionRef?.missionId)
  const goal=selectedWork?.goalMode
  async function submitGoalControl(kind: Parameters<React.ComponentProps<typeof GoalControls>['onControl']>[0],payload: Record<string,string|number>) {
    if(!snapshot)throw new Error('请先连接会话。')
    let work=selectedWork
    if(!work&&kind==='start_goal'){
      if(pendingMessage?.kind!=='work_message'){
        await dispatch(buildWorkCommand(currentId,snapshot.runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,'new',0,String(payload.objective)))
      }
      work=store.state.workSnapshot?.works.at(-1)
    }
    if(!work)throw new Error('目标记录尚未保存，请重试。')
    await dispatch(goalCommand(currentId,snapshot.runId,`cmd_${commandKey()}`,`idem_${commandKey()}`,work.workId,work.revision,kind,payload))
  }
  const handleGoalControl:React.ComponentProps<typeof GoalControls>['onControl']=(kind,payload)=>{
    void submitGoalControl(kind,payload).catch(cause=>setError(cause instanceof Error?cause.message:'目标未提交'))
  }
  const goalControlsDisabled=busy||!!pending||projection.connection!=='live'
  const taskPlan=goal||missionRef ? <TaskPlanWorkbench
    key={`${currentId}:${selectedWork?.workId??''}:${missionRef?.missionId??''}`}
    transport={transport}
    goal={goal}
    goalPlan={selectedWork?.goalPlan}
    goalPlanning={selectedWork?.goalPlanPending}
    goalObjective={goal?.objective}
    goalDisabled={goalControlsDisabled}
    goalExecuting={!!currentAttempt}
    onGoalControl={handleGoalControl}
    missionId={missionRef?.missionId}
    missionProgress={missionRef?missionProgress:undefined}
    onCopyHandoff={handoffAvailable ? (id,revision) => void copyHandoff(id,revision) : undefined}
    onOpenChildSession={threadId => navigateSession(threadId)}
    onOpenArtifact={file => { if(file.thread_id===currentId) openArtifact(file,true); else navigateSession(file.thread_id) }}
  /> : undefined
  const readDebugHistory=useCallback(()=>transport.debugHistory(currentId), [transport,currentId])
  const debugOperatorUrl = new URL(window.location.href)
  debugOperatorUrl.searchParams.set('thread', currentId)
  debugOperatorUrl.searchParams.set('operator', '1')
  const taskViews=taskPlan?[{id:'task-plan',label:'任务计划',content:taskPlan,description:'目标、执行步骤、完成条件与核验结果。'}]:[]
  const debugView=(debugThread===currentId && (Boolean(debugActivity) || resourceView==='debug'))?{id:'debug',label:'Debug',description:'查看和下载本会话的调试记录。',
    content:<DebugWorkspace key={currentId} threadId={currentId} attempts={[...new Set([...(latestInstructionAttempt?[latestInstructionAttempt]:[]),...nativeAttemptIds])]}
      attemptLabel={id=>{
        const entry=sessionEvents.find(e=>e.attemptId===id&&e.eventType==='command_accepted')
        const value=(entry?.payload.payload as {text?:string}|undefined)?.text??entry?.payload.text
        if(typeof value!=='string')return undefined
        return (value.match(/\n本轮指令：([^\n]+)/)?.[1]??value).slice(0,64)
      }} refreshSource={()=>setSourceQuery(value=>value+1)} sourceVersion={debugSource} savedFinding={debugFinding} through={projection.eventSeq} read={(id,after)=>client.attemptRecords(currentId,id,after)} allowExport={allowDebugExport}
      downloadSession={allowDebugSessionExport ? streamToFile=>transport.downloadDebugSession(currentId,streamToFile) : undefined}
      operatorLoginUrl={canReviewDebugExport ? undefined : debugOperatorUrl.toString()}
      readHistory={readDebugHistory}
      runProbe={(id,tool,args)=>transport.debugProbe(currentId,id,tool,args)}
      readSource={(id,query)=>transport.debugSourcePage(currentId,id,query)}
      readDiagnosis={async id=>{
        const [result, source] = await Promise.all([
          transport.debugDiagnosis(currentId,id),
          transport.debugHistoricalSource(currentId,id).catch(()=> '历史源码信息暂不可读。'),
        ])
        return {...result, source}
      }}
      readSnapshots={id=>transport.debugSnapshots(currentId,id)}
      readSnapshotFinding={(id,snapshot)=>transport.debugSnapshotFinding(currentId,id,snapshot)}
      reviewExport={canReviewDebugExport ? (id,snapshotId,review)=>transport.reviewDebugExport(currentId,id,snapshotId,review) : undefined}/>}:null
  function contextOrigin(attempt:string) {
    const instruction=contexts.find(row=>row.attemptId===attempt)?.instructionId
    if(!instruction)return attempt
    const origin=sessionEvents.find(event=>event.turnId===instruction&&event.attemptId&&
      event.eventType==='command_accepted'&&(typeof event.payload.text==='string'||
        typeof (event.payload.payload as Record<string,unknown>|undefined)?.text==='string'))
    return origin?.attemptId??attempt
  }
  function locateContextInstruction(attempt:string) {
    void locateInstruction(contextOrigin(attempt),true)
  }
  function requestContext(attemptId:string,dispatchId:string) {
    const matches=contexts.filter(row=>row.attemptId===attemptId&&row.dispatchId===dispatchId)
    return matches.length===1?matches[0].id:undefined
  }
  function locateContextRequest(attemptId:string,dispatchId:string) {
    if(!requestContext(attemptId,dispatchId))return
    instructionRead.current?.abort()
    setLocatingInstruction(false)
    const admission=sessionEvents.find(event=>event.attemptId===attemptId&&event.eventType==='attempt_started')
    const workId=admission?.payload.work_id
    if(typeof workId==='string'&&workId!==selected&&snapshot?.works.some(work=>work.workId===workId))selectWork(workId)
    if(window.matchMedia?.('(max-width: 760px)')?.matches)setProductsOpen(false)
    setRequestLocation({attemptId,dispatchId,nonce:++locationGeneration.current})
  }
  const percent=latestContext && contextPercent(latestContext)
  const contextPanel=snapshot ? <InstructionContextPanel rows={contexts} attempt={contextAttempt} requested={requestedContext} labels={attemptLabels} onShowSession={()=>openContext()} onLocate={locateContextInstruction} onLocateRequest={locateContextRequest} readSnapshot={productsOpen&&resourceView==='instruction-context'&&contextLens==='model'?((attempt,ref,index,signal)=>transport.readModelContextSnapshot(currentId,attempt,ref,index,signal)):undefined} onScope={openContext} onSelection={setLinkedContext} readToolExcerpt={(source,attempt)=>contextToolExcerpt(sessionEvents,source,attempt)}/> : undefined
  const taskContextPanel=snapshot&&productsOpen&&resourceView==='instruction-context'&&contextLens==='task'
    ? <TaskContextPanel key={selectedWork?.workId??currentId} events={sessionEvents}
      work={((snapshot.toDocument().works??[]) as Record<string,unknown>[]).find(work=>work.work_id===selectedWork?.workId)}
      workId={selectedWork?.workId} labels={attemptLabels} onLocate={locateContextInstruction}/>
    : undefined
  const [injectedDraft, setInjectedDraft] = useState<{ text: string; nonce: number } | undefined>()
  const draftNonceRef = useRef(0)
  const pendingMapHandoffKey=`${namespace}.gateway-map.handoff:${currentId}`
  const sessionTitles=useMemo(()=>new Map((sessions?.threads??[]).map(item=>[item.threadId,sessionName(item)])),[sessions?.threads])
  useEffect(()=>{
    if(currentId==='new')return
    try{
      const raw=sessionStorage.getItem(pendingMapHandoffKey)
      if(!raw)return
      const parsed=JSON.parse(raw) as {attemptId?:string;keepGatewayMap?:boolean}
      if(!parsed||typeof parsed!=='object')return
      if(parsed.keepGatewayMap){
        markManualView()
        setResourceView('gateway-map')
        setProductsOpen(true)
        if(parsed.attemptId){
          sessionStorage.setItem(pendingMapHandoffKey,JSON.stringify({attemptId:parsed.attemptId}))
        }else{
          sessionStorage.removeItem(pendingMapHandoffKey)
        }
      }
    }catch{/* Keep handoff best-effort. */}
  },[currentId,pendingMapHandoffKey])
  useEffect(()=>{
    if(currentId==='new'||!snapshot)return
    try{
      const raw=sessionStorage.getItem(pendingMapHandoffKey)
      if(!raw)return
      const parsed=JSON.parse(raw) as {attemptId?:string}
      sessionStorage.removeItem(pendingMapHandoffKey)
      if(typeof parsed?.attemptId==='string'&&parsed.attemptId){
        void locateInstruction(parsed.attemptId,true)
      }
    }catch{/* Keep instruction location best-effort. */}
  },[currentId,snapshot,pendingMapHandoffKey])
  const openGatewayMapSession=useCallback((targetThread:string,targetAttempt?:string)=>{
    if(targetThread===currentId){
      markManualView()
      setResourceView('gateway-map')
      setProductsOpen(true)
      if(targetAttempt)void locateInstruction(targetAttempt,true)
      return
    }
    try{
      sessionStorage.setItem(`${namespace}.gateway-map.handoff:${targetThread}`,JSON.stringify({
        ...(targetAttempt?{attemptId:targetAttempt}:{}),
        keepGatewayMap:true,
      }))
    }catch{/* Navigation still proceeds if storage is unavailable. */}
    navigateSession(targetThread)
  },[currentId,namespace])
  usePublishCopilotScene(scope&&projection.connection==='live'?taskScene(scope,selectedWork,store.publicEvents,
    professional?.resultProjections??[],async()=>!!await locateInstruction(scope.attemptId),authorized,
    recovery||viewingLegacy||pendingMessage||missionPending?undefined:draftFromGatewayMap,
    currentAttempt?.attemptId===scope.attemptId?currentAttempt.phase:undefined):null)
  const contextViews=contextPanel?[
    {id:'instruction-context',label:'上下文',content:<ContextWorkbench lens={contextLens} onLensChange={setContextLens} catalog={inputCatalog} draft={observedInputDraft} onDraftChange={nativeChat?applyContextDraftChange:undefined} onRemoveMaterial={nativeChat?async id=>{const result=await client.removeThreadMaterial(currentId,id) as {removed?:string};if(result?.removed!==id)throw new Error('资料尚未移除。');setCatalogReload(value=>value+1)}:undefined} onOpenProductRef={ref=>{markManualView();setRequestedProduct({ref,nonce:Date.now()});setResourceView('products');setProductsOpen(true)}} composerDisabled={viewingLegacy||busy||active||!!pending||!!missionPending||uploadBusy} alignmentCards={nativeChat&&!viewingLegacy&&inputCatalog?.alignment_mode?.enabled?{enabled:true,list:async()=>(await transport.listAlignmentCards(currentId)).cards,remove:async cardId=>{await transport.deleteAlignmentCard(currentId,cardId)}}:undefined} taskContext={taskContextPanel} modelContext={contextPanel}/>,description:'查看任务组装输入与模型请求上下文。'},
  ]:[]
  return <WorkProgressAvailable.Provider value={Boolean(selectedWork&&!recovery&&!viewingLegacy&&!readOnlyViewer&&(!active||concurrentSend))}>
  <DebugCommandAvailable.Provider value={debugThread===currentId}><ThreadWorkspace sessionKey={currentId} conversationFocusToken={requestLocation?.nonce} conversationOnly subtitle="企业任务工作台"
    navigationExtras={(!nativeChat||!!legacyWorks?.length)&&<>
      {snapshot&&(!nativeChat||!!legacyWorks?.length)&&<h2>{nativeChat?'历史保存记录':'当前会话'}</h2>}
      {viewingLegacy&&<button type="button" disabled={busy||!!pending} onClick={()=>selectWork(snapshot?.works.find(work=>work.conversationMode||work.goalMode)?.workId||'new')}>返回当前对话</button>}
      {!recoveryOnly&&!nativeChat&&<button type="button" aria-pressed={selected==='new'} disabled={busy||!!pending} onClick={()=>selectWork('new')}>新的任务目标</button>}
      {legacyWorks?.map((work,index)=><button type="button" key={work.workId} aria-pressed={selected===work.workId} disabled={busy||!!pending} onClick={()=>selectWork(work.workId)} title={work.goal}>{String(index+1).padStart(2,'0')} · {work.goal}</button>)}
    </>}
    headerActions={<SessionConnectionStatus state={projection.connection} error={connectionError||projection.synchronizationError} recovering={connectionRecovering} pending={!!pending}/>}
    navigationFooter={<WorkspaceGatewayStatus transport={transport} threadId={currentId} onConnection={setWelcomeGateway}/>}
    resourcePanel={client.supportsProductIndex?productsPanel:nativeChat&&client.supportsProcessProducts?processPanel:taskPlan??contextPanel}
    resourceViews={orderResourceViews({
      supportsProductIndex: client.supportsProductIndex,
      taskViews,
      contextViews,
      taskDiagramViews,
      formalModelPanel,
      productsPanel,
      processPanel,
      nativeChat,
      supportsProcessProducts: client.supportsProcessProducts,
      sourceTopologyView: hasGatewayTopology?{id:'source-topology',label:'电网图',content:resourceView==='source-topology'&&productsOpen?(requestedSourceView?.schema==='capstone-grid-source-view-request/1'?<><button type="button" onClick={browseElectricalModels}>浏览电网模型目录</button><GridSourceWorkspace key={`${requestedSourceView.scope_id}:${gatewayEpoch}`} transport={gridSourceTransport} onQuestion={prepareSourceQuestion} onDraftQuestion={draftFromGatewayMap} requestedView={requestedSourceView} requestNonce={instructionView.requestNonce} onManualNavigate={markManualView}/></>:<ElectricalModelWorkspace key={`${currentId}:${gatewayEpoch}`} draftCase={draftFromGatewayMap} caseResult={activeCaseResult} onCaseResult={setActiveCaseResult} storageKey={electricalStorageKey} transport={gridSourceTransport} requestedView={requestedSourceView} requestNonce={instructionView.requestNonce} onManualNavigate={markManualView}/>):null,description:'源拓扑、真实电网算例与来源质量。'}:null,
      nativeFilesView: {id:'native-files',label:'指令文件',content:<NativeArtifactsWorkspace client={client} threadId={currentId} attemptIds={instructionProductScope?[instructionProductScope.attemptId]:nativeAttemptIds} instructionScope={instructionProductScope} onClearInstructionScope={()=>{markManualView();setInstructionProductScope(undefined);setRequestedArtifact(undefined)}} revision={terminalRevision} requestedArtifact={requestedArtifact} attemptLabels={attemptLabels} onAdopt={file=>{markManualView();setSelectedDeliveryFile(file);setResourceView('deliveries');setProductsOpen(true)}}/>,description:'本轮执行生成并保存的真实文件。'},
      deliveriesView: {id:'deliveries',label:'任务交付',content:<TaskDeliveriesWorkspace client={client} threadId={currentId} revision={terminalRevision} requestedArtifact={selectedDeliveryFile} onPublished={()=>{setResourceView('deliveries');notifyWorkspace('capstone-session-renamed')}}/>,description:'按用户提出的交付要求组织和修订。'},
      artifactsView: resourceView === 'artifacts' ? artifactsView : null,
      debugView,
    })}
    selectedResourceView={resourceView} onResourceViewChange={selectResourceView}
    resourceLabel={resourceView==='instruction-context'?'上下文':resourceView==='task-plan'?'任务计划':resourceView==='task-diagram'?'电网图':resourceView==='model'?'电气拓扑':resourceView==='source-topology'?'电网图':resourceView==='products'?'制品':resourceView==='artifacts'?'制品工坊':resourceView==='native-files'?'指令文件':resourceView==='deliveries'?'任务交付':resourceView==='debug'?'Debug':'过程制品'} resourcePanelOpen={productsOpen} onResourcePanelOpenChange={setResourcePanelOpen}
    sidebar={<nav className="thread-session-navigation" aria-label="任务与会话">
      {currentId==='new'&&!recoveryOnly&&!nativeChat?<button type="button" className="thread-session-new" disabled={busy} onClick={()=>void create()}><Plus aria-hidden="true" size={16}/>新建任务会话</button>:<SessionNewPopover onCreated={navigateSession} />}
      {snapshot&&(!nativeChat||!!legacyWorks?.length)&&<h2>{nativeChat?'历史保存记录':'当前会话'}</h2>}
      {viewingLegacy&&<button type="button" disabled={busy||!!pending} onClick={()=>selectWork(snapshot?.works.find(work=>work.conversationMode||work.goalMode)?.workId||'new')}>返回当前对话</button>}
      {!recoveryOnly&&!nativeChat && <button type="button" aria-pressed={selected === 'new'} disabled={busy || !!pending} onClick={() => selectWork('new')}>新的任务目标</button>}
      {legacyWorks?.map((work, index) => <button type="button" key={work.workId} aria-pressed={selected === work.workId}
        disabled={busy || !!pending} onClick={() => selectWork(work.workId)} title={work.goal}>{String(index + 1).padStart(2, '0')} · {work.goal}</button>)}
      {sessionError && <p role="status">会话列表暂不可用，当前任务仍可使用。</p>}
      <SessionNavigation items={sessions?.threads||[]} currentId={currentId} storageKey={namespace} actions={sessionManagement(transport,change=>{if(change)setSessions(previous=>previous?{...previous,threads:previous.threads.filter(item=>item.threadId!==change.remove)}:null);setListReload(value=>value+1)})} />
    </nav>}
    workspaceActions={currentId !== 'new' && <><SessionAdjacentControls items={sessions?.threads||[]} currentId={currentId} storageKey={namespace}/><button type="button" className="thread-control-button thread-session-refresh" aria-label="刷新任务" title="刷新会话状态，不重新执行任务" onClick={() => setReload(value => value + 1)}><RefreshCw aria-hidden="true" size={16} /></button></>}
    heading={<div className="thread-chat-heading"><SessionHeading title={(snapshot?.sessionTitle&&displaySessionTitle(snapshot.sessionTitle))||(nativeChat&&snapshot?(snapshot.sessionType&&sessionTypeNames[snapshot.sessionType])||'工作会话':'历史任务会话')}
      subtitle={nativeChat?undefined:selectedWork ? `修订 ${selectedWork.goalRevision} · ${selectedWork.cancelRequested ? '停止请求中' : statusCopy[selectedWork.status] || selectedWork.status}` : '对话与任务记录'}
      onSave={snapshot?async text=>{
        const request=commandKey()
        const receipt=parseCommandReceipt(await transport.renameSession(currentId,snapshot.runId,snapshot.sessionTitle?.revision||0,text,`cmd_${request}`,`idem_${request}`))
        if(receipt.status!=='accepted')throw new Error('会话名称尚未保存。')
        if(receipt.acceptedEventSeq)await store.catchUpThrough(receipt.acceptedEventSeq)
        await store.refreshWorkSnapshot()
        notifyWorkspace('capstone-session-renamed')
      }:undefined} />
    </div>}
  >
    <div className="thread-work-status">
      {takeover&&<WorkspaceStatusBanner
        tone="info"
        summary={<><strong>接管的指令</strong> · {statusCopy[takeover.phase]||takeover.phase}</>}
        detail={takeover.answer?<p style={{margin:0}}>{takeover.answer}{takeover.answerTruncated?'…':''}</p>:undefined}
        actions={<button type="button" className="thread-control-button" onClick={()=>navigateSession(takeover.source.thread_id)}>查看原执行</button>}
      />}
      {inspectedProductAttempt&&<AnswerDetailSheet title="执行详情" answerLabel="所选制品的来源指令" onClose={()=>setInspectedProductAttempt(undefined)}><AttemptRecordPanel attemptId={inspectedProductAttempt} read={(id,after)=>client.attemptRecords(currentId,id,after)}/></AnswerDetailSheet>}
      {recovery && <WorkspaceStatusBanner
        tone="warning"
        summary="此会话使用旧版任务协议，可查看历史、保留草稿、确认原请求及停止已有执行；当前入口尚不能继续发送。可新建会话继续工作。"
        actions={canResumeProfessional?<button type="button" className="thread-control-button" disabled={busy||!!pending} onClick={()=>{const target=snapshot!.works.filter(work=>!work.conversationMode).find(work=>work.contextProductRefs?.length)??snapshot!.works.filter(work=>!work.conversationMode).at(-1);if(target){selectWork(target.workId);setProfessionalEdit(true)}}}>继续编辑此专业任务</button>:undefined}
      />}
      {nativeChat&&!conversationExecutionAvailable&&<WorkspaceStatusBanner tone="warning" summary="当前会话的执行能力暂不可用，可保留草稿并稍后重试。" />}
      {pending?.kind==='withdraw_instruction'&&<WorkspaceStatusBanner tone="warning" summary="正在等待撤回指令确认。" actions={<button type="button" className="thread-control-button" disabled={busy||projection.connection!=='live'} onClick={()=>void dispatch(pending).catch(()=>{})}>重试撤回请求</button>} />}
      {pending?.target.kind==='model_workspace'&&<WorkspaceStatusBanner tone="warning" summary="正在等待模型选择确认。" actions={<button type="button" className="thread-control-button" disabled={busy||projection.connection!=='live'} onClick={()=>void dispatch(pending).catch(()=>{})}>重试模型选择请求</button>} />}
      {nativeOutcome==='completed'&&<WorkspaceStatusBanner tone="info" summary="执行器已保存结果，当前会话仍待核对交付。已发布的制品仍可查看。" />}
      {nativeOutcome==='admitted'&&<WorkspaceStatusBanner tone="info" summary="执行器已接纳原请求，尚未确认执行状态。已保存的记录仍可查看。" />}
      {nativeOutcome==='queued'&&<WorkspaceStatusBanner tone="info" summary="执行器已接纳原请求，正在排队。" />}
      {nativeOutcome==='running'&&<WorkspaceStatusBanner tone="info" summary="执行器确认原请求仍在运行。" />}
      {(nativeOutcome==='unknown'||nativeOutcome==='admitted')&&<WorkspaceStatusBanner
        tone={nativeOutcome==='unknown'?'warning':'info'}
        summary={nativeOutcome==='unknown'?'无法确认执行器是否接纳，原请求保留。':'可切换至独立新会话继续当前工作。'}
        detail={liveConversation?<span>可在独立会话发送新指令。当前文字草稿可带入，资料留在原会话。</span>:undefined}
        actions={liveConversation?<button type="button" className="thread-control-button" disabled={busy||projection.connection!=='live'}
          onClick={()=>void openIndependentConversation()}>在新会话继续</button>:undefined}
      />}
      {(nativeOutcome==='failed'||nativeOutcome==='cancelled')&&<WorkspaceStatusBanner tone="warning" summary={`执行器已记录${nativeOutcome==='failed'?'失败':'取消'}，当前会话仍待核对。已发布的制品仍可查看。`} />}
      {contactDelayed&&!nativeOutcome&&<WorkspaceStatusBanner tone="warning" summary="曾暂时失去执行进程的联系。任务仍保留，已保存的记录和制品仍可查看。" />}
      {error && <WorkspaceStatusBanner tone="error" summary={error} />}
      {!nativeChat&&selectedWork && !selectedWork.startAvailable && <WorkspaceStatusBanner id="work-start-reason" tone="warning" summary={startReason ? reasonCopy[startReason] || '当前任务暂不可启动，请刷新后查看最新状态。仍可保存目标和资料。' : '当前任务暂不可启动，仍可保存资料。'} />}
      {!nativeChat&&selectedWork?.contextProductRefs?.length?<section className="ws-banner" aria-label="已保存的任务输入范围"><p style={{margin:0}}>已保存的任务输入范围 · {selectedWork.contextProductRefs.length} 项引用 · {['queued','running'].includes(selectedWork.status)?'已纳入本次任务':'开始任务时使用'}</p><ProductReferenceChips selections={selectedWork.contextProductRefs} read={(ref,signal)=>client.readProductMetadata(ref,signal)} readOnly onRemove={()=>{}} onOpen={ref=>{markManualView();setRequestedProduct({ref,nonce:Date.now()});setResourceView('products');setProductsOpen(true)}}/></section>:null}
      {conversation.hasUnattributedHistory && <WorkspaceStatusBanner tone="info" summary="部分历史执行记录尚未确认任务归属。可加载更早的记录后查看。" />}
    </div>
    {restoredKey === key && (snapshot || professional || currentId === 'new') && <CapstoneAssistantThread inlineExecution={nativeChat} nativeArtifactProjections={indexedArtifacts} resultHistoryNotice={resultProjectionHistoryText(professional)} key={liveConversation?`${key}.conversation`:`${key}.${selected}`} events={conversation.events}
      productReferenceReader={(ref,signal)=>client.readProductMetadata(ref,signal)} requestedProductReference={requestedReference?.selection.ref.thread_id===currentId?requestedReference:undefined}
      onOpenInstructionContext={openContext} contextAttempts={contextAttempts}
      resolveRequestContext={requestContext}
      linkedContextAttempt={productsOpen&&resourceView==='instruction-context'&&contextLens==='model'?linkedContext?.attemptId:undefined}
      linkedContextOrigin={productsOpen&&resourceView==='instruction-context'&&contextLens==='model'&&linkedContext?contextOrigin(linkedContext.attemptId):undefined}
      linkedContextLabel={linkedContext?.label}
      linkedContextDispatch={productsOpen&&resourceView==='instruction-context'&&contextLens==='model'?linkedContext?.dispatchId:undefined}
      projectedMessages={conversation.messages} composerMode={viewingLegacy?'recovery':nativeChat?undefined:'text'} composerLabel={viewingLegacy?'历史记录草稿':nativeChat?undefined:selected === 'new' ? '任务目标' : '补充任务资料'}
      thinkingPreviews={thinkingPreviews} instructionProductScopes={instructionScopes}
      onOpenInstructionProducts={scope=>{markManualView();setInstructionProductScope(scope);setRequestedProduct(undefined);setRequestedArtifact(undefined);setResourceView(client.supportsProductIndex?'products':'native-files');setProductsOpen(true)}}
      onOpenNativeArtifact={nativeChat?openArtifact:undefined}
      readInstructionFile={(file,signal)=>{if(!file.sha256||file.size_bytes===undefined)return Promise.reject(new Error('附件信息暂不可用。'));return transport.readThreadResource(currentId,{resource_id:file.resource_id,size_bytes:file.size_bytes,sha256:file.sha256},signal)}}
      saveInstructionFile={(file,signal)=>{if(!file.sha256||file.size_bytes===undefined||!file.file_name)return Promise.reject(new Error('附件信息暂不可用。'));return transport.saveThreadResource(currentId,{resource_id:file.resource_id,file_name:file.file_name,size_bytes:file.size_bytes,sha256:file.sha256},signal)}}
      composerPlaceholder={concurrentSend?'输入消息…':snapshot?.sessionType==='enterprise-research'?'提出研究问题，或上传资料开始分析…':snapshot?.sessionType==='general-chat'?'输入问题，或聊聊你的想法…':undefined}
      runtimeMode={snapshot?.runtimeMode} connectionState={projection.connection} instructionLocation={instructionLocation} requestLocation={requestLocation}
      networkAttemptIds={[...new Set([...instructionViews.keys(),...instructionModelPages.keys(),...taskDiagrams.keys(),...taskDiagramSources.keys()])]} onShowNetwork={showInstructionNetwork}
      acceptedDraft={nativeChat?acceptedDraft:undefined}
      composerLeadingControls={inputActions=><ThreadMaterialUpload threadId={currentId} upload={(file,signal)=>client.uploadThreadMaterial(currentId,file,signal)} resourceUpload={(file,options)=>transport.uploadThreadResource(currentId,file,options)} cancelResource={id=>transport.cancelResourceUpload(currentId,id)} disabledReason={readOnlyViewer?'当前工作空间为只读权限（viewer）':!nativeChat?'当前会话仅支持文本指令':undefined} disabled={readOnlyViewer||!nativeChat||viewingLegacy||busy||(active&&!concurrentSend)||!!pending||!!missionPending} remainingFiles={Math.max(0,applicationCapacity('inline_material_count')-materials.length)} remainingBytes={materials.length>=applicationCapacity('inline_material_count')?0:remainingMaterialBytes} onBusyChange={setUploadBusy} onUploaded={material=>{inputActions.addMaterial(material.material_id);setCatalogReload(value=>value+1)}}
        attachments={attachments} onResourceUploaded={()=>setAttachmentReload(value=>value+1)} onRemoveAttachment={async id=>{
          await transport.cancelResourceUpload(currentId,id.replace('resource_','upload_'))
          setAttachments(files=>files.filter(file=>file.resource_id!==id))
        }}/>}
      composerControls={(historyActions)=><><ThreadModelDirectory models={projection.catalog?.models||[]} currentModelId={snapshot?.modelContext?.modelId||''} target={modelTarget} onTargetChange={setModelTarget} disabled={!modelWorkspace||viewingLegacy||busy||active||!!currentAttempt||!!missionPending||projection.connection!=='live'} pending={!!pending} workspace={modelWorkspace} allowEmpty={snapshot?.sessionType==='enterprise-research'||snapshot?.sessionType==='general-chat'} onSwitch={modelId=>void changeModel('open_model',{model_id:modelId})} onActivate={entryId=>void changeModel('activate_model',{entry_id:entryId})} onClose={entryId=>void changeModel('close_model',{entry_id:entryId})}/>{processReference&&<span className="process-reference" title={processReference.instruction}>引用：{processReference.instruction.slice(0,36)}<button type="button" aria-label="移除指令引用" onClick={()=>setProcessReference(undefined)}>×</button></span>}<ThreadSettingsMenu>{historyActions}
          {activeTakeoverSource&&<button type="button" className="thread-settings-item" onClick={()=>void copyTakeover()}>复制接管引用</button>}
          {handoffAvailable&&<button type="button" className="thread-settings-item" onClick={()=>void copyHandoff()}>复制续作引用</button>}
          </ThreadSettingsMenu></>}
      onRemoveMaterial={nativeChat?async id=>{const result=await client.removeThreadMaterial(currentId,id) as {removed?:string};if(result?.removed!==id)throw new Error('资料尚未移除。');setCatalogReload(value=>value+1)}:undefined}
      inputCatalog={inputCatalog} inputCatalogLoading={catalogLoading} onRefreshInputCatalog={()=>setCatalogReload(value=>value+1)} inputControlsDisabled={readOnlyViewer||viewingLegacy||busy||active||!!pending||!!missionPending||uploadBusy} onInputDraftObserved={setObservedInputDraft} externalDraftPatch={externalDraftPatch} onManageContext={()=>selectResourceView('instruction-context')}
      welcomeGateway={sharedNavigation?sharedNavigation.gateway:welcomeGateway}
      sendLabel={viewingLegacy?'确认原保存请求':nativeChat?(pendingMessage||missionPending)?'重试发送':'发送':pendingMessage ? '重试保存' : '保存任务'} initialText={missionPending?.text??initialText} injectedDraft={injectedDraft} onDraftChange={onDraftChange}
      storageKey={liveConversation?`${key}.conversation`:`${key}.${selected}`} disabled={readOnlyViewer || ((recovery||viewingLegacy) && !pendingMessage) || (nativeChat&&!conversationExecutionAvailable&&!pendingMessage) || busy || uploadBusy || (!snapshot && !professional) || ((!nativeChat||!pendingMessage)&&!concurrentSend&&(!!currentAttempt||active)) || (!!pendingCommand && !pendingMessage) || projection.connection !== 'live'} lockDraft={!!pendingMessage||!!missionPending}
      allowConcurrentSend={queueAvailable}
      transcriptStatus={debugActivity?.thread===currentId&&<section ref={debugCard} className="thread-debug-status" aria-label="Debug 调查" role="status">
        <header className="thread-debug-header">
          <span className="thread-debug-title"><Bug size={17} aria-hidden="true"/><strong>调试调查</strong></span>
          <span className="thread-debug-metrics">
            {Boolean(debugActivity.report?.rows.length)&&<span>{debugActivity.report?.rows.length} 项操作</span>}
            {debugActivity.report?.durationMs!==undefined&&<span><Clock3 size={13} aria-hidden="true"/>{formatDebugDuration(debugActivity.report.durationMs)}</span>}
            <span className="thread-debug-phase">{debugActivity.completed?'已完成':debugActivity.interrupted?'状态待确认':'执行中'}</span>
          </span>
        </header>
        {debugActivity.objective&&<p className="thread-debug-command"><code>/debug</code>{" "}<span>{debugActivity.objective}</span></p>}
        {Boolean(debugActivity.report?.rows.length)&&<details className="thread-debug-trace" open>
          <summary>执行过程<ChevronDown size={15} aria-hidden="true"/></summary>
          <ul aria-label="Pi 执行步骤" data-has-timing={debugActivity.report?.rows.some(step=>step.elapsedMs!==undefined)}>{debugActivity.report?.rows.map(step=><li key={step.id}>
            <span>{step.label}{step.reason&&<small className="thread-debug-step-reason">{step.reason}</small>}</span>
            <span className="thread-debug-step-status" data-status={step.status}>{{running:'执行中',completed:'完成',failed:'失败',unknown:'结果未记录'}[step.status]}</span>
            <span className="thread-debug-step-time">{step.elapsedMs===undefined?'':formatDebugDuration(step.elapsedMs)}</span>
          </li>)}</ul>
        </details>}
        <div className="thread-debug-result">
          {debugActivity.completed ? <MarkdownContent>{debugActivity.text}</MarkdownContent> : <p>{debugActivity.text}</p>}
        </div>
      </section>}
      composerActions={contextPanel && <button type="button" className="thread-context-indicator"
        aria-label="查看会话上下文" title={`上下文 · ${contextIndicator(latestContext)}`}
        data-level={percent === undefined || percent < 70 ? 'normal' : percent < 90 ? 'high' : 'critical'}
        onClick={() => openContext()}>
        <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
          <circle cx="10" cy="10" r="8" opacity=".25" />
          <circle cx="10" cy="10" r="8" pathLength="100" strokeDasharray={`${Math.min(100, percent ?? 0)} 100`} transform="rotate(-90 10 10)" />
        </svg>
        {percent !== undefined && <span>{percent}%</span>}
      </button>}
      composerStatus={<>
        {readOnlyViewer&&<p className="thread-composer-notice" role="status">当前工作空间为只读权限（viewer），可浏览历史会话与制品，但不可发送新指令或上传资料。</p>}
        {viewingLegacy&&<p className="thread-composer-notice" role="status">正在查看历史保存记录。</p>}
        {locatingInstruction&&<p className="thread-composer-notice" role="status">正在定位原指令…</p>}
        {notice&&<p className="thread-composer-notice" role="status">{notice === '停止请求已接收，正在等待实际执行停止。' && selectedWork?.status === 'cancelled' ? '任务已停止。' : notice}</p>}
        <div className="thread-task-strip" aria-label="当前任务">
          {goal&&<GoalControls placement="summary" goal={goal} plan={selectedWork?.goalPlan} planning={selectedWork?.goalPlanPending} objective={goal.objective} disabled={goalControlsDisabled} executing={!!currentAttempt} onControl={handleGoalControl}/>}
          {missionRef&&<span role="status">Mission · {missionProgress.label}</span>}
          {(goal||missionRef)&&<button type="button" className="thread-control-button" onClick={()=>selectResourceView('task-plan')}>{goal?'查看目标进度':'查看任务计划'}</button>}
        {(pending?.kind==='reserve_instruction_takeover'||pending?.kind==='takeover_instruction'||pending?.kind==='continue_instruction_takeover')&&
          <button type="button" className="thread-control-button" disabled={busy||projection.connection!=='live'}
            onClick={()=>void send('').catch(()=>{})}>重试接管请求</button>}
        {nativeChat&&(pending?.kind==='send_message'||pending?.kind==='queue_instruction')&&<button type="button" className="thread-control-button" disabled={busy||projection.connection!=='live'} onClick={()=>void send(String(pending.payload.text),pending.kind==='send_message'?composerSubmission(pending.payload):undefined).catch(()=>{})}>重试发送请求</button>}
        {pending?.kind === 'cancel_work' && !canStop && <button type="button" className="thread-control-button" disabled={busy || projection.connection !== 'live'} onClick={() => void cancel()}>重试停止请求</button>}
        {pendingCommand?.schema === 'capstone-command/1' && <button type="button" className="thread-control-button" disabled={busy || projection.connection !== 'live'} onClick={() => void recoverLegacyCommand()}>重试原对话请求</button>}
        {selectedWork && ((!recovery&&!nativeChat) || pending?.kind === 'start_work') && <button type="button" className="thread-primary-button" disabled={busy || (!!pending && pending.kind !== 'start_work') || (!selectedWork.startAvailable && pending?.kind !== 'start_work') || projection.connection !== 'live'}
          aria-describedby={!selectedWork.startAvailable ? 'work-start-reason' : undefined} onClick={() => void start()}>{pending?.kind === 'start_work' ? '重试执行请求' : '开始任务'}</button>}
        </div>
        {missionPending&&<p role="status">Mission 请求尚待确认，原始意图和请求身份已保留。<button type="button" disabled={busy||attachmentsLoading||projection.connection!=='live'} onClick={()=>void submitMission(missionPending.text).catch(()=>{})}>重试 Mission 请求</button></p>}
        {queueAvailable?<InstructionStatus active={active} stopping={!!selectedWork?.cancelRequested} waiting={currentAttempt?.phase==='waiting'} queue={selectedWork?.instructionQueue||[]} disabled={busy||!!pending||projection.connection!=='live'} onWithdraw={instructionId=>{if(snapshot&&selectedWork)void dispatch({schema:'capstone-command/2',thread_id:currentId,run_id:snapshot.runId,command_id:`cmd_${commandKey()}`,idempotency_key:`idem_${commandKey()}`,kind:'withdraw_instruction',target:{kind:'work',id:selectedWork.workId,expected_revision:selectedWork.revision},payload:{instruction_id:instructionId}}).catch(()=>{})}}/>:null}
      </>}
      isRunning={active} canCancel={canStop}
      cancelLabel={pending?.kind === 'cancel_work' ? '重试停止请求' : selectedWork?.cancelRequested ? '停止请求中' : '停止任务'}
      cancelDisabled={busy || projection.connection !== 'live' || (!!pending && pending.kind !== 'cancel_work') || (selectedWork?.cancelRequested === true && pending?.kind !== 'cancel_work')}
      activity={projectAssistantActivity(conversation.events)}
      runtimeStatus={nativeChat?undefined:<span>目标与资料保存在当前任务中。保存不会自动启动执行。</span>}
      emptyState={<div className="capstone-chat-empty"><strong>{snapshot?.sessionType==='enterprise-research'?'从资料或研究问题开始':snapshot?.sessionType==='general-chat'?'有什么想聊的？':'有什么工作需要完成？'}</strong><p>{snapshot?.sessionType==='enterprise-research'?'上传资料，提出你关心的问题；可以边分析边明确需要的报告、图表或其他制品。':snapshot?.sessionType==='general-chat'?'直接提问、讨论想法，或接着追问。':'描述目标、已有资料与期望交付。'}</p></div>}
      onSend={(_, text,submission) => send(text,submission)} onCancel={cancel} canRerunCompleted={false}
      activeAlignmentCheckpoint={nativeChat&&!viewingLegacy&&!readOnlyViewer?activeAlignmentCheckpoint:undefined}
      alignmentCheckpointRespond={nativeChat&&!viewingLegacy&&!readOnlyViewer?respondToAlignmentCheckpoint:undefined}
      alignmentReplyDismissed={dismissedCheckpointId!==undefined&&dismissedCheckpointId===activeAlignmentCheckpoint?.checkpoint_id}
      onDismissAlignmentReply={()=>{if(activeAlignmentCheckpoint)setDismissedCheckpointId(activeAlignmentCheckpoint.checkpoint_id)}}
      hasOlderHistory={store.readsConversationOnDemand && !historyComplete}
      historyLoading={projection.historyLoading}
      onLoadOlder={store.readsConversationOnDemand ? () => store.loadOlderConversation() : undefined}
      prefetchOlderOnScroll={store.readsConversationOnDemand}
      onOpenHistoryDetails={store.usesProjectedHistory ? openHistoryDetails : undefined}
      resultProjections={professional?.resultProjections}
      caseExecution={professional?.applicationState?.caseExecution}
      onReadAttemptRecords={client.supportsAttemptRecords ? (attemptId, after) => client.attemptRecords(currentId, attemptId, after) : undefined} />}
  </ThreadWorkspace></DebugCommandAvailable.Provider></WorkProgressAvailable.Provider>
}

function formatDebugDuration(ms: number): string {
  return ms < 1000 ? `${ms} 毫秒` : `${(ms / 1000).toFixed(1)} 秒`
}
