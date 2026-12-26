import {eventFrames} from './eventStream'
import {checkResourceReadCursor,parseResourceRead,parseResourceReadPage} from './resourceReads'
import {parseRowPage,parseRowSelection} from './resultRowSelection'
import {sha256Hex} from './browserDigest'
import {sha256 as incrementalSha256} from 'js-sha256'
import {parseThinkingPreview,type ThinkingPreview} from './thinkingPreview'
import {applicationCapacity,assertCapacity,exceedsCapacity,CapacityError,type CapacityKey} from './applicationCapacity'
import { parseEventEnvelope, type EventEnvelope } from './threadProtocol'
import { parseGridSourcePage, parseGridSourceScopes, type GridSourceQuery } from './gridSource'
import type { ThreadCommand, ThreadTransport, ThreadTransportState } from './threadClient'
import { parseThreadDescriptor, parseThreadListPage, type ThreadListPage, type ThreadDescriptor } from './threadManagement'
import { fetchWithReadRetry, waitForRetry } from './httpRetry'
import { parseAttemptRecords } from './attemptRecords'
import { parseProcessProducts } from './processProducts'
import {parseInstructionTakeover,type WorkCommand} from './threadWorkProtocol'
import {parseNativeArtifact,parseNativeArtifacts,type NativeArtifact} from './nativeArtifacts'
import {recordAnswerArrival} from './answerRenderTiming'
import {compareRowIds,parseProductEntry,parseProductIndex,parseProductRef,parseProductResolution,parseProductMetadata,parseContextProductRefs,type PptxOutline,type ProductConvertOptions,type ProductConvertResult,type ProductEditPayload,type ProductEntry,type ProductQuery,type ProductRef} from './threadProducts'
import {object,parseSeries,parseComparison,type SeriesCommand} from './productSeries'
import {parseBlockJob,parseBlockPage} from './productBlocks'
import {transferResource,parseStoredResources} from './resourceUploads'
import {parseCapacityFailure} from './capacityFailure'
import {parseGatewayConnectionStatus} from './threadInput'
import type {AlignmentCard,AlignmentCardCandidate} from './alignmentCheckpoint'
import type {WorkspaceConnections} from './workspaceConnections'
import type {GatewayConnectionInput} from './gatewayConnectionTypes'
import {parseGatewayConnections,parseGatewayProbe} from './gatewayConnectionProtocol'
import {currentWorkspaceName,normalizeWorkspaceName} from './workspaceName'
import {parseControlGoal,parseControlGoals,type ControlCommand,type ControlGoalCreate} from './controlGoals'
import {parseMission,type MissionCreate} from './missions'
import {parseControlEvents} from './controlEvents'
import {isAccountAuthMode} from './threadAccess'

export type GatewayKnowledgeCounts = {
  objects: number
  metrics: number
  object_types: number
  edges: number
  recipes: number
  quirks: number
  cards: number
}

export type GatewayKnowledgeSummary = {
  schema: 'capstone-gateway-knowledge-summary/1'
  connection_id: string
  instance_id: string
  counts: GatewayKnowledgeCounts
}

export type GatewayDossierRecipe = {
  id: string
  kind: 'recipe'
  title: string
  tool: string
  entity_anchors: Array<{ object_type: string; object_id: string; label: string }>
  metric_bindings: Array<{ measurement_id: string; label: string; unit?: string; source_table?: string; matched_by?: string; catalog_table_mismatch?: boolean }>
  parameter_template: Record<string, unknown>
  sample_grain?: number | string
  source_instance?: string | null
  data_catalog_revision?: string
  catalog_revision?: string
  schema_fingerprint?: string
  hit_count: number
  pinned?: boolean
  user_note?: string
  status: 'active' | 'needs_revalidation'
  revision_mismatch?: boolean
  last_verified_at?: string
  source_receipt_digests?: string[]
  last_thread_id?: string
}

export type GatewayDossierQuirk = {
  id: string
  kind: 'quirk'
  quirk_type: string
  target: string
  title: string
  summary: string
  tool?: string
  details?: Record<string, unknown>
  source_instance?: string | null
  data_catalog_revision?: string
  catalog_revision?: string
  observed_count: number
  pinned?: boolean
  user_note?: string
  status: 'active' | 'needs_revalidation'
  revision_mismatch?: boolean
  last_observed_at?: string
}

export type GatewayAtlasDomain = {
  object_type: string
  label: string
  source_table: string
  description: string
  objects_count: number
  metrics_count: number
  recipes_count: number
  relations: Array<{ relation: string; target_type: string; target_label: string; field: string }>
}

export type GatewayAtlasOverview = {
  directory_available?: boolean
  workspace_only_count?: number
  workspace_only_types?: GatewayAtlasDomain[]
  total_object_types: number
  explored_object_types: number
  total_type_relations: number
  object_types: GatewayAtlasDomain[]
}

export type GatewayInstanceProfile = {
  schema: 'gateway-instance-profile/1'
  instance_id?: string
  instance_name?: string
  active_source?: string
  provider_id?: string
  source_instance?: string
  data_environment?: string
  catalog_revision?: string
  schema_fingerprint?: string
  data_source_summary?: string
  time_coverage?: {
    earliest?: string
    latest?: string
    default_timezone?: string
    window_semantics?: string
    common_sample_seconds?: number[]
  }
  unit_conventions?: Array<{ domain: string; default_unit: string; note?: string }>
  entity_domains?: Array<{
    object_type: string
    label: string
    source_table?: string
    approx_count?: number
    primary_capabilities?: string[]
  }>
  verified_view_summary?: {
    total_views?: number
    coverage_by_entity?: Array<{ entity_type: string; count?: number; capabilities?: string[] }>
  }
}

export type GatewayInstanceDossierResponse = {
  schema: 'capstone-gateway-dossier/1'
  connection_id: string
  instance_id: string
  catalog_revision: string
  summary: GatewayKnowledgeCounts
  atlas?: GatewayAtlasOverview
  instance_profile?: GatewayInstanceProfile | null
  recipes: GatewayDossierRecipe[]
  quirks: GatewayDossierQuirk[]
  cards: AlignmentCard[]
}

export type WorkspaceVisibility = 'private' | 'shared'
export type WorkspaceMemberRole = 'owner' | 'editor' | 'viewer'

export type WorkspaceRecord = {
  name: string
  display_name: string
  description: string
  is_default: boolean
  archived: boolean
  visibility?: WorkspaceVisibility
  owner_user_id?: string | null
  is_personal?: boolean
  my_role?: WorkspaceMemberRole
  member_count?: number
  thread_count: number
  created_at: string
  updated_at: string
}
export type WorkspaceMemberRecord = {
  workspace_name: string
  user_id: string
  username: string | null
  display_name: string | null
  role: WorkspaceMemberRole
  added_by: string | null
  created_at: string
  updated_at: string
}
export type WorkspaceMemberCandidate = {
  user_id: string
  username: string
  display_name: string
  role: 'admin' | 'member'
}
export type WorkspaceListResponse = {
  schema: 'capstone-workspaces/1'
  default_workspace: string
  workspaces: WorkspaceRecord[]
}
const THREAD_VERSION_HEADER = 'Capstone-Thread-Version'
const THREAD_VERSION = '1'
const VERSION_ERRORS = new Set(['unsupported_thread_version', 'protocol_upgrade_required', 'thread_version_mismatch'])
// Opaque scopes let retained session transports share workspace metadata without
// placing connection credentials or session IDs in public UI storage.
const workspaceScopes:{origin:string;token:string;scope:object}[]=[]
function workspaceScope(origin:string,token:string){
  const existing=workspaceScopes.find(entry=>entry.origin===origin&&entry.token===token)
  if(existing)return existing.scope
  const scope={}
  workspaceScopes.push({origin,token,scope})
  if(workspaceScopes.length>16)workspaceScopes.shift()
  return scope
}

function versionError(body: unknown): boolean {
  return !!body && typeof body === 'object' && 'error' in body
    && typeof body.error === 'string' && VERSION_ERRORS.has(body.error)
}

export class ThreadTransportError extends Error {
  constructor(public readonly status: number, message: string, public readonly body?: unknown) {
    super(message)
    this.name = 'ThreadTransportError'
  }
}

export function isThreadVersionError(error: unknown): error is ThreadTransportError {
  return error instanceof ThreadTransportError && versionError(error.body)
}

export function isProtocolUpgradeRequired(error: unknown): boolean {
  return error instanceof ThreadTransportError
    && !!error.body && typeof error.body === 'object' && 'error' in error.body
    && error.body.error === 'protocol_upgrade_required'
}

function responseError(status: number, body?: unknown, accountMode?: boolean): ThreadTransportError|CapacityError {
  // Explicit hosts own their authentication state. Only the legacy workspace
  // session may trigger the application's global expiry event.
  if(status===401&&accountMode===undefined&&isAccountAuthMode()&&typeof window!=='undefined'){
    window.dispatchEvent(new CustomEvent('capstone-auth-expired'))
  }
  const capacity=parseCapacityFailure(body&&typeof body==='object'&&'detail' in body?body.detail:undefined)
  if(capacity)return new CapacityError('服务端容量限制已触发。',capacity.dimension as CapacityKey,capacity.limit,capacity.actual,capacity.location||capacity.phase||'transport.response',{mode:capacity.mode||'normal',source:capacity.source||'application_capacity'})
  const record=body&&typeof body==='object'?(body as Record<string,unknown>):null
  const detail=record&&record.detail&&typeof record.detail==='object'?(record.detail as Record<string,unknown>):null
  const msg=typeof record?.message==='string'&&record.message
    ? record.message
    : (typeof detail?.message==='string'&&detail.message ? detail.message : '')
  return new ThreadTransportError(status, versionError(body)
    ? '应用与会话协议版本不兼容，请更新应用后重新打开会话。'
    : (msg || `Thread 服务请求失败（${status}）。`), body)
}

async function checkResponseVersion(response: Response, requestedVersion = THREAD_VERSION): Promise<void> {
  const version = response.headers.get(THREAD_VERSION_HEADER)
  // Older v1 servers do not echo a version. Their strict body parsers still apply.
  if (response.ok && ((version !== null && version !== requestedVersion) || (requestedVersion === '2' && version === null))) {
    await response.body?.cancel().catch(() => undefined)
    throw responseError(409, { error: 'thread_version_mismatch' })
  }
}

async function boundedResponseText(response:Response,key:CapacityKey,maximumBytes=applicationCapacity(key)):Promise<string>{
  if(!response.body)return ''
  const reader=response.body.getReader(),decoder=new TextDecoder()
  let text='',total=0
  try{
    while(true){const {value,done}=await reader.read();if(done)break
      total+=value.byteLength
      if(total>maximumBytes){await reader.cancel();throw new CapacityError(`超过应用容量 ${key}：当前 ${total}，上限 ${maximumBytes} 字节。`,key,maximumBytes,total)}
      text+=decoder.decode(value,{stream:true})
    }
    return text+decoder.decode()
  }finally{reader.releaseLock()}
}

async function verifiedFileBytes(response:Response,size:number,digest:string,key:CapacityKey='artifact_file_bytes'):Promise<Uint8Array> {
  if(!response.ok)throw new Error('文件暂时无法读取')
  if(!Number.isSafeInteger(size)||size<0||exceedsCapacity(size,key)||!/^[a-f0-9]{64}$/.test(digest))throw new Error('文件信息无效')
  const reader=response.body?.getReader()
  if(!reader)throw new Error('文件内容缺失')
  const chunks:Uint8Array[]=[];let total=0
  try {
    while(true){const {value,done}=await reader.read();if(done)break;total+=value.byteLength
      if(total>size){await reader.cancel();throw new Error('文件大小不符')}
      chunks.push(value)
    }
  }finally{reader.releaseLock()}
  if(total!==size)throw new Error('文件不完整')
  const bytes=new Uint8Array(total);let offset=0
  for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length}
  const actual=await sha256Hex(bytes)
  if(actual!==digest)throw new Error('文件校验失败')
  return bytes
}

async function writeVerifiedStream(response:Response,size:number,digest:string,write:(chunk:Uint8Array)=>Promise<void>){
  if(!Number.isSafeInteger(size)||size<1||!/^[a-f0-9]{64}$/.test(digest))throw new Error('文件信息无效')
  const reader=response.body?.getReader()
  if(!reader)throw new Error('文件内容缺失')
  const hasher=incrementalSha256.create()
  let total=0
  try{
    while(true){
      const {value,done}=await reader.read()
      if(done)break
      total+=value.byteLength
      if(total>size){await reader.cancel();throw new Error('文件大小不符')}
      hasher.update(value)
      await write(value)
    }
  }finally{reader.releaseLock()}
  if(total!==size)throw new Error('文件不完整')
  if(hasher.hex()!==digest)throw new Error('文件校验失败')
}

/** HTTP adapter for the negotiated Thread API; payload parsing remains in the client. */
export class HttpThreadTransport implements ThreadTransport {
  async createMission(body:MissionCreate){return parseMission(await this.request('/api/v1/control/missions',{method:'POST',headers:{'Idempotency-Key':body.operation_id},body:JSON.stringify(body),signal:AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms'))}),this.workspaceName,body.origin.thread_id)}
  async mission(missionId:string,threadId:string){const mission=parseMission(await this.request('/api/v1/control/missions/'+encodeURIComponent(missionId),{signal:AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms'))}),this.workspaceName,threadId);if(mission.missionId!==missionId)throw new Error('Mission 身份不匹配。');return mission}
  async resumeMission(missionId:string,threadId:string,revision:number,operationId:string) {
    const receipt=await this.request('/api/v1/control/missions/'+encodeURIComponent(missionId)+'/commands',{
      method:'POST',headers:{'Idempotency-Key':operationId},
      body:JSON.stringify({schema:'capstone-control-mission-command/1',operation_id:operationId,
        mission_id:missionId,expected_revision:revision,kind:'resume',payload:{}}),
      signal:AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms')),
    }) as {schema?:unknown;operation_id?:unknown;mission?:unknown}
    if(receipt?.schema!=='capstone-control-mission-receipt/1'||receipt.operation_id!==operationId)
      throw new Error('Mission 恢复回执无效。')
    const mission=parseMission(receipt.mission,this.workspaceName,threadId)
    if(mission.missionId!==missionId)throw new Error('Mission 身份不匹配。')
    return mission
  }
  private controlDocument(value:unknown){const goal=parseControlGoal(value);if(goal.workspace!==this.workspaceName)throw new Error('长期目标不属于当前工作空间。');return goal}
  private controlRequest(path:string,init:RequestInit={}){return this.request('/api/v1/control/goals'+path,{...init,signal:AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms'))})}
  async controlGoals(after?:string){
    const query=new URLSearchParams({include_missions:'true'})
    if(after)query.set('after',after)
    const page=parseControlGoals(await this.controlRequest('?'+query))
    if(page.goals.some(g=>g.workspace!==this.workspaceName))throw new Error('目标列表不属于当前工作空间。')
    return page
  }
  async controlGoal(id:string){const goal=this.controlDocument(await this.controlRequest('/'+encodeURIComponent(id)+'?include_missions=true'));if(goal.goal_id!==id)throw new Error('目标身份不匹配。');return goal}
  async controlEvents(id:string,after=0,through?:number){
    if(!Number.isSafeInteger(after)||after<0||(through!==undefined&&(!Number.isSafeInteger(through)||through<after)))throw new Error('控制事件读取边界无效')
    const query=new URLSearchParams({after:String(after),limit:'50'})
    if(through!==undefined)query.set('through',String(through))
    return parseControlEvents(await this.controlRequest('/'+encodeURIComponent(id)+'/events?'+query),this.workspaceName,id,after,through)
  }
  async createControlGoal(body:ControlGoalCreate){return this.controlDocument(await this.controlRequest('',{method:'POST',body:JSON.stringify(body)}))}
  async controlGoalCommand(body:ControlCommand){
    const result=await this.controlRequest('/'+encodeURIComponent(body.goal_id)+'/commands',{method:'POST',body:JSON.stringify(body)})
    if(!result||typeof result!=='object'||!('schema' in result)||result.schema!=='capstone-control-receipt/1'||!('goal' in result)||!('operation_id' in result)||result.operation_id!==body.operation_id)throw new Error('目标控制回执无效')
    const goal=this.controlDocument(result.goal)
    if(goal.goal_id!==body.goal_id)throw new Error('目标控制回执身份不匹配。')
    return {goal}
  }
  readonly workspaceName:string
  private get workspaceHeaders():Record<string,string>{return this.workspaceName==='enterprise'?{}:{'Capstone-Workspace':encodeURIComponent(this.workspaceName)}}
  readonly workspaceConnectionsScope:object
  readonly connectionState: ThreadTransportState = 'live'
  private readonly base: string
  private readonly resourcePath: string
  private gridThreadId?:string
  forThread(threadId:string){
    const scoped=new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,this.protocolVersion,this.workspaceName,this.accountMode)
    scoped.gridThreadId=threadId
    return scoped
  }
  gatewayMapPage(thread:string, after:number, signal:AbortSignal) {
    return this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/gateway-map?after=${after}`,{signal},4*1024*1024,'event_page_bytes')
  }
  workspaceGatewayMapPage(connectionId:string, instanceId:string, after:number, signal:AbortSignal) {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId, after:String(after)})
    return this.request(`/api/v1/gateway-knowledge/map?${query}`,{signal},4*1024*1024,'event_page_bytes',false)
  }
  gatewayKnowledgeSummary(connectionId:string, instanceId:string, signal?:AbortSignal):Promise<GatewayKnowledgeSummary> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    return this.request(`/api/v1/gateway-knowledge/summary?${query}`,{signal},undefined,undefined,false) as Promise<GatewayKnowledgeSummary>
  }
  gatewayKnowledgeDossier(connectionId:string, instanceId:string, catalogRevision?:string, signal?:AbortSignal):Promise<GatewayInstanceDossierResponse> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    if (catalogRevision) query.set('catalog_revision', catalogRevision)
    return this.request(`/api/v1/gateway-knowledge/dossier?${query}`,{signal},undefined,undefined,false) as Promise<GatewayInstanceDossierResponse>
  }
  patchGatewayDossierItem(kind:'recipe'|'quirk', itemId:string, connectionId:string, instanceId:string, patch:{pinned?:boolean;user_note?:string|null;status?:'active'|'needs_revalidation'}):Promise<{item:GatewayDossierRecipe|GatewayDossierQuirk}> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    return this.request(`/api/v1/gateway-knowledge/dossier/${encodeURIComponent(kind)}/${encodeURIComponent(itemId)}?${query}`,{
      method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(patch),
    },undefined,undefined,false) as Promise<{item:GatewayDossierRecipe|GatewayDossierQuirk}>
  }
  deleteGatewayDossierItem(kind:'recipe'|'quirk', itemId:string, connectionId:string, instanceId:string):Promise<{deleted:string}> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    return this.request(`/api/v1/gateway-knowledge/dossier/${encodeURIComponent(kind)}/${encodeURIComponent(itemId)}?${query}`,{method:'DELETE'},undefined,undefined,false) as Promise<{deleted:string}>
  }
  deleteWorkspaceAlignmentCard(cardId:string, connectionId:string, instanceId:string):Promise<{deleted:string}> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    return this.request(`/api/v1/gateway-knowledge/alignment-cards/${encodeURIComponent(cardId)}?${query}`,{method:'DELETE'},undefined,undefined,false) as Promise<{deleted:string}>
  }
  exportRecipeSliceViewProposal(itemId:string, connectionId:string, instanceId:string, catalogRevision?:string):Promise<Record<string,unknown>> {
    const query = new URLSearchParams({connection_id:connectionId, instance_id:instanceId})
    if (catalogRevision) query.set('catalog_revision', catalogRevision)
    return this.request(`/api/v1/gateway-knowledge/dossier/recipe/${encodeURIComponent(itemId)}/proposal?${query}`,{method:'POST'},undefined,undefined,false) as Promise<Record<string,unknown>>
  }
  listAlignmentCards(thread:string, signal?:AbortSignal):Promise<{cards:AlignmentCard[]}>{
    return this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/alignment-cards`,{signal}) as Promise<{cards:AlignmentCard[]}>
  }
  saveAlignmentCard(thread:string, candidate:AlignmentCardCandidate, signal?:AbortSignal):Promise<{card:AlignmentCard}>{
    return this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/alignment-cards`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(candidate),signal}) as Promise<{card:AlignmentCard}>
  }
  deleteAlignmentCard(thread:string, cardId:string, signal?:AbortSignal):Promise<{deleted:string}>{
    return this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/alignment-cards/${encodeURIComponent(cardId)}`,{method:'DELETE',signal}) as Promise<{deleted:string}>
  }

  private get gridSourcePath(){return this.gridThreadId?`${this.resourcePath}/${encodeURIComponent(this.gridThreadId)}/grid-sources`:'/api/v1/grid-sources'}
  // Missing request headers mean v1. Wait for a visible server advertisement
  // before adding a custom header that older cross-origin servers cannot allow.
  // Never retry a write to discover protocol support.
  private versionAdvertised = false
  private async checkWorkspace(response:Response){
    if(this.workspaceName==='enterprise'||!response.ok)return
    let matches=false
    try{const echoed=response.headers.get('Capstone-Workspace');matches=echoed!==null&&normalizeWorkspaceName(decodeURIComponent(echoed))===this.workspaceName}catch{/* Reject an absent or malformed response scope. */}
    if(!matches){await response.body?.cancel().catch(()=>undefined);throw new ThreadTransportError(409,'服务端尚未确认当前工作空间，请更新后端后重试。')}
  }

  async listResourceReads(threadId:string,attemptId:string,cursor?:string,signal?:AbortSignal){
    if(cursor!==undefined)checkResourceReadCursor(cursor,threadId,attemptId)
    const query=new URLSearchParams({attempt_id:attemptId,limit:'20'})
    if(cursor)query.set('cursor',cursor)
    return parseResourceReadPage(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/resource-reads?${query}`,{signal}),threadId,attemptId)
  }
  async readResourceRead(threadId:string,readId:string,attemptId:string,signal?:AbortSignal){
    const item=parseResourceRead(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/resource-reads/${encodeURIComponent(readId)}`,{signal}),threadId,attemptId)
    if(item.read_id!==readId)throw new Error('资源读取回执身份不一致')
    return item
  }
  async workspaceConnections():Promise<WorkspaceConnections> {
    const value=await this.request('/api/v1/workspace/connections') as WorkspaceConnections
    if(!value||value.schema!=='capstone-workspace-connections/1')throw new Error('工作台连接信息无效')
    return {schema:value.schema,...(value.data_gateway===undefined?{}:{data_gateway:parseGatewayConnectionStatus(value.data_gateway)})}
  }

  private async gatewayRequest(action?:string,body?:unknown){
    const signal=AbortSignal.timeout(applicationCapacity('ui_network_status_timeout_ms')*(action?2:1))
    return this.gatewayOperation('/api/v1/workspace/gateways'+(action?'/'+action:''),action?{method:'POST',body:JSON.stringify(body??{}),signal}:{signal})
  }
  private async gatewayOperation(path:string,init:RequestInit={},threadVersion=true){
    try{return await this.request(path,init,applicationCapacity('event_page_bytes'),'event_page_bytes',threadVersion)}
    catch(error){
      if(error instanceof ThreadTransportError&&error.body&&typeof error.body==='object'&&'detail' in error.body){
        const detail=error.body.detail
        if(detail&&typeof detail==='object'&&'message' in detail&&typeof detail.message==='string'&&detail.message.length<=256)throw new Error(detail.message)
      }
      throw error
    }
  }
  async gatewayConnections(){return parseGatewayConnections(await this.gatewayRequest())}
  async refreshGatewayConnections(){return parseGatewayConnections(await this.gatewayRequest('refresh'))}
  async refreshGatewayContract(){return parseGatewayConnections(await this.gatewayRequest('reload'))}
  async selectGatewayConnection(id:string|null){return parseGatewayConnections(await this.gatewayRequest('select',{id}))}
  async threadGatewayConnections(threadId:string){return parseGatewayConnections(await this.gatewayOperation(`${this.resourcePath}/${encodeURIComponent(threadId)}/gateways`))}
  async selectThreadGatewayConnection(threadId:string,id:string|null){return parseGatewayConnections(await this.gatewayOperation(`${this.resourcePath}/${encodeURIComponent(threadId)}/gateways/select`,{method:'POST',body:JSON.stringify({id})}))}
  async refreshThreadGatewayConnections(threadId:string){return parseGatewayConnections(await this.gatewayOperation(`${this.resourcePath}/${encodeURIComponent(threadId)}/gateways/refresh`,{method:'POST',body:'{}'}))}
  async refreshThreadGatewayContract(threadId:string){return parseGatewayConnections(await this.gatewayOperation(`${this.resourcePath}/${encodeURIComponent(threadId)}/gateways/reload`,{method:'POST',body:'{}'}))}
  async probeGatewayConnection(input:GatewayConnectionInput){return parseGatewayProbe(await this.gatewayRequest('probe',input))}
  async addGatewayConnection(input:GatewayConnectionInput){return parseGatewayConnections(await this.gatewayRequest('add',input))}
  async removeGatewayConnection(id:string){return parseGatewayConnections(await this.gatewayRequest('remove',{id}))}
  async listWorkspaces(includeArchived=false,signal?:AbortSignal):Promise<WorkspaceListResponse>{
    const query=includeArchived?'?include_archived=true':''
    const value=await this.gatewayOperation('/api/v1/workspaces'+query,signal?{signal}:{},false) as WorkspaceListResponse
    if(!value||value.schema!=='capstone-workspaces/1'||!Array.isArray(value.workspaces))throw new Error('工作空间列表无效')
    return value
  }
  async createWorkspace(input:{name:string;display_name?:string;description?:string;visibility?:WorkspaceVisibility}):Promise<WorkspaceRecord>{
    const value=await this.gatewayOperation('/api/v1/workspaces',{method:'POST',body:JSON.stringify(input)},false) as {schema?:string;workspace?:WorkspaceRecord}
    if(!value||value.schema!=='capstone-workspace/1'||!value.workspace)throw new Error('创建工作空间返回无效')
    return value.workspace
  }
  async updateWorkspace(name:string,patch:{display_name?:string;description?:string;archived?:boolean;visibility?:WorkspaceVisibility}):Promise<WorkspaceRecord>{
    const value=await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}`,{method:'PATCH',body:JSON.stringify(patch)},false) as {schema?:string;workspace?:WorkspaceRecord}
    if(!value||value.schema!=='capstone-workspace/1'||!value.workspace)throw new Error('更新工作空间返回无效')
    return value.workspace
  }
  async setDefaultWorkspace(name:string):Promise<WorkspaceRecord>{
    const value=await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}/set-default`,{method:'POST',body:'{}'},false) as {schema?:string;workspace?:WorkspaceRecord}
    if(!value||value.schema!=='capstone-workspace/1'||!value.workspace)throw new Error('设置默认工作空间返回无效')
    return value.workspace
  }
  async listWorkspaceMembers(name:string,signal?:AbortSignal):Promise<WorkspaceMemberRecord[]>{
    const value=await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}/members`,signal?{signal}:{},false) as {schema?:string;members?:WorkspaceMemberRecord[]}
    if(!value||value.schema!=='capstone-workspace-members/1'||!Array.isArray(value.members))throw new Error('工作空间成员列表无效')
    return value.members
  }
  async listMemberCandidates(name:string,query='',signal?:AbortSignal):Promise<WorkspaceMemberCandidate[]>{
    const qs=query.trim()?`?q=${encodeURIComponent(query.trim())}`:''
    const value=await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}/member-candidates${qs}`,signal?{signal}:{},false) as {schema?:string;candidates?:WorkspaceMemberCandidate[]}
    if(!value||value.schema!=='capstone-workspace-member-candidates/1'||!Array.isArray(value.candidates))throw new Error('候选成员列表无效')
    return value.candidates
  }
  async upsertWorkspaceMember(name:string,userId:string,role:WorkspaceMemberRole):Promise<WorkspaceMemberRecord>{
    const value=await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}/members/${encodeURIComponent(userId)}`,{method:'PUT',body:JSON.stringify({role})},false) as {schema?:string;member?:WorkspaceMemberRecord}
    if(!value||value.schema!=='capstone-workspace-member/1'||!value.member)throw new Error('更新成员角色返回无效')
    return value.member
  }
  async removeWorkspaceMember(name:string,userId:string):Promise<void>{
    await this.gatewayOperation(`/api/v1/workspaces/${encodeURIComponent(name)}/members/${encodeURIComponent(userId)}`,{method:'DELETE'},false)
  }

  constructor(
    baseUrl: string,
    private readonly token: string,
    private readonly fetcher: typeof fetch = fetch,
    resourcePath = '/api/v1/threads',
    private readonly protocolVersion: '1' | '2' = '1',
    workspaceName = currentWorkspaceName(),
    private readonly accountMode?: boolean,
  ) {
    // Browser fetch requires its Window receiver, including direct file reads.
    this.fetcher = fetcher.bind(globalThis)
    this.base = baseUrl.trim().replace(/\/$/, '')
    if (this.base && !/^https?:\/\/[^/]+$/.test(this.base)) throw new Error('API 地址无效')
    if (!/^\/[^?]+$/.test(resourcePath)) throw new Error('Thread 资源路径无效')
    this.resourcePath = resourcePath.replace(/\/$/, '')
    this.workspaceName=normalizeWorkspaceName(workspaceName)
    this.workspaceConnectionsScope=workspaceScope(this.base,this.token)
  }

  private async managedResourceRequest(path:string,init:RequestInit={}){
    try{return await this.request(path,init)}catch(error){
      if(error instanceof ThreadTransportError&&error.body&&typeof error.body==='object'&&'detail' in error.body){
        const detail=error.body.detail
        if(detail&&typeof detail==='object'&&'code' in detail&&typeof detail.code==='string'&&/^[a-z][a-z0-9_]{0,95}$/.test(detail.code)){
          const effect='executed' in detail?(detail.executed===false?'；未执行':detail.executed===null?'；执行结果未知，请勿直接重试':''):''
          throw new Error(`资源操作失败：${detail.code}${effect}`)
        }
      }
      throw error
    }
  }
  async debugStatus(threadId:string,signal?:AbortSignal){
    const value=await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/debug/status`,{signal}) as Record<string,unknown>
    if(value?.thread_id!==threadId||value.enabled!==true)throw new Error('调试入口不可用。')
    const investigation=value.investigation as {investigation_id?:unknown;objective?:unknown;observation?:{
      attempt_id:string;through:number;first_failure:{seq:number;type:string}|null};diagnosis?:{
        answer?:unknown;status?:unknown;finding?:{summary?:unknown}}}|null
    const observation=investigation?.observation
    const finding=observation?(observation.first_failure?
      `执行轮次 ${observation.attempt_id} 的首条公开异常为 #${observation.first_failure.seq}（${observation.first_failure.type}）。`:
      `执行轮次 ${observation.attempt_id} 截至事件 #${observation.through} 未记录公开失败事件。`):''
    return {timelineExport:value.timeline_export===true, canReviewExport:value.can_review_export===true,
      sessionHandoffExport:value.session_handoff_export===true,
      investigationId:typeof investigation?.investigation_id==='string'?investigation.investigation_id:null,
      objective:typeof investigation?.objective==='string'?investigation.objective:null,
      diagnosisStatus:typeof investigation?.diagnosis?.status==='string'?investigation.diagnosis.status:null,
      finding:typeof investigation?.diagnosis?.answer==='string'&&investigation.diagnosis.answer.trim()?investigation.diagnosis.answer:
        typeof investigation?.diagnosis?.finding?.summary==='string'?investigation.diagnosis.finding.summary:finding}
  }
  async downloadDebugSession(threadId: string, streamToFile = false) {
    const filename = 'capstone-debug-session.zip'
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/session-handoff`
    type SaveHandle = {createWritable: () => Promise<WritableStream<Uint8Array>>}
    const picker = (globalThis as {showSaveFilePicker?: (options: {suggestedName: string}) => Promise<SaveHandle>}).showSaveFilePicker
    if (streamToFile && picker) {
      const handle = await picker({suggestedName: filename})
      const response = await this.streamRequest(path)
      if (!response.body) throw new Error('调试包内容缺失。')
      await response.body.pipeTo(await handle.createWritable())
      return
    }
    const response = await this.streamRequest(path)
    const size = Number(response.headers.get('Content-Length'))
    if (!Number.isSafeInteger(size) || size <= 0 || exceedsCapacity(size, 'artifact_file_bytes')) {
      await response.body?.cancel()
      throw Object.assign(new Error(picker ? '调试包超过浏览器内下载上限，可直接保存到文件。'
        : '请使用支持直接保存大文件的浏览器下载此调试包。'), {name: picker ? 'DebugStreamSaveRequired' : 'Error'})
    }
    const blob = await response.blob()
    if (blob.size !== size) throw new Error('调试包下载不完整。')
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  async debugSourceVersion(threadId:string){
    const path=`${this.resourcePath}/${encodeURIComponent(threadId)}/debug/sources`
    const result=await this.request(path,{method:'POST'}).catch(error=>{
      if(error instanceof ThreadTransportError&&error.status===405)return this.request(path)
      throw error
    }) as Record<string,unknown>
    if(result.status==='matched'&&typeof result.gateway_revision==='string')return '当前网关源码 '+result.gateway_revision
    if(result.status==='source_missing'&&result.sync_status==='unavailable')return '网关源码尚未入库。自动同步未完成，可重新核对。摘要 '+result.gateway_revision
    if(result.status==='source_missing')return '当前网关的源码尚未入库。摘要 '+result.gateway_revision+'。导入对应发布包后可重新核对。'
    if(result.status==='unreported')return '当前网关尚未声明源码摘要。'
    return '当前网关连接不可用。'
  }
  async startDebugInvestigation(threadId:string,objective:string,key:string){
    const path=`${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations`
    const receipt=await this.request(path,{method:'POST',headers:{'Idempotency-Key':key},body:JSON.stringify({objective,scope:'session'})}) as Record<string,unknown>
    if(typeof receipt?.investigation_id!=='string'||!receipt.investigation_id)throw new Error('调查登记回执缺少标识。')
    return receipt.investigation_id
  }
  async runDebugDiagnosis(threadId: string, investigationId: string,
    onProgress: (message: string, report: DebugProgressReport) => void = () => {}) {
    return this.watchDebugDiagnosis(threadId, investigationId, onProgress, {submit: true})
  }
  async watchDebugDiagnosis(threadId: string, investigationId: string,
    onProgress: (message: string, report: DebugProgressReport) => void, {submit = false, signal}: {submit?: boolean; signal?: AbortSignal} = {}) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/diagnose`
    const deadline = Date.now() + 60000
    const requestSignal = (ms: number) => signal ? AbortSignal.any([signal, AbortSignal.timeout(ms)]) : AbortSignal.timeout(ms)
    let result = await this.request(path, {method: submit ? 'POST' : 'GET', signal: requestSignal(5000)}) as Record<string, unknown>
    while ((result.status === 'queued' || result.status === 'running') && Date.now() < deadline) {
      const report = debugProgressReport(result)
      const update = result.finding as {summary?: unknown} | undefined
      onProgress(typeof update?.summary === 'string' ? update.summary :
        result.status === 'queued' ? '等待诊断执行' : 'Pi 正在核对证据', report)
      await waitForRetry(1000, signal)
      result = await this.request(path, {signal: requestSignal(5000)}) as Record<string, unknown>
    }
    const report = debugProgressReport(result)
    if (report.rows.length || report.durationMs !== undefined) {
      onProgress(result.status === 'completed' ? '诊断已完成' : '已读取运行步骤', report)
    }
    if (result.status === 'queued' || result.status === 'running') throw new Error('诊断尚未结束，请用 /debug status 查看结果。')
    const finding = result.finding as {summary?: unknown} | undefined
    const saved = typeof finding?.summary === 'string' && finding.summary.trim()
      ? `\n\n**已保存的阶段结论**\n\n${finding.summary}` : ''
    if (result.status === 'cancelled') throw new Error('诊断已停止。' + saved)
    if (result.status === 'unknown') throw new Error('执行结果未知。' + saved)
    if (result.failure_code === 'diagnosis_preparation_failed') throw new Error('诊断材料准备失败，Pi 尚未执行。')
    if (result.failure_code === 'diagnosis_executor_rejected') throw new Error('Pi 在执行前拒绝了诊断请求。请核对执行器和调查工具配置。')
    if (typeof result.answer !== 'string' || !result.answer.trim()) throw new Error('诊断未返回最终结论。' + saved)
    return result.answer
  }
  async debugHistory(threadId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations`
    const result = await this.request(path) as {investigations: {investigation_id: string; objective: string; status: string | null}[]}
    return result.investigations
  }
  async debugDiagnosis(threadId: string, investigationId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/diagnose`
    return this.request(path) as Promise<{answer?: string; status: string; finding?: {summary?: string}}>
  }
  async stopDebugDiagnosis(threadId: string, investigationId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/diagnose`
    return this.request(path, {method: 'DELETE'}) as Promise<{status: string}>
  }
  async debugSnapshots(threadId: string, investigationId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/snapshots`
    const result = await this.request(path) as {snapshots: {snapshot_id: string; status: string | null}[]}
    return result.snapshots
  }
  async debugSnapshotFinding(threadId: string, investigationId: string, snapshotId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/snapshots/${encodeURIComponent(snapshotId)}/finding`
    const result = await this.request(path) as {finding: DebugSnapshotFinding | null}
    return result.finding
  }
  async debugEvidence(threadId: string, investigationId: string, snapshotId?: string) {
    const query = snapshotId ? '?snapshot_id=' + encodeURIComponent(snapshotId) : ''
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/evidence${query}`
    const response = await this.streamRequest(path, undefined, snapshotId ? 'GET' : 'POST')
    return boundedResponseText(response, 'event_page_bytes', applicationCapacity('event_page_bytes'))
  }
  async reviewDebugExport(threadId: string, investigationId: string, snapshotId: string,
    review: {diagnosis_markdown: string; reproduction: Record<string, unknown>} | null) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/snapshots/${encodeURIComponent(snapshotId)}/reviewed-export`
    await this.request(path, {method: review ? 'PUT' : 'DELETE',
      ...(review ? {body: JSON.stringify(review)} : {})})
  }
  async debugProbe(threadId: string, investigationId: string,
    tool: string, args: Record<string, unknown>) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/probe`
    return this.request(path, {method: 'POST',
      body: JSON.stringify({tool, arguments: args}), signal: AbortSignal.timeout(40000)})
  }
  async debugHistoricalSource(threadId: string, investigationId: string) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/sources`
    type Source = {revision?: string; status?: string}
    const result = await this.request(path) as {capstone?: Source; data_gateway?: Source}
    const describe = (name: string, source?: Source) => {
      if (!source?.revision) return name + ' · 历史轮次未记录源码版本'
      const state = source.status === 'archive_verified' ? '源码已校验' : '源码档案缺失或校验失败'
      return `${name} · ${state} ${source.revision}`
    }
    return [describe('Capstone', result.capstone), describe('data-gateway', result.data_gateway)].join('。')
  }
  async debugSourcePage(threadId: string, investigationId: string, query: URLSearchParams) {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/debug/investigations/${encodeURIComponent(investigationId)}/source?${query}`
    return this.request(path) as Promise<{revision: string; files?: string[]; next_offset?: number | null; lines?: string[]; first_line?: number}>
  }
  async debugTimeline(threadId:string,attemptId:string,after:number,through?:number){
    const path=`${this.resourcePath}/${encodeURIComponent(threadId)}/debug/attempts/${encodeURIComponent(attemptId)}/timeline?after=${after}`+(through===undefined?'':`&through=${through}`)
    const page=await this.request(path) as Record<string,unknown>
    if(page?.thread_id!==threadId||page.attempt_id!==attemptId||!Array.isArray(page.events)||
        typeof page.next_after!=='number'||!Number.isSafeInteger(page.next_after)||page.next_after<after||
        typeof page.has_more!=='boolean'||(page.has_more&&page.next_after===after))throw new Error('调试记录分页无效。')
    const events=page.events.map(event=>{
      if(!Number.isSafeInteger(event?.seq)||typeof event?.type!=='string'||typeof event?.occurred_at!=='string')throw new Error('调试事件格式无效。')
      return {seq:event.seq as number,type:event.type as string,occurred_at:event.occurred_at as string}
    })
    if(typeof page.through!=='number'||!Number.isSafeInteger(page.through)||page.through<page.next_after||
        (through!==undefined&&through!==page.through))throw new Error('调试记录快照无效。')
    return {events,nextAfter:page.next_after,hasMore:page.has_more,through:page.through}
  }
  async listManagedResources(){return this.managedResourceRequest('/api/v1/managed-resources')}
  async readManagedResourceOperation(requestId:string){return this.managedResourceRequest(`/api/v1/managed-resources/operations/${encodeURIComponent(requestId)}`)}
  async manageResource(operation:string,document:Record<string,unknown>){return this.managedResourceRequest(`/api/v1/managed-resources/operations/${encodeURIComponent(operation)}`,{method:'POST',body:JSON.stringify(document)})}

  private get requestCredentials(): RequestCredentials {
    return (this.accountMode ?? isAccountAuthMode()) ? 'include' : 'omit'
  }
  private get csrfHeaders(): Record<string, string> {
    return (this.accountMode ?? isAccountAuthMode()) ? { 'X-Capstone-CSRF': '1' } : {}
  }

  private async request(path: string, init: RequestInit = {}, maximumBytes=applicationCapacity('event_page_bytes'),capacityKey:CapacityKey='event_page_bytes',threadVersion=true): Promise<unknown> {
    if(typeof init.body==='string')assertCapacity(new TextEncoder().encode(init.body).byteLength,'command_bytes')
    const response = await fetchWithReadRetry(this.base + path, {
      ...init,
      credentials: this.requestCredentials, cache: 'no-store',
      headers: {
        ...this.workspaceHeaders,
        ...this.csrfHeaders,
        ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
        ...(threadVersion && (this.versionAdvertised || this.protocolVersion === '2') ? { [THREAD_VERSION_HEADER]: this.protocolVersion } : {}),
      },
    }, this.fetcher)
    if(path===this.resourcePath||path.startsWith(this.resourcePath+'/')||path.startsWith('/api/v1/control/'))await this.checkWorkspace(response)
    if(threadVersion)await checkResponseVersion(response, this.protocolVersion)
    if(response.status===204)return undefined
    if(threadVersion)this.versionAdvertised = response.ok && response.headers.get(THREAD_VERSION_HEADER) === this.protocolVersion
    const text = await boundedResponseText(response,capacityKey,maximumBytes)
    let body: unknown = undefined
    try {
      body = JSON.parse(text) as unknown
    } catch {
      if (!response.ok) throw new ThreadTransportError(response.status, `Thread 服务请求失败（${response.status}）。`)
      throw new ThreadTransportError(response.status, 'Thread 响应不是有效 JSON。')
    }
    if (!response.ok) throw responseError(response.status, body, this.accountMode)
    return body
  }

  private async streamRequest(path: string, signal?: AbortSignal, method?: 'GET' | 'POST'): Promise<Response> {
    const response = await fetchWithReadRetry(this.base + path, {
      signal, method, credentials: this.requestCredentials, cache: 'no-store',
      headers: { ...this.workspaceHeaders, ...this.csrfHeaders, ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
        ...(this.versionAdvertised || this.protocolVersion === '2' ? { [THREAD_VERSION_HEADER]: this.protocolVersion } : {}) },
    }, this.fetcher)
    await this.checkWorkspace(response)
    await checkResponseVersion(response, this.protocolVersion)
    this.versionAdvertised = response.ok && response.headers.get(THREAD_VERSION_HEADER) === this.protocolVersion
    if (!response.ok) {
      const text = await response.text()
      let body: unknown
      try { body = JSON.parse(text) as unknown } catch { body = undefined }
      throw responseError(response.status, body, this.accountMode)
    }
    return response
  }

  getSnapshot(threadId: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}`, { signal })
  }

  async getInstructionTakeover(threadId:string,signal?:AbortSignal) {
    return parseInstructionTakeover(await this.request(
      `${this.resourcePath}/${encodeURIComponent(threadId)}/instruction-takeover`, {signal},
    ))
  }

  getInputCatalog(threadId: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/input-catalog`, { signal })
  }

  readHistory(threadId: string, beforeEventSeq?: number, signal?: AbortSignal, priority?: 'low'): Promise<unknown> {
    const query = new URLSearchParams({ limit: String(applicationCapacity('history_page_items')) })
    if (beforeEventSeq !== undefined) query.set('before', String(beforeEventSeq))
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/history?${query}`, { signal, priority })
  }

  readConversationHistory(threadId: string, before: number, signal?: AbortSignal): Promise<unknown> {
    const query = new URLSearchParams({ before: String(before), limit: String(applicationCapacity('history_page_items')), view: 'conversation' })
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/history?${query}`, { signal })
  }

  async readProcessProducts(threadId: string, before?: number, signal?: AbortSignal) {
    const query = new URLSearchParams({limit:String(applicationCapacity('history_page_items')), ...(before === undefined ? {} : {before:String(before)})})
    return parseProcessProducts(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/products?${query}`, {signal}), threadId, before)
  }

  readTaskDiagram(threadId: string, attemptId: string, signal?: AbortSignal) {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/attempts/${encodeURIComponent(attemptId)}/task-diagram?focused=true`,
      {signal}, applicationCapacity('control_document_bytes'), 'control_document_bytes')
  }

  readModelContextSnapshot(threadId:string,attemptId:string,ref:string,index?:number,signal?:AbortSignal):Promise<unknown> {
    const query=index===undefined?'':`?index=${index}`
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/attempts/${encodeURIComponent(attemptId)}/context-snapshots/${encodeURIComponent(ref)}${query}`,{signal})
  }

  async readAttemptRecords(threadId: string, attemptId: string, after = 0, signal?: AbortSignal,
      limit = Math.min(applicationCapacity('native_record_count'), applicationCapacity('history_page_items'))) {
    if (!Number.isSafeInteger(after) || after < 0) throw new Error('任务记录游标无效')
    const query = new URLSearchParams({ after: String(after), limit: String(limit) })
    const body = await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/attempts/${encodeURIComponent(attemptId)}/records?${query}`, { signal, priority: 'high' })
    return parseAttemptRecords(body, threadId, attemptId, after)
  }

  readNetworkEvents(threadId: string, signal?: AbortSignal, contextId?: string, attemptId?: string): Promise<unknown> {
    const query = new URLSearchParams()
    if (contextId) query.set('context_id', contextId)
    if (attemptId) query.set('attempt_id', attemptId)
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/network-events${query.size ? `?${query}` : ''}`, { signal })
  }

  async getModels(threadId: string, signal?: AbortSignal): Promise<unknown> {
    try { return await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/models`, { signal }) }
    catch (cause) { if (cause instanceof ThreadTransportError && cause.status === 404) return null; throw cause }
  }

  async listThreads(archived = false, before?: string, signal?: AbortSignal): Promise<ThreadListPage> {
    const query = new URLSearchParams({ archived: String(archived), limit: String(applicationCapacity('ui_session_page_items')) })
    if (before) query.set('before', before)
    try { return parseThreadListPage(await this.request(`${this.resourcePath}?${query}`, { signal })) }
    catch (cause) {
      if (this.protocolVersion !== '1' || !isThreadVersionError(cause)) throw cause
      // A mixed list needs v2, but the selected v1 conversation must keep its own protocol.
      return new HttpThreadTransport(this.base, this.token, this.fetcher, this.resourcePath, '2',this.workspaceName)
        .listThreads(archived, before, signal)
    }
  }

  async archiveThread(threadId: string, archived: boolean, signal?: AbortSignal):Promise<ThreadDescriptor> {
    try{return parseThreadDescriptor(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/archive`, {
      method: 'POST', signal, body: JSON.stringify({ archived }),
    }))}catch(error){if(this.protocolVersion==='2'||!isThreadVersionError(error))throw error;return new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,'2',this.workspaceName).archiveThread(threadId,archived,signal)}
  }

  async readSessionPins(){return this.request('/api/v1/workspace/session-pins')}
  async writeSessionPins(operation:{thread_id:string;pinned:boolean}|{import:string[]}){return this.request('/api/v1/workspace/session-pins',{method:'PUT',body:JSON.stringify(operation)})}
  async cleanupThread(threadId:string){await this.request(`/api/v1/workspace/session-pins/cleanup/${encodeURIComponent(threadId)}`,{method:'DELETE'})}

  async deleteThread(threadId:string,signal?:AbortSignal):Promise<void> {
    try{await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}`,{method:'DELETE',signal})}
    catch(error){if(this.protocolVersion==='2'||!isThreadVersionError(error))throw error;await new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,'2',this.workspaceName).deleteThread(threadId,signal)}
  }

  async getSessionManagementSnapshot(threadId:string):Promise<{run:{run_id:string};session_title?:{revision:number}}> {
    let value:unknown
    try{value=await this.getSnapshot(threadId)}catch(error){
      if(!isThreadVersionError(error))throw error
      value=await new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,'2',this.workspaceName).getSnapshot(threadId)
    }
    const row=value as {run?:{run_id?:unknown};session_title?:{revision:number}}
    if(typeof row?.run?.run_id!=='string')throw new Error('会话信息暂不可用')
    return {run:{run_id:row.run.run_id},session_title:row.session_title}
  }

  async getThreadMetadata(threadId: string, signal?: AbortSignal): Promise<{ archived: boolean }> {
    const body = await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/metadata`, { signal })
    if (!body || typeof body !== 'object' || !('archived' in body) || typeof body.archived !== 'boolean') throw new Error('会话状态无效')
    return { archived: body.archived }
  }

  getCatalog(threadId: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/catalog`, { signal })
  }

  createThread(modelId?: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(this.resourcePath, {
      method: 'POST', signal, body: JSON.stringify(modelId ? { model_id: modelId } : {}),
    })
  }

  getSessionCatalog(signal?: AbortSignal): Promise<unknown> {
    return this.request('/api/v1/thread-catalog', {signal})
  }

  async readProductIndex(threadId:string,query:ProductQuery={},signal?:AbortSignal) {
    const params=new URLSearchParams({limit:String(applicationCapacity('product_page_items'))})
    if(query.cursor)params.set('cursor',query.cursor)
    if(query.workId!==undefined)params.set('work_id',query.workId===null?'legacy':query.workId)
    return parseProductIndex(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/product-index?${params}`,{signal}),threadId)
  }
  async discoverProductSeries(ref:ProductRef,signal?:AbortSignal){
    ref=parseProductRef(ref)
    const body=object(await this.request(`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-series/discover`,{method:'POST',body:JSON.stringify({product:ref}),signal}),['series'])
    return body.series===null?null:parseSeries(body.series,ref.thread_id)
  }
  async commandProductSeries(thread:string,command:SeriesCommand){
    const state=parseSeries(await this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/product-series/commands`,{method:'POST',body:JSON.stringify(command),headers:{'Idempotency-Key':command.idempotency_key}}),thread)
    if(state.series_id!==command.series_id)throw new Error('系列身份不匹配。')
    return state
  }
  async productSources(ref:ProductRef,signal?:AbortSignal){
    ref=parseProductRef(ref)
    const body=object(await this.request(`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-series/sources`,{method:'POST',body:JSON.stringify({product:ref}),signal}),['sources'])
    return parseContextProductRefs(body.sources,ref.thread_id)
  }
  async compareProducts(original:ProductRef,revised:ProductRef,signal?:AbortSignal){
    original=parseProductRef(original);revised=parseProductRef(revised,original.thread_id)
    return parseComparison(await this.request(`${this.resourcePath}/${encodeURIComponent(original.thread_id)}/product-comparisons`,{method:'POST',body:JSON.stringify({original_ref:original,revised_ref:revised}),signal}),original,revised)
  }
  async seriesMembers(thread:string,series:string,after?:string,signal?:AbortSignal){
    const query=new URLSearchParams({limit:String(Math.min(20,applicationCapacity('product_page_items')))})
    if(after)query.set('after',after)
    const body=object(await this.request(`${this.resourcePath}/${encodeURIComponent(thread)}/product-series/${encodeURIComponent(series)}/members?${query}`,{signal}),['members','next_cursor'])
    if(!Array.isArray(body.members)||body.members.length>20||body.next_cursor!==null&&typeof body.next_cursor!=='string'||body.next_cursor===after)throw new Error('系列分页响应无效。')
    return {members:body.members.map(ref=>parseProductRef(ref,thread)),next_cursor:body.next_cursor as string|null}
  }
  async readResultRows(ref:ProductRef,table:string,offset=0,signal?:AbortSignal,limit=32){
    ref=parseProductRef(ref)
    return parseRowPage(await this.request(`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-index/table-page`,{method:'POST',body:JSON.stringify({ref,table_id:table,offset,limit}),signal}),ref,table,offset,limit)
  }
  async prepareResultRows(ref:ProductRef,table:string,rows:string[],columns:string[],signal?:AbortSignal){
    ref=parseProductRef(ref)
    const selection=parseRowSelection(await this.request(`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-index/row-selection`,{method:'POST',body:JSON.stringify({ref,table_id:table,row_ids:rows,column_ids:columns}),signal}),ref)
    if(selection.table_id!==table||JSON.stringify(selection.row_ids)!==JSON.stringify([...rows].sort(compareRowIds))||selection.column_ids.length!==columns.length||selection.column_ids.some(id=>!columns.includes(id)))throw new Error('表格选择响应不符')
    return selection
  }
  async readProductBlocks(ref:ProductRef,jobId?:string,offset=0,signal?:AbortSignal) {
    ref=parseProductRef(ref)
    if(!Number.isSafeInteger(offset)||offset<0)throw new Error('段落分页无效')
    const path=`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-block-indexes`
    const job=parseBlockJob(await this.request(jobId?`${path}/${encodeURIComponent(jobId)}`:path,
      jobId?{signal}:{method:'POST',body:JSON.stringify({ref}),signal}),ref,jobId)
    if(job.state!=='ready')return {job}
    const limit=Math.min(20,applicationCapacity('product_page_items'))
    const page=parseBlockPage(await this.request(`${path}/${encodeURIComponent(job.job_id)}/blocks?offset=${offset}&limit=${limit}`,{signal}),ref,job.job_id,offset)
    return {job,page}
  }
  async readProductMetadata(reference:ProductRef,signal?:AbortSignal) {
    const ref=parseProductRef(reference)
    const body=await this.request(`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-index/resolve?metadata_only=true`,{method:'POST',body:JSON.stringify({ref}),signal})
    return parseProductMetadata(body,ref)
  }
  async resolveProduct(reference:ProductRef,signal?:AbortSignal) {
    const ref=parseProductRef(reference)
    const path=`${this.resourcePath}/${encodeURIComponent(ref.thread_id)}/product-index/resolve`
    if(ref.origin==='native_file'||ref.origin==='task_delivery'){
      const {entry}=await this.readProductMetadata(ref,signal)
      if(entry.byte_size===null)throw new Error('文件大小缺失')
      assertCapacity(entry.byte_size,'product_bytes','product.resolve.bytes')
      const response=await this.fetcher(this.base+path,{signal,method:'POST',body:JSON.stringify({ref}),credentials:this.requestCredentials,cache:'no-store',
        headers:{...this.workspaceHeaders,...this.csrfHeaders,...(this.token?{Authorization:`Bearer ${this.token}`}:{}),
          'Capstone-Thread-Version':this.protocolVersion,'Content-Type':'application/json',Accept:'application/octet-stream'}})
      await this.checkWorkspace(response)
      await checkResponseVersion(response,this.protocolVersion)
      const bytes=await verifiedFileBytes(response,entry.byte_size,ref.digest,'product_bytes')
      return {entry,bytes,projection:null,record:null}
    }
    const body=await this.request(path,{method:'POST',body:JSON.stringify({ref}),signal},applicationCapacity('ui_product_resolution_bytes'),'ui_product_resolution_bytes')
    return parseProductResolution(body,ref)
  }

  async downloadProductsBundle(
    threadId: string,
    refs: readonly ProductRef[],
    bundleName?: string,
    signal?: AbortSignal,
  ): Promise<{ blob: Blob; fileName: string }> {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/products/bundle`
    const response = await this.fetcher(this.base + path, {
      signal,
      method: 'POST',
      credentials: this.requestCredentials,
      cache: 'no-store',
      headers: {
        ...this.workspaceHeaders,
        ...this.csrfHeaders,
        ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
        [THREAD_VERSION_HEADER]: this.protocolVersion,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        schema: 'capstone-product-bundle-request/1',
        refs,
        ...(bundleName ? { bundle_name: bundleName } : {}),
      }),
    })
    await this.checkWorkspace(response)
    await checkResponseVersion(response, this.protocolVersion)
    if (!response.ok) {
      const text = await response.text()
      let body: unknown
      try { body = JSON.parse(text) as unknown } catch { body = undefined }
      throw responseError(response.status, body, this.accountMode)
    }
    const disposition = response.headers.get('content-disposition') || ''
    const match = disposition.match(/filename="([^"]+)"/)
    return {
      blob: await response.blob(),
      fileName: match?.[1] || 'capstone-products.zip',
    }
  }

  async convertProduct(
    threadId: string,
    ref: ProductRef,
    targetFormat: string,
    options: ProductConvertOptions = {},
    signal?: AbortSignal,
  ): Promise<ProductConvertResult> {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/products/convert`
    const response = await this.fetcher(this.base + path, {
      signal,
      method: 'POST',
      credentials: this.requestCredentials,
      cache: 'no-store',
      headers: {
        ...this.workspaceHeaders,
        ...this.csrfHeaders,
        ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
        [THREAD_VERSION_HEADER]: this.protocolVersion,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ref,
        target_format: targetFormat,
        save_as_product: Boolean(options.saveAsProduct),
        ...(options.template ? { template: options.template } : {}),
      }),
    })
    await this.checkWorkspace(response)
    await checkResponseVersion(response, this.protocolVersion)
    if (!response.ok) {
      const text = await response.text()
      let body: unknown
      try { body = JSON.parse(text) as unknown } catch { body = undefined }
      throw responseError(response.status, body, this.accountMode)
    }
    if (options.saveAsProduct) {
      const data = await response.json() as { product: unknown; file_name: string; media_type: string; byte_size: number }
      return {
        saved: true,
        product: parseProductEntry(data.product, threadId),
        fileName: data.file_name,
        mediaType: data.media_type,
        byteSize: data.byte_size,
      }
    }
    const disposition = response.headers.get('content-disposition') || ''
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;\s]+)/i)
    const asciiMatch = disposition.match(/filename="([^"]+)"/)
    let fileName = `converted.${targetFormat}`
    if (utf8Match?.[1]) {
      try { fileName = decodeURIComponent(utf8Match[1]) } catch { fileName = asciiMatch?.[1] || fileName }
    } else if (asciiMatch?.[1]) {
      fileName = asciiMatch[1]
    }
    return {
      saved: false,
      blob: await response.blob(),
      fileName,
      mediaType: response.headers.get('content-type') || 'application/octet-stream',
    }
  }

  async readPptxOutline(threadId: string, ref: ProductRef, signal?: AbortSignal): Promise<PptxOutline> {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/products/pptx-outline`
    const body = await this.request(path, {
      method: 'POST',
      body: JSON.stringify({ ref }),
      signal,
    }) as PptxOutline
    if (!body || body.schema !== 'capstone-pptx-outline/1' || !Array.isArray(body.slides)) {
      throw new Error('PPTX 结构读取失败')
    }
    return body
  }

  async editProduct(threadId: string, payload: ProductEditPayload, signal?: AbortSignal): Promise<{ product: ProductEntry }> {
    const path = `${this.resourcePath}/${encodeURIComponent(threadId)}/products/edit`
    const body = await this.request(path, {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }) as { schema?: string; product?: unknown }
    if (!body || body.schema !== 'capstone-product-edited/1') {
      throw new Error('保存修订版本失败')
    }
    return { product: parseProductEntry(body.product, threadId) }
  }

  async uploadThreadMaterial(threadId:string,file:File,signal?:AbortSignal):Promise<unknown> {
    const page=await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/materials`,{signal}) as {limits?:{max_file_bytes?:number;supported_extensions?:string[]}}
    const limit=page.limits?.max_file_bytes,extensions=page.limits?.supported_extensions
    if(!Number.isSafeInteger(limit)||!limit||limit<1||!Array.isArray(extensions))throw new Error('暂时无法读取资料上传范围，请重试')
    const extension=file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    if(!extensions.includes(extension))throw new Error(`支持的资料格式：${extensions.join('、')}`)
    if(file.size>limit)throw new Error(`单份资料不能超过 ${Math.ceil(limit/1024)} KiB`)
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/materials?filename=${encodeURIComponent(file.name)}`,{method:'POST',body:file,signal,headers:{'Content-Type':'application/octet-stream'}})
  }
  uploadThreadResource(threadId:string,file:File,options:Parameters<typeof transferResource>[3]) {
    return transferResource((path,init)=>this.request(path,init),`${this.resourcePath}/${encodeURIComponent(threadId)}/resource-uploads`,file,options)
  }
  async readStoredResources(threadId:string,signal?:AbortSignal,draft=false) {
    const resources:ReturnType<typeof parseStoredResources>=[]
    const cursors=new Set<string>(),identities=new Set<string>()
    let cursor:string|undefined,revision:number|undefined,bytes=0
    do{
      signal?.throwIfAborted()
      const params=new URLSearchParams({limit:'100',...(draft?{draft:'true'}:{}),...(cursor?{cursor}:{})})
      const raw=await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/resources?${params}`,{signal})
      const page=parseStoredResources(raw,threadId)
      const metadata=raw as {revision?:number;next_cursor?:unknown}
      if(metadata.revision!==undefined){
        if(!Number.isSafeInteger(metadata.revision)||metadata.revision<0||(revision!==undefined&&metadata.revision!==revision))throw new Error('资源目录已变化，请重新读取。')
        revision=metadata.revision
      }else if(cursor)throw new Error('资源分页版本无效。')
      bytes+=new TextEncoder().encode(JSON.stringify(raw)).byteLength
      assertCapacity(bytes,'control_document_bytes','resource.directory')
      for(const item of page){
        if(identities.has(item.resource_id))throw new Error('资源分页返回重复文件。')
        identities.add(item.resource_id);resources.push(item)
      }
      const next=metadata.next_cursor
      if(next===undefined||next===null)return resources // Older hosts return one complete page.
      if(typeof next!=='string'||!next||next.length>1024||cursors.has(next)||!page.length||revision===undefined)throw new Error('资源分页游标无效。')
      cursors.add(next);cursor=next
    }while(cursor)
    return resources
  }
  async readThreadResource(threadId:string,file:{resource_id:string;size_bytes:number;sha256:string;version?:number},signal?:AbortSignal):Promise<Uint8Array> {
    if(!/^resource_[a-f0-9]{32}$/.test(file.resource_id)||!Number.isSafeInteger(file.size_bytes)||file.size_bytes<1||!/^[a-f0-9]{64}$/.test(file.sha256))throw new Error('资源身份无效')
    assertCapacity(file.size_bytes,'artifact_file_bytes','resource.content')
    const response=await this.streamRequest(this.resourceContentPath(threadId,file),signal)
    return verifiedFileBytes(response,file.size_bytes,file.sha256,'artifact_file_bytes')
  }
  async saveThreadResource(threadId:string,file:{resource_id:string;file_name:string;size_bytes:number;sha256:string;version?:number},signal?:AbortSignal):Promise<void> {
    if(!/^resource_[a-f0-9]{32}$/.test(file.resource_id)||!file.file_name||!Number.isSafeInteger(file.size_bytes)||!/^[a-f0-9]{64}$/.test(file.sha256))throw new Error('资源身份无效')
    if(file.size_bytes<=applicationCapacity('artifact_file_bytes'))throw new Error('此文件可在读取后直接保存。')
    const picker=(globalThis as {showSaveFilePicker?:(options?:{suggestedName?:string})=>Promise<{createWritable:()=>Promise<{write:(data:Uint8Array)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>}>}>}).showSaveFilePicker
    if(!picker)throw new Error(`此文件超过浏览器内可校验读取的容量（${applicationCapacity('artifact_file_bytes')} 字节）。请使用支持直接保存的浏览器下载。`)
    let handle:{createWritable:()=>Promise<{write:(data:Uint8Array)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>}>}
    try{handle=await picker({suggestedName:file.file_name})}
    catch(cause){if(cause instanceof DOMException&&cause.name==='AbortError')throw new Error('已取消保存。');throw cause}
    const writable=await handle.createWritable()
    try{
      const response=await this.streamRequest(this.resourceContentPath(threadId,file),signal)
      await writeVerifiedStream(response,file.size_bytes,file.sha256,chunk=>writable.write(chunk))
      await writable.close()
    }catch(cause){await writable.abort().catch(()=>undefined);throw cause}
  }
  private resourceContentPath(threadId:string,file:{resource_id:string;version?:number}) {
    const version=file.version??1
    if(!Number.isSafeInteger(version)||version<1)throw new Error('资源版本无效')
    const path=`${this.resourcePath}/${encodeURIComponent(threadId)}/resources/${encodeURIComponent(file.resource_id)}/content`
    return version===1?path:`${path}?version=${version}`
  }
  cancelResourceUpload(threadId:string,uploadId:string,signal?:AbortSignal) {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/resource-uploads/${encodeURIComponent(uploadId)}`,{method:'DELETE',signal})
  }
  removeThreadMaterial(threadId:string,materialId:string,signal?:AbortSignal):Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/materials/${encodeURIComponent(materialId)}`,{method:'DELETE',signal})
  }

  async readNativeArtifacts(threadId:string,attemptId:string,after=0,signal?:AbortSignal) {
    if(!Number.isSafeInteger(after)||after<0)throw new Error('文件目录游标无效')
    return parseNativeArtifacts(await this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/attempts/${encodeURIComponent(attemptId)}/artifacts?after=${after}`,{signal}),threadId,attemptId,after)
  }
  async readNativeArtifact(artifact:NativeArtifact,signal?:AbortSignal):Promise<Uint8Array> {
    const item=parseNativeArtifact(artifact,artifact.thread_id,artifact.attempt_id)
    const response=await this.fetcher(this.base+item.download_url,{signal,credentials:this.requestCredentials,cache:'no-store',headers:{...this.workspaceHeaders,...(this.token?{Authorization:`Bearer ${this.token}`} : {}),'Capstone-Thread-Version':this.protocolVersion}})
    await this.checkWorkspace(response)
    return verifiedFileBytes(response,item.size_bytes,item.sha256)
  }

  async readDeliveryFile(threadId:string,artifactId:string,revision:number,size:number,digest:string,signal?:AbortSignal):Promise<Uint8Array> {
    if(!/^delivery_[a-f0-9]{32}$/.test(artifactId)||!Number.isSafeInteger(revision)||revision<1)throw new Error('交付版本无效')
    const response=await this.fetcher(`${this.base}${this.resourcePath}/${encodeURIComponent(threadId)}/deliveries/${artifactId}/revisions/${revision}/content`,{signal,credentials:this.requestCredentials,cache:'no-store',headers:{...this.workspaceHeaders,...(this.token?{Authorization:`Bearer ${this.token}`} : {}),'Capstone-Thread-Version':this.protocolVersion}})
    await this.checkWorkspace(response)
    return verifiedFileBytes(response,size,digest,'delivery_file_bytes')
  }

  readDeliveries(threadId:string,before?:number,signal?:AbortSignal):Promise<unknown> {
    const query=new URLSearchParams({limit:String(applicationCapacity('product_page_items'))});if(before!==undefined)query.set('before',String(before))
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/deliveries?${query}`,{signal})
  }
  publishDelivery(threadId:string,request:Record<string,unknown>):Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/deliveries`,{method:'POST',body:JSON.stringify(request),headers:{'Idempotency-Key':String(request.idempotency_key)}})
  }
  async readDeliveryContent(threadId:string,artifactId:string,revision:number,signal?:AbortSignal):Promise<string> {
    const response=await this.fetcher(`${this.base}${this.resourcePath}/${encodeURIComponent(threadId)}/deliveries/${encodeURIComponent(artifactId)}/revisions/${revision}/content`,{signal,credentials:this.requestCredentials,cache:'no-store',headers:{...this.workspaceHeaders,...(this.token?{Authorization:`Bearer ${this.token}`} : {}),'Capstone-Thread-Version':this.protocolVersion}})
    if(!response.ok)throw new Error('交付文件暂时无法读取')
    await this.checkWorkspace(response)
    const content=await boundedResponseText(response,'delivery_file_bytes')
    return content
  }

  createSession(selection: {session_type:'grid-analysis'|'enterprise-research'|'general-chat'; model_id?:string}, signal?:AbortSignal):Promise<unknown> {
    return this.request(this.resourcePath, {method:'POST',signal,body:JSON.stringify(selection)})
  }

  async gridCasePage(
    query: import('./GridCaseWorkspace').GridCaseQuery,
    signal?: AbortSignal,
  ): Promise<import('./GridCaseWorkspace').GridCasePage> {
    if (!this.gridThreadId) throw new Error('需要会话绑定的数据网关')
    const body: Record<string, unknown> = { kind: query.kind, page: query.page }
    if (query.grid !== undefined && query.grid.trim() !== '') body.grid = query.grid.trim()
    if (query.history_at !== undefined && query.history_at.trim() !== '') body.history_at = query.history_at.trim()
    const raw = await this.request(
      this.gridSourcePath + '/data-gateway/cases',
      { method: 'POST', signal, body: JSON.stringify(body) },
      4 * 1024 * 1024,
      'event_page_bytes',
      Boolean(this.gridThreadId),
    )
    return parseGridCasePage(raw)
  }

  async executeGridCase(
    request: import('./GridCaseWorkspace').GridCaseExecuteRequest,
    signal?: AbortSignal,
  ): Promise<import('./GridCaseWorkspace').GridCaseExecutionResult> {
    if (!this.gridThreadId) throw new Error('需要会话绑定的数据网关')
    const body: Record<string, unknown> = {
      case_item: request.case_item,
      action: request.action,
      ...(request.engine ? { engine: request.engine } : {}),
      ...(request.force_refresh ? { force_refresh: true } : {}),
      ...(request.expected_revision !== undefined ? { expected_revision: request.expected_revision } : {}),
    }
    const raw = await this.request(
      this.gridSourcePath + '/data-gateway/cases/execute',
      { method: 'POST', signal, body: JSON.stringify(body) },
      4 * 1024 * 1024,
      'event_page_bytes',
      Boolean(this.gridThreadId),
    )
    return parseGridCaseExecutionResult(raw)
  }

  gridSourceScopes(signal?:AbortSignal) {
    return this.request(this.gridSourcePath+'/data-gateway/scopes',{signal},4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId))
      .then(parseGridSourceScopes).catch(cause=>{
        if(cause instanceof ThreadTransportError)throw new Error('电网范围目录暂时无法读取。')
        throw cause
      })
  }

  electricalModels(signal?:AbortSignal):Promise<unknown> {
    return this.request(this.gridSourcePath+'/data-gateway/electrical/models',{signal},4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId))
  }
  electricalOpen(query:Record<string,unknown>,signal?:AbortSignal):Promise<unknown> {
    return this.request(this.gridSourcePath+'/data-gateway/electrical/open',{method:'POST',signal,body:JSON.stringify(query)},4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId))
  }
  electricalRead(query:{view_ref:string;stream:string;cursor?:string;limit?:number},signal?:AbortSignal):Promise<unknown> {
    return this.request(this.gridSourcePath+'/data-gateway/electrical/read',{method:'POST',signal,body:JSON.stringify(query)},4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId))
  }
  electricalJob(job_ref:string,signal?:AbortSignal):Promise<unknown> {
    return this.request(this.gridSourcePath+'/data-gateway/electrical/job',{method:'POST',signal,body:JSON.stringify({job_ref})},4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId))
  }

  gridSourceTopology(query: GridSourceQuery, signal?: AbortSignal) {
    return this.request(this.gridSourcePath+'/data-gateway/topology', {
      method:'POST', signal, body:JSON.stringify(query),
    },4*1024*1024,'event_page_bytes',Boolean(this.gridThreadId)).then(parseGridSourcePage).catch(cause=>{
      if(cause instanceof ThreadTransportError)throw new Error(cause.status===409
        ?'源拓扑版本已变化，请重新加载。':cause.status===400?'源拓扑读取范围无效，请重新选择对象。':'源拓扑暂时无法读取，请稍后重新加载。')
      throw cause
    })
  }

  renameSession(threadId:string,runId:string,revision:number,text:string,commandId:string,idempotencyKey:string):Promise<unknown> {
    const transport=new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,'2',this.workspaceName)
    return transport.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/commands`,{method:'POST',headers:{'Idempotency-Key':idempotencyKey},body:JSON.stringify({schema:'capstone-command/2',thread_id:threadId,run_id:runId,command_id:commandId,idempotency_key:idempotencyKey,kind:'rename_session',target:{kind:'session_title',id:threadId,expected_revision:revision},payload:{text}})})
  }

  setSessionSkills(threadId:string,runId:string,revision:number,skills:import('./sessionSkills').SessionSkill[],commandId:string,idempotencyKey:string):Promise<unknown> {
    const transport=new HttpThreadTransport(this.base,this.token,this.fetcher,this.resourcePath,'2',this.workspaceName)
    return transport.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/commands`,{method:'POST',headers:{'Idempotency-Key':idempotencyKey},body:JSON.stringify({schema:'capstone-command/2',thread_id:threadId,run_id:runId,command_id:commandId,idempotency_key:idempotencyKey,kind:'set_session_skills',target:{kind:'session_skills',id:threadId,expected_revision:revision},payload:{skills}})})
  }

  createWorkThread(signal?: AbortSignal): Promise<unknown> {
    if (this.protocolVersion !== '2') throw new Error('工作会话需要新版协议')
    return this.request(this.resourcePath, { method: 'POST', signal, body: JSON.stringify({}) })
  }

  readEvents(threadId: string, afterEventSeq: number, signal?: AbortSignal): Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(threadId)}/events?after=${afterEventSeq}`, { signal })
  }

  sendCommand(command: ThreadCommand | WorkCommand, signal?: AbortSignal): Promise<unknown> {
    return this.request(`${this.resourcePath}/${encodeURIComponent(command.thread_id)}/commands`, {
      method: 'POST', signal, body: JSON.stringify(command),
      headers: { 'Idempotency-Key': command.idempotency_key },
    })
  }

  sendWorkCommand(command: WorkCommand, signal?: AbortSignal): Promise<unknown> {
    return this.sendCommand(command, signal)
  }

  async *streamEvents(
    threadId: string, afterEventSeq: number, signal?: AbortSignal, onPreview?:(preview:ThinkingPreview)=>void,
  ): AsyncGenerator<EventEnvelope> {
    const response = await this.streamRequest(
      `${this.resourcePath}/${encodeURIComponent(threadId)}/events/stream?after=${afterEventSeq}&follow=1`,
      signal,
    )
    if (!response.body) throw new Error('Thread 事件流不可用')
    let cursor = afterEventSeq
    for await (const {data, eventName} of eventFrames(response.body)) {
      const payload = JSON.parse(data) as unknown
      if(eventName==='thinking_preview') {onPreview?.(parseThinkingPreview(payload,threadId));continue}
      if (eventName === 'protocol_upgrade_required') throw responseError(409, payload)
      if (eventName === 'resync_required') {
        throw new ThreadTransportError(409, 'Thread SSE requires resync.', payload)
      }
      const event = parseEventEnvelope(payload)
      if (event.threadId !== threadId) throw new Error('Thread 事件身份无效')
      if (event.eventSeq <= cursor) continue
      cursor = event.eventSeq
      if (event.eventType === 'attempt_completed' && event.visibility === 'public' && event.attemptId)
        recordAnswerArrival(event.attemptId)
      yield event
    }
  }
}


const debugOperations: Record<string, string> = {
  list: '列出网关回执', read: '读取网关回执', logs: '读取网关日志',
  source_files: '查找源码文件', source_lines: '读取源码行',
  session_records: '读取会话记录', session_gateway_receipts: '查回原网关回执', probe_data: '补查网关数据',
  capstone_records: '读取 Capstone 执行记录', capstone_excerpt: '续读执行摘要',
  publish_finding: '保存阶段结论',
}

const debugFailureReasons: Record<string, string> = {
  investigation_request_invalid: '参数未通过检查',
  historical_source_unavailable: '历史源码不可用',
  stored_excerpt_unavailable: '原记录未保存摘要',
  gateway_bound_instance_unavailable: '原网关连接不可用',
  investigation_read_unavailable: '调查记录暂不可读',
  finding_evidence_invalid: '结论引用未通过核验',
  diagnosis_not_running: '诊断已停止更新',
}

export type DebugSnapshotFinding = {
  summary: string
  next_step: string
  event_refs?: number[]
  gateway_refs?: string[]
  source_refs?: {repository: 'capstone' | 'data-gateway'; revision: string; path: string; line: number}[]
}

export type DebugProgressReport = {
  rows: {id: number; label: string; status: 'running' | 'completed' | 'failed' | 'unknown'; elapsedMs?: number; reason?: string}[]
  durationMs?: number
}

function debugProgressReport(result: Record<string, unknown>): DebugProgressReport {
  const report: DebugProgressReport = {rows: []}
  if (typeof result.duration_ms === 'number' && result.duration_ms >= 0) report.durationMs = result.duration_ms
  if (!Array.isArray(result.progress)) return report
  const pending = new Map<number, string>()
  for (const step of result.progress) {
    if (!step || !Number.isSafeInteger(step.seq) || typeof step.tool !== 'string') continue
    const label = typeof step.operation === 'string' && Object.hasOwn(debugOperations, step.operation)
      ? debugOperations[step.operation] : step.tool === 'agent_task_records_read' ? '读取目标执行记录' : '执行诊断工具'
    const key = step.tool + ':' + label
    if (step.stage === 'tool_started') {
      pending.set(step.seq, key)
      report.rows.push({id: step.seq, label, status: 'running'})
      continue
    }
    if (step.stage !== 'tool_finished' && step.stage !== 'tool_failed') continue
    const candidates = [...pending].filter(([, value]) => value === key)
    const call = Number.isSafeInteger(step.call_seq) ? step.call_seq
      : candidates[0]?.[0] ?? step.seq
    const reason = step.stage === 'tool_failed' && typeof step.failure_code === 'string'
      && Object.hasOwn(debugFailureReasons, step.failure_code) ? debugFailureReasons[step.failure_code] : undefined
    const row = {id: call, label, status: step.stage === 'tool_finished' ? 'completed' as const : 'failed' as const,
      ...(reason ? {reason} : {}),
      ...(typeof step.elapsed_ms === 'number' && step.elapsed_ms >= 0 ? {elapsedMs: step.elapsed_ms} : {})}
    const index = report.rows.findIndex(item => item.id === call)
    if (index >= 0) report.rows[index] = row
    else report.rows.push(row)
    pending.delete(call)
  }
  if (result.status !== 'running' && result.status !== 'queued') {
    for (const row of report.rows) {
      if (row.status === 'running') row.status = 'unknown'
    }
  }
  return report
}

const GRID_CASE_KINDS = new Set(['topology', 'branch', 'section', 'station_equivalent', 'full'])
const GRID_CASE_TIERS = new Set([
  'topology_only',
  'local_experiment',
  'station_equivalent_experiment',
  'full_operating_case',
])
const GRID_CASE_ACTIONS = new Set([
  'open_topology',
  'run_ac_powerflow',
  'run_section_recalc',
  'claim_full_operating_case',
])

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function parseGridCasePage(value: unknown): import('./GridCaseWorkspace').GridCasePage {
  if (
    !isPlainRecord(value) ||
    !Array.isArray(value.cases) ||
    typeof value.more !== 'boolean' ||
    typeof value.server_filtered !== 'boolean'
  ) {
    throw new Error('算例目录响应无效。')
  }
  if (
    value.supported_case_kinds !== undefined &&
    (!Array.isArray(value.supported_case_kinds) ||
      !value.supported_case_kinds.every(k => typeof k === 'string' && GRID_CASE_KINDS.has(k)))
  ) {
    throw new Error('算例目录响应无效。')
  }
  for (const row of value.cases) {
    if (
      !isPlainRecord(row) ||
      typeof row.case_id !== 'string' ||
      !row.case_id ||
      typeof row.grid !== 'string' ||
      !row.grid ||
      typeof row.name !== 'string' ||
      !row.name ||
      typeof row.observation_time !== 'string' ||
      !row.observation_time ||
      typeof row.kind !== 'string' ||
      !GRID_CASE_KINDS.has(row.kind) ||
      typeof row.demo_only !== 'boolean' ||
      typeof row.power_flow_ready !== 'boolean' ||
      typeof row.real_power_flow_ready !== 'boolean' ||
      (row.injection_verified !== undefined && typeof row.injection_verified !== 'boolean') ||
      (row.thermal_rating_verified !== undefined && typeof row.thermal_rating_verified !== 'boolean') ||
      !Array.isArray(row.engines) ||
      !row.engines.every(engine => typeof engine === 'string') ||
      typeof row.capability_tier !== 'string' ||
      !GRID_CASE_TIERS.has(row.capability_tier) ||
      !Array.isArray(row.allowed_actions) ||
      !row.allowed_actions.every(action => typeof action === 'string' && GRID_CASE_ACTIONS.has(action))
    ) {
      throw new Error('算例目录响应无效。')
    }
    if (row.kind === 'topology') {
      if (typeof row.model_ref !== 'string' || !row.model_ref) {
        throw new Error('算例目录响应无效。')
      }
    } else if (row.kind === 'branch') {
      if (
        !isFiniteNumber(row.vn_kv) ||
        row.vn_kv <= 0 ||
        !Array.isArray(row.ends) ||
        row.ends.length !== 2 ||
        !row.ends.every(end => typeof end === 'string' && end.length > 0) ||
        !Array.isArray(row.node_ids) ||
        row.node_ids.length !== 2 ||
        !row.node_ids.every(node => typeof node === 'string' && node.length > 0) ||
        !Array.isArray(row.measured) ||
        row.measured.length !== 2 ||
        !row.measured.every(
          terminal =>
            Array.isArray(terminal) &&
            terminal.length === 4 &&
            terminal.every(isFiniteNumber),
        )
      ) {
        throw new Error('算例目录响应无效。')
      }
    } else if (row.kind === 'section') {
      if (
        typeof row.member_count !== 'number' ||
        !Number.isSafeInteger(row.member_count) ||
        row.member_count < 1 ||
        !isFiniteNumber(row.reported)
      ) {
        throw new Error('算例目录响应无效。')
      }
    } else if (row.kind === 'station_equivalent') {
      const preview = row.preview
      if (
        !isPlainRecord(preview) ||
        !Array.isArray(preview.stations) ||
        preview.stations.length < 1 ||
        !preview.stations.every(s => typeof s === 'string' && s.trim().length > 0) ||
        typeof preview.buses !== 'number' ||
        !Number.isSafeInteger(preview.buses) ||
        preview.buses < 1 ||
        typeof preview.lines !== 'number' ||
        !Number.isSafeInteger(preview.lines) ||
        preview.lines < 1 ||
        !isFiniteNumber(preview.voltage_kv) ||
        preview.voltage_kv <= 0 ||
        typeof preview.boundaries !== 'number' ||
        !Number.isSafeInteger(preview.boundaries) ||
        preview.boundaries < 0
      ) {
        throw new Error('算例目录响应无效。')
      }
      if (
        (row.series_code !== undefined && typeof row.series_code !== 'string') ||
        (row.series_version !== undefined && typeof row.series_version !== 'string') ||
        (row.reference_case !== undefined && typeof row.reference_case !== 'boolean') ||
        (row.analysis !== undefined && typeof row.analysis !== 'string') ||
        (row.model_ref !== undefined && typeof row.model_ref !== 'string') ||
        (row.limitations !== undefined &&
          typeof row.limitations !== 'string' &&
          (!Array.isArray(row.limitations) || !row.limitations.every(item => typeof item === 'string')))
      ) {
        throw new Error('算例目录响应无效。')
      }
    }
  }
  return value as unknown as import('./GridCaseWorkspace').GridCasePage
}

const GRID_CASE_EXEC_STATUSES = new Set(['delivered', 'limited', 'blocked', 'stale_ignored'])
const GRID_CASE_EXEC_MODES = new Set(['refresh', 'recall', 'blocked', 'stale_ignored'])

function isNullableString(value: unknown): boolean {
  return value === undefined || value === null || typeof value === 'string'
}

function parseGridCaseExecutionResult(value: unknown): import('./GridCaseWorkspace').GridCaseExecutionResult {
  if (
    !isPlainRecord(value) ||
    value.schema !== 'capstone-grid-case-execution/1' ||
    typeof value.status !== 'string' ||
    !GRID_CASE_EXEC_STATUSES.has(value.status) ||
    typeof value.mode !== 'string' ||
    !GRID_CASE_EXEC_MODES.has(value.mode) ||
    typeof value.revision !== 'number' ||
    !Number.isSafeInteger(value.revision) ||
    value.revision < 0 ||
    typeof value.model_wakes !== 'number' ||
    !Number.isSafeInteger(value.model_wakes) ||
    value.model_wakes < 0 ||
    !isNullableString(value.case_id) ||
    (value.kind !== undefined &&
      value.kind !== null &&
      (typeof value.kind !== 'string' || !GRID_CASE_KINDS.has(value.kind))) ||
    !isNullableString(value.observation_time) ||
    !isNullableString(value.action) ||
    !isNullableString(value.engine) ||
    !isNullableString(value.artifact_ref) ||
    !isNullableString(value.input_ref) ||
    !isNullableString(value.model_revision) ||
    !isNullableString(value.selection_ref) ||
    !isNullableString(value.source_snapshot_ref) ||
    !isNullableString(value.scenario_revision) ||
    !isNullableString(value.authority_ref) ||
    !isNullableString(value.run_ref) ||
    !isNullableString(value.solver_status) ||
    !isNullableString(value.diagnostic_ref) ||
    !isNullableString(value.evidence_ref) ||
    !isNullableString(value.gap) ||
    typeof value.overlay_allowed !== 'boolean' ||
    typeof value.claim_full_operating_case !== 'boolean' ||
    !Array.isArray(value.next_offers) ||
    !value.next_offers.every(offer => typeof offer === 'string')
  ) {
    throw new Error('算例执行结果响应无效。')
  }
  if (value.metrics !== undefined && !isPlainRecord(value.metrics)) {
    throw new Error('算例执行结果响应无效。')
  }
  if (
    value.baseline_review !== undefined &&
    value.baseline_review !== null &&
    !isPlainRecord(value.baseline_review)
  ) {
    throw new Error('算例执行结果响应无效。')
  }
  if (value.section_recalc !== undefined && value.section_recalc !== null) {
    if (
      !isPlainRecord(value.section_recalc) ||
      !isFiniteNumber(value.section_recalc.reported_mw) ||
      !isFiniteNumber(value.section_recalc.computed_sum_mw) ||
      !isFiniteNumber(value.section_recalc.delta_mw) ||
      typeof value.section_recalc.member_count !== 'number' ||
      !Number.isSafeInteger(value.section_recalc.member_count) ||
      value.section_recalc.member_count < 1
    ) {
      throw new Error('算例执行结果响应无效。')
    }
  }
  return value as unknown as import('./GridCaseWorkspace').GridCaseExecutionResult
}
