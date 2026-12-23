import {lazy,Suspense,useCallback,useEffect,useId,useMemo,useRef,useState,type CSSProperties,type ReactNode} from 'react'
import {PanelLeftClose, PanelLeftOpen, Sparkles, X} from 'lucide-react'
import {authLogout} from './authClient'
import AccountMenu from './AccountMenu'
import AuthGate from './AuthGate'
import {CompanionLaneSwitcher,FamilySystemLinks,RailBrandHead,WorkspaceBuildStatus} from './AppHeader'
import NetworkAccessLamp from './NetworkAccessLamp'
import SessionNavigation,{navigateSession,sessionName} from './SessionNavigation'
import SessionNewPopover from './SessionNewPopover'
import {useSessionGatewayScope} from './GatewayKnowledgeSection'
import GatewayInstanceDossier from './GatewayInstanceDossier'
import type {GatewayConnectionEntry} from './gatewayConnectionTypes'
import {HttpThreadTransport,ThreadTransportError,type WorkspaceRecord} from './threadHttpTransport'
import {getAuthSession,readThreadAccess,setAuthSession,subscribeAuthSession,type AuthSessionInfo,type AuthUser} from './threadAccess'
import {currentWorkspaceName,LAST_WORKSPACE_KEY,switchWorkspaceLocation} from './workspaceName'
import {useSessionCatalog,mergeSessionPage} from './sessionCatalog'
import {sessionManagement} from './sessionManagement'
import {WorkspaceNavigationContext} from './workspaceNavigationContext'
import './workspaceNavigation.css'
import './enterpriseWorkspace.css'
import {WorkspaceDefaultGatewayConfig,WorkspaceGatewaySync} from './WorkspaceConnectionStatus'
import WorkspaceQuickPalette from './WorkspaceQuickPalette'
import {CopilotSceneContext,CopilotScenes} from './copilot/scenes'
import WorkspaceSwitcher, {isAdminWorkspaceVisit} from './WorkspaceSwitcher'
import type {GatewayConnectionStatus} from './threadInput'

const WorkspaceCopilot = lazy(() => import('./WorkspaceCopilot'))

/** The navigation lifetime is the workspace lifetime, never a retained Thread. */
export default function WorkspaceNavigationFrame({namespace,currentId,children,enterprise=false}:{namespace:string;currentId:string;children:ReactNode;enterprise?:boolean}){
  const panelId=useId(),toggleRef=useRef<HTMLButtonElement>(null)
  const layoutStorage=enterprise?'capstone.enterprise-workspace':'capstone.workspace'
  const [open,setOpen]=useState(()=>{
    try{const saved=localStorage.getItem(`${layoutStorage}.navigation-open`);if(saved!==null)return saved==='true'}catch{/* Use desktop default. */}
    return window.innerWidth>760
  })
  const [width,setWidth]=useState(()=>{
    try{const n=Number(localStorage.getItem(`${layoutStorage}.navigation-width`));if(n>=180&&n<=360)return n}catch{/* Use default width. */}
    return 224
  })
  const [compact,setCompact]=useState(()=>{
    try{return localStorage.getItem(`${layoutStorage}.navigation-compact`)==='true'}catch{/* Use expanded rail default. */}
    return false
  })
  const autoCompactedByCopilot=useRef(false)
  const toggleCompact=useCallback(()=>{
    autoCompactedByCopilot.current=false
    setCompact(previous=>{
      const next=!previous
      try{localStorage.setItem(`${layoutStorage}.navigation-compact`,String(next))}catch{/* Keep live compact state. */}
      return next
    })
  },[layoutStorage])
  const [copilotWidth,setCopilotWidth]=useState(()=>{
    try{const n=Number(localStorage.getItem(`${layoutStorage}.copilot-width`));if(n>=360&&n<=600)return n}catch{/* Use default width. */}
    return 420
  })
  const resizeCopilot=useCallback((value:number)=>{
    const next=Math.round(Math.max(360,Math.min(600,value)))
    setCopilotWidth(next)
    try{localStorage.setItem(`${layoutStorage}.copilot-width`,String(next))}catch{/* Keep live width. */}
  },[layoutStorage])
  const resetCopilotWidth=useCallback(()=>resizeCopilot(420),[resizeCopilot])
  const [gateway,setGateway]=useState<{threadId:string;value:GatewayConnectionStatus|undefined;locked:boolean}>()
  const connectionChanged=useCallback((value:GatewayConnectionStatus|undefined,locked=false)=>setGateway({threadId:currentId,value,locked}),[currentId])
  const dragging=useRef(false),shell=useRef<HTMLDivElement>(null)
  const [transport,setTransport]=useState<HttpThreadTransport>()
  const [reviewOpen,setReviewOpen]=useState(false)
  const [reviewLoaded,setReviewLoaded]=useState(false)
  const [quote,setQuote]=useState<{scope:string;text:string}>()
  const [selection,setSelection]=useState('')
  const [selectionAnchor,setSelectionAnchor]=useState<{top:number;left:number}|null>(null)
  const contentRef=useRef<HTMLDivElement>(null)
  const launcher=useRef<HTMLButtonElement>(null)
  const copilotTriggerRef=useRef<HTMLButtonElement>(null)
  const [auth,setAuth]=useState<AuthSessionInfo>(()=>getAuthSession())
  const [accessReady,setAccessReady]=useState(false)
  const [activeWorkspace,setActiveWorkspace]=useState<WorkspaceRecord|undefined>(undefined)
  const [workspaceRoleLoaded,setWorkspaceRoleLoaded]=useState(false)
  const [forbidden,setForbidden]=useState(false)
  const [sessions,setSessions]=useSessionCatalog(namespace)
  const [revision,setRevision]=useState(0),[error,setError]=useState(false),[paletteOpen,setPaletteOpen]=useState(false),[switchingAccount,setSwitchingAccount]=useState(false)
  const [dossierEntry,setDossierEntry]=useState<GatewayConnectionEntry|null>(null)
  const scope=useSessionGatewayScope(transport)
  const binding=sessions?.threads.find(item=>item.threadId===currentId)?.gatewaySummary
  const threadGateway=gateway?.threadId===currentId&&currentId!=='new'?gateway.value:undefined
  const boundGatewayEntry=useMemo(()=>{
    if(!binding&&!gateway?.locked)return undefined
    return scope.entries.find(entry=>
      (binding?.connectionId&&entry.id===binding.connectionId)
      ||(binding?.instanceId&&entry.identity?.instance_id===binding.instanceId)
      ||(gateway?.locked&&threadGateway?.instance_id&&entry.identity?.instance_id===threadGateway.instance_id)
    )
  },[binding,gateway?.locked,scope.entries,threadGateway?.instance_id])
  const threadLabel=boundGatewayEntry?.label||binding?.instanceName||
    binding?.connectionId||binding?.instanceId||(gateway?.locked?(threadGateway?.instance_name||threadGateway?.connection_name||threadGateway?.instance_id):undefined)
  const threadGatewayKey=boundGatewayEntry?.id||binding?.connectionId||binding?.instanceId||(gateway?.locked?threadGateway?.instance_id:undefined)
  const openThreadGatewayDossier=useMemo(()=>boundGatewayEntry?()=>setDossierEntry(boundGatewayEntry):undefined,[boundGatewayEntry])
  const sessionTitleMap=useMemo(()=>{
    const map=new Map<string,string>()
    for(const item of sessions?.threads??[])map.set(item.threadId,sessionName(item))
    return map
  },[sessions])
  const refreshCatalog=useCallback(()=>setRevision(value=>value+1),[])
  const origin=import.meta.env.VITE_API_ORIGIN||'',workspace=currentWorkspaceName()
  useEffect(()=>{
    const unsub=subscribeAuthSession(()=>setAuth(getAuthSession()))
    const onExpired=()=>{
      const prev=getAuthSession()
      setAuthSession({...prev,authenticated:false,user:null})
      setTransport(undefined)
    }
    window.addEventListener('capstone-auth-expired',onExpired)
    return()=>{unsub();window.removeEventListener('capstone-auth-expired',onExpired)}
  },[])
  useEffect(()=>{
    const controller=new AbortController()
    setForbidden(false)
    setWorkspaceRoleLoaded(false)
    void readThreadAccess(origin,controller.signal).then(access=>{
      if(controller.signal.aborted)return
      setAccessReady(true)
      const session=getAuthSession()
      setAuth(session)
      if(access==='account'){
        if(!session.authenticated){setTransport(undefined);return}
        setTransport(new HttpThreadTransport(origin,'',fetch,'/api/v1/threads','2',workspace))
        return
      }
      const token=access==='open'?'':sessionStorage.getItem('capstone.thread.operatorToken')||''
      if(access==='operator'&&!token)return
      setTransport(new HttpThreadTransport(origin,token,fetch,'/api/v1/threads','2',workspace))
    }).catch(()=>{if(!controller.signal.aborted)setError(true)})
    return()=>controller.abort()
  },[origin,namespace,workspace,auth.mode,auth.authenticated])
  useEffect(()=>{
    const refresh=()=>setRevision(value=>value+1)
    const reveal=()=>{if(document.visibilityState==='visible')refresh()}
    window.addEventListener('capstone-session-renamed',refresh)
    window.addEventListener('capstone-session-created',refresh)
    window.addEventListener('focus',refresh)
    document.addEventListener('visibilitychange',reveal)
    return()=>{window.removeEventListener('capstone-session-renamed',refresh);window.removeEventListener('capstone-session-created',refresh);window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',reveal)}
  },[])
  useEffect(()=>{
    if(!transport)return
    const controller=new AbortController()
    void transport.listThreads(false,undefined,controller.signal).then(page=>{
      if(!controller.signal.aborted){setSessions(previous=>mergeSessionPage(previous,page));setError(false);setForbidden(false)}
    }).catch(cause=>{
      if(!controller.signal.aborted){
        if(cause instanceof ThreadTransportError&&cause.status===403)setForbidden(true)
        else setError(true)
      }
    })
    return()=>controller.abort()
    // Selection is deliberately not a catalog invalidation.
  },[transport,revision])
  useEffect(()=>{
    const onShortcut=(event:KeyboardEvent)=>{
      if (reviewOpen) return
      if((event.metaKey||event.ctrlKey)&&!event.shiftKey&&!event.altKey&&event.key.toLowerCase()==='k'){
        event.preventDefault()
        setPaletteOpen(previous=>!previous)
      }
    }
    window.addEventListener('keydown',onShortcut)
    return()=>window.removeEventListener('keydown',onShortcut)
  },[reviewOpen])
  const handleAuthenticated=useCallback((user:AuthUser)=>{
    const current=getAuthSession()
    setAuthSession({...current,mode:'account',authenticated:true,bootstrapRequired:false,user})
    const preferred=user.default_workspace||user.personal_workspace
    if(preferred&&(workspace==='enterprise'||(workspace.startsWith('personal-')&&workspace!==user.personal_workspace))){
      switchWorkspaceLocation(preferred)
    }else{
      window.dispatchEvent(new Event('capstone-thread-access-changed'))
    }
  },[workspace])
  const handleLoggedOut=useCallback(()=>{
    try{localStorage.removeItem(LAST_WORKSPACE_KEY)}catch{/* Keep logout non-fatal. */}
    const current=getAuthSession()
    setAuthSession({...current,authenticated:false,user:null})
    setTransport(undefined)
    if(typeof window!=='undefined'){
      window.history.replaceState({},'','/')
      window.dispatchEvent(new PopStateEvent('popstate'))
    }
  },[])
  const handleSwitchAccount=useCallback(async ()=>{
    if(switchingAccount)return
    setSwitchingAccount(true)
    try{await authLogout(origin)}catch{/* Keep logout non-fatal. */}
    finally{
      setSwitchingAccount(false)
      handleLoggedOut()
    }
  },[origin,handleLoggedOut,switchingAccount])
  const handleActiveWorkspaceChange=useCallback((item:WorkspaceRecord|undefined)=>{
    setActiveWorkspace(item)
    setWorkspaceRoleLoaded(true)
  },[])
  const roleReady=auth.mode!=='account'||workspaceRoleLoaded
  const canReview=Boolean(transport && !forbidden && roleReady && activeWorkspace?.my_role!=='viewer')
  const copilotScope=JSON.stringify([namespace,workspace,auth.user?.user_id,currentId])
  const registry=useMemo(()=>new CopilotScenes(),[copilotScope,canReview])
  const summon=useCallback((text='')=>{
    if(text) setQuote({scope:copilotScope,text})
    if(typeof window!=='undefined'&&window.innerWidth>=1001&&window.innerWidth<=1360&&open&&!compact){
      autoCompactedByCopilot.current=true
      setCompact(true)
    }
    setReviewLoaded(true)
    setReviewOpen(true)
    setSelection('')
    setSelectionAnchor(null)
  },[open,compact,copilotScope])
  const fold=useCallback(()=>{
    setReviewOpen(false)
    if(autoCompactedByCopilot.current){
      autoCompactedByCopilot.current=false
      setCompact(false)
    }
    requestAnimationFrame(()=>(copilotTriggerRef.current??launcher.current)?.focus({preventScroll:true}))
  },[])
  const toggleCopilot=useCallback(()=>{
    if(reviewOpen) fold()
    else summon()
  },[reviewOpen,fold,summon])
  useEffect(()=>{
    setSelection('')
    setSelectionAnchor(null)
    setQuote(undefined)
  },[copilotScope])
  // Visibility belongs to the workspace. The keyed panel owns conversation state.
  useEffect(()=>{
    setReviewLoaded(false)
    setReviewOpen(false)
  },[namespace,workspace,auth.user?.user_id])
  useEffect(()=>{
    if(!canReview) return
    const selectedRange=()=>{
      const range=window.getSelection()
      if(!range?.rangeCount || range.isCollapsed || !contentRef.current?.contains(range.getRangeAt(0).commonAncestorContainer)){
        return {text:'',anchor:null as {top:number;left:number}|null}
      }
      const text=range.toString().trim()
      if(!text)return {text:'',anchor:null}
      const rect=range.getRangeAt(0).getBoundingClientRect()
      if(rect.width===0&&rect.height===0)return {text,anchor:null}
      const maxLeft=Math.max(16,(typeof window!=='undefined'?window.innerWidth:1280)-120)
      const left=Math.max(16,Math.min(maxLeft,rect.right-20))
      const top=rect.bottom+8<=(typeof window!=='undefined'?window.innerHeight-44:800)
        ?rect.bottom+8
        :Math.max(12,rect.top-42)
      return {text,anchor:{top:Math.round(top),left:Math.round(left)}}
    }
    const changed=()=>{
      const next=selectedRange()
      setSelection(next.text)
      setSelectionAnchor(next.anchor)
    }
    const shortcut=(event:KeyboardEvent)=>{
      if(event.defaultPrevented||event.isComposing||document.querySelector('dialog[open]'))return
      if(event.altKey&&!event.ctrlKey&&!event.metaKey&&event.code==='KeyJ'){
        event.preventDefault()
        const {text}=selectedRange()
        if(reviewOpen&&!text)fold()
        else summon(text)
      }else if(event.key==='Escape'&&reviewOpen&&!paletteOpen)fold()
    }
    document.addEventListener('selectionchange',changed)
    window.addEventListener('keydown',shortcut)
    return ()=>{
      document.removeEventListener('selectionchange',changed)
      window.removeEventListener('keydown',shortcut)
    }
  },[canReview,reviewOpen,paletteOpen,summon,fold])
  const reviewConfig=useMemo(()=>{
    const token=auth.mode==='operator' ? sessionStorage.getItem('capstone.thread.operatorToken') : null
    return {apiBaseUrl:origin, headers:token ? {Authorization:'Bearer '+token} : undefined}
  },[origin,auth.mode,transport])
  const actions=useMemo(()=>transport?sessionManagement(transport,()=>setRevision(value=>value+1)):undefined,[transport])
  const changeOpen=(value:boolean)=>{setOpen(value);try{localStorage.setItem(`${layoutStorage}.navigation-open`,String(value))}catch{/* Keep live state. */}}
  const resize=(value:number)=>{const next=Math.round(Math.max(180,Math.min(360,value)));setWidth(next);try{localStorage.setItem(`${layoutStorage}.navigation-width`,String(next))}catch{/* Keep live width. */}}
  const close=()=>{changeOpen(false);toggleRef.current?.focus({preventScroll:true})}
  const copilotControl=useMemo(()=>canReview?({
    available:true,
    open:reviewOpen,
    toggle:toggleCopilot,
    summon,
    triggerRef:copilotTriggerRef,
  }):undefined,[canReview,reviewOpen,toggleCopilot,summon])
  const accessMode=accessReady?auth.mode:undefined
  const context=useMemo(()=>({enterprise,open,setOpen:changeOpen,panelId,toggleRef,gateway:gateway?.threadId===currentId?gateway.value:undefined,threadGatewayLabel:threadLabel,threadGatewayKey,openThreadGatewayDossier,catalog:sessions,refreshCatalog,toggle:()=>changeOpen(!open),compact,toggleCompact,myRole:activeWorkspace?.my_role,roleReady,authUser:auth.user,accessMode,copilot:copilotControl}),[enterprise,open,panelId,gateway,threadLabel,threadGatewayKey,openThreadGatewayDossier,currentId,sessions,refreshCatalog,compact,toggleCompact,activeWorkspace?.my_role,roleReady,auth.user,accessMode,copilotControl])
  if(accessReady&&auth.mode==='account'&&!auth.authenticated){
    return <AuthGate apiOrigin={origin} bootstrapRequired={auth.bootstrapRequired} authProviders={auth.authProviders} onAuthenticated={handleAuthenticated}/>
  }
  const recoveryTarget=auth.user?.default_workspace||auth.user?.personal_workspace||'enterprise'
  return <WorkspaceNavigationContext.Provider value={context}>
    <div ref={shell} data-copilot-open={canReview&&reviewOpen} className={`thread-app-shell thread-conversation-workspace workspace-route-frame${enterprise?' enterprise-workspace':''}${open?' is-navigation-open':''}${open&&compact?' is-navigation-compact':''}`} style={{'--navigation-width':`${compact?56:width}px`,'--dock-width':`${copilotWidth}px`} as CSSProperties}>
      {open&&<button type="button" className="workspace-navigation-backdrop" aria-label="关闭会话导航遮罩" tabIndex={-1} onClick={close}/>}
      <aside id={panelId} className="workspace-navigation" hidden={!open} aria-label="工作空间导航">
        <RailBrandHead
          controls={open ? (<><button type="button" className="workspace-rail-compact-toggle" aria-label={compact?'展开导航栏':'切换紧凑图标栏'} aria-pressed={compact} title={compact?'展开导航栏 (224px)':'切换紧凑图标栏 (56px)'} onClick={toggleCompact}>{compact?<PanelLeftOpen size={15} aria-hidden="true"/>:<PanelLeftClose size={15} aria-hidden="true"/>}</button><button type="button" className="workspace-navigation-close" aria-label="收起会话导航" onClick={close}><X size={15} aria-hidden="true"/></button></>) : undefined}
          status={<NetworkAccessLamp/>}
        />
        <div className="workspace-rail-workspace"><WorkspaceSwitcher transport={transport} currentWorkspace={workspace} authUser={auth.user} apiOrigin={origin} onActiveWorkspaceChange={handleActiveWorkspaceChange}/></div>
        <nav className="thread-session-navigation" aria-label="任务会话">
          <SessionNewPopover onCreated={id=>{setDossierEntry(null);navigateSession(id)}}/>
          {error&&<p className="workspace-catalog-status" role="status">会话列表暂不可用，当前会话仍可使用。</p>}
          <SessionNavigation
            persistent
            items={sessions?.threads??[]}
            currentId={dossierEntry?undefined:currentId}
            storageKey={namespace}
            actions={isAdminWorkspaceVisit(auth.user, activeWorkspace) ? undefined : actions}
            onOpenQuickPalette={()=>setPaletteOpen(true)}
            gatewayEntries={scope.entries}
            hasMore={sessions?.hasMore}
            onSessionOpened={()=>setDossierEntry(null)}
          />
        </nav>
        <footer className="workspace-navfoot">
          {auth.mode==='account'&&auth.authenticated&&auth.user&&<AccountMenu apiOrigin={origin} user={auth.user} onLoggedOut={handleLoggedOut}/>}
          {transport&&<WorkspaceGatewaySync transport={transport} threadId={currentId==='new'?undefined:currentId} onConnection={connectionChanged}/>}
          {transport&&<WorkspaceDefaultGatewayConfig transport={transport} onOpenDossier={entry=>setDossierEntry(entry)}/>}
          <div className="workspace-navfoot-meta"><CompanionLaneSwitcher workspace={workspace} threadId={currentId==='new'?undefined:currentId}/><FamilySystemLinks/><WorkspaceBuildStatus/></div>
        </footer>
      </aside>
      {canReview&&selection&&<button ref={launcher} type="button"
        className={selectionAnchor?'workspace-copilot-selection-pop':'workspace-copilot-launch'}
        style={selectionAnchor?{top:`${selectionAnchor.top}px`,left:`${selectionAnchor.left}px`}:undefined}
        title="问副驾 · Alt + J" aria-keyshortcuts="Alt+J"
        onMouseDown={event=>event.preventDefault()} onClick={()=>summon(selection)}>
        <Sparkles size={15} aria-hidden="true"/>问副驾
      </button>}
      {canReview&&reviewOpen&&<button type="button" className="workspace-copilot-backdrop" aria-label="收起副驾" tabIndex={-1} onClick={fold}/>}
      {reviewLoaded&&canReview&&transport&&<Suspense fallback={<span className="workspace-copilot-launch" role="status">正在唤起副驾…</span>}>
        <WorkspaceCopilot key={copilotScope} registry={registry} open={reviewOpen}
          width={copilotWidth} onResize={resizeCopilot} onResetWidth={resetCopilotWidth}
          sessionScope={auth.user?.user_id?copilotScope:undefined}
          quote={quote?.scope===copilotScope?quote.text:''} clearQuote={()=>setQuote(undefined)} onClose={fold} transport={transport} config={reviewConfig} onCreated={refreshCatalog}
          onOpenSession={navigateSession}/>
      </Suspense>}
      <WorkspaceQuickPalette
        open={paletteOpen}
        onClose={()=>setPaletteOpen(false)}
        sessions={sessions?.threads??[]}
        currentId={currentId}
        onToggleCopilot={canReview?toggleCopilot:undefined}
        copilotOpen={reviewOpen}
        onToggleRailCompact={open?toggleCompact:undefined}
        railCompact={compact}
      />
      {open&&!compact&&<div className="workspace-navigation-separator" role="separator" aria-label="调整会话栏宽度" aria-orientation="vertical" tabIndex={0} aria-valuemin={180} aria-valuemax={360} aria-valuenow={width}
        onDoubleClick={()=>resize(224)} onKeyDown={event=>{const delta=event.key==='ArrowLeft'?-8:event.key==='ArrowRight'?8:0;if(delta||event.key==='Home'||event.key==='End'){event.preventDefault();resize(event.key==='Home'?180:event.key==='End'?360:width+delta)}}}
        onPointerDown={event=>{if(event.button!==0)return;event.preventDefault();dragging.current=true;event.currentTarget.setPointerCapture?.(event.pointerId)}}
        onPointerMove={event=>{if(dragging.current)resize(event.clientX-(shell.current?.getBoundingClientRect().left??0))}}
        onPointerUp={event=>{dragging.current=false;event.currentTarget.releasePointerCapture?.(event.pointerId)}} onPointerCancel={()=>{dragging.current=false}}/>}
      <div ref={contentRef} className="workspace-route-content">
        {forbidden ? (
          <section className="workspace-forbidden-recovery" role="alert">
            <h2>无法访问当前工作空间</h2>
            <p>您没有权限访问工作空间「{workspace}」。</p>
            {auth.mode==='account'&&auth.authenticated&&auth.user&&(
              <p className="workspace-forbidden-identity">当前登录：{auth.user.display_name}（{auth.user.username}）</p>
            )}
            <div className="workspace-forbidden-actions">
              <button type="button" onClick={()=>switchWorkspaceLocation(recoveryTarget)}>进入我的默认空间</button>
              {auth.mode==='account'&&auth.authenticated&&(
                <button type="button" className="workspace-forbidden-switch-account" disabled={switchingAccount} onClick={()=>void handleSwitchAccount()}>
                  {switchingAccount?'正在退出…':'切换账号'}
                </button>
              )}
            </div>
          </section>
        ) : dossierEntry && transport ? (
          <GatewayInstanceDossier
            transport={transport}
            entry={dossierEntry}
            sessionTitles={sessionTitleMap}
            readOnly={activeWorkspace?.my_role==='viewer'}
            onClose={()=>setDossierEntry(null)}
            onOpenSession={id=>{setDossierEntry(null);navigateSession(id)}}
          />
        ) : <CopilotSceneContext.Provider value={canReview?registry:null}>{children}</CopilotSceneContext.Provider>}
      </div>
    </div>
  </WorkspaceNavigationContext.Provider>
}
