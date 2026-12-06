import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ChevronUp, KeyRound, LogOut, Shield, User as UserIcon, X } from 'lucide-react'
import { authChangePassword, authLogout } from './authClient'
import AdminUsersModal from './AdminUsersModal'
import type { AuthUser } from './threadAccess'
import { rotateStorageNamespace } from './threadSessionState'

export default function AccountMenu({
  apiOrigin,
  user,
  onLoggedOut,
  fetcher = fetch,
}: {
  apiOrigin: string
  user: AuthUser
  onLoggedOut: () => void
  fetcher?: typeof fetch
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [pwOpen, setPwOpen] = useState(false)
  const [adminOpen, setAdminOpen] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && rootRef.current && !rootRef.current.contains(event.target)) {
        setOpen(false)
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [])

  async function handleLogout() {
    if (busy) return
    setBusy(true)
    try {
      await authLogout(apiOrigin, fetcher)
      rotateStorageNamespace()
      setOpen(false)
      onLoggedOut()
    } finally {
      setBusy(false)
    }
  }

  async function submitPassword(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await authChangePassword(
        apiOrigin,
        { current_password: currentPassword, new_password: newPassword },
        fetcher,
      )
      setCurrentPassword('')
      setNewPassword('')
      setPwOpen(false)
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '修改密码失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div ref={rootRef} className="account-menu">
        <button
          type="button"
          className="account-menu-trigger"
          aria-expanded={open}
          aria-label={`当前账号：${user.display_name}`}
          onClick={() => setOpen((value) => !value)}
        >
          <span className="account-menu-identity">
            <UserIcon size={14} aria-hidden="true" />
            <strong>{user.display_name}</strong>
          </span>
          <span className="account-menu-role">{user.role === 'admin' ? '管理员' : '成员'}</span>
          <ChevronUp size={13} aria-hidden="true" />
        </button>

        {open && (
          <div className="account-menu-popover" role="menu" aria-label="账号操作">
            <div className="account-menu-meta">
              <strong>{user.display_name}</strong>
              <small>@{user.username} · {user.role === 'admin' ? '系统管理员' : '普通成员'}</small>
            </div>
            {user.auth_provider === 'local' && (
              <button
                type="button"
                role="menuitem"
                className="account-menu-action"
                onClick={() => {
                  setOpen(false)
                  setError('')
                  setPwOpen(true)
                }}
              >
                <KeyRound size={14} aria-hidden="true" />
                <span>修改密码</span>
              </button>
            )}
            {user.role === 'admin' && (
              <button
                type="button"
                role="menuitem"
                className="account-menu-action"
                onClick={() => {
                  setOpen(false)
                  setAdminOpen(true)
                }}
              >
                <Shield size={14} aria-hidden="true" />
                <span>用户管理</span>
              </button>
            )}
            <button
              type="button"
              role="menuitem"
              className="account-menu-action is-danger"
              disabled={busy}
              onClick={() => void handleLogout()}
            >
              <LogOut size={14} aria-hidden="true" />
              <span>退出登录</span>
            </button>
          </div>
        )}
      </div>

      {pwOpen && (
        <div
          className="auth-modal-backdrop"
          onPointerDown={(event) => {
            if (event.target === event.currentTarget) setPwOpen(false)
          }}
        >
          <div className="auth-modal-card" role="dialog" aria-modal="true" aria-label="修改登录密码">
            <header className="auth-modal-head">
              <h2>修改登录密码</h2>
              <button type="button" className="auth-modal-close" aria-label="关闭修改密码" onClick={() => setPwOpen(false)}>
                <X size={15} aria-hidden="true" />
              </button>
            </header>
            <form className="auth-password-form" onSubmit={(event) => void submitPassword(event)}>
              <label>
                当前密码
                <input
                  type="password"
                  required
                  value={currentPassword}
                  disabled={busy}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                />
              </label>
              <label>
                新密码（至少 8 位）
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  disabled={busy}
                  onChange={(event) => setNewPassword(event.target.value)}
                />
              </label>
              {error && <p className="auth-gate-error" role="alert">{error}</p>}
              <div className="auth-modal-actions">
                <button type="button" className="auth-btn" onClick={() => setPwOpen(false)}>取消</button>
                <button type="submit" className="auth-btn is-primary" disabled={busy || !currentPassword || newPassword.length < 8}>
                  保存密码
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {adminOpen && (
        <AdminUsersModal
          apiOrigin={apiOrigin}
          currentUserId={user.user_id}
          onClose={() => setAdminOpen(false)}
          fetcher={fetcher}
        />
      )}
    </>
  )
}
