import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AppVersion, CompanionLaneSwitcher, PageHeader } from './AppHeader'
import type { AppEnvironment } from './appBuild'
import { readThreadAccess, resetThreadLaneInfo } from './threadAccess'
import { version as packageVersion } from '../package.json'

afterEach(() => { cleanup(); resetThreadLaneInfo(); vi.unstubAllGlobals(); vi.unstubAllEnvs() })

it('shows the build revision beside the product name', () => {
  render(<PageHeader />)
  const version = screen.getByLabelText('App 版本')
  expect(version.textContent).toContain(`环境未配置 · v${packageVersion} · `)
  expect(version.textContent).toMatch(/ · (?:[a-f0-9]{8}|开发版)$/)
  expect(version.getAttribute('title')).toContain('源代码版本')
})

it.each<AppEnvironment | null>(['local-dev', 'local-demo', 'intranet-dev', 'dky3-dev', 'dky3-stable', 'dky3-canary', 'cloud-dev', 'cloud-demo', null])('shows explicit environment %s beside version and revision', environment => {
  render(<AppVersion build={{ version: '0.1.0', revision: 'a'.repeat(40), dirty: true, environment }} />)
  const version = screen.getByLabelText('App 版本')
  expect(version.textContent).toBe(`${environment ?? '环境未配置'} · v0.1.0 · aaaaaaaa *`)
  expect(version.title).toContain('含未提交修改')
})

it('labels the frozen static local trial distinctly from the developer runtime', () => {
  vi.stubEnv('PROD', true)
  render(<AppVersion build={{ version: '0.1.0', revision: 'a'.repeat(40), dirty: false, environment: 'local-dev' }} />)
  const version = screen.getByLabelText('App 版本')
  expect(version.textContent).toBe('user-local · v0.1.0 · aaaaaaaa')
  expect(version.title).toContain('环境：user-local')
  expect(version.textContent).not.toContain('local-dev')
})

it('keeps the developer local-dev label in development', () => {
  vi.stubEnv('PROD', false)
  render(<AppVersion build={{ version: '0.1.0', revision: 'a'.repeat(40), dirty: false, environment: 'local-dev' }} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · v0.1.0 · aaaaaaaa')
})

it('shows the repository commit when the product commit differs', () => {
  render(<AppVersion build={{ version: '0.1.0', revision: 'b'.repeat(40), repositoryRevision: 'c'.repeat(40), dirty: false, environment: 'local-dev' }} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · v0.1.0 · cccccccc')
})

it('keeps the intranet label on a packaged build', () => {
  vi.stubEnv('PROD', true)
  render(<AppVersion build={{ version: '0.1.0', revision: 'd'.repeat(40), dirty: false, environment: 'intranet-dev' }} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('intranet-dev · v0.1.0 · dddddddd')
})

it('refreshes development environment and retains the label on focus', async () => {
  vi.stubEnv('MODE', 'development')
  vi.stubEnv('DEV', true)
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ version: '0.1.0', revision: 'b'.repeat(40), dirty: false, environment: 'local-demo' })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ version: '0.1.0', revision: 'c'.repeat(40), dirty: false, environment: 'cloud-prod' })))
  vi.stubGlobal('fetch', fetcher)
  render(<PageHeader />)
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toBe('local-demo · v0.1.0 · bbbbbbbb'))
  fireEvent.focus(window)
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2))
  expect(screen.getByLabelText('App 版本').textContent).toContain('local-demo')
})

it('renders companion lane switcher links preserving workspace and thread', async () => {
  const { container, unmount } = render(<CompanionLaneSwitcher workspace="华北研究" threadId="thr_123" />)
  expect(container.firstChild).toBeNull()
  unmount()

  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
    schema: 'capstone-thread-access/1',
    mode: 'open',
    execution_lane: 'stable',
    companion_lanes: [
      { lane: 'canary', label: '切换到灰度版', origin: 'http://192.168.72.66:5175' },
    ],
  }))))
  await readThreadAccess('', new AbortController().signal)

  render(<CompanionLaneSwitcher workspace="华北研究" threadId="thr_123" />)
  const link = screen.getByRole('link', { name: '切换到灰度版' }) as HTMLAnchorElement
  expect(link.href).toContain('http://192.168.72.66:5175/')
  const params = new URL(link.href).searchParams
  expect(params.get('workspace')).toBe('华北研究')
  expect(params.get('thread')).toBe('thr_123')
})
