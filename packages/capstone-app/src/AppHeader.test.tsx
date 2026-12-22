import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AppBrand, AppVersion, CompanionLaneSwitcher, FamilySystemLinks, PageHeader, RailBrandHead } from './AppHeader'
import { deploymentLabel, formatWorkspaceTitle, type AppEnvironment } from './appBuild'
import { readThreadAccess, resetThreadLaneInfo } from './threadAccess'

afterEach(() => { cleanup(); resetThreadLaneInfo(); vi.unstubAllGlobals(); vi.unstubAllEnvs() })

const revision = '7003682a6' + 'a'.repeat(31)
const receipt = (sha: string) => ({revision:sha, backend:sha, executor:sha})
const deployment = receipt(revision)
const build = {
  version: '1.1.0', revision, repositoryRevision: revision, dirty: false,
  sourceId:'29c03cefe8c7' + 'f'.repeat(52),
}

it.each<AppEnvironment | null>(['local-dev', 'local-demo', 'intranet-dev', 'dky3-dev', 'dky3-stable', 'dky3-canary', 'cloud-dev', 'cloud-demo', null])('displays just the environment and nine Git characters for %s', environment => {
  render(<AppVersion build={{...build, environment}} deployment={deployment} />)
  const badge = screen.getByLabelText('App 版本')
  expect(badge.textContent).toBe(`${environment ?? '环境未配置'} · 7003682a6`)
  expect(badge.title).toContain(revision)
  expect(badge.title).not.toContain('29c03cefe8c7')
})

it('compares full revisions before abbreviating and never substitutes a source fingerprint', () => {
  const identity = {...build, environment:'local-dev' as const}
  const {rerender} = render(<AppVersion build={identity} deployment={deployment} />)
  const badge = screen.getByLabelText('App 版本')
  const different = revision.slice(0, -1) + 'b'
  for (const field of ['executor', 'backend', 'revision']) {
    rerender(<AppVersion build={identity} deployment={{...deployment,[field]:different}} />)
    expect(badge.textContent).toBe('local-dev · 版本不一致')
    expect(badge.title).toContain(different)
  }
  rerender(<AppVersion build={identity} deployment={receipt(different)} />)
  expect(badge.textContent).toBe('local-dev · 版本不一致')
  rerender(<AppVersion build={{...identity, dirty:true}} deployment={deployment} />)
  expect(badge.textContent).toBe('local-dev · 源码有改动')
  rerender(<AppVersion build={{...identity, repositoryRevision:different, sourceBase:revision}} deployment={deployment} />)
  expect(badge.textContent).toBe('local-dev · 版本不一致')
  rerender(<AppVersion build={{...identity, sourceId:undefined, repositoryRevision:undefined}} deployment={deployment} />)
  expect(badge.textContent).toBe('local-dev · 7003682a6')
})

it('checks the rendered version for each combination of the four policy inputs', () => {
  const other = revision.slice(0, -1) + 'b'
  const { rerender } = render(<AppVersion build={{...build, environment:'dky3-dev'}} />)
  for (let mask = 0; mask < 16; mask++) {
    const [dirty, known, services, app] = [8, 4, 2, 1].map(bit => Boolean(mask & bit))
    const identity = {...build, environment:'dky3-dev' as const, dirty,
      repositoryRevision: known ? (app ? revision : other) : '', revision: known ? revision : ''}
    const service = {...deployment, executor: services ? revision : other}
    rerender(<AppVersion build={identity} deployment={service} />)
    const expected = dirty ? '源码有改动' : !known ? '版本待核对'
      : services && app ? '7003682a6' : '版本不一致'
    expect(screen.getByLabelText('App 版本').textContent).toBe('dky3-dev · ' + expected)
  }
})

it('identifies the static local trial environment', () => {
  vi.stubEnv('PROD', true)
  render(<AppVersion build={{ ...build, environment: 'local-dev' }} deployment={deployment} />)
  expect(screen.getByLabelText('App 版本').textContent).toBe('user-local · 7003682a6')
})

it('does not claim matching sources without a complete deployment receipt', () => {
  const identity = {...build, environment:'local-dev' as const}
  const {rerender} = render(<AppVersion build={identity} />)
  const badge = screen.getByLabelText('App 版本')
  for (const missing of [undefined, {revision:null,backend:null,executor:null}, {...deployment,executor:null}]) {
    rerender(<AppVersion build={identity} deployment={missing} />)
    expect(badge.textContent).toBe('local-dev · 版本待核对')
  }
})

it.each([{ ...deployment, revision: 'latest' }, null])('never uses an invalid receipt', async value => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(value)))
  vi.stubGlobal('fetch', fetcher)
  render(<PageHeader />)
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith('/api/v1/deployment-version',
    expect.objectContaining({cache:'no-store'})))
  expect(screen.getByLabelText('App 版本').textContent).toContain('版本待核对')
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
    return Promise.resolve(new Response(JSON.stringify(receipt(liveBuild.repositoryRevision))))
  })
  vi.stubGlobal('fetch', fetcher)
  render(<PageHeader />)
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · fffffffff'))
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify(liveBuild)))
    .mockResolvedValueOnce(new Response(JSON.stringify(deployment)))
  window.dispatchEvent(new Event('focus'))
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · 版本不一致'))
  fetcher.mockRejectedValue(new Error('offline'))
  window.dispatchEvent(new Event('focus'))
  await waitFor(() => expect(screen.getByLabelText('App 版本').textContent).toBe('local-dev · 版本待核对'))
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
