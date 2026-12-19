import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AppBrand, AppVersion, CompanionLaneSwitcher, FamilySystemLinks, PageHeader, RailBrandHead } from './AppHeader'
import { deploymentLabel, formatWorkspaceTitle, type AppEnvironment } from './appBuild'
import { readThreadAccess, resetThreadLaneInfo } from './threadAccess'

afterEach(() => { cleanup(); resetThreadLaneInfo(); vi.unstubAllGlobals(); vi.unstubAllEnvs() })

const deployment = { revision: 'a'.repeat(40), backend: 'b'.repeat(40), executor: 'c'.repeat(40) }
const build = { version: '1.1.0', revision: 'd'.repeat(40), repositoryRevision: 'e'.repeat(40), dirty: true }

it.each<AppEnvironment | null>(['local-dev', 'local-demo', 'intranet-dev', 'dky3-dev', 'dky3-stable', 'dky3-canary', 'cloud-dev', 'cloud-demo', null])('shows the deployed commit for %s', environment => {
  render(<AppVersion build={{ ...build, environment }} deployment={deployment} />)
  const badge = screen.getByLabelText('App 版本')
  expect(badge.textContent).toBe(`${environment ?? '环境未配置'} · v1.1.0 · aaaaaaaa`)
  for (const revision of [build.repositoryRevision, ...Object.values(deployment)]) expect(badge.title).toContain(revision)
  expect(badge.title).toContain('含未提交修改')
})

it('shows the 12-char source fingerprint directly without noisy mismatch labels', () => {
  const sourceId = 'f'.repeat(64)
  const identity = { ...build, sourceId, dirty: false, environment: 'local-dev' as const }
  const receipt = (sha: string) => ({ revision: sha, backend: sha, executor: sha })
  const {rerender} = render(<AppVersion build={identity} deployment={receipt(build.repositoryRevision)} />)
  const badge = screen.getByLabelText('App 版本')
  expect(badge.textContent).toBe('local-dev · v1.1.0 · ffffffffffff')
  expect(badge.title).toContain(sourceId)
  rerender(<AppVersion build={{...identity, environment: 'dky3-dev', repositoryRevision: undefined}} deployment={receipt(build.revision)} />)
  expect(badge.textContent).toBe('dky3-dev · v1.1.0 · ffffffffffff')
  rerender(<AppVersion build={identity} deployment={deployment} />)
  expect(badge.textContent).toBe('local-dev · v1.1.0 · ffffffffffff')
  rerender(<AppVersion build={{...identity, dirty: true}} deployment={receipt(build.repositoryRevision)} />)
  expect(badge.textContent).toBe('local-dev · v1.1.0 · ffffffffffff')
})

it('identifies the static local trial environment', () => {
  vi.stubEnv('PROD', true)
  render(<AppVersion build={{ ...build, environment: 'local-dev' }} deployment={deployment} />)
  expect(screen.getByLabelText('App 版本').textContent).toContain('user-local')
})

it('shows local-dev dirty workspace fallback when deployment receipt is unregistered', () => {
  const nullDeployment = { revision: null, backend: null, executor: null }
  render(<AppVersion build={{ ...build, environment: 'local-dev' }} deployment={nullDeployment} />)
  const localBadge = screen.getByLabelText('App 版本')
  expect(localBadge.textContent).toBe('local-dev · v1.1.0 · eeeeeeee *')
  expect(localBadge.title).toContain('未登记（本地开发工作区）')
  cleanup()

  render(<AppVersion build={{ ...build, environment: 'dky3-stable' }} deployment={nullDeployment} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('dky3-stable · v1.1.0 · 部署版本未登记')
  cleanup()

  vi.stubEnv('PROD', true)
  render(<AppVersion build={{ ...build, environment: 'local-dev' }} deployment={nullDeployment} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('user-local · v1.1.0 · 部署版本未登记')
})

it.each([deployment, { ...deployment, revision: 'latest' }, null])('loads only valid deployment receipts', async value => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(value)))
  vi.stubGlobal('fetch', fetcher)
  render(<PageHeader />)
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith('/api/v1/deployment-version', expect.anything()))
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toContain(
    value === deployment ? 'aaaaaaaa' : '部署版本未登记'))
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

it('refreshes live local-dev build identity in development mode', async () => {
  vi.stubEnv('DEV', true)
  vi.stubEnv('MODE', 'development')
  const liveBuild = {
    version: '1.1.0',
    revision: 'f'.repeat(40),
    repositoryRevision: 'f'.repeat(40),
    dirty: false,
    environment: 'local-dev' as const,
  }
  const fetcher = vi.fn().mockImplementation((input: string) => {
    if (input === '/__capstone-build') return Promise.resolve(new Response(JSON.stringify(liveBuild)))
    return Promise.resolve(new Response(JSON.stringify({ revision: null, backend: null, executor: null })))
  })
  vi.stubGlobal('fetch', fetcher)
  render(<PageHeader />)
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · v1.1.0 · ffffffff'))
})

it('renders KeystoneMark SVG inside AppBrand and PageHeader with aria-hidden="true"', () => {
  const { container } = render(<AppBrand />)
  const svg = container.querySelector('svg.sg-keystone-mark')
  expect(svg).toBeTruthy()
  expect(svg?.getAttribute('aria-hidden')).toBe('true')
  const stops = Array.from(svg?.querySelectorAll('stop') ?? []).map(node => node.getAttribute('stop-color'))
  expect(stops).toContain('#165965')
  expect(stops).toContain('#1B7D6E')
  expect(svg?.querySelector('g rect[fill="#7CEAD6"]')).toBeTruthy()
  cleanup()

  const page = render(<PageHeader />)
  expect(page.container.querySelector('svg.sg-keystone-mark.mark')).toBeTruthy()
})

it('renders unified SGAI three-tier RailBrandHead with Chinese title and English subtitle', () => {
  const { container } = render(
    <RailBrandHead controls={<button type="button">ctrl</button>} status={<span data-testid="lamp" />} />,
  )
  expect(container.querySelector('.rail-eyebrow')?.textContent).toBe('SGAI')
  expect(container.querySelector('.brand-row .brand-name')?.textContent).toBe('智能体工作台')
  expect(container.querySelector('.brand-sub')?.textContent).toBe('CAPSTONE · AGENT WORKBENCH')
  const mark = container.querySelector('.brand-row svg.sg-keystone-mark')
  expect(mark?.getAttribute('width')).toBe('28')
  expect(mark?.getAttribute('height')).toBe('28')
  expect(container.querySelector('.rail-bar-actions button')?.textContent).toBe('ctrl')
  expect(screen.getByTestId('lamp')).toBeTruthy()
})

it('renders only safe HTTP/HTTPS links in FamilySystemLinks', () => {
  const { container } = render(<FamilySystemLinks raw="" />)
  expect(container.firstChild).toBeNull()

  const payload = JSON.stringify([
    { label: 'AKG 知识图谱', href: 'https://akg.example.com', title: '打开 AKG' },
    { label: '非法脚本', href: 'javascript:alert(1)' },
    { label: 'Data Gateway', href: 'http://127.0.0.1:8080/gateway' },
  ])
  render(<FamilySystemLinks raw={payload} />)
  const nav = screen.getByRole('navigation', { name: 'SGAI 兄弟系统' })
  expect(nav).toBeTruthy()
  expect(screen.getByRole('link', { name: 'AKG 知识图谱' }).getAttribute('href')).toBe('https://akg.example.com')
  expect(screen.getByRole('link', { name: 'Data Gateway' }).getAttribute('href')).toBe('http://127.0.0.1:8080/gateway')
  expect(screen.queryByRole('link', { name: '非法脚本' })).toBeNull()
})

it('formats browser tab titles with deployment labels and legacy prefixes', () => {
  expect(deploymentLabel({ environment: 'local-dev' }, false)).toBe('local-dev')
  expect(deploymentLabel({ environment: 'local-dev' }, true)).toBe('user-local')
  expect(deploymentLabel({ environment: null }, false)).toBeNull()

  expect(formatWorkspaceTitle({ environment: 'local-dev' }, { isProd: false })).toBe('智能体工作台 · local-dev')
  expect(formatWorkspaceTitle({ environment: 'local-dev' }, { isProd: true })).toBe('智能体工作台 · user-local')
  for (const env of ['dky3-dev', 'dky3-canary', 'dky3-stable', 'cloud-dev', 'cloud-demo'] as const) {
    expect(formatWorkspaceTitle({ environment: env })).toBe(`智能体工作台 · ${env}`)
  }
  expect(formatWorkspaceTitle({ environment: null })).toBe('智能体工作台')
  expect(formatWorkspaceTitle({ environment: 'dky3-stable' }, { prefix: '电网分析' })).toBe('电网分析 · 智能体工作台 · dky3-stable')
  expect(formatWorkspaceTitle({ environment: null }, { prefix: '企业任务' })).toBe('企业任务 · 智能体工作台')
})
