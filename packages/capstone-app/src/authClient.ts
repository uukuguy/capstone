import { parseAuthUser, setAuthSession, type AuthUser } from './threadAccess'

export type AdminUserRecord = {
  user_id: string
  username: string
  display_name: string
  role: 'admin' | 'member'
  auth_provider: string
  disabled: boolean
  default_workspace: string | null
  created_at: string
  updated_at: string
}

export class AuthApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message)
    this.name = 'AuthApiError'
  }
}

async function authFetch<T>(
  apiOrigin: string,
  path: string,
  init: RequestInit = {},
  fetcher: typeof fetch = fetch,
): Promise<T> {
  const base = apiOrigin.trim().replace(/\/$/, '')
  const response = await fetcher.call(globalThis, `${base}${path}`, {
    ...init,
    credentials: 'include',
    cache: 'no-store',
    headers: {
      'X-Capstone-CSRF': '1',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })
  const text = await response.text()
  let parsed: unknown = undefined
  try {
    parsed = text ? (JSON.parse(text) as unknown) : undefined
  } catch {
    parsed = undefined
  }
  if (!response.ok) {
    const detail = parsed && typeof parsed === 'object' && 'detail' in parsed ? parsed.detail : parsed
    const code = detail && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string'
      ? detail.code
      : 'auth_request_failed'
    const message = detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string'
      ? detail.message
      : `认证请求失败（${response.status}）。`
    throw new AuthApiError(response.status, code, message)
  }
  return parsed as T
}

function applyAuthResponse(data: Record<string, unknown>): AuthUser {
  const user = parseAuthUser(data.user)
  if (!user) throw new Error('登录返回用户信息无效。')
  const providers = Array.isArray(data.auth_providers)
    ? data.auth_providers.filter((item): item is string => typeof item === 'string')
    : ['local']
  setAuthSession({
    mode: 'account',
    authenticated: true,
    bootstrapRequired: false,
    authProviders: providers,
    user,
  })
  return user
}

export async function authBootstrap(
  apiOrigin: string,
  input: { username: string; display_name: string; password: string; bootstrap_secret?: string },
  fetcher: typeof fetch = fetch,
): Promise<AuthUser> {
  const data = await authFetch<Record<string, unknown>>(
    apiOrigin,
    '/api/v1/auth/bootstrap',
    { method: 'POST', body: JSON.stringify(input) },
    fetcher,
  )
  return applyAuthResponse(data)
}

export async function authLogin(
  apiOrigin: string,
  input: { username: string; password: string },
  fetcher: typeof fetch = fetch,
): Promise<AuthUser> {
  const data = await authFetch<Record<string, unknown>>(
    apiOrigin,
    '/api/v1/auth/login',
    { method: 'POST', body: JSON.stringify(input) },
    fetcher,
  )
  return applyAuthResponse(data)
}

export async function authLogout(apiOrigin: string, fetcher: typeof fetch = fetch): Promise<void> {
  await authFetch<Record<string, unknown>>(
    apiOrigin,
    '/api/v1/auth/logout',
    { method: 'POST', body: '{}' },
    fetcher,
  )
  setAuthSession({
    mode: 'account',
    authenticated: false,
    bootstrapRequired: false,
    authProviders: ['local'],
    user: null,
  })
}

export async function authChangePassword(
  apiOrigin: string,
  input: { current_password: string; new_password: string },
  fetcher: typeof fetch = fetch,
): Promise<void> {
  await authFetch<Record<string, unknown>>(
    apiOrigin,
    '/api/v1/auth/password',
    { method: 'POST', body: JSON.stringify(input) },
    fetcher,
  )
}

export async function authUpdatePreferences(
  apiOrigin: string,
  patch: { display_name?: string; default_workspace?: string | null },
  fetcher: typeof fetch = fetch,
): Promise<AuthUser> {
  const data = await authFetch<Record<string, unknown>>(
    apiOrigin,
    '/api/v1/auth/preferences',
    { method: 'PATCH', body: JSON.stringify(patch) },
    fetcher,
  )
  return applyAuthResponse(data)
}

export async function listAdminUsers(apiOrigin: string, fetcher: typeof fetch = fetch): Promise<AdminUserRecord[]> {
  const data = await authFetch<{ schema?: string; users?: AdminUserRecord[] }>(
    apiOrigin,
    '/api/v1/admin/users',
    { method: 'GET' },
    fetcher,
  )
  if (!data || data.schema !== 'capstone-admin-users/1' || !Array.isArray(data.users)) {
    throw new Error('用户列表无效。')
  }
  return data.users
}

export async function createAdminUser(
  apiOrigin: string,
  input: { username: string; display_name: string; password: string; role: 'admin' | 'member' },
  fetcher: typeof fetch = fetch,
): Promise<AdminUserRecord> {
  const data = await authFetch<{ schema?: string; user?: AdminUserRecord }>(
    apiOrigin,
    '/api/v1/admin/users',
    { method: 'POST', body: JSON.stringify(input) },
    fetcher,
  )
  if (!data || data.schema !== 'capstone-admin-user/1' || !data.user) {
    throw new Error('创建用户返回无效。')
  }
  return data.user
}

export async function updateAdminUser(
  apiOrigin: string,
  userId: string,
  patch: { display_name?: string; role?: 'admin' | 'member'; disabled?: boolean; password?: string },
  fetcher: typeof fetch = fetch,
): Promise<AdminUserRecord> {
  const data = await authFetch<{ schema?: string; user?: AdminUserRecord }>(
    apiOrigin,
    `/api/v1/admin/users/${encodeURIComponent(userId)}`,
    { method: 'PATCH', body: JSON.stringify(patch) },
    fetcher,
  )
  if (!data || data.schema !== 'capstone-admin-user/1' || !data.user) {
    throw new Error('更新用户返回无效。')
  }
  return data.user
}
