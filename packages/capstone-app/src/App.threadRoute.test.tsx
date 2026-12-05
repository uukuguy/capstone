import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { resetThreadLaneInfo } from './threadAccess'
import { LAST_WORKSPACE_KEY } from './workspaceName'

beforeEach(() => vi.stubGlobal('fetch', vi.fn(async (url: string | URL) =>
  String(url).endsWith('/workbench-preparation') ? new Response('', { status: 404 })
    : new Response(JSON.stringify({ schema: 'capstone-thread-access/1', mode: 'operator' })))))
afterEach(() => { cleanup(); localStorage.removeItem(LAST_WORKSPACE_KEY); resetThreadLaneInfo(); window.history.replaceState({}, '', '/'); vi.unstubAllGlobals() })

describe('Thread fixture entry point', () => {
  it('normalizes the old enterprise URL and preserves its parameters', async () => {
    window.history.replaceState({}, '', '/enterprise/?workspace=research&operator=1#saved')
    sessionStorage.removeItem('capstone.thread.operatorToken')
    const { container } = render(<App />)

    expect(await screen.findByRole('heading', { name: '新建任务会话' })).toBeTruthy()
    expect(container.querySelector('.workspace-route-frame')).toBeTruthy()
    expect(window.location.pathname).toBe('/')
    expect(window.location.hash).toBe('#saved')
    expect(new URLSearchParams(window.location.search).get('operator')).toBe('1')
    expect(new URLSearchParams(window.location.search).get('workspace')).toBe('research')
  })
  it('opens the default workspace entry without generating random workspaces', async () => {
    window.history.replaceState({}, '', '/')
    sessionStorage.removeItem('capstone.thread.operatorToken')
    render(<App />)
    expect(await screen.findByRole('heading', { name: '新建任务会话' })).toBeTruthy()
    expect(new URLSearchParams(window.location.search).get('workspace')).toBe('enterprise')
    expect(screen.queryByText('案例库')).toBeNull()
    expect(screen.queryByRole('button', { name: '任务执行' })).toBeNull()
    expect(document.querySelector('.enterprise-workspace')).toBeNull()
  })
  it('adopts server default_workspace from thread-access when visiting root without saved choice', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string | URL) =>
      String(url).endsWith('/workbench-preparation') ? new Response('', { status: 404 })
        : new Response(JSON.stringify({ schema: 'capstone-thread-access/1', mode: 'operator', default_workspace: 'team-grid' }))))
    window.history.replaceState({}, '', '/')
    sessionStorage.removeItem('capstone.thread.operatorToken')
    render(<App />)
    expect(await screen.findByRole('heading', { name: '新建任务会话' })).toBeTruthy()
    await waitFor(() => expect(new URLSearchParams(window.location.search).get('workspace')).toBe('team-grid'))
  })
  it('opens the fixture workspace without bootstrapping the legacy Case API', async () => {
    window.history.replaceState({}, '', '/?thread-fixture=idle-ieee39')
    render(<App />)

    expect(await screen.findByRole('region', { name: '电网模型区' })).toBeTruthy()
    expect(screen.queryByText('案例库')).toBeNull()
  })

  it('opens the live Thread entry without bootstrapping the legacy Case API', async () => {
    window.history.replaceState({}, '', '/?thread=thr_demo_39')
    sessionStorage.removeItem('capstone.thread.operatorToken')
    render(<App />)

    expect(await screen.findByRole('heading', { name: '连接 Thread' })).toBeTruthy()
    expect(screen.getByLabelText('Operator token')).toBeTruthy()
    expect(screen.queryByText('案例库')).toBeNull()
  })
})
