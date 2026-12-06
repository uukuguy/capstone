import {useEffect,useState} from 'react'
import {Plus} from 'lucide-react'
import WorkspaceSessionEntry from './WorkspaceSessionEntry'
import {navigateSession} from './SessionNavigation'
import {useWorkspaceNavigation} from './workspaceNavigationContext'
import './sessionEntry.css'

/** Keep the current conversation and draft mounted until creation succeeds. */
export default function SessionNewPopover({onCreated}:{onCreated?:(id:string)=>void}) {
  const sharedNavigation=useWorkspaceNavigation()
  const readOnlyViewer=sharedNavigation?.myRole==='viewer'
  const rolePending=Boolean(sharedNavigation&&sharedNavigation.roleReady===false)
  const [creating,setCreating]=useState(false)
  useEffect(()=>{
    const cancel=()=>setCreating(false)
    window.addEventListener('popstate',cancel)
    return()=>window.removeEventListener('popstate',cancel)
  },[])
  return <><button type="button" className="thread-session-new" disabled={creating||readOnlyViewer||rolePending} aria-busy={creating} title={readOnlyViewer?'只读权限无法新建会话':undefined} onClick={()=>setCreating(true)}><Plus size={16} aria-hidden="true"/>新建会话</button>
    {creating&&!readOnlyViewer&&<WorkspaceSessionEntry compact onCreated={id=>{setCreating(false);(onCreated??navigateSession)(id)}}/>}
  </>
}
