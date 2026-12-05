import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import WorkspaceStatusBanner from './WorkspaceStatusBanner'

afterEach(cleanup)

it('renders info, warning, and error banners with icons, optional details, and actions', () => {
  const onAction = vi.fn()
  render(
    <>
      <WorkspaceStatusBanner
        id="banner-info"
        tone="info"
        summary="执行器已保存结果，当前会话仍待核对交付。"
        actions={<button type="button" onClick={onAction}>查看详情</button>}
      />
      <WorkspaceStatusBanner
        id="work-start-reason"
        tone="warning"
        summary="此会话使用旧版任务协议。"
        detail="可查看历史、保留草稿或新建会话继续工作。"
      />
      <WorkspaceStatusBanner
        tone="error"
        summary="无法保存修订请求。"
      />
    </>,
  )

  expect(document.getElementById('banner-info')?.getAttribute('role')).toBe('status')
  expect(document.getElementById('work-start-reason')?.getAttribute('role')).toBe('status')
  expect(screen.getByRole('alert').textContent).toContain('无法保存修订请求。')

  fireEvent.click(screen.getByRole('button', { name: '查看详情' }))
  expect(onAction).toHaveBeenCalledTimes(1)

  expect(screen.getByText('可查看历史、保留草稿或新建会话继续工作。')).toBeTruthy()
})
