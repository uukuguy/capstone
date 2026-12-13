import {lazy, Suspense, useEffect, useState} from 'react'
import {formatWorkspaceTitle} from './appBuild'
import type {CapstoneClient} from './api'
import ThreadFixtureApp from './LazyThreadFixtureApp'
import ThreadLiveEntry from './ThreadLiveEntry'
import {currentWorkspaceName, defaultWorkspaceName, ensureWorkspaceLocation, rememberWorkspaceName, savedWorkspaceName} from './workspaceName'
import {getAuthSession, getThreadLaneInfo, readThreadAccess} from './threadAccess'
import type {ThreadUiFixtureId} from './threadUiFixtures'

export {readerAnswerText} from './readerAnswerText'

const LegacyCaseApp = lazy(() => import('./LegacyCaseApp'))
type Props = {clientFactory?: (token: string) => CapstoneClient}

export default function App({ clientFactory }: Props) {
  const [,refreshLocation]=useState(0)
  useEffect(()=>{const changed=()=>refreshLocation(value=>value+1);window.addEventListener('popstate',changed);return()=>window.removeEventListener('popstate',changed)},[])
  const params = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search)
  const path = typeof window === 'undefined' ? '/' : window.location.pathname
  const legacyEnterpriseEntry = path === '/enterprise' || path === '/enterprise/'
  const defaultWorkspace=path==='/'&&!params?.has('thread')&&!params?.has('thread-fixture')&&!params?.has('workspace')
  const enterpriseWorkspace=!!params?.has('workspace')||defaultWorkspace
  let workspaceName='enterprise',workspaceError=''
  try{workspaceName=currentWorkspaceName()}catch(error){workspaceError=error instanceof Error?error.message:'工作空间名称无效'}
  const liveThreadRoute=params?.get('thread')||'new'
  useEffect(()=>{
    if(legacyEnterpriseEntry){
      const url=new URL(window.location.href)
      url.pathname='/'
      if(!url.searchParams.has('workspace'))url.searchParams.set('workspace',defaultWorkspaceName)
      window.history.replaceState(window.history.state,'',url)
      refreshLocation(value=>value+1)
    }else if(defaultWorkspace){
      const saved=savedWorkspaceName()
      if(saved){
        ensureWorkspaceLocation(saved)
        refreshLocation(value=>value+1)
        return
      }
      const controller=new AbortController()
      const origin=import.meta.env.VITE_API_ORIGIN||''
      void readThreadAccess(origin,controller.signal)
        .then(()=>{
          if(!controller.signal.aborted){
            const authUser=getAuthSession().user
            ensureWorkspaceLocation(authUser?.default_workspace||authUser?.personal_workspace||getThreadLaneInfo().defaultWorkspace)
            refreshLocation(value=>value+1)
          }
        })
        .catch(()=>{if(!controller.signal.aborted){ensureWorkspaceLocation();refreshLocation(value=>value+1)}})
      return()=>controller.abort()
    }
  },[legacyEnterpriseEntry,defaultWorkspace])
  useEffect(()=>{if(enterpriseWorkspace&&!workspaceError&&!defaultWorkspace)rememberWorkspaceName(workspaceName)},[enterpriseWorkspace,workspaceError,defaultWorkspace,workspaceName])
  useEffect(()=>{document.title=formatWorkspaceTitle(__CAPSTONE_BUILD__,{prefix:enterpriseWorkspace?undefined:'电网分析',isProd:import.meta.env.PROD})},[enterpriseWorkspace])
  const fixtureRoute = params?.get('thread-fixture')
  if(workspaceError)return <main role="alert">{workspaceError}</main>
  if(legacyEnterpriseEntry)return <main role="status">正在打开工作空间…</main>
  if(defaultWorkspace)return <main role="status">正在创建工作空间…</main>
  const fixtureIds = new Set<ThreadUiFixtureId>(['idle-ieee39', 'historical-live-attempt', 'resync-required', 'interrupted-attempt'])
  if (fixtureRoute && fixtureIds.has(fixtureRoute as ThreadUiFixtureId)) {
    const workspace=!!params?.has('workspace')
    return <ThreadFixtureApp fixtureId={fixtureRoute as ThreadUiFixtureId} presentation={workspace ? 'workspace' : undefined}
      navigation={workspace && <nav id="thread-session-navigation" className="thread-session-navigation" aria-label="任务会话"><p role="status">离线会话预览</p><a aria-current="page" href={`/?workspace=enterprise&thread-fixture=${fixtureRoute}`}>当前记录会话</a></nav>} />
  }
  if (enterpriseWorkspace) return <ThreadLiveEntry key={`conversation.${workspaceName}`} threadId={liveThreadRoute} presentation="workspace" />
  if (params?.get('thread')) return <ThreadLiveEntry threadId={liveThreadRoute} />
  if (path !== '/old' && path !== '/old/') return <ThreadLiveEntry threadId="new" />
  return <Suspense fallback={<main role="status">正在加载案例…</main>}>
    <LegacyCaseApp clientFactory={clientFactory} />
  </Suspense>
}
