import {useEffect, useRef, useState} from 'react'
import type {HttpThreadTransport} from './threadHttpTransport'
import './gatewayMap.css'

interface Receipt {tool:string; tool_call_id:string; observed_at:string}
interface Item {id:string; source_receipt:Receipt}
interface Node extends Item {label:string; kind:string; identity:string[]; unit?:string; type_label?:string}
interface Edge extends Item {source:string; target:string; relation:string; field?:string}
interface Graph {nodes:Node[]; edges:Edge[]}
interface Point {x:number; y:number}

async function readGraph(transport:HttpThreadTransport, thread:string, signal:AbortSignal) {
  const graph:Graph={nodes:[],edges:[]}
  let cursor=0
  while (!signal.aborted) {
    const page=await transport.gatewayMapPage(thread,cursor,signal) as Graph & {next_after:number|null}
    if(!Array.isArray(page.nodes)||!Array.isArray(page.edges))throw Error('invalid map page')
    graph.nodes.push(...page.nodes)
    graph.edges.push(...page.edges)
    if(page.next_after===null)return graph
    if(!Number.isSafeInteger(page.next_after)||page.next_after<=cursor)throw Error('invalid map cursor')
    cursor=page.next_after
  }
  throw new DOMException('Aborted','AbortError')
}

export default function GatewayMap({transport,thread,gateway}:{transport:HttpThreadTransport;thread:string;gateway?:string}){
  const [graph,setGraph]=useState<Graph>({nodes:[],edges:[]})
  const [status,setStatus]=useState('正在读取网关全景…')
  const [selected,select]=useState('')
  const [zoom,setZoom]=useState(1)
  const [pan,setPan]=useState<Point>({x:0,y:0})
  const [positions,setPositions]=useState<Record<string,Point>>({})
  const drag=useRef<{id?:string;start:Point;origin:Point;moved:boolean}|undefined>(undefined)
  const svg=useRef<SVGSVGElement>(null)
  useEffect(()=>{
    const controller=new AbortController()
    let timer:ReturnType<typeof setTimeout>
    async function refresh(){
      try{
        const current=await readGraph(transport,thread,controller.signal)
        if(controller.signal.aborted)return
        setGraph(current)
        setStatus(current.nodes.length?'':'尚未探索此网关')
      }catch{
        if(!controller.signal.aborted)setStatus('暂时无法读取网关全景，正在重试。')
      }finally{
        if(!controller.signal.aborted)timer=setTimeout(refresh,5000)
      }
    }
    void refresh()
    return ()=>{controller.abort();clearTimeout(timer)}
  },[transport,thread,gateway])
  const points=new Map(graph.nodes.map((n,i)=>{
    const radius=Math.ceil((Math.sqrt(i+1)-1)/2)
    const side=Math.max(1,radius*2)
    const offset=(2*radius+1)**2-1-i
    const t=offset%side
    const xy=[[radius-t,radius],[-radius,radius-t],[-radius+t,-radius],[radius,-radius+t]][Math.floor(offset/side)%4]
    return [n.id,positions[n.id]??{x:xy[0]*210,y:xy[1]*120}] as const
  }))
  function fitGraph(){
    const values=Array.from(points.values())
    if(!values.length){setZoom(1);setPan({x:0,y:0});return}
    const xs=values.map(p=>p.x),ys=values.map(p=>p.y)
    const left=Math.min(...xs)-90,right=Math.max(...xs)+90
    const top=Math.min(...ys)-40,bottom=Math.max(...ys)+40
    const scale=Math.min(1,600/(right-left),480/(bottom-top))
    setZoom(scale)
    setPan({x:-(left+right)*scale/2,y:-(top+bottom)*scale/2})
  }
  const node=graph.nodes.find(n=>n.id===selected)
  const edge=graph.edges.find(e=>e.id===selected)
  const receipt=(node??edge)?.source_receipt
  function point(clientX:number,clientY:number){
    const matrix=svg.current!.getScreenCTM()!
    return new DOMPoint(clientX,clientY).matrixTransform(matrix.inverse())
  }
  return <section className="gateway-map">
    <header><strong>网关全景</strong><small>{gateway} · {graph.nodes.length} 个节点 · {graph.edges.length} 条关系</small></header>
    <div className="gateway-map-frame">
    <svg ref={svg} viewBox="-300 -240 600 480" aria-label="网关数据关系画布"
      onWheel={e=>setZoom(z=>Math.max(.15,Math.min(5,z*Math.exp(-e.deltaY*.002))))}
      onPointerDown={e=>{
        const id=(e.target as Element).closest('[data-node]')?.getAttribute('data-node')??undefined
        const origin=id?points.get(id)!:pan
        drag.current={id,start:point(e.clientX,e.clientY),origin,moved:false}
        ;(e.target as Element).setPointerCapture(e.pointerId)
      }}
      onPointerMove={e=>{
        const state=drag.current
        if(!state)return
        const p=point(e.clientX,e.clientY),dx=p.x-state.start.x,dy=p.y-state.start.y
        if(!state.moved&&Math.abs(dx)+Math.abs(dy)<3)return
        state.moved=true
        if(state.id)setPositions(previous=>({...previous,[state.id!]:{x:state.origin.x+dx/zoom,y:state.origin.y+dy/zoom}}))
        else setPan({x:state.origin.x+dx,y:state.origin.y+dy})
      }}
      onPointerUp={()=>{drag.current=undefined}} onPointerCancel={()=>{drag.current=undefined}}>
      <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
      {graph.edges.map(e=>{
        const a=points.get(e.source),b=points.get(e.target)
        if(!a||!b)return null
        return <g key={e.id} role="button" tabIndex={0} aria-label={e.relation} onClick={()=>select(e.id)} onKeyDown={k=>{if(k.key==='Enter')select(e.id)}}>
          <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#77a293" strokeWidth={2}/>
          <text className="gateway-map-edge" x={(a.x+b.x)/2} y={(a.y+b.y)/2}>{e.relation==='catalog_metric'?'目录指标':e.relation}</text>
        </g>
      })}
      {graph.nodes.map(n=>{
        const p=points.get(n.id)!
        return <g key={n.id} data-node={n.id} transform={`translate(${p.x},${p.y})`} role="button" tabIndex={0} aria-label={n.label} onClick={()=>select(n.id)} onKeyDown={e=>{if(e.key==='Enter')select(n.id)}}>
          <title>{n.label}</title><rect x="-76" y="-26" width="152" height="52" rx="10" fill={n.kind==='metric'?'#ebf1fa':'#edf6ef'} stroke={selected===n.id?'#295e48':'#a3bcae'}/>
          <text x="-65" y="-6" fontSize="11">{n.type_label??(n.kind==='metric'?'指标':'对象')}</text>
          <text x="-65" y="13">{n.label.length>11?n.label.slice(0,10)+'…':n.label}</text>
        </g>
      })}
      </g>
    </svg>{status&&<p role="status">{status}</p>}</div>
    <footer><button onClick={fitGraph}>查看全图</button>
    {receipt&&<div><b>{node?.label??edge?.relation}</b> {node?.unit??edge?.field}<br/>{node?.identity.join(' / ')}<br/>{receipt.tool} · {receipt.observed_at}<br/>{receipt.tool_call_id}</div>}</footer>
  </section>
}
