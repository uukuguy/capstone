import {createContext,useContext,type RefObject} from 'react'
import type {AuthUser} from './threadAccess'
import type {WorkspaceMemberRole} from './threadHttpTransport'
import type {GatewayConnectionStatus} from './threadInput'
import type {ThreadListPage} from './threadManagement'

export type WorkspaceNavigationState={
  enterprise?:boolean
  open:boolean
  setOpen?:(open:boolean)=>void
  toggle:()=>void
  panelId:string
  toggleRef:RefObject<HTMLButtonElement|null>
  gateway:GatewayConnectionStatus|undefined
  catalog:ThreadListPage|null
  refreshCatalog:()=>void
  myRole?:WorkspaceMemberRole
  roleReady?:boolean
  authUser?:AuthUser|null
}
export const WorkspaceNavigationContext=createContext<WorkspaceNavigationState|null>(null)
export const useWorkspaceNavigation=()=>useContext(WorkspaceNavigationContext)
