import { useState, type FormEvent } from 'react'
import { KeyRound, LogIn, ShieldCheck } from 'lucide-react'
import { AuthApiError, authBootstrap, authLogin } from './authClient'
import type { AuthUser } from './threadAccess'
import { rotateStorageNamespace } from './threadSessionState'
import './authGate.css'

export default function AuthGate({
  apiOrigin,
  bootstrapRequired,
  authProviders = ['local'],
  onAuthenticated,
  fetcher = fetch,
}: {
  apiOrigin: string
  bootstrapRequired: boolean
  authProviders?: readonly string[]
  onAuthenticated: (user: AuthUser) => void
  fetcher?: typeof fetch
}) {
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [bootstrapSecret, setBootstrapSecret] = useState('')
  const [showSecretField, setShowSecretField] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setError('')
    const trimmedUser = username.trim()
    if (!trimmedUser || !password) {
      setError('请输入用户名和密码。')
      return
    }
    if (bootstrapRequired) {
      if (!displayName.trim()) {
        setError('请输入管理员显示名称。')
        return
      }
      if (password !== confirmPassword) {
        setError('两次输入的密码不一致。')
        return
      }
    }
    setBusy(true)
    try {
      const user = bootstrapRequired
        ? await authBootstrap(
            apiOrigin,
            {
              username: trimmedUser,
              display_name: displayName.trim(),
              password,
              ...(bootstrapSecret.trim() ? { bootstrap_secret: bootstrapSecret.trim() } : {}),
            },
            fetcher,
          )
        : await authLogin(apiOrigin, { username: trimmedUser, password }, fetcher)
      rotateStorageNamespace()
      onAuthenticated(user)
    } catch (cause) {
      if (cause instanceof AuthApiError && (cause.code === 'bootstrap_secret_required' || cause.code === 'bootstrap_secret_invalid')) {
        setShowSecretField(true)
      }
      setError(cause instanceof Error && cause.message ? cause.message : '登录失败，请重试。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-gate-shell">
      <section className="auth-gate-card" aria-label={bootstrapRequired ? '初始化管理员账号' : '登录 Capstone 工作台'}>
        <div className="auth-gate-brand">
          <span className="auth-gate-mark" aria-hidden="true">
            {bootstrapRequired ? <ShieldCheck size={18} /> : <KeyRound size={18} />}
          </span>
          <div>
            <span className="auth-gate-eyebrow">CAPSTONE / WORKSPACE AUTH</span>
            <h1>{bootstrapRequired ? '初始化管理员账号' : '登录工作台'}</h1>
          </div>
        </div>
        <p className="auth-gate-lead">
          {bootstrapRequired
            ? '首次启用账号登录模式，请创建系统管理员账号；系统将自动为您建立个人私有工作空间。'
            : '使用账号登录以访问个人私有空间与授权的团队共享空间。'}
        </p>

        <form className="auth-gate-form" onSubmit={(event) => void submit(event)}>
          <label className="auth-gate-field">
            用户名
            <input
              name="username"
              autoComplete="username"
              autoFocus
              required
              placeholder="例如：zhangsan"
              value={username}
              disabled={busy}
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>

          {bootstrapRequired && (
            <label className="auth-gate-field">
              显示名称
              <input
                name="display_name"
                autoComplete="name"
                required
                placeholder="例如：张三"
                value={displayName}
                disabled={busy}
                onChange={(event) => setDisplayName(event.target.value)}
              />
            </label>
          )}

          <label className="auth-gate-field">
            密码
            <input
              name="password"
              type="password"
              autoComplete={bootstrapRequired ? 'new-password' : 'current-password'}
              required
              minLength={8}
              placeholder={bootstrapRequired ? '至少 8 位字符' : '请输入密码'}
              value={password}
              disabled={busy}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>

          {bootstrapRequired && (
            <>
              <label className="auth-gate-field">
                确认密码
                <input
                  name="confirm_password"
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={8}
                  placeholder="再次输入密码"
                  value={confirmPassword}
                  disabled={busy}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                />
              </label>
              {!showSecretField ? (
                <button
                  type="button"
                  className="auth-gate-secret-toggle"
                  onClick={() => setShowSecretField(true)}
                >
                  提供初始化口令（如非本机部署）
                </button>
              ) : (
                <label className="auth-gate-field">
                  初始化口令（可选）
                  <input
                    name="bootstrap_secret"
                    type="password"
                    autoComplete="off"
                    placeholder="CAPSTONE_AUTH_BOOTSTRAP_SECRET"
                    value={bootstrapSecret}
                    disabled={busy}
                    onChange={(event) => setBootstrapSecret(event.target.value)}
                  />
                </label>
              )}
            </>
          )}

          {error && <p className="auth-gate-error" role="alert">{error}</p>}

          <button type="submit" className="auth-gate-submit" disabled={busy}>
            <LogIn size={15} aria-hidden="true" />
            <span>{busy ? '正在提交…' : (bootstrapRequired ? '创建管理员并进入' : '登录')}</span>
          </button>
        </form>

        {authProviders.includes('proxy_header') && (
          <p className="auth-gate-sso-note">
            <ShieldCheck size={13} aria-hidden="true" />
            <span>已启用内网统一认证代理适配；直接经内网 SSO 网关访问时将自动登录。</span>
          </p>
        )}
      </section>
    </main>
  )
}
