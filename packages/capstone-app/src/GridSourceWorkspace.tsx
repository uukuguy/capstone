import { useEffect, useMemo, useRef, useState } from 'react'
import { Layers, RefreshCw } from 'lucide-react'
import type { HttpThreadTransport } from './threadHttpTransport'
import { loadGridSourceView, type GridSourceLevel, type GridSourceObject, type GridSourceScope, type GridSourceView } from './gridSource'
import { LargeNetworkView } from './LargeNetworkView'
import { electricalSourceScene, sourceLabelVisible } from './electricalSourceScene'
import type { NetworkScene } from './networkScene'
import { useSessionViewRef, useSessionViewState } from './workspaceSessionCache'
import type { ThreadSourceViewRequest } from './threadViewRouting'
import WorkbenchShell from './WorkbenchShell'
import GridInspectorDrawer from './GridInspectorDrawer'
import './gridSource.css'
import './wave4Workbench.css'

type Selection = { level: GridSourceLevel; selected_object_id?: string | null; label: string; sourceSnapshot?: string; sourceInstance?: string; sourceRule?: string; viewRef?:string; voltageMin?:number|null }
const root: Selection = { level:null, label:'全网元件' }
const region: Selection = { level:'region', label:'站点总览' }
function restorePath(value: unknown,fallback:Selection=root): Selection[] {
  return Array.isArray(value)&&value.length>0&&value.length<=32&&(value[0]?.level===null||value[0]?.level==='region')
    &&value.every(item=>item&&(item.level===null||['region','station','equipment'].includes(item.level))
      &&typeof item.label==='string'&&item.label.length<=512
      &&(item.level===null||item.level==='region'||typeof item.selected_object_id==='string'&&item.selected_object_id.length<=512)
      &&['sourceSnapshot','sourceInstance','sourceRule','viewRef'].every(key=>item[key]===undefined||typeof item[key]==='string'&&item[key].length<=512)
      &&(item.voltageMin==null||typeof item.voltageMin==='number'&&Number.isFinite(item.voltageMin)&&item.voltageMin>=0))
    ?value as Selection[]:[fallback]
}

type SourceWorkspaceProps = {
  transport: HttpThreadTransport; onQuestion: (view: GridSourceView, question: string) => Promise<void>
  requestedView?:ThreadSourceViewRequest;requestNonce?:number;onManualNavigate?:()=>void;onDraftQuestion?:(prompt:string)=>void
}
export default function GridSourceWorkspace(props:SourceWorkspaceProps) {
  if(props.requestedView)return <ScopedSourceWorkspace key={props.requestedView.scope_id} {...props}
    scope={{scope_id:props.requestedView.scope_id,name:props.requestedView.scope_name||props.requestedView.scope_id}}/>
  return <DiscoveredSourceWorkspace {...props}/>
}
function DiscoveredSourceWorkspace(props:SourceWorkspaceProps) {
  const [scopes,setScopes]=useState<GridSourceScope[]>(),[error,setError]=useState(''),[revision,setRevision]=useState(0)
  const [selected,setSelected]=useSessionViewState<string>('source-topology.selected-scope','')
  useEffect(()=>{
    const controller=new AbortController();setError('');setScopes(undefined)
    props.transport.gridSourceScopes(controller.signal).then(value=>{if(!controller.signal.aborted)setScopes(value)})
      .catch(cause=>{if(!controller.signal.aborted)setError(cause instanceof Error?cause.message:'电网范围目录暂时无法读取。')})
    return()=>controller.abort()
  },[props.transport,revision])
  const scope=scopes?.find(item=>item.scope_id===selected)
  return <>
    <section className="grid-source-workspace" aria-label="选择源电网">
      {!scopes&&!error&&<p role="status">正在读取电网范围…</p>}
      {error&&<p role="alert">{error} <button type="button" onClick={()=>setRevision(value=>value+1)}>重新读取</button></p>}
      {scopes?.length===0&&<p>暂无可浏览的登记电网范围。</p>}
      {!!scopes?.length&&<label>电网范围<select value={scope?.scope_id||''} onChange={event=>{props.onManualNavigate?.();setSelected(event.target.value)}}>
        <option value="">请选择电网范围</option>{scopes.map(item=><option key={item.scope_id} value={item.scope_id}>{item.name}</option>)}
      </select></label>}
    </section>
    {scope&&<ScopedSourceWorkspace key={scope.scope_id} {...props} scope={scope}/>}
  </>
}
function ScopedSourceWorkspace({ transport, onQuestion, requestedView, requestNonce, onManualNavigate, onDraftQuestion, scope }: SourceWorkspaceProps&{scope:GridSourceScope}) {
  const scopeId=scope.scope_id,scopeName=scope.name
  const scopedRoot=useMemo<Selection>(()=>({...root,label:`${scopeName}全网元件`,voltageMin:requestedView?.voltage_min_kv}),[scopeName,requestedView?.voltage_min_kv])
  const scopedRegion=useMemo<Selection>(()=>({...region,label:`${scopeName}站点总览`,voltageMin:requestedView?.voltage_min_kv}),[scopeName,requestedView?.voltage_min_kv])
  const requestIdentity=requestedView?JSON.stringify([requestedView,requestNonce]):undefined
  const initial=useMemo<Selection>(()=>requestedView?{level:requestedView.level,selected_object_id:requestedView.selected_object_id,
    label:requestedView.selected_object_id||`${scopeName}${requestedView.level==='region'?'站点总览':'全网元件'}`,
    viewRef:requestedView.view_ref,voltageMin:requestedView.voltage_min_kv,
    sourceSnapshot:requestedView.source_snapshot.metadata_snapshot,sourceInstance:requestedView.source_snapshot.source_instance}:scopedRegion,[requestIdentity,scopeName,scopedRegion])
  const initialPath=useMemo(()=>initial.level===null||initial.level==='region'?[initial]:[scopedRegion,initial],[initial,scopedRegion])
  const [savedPath,setSavedPath] = useSessionViewState<unknown>(`source-topology.path:${scopeId}`,initialPath)
  const appliedRequest=useSessionViewRef<string|undefined>(`source-topology.applied:${scopeId}`,undefined)
  const path=requestIdentity&&appliedRequest.current!==requestIdentity?initialPath:restorePath(savedPath,scopedRegion)
  function setPath(next: Selection[] | ((previous: Selection[])=>Selection[])) {
    setSavedPath((previous:unknown)=>typeof next==='function'?next(restorePath(previous,scopedRoot)):next)
  }
  useEffect(()=>{
    if(!requestedView)return
    const identity=JSON.stringify([requestedView,requestNonce])
    if(appliedRequest.current===identity)return
    appliedRequest.current=identity
    setPath(initialPath)
  },[requestedView?.view_ref,requestedView?.scope_id,requestedView?.scope_name,requestedView?.level,requestedView?.selected_object_id,
    requestedView?.voltage_min_kv,requestedView?.source_snapshot.metadata_snapshot,requestedView?.source_snapshot.source_instance,requestNonce])
  const [view,setView] = useState<GridSourceView>()
  const [error,setError] = useState('')
  const [loading,setLoading] = useState(false)
  const [counts,setCounts] = useState([0,0])
  const [revision,setRevision] = useState(0)
  const [question,setQuestion] = useState('当前源拓扑视图有多少节点和连接，各是什么对象类型？请说明选择规则、边界策略、来源快照及质量缺口。')
  const [asking,setAsking] = useState(false)
  const [inspectorOpen,setInspectorOpen] = useState(false)
  const inspectorButtonRef = useRef<HTMLButtonElement>(null)
  const generation = useRef(0)
  const selection = path[path.length-1]
  useEffect(()=>{
    const controller=new AbortController(), ticket=++generation.current
    setView(undefined);setError('');setLoading(true);setCounts([0,0])
    void loadGridSourceView((query,signal)=>transport.gridSourceTopology(query,signal),{
      scope_id:scopeId,level:selection.level,selected_object_id:selection.selected_object_id,
      ...(selection.viewRef?{expected_view_ref:selection.viewRef}:{}),...(selection.voltageMin===undefined?{}:{voltage_min_kv:selection.voltageMin}),
    },controller.signal,(nodes,edges)=>{if(generation.current===ticket)setCounts([nodes,edges])})
      .then(result=>{
        if(selection.sourceSnapshot && (result.page.source_snapshot.metadata_snapshot!==selection.sourceSnapshot
            || result.page.source_snapshot.source_instance!==selection.sourceInstance))
          throw new Error(`来源快照已变化，请回到${scopeName}总览重新加载。`)
        if(selection.sourceRule && result.page.selection.rule_sha256!==selection.sourceRule)
          throw new Error(`来源选择规则已变化，请回到${scopeName}总览重新加载。`)
        if(!controller.signal.aborted&&generation.current===ticket)setView(result)
      })
      .catch(cause=>{if(!controller.signal.aborted)setError(cause instanceof Error?cause.message:'源拓扑读取失败。')})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false)})
    return()=>controller.abort()
  },[transport,selection,revision,scopeId])
  const objects = useMemo(()=>new Map([...(view?.nodes||[]),...(view?.edges||[])].map(item=>[item.id,item])),[view])
  const nodeIds = useMemo(()=>new Set(view?.nodes.map(item=>item.id)),[view])
  const scene = useMemo<NetworkScene|undefined>(()=>view?.page.level==='equipment'?electricalSourceScene(view):view?{
    ref:view.page.view_ref,coordinateSystem:'schematic',displayMode:view.page.level==='region'?'source-regional':'source-detail',
    nodes:view.nodes.map(item=>({id:item.id,label:item.label||item.id,kind:item.kind,sourceRef:item.source_id,stationId:item.station_id??undefined,parentId:item.parent_id??undefined,
      showLabel:sourceLabelVisible(item),
      voltageKv:item.voltage_kv??item.vn_kv,boundary:item.boundary,
      details:[{label:'来源对象',value:item.source_id||item.id},{label:'边界对象',value:item.boundary?'是':'否'},
        ...(item.parent_id?[{label:'上级对象',value:item.parent_id}]:[]),...(item.station_id?[{label:'所属站点',value:item.station_id}]:[])]})),
    edges:view.edges.filter(item=>nodeIds.has(item.source!)&&nodeIds.has(item.target!)).map(item=>({id:item.id,source:item.source!,target:item.target!,kind:item.kind,
      label:item.label||item.id,sourceRef:item.source_id})),
  }:undefined,[view,nodeIds])
  const connectionExpansion=view?.page.level==='station'?view.nodes.find(item=>item.expand?.level==='equipment'
    &&item.expand.selected_object_id===view.page.selected_object_id):undefined
  function activate(item: {id:string}) {
    const object: GridSourceObject|undefined=objects.get(item.id)
    if(object?.expand){onManualNavigate?.();setPath(previous=>[...previous,{...object.expand!,
      label:selection.level==='station'&&object.expand!.level==='equipment'
        &&object.expand!.selected_object_id===selection.selected_object_id?`${selection.label}接线`:object.label||object.id,
      sourceSnapshot:typeof view?.page.source_snapshot.metadata_snapshot==='string'?view.page.source_snapshot.metadata_snapshot:undefined,
      sourceRule:typeof view?.page.selection.rule_sha256==='string'?view.page.selection.rule_sha256:undefined,
      sourceInstance:typeof view?.page.source_snapshot.source_instance==='string'?view.page.source_snapshot.source_instance:undefined,
      voltageMin:typeof view?.page.selection.min_ac_kv==='number'?view.page.selection.min_ac_kv:selection.voltageMin}])}
  }
  async function ask() {
    if(!view||!question.trim()||asking)return
    setAsking(true);setError('')
    try{await onQuestion(view,question.trim())}
    catch(cause){setError(cause instanceof Error?cause.message:'问题资料准备失败。')}
    finally{setAsking(false)}
  }
  const gapCount = (view?.page.source_gaps.length ?? 0) + (view?.page.gaps.length ?? 0)
  const scopeTitle = selection.level===null?`${scopeName} · 全网源元件`:selection.level==='region'?`${scopeName} · 区域站点总览`:selection.level==='station'?`${selection.label} · 站内元件`:`${selection.label} · 元件连接`
  const scopeRuleLabel = typeof view?.page.selection.min_ac_kv==='number'?`交流 ≥ ${view.page.selection.min_ac_kv} kV`:'按来源筛选规则'

  return <WorkbenchShell
    className="grid-source-workspace"
    ariaLabel="源电网拓扑"
    topbar={<>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', minWidth: 0 }}>
        <strong style={{ fontSize: 12.5 }}>{scopeTitle}</strong>
        <nav aria-label={`${scopeName}拓扑视图`} style={{ display: 'inline-flex', gap: 4 }}>
          <button type="button" className="wb-btn" aria-pressed={path[0].level===null} onClick={()=>{onManualNavigate?.();setPath([scopedRoot])}}>全网元件</button>
          <button type="button" className="wb-btn" aria-pressed={path[0].level==='region'} onClick={()=>{onManualNavigate?.();setPath([scopedRegion])}}>站点总览</button>
        </nav>
        <nav className="grid-wb-breadcrumbs" aria-label="拓扑层级">
          {path.map((item,index)=><button key={`${index}:${item.selected_object_id||scopeId}`} type="button" className="wb-btn"
            aria-current={index===path.length-1?'location':undefined} onClick={()=>{onManualNavigate?.();setPath(previous=>previous.slice(0,index+1))}}>{item.label}</button>)}
        </nav>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
        {view && <span className="wb-badge is-slate">{scopeRuleLabel}</span>}
        {connectionExpansion&&<button type="button" className="wb-btn" onClick={()=>activate(connectionExpansion)}>查看站内接线图</button>}
        <button type="button" className="wb-btn" disabled={loading} onClick={()=>{onManualNavigate?.();setPath(previous=>previous.map(item=>({...item,viewRef:undefined,sourceSnapshot:undefined,sourceInstance:undefined,sourceRule:undefined})));setRevision(value=>value+1)}}>
          <RefreshCw size={12} aria-hidden="true" />
          重新加载
        </button>
        <button ref={inspectorButtonRef} type="button" className="wb-btn" aria-expanded={inspectorOpen} aria-pressed={inspectorOpen} onClick={()=>setInspectorOpen(open=>!open)}>
          <Layers size={12} aria-hidden="true" />
          检视与提问
          {gapCount > 0 && <span className="wb-badge is-slate">{gapCount}</span>}
        </button>
      </div>
    </>}
    inspectorOpen={inspectorOpen}
    inspector={<GridInspectorDrawer
      open={inspectorOpen}
      title="检视与提问"
      onClose={() => setInspectorOpen(false)}
      returnFocusTo={inspectorButtonRef}
      elementContent={
        <div className="wb-card">
          <div className="wb-card-title"><span>当前拓扑视域</span></div>
          <p className="grid-source-note">{selection.level==='region'?'站点总览用于导航；潮流与优化使用经校核的母线、线路、变压器等电气模型。':'按来源展示母线、变压器、开关等元件及连接；未做电气母线归并，状态和参数缺口保留。'} 双击对象可下钻；交叉线不表示电气相连。</p>
          {view?.page.level==='equipment'&&<p className="grid-source-note">源接线单线图 · 实线表示源连接，虚线表示设备归属；开关状态未核验，缺失连接不补线。</p>}
          <p className="grid-source-note">视图口径：{typeof view?.page.selection.min_ac_kv==='number'?`交流电压下限 ${view.page.selection.min_ac_kv} kV`:'以来源筛选规则为准'}；目录范围和运行状态不作额外推断。</p>
        </div>
      }
      sourceContent={view ? (
        <div className="wb-card">
          <div className="wb-card-title"><span>来源与质量缺口</span><span className="wb-badge is-slate">{gapCount}</span></div>
          <dl><dt>视图版本</dt><dd>{view.page.view_ref}</dd><dt>选择规则</dt><dd><pre>{JSON.stringify(view.page.selection,null,2)}</pre></dd>
            <dt>来源快照</dt><dd><pre>{JSON.stringify(view.page.source_snapshot,null,2)}</pre></dd></dl>
          <p>共 {gapCount} 项源质量记录，当前显示前 50 项；完整记录保留在本视图的提问资料中。</p>
          <ul>{[...view.page.source_gaps,...view.page.gaps].slice(0,50).map((gap,index)=><li key={index}>{typeof gap==='string'?gap:JSON.stringify(gap)}</li>)}</ul>
          {!!view.unresolvedEndpoints.length&&<p>部分连接的端点未包含在本视图中；这些连接保留来源身份，不推断电气连通性。</p>}
        </div>
      ) : <p role="status">请先加载拓扑视图。</p>}
      gapCount={gapCount}
      question={question}
      onQuestionChange={setQuestion}
      onDraftQuestion={onDraftQuestion ? text => onDraftQuestion(`${scopeName}（${selection.label} · ${view?.page.view_ref ?? ''}）：${text}`) : undefined}
      onSubmitQuestion={view ? () => void ask() : undefined}
      asking={asking}
    />}
    footer={view ? (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', width: '100%' }}>
        <span>{`${view.nodes.length.toLocaleString()} 个源节点 · ${view.edges.length.toLocaleString()} 条源连接 · 未定位端点 ${view.unresolvedEndpoints.length}`}</span>
        {view.page.level==='equipment'&&<span style={{ color: 'var(--wb-muted)' }}>源接线单线图 · 实线表示源连接，虚线表示设备归属；开关状态未核验，缺失连接不补线。</span>}
      </div>
    ) : undefined}
  >
    <div className="grid-wb-stage-wrap">
      {loading&&<p role="status">{`正在读取源拓扑 · ${counts[0].toLocaleString()} 个节点 / ${counts[1].toLocaleString()} 条连接`}</p>}
      {error&&<p role="alert">{error}</p>}
      {scene&&view&&<LargeNetworkView scene={scene} title={selection.label} storageKey={`capstone-source-${scopeId}`} viewKey={`${selection.level}:${selection.selected_object_id||''}:${view.page.view_ref}:source-layout-v3`} onActivate={activate} canActivate={item=>!!objects.get(item.id)?.expand}/>}
    </div>
  </WorkbenchShell>
}
