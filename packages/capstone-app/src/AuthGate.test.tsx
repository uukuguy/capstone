import { afterEach, describe, expect, it, vi } from 'vitest'
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AuthGate from './AuthGate'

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

describe('AuthGate', () => {
  it('validates bootstrap password mismatch and submits admin bootstrap', async () => {
    const fetcher = vi.fn<typeof fetch>(async () =>
      new Response(JSON.stringify({ schema: 'capstone-auth-session/1', authenticated: true, user: adminUser }), { status: 201 }),
    )
    const onAuthenticated = vi.fn()

    render(<AuthGate apiOrigin="" bootstrapRequired={true} onAuthenticated={onAuthenticated} fetcher={fetcher} />)

    fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'alice' } })
    fireEvent.change(screen.getByLabelText('显示名称'), { target: { value: 'Alice' } })
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'StrongPass1!' } })
    fireEvent.change(screen.getByLabelText('确认密码'), { target: { value: 'Different1!' } })
    fireEvent.click(screen.getByRole('button', { name: '创建管理员并进入' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('两次输入的密码不一致')
    expect(fetcher).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('确认密码'), { target: { value: 'StrongPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: '创建管理员并进入' }))

    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith(adminUser))
    expect(fetcher).toHaveBeenCalledWith(
      '/api/v1/auth/bootstrap',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        headers: expect.objectContaining({ 'X-Capstone-CSRF': '1' }),
      }),
    )
  })

  it('reveals bootstrap secret field on bootstrap_secret_required error', async () => {
    const fetcher = vi.fn<typeof fetch>(async () =>
      new Response(JSON.stringify({ detail: { code: 'bootstrap_secret_required', message: '需要初始化口令' } }), { status: 403 }),
    )

    render(<AuthGate apiOrigin="" bootstrapRequired={true} onAuthenticated={vi.fn()} fetcher={fetcher} />)

    fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'alice' } })
    fireEvent.change(screen.getByLabelText('显示名称'), { target: { value: 'Alice' } })
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'StrongPass1!' } })
    fireEvent.change(screen.getByLabelText('确认密码'), { target: { value: 'StrongPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: '创建管理员并进入' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('需要初始化口令')
    expect(screen.getByLabelText('初始化口令（可选）')).toBeInTheDocument()
  })

  it('submits login form and shows SSO note when proxy_header is enabled', async () => {
    const fetcher = vi.fn<typeof fetch>(async () =>
      new Response(JSON.stringify({ schema: 'capstone-auth-session/1', authenticated: true, user: adminUser }), { status: 200 }),
    )
    const onAuthenticated = vi.fn()

    render(
      <AuthGate
        apiOrigin="https://api.example.com"
        bootstrapRequired={false}
        authProviders={['local', 'proxy_header']}
        onAuthenticated={onAuthenticated}
        fetcher={fetcher}
      />,
    )

    expect(screen.getByText(/已启用内网统一认证代理适配/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'alice' } })
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'StrongPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: '登录' }))

    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith(adminUser))
    expect(fetcher).toHaveBeenCalledWith(
      'https://api.example.com/api/v1/auth/login',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })
})
