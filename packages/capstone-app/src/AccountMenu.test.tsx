import { afterEach, describe, expect, it, vi } from 'vitest'
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AccountMenu from './AccountMenu'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const adminUser = {
  user_id: 'usr_admin',
  username: 'alice',
  display_name: 'Alice',
  role: 'admin' as const,
  auth_provider: 'local',
  personal_workspace: 'personal-alice',
  default_workspace: 'personal-alice',
}

const memberUser = {
  ...adminUser,
  user_id: 'usr_bob',
  username: 'bob',
  display_name: 'Bob',
  role: 'member' as const,
}

describe('AccountMenu', () => {
  it('opens menu, supports password change, admin modal for admin, and logout', async () => {
    const fetcher = vi.fn<typeof fetch>(async (url) => {
      const href = String(url)
      if (href.endsWith('/api/v1/auth/password')) {
        return new Response(JSON.stringify({ schema: 'capstone-auth-password/1', ok: true }), { status: 200 })
      }
      if (href.endsWith('/api/v1/admin/users')) {
        return new Response(JSON.stringify({ schema: 'capstone-admin-users/1', users: [adminUser, memberUser] }), { status: 200 })
      }
      if (href.endsWith('/api/v1/auth/logout')) {
        return new Response(JSON.stringify({ schema: 'capstone-auth-logout/1', ok: true }), { status: 200 })
      }
      return new Response('{}', { status: 200 })
    })
    const onLoggedOut = vi.fn()

    render(<AccountMenu apiOrigin="" user={adminUser} onLoggedOut={onLoggedOut} fetcher={fetcher} />)

    fireEvent.click(screen.getByRole('button', { name: '当前账号：Alice' }))
    expect(screen.getByRole('menuitem', { name: '用户管理' })).toBeInTheDocument()

    // Change password
    fireEvent.click(screen.getByRole('menuitem', { name: '修改密码' }))
    fireEvent.change(screen.getByLabelText('当前密码'), { target: { value: 'OldPass123!' } })
    fireEvent.change(screen.getByLabelText('新密码（至少 8 位）'), { target: { value: 'NewPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: '保存密码' }))
    await waitFor(() => expect(fetcher).toHaveBeenCalledWith(
      '/api/v1/auth/password',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    ))

    // Admin users modal
    fireEvent.click(screen.getByRole('button', { name: '当前账号：Alice' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '用户管理' }))
    expect(await screen.findByRole('dialog', { name: '用户与账号管理' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '关闭用户管理' }))

    // Logout
    fireEvent.click(screen.getByRole('button', { name: '当前账号：Alice' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '退出登录' }))
    await waitFor(() => expect(onLoggedOut).toHaveBeenCalledTimes(1))
  })

  it('hides admin entry for member accounts', () => {
    render(<AccountMenu apiOrigin="" user={memberUser} onLoggedOut={vi.fn()} fetcher={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: '当前账号：Bob' }))
    expect(screen.queryByRole('menuitem', { name: '用户管理' })).toBeNull()
    expect(screen.getByRole('menuitem', { name: '退出登录' })).toBeInTheDocument()
  })
})
