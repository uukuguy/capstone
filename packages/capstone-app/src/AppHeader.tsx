import versionPolicy from './versionPolicy.generated.json'
import type { ReactNode } from 'react'
import { useEffect, useId, useState, useSyncExternalStore } from 'react'
import { deploymentLabel, isAppBuildIdentity, type AppBuildIdentity } from './appBuild'
import { buildCompanionLaneUrl, getThreadLaneInfo, subscribeThreadLaneInfo } from './threadAccess'

export function KeystoneMark({ size = 26, className = '' }: { size?: number; className?: string }) {
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const bgId = `capstone-mark-bg-${uid}`
  const rimId = `capstone-mark-rim-${uid}`
  return (
    <svg
      className={['sg-keystone-mark', className].filter(Boolean).join(' ')}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={bgId} x1="4" y1="4" x2="60" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#165965" />
          <stop offset="52%" stopColor="#16686B" />
          <stop offset="100%" stopColor="#1B7D6E" />
        </linearGradient>
        <linearGradient id={rimId} x1="8" y1="6" x2="56" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#8BE5D4" stopOpacity="0.62" />
          <stop offset="100%" stopColor="#8BE5D4" stopOpacity="0.22" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="62" height="62" rx="14" fill={`url(#${bgId})`} />
      <rect x="1.25" y="1.25" width="61.5" height="61.5" rx="13.5" stroke={`url(#${rimId})`} strokeWidth="1.6" />
      <g transform="rotate(-16 32 32)" stroke="#FFFEF9" strokeWidth="2.6" strokeLinejoin="round">
        <rect x="17" y="17" width="12" height="12" rx="2.4" fill="#7CEAD6" stroke="#7CEAD6" />
        <rect x="35" y="17" width="12" height="12" rx="2.4" fill="none" />
        <rect x="17" y="35" width="12" height="12" rx="2.4" fill="none" />
        <rect x="35" y="35" width="12" height="12" rx="2.4" fill="none" strokeOpacity="0.58" />
      </g>
    </svg>
  )
}

export function AppBrand() {
  return <><KeystoneMark className="mark" /><span className="brand-name">CAPSTONE</span></>
}

export function RailBrandHead({ controls, status }: { controls?: ReactNode; status?: ReactNode }) {
  return (
    <div className="workspace-brand rail-head">
      <div className="rail-bar">
        <span className="rail-eyebrow">SGAI</span>
        {controls && <div className="rail-bar-actions">{controls}</div>}
      </div>
      <div className="brand-row">
        <KeystoneMark size={28} className="mark" />
        <span className="brand-name">智能体工作台</span>
        {status}
      </div>
      <span className="brand-sub">CAPSTONE · AGENT WORKBENCH</span>
    </div>
  )
}

type DeploymentVersion = { revision: string | null; backend: string | null; executor: string | null }

function isDeploymentVersion(value: unknown): value is DeploymentVersion {
  if (!value || typeof value !== 'object') return false
  const fields = value as Record<string, unknown>
  return ['revision', 'backend', 'executor'].every(key =>
    fields[key] === null || (typeof fields[key] === 'string' && /^[a-f0-9]{40}$/.test(fields[key])))
}

const versionStates: Readonly<Record<string, string>> = versionPolicy

function versionLabel(build: AppBuildIdentity, deployment?: DeploymentVersion) {
  const revision = deployment?.revision
  const app = build.repositoryRevision || build.revision
  const known = Boolean(revision && deployment?.backend && deployment.executor && app)
  const servicesMatch = revision === deployment?.backend && revision === deployment?.executor
  const appMatches = revision === app
  const state = versionStates[[build.dirty, known, servicesMatch, appMatches].join('|')]
  if (state === 'verified' && revision) return revision.slice(0, 9)
  if (state === 'mixed') return '版本不一致'
  if (state === 'changed') return '源码有改动'
  return '版本待核对'
}

export function AppVersion({ build, deployment }: { build: AppBuildIdentity; deployment?: DeploymentVersion }) {
  const environment = deploymentLabel(build, import.meta.env.PROD) ?? '环境未配置'
  const details = [
    `部署提交 ${deployment?.revision ?? '未知'}`,
    `前端 ${build.repositoryRevision || build.revision || '未知'}${build.dirty ? '（含未提交修改）' : ''}`,
    `API / Worker ${deployment?.backend ?? '未知'}`,
    `执行器 ${deployment?.executor ?? '未知'}`,
  ]
  return <span className="app-version" aria-label="App 版本" title={details.join('\n')}>
    {environment} · {versionLabel(build, deployment)}
  </span>
}

export function WorkspaceBuildStatus() {
  const [build, setBuild] = useState<AppBuildIdentity>(__CAPSTONE_BUILD__)
  const [deployment, setDeployment] = useState<DeploymentVersion>()
  useEffect(() => {
    let controller: AbortController | undefined
    const refresh = () => {
      controller?.abort()
      setDeployment(undefined)
      controller = new AbortController()
      const {signal} = controller
      const options = {signal, cache:'no-store' as const}
      const read = (path: string) => fetch(path, options)
        .then(response => response.ok ? response.json() : null).catch(() => null)
      const local = import.meta.env.DEV && import.meta.env.MODE !== 'test'
      void Promise.all([
        local ? read('/__capstone-build') : __CAPSTONE_BUILD__,
        read(`${import.meta.env.VITE_API_ORIGIN || ''}/api/v1/deployment-version`),
      ]).then(([app, receipt]) => {
        if (signal.aborted) return
        if (local && isAppBuildIdentity(app)) setBuild(app)
        setDeployment((!local || isAppBuildIdentity(app)) && isDeploymentVersion(receipt) ? receipt : undefined)
      })
    }
    refresh()
    window.addEventListener('focus', refresh)
    return () => {
      controller?.abort()
      window.removeEventListener('focus', refresh)
    }
  }, [])
  return <AppVersion build={build} deployment={deployment} />
}

export function CompanionLaneSwitcher({ workspace, threadId }: { workspace: string; threadId?: string }) {
  const laneInfo = useSyncExternalStore(subscribeThreadLaneInfo, getThreadLaneInfo)
  if (laneInfo.companionLanes.length === 0) return null
  return <nav className="companion-lane-links" aria-label="切换版本通道">
    {laneInfo.companionLanes.map(companion => (
      <a key={companion.lane} className="companion-lane-link"
        href={buildCompanionLaneUrl(companion.origin, workspace, threadId)}
        title={`在${companion.label}中打开当前工作空间`}>
        {companion.label}
      </a>
    ))}
  </nav>
}

export interface FamilySystemLink {
  label: string
  href: string
  title?: string
}

export function parseFamilySystemLinks(raw?: string): FamilySystemLink[] {
  if (!raw || !raw.trim()) return []
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    const valid: FamilySystemLink[] = []
    for (const item of parsed) {
      if (!item || typeof item !== 'object') continue
      const row = item as Record<string, unknown>
      if (typeof row.label !== 'string' || !row.label.trim() || typeof row.href !== 'string') continue
      try {
        const url = new URL(row.href)
        if (url.protocol !== 'http:' && url.protocol !== 'https:') continue
      } catch {
        continue
      }
      valid.push({
        label: row.label.trim().slice(0, 32),
        href: row.href,
        ...(typeof row.title === 'string' && row.title.trim() ? { title: row.title.trim().slice(0, 120) } : {}),
      })
    }
    return valid
  } catch {
    return []
  }
}

export function FamilySystemLinks({ raw = import.meta.env.VITE_SGAI_FAMILY_LINKS_JSON }: { raw?: string }) {
  const links = parseFamilySystemLinks(raw)
  if (!links.length) return null
  return <nav className="companion-lane-links family-system-links" aria-label="SGAI 兄弟系统">
    {links.map(item => (
      <a key={`${item.label}:${item.href}`} className="companion-lane-link" href={item.href}
        target="_blank" rel="noopener noreferrer" title={item.title || `打开 ${item.label}`}>
        {item.label}
      </a>
    ))}
  </nav>
}

export function PageHeader({ className = '', showThreadEntry = true, actions, subtitle = '电网分析工作台' }: { className?: string; showThreadEntry?: boolean; actions?: ReactNode; subtitle?: string }) {
  const projectLink = <a className="project-link" href="https://github.com/uukuguy/capstone"
      target="_blank" rel="noopener noreferrer" aria-label="在 GitHub 查看 CAPSTONE 项目源代码" title="在 GitHub 查看 CAPSTONE 项目源代码">
      <svg className="project-link-icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
        <path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656" />
      </svg>
    </a>
  return <header className={`topbar ${className}`.trim()}>
    <div className="brand"><AppBrand />
      <WorkspaceBuildStatus /><span className="brand-divider" />
      <span className="brand-subtitle">{subtitle}</span></div>
    {actions ? <div className="topbar-right">{actions}{projectLink}</div> : <>
      {showThreadEntry && <a className="thread-entry-link" href="/?thread=new">打开 Thread</a>}
      {projectLink}
    </>}
  </header>
}
