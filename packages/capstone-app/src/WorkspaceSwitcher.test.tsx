import {afterEach,expect,it,vi} from 'vitest'
import '@testing-library/jest-dom/vitest'
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import WorkspaceSwitcher from './WorkspaceSwitcher'
import type {WorkspaceListResponse,WorkspaceRecord} from './threadHttpTransport'
import {LAST_WORKSPACE_KEY} from './workspaceName'

afterEach(()=>{
  cleanup()
  localStorage.removeItem(LAST_WORKSPACE_KEY)
  window.history.replaceState({},'','/')
})

function makeRecord(name:string,displayName:string,extra:Partial<WorkspaceRecord>={}):WorkspaceRecord{
  return {
    name,
    display_name:displayName,
    description:'',
    is_default:name==='enterprise',
    archived:false,
    thread_count:2,
    created_at:'2026-12-01T00:00:00Z',
    updated_at:'2026-12-01T00:00:00Z',
    ...extra,
  }
}

it('falls back to static identity when workspace endpoint is unavailable (404)',async()=>{
  const listWorkspaces=vi.fn().mockRejectedValue(Object.assign(new Error('not found'),{status:404}))
  render(<WorkspaceSwitcher transport={{listWorkspaces}} currentWorkspace="enterprise"/>)
  await waitFor(()=>expect(listWorkspaces).toHaveBeenCalledTimes(1))
  expect(await screen.findByText('enterprise')).toBeInTheDocument()
  expect(screen.queryByRole('button',{name:/切换工作空间/})).toBeNull()
})

it('lists workspaces, switches URL on click, and creates a new workspace',async()=>{
  const items:WorkspaceRecord[]=[
    makeRecord('enterprise','默认工作空间'),
    makeRecord('grid-ops','调度分析区',{thread_count:5}),
  ]
  const listWorkspaces=vi.fn(async()=>({schema:'capstone-workspaces/1' as const,default_workspace:'enterprise',workspaces:items}))
  const createWorkspace=vi.fn(async(input:{name:string;display_name?:string})=>{
    const created=makeRecord(input.name,input.display_name||input.name,{thread_count:0})
    items.push(created)
    return created
  })
  render(<WorkspaceSwitcher transport={{listWorkspaces,createWorkspace}} currentWorkspace="enterprise"/>)

  const trigger=await screen.findByRole('button',{name:'切换工作空间：默认工作空间'})
  fireEvent.click(trigger)
  expect(screen.getByText('调度分析区')).toBeInTheDocument()

  // Switching updates URL query and clears thread parameter.
  window.history.replaceState({},'','/?workspace=enterprise&thread=thr_1')
  fireEvent.click(screen.getByRole('button',{name:/调度分析区/}))
  expect(new URLSearchParams(window.location.search).get('workspace')).toBe('grid-ops')
  expect(new URLSearchParams(window.location.search).get('thread')).toBeNull()

  // Creating a new workspace persists and switches into it.
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('button',{name:'新建工作空间'}))
  fireEvent.change(screen.getByLabelText('名称（URL 标识）'),{target:{value:'study-2026'}})
  fireEvent.change(screen.getByLabelText('显示名称（可选）'),{target:{value:'年度专题研究'}})
  fireEvent.click(screen.getByRole('button',{name:'创建并进入'}))

  await waitFor(()=>expect(createWorkspace).toHaveBeenCalledWith({name:'study-2026',display_name:'年度专题研究'}))
  expect(new URLSearchParams(window.location.search).get('workspace')).toBe('study-2026')
})

it('renames current workspace, promotes default, archives and restores',async()=>{
  let state:WorkspaceListResponse={
    schema:'capstone-workspaces/1',
    default_workspace:'enterprise',
    workspaces:[
      makeRecord('enterprise','默认工作空间',{is_default:true}),
      makeRecord('team-a','一区专题',{is_default:false}),
    ],
  }
  const listWorkspaces=vi.fn(async(includeArchived=false)=>({
    ...state,
    workspaces:state.workspaces.filter(item=>includeArchived||!item.archived),
  }))
  const updateWorkspace=vi.fn(async(name:string,patch:{display_name?:string;archived?:boolean})=>{
    state={
      ...state,
      workspaces:state.workspaces.map(item=>item.name===name?{...item,...patch}:item),
    }
    return state.workspaces.find(item=>item.name===name)!
  })
  const setDefaultWorkspace=vi.fn(async(name:string)=>{
    state={
      ...state,
      default_workspace:name,
      workspaces:state.workspaces.map(item=>({...item,is_default:item.name===name})),
    }
    return state.workspaces.find(item=>item.name===name)!
  })

  render(<WorkspaceSwitcher transport={{listWorkspaces,updateWorkspace,setDefaultWorkspace}} currentWorkspace="team-a"/>)
  const trigger=await screen.findByRole('button',{name:'切换工作空间：一区专题'})
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('button',{name:'管理当前空间'}))

  fireEvent.change(screen.getByLabelText('显示名称'),{target:{value:'一区新名称'}})
  fireEvent.click(screen.getByRole('button',{name:'保存名称'}))
  await waitFor(()=>expect(updateWorkspace).toHaveBeenCalledWith('team-a',{display_name:'一区新名称'}))
  expect(await screen.findByRole('button',{name:'切换工作空间：一区新名称'})).toBeInTheDocument()

  // Archive switches back to default workspace; showArchived reveals & restores it.
  fireEvent.click(screen.getByRole('button',{name:'归档此空间'}))
  await waitFor(()=>expect(updateWorkspace).toHaveBeenCalledWith('team-a',{archived:true}))
  expect(new URLSearchParams(window.location.search).get('workspace')).toBe('enterprise')

  fireEvent.click(trigger)
  fireEvent.click(screen.getByLabelText('显示已归档'))
  const restore=await screen.findByRole('button',{name:'恢复工作空间 一区新名称'})
  fireEvent.click(restore)
  await waitFor(()=>expect(updateWorkspace).toHaveBeenCalledWith('team-a',{archived:false}))

  fireEvent.click(screen.getByRole('button',{name:'设为默认空间'}))
  await waitFor(()=>expect(setDefaultWorkspace).toHaveBeenCalledWith('team-a'))
})
