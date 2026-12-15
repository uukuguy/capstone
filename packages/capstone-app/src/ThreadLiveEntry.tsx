import {applicationCapacity} from './applicationCapacity'
import { formatWorkspaceTitle } from './appBuild'
import { Activity, FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ThreadFixtureApp from './LazyThreadFixtureApp'
import { CapstoneThreadClient } from './threadClient'
import { CapstoneClient } from './api'
import { HttpThreadTransport, isProtocolUpgradeRequired, isThreadVersionError, ThreadTransportError } from './threadHttpTransport'
import ThreadWorkspace from './ThreadWorkspace'
import {ThreadProjectionStore} from './threadProjectionStore'
import {rememberWorkspaceThread,forgetWorkspaceThread} from './workspaceEntry'
import {currentWorkspaceName,LAST_WORKSPACE_KEY,switchWorkspaceLocation,workspaceThreadUrl} from './workspaceName'
import { parseNetworkDiagram } from './networkValidation'
import type { NetworkDiagram } from './types'
import { Plus } from 'lucide-react'
import { rotateStorageNamespace, storageNamespace } from './threadSessionState'
import { authLogout } from './authClient'
import AuthGate from './AuthGate'
import { getAuthSession, readThreadAccess as readServerThreadAccess, setAuthSession, subscribeAuthSession, type AuthUser, type ThreadAccessMode } from './threadAccess'
import WorkbenchPreparation from './WorkbenchPreparationView'
import { prepareWorkbench, type PreparationUpdate } from './workbenchPreparation'
import ThreadWorkAdapter from './ThreadWorkAdapter'
import type { ThreadListPage } from './threadManagement'
import SessionNavigation,{SessionAdjacentControls,navigateSession} from './SessionNavigation'
import {sessionManagement} from './sessionManagement'
import {useSessionCatalog,mergeSessionPage} from './sessionCatalog'
import WorkspaceSessionEntry from './WorkspaceSessionEntry'
import SessionNewPopover from './SessionNewPopover'
import {memorySessionLimit,isMemorySessionLimit,readSessionVisits,recordSessionVisit,retainSessions,SessionReadingProvider,type SessionVisits} from './workspaceSessionCache'
import WorkspaceNavigationFrame from './WorkspaceNavigationFrame'
import {useWorkspaceNavigation} from './workspaceNavigationContext'

const TOKEN_KEY = 'capstone.thread.operatorToken'

async function readThreadAccess(origin: string, signal: AbortSignal, workspaceAccess?: ThreadAccessMode): Promise<ThreadAccessMode> {
  const access = workspaceAccess ?? await readServerThreadAccess(origin, signal)
  return new URLSearchParams(window.location.search).get('operator') === '1' ? 'operator' : access
}
const initialPreparation: PreparationUpdate[] = [
  { component: 'api', status: 'preparing' },
  { component: 'database', status: 'waiting' },
  { component: 'worker:pandapower', status: 'waiting' },
  { component: 'worker:pypsa', status: 'waiting' },
]

function readToken(): string {
  try { return sessionStorage.getItem(TOKEN_KEY) || '' } catch { return '' }
}

function TokenPrompt({ onSubmit }: { onSubmit: (token: string) => void }) {
  const [value, setValue] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    const token = value.trim()
    if (!token) return
    if (readToken() !== token) rotateStorageNamespace()
    try { sessionStorage.setItem(TOKEN_KEY, token) } catch { /* memory-only fallback */ }
    onSubmit(token)
  }
  return <main className="thread-token-shell">
    <form className="thread-token-card" onSubmit={submit}>
      <span className="eyebrow">CAPSTONE / PRIVATE THREAD</span>
      <h1>连接 Thread</h1>
      <p>输入本地或受信任服务的 operator token。Token 只保存在当前浏览器会话中。</p>
      <label>Operator token<input aria-label="Operator token" type="password" value={value} onChange={(event) => setValue(event.target.value)} autoComplete="off" /></label>
      <button type="submit" disabled={!value.trim()}>连接</button>
    </form>
  </main>
}

export default function ThreadLiveEntry({ threadId, mode, presentation }: { threadId: string; mode?: 'work'; presentation?: 'workspace' | 'enterprise' }) {
  if (presentation) return <WorkspaceRouteEntry threadId={threadId} enterprise={presentation === 'enterprise'} />
  return mode === 'work' ? <WorkLiveEntry threadId={threadId} /> : <LegacyThreadLiveEntry threadId={threadId} />
}

function WorkspaceRouteEntry({ threadId, enterprise }: { threadId: string; enterprise: boolean }) {
  const [currentId, setCurrentId] = useState(threadId)
  const [visited,setVisited]=useState([threadId])
  const [namespace,setNamespace]=useState(()=>storageNamespace(import.meta.env.VITE_API_ORIGIN||''))
  const [limit,setLimit]=useState(memorySessionLimit)
  const recent=useRef([threadId])
  const visits=useRef<SessionVisits>({}),visitsNamespace=useRef('')
  const released=useRef(new Set<string>())
  useEffect(() => {
    if(visitsNamespace.current!==namespace){visits.current=recordSessionVisit(namespace,readSessionVisits(namespace),currentId);visitsNamespace.current=namespace}
    const navigate = () => {
      const id = new URLSearchParams(window.location.search).get('thread')||'new'
      released.current.delete(id)
      if(id!==currentId)visits.current=recordSessionVisit(namespace,visits.current,id)
      recent.current=retainSessions(recent.current.filter(value=>!released.current.has(value)),id,limit,visits.current)
      // Do not reorder retained DOM: moving an iframe reloads its document.
      setVisited(previous=>[...previous.filter(value=>recent.current.includes(value)),...(!previous.includes(id)?[id]:[])])
      setCurrentId(id)
    }
    const release=(event:WindowEventMap['capstone-session-released'])=>{
      const id=event.detail
      if(typeof id!=='string')return
      released.current.add(id)
      setVisited(previous=>previous.filter(value=>value===currentId||value!==id))
    }
    const resize=(event:WindowEventMap['capstone-session-cache-limit'])=>{
      const n=event.detail
      if(!isMemorySessionLimit(n))return
      setLimit(n);recent.current=retainSessions(recent.current,currentId,n,visits.current)
      setVisited(previous=>previous.filter(id=>recent.current.includes(id)))
    }
    const reset=()=>{setNamespace(storageNamespace(import.meta.env.VITE_API_ORIGIN||''));recent.current=[currentId];setVisited([currentId])}
    window.addEventListener('popstate', navigate)
    window.addEventListener('capstone-session-released',release)
    window.addEventListener('capstone-session-cache-limit',resize)
    window.addEventListener('capstone-thread-access-changed',reset)
    return () => {window.removeEventListener('popstate', navigate);window.removeEventListener('capstone-session-released',release);window.removeEventListener('capstone-session-cache-limit',resize);window.removeEventListener('capstone-thread-access-changed',reset)}
  }, [currentId,limit,namespace])
  return <WorkspaceNavigationFrame key={namespace} namespace={namespace} currentId={currentId} enterprise={enterprise}>{visited.map(id=><SessionReadingProvider key={`${namespace}.${id}`} namespace={namespace} threadId={id}><Activity mode={id===currentId?'visible':'hidden'}>
    {id==='new'?<WorkspaceSessionEntry onCreated={navigateSession}/>:<WorkspaceLiveEntry threadId={id}/>}
  </Activity></SessionReadingProvider>)}</WorkspaceNavigationFrame>
}

/** Read the host version before choosing a compatible presentation; reads never migrate a Thread. */
function WorkspaceLiveEntry({ threadId }: { threadId: string }) {
  const sharedNavigation=useWorkspaceNavigation()
  const workspaceName=currentWorkspaceName()
  const [token, setToken] = useState(readToken)
  const [authState, setAuthState] = useState(() => getAuthSession())
  const [resolved, setResolved] = useState<{threadId:string;version:1|2;access:ThreadAccessMode;store:ThreadProjectionStore}|null>(null)
  const origin=import.meta.env.VITE_API_ORIGIN||'',namespace=storageNamespace(origin)
  const [sessions,setSessions]=useSessionCatalog(namespace)
  const [needsToken, setNeedsToken] = useState(false)
  const [error, setError] = useState('')
  const [missing,setMissing]=useState(false)
  const [forbidden,setForbidden]=useState(false)
  const [access,setAccess]=useState<ThreadAccessMode>()
  const [retry, setRetry] = useState(0)
  useEffect(() => subscribeAuthSession(() => setAuthState(getAuthSession())), [])
  useEffect(() => {
    // React Activity resumes this effect. The existing adapter owns catch-up;
    // replacing its store would discard the retained reader and preview DOM.
    if(resolved?.threadId===threadId)return
    const controller = new AbortController()
    setError('');setMissing(false);setForbidden(false)
    // The mounted workspace already knows the connection mode. The snapshot
    // request still checks the current credentials and workspace on the server.
    void readThreadAccess(origin, controller.signal, retry === 0 ? sharedNavigation?.accessMode : undefined).then(async access => {
      if(controller.signal.aborted)return
      setAccess(access)
      const session = getAuthSession()
      setAuthState(session)
      if (access === 'operator' && !token) { if (!controller.signal.aborted) setNeedsToken(true); return }
      if (access === 'account' && !session.authenticated) return
      const authToken = access === 'operator' ? token : ''
      const transport=new HttpThreadTransport(origin,authToken,fetch,'/api/v1/threads','2',workspaceName)
      if(!sharedNavigation)void transport.listThreads(false,undefined,controller.signal).then(page=>{if(!controller.signal.aborted)setSessions(previous=>mergeSessionPage(previous,page))}).catch(()=>{/* The catalog cannot block opening a Thread. */})
      const readVersion = (version: '1' | '2') => new HttpThreadTransport(origin, authToken, fetch, '/api/v1/threads', version,workspaceName).getSnapshot(threadId, controller.signal)
      // Use an already admitted list entry only as a protocol hint. Never wait
      // for the list, or infer access or thread state from it.
      const knownV2 = sessions?.threads.some(item => item.threadId === threadId && item.minimumProtocolVersion === 2)
      let representation: unknown
      try { representation = await readVersion(knownV2 ? '2' : '1') }
      catch (cause) {
        if (knownV2 || !isThreadVersionError(cause) || controller.signal.aborted) throw cause
        representation = await readVersion('2')
      }
      const snapshot = representation as { schema?: unknown; minimum_protocol_version?: unknown }
      if (controller.signal.aborted) return
      const version=snapshot.schema==='capstone-thread-snapshot/1'&&(snapshot.minimum_protocol_version===undefined||snapshot.minimum_protocol_version===1)?1:snapshot.schema==='capstone-thread-snapshot/2'&&snapshot.minimum_protocol_version===2?2:null
      if(!version)throw new Error('会话协议版本暂不支持，请更新应用后重试。')
      const preparedTransport=new HttpThreadTransport(origin,authToken,fetch,'/api/v1/threads',version===2?'2':'1',workspaceName)
      const store=new ThreadProjectionStore(new CapstoneThreadClient(preparedTransport),`${namespace}.${threadId}`,{protocolVersion:version===2?'2':'1',progressive:true,onDemandHistory:version===2})
      await store.load(threadId,controller.signal,representation)
      if(controller.signal.aborted){store.dispose();return}
      setResolved({threadId,version,access,store})
      rememberWorkspaceThread(threadId)
    }).catch(cause => { if (!controller.signal.aborted){const status=cause instanceof ThreadTransportError?cause.status:0;const notFound=status===404;setMissing(notFound);setForbidden(status===403);if(notFound)forgetWorkspaceThread(threadId);setError(cause instanceof Error ? cause.message : '暂时无法读取会话。')} })
    return () => controller.abort()
  }, [threadId, token, retry, authState.mode, authState.authenticated])
  if (access === 'account' && !authState.authenticated && !sharedNavigation) {
    return <AuthGate apiOrigin={origin} bootstrapRequired={authState.bootstrapRequired} authProviders={authState.authProviders} onAuthenticated={(user: AuthUser) => setAuthSession({ ...getAuthSession(), mode: 'account', authenticated: true, bootstrapRequired: false, user })} />
  }
  if (needsToken && !token) return <TokenPrompt onSubmit={setToken} />
  if (!resolved&&error) return <UnavailableWorkspace message={error} missing={missing} forbidden={forbidden} token={access==='operator'?token:''} onRetry={()=>setRetry(value=>value+1)} />
  if (!resolved) return <ThreadWorkspace conversationOnly heading={<div className="thread-chat-heading"><h2>工作空间</h2></div>} sidebar={<nav className="thread-session-navigation" aria-label="任务会话"><SessionNewPopover onCreated={navigateSession}/><SessionNavigation items={sessions?.threads??[]} storageKey={namespace}/></nav>}><div className="workspace-preparing" role="status"><span className="spinner"/>正在准备会话…</div></ThreadWorkspace>
  return <div className="workspace-session-transition">
    {resolved.version === 1 ? <LegacyThreadLiveEntry key={resolved.threadId} threadId={resolved.threadId} workspace initialAccess={resolved.access} preparedStore={resolved.store}/> : <WorkLiveEntry threadId={resolved.threadId} recoveryOnly initialAccess={resolved.access} preparedStore={resolved.store}/>}
  </div>
}

function UnavailableWorkspace({message,missing,forbidden=false,token,onRetry}:{message:string;missing:boolean;forbidden?:boolean;token:string;onRetry:()=>void}){
  const sharedNavigation=useWorkspaceNavigation()
  const workspaceName=currentWorkspaceName()
  const origin=import.meta.env.VITE_API_ORIGIN||'',namespace=storageNamespace(origin)
  const [sessions,setSessions]=useSessionCatalog(namespace),[revision,setRevision]=useState(0),[switchingAccount,setSwitchingAccount]=useState(false)
  const authSession=getAuthSession()
  const recoveryWorkspace=authSession.user?.default_workspace||authSession.user?.personal_workspace||'enterprise'
  const transport=useMemo(()=>new HttpThreadTransport(origin,token,fetch,'/api/v1/threads','2',workspaceName),[origin,token])
  const handleSwitchAccount=useCallback(async ()=>{
    if(switchingAccount)return
    setSwitchingAccount(true)
    try{await authLogout(origin)}catch{/* Keep logout non-fatal. */}
    finally{
      setSwitchingAccount(false)
      try{localStorage.removeItem(LAST_WORKSPACE_KEY)}catch{/* ignore */}
      const current=getAuthSession()
      setAuthSession({...current,authenticated:false,user:null})
      if(typeof window!=='undefined'){
        window.history.replaceState({},'','/')
        window.dispatchEvent(new PopStateEvent('popstate'))
      }
    }
  },[origin,switchingAccount])
  useEffect(()=>{if(sharedNavigation)return;const abort=new AbortController();void transport.listThreads(false,undefined,abort.signal).then(page=>{if(!abort.signal.aborted)setSessions(previous=>mergeSessionPage(previous,page))}).catch(()=>{});return()=>abort.abort()},[transport,revision,!!sharedNavigation])
  return <ThreadWorkspace conversationOnly heading={<div className="thread-chat-heading"><h2>工作空间</h2></div>}
    sidebar={<nav className="thread-session-navigation" aria-label="任务会话"><SessionNewPopover onCreated={navigateSession}/><SessionNavigation items={sessions?.threads??[]} storageKey={namespace} actions={sessionManagement(transport,()=>setRevision(value=>value+1))}/></nav>}>
    <section className="session-entry" role="alert"><h2>{forbidden?'无权访问工作空间':'会话暂不可用'}</h2><p>{forbidden?'您没有权限访问当前工作空间或会话。':missing?'此会话不存在或已删除。请从左侧选择其他会话，或新建会话。':message}</p>
      {forbidden&&authSession.mode==='account'&&authSession.authenticated&&authSession.user&&(
        <p className="workspace-forbidden-identity">当前登录：{authSession.user.display_name}（{authSession.user.username}）</p>
      )}
      {forbidden
        ?<div className="workspace-forbidden-actions"><button type="button" onClick={()=>switchWorkspaceLocation(recoveryWorkspace)}>进入我的默认空间</button>{authSession.mode==='account'&&authSession.authenticated&&<button type="button" className="workspace-forbidden-switch-account" disabled={switchingAccount} onClick={()=>void handleSwitchAccount()}>{switchingAccount?'正在退出…':'切换账号'}</button>}</div>
        :<><button type="button" onClick={()=>navigateSession('new')}>进入新建会话</button><button type="button" onClick={()=>sharedNavigation?sharedNavigation.refreshCatalog():setRevision(value=>value+1)}>刷新会话列表</button>{!missing&&<button type="button" onClick={onRetry}>重新读取会话</button>}</>}
    </section>
  </ThreadWorkspace>
}

function WorkLiveEntry({ threadId, recoveryOnly = false,initialAccess,preparedStore }: { threadId: string; recoveryOnly?: boolean;initialAccess?:ThreadAccessMode;preparedStore?:ThreadProjectionStore }) {
  const workspaceName=currentWorkspaceName()
  useEffect(() => {
    if (recoveryOnly) return
    const previousTitle = document.title
    document.title = formatWorkspaceTitle(__CAPSTONE_BUILD__, { prefix: '企业任务', isProd: import.meta.env.PROD })
    return () => { document.title = previousTitle }
  }, [recoveryOnly])
  const [token, setToken] = useState(readToken)
  const [authState, setAuthState] = useState(() => getAuthSession())
  const [access, setAccess] = useState<ThreadAccessMode | null>(initialAccess??null)
  const [error, setError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)
  const origin = import.meta.env.VITE_API_ORIGIN || ''
  useEffect(() => subscribeAuthSession(() => setAuthState(getAuthSession())), [])
  useEffect(() => {
    if (initialAccess !== undefined) return
    const controller = new AbortController()
    setError(null)
    void readThreadAccess(origin, controller.signal).then(mode => {
      if (!controller.signal.aborted) {
        setAuthState(getAuthSession())
        setAccess(mode)
      }
    }).catch(() => {
      if (!controller.signal.aborted) setError('暂时无法连接任务工作台。')
    })
    return () => controller.abort()
  }, [initialAccess, origin, retry])
  const transport = useMemo(() => access === 'open' || (access === 'account' && authState.authenticated) || (access === 'operator' && token)
    ? new HttpThreadTransport(origin, access === 'operator' ? token : '', fetch, '/api/v1/threads', '2',workspaceName) : null,
  [access, origin, token, workspaceName, authState.authenticated])
  if (error) return <main className="thread-token-shell"><section className="thread-token-card" role="alert"><p>{error}</p><button type="button" onClick={() => setRetry(value => value + 1)}>重新连接</button></section></main>
  if (access === 'account' && !authState.authenticated && !recoveryOnly) {
    return <AuthGate apiOrigin={origin} bootstrapRequired={authState.bootstrapRequired} authProviders={authState.authProviders} onAuthenticated={(user: AuthUser) => setAuthSession({ ...getAuthSession(), mode: 'account', authenticated: true, bootstrapRequired: false, user })} />
  }
  if (access === 'operator' && !token) return <TokenPrompt onSubmit={setToken} />
  if (!transport) return <main className="thread-loading" role="status">正在连接任务工作台…</main>
  return <ThreadWorkAdapter transport={transport} threadId={threadId} namespace={storageNamespace(origin)} recoveryOnly={recoveryOnly} preparedStore={preparedStore}/>
}

function LegacyThreadLiveEntry({ threadId, workspace = false,initialAccess,preparedStore }: { threadId: string; workspace?: boolean;initialAccess?:ThreadAccessMode;preparedStore?:ThreadProjectionStore }) {
  const sharedNavigation=useWorkspaceNavigation()
  const workspaceName=currentWorkspaceName()
  const [token, setToken] = useState(readToken)
  const [authState, setAuthState] = useState(() => getAuthSession())
  const [accessMode, setAccessMode] = useState<ThreadAccessMode | null>(initialAccess??null)
  const preparedAccess = useRef(initialAccess)
  const [accessError, setAccessError] = useState<string | null>(null)
  const [accessRetry, setAccessRetry] = useState(0)
  const [preparation, setPreparation] = useState<PreparationUpdate[]>(initialPreparation)
  const [createdThreadId, setCreatedThreadId] = useState(threadId === 'new' ? '' : threadId)
  const [creating, setCreating] = useState(threadId === 'new')
  const [error, setError] = useState<string | null>(null)
  const [previewDiagram, setPreviewDiagram] = useState<NetworkDiagram | null>(null)
  const [archived, setArchived] = useState(false)
  const [disabledToolIds, setDisabledToolIds] = useState<string[]>([])
  const [sessionError, setSessionError] = useState(false)
  const [listReload,setListReload]=useState(0)
  const newInFlight = useRef(false)
  const apiOrigin = import.meta.env.VITE_API_ORIGIN || ''
  useEffect(() => subscribeAuthSession(() => setAuthState(getAuthSession())), [])
  const prepareConnection = useCallback((signal: AbortSignal, update: (value: PreparationUpdate) => void) =>
    prepareWorkbench(apiOrigin, signal, update), [apiOrigin])
  const hasAccess = accessMode === 'open' || (accessMode === 'account' && authState.authenticated) || (accessMode === 'operator' && Boolean(token))
  const effectiveToken = accessMode === 'operator' ? token : ''
  const transport = useMemo(
    () => hasAccess ? new HttpThreadTransport(apiOrigin,effectiveToken,fetch,'/api/v1/threads','1',workspaceName) : null,
    [apiOrigin, effectiveToken, hasAccess],
  )
  const client = useMemo(() => transport ? new CapstoneThreadClient(transport) : null, [transport])
  const creation = useRef<{ client: CapstoneThreadClient; request: ReturnType<CapstoneThreadClient['create']> } | null>(null)
  const authorityClient = useMemo(() => hasAccess ? new CapstoneClient(apiOrigin, effectiveToken) : null, [apiOrigin, effectiveToken, hasAccess])
  const namespace = useMemo(() => hasAccess ? storageNamespace(apiOrigin) : '', [apiOrigin, hasAccess])
  const [localSessions,setSessions]=useSessionCatalog(namespace)
  const sessions=sharedNavigation?.catalog??localSessions

  useEffect(() => {
    const refresh=()=>setListReload(value=>value+1)
    window.addEventListener('capstone-session-renamed',refresh)
    return()=>window.removeEventListener('capstone-session-renamed',refresh)
  },[])
  useEffect(() => {
    if (!workspace || !transport || sharedNavigation) return
    const abort = new AbortController()
    void transport.listThreads(false, undefined, abort.signal).then(page => { if (!abort.signal.aborted) { setSessions(previous=>mergeSessionPage(previous,page)); setSessionError(false) } })
      .catch(() => { if (!abort.signal.aborted) setSessionError(true) })
    return () => abort.abort()
  }, [transport, createdThreadId, workspace,listReload,!!sharedNavigation])

  useEffect(() => {
    const abort = new AbortController()
    const timeout = setTimeout(() => abort.abort(), applicationCapacity('ui_prepare_timeout_ms'))
    let active = true
    const accessFromParent = preparedAccess.current
    preparedAccess.current = undefined
    setAccessError(null)
    setPreparation(initialPreparation)
    void prepareWorkbench(apiOrigin, abort.signal, (update) => {
      if (active) setPreparation(before => before.some(item => item.component === update.component)
        ? before.map(item => item.component === update.component ? update : item) : [...before, update])
    }).then(() => accessFromParent ?? readThreadAccess(apiOrigin, abort.signal)).then((mode) => {
      if (active) {
        setAuthState(getAuthSession())
        setAccessMode(mode)
      }
    }).catch(() => {
      if (active) setAccessError('暂时无法连接工作台，请重试。')
    }).finally(() => clearTimeout(timeout))
    return () => { active = false; clearTimeout(timeout); abort.abort() }
  }, [apiOrigin, accessRetry])

  function selectThread(id: string, push = true) {
    setCreatedThreadId(id); setArchived(false); setError(null); setPreviewDiagram(null)
    if (push) {
      const url = new URL(window.location.href); url.searchParams.set('thread', id)
      window.history.pushState({}, '', url)
    }
  }

  const upgradeToWorkspaceRoute = useCallback(() => {
    if (workspace || !createdThreadId) return
    const url = new URL(window.location.href)
    url.searchParams.set('workspace', currentWorkspaceName())
    url.searchParams.set('thread', createdThreadId)
    url.searchParams.delete('thread-fixture')
    window.history.replaceState(window.history.state, '', url)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }, [workspace, createdThreadId])

  async function newThread() {
    if (!client || newInFlight.current) return
    newInFlight.current = true; setCreating(true); setError(null)
    try {
      const snapshot = await client.create('ieee39')
      selectThread(snapshot.threadId)
    } catch (cause) { setError(cause instanceof Error ? cause.message : '新建对话失败') }
    finally { newInFlight.current = false; setCreating(false) }
  }

  useEffect(() => {
    if(workspace)return
    const pop = () => {
      const id = new URLSearchParams(window.location.search).get('thread')
      if (id && id !== 'new') selectThread(id, false)
    }
    window.addEventListener('popstate', pop)
    return () => window.removeEventListener('popstate', pop)
  }, [])

  useEffect(() => {
    if (!transport || !createdThreadId) return
    const abort = new AbortController()
    void transport.getThreadMetadata(createdThreadId, abort.signal).then((metadata) => {
      if (!abort.signal.aborted) {
        setArchived(metadata.archived)
      }
    }).catch((cause) => {
      if (!abort.signal.aborted && !workspace && isProtocolUpgradeRequired(cause)) {
        upgradeToWorkspaceRoute()
      }
      /* Older hosts still enforce command admission themselves. */
    })
    return () => abort.abort()
  }, [transport, createdThreadId, workspace, upgradeToWorkspaceRoute])

  useEffect(() => {
    if (!client || threadId !== 'new' || createdThreadId) return
    let active = true
    setCreating(true); setError(null)
    // StrictMode replays the effect. Share its request rather than creating
    // a second, unused server Thread for the same entry.
    if (creation.current?.client !== client) creation.current = { client, request: client.create('ieee39') }
    void creation.current.request.then((snapshot) => {
      if (active) {
        setCreatedThreadId(snapshot.threadId)
        const url = new URL(window.location.href)
        url.searchParams.set('thread', snapshot.threadId)
        window.history.replaceState(window.history.state, '', url)
      }
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Thread 创建失败')
    }).finally(() => { if (active) setCreating(false) })
    return () => { active = false }
  }, [client, createdThreadId, threadId])

  useEffect(() => {
    if (!authorityClient || !createdThreadId) return
    let active = true
    void authorityClient.caseDiagram('pandapower-static-analysis', 'pandapower-scripted-task').then((raw) => {
      const diagram = parseNetworkDiagram(raw)
      if (active && diagram) setPreviewDiagram(diagram)
    }).catch(() => {
      // The Thread remains usable when the optional topology preview is unavailable.
    })
    return () => { active = false }
  }, [authorityClient, createdThreadId])

  if (accessError || accessMode === null) return <WorkbenchPreparation updates={preparation} error={accessError}
    onRetry={() => setAccessRetry(value => value + 1)} />
  if (accessMode === 'account' && !authState.authenticated && !workspace) {
    return <AuthGate apiOrigin={apiOrigin} bootstrapRequired={authState.bootstrapRequired} authProviders={authState.authProviders} onAuthenticated={(user: AuthUser) => setAuthSession({ ...getAuthSession(), mode: 'account', authenticated: true, bootstrapRequired: false, user })} />
  }
  if (accessMode === 'operator' && !token) return <TokenPrompt onSubmit={setToken} />
  if (error && !createdThreadId) return <main className="thread-token-shell"><div className="thread-token-card" role="alert"><h1>对话暂不可用</h1><p>{error}</p>{accessMode === 'open'
    ? <button type="button" onClick={() => void newThread()}>重试创建</button>
    : <button type="button" onClick={() => { setError(null); setToken('') }}>更换 token</button>}</div></main>
  if (!client || !createdThreadId) return <main className="thread-loading" aria-live="polite"><span className="spinner" />正在创建对话…</main>
  return <ThreadFixtureApp key={createdThreadId} client={client} threadId={createdThreadId}
    preparedStore={preparedStore}
    presentation={workspace ? 'workspace' : undefined}
    navigation={workspace && <nav className="thread-session-navigation" aria-label="任务会话">
      <SessionNewPopover onCreated={navigateSession} />
      <SessionNavigation items={sessions?.threads||[]} currentId={createdThreadId} storageKey={namespace} actions={transport?sessionManagement(transport,change=>{if(change)setSessions(previous=>previous?{...previous,threads:previous.threads.filter(item=>item.threadId!==change.remove)}:null);setListReload(value=>value+1)}):undefined} />
      {sessionError && <p role="status">会话列表暂不可用，当前对话仍可使用。</p>}
    </nav>}
    prepareConnection={prepareConnection}
    onProtocolUpgradeRequired={!workspace ? upgradeToWorkspaceRoute : undefined}
    disabledToolIds={disabledToolIds} onDisabledToolIdsChange={setDisabledToolIds}
    storageKey={`${namespace}.${createdThreadId}`} readOnly={archived} previewDiagram={previewDiagram}
    workspaceActions={<SessionAdjacentControls items={sessions?.threads||[]} currentId={createdThreadId} storageKey={namespace} />}
    sessionNotice={error} headerActions={workspace ? undefined : <><a className="thread-new-dialogue" href={workspaceThreadUrl(createdThreadId)}>任务工作台</a><button type="button" className="thread-new-dialogue"
      disabled={creating} onClick={() => void newThread()} aria-label={creating ? '正在新建…' : '新建对话'}>
      <Plus size={16} aria-hidden="true" /><span>{creating ? '正在新建…' : '新建对话'}</span>
    </button></>} />
}
