export type AppEnvironment = 'local-dev' | 'local-demo' | 'intranet-dev' | 'dky3-dev' | 'dky3-stable' | 'dky3-canary' | 'cloud-dev' | 'cloud-demo'
export interface AppBuildIdentity {
  version: string
  revision: string
  repositoryRevision?: string
  sourceId?: string
  sourceBase?: string
  dirty: boolean
  environment: AppEnvironment | null
}

export function deploymentLabel(build: Pick<AppBuildIdentity, 'environment'>, isProd = false): string | null {
  if (!build.environment) return null
  return build.environment === 'local-dev' && isProd ? 'user-local' : build.environment
}

export function formatWorkspaceTitle(
  build: Pick<AppBuildIdentity, 'environment'>,
  { prefix, isProd = false }: { prefix?: string; isProd?: boolean } = {},
): string {
  const base = prefix ? `${prefix} · 智能体工作台` : '智能体工作台'
  const label = deploymentLabel(build, isProd)
  return label ? `${base} · ${label}` : base
}

export function isAppBuildIdentity(value: unknown): value is AppBuildIdentity {
  if (!value || typeof value !== 'object') return false
  const build = value as Record<string, unknown>
  return typeof build.version === 'string' && typeof build.revision === 'string' &&
    (build.revision === '' || /^[a-f0-9]{40}$/.test(build.revision)) && typeof build.dirty === 'boolean' &&
    (build.sourceId === undefined || (typeof build.sourceId === 'string' && /^[a-f0-9]{64}$/.test(build.sourceId))) &&
    (build.sourceBase === undefined || (typeof build.sourceBase === 'string' && /^[a-f0-9]{40}$/.test(build.sourceBase))) &&
    (build.repositoryRevision === undefined || (typeof build.repositoryRevision === 'string' && /^[a-f0-9]{40}$/.test(build.repositoryRevision))) &&
    (build.environment === null || ['local-dev', 'local-demo', 'intranet-dev', 'dky3-dev', 'dky3-stable', 'dky3-canary', 'cloud-dev', 'cloud-demo'].includes(build.environment as string))
}
