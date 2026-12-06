import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Plus, UserCheck, UserX, X } from 'lucide-react'
import { createAdminUser, listAdminUsers, updateAdminUser, type AdminUserRecord } from './authClient'

export default function AdminUsersModal({
  apiOrigin,
  currentUserId,
  onClose,
  fetcher = fetch,
}: {
  apiOrigin: string
  currentUserId: string
  onClose: () => void
  fetcher?: typeof fetch
}) {
  const [users, setUsers] = useState<AdminUserRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<'member' | 'admin'>('member')

  const [resetUserId, setResetUserId] = useState<string | null>(null)
  const [resetPassword, setResetPassword] = useState('')

  const cardRef = useRef<HTMLDivElement>(null)

  const reload = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      setUsers(await listAdminUsers(apiOrigin, fetcher))
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '加载用户列表失败。')
    } finally {
      setLoading(false)
    }
  }, [apiOrigin, fetcher])

  useEffect(() => {
    void reload()
  }, [reload])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        onClose()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [onClose])

  async function handleCreate(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await createAdminUser(
        apiOrigin,
        { username: username.trim(), display_name: displayName.trim(), password, role },
        fetcher,
      )
      setUsername('')
      setDisplayName('')
      setPassword('')
      setRole('member')
      await reload()
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '创建用户失败。')
    } finally {
      setBusy(false)
    }
  }

  async function toggleDisabled(user: AdminUserRecord) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await updateAdminUser(apiOrigin, user.user_id, { disabled: !user.disabled }, fetcher)
      await reload()
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '更新状态失败。')
    } finally {
      setBusy(false)
    }
  }

  async function submitResetPassword(event: FormEvent, userId: string) {
    event.preventDefault()
    if (busy || !resetPassword) return
    setBusy(true)
    setError('')
    try {
      await updateAdminUser(apiOrigin, userId, { password: resetPassword }, fetcher)
      setResetUserId(null)
      setResetPassword('')
      await reload()
    } catch (cause) {
      setError(cause instanceof Error && cause.message ? cause.message : '重置密码失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="auth-modal-backdrop"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        ref={cardRef}
        className="auth-modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="用户与账号管理"
      >
        <header className="auth-modal-head">
          <h2>用户与账号管理</h2>
          <button type="button" className="auth-modal-close" aria-label="关闭用户管理" onClick={onClose}>
            <X size={15} aria-hidden="true" />
          </button>
        </header>

        <form className="auth-admin-create" onSubmit={(event) => void handleCreate(event)}>
          <label>
            用户名
            <input
              required
              placeholder="例如：lisi"
              value={username}
              disabled={busy}
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>
          <label>
            显示名称
            <input
              required
              placeholder="例如：李四"
              value={displayName}
              disabled={busy}
              onChange={(event) => setDisplayName(event.target.value)}
            />
          </label>
          <label>
            初始密码
            <input
              required
              minLength={8}
              type="password"
              placeholder="至少 8 位"
              value={password}
              disabled={busy}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <label>
            账号角色
            <select value={role} disabled={busy} onChange={(event) => setRole(event.target.value as 'admin' | 'member')}>
              <option value="member">普通成员 (member)</option>
              <option value="admin">管理员 (admin)</option>
            </select>
          </label>
          <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
            <button type="submit" className="auth-btn is-primary" disabled={busy || !username.trim() || !displayName.trim() || password.length < 8}>
              <Plus size={14} aria-hidden="true" />
              <span>新增用户</span>
            </button>
          </div>
        </form>

        {error && <p className="auth-gate-error" role="alert">{error}</p>}

        {loading ? (
          <p role="status" style={{ margin: 0, fontSize: 12.5 }}>正在加载用户列表…</p>
        ) : (
          <div className="auth-admin-list">
            {users.map((user) => (
              <div key={user.user_id} style={{ display: 'grid', gap: 6 }}>
                <div className="auth-admin-row">
                  <div className="auth-admin-row-info">
                    <strong>
                      {user.display_name} ({user.username})
                      {user.user_id === currentUserId ? ' · 当前' : ''}
                    </strong>
                    <small>
                      {user.role === 'admin' ? '管理员' : '普通成员'} · {user.disabled ? '已停用' : '正常'}
                    </small>
                  </div>
                  <div className="auth-admin-row-actions">
                    <button
                      type="button"
                      className="auth-btn"
                      disabled={busy}
                      onClick={() => {
                        setResetUserId(resetUserId === user.user_id ? null : user.user_id)
                        setResetPassword('')
                      }}
                    >
                      重置密码
                    </button>
                    <button
                      type="button"
                      className="auth-btn"
                      disabled={busy || user.user_id === currentUserId}
                      onClick={() => void toggleDisabled(user)}
                    >
                      {user.disabled ? <UserCheck size={13} aria-hidden="true" /> : <UserX size={13} aria-hidden="true" />}
                      <span>{user.disabled ? '启用' : '停用'}</span>
                    </button>
                  </div>
                </div>
                {resetUserId === user.user_id && (
                  <form
                    style={{ display: 'flex', gap: 6, paddingLeft: 8 }}
                    onSubmit={(event) => void submitResetPassword(event, user.user_id)}
                  >
                    <input
                      type="password"
                      minLength={8}
                      required
                      placeholder="输入新密码（至少 8 位）"
                      value={resetPassword}
                      disabled={busy}
                      onChange={(event) => setResetPassword(event.target.value)}
                      style={{ flex: 1, padding: '5px 8px', border: '1px solid #cdd6ca', borderRadius: 6 }}
                    />
                    <button type="submit" className="auth-btn is-primary" disabled={busy || resetPassword.length < 8}>
                      确认重置
                    </button>
                  </form>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
