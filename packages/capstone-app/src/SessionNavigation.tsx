import {memo,useEffect,useLayoutEffect,useRef,useState,type ReactNode} from 'react'
import {createPortal} from 'react-dom'
import {Archive,ChevronLeft,ChevronRight,Pencil,Pin,Search,Trash2,X} from 'lucide-react'
import './wave4Workbench.css'
import './GatewayKnowledgeSection.css'
import SessionRow from './SessionRow'
import SessionCleanup from './SessionCleanup'
import {navigateSession,sessionName,orderSessions,useSessionPins,type SessionNavItem} from './sessionNavigationState'
import type {SessionManagementActions} from './sessionManagement'
import type {ThreadListPage} from './threadManagement'
import {currentWorkspaceName,isWorkspaceActive} from './workspaceName'
import {rememberResolvedSessionHistory,useResolvedSessionHistory} from './sessionCatalog'
export {navigateSession,sessionName,type SessionNavItem} from './sessionNavigationState'

export function SessionAdjacentControls({items,currentId,storageKey}: {items:readonly SessionNavItem[];currentId?:string;storageKey?:string}) {
  const {pins}=useSessionPins(storageKey),ordered=orderSessions(items,pins)
  const index=ordered.findIndex(item=>item.threadId===currentId),previous=index>0?ordered[index-1]:undefined,next=index>=0?ordered[index+1]:undefined
  return <span className="session-adjacent-controls" role="group" aria-label="切换会话">
    <button type="button" className="thread-control-button" aria-label="上一会话" title={previous?`上一会话：${sessionName(previous)}`:'已是首个会话'} disabled={!previous} onClick={()=>previous&&navigateSession(previous.threadId)}><ChevronLeft size={16} aria-hidden="true" /></button>
    <button type="button" className="thread-control-button" aria-label="下一会话" title={next?`下一会话：${sessionName(next)}`:'已是最后一个会话'} disabled={!next} onClick={()=>next&&navigateSession(next.threadId)}><ChevronRight size={16} aria-hidden="true" /></button>
  </span>
}

type TimeBucket = 'today' | 'week' | 'earlier'

function classifySessionBucket(item: SessionNavItem, nowMs: number): TimeBucket {
  const stamp = item.updatedAt || item.createdAt
  const parsed = stamp ? Date.parse(stamp) : Number.NaN
  if (!Number.isFinite(parsed)) return 'today'
  const startOfToday = new Date(nowMs)
  startOfToday.setHours(0, 0, 0, 0)
  if (parsed >= startOfToday.getTime()) return 'today'
  const sevenDaysAgo = startOfToday.getTime() - 6 * 86400_000
  if (parsed >= sevenDaysAgo) return 'week'
  return 'earlier'
}

/** Workspace preferences and mutations use the host management ports. */
export default memo(SessionNavigation)
function SessionNavigation({items,currentId,storageKey='workspace',actions,persistent=false,onOpenQuickPalette,activeThreadIds,knowledgeSlot,filterConnectionId=null,showGatewayBadges=false,onSessionOpened}: {items:readonly SessionNavItem[];currentId?:string;storageKey?:string;actions?:SessionManagementActions;persistent?:boolean;onOpenQuickPalette?:()=>void;activeThreadIds?:ReadonlySet<string>;knowledgeSlot?:ReactNode;filterConnectionId?:string|null;showGatewayBadges?:boolean;onSessionOpened?:()=>void}) {
  const list=useRef<HTMLDivElement>(null),menuElement=useRef<HTMLDivElement>(null)
  const [searchQuery,setSearchQuery]=useState(''),[navFilter,setNavFilter]=useState<'all'|'pinned'|'active'>('all')
  const [topicsCollapsed,setTopicsCollapsed]=useState(false),[ephemeralCollapsed,setEphemeralCollapsed]=useState(false)
  const [bucketToggle,setBucketToggle]=useState<Partial<Record<TimeBucket,boolean>>>({})
  const {pins,toggle,error:pinError,ready:pinsReady,retry:retryPins}=useSessionPins(storageKey)
  const [menu,setMenu]=useState<{item:SessionNavItem;x:number;y:number}>(),[editing,setEditing]=useState<string>()
  const [archiveView,setArchiveView]=useState(false),[archived,setArchived]=useState<ThreadListPage>(),[loading,setLoading]=useState(false)
  const archiveRequest=useRef(0)
  const workspace=useRef(currentWorkspaceName()),mounted=useRef(true)
  const mayUpdate=()=>mounted.current&&isWorkspaceActive(workspace.current)
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;archiveRequest.current++}},[])
  const [removed,setRemoved]=useState<string[]>([]),[names,setNames]=useState<Record<string,string>>({}),[deleting,setDeleting]=useState<SessionNavItem>(),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const deleteDialog=useRef<HTMLDivElement>(null)
  const [deleteAnchor,setDeleteAnchor]=useState({left:8,top:8})
  const [deletePosition,setDeletePosition]=useState(deleteAnchor)
  useLayoutEffect(()=>{
    if(!deleting)return
    const place=()=>{const rect=deleteDialog.current?.getBoundingClientRect();if(rect)setDeletePosition({left:Math.max(8,Math.min(deleteAnchor.left,window.innerWidth-rect.width-8)),top:Math.max(8,Math.min(deleteAnchor.top,window.innerHeight-rect.height-8))})}
    place();window.addEventListener('resize',place)
    return()=>window.removeEventListener('resize',place)
  },[deleting,deleteAnchor,error])
  const [reopened,setReopened]=useState<SessionNavItem[]>([])
  const resolved=useResolvedSessionHistory(storageKey),olderPins=resolved.threads
  const historyLoader=useRef(actions?.history);historyLoader.current=actions?.history
  const missingPins=JSON.stringify(pins.filter(id=>!items.some(item=>item.threadId===id)))
  useEffect(()=>{
    const wanted:string[]=JSON.parse(missingPins),load=historyLoader.current
    if(!wanted.length||!load)return
    const controller=new AbortController()
    void load(false,controller.signal).then(records=>{
      // Retained views can have different recent pages. Share every pin, not
      // only the subset missing from this view, or another view loses rows.
      if(!controller.signal.aborted&&mayUpdate())rememberResolvedSessionHistory(storageKey,records.filter(item=>pins.includes(item.threadId)),resolved.revision)
    }).catch(()=>{if(!controller.signal.aborted&&mayUpdate())setError('置顶会话暂时无法读取，请刷新重试。')})
    return()=>controller.abort()
  },[missingPins,storageKey,Boolean(actions?.history),resolved.revision])
  useEffect(()=>{if(reopened.some(item=>items.some(existing=>existing.threadId===item.threadId)))setReopened(previous=>previous.filter(item=>!items.some(existing=>existing.threadId===item.threadId)))},[items,reopened])
  const recent=[...olderPins.filter(item=>pins.includes(item.threadId)&&!items.some(existing=>existing.threadId===item.threadId)&&!reopened.some(existing=>existing.threadId===item.threadId)),...reopened.filter(item=>!items.some(existing=>existing.threadId===item.threadId)),...items]
  const normalizedQuery=searchQuery.trim().toLowerCase()
  const displayed=(archiveView?archived?.threads??[]:orderSessions(recent,pins))
    .filter(item=>!removed.includes(item.threadId))
    .map(item=>names[item.threadId]?{...item,sessionTitle:{text:names[item.threadId],source:'user' as const,revision:item.sessionTitle?.revision??0,source_ref:null}}:item)
    .filter(item=>{
      if(!normalizedQuery)return true
      return `${sessionName(item)} ${item.threadId} ${item.modelId??''}`.toLowerCase().includes(normalizedQuery)
    })
    .filter(item=>{
      if(archiveView)return true
      if(filterConnectionId && item.gatewaySummary?.connectionId !== filterConnectionId)return false
      if(navFilter==='pinned')return pins.includes(item.threadId)
      if(navFilter==='active')return Boolean(activeThreadIds?.has(item.threadId))
      return true
    })
  const scrollKey=`capstone.session-navigation.scroll:${storageKey}:${archiveView?'archived':'active'}`
  useLayoutEffect(()=>{
    const container=list.current;if(!container)return
    // A short/loading or hidden list cannot yet contain its saved position.
    // Retain that target until content arrives, unless the user starts scrolling.
    let pending:number|undefined,position=0,userScrolling=false
    try{const value=Number(sessionStorage.getItem(scrollKey));pending=Number.isFinite(value)&&value>=0?value:0}catch{/* Keep scroll. */}
    position=pending??0
    const visible=()=>container.clientHeight>0&&!container.closest('[hidden]')
    const restore=()=>{
      if(pending===undefined)return
      // scrollTop is fractional; scrollHeight/clientHeight round to integers.
      if(!visible())return
      const maximum=Math.max(0,container.scrollHeight-container.clientHeight)
      if(maximum+1<pending){container.scrollTop=maximum;return}
      container.scrollTop=pending
      if(Math.abs(container.scrollTop-pending)<2)pending=undefined
    }
    const save=()=>{
      if(pending!==undefined||!visible())return
      // Mount/layout/focus scroll events must not replace the shared position.
      // Only an explicit scroll gesture grants this visible list write access.
      if(!userScrolling){pending=position;restore();return}
      position=container.scrollTop
      try{sessionStorage.setItem(scrollKey,String(container.scrollTop))}catch{/* Keep scroll. */}
    }
    const cancel=()=>{pending=undefined;userScrolling=true;position=container.scrollTop}
    const key=(event:KeyboardEvent)=>{if(['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' ','Tab'].includes(event.key)&&!(event.target instanceof Element&&event.target.closest('input,textarea,[contenteditable=true]')))cancel()}
    const pointer=(event:PointerEvent)=>{if(event.target===container)cancel()}
    // End/PageDown and scrollbar dragging can change scrollTop before the next
    // animation-frame scroll event. Capture it before routing hides this DOM.
    const checkpoint=()=>{if(userScrolling)save();userScrolling=false}
    container.addEventListener('scroll',save,{passive:true})
    container.addEventListener('wheel',cancel,{passive:true});container.addEventListener('touchstart',cancel,{passive:true});container.addEventListener('keydown',key);container.addEventListener('pointerdown',pointer)
    // A workspace-owned list stays live through routing. Late wheel events
    // still belong to its current gesture; routing must not lock them out.
    if(!persistent)window.addEventListener('popstate',checkpoint,true)
    window.addEventListener('pagehide',checkpoint)
    const observer=new MutationObserver(restore);observer.observe(container,{childList:true,subtree:true})
    const resize=typeof ResizeObserver==='undefined'?undefined:new ResizeObserver(restore)
    resize?.observe(container);if(container.firstElementChild)resize?.observe(container.firstElementChild)
    restore()
    return()=>{
      // Scroll events already persist visible positions. Hidden Activity teardown
      // must not overwrite another retained session's newer global position.
      observer.disconnect();resize?.disconnect();container.removeEventListener('scroll',save)
      container.removeEventListener('wheel',cancel);container.removeEventListener('touchstart',cancel);container.removeEventListener('keydown',key);container.removeEventListener('pointerdown',pointer)
      window.removeEventListener('popstate',checkpoint,true);window.removeEventListener('pagehide',checkpoint)
    }
  },[scrollKey,persistent])
  useEffect(()=>{
    if(!menu)return
    menuElement.current?.querySelector<HTMLButtonElement>('button')?.focus()
    const close=(event:PointerEvent)=>{if(!menuElement.current?.contains(event.target as Node))setMenu(undefined)}
    const key=(event:KeyboardEvent)=>{if(event.key==='Escape')setMenu(undefined);else if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();const buttons=[...(menuElement.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')??[])],i=buttons.indexOf(document.activeElement as HTMLButtonElement);buttons[(i+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length]?.focus()}}
    document.addEventListener('pointerdown',close);document.addEventListener('keydown',key);return()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',key)}
  },[menu])
  async function loadArchive(before?:string){
    if(!actions)return
    const request=++archiveRequest.current
    setLoading(true);setError('')
    try{
      const page=await actions.archived(before)
      if(request!==archiveRequest.current||!mayUpdate())return
      setArchived(previous=>before?{...page,threads:[...(previous?.threads??[]),...page.threads]}:page)
    }catch{if(request===archiveRequest.current)setError('归档会话暂时无法读取')}
    finally{if(request===archiveRequest.current)setLoading(false)}
  }
  async function openSession(item:SessionNavItem){
    if(!archiveView){onSessionOpened?.();navigateSession(item.threadId);return}
    if(!actions||busy)return
    const request=++archiveRequest.current
    setBusy(true);setLoading(false);setError('')
    try{
      await actions.archive(item.threadId,false)
      if(request!==archiveRequest.current||!mayUpdate())return
      setReopened(previous=>[{...item,archived:false},...previous.filter(value=>value.threadId!==item.threadId)])
      setRemoved(previous=>previous.filter(id=>id!==item.threadId));setArchiveView(false);setMenu(undefined)
      onSessionOpened?.()
      navigateSession(item.threadId)
    }catch{if(request===archiveRequest.current)setError('会话恢复失败，请重试。')}
    finally{setBusy(false)}
  }
  async function archive(item:SessionNavItem,value:boolean){if(!actions||busy)return;setBusy(true);setMenu(undefined);setError('');try{await actions.archive(item.threadId,value);if(!mayUpdate())return;setRemoved(previous=>[...previous,item.threadId]);if(item.threadId===currentId&&value)navigateSession(displayed.find(other=>other.threadId!==item.threadId)?.threadId??'new')}catch{setError('操作未完成；运行中的会话需先停止。')}finally{setBusy(false)}}
  const rows=(values:SessionNavItem[],{topic=false}:{topic?:boolean}={})=>values.map(item=><SessionRow key={item.threadId} item={item} current={item.threadId===currentId} running={Boolean(activeThreadIds?.has(item.threadId))} isTopic={topic} gatewayBadge={showGatewayBadges?item.gatewaySummary?.instanceName:undefined} editing={editing===item.threadId} onEdit={()=>setEditing(previous=>previous===item.threadId?undefined:item.threadId)}
    onDelete={actions&&archiveView?(x,y)=>{setDeleteAnchor({left:x,top:y});setDeleting(item);setError('')}:undefined}
    onActivate={()=>void openSession(item)}
    onToggleTopic={!archiveView&&pinsReady?()=>toggle(item.threadId):undefined}
    onRename={actions?async text=>{await actions.rename(item.threadId,text);setNames(previous=>({...previous,[item.threadId]:text}));setEditing(undefined)}:undefined}
    onMenu={(x,y)=>{setMenu({item,x:Math.max(8,Math.min(x,window.innerWidth-190)),y:Math.max(8,Math.min(y,window.innerHeight-200))});setError('')}} onClose={actions&&!archiveView?()=>void archive(item,true):undefined}/>)
  const topicItems=displayed.filter(item=>pins.includes(item.threadId))
  const ephemeralItems=displayed.filter(item=>!pins.includes(item.threadId))
  const nowMs=Date.now()
  const groupedEphemeral:Record<TimeBucket,SessionNavItem[]>={today:[],week:[],earlier:[]}
  for(const item of ephemeralItems)groupedEphemeral[classifySessionBucket(item,nowMs)].push(item)
  const firstNonEmptyBucket=(['today','week','earlier'] as const).find(key=>groupedEphemeral[key].length>0)
  const isBucketOpen=(key:TimeBucket)=>{
    if(normalizedQuery)return true
    if(bucketToggle[key]!==undefined)return bucketToggle[key]!
    if(groupedEphemeral[key].some(item=>item.threadId===currentId))return true
    return key===firstNonEmptyBucket
  }
  const bucketDefs:Array<{key:TimeBucket;label:string}>=[{key:'today',label:'今天'},{key:'week',label:'近 7 天'},{key:'earlier',label:'更早'}]
  return <div className="session-navigation">
    <div className="nav-search-shell">
      <div className="nav-search-row">
        <div className="nav-search-wrap">
          <Search size={12} aria-hidden="true" />
          <input type="search" className="nav-search-input" aria-label="搜索会话" placeholder="筛选专题或会话…" value={searchQuery} onChange={event=>setSearchQuery(event.target.value)} />
        </div>
        {onOpenQuickPalette && <button type="button" className="nav-palette-trigger" aria-label="快捷面板" title="打开工作空间快捷面板 (⌘K)" onClick={onOpenQuickPalette}>⌘K</button>}
      </div>
      {!archiveView && <div className="nav-filter-pills" role="group" aria-label="筛选会话状态">
        <button type="button" className="nav-filter-pill" aria-pressed={navFilter==='all'} onClick={()=>setNavFilter('all')}>全部</button>
        <button type="button" className="nav-filter-pill" aria-pressed={navFilter==='pinned'} onClick={()=>setNavFilter('pinned')}>专题</button>
        {Boolean(activeThreadIds?.size) && <button type="button" className="nav-filter-pill" aria-pressed={navFilter==='active'} onClick={()=>setNavFilter('active')}>运行中 ({activeThreadIds!.size})</button>}
      </div>}
    </div>
    <div className="session-navigation-scroll" ref={list}>
      {archiveView?<><h2 className="session-section-heading"><Archive size={12} aria-hidden="true"/><span>已归档会话</span></h2>{rows(displayed)}{!loading&&!displayed.length&&<p>暂无归档会话</p>}</>:
        <>
          {knowledgeSlot}
          <section className="rail-zone rail-zone--topics" aria-label="长期专题">
            <div className="rail-zone-head">
              <h2 className="rail-zone-heading-wrap">
                <button type="button" className="rail-zone-title-btn" aria-expanded={!topicsCollapsed} onClick={()=>setTopicsCollapsed(v=>!v)}>
                  <span className="rail-zone-bar" aria-hidden="true"/>
                  <span>长期专题</span>
                  <span className="rail-zone-count">{topicItems.length}</span>
                </button>
              </h2>
              <span className="rail-zone-chevron" aria-hidden="true">{topicsCollapsed?'▸':'▾'}</span>
            </div>
            {!topicsCollapsed && (topicItems.length ? rows(topicItems,{topic:true}) : <p className="rail-zone-empty">悬停会话点 ★ 可升为长期专题</p>)}
          </section>
          <section className="rail-zone rail-zone--ephemeral" aria-label="临时会话">
            <div className="rail-zone-head">
              <h2 className="rail-zone-heading-wrap">
                <button type="button" className="rail-zone-title-btn" aria-expanded={!ephemeralCollapsed} onClick={()=>setEphemeralCollapsed(v=>!v)}>
                  <span className="rail-zone-bar" aria-hidden="true"/>
                  <span>临时会话</span>
                  <span className="rail-zone-count">{ephemeralItems.length}</span>
                </button>
              </h2>
              <span className="rail-zone-chevron" aria-hidden="true">{ephemeralCollapsed?'▸':'▾'}</span>
            </div>
            {!ephemeralCollapsed && (ephemeralItems.length ? bucketDefs.map(({key,label})=>{
              const bucketRows=groupedEphemeral[key]
              if(!bucketRows.length)return null
              const openBucket=isBucketOpen(key)
              return <div key={key} className="session-time-bucket">
                <button type="button" className="session-time-bucket-head" aria-expanded={openBucket} onClick={()=>setBucketToggle(prev=>({...prev,[key]:!openBucket}))}>
                  <span>{openBucket?'▾':'▸'} {label} · {bucketRows.length}</span>
                  <span className="session-time-bucket-line" aria-hidden="true"/>
                </button>
                {openBucket && rows(bucketRows)}
              </div>
            }) : <p className="rail-zone-empty">暂无临时会话</p>)}
          </section>
        </>}
      {loading&&<p role="status">正在读取归档会话…</p>}
      {busy&&archiveView&&<p role="status">正在更新会话…</p>}
      {archiveView&&archived?.hasMore&&<button type="button" className="session-archive-entry" disabled={loading} onClick={()=>void loadArchive(archived.nextBeforeThreadId??undefined)}>读取更多归档会话</button>}
    </div>
    {error&&<p role="alert">{error}</p>}
    {pinError&&<p role="alert">{pinError} <button type="button" onClick={retryPins}>重试</button></p>}
    {!pinsReady&&!pinError&&<p role="status">正在恢复置顶会话…</p>}
    {actions&&<div className="session-navigation-actions"><button type="button" className="session-archive-entry" onClick={()=>{setArchiveView(value=>!value);setRemoved([]);if(!archiveView)void loadArchive();else{archiveRequest.current++;setLoading(false);setError('')}}}><Archive size={14}/>{archiveView?'返回最近会话':'已归档会话'}</button>
      <SessionCleanup key={archiveView?'archived':'recent'} items={displayed} currentId={currentId} storageKey={storageKey} scopeLabel={archiveView?'归档记录':'未归档记录'} remove={actions.cleanup??actions.remove} loadItems={actions.history?signal=>actions.history!(archiveView,signal):undefined} onRemoved={ids=>setRemoved(previous=>[...new Set([...previous,...ids])])}/>
    </div>}
    {menu&&createPortal(<div ref={menuElement} className="session-context-menu" role="menu" aria-label="会话操作" style={{left:menu.x,top:menu.y}}>
      <button type="button" role="menuitem" disabled={!actions} onClick={()=>{setEditing(menu.item.threadId);setMenu(undefined)}}><Pencil size={14}/>改名</button>
      {!archiveView&&<button type="button" role="menuitem" disabled={!pinsReady} onClick={()=>{toggle(menu.item.threadId);setMenu(undefined)}}><Pin size={14}/>{pins.includes(menu.item.threadId)?'降回临时会话（取消置顶）':'升级为长期专题（置顶）'}</button>}
      <button type="button" role="menuitem" disabled={!actions||busy} onClick={()=>void archive(menu.item,!archiveView)}>{archiveView?<Archive size={14}/>:<X size={13}/>}<span>{archiveView?'恢复会话':'关闭并归档'}</span></button>
      <button type="button" role="menuitem" className="is-destructive" disabled={!actions||busy} onClick={()=>{setDeleteAnchor({left:menu.x,top:menu.y});setDeleting(menu.item);setMenu(undefined)}}><Trash2 size={14}/>删除</button>
    </div>,document.body)}
    {deleting&&createPortal(<div className="session-delete-backdrop" onPointerDown={event=>{if(event.target===event.currentTarget&&!busy)setDeleting(undefined)}}><div ref={deleteDialog} style={deletePosition} className="session-delete-dialog" role="alertdialog" aria-modal="true" aria-labelledby="session-delete-title" onKeyDown={event=>{
      if(event.key==='Escape'&&!busy){event.preventDefault();setDeleting(undefined)}
      if(event.key==='Tab'){const buttons=[...event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')];if(!buttons.length){event.preventDefault();return}const first=buttons[0],last=buttons.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}}
    }}>
      <h3 id="session-delete-title">删除会话？</h3><p>{sessionName(deleting)}</p><p>会话及对话记录将被删除，无法恢复。已生成文件按存储保留规则处理。</p><div><button type="button" disabled={busy} onClick={()=>setDeleting(undefined)}>取消</button><button type="button" autoFocus className="is-destructive" disabled={busy} onClick={()=>{if(!actions)return;setBusy(true);setError('');void actions.remove(deleting.threadId).then(()=>{if(!mayUpdate())return;setRemoved(previous=>[...previous,deleting.threadId]);setDeleting(undefined);if(deleting.threadId===currentId)navigateSession(displayed.find(other=>other.threadId!==deleting.threadId)?.threadId??'new')}).catch(()=>setError('删除未完成；运行中的会话需先停止。')).finally(()=>setBusy(false))}}>{busy?'删除中…':'删除'}</button></div>{error&&<p role="alert">{error}</p>}
    </div></div>,document.body)}
  </div>
}
