import {createContext,useContext,type RefObject} from 'react'
import type {AuthUser,ThreadAccessMode} from './threadAccess'
import type {WorkspaceMemberRole} from './threadHttpTransport'
import type {GatewayConnectionStatus} from './threadInput'
import type {ThreadListPage} from './threadManagement'

export type WorkspaceCopilotControl={
  available:boolean
  open:boolean
  toggle:()=>void
  summon:(quote?:string)=>void
  triggerRef:RefObject<HTMLButtonElement|null>
}

export type WorkspaceNavigationState={
  enterprise?:boolean
  open:boolean
  setOpen?:(open:boolean)=>void
  toggle:()=>void
  compact?:boolean
  toggleCompact?:()=>void
  panelId:string
  toggleRef:RefObject<HTMLButtonElement|null>
  gateway:GatewayConnectionStatus|undefined
  threadGatewayLabel?:string
  threadGatewayKey?:string
  openThreadGatewayDossier?:()=>void
  catalog:ThreadListPage|null
  refreshCatalog:()=>void
  myRole?:WorkspaceMemberRole
  roleReady?:boolean
  authUser?:AuthUser|null
  accessMode?:ThreadAccessMode
  copilot?:WorkspaceCopilotControl
}
export const WorkspaceNavigationContext=createContext<WorkspaceNavigationState|null>(null)
export const useWorkspaceNavigation=()=>useContext(WorkspaceNavigationContext)
