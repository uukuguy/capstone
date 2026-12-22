import {afterEach,expect,it,vi} from 'vitest'
import '@testing-library/jest-dom/vitest'
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import WorkspaceSwitcher from './WorkspaceSwitcher'
import {resetAuthSession,setAuthSession} from './threadAccess'
import type {WorkspaceListResponse,WorkspaceMemberRecord,WorkspaceRecord} from './threadHttpTransport'
import {LAST_WORKSPACE_KEY} from './workspaceName'

afterEach(()=>{
  cleanup()
  resetAuthSession()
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

it('groups personal vs shared workspaces, creates with visibility, and manages members in account mode',async()=>{
  const alice={
    user_id:'usr_alice',
    username:'alice',
    display_name:'Alice',
    role:'admin' as const,
    auth_provider:'local',
    personal_workspace:'personal-alice',
    default_workspace:'personal-alice',
  }
  setAuthSession({mode:'account',authenticated:true,bootstrapRequired:false,authProviders:['local'],user:alice})
  const members:WorkspaceMemberRecord[]=[{
    workspace_name:'team-grid',
    user_id:'usr_alice',
    username:'alice',
    display_name:'Alice',
    role:'owner',
    added_by:null,
    created_at:'2026-12-06T00:00:00Z',
    updated_at:'2026-12-06T00:00:00Z',
  }]
  const listWorkspaces=vi.fn(async()=>({
    schema:'capstone-workspaces/1' as const,
    default_workspace:'enterprise',
    workspaces:[
      makeRecord('personal-alice','Alice 的个人空间',{is_default:false,is_personal:true,visibility:'private',my_role:'owner'}),
      makeRecord('team-grid','团队电网',{is_default:false,is_personal:false,visibility:'shared',my_role:'owner'}),
    ],
  }))
  const createWorkspace=vi.fn(async(input:{name:string;visibility?:string})=>makeRecord(input.name,input.name,{visibility:(input.visibility||'shared') as 'shared'|'private'}))
  const listWorkspaceMembers=vi.fn(async()=>[...members])
  const listMemberCandidates=vi.fn(async()=>[{user_id:'usr_bob',username:'bob',display_name:'Bob',role:'member' as const}])
  const upsertWorkspaceMember=vi.fn(async(_ws:string,userId:string,role:'owner'|'editor'|'viewer')=>{
    const rec:WorkspaceMemberRecord={workspace_name:'team-grid',user_id:userId,username:'bob',display_name:'Bob',role,added_by:'usr_alice',created_at:'2026-12-06T00:00:00Z',updated_at:'2026-12-06T00:00:00Z'}
    const idx=members.findIndex(m=>m.user_id===userId)
    if(idx>=0)members[idx]=rec
    else members.push(rec)
    return rec
  })
  const removeWorkspaceMember=vi.fn(async(_ws:string,userId:string)=>{
    const idx=members.findIndex(m=>m.user_id===userId)
    if(idx>=0)members.splice(idx,1)
  })

  render(<WorkspaceSwitcher transport={{listWorkspaces,createWorkspace,updateWorkspace:vi.fn(),listWorkspaceMembers,listMemberCandidates,upsertWorkspaceMember,removeWorkspaceMember}} currentWorkspace="team-grid" authUser={alice}/>)
  const trigger=await screen.findByRole('button',{name:'切换工作空间：团队电网'})
  fireEvent.click(trigger)
  expect(screen.getByText('个人空间')).toBeInTheDocument()
  expect(screen.getByText('共享空间')).toBeInTheDocument()

  // Member management
  fireEvent.click(screen.getByRole('button',{name:'管理当前空间'}))
  expect(await screen.findByRole('region',{name:'成员管理'})).toBeInTheDocument()
  await waitFor(()=>expect(listMemberCandidates).toHaveBeenCalled())
  fireEvent.change(screen.getByLabelText('新增成员角色'),{target:{value:'viewer'}})
  fireEvent.click(screen.getByRole('button',{name:'添加'}))
  await waitFor(()=>expect(upsertWorkspaceMember).toHaveBeenCalledWith('team-grid','usr_bob','viewer'))
  expect(await screen.findByText('@bob')).toBeInTheDocument()

  // Change Bob role to editor then remove Bob
  fireEvent.change(screen.getByLabelText('成员角色 bob'),{target:{value:'editor'}})
  await waitFor(()=>expect(upsertWorkspaceMember).toHaveBeenCalledWith('team-grid','usr_bob','editor'))
  fireEvent.click(screen.getByRole('button',{name:'移除成员 bob'}))
  await waitFor(()=>expect(removeWorkspaceMember).toHaveBeenCalledWith('team-grid','usr_bob'))

  // Create private workspace
  fireEvent.click(screen.getByRole('button',{name:'新建工作空间'}))
  fireEvent.change(screen.getByLabelText('名称（URL 标识）'),{target:{value:'alice-lab'}})
  fireEvent.change(screen.getByLabelText('空间可见性'),{target:{value:'private'}})
  fireEvent.click(screen.getByRole('button',{name:'创建并进入'}))
  await waitFor(()=>expect(createWorkspace).toHaveBeenCalledWith({name:'alice-lab',visibility:'private'}))
})

it('shows read-only indicator and hides rename/archive when user is viewer',async()=>{
  const bob={
    user_id:'usr_bob',
    username:'bob',
    display_name:'Bob',
    role:'member' as const,
    auth_provider:'local',
    personal_workspace:'personal-bob',
    default_workspace:'personal-bob',
  }
  setAuthSession({mode:'account',authenticated:true,bootstrapRequired:false,authProviders:['local'],user:bob})
  const listWorkspaces=vi.fn(async()=>({
    schema:'capstone-workspaces/1' as const,
    default_workspace:'enterprise',
    workspaces:[
      makeRecord('team-grid','团队电网',{is_default:false,is_personal:false,visibility:'shared',my_role:'viewer'}),
    ],
  }))
  render(<WorkspaceSwitcher transport={{listWorkspaces,updateWorkspace:vi.fn()}} currentWorkspace="team-grid" authUser={bob}/>)
  const trigger=await screen.findByRole('button',{name:'切换工作空间：团队电网'})
  expect(trigger).toHaveTextContent('只读')
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('button',{name:'管理当前空间'}))
  expect(await screen.findByText(/当前权限为「只读」/)).toBeInTheDocument()
  expect(screen.queryByRole('button',{name:'保存名称'})).toBeNull()
  expect(screen.queryByRole('button',{name:'归档此空间'})).toBeNull()
})

it('opens a separate section for admin visits without changing the account or its default',async()=>{
  const admin={user_id:'usr_alice',username:'alice',display_name:'Alice',role:'admin' as const,
    auth_provider:'local',personal_workspace:'personal-alice',default_workspace:'personal-alice'}
  const workspaces=[
    makeRecord('personal-alice','Alice 的空间',{is_personal:true,my_role:'owner',owner_user_id:'usr_alice'}),
    makeRecord('personal-bob','Bob 的空间',{is_personal:true,my_role:'editor',owner_user_id:'usr_bob'}),
  ]
  const transport={
    listWorkspaces:vi.fn(async()=>({schema:'capstone-workspaces/1' as const, default_workspace:'personal-alice',workspaces})),
    updateWorkspace:vi.fn(),setDefaultWorkspace:vi.fn(),
  }
  const fetcher=vi.fn()
  vi.stubGlobal('fetch',fetcher)
  try {
    window.history.replaceState({},'','/?workspace=personal-alice&thread=thr_old')
    const {rerender}=render(<WorkspaceSwitcher transport={transport} currentWorkspace="personal-alice" authUser={admin}/>)
    fireEvent.click(await screen.findByRole('button',{name:'切换工作空间：Alice 的空间'}))
    expect(screen.getByText('其他用户的个人空间')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',{name:/Bob 的空间/}))
    const params=new URLSearchParams(window.location.search)
    expect(params.get('workspace')).toBe('personal-bob')
    expect(params.has('thread')).toBe(false)
    expect(fetcher).not.toHaveBeenCalled()
    rerender(<WorkspaceSwitcher transport={transport} currentWorkspace="personal-bob" authUser={admin}/>)
    const current=await screen.findByRole('button',{name:'切换工作空间：Bob 的空间'})
    expect(current).toHaveTextContent('管理员访问')
    fireEvent.click(current)
    expect(screen.queryByRole('button',{name:'管理当前空间'})).toBeNull()
    expect(screen.getByRole('button',{name:/Alice 的空间/})).toBeEnabled()
  } finally {
    vi.unstubAllGlobals()
  }
})

it('persists default_workspace to server preferences when switching workspaces in account mode',async()=>{
  const admin={
    user_id:'usr_admin',
    username:'admin',
    display_name:'管理员',
    role:'admin' as const,
    auth_provider:'local',
    personal_workspace:'personal-admin',
    default_workspace:'personal-admin',
  }
  setAuthSession({mode:'account',authenticated:true,bootstrapRequired:false,authProviders:['local'],user:admin})
  const fetcher=vi.fn(async(url:string|URL)=>new Response(JSON.stringify({
    schema:'capstone-auth-me/1',
    mode:'account',
    authenticated:true,
    bootstrap_required:false,
    user:{...admin,default_workspace:'enterprise'},
  })))
  vi.stubGlobal('fetch',fetcher)
  const listWorkspaces=vi.fn(async()=>({
    schema:'capstone-workspaces/1' as const,
    default_workspace:'enterprise',
    workspaces:[
      makeRecord('personal-admin','管理员 的空间',{is_personal:true,owner_user_id:'usr_admin',visibility:'private',my_role:'owner'}),
      makeRecord('enterprise','enterprise',{is_default:true,visibility:'shared',my_role:'owner'}),
    ],
  }))
  render(<WorkspaceSwitcher transport={{listWorkspaces}} currentWorkspace="personal-admin" authUser={admin}/>)
  const trigger=await screen.findByRole('button',{name:'切换工作空间：管理员 的空间'})
  fireEvent.click(trigger)
  fireEvent.click(await screen.findByRole('button',{name:/enterprise/}))
  await waitFor(()=>expect(fetcher).toHaveBeenCalledWith(
    expect.stringContaining('/api/v1/auth/preferences'),
    expect.objectContaining({
      method:'PATCH',
      body:JSON.stringify({default_workspace:'enterprise'}),
    }),
  ))
})
