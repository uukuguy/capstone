import { useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import WorkspaceQuickPalette from './WorkspaceQuickPalette'
import SessionNavigation from './SessionNavigation'

afterEach(cleanup)

const sampleSessions = [
  {
    threadId: 'thr_1',
    modelId: 'ieee39',
    implementationFamily: 'pandapower',
    createdAt: '2026-12-05T10:00:00Z',
    archived: false,
    lastEventSeq: 3,
    sessionTitle: { text: '华东省间断面核查', source: 'user' as const, revision: 1, source_ref: null },
  },
  {
    threadId: 'thr_2',
    modelId: null,
    implementationFamily: null,
    createdAt: '2026-12-05T09:00:00Z',
    archived: false,
    lastEventSeq: 2,
    sessionTitle: { text: '青山变电站台账分析', source: 'automatic' as const, revision: 1, source_ref: null },
  },
]

it('filters sessions & workbench actions, supports keyboard selection, and returns focus on Escape', () => {
  const onSelectSession = vi.fn()
  const onJumpView = vi.fn()

  function Harness() {
    const [open, setOpen] = useState(false)
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>
          打开快捷面板
        </button>
        <WorkspaceQuickPalette
          open={open}
          onClose={() => setOpen(false)}
          sessions={sampleSessions}
          currentId="thr_1"
          onSelectSession={onSelectSession}
          onJumpWorkbench={onJumpView}
        />
      </>
    )
  }

  render(<Harness />)
  const trigger = screen.getByRole('button', { name: '打开快捷面板' })
  trigger.focus()
  fireEvent.click(trigger)

  const dialog = screen.getByRole('dialog', { name: '工作空间快捷面板' })
  expect(dialog).toBeTruthy()

  const search = screen.getByRole('searchbox', { name: '搜索会话或工作台功能' })
  fireEvent.change(search, { target: { value: '青山' } })
  expect(screen.getByText('青山变电站台账分析')).toBeTruthy()
  expect(screen.queryByText('华东省间断面核查')).toBeNull()

  fireEvent.keyDown(search, { key: 'Enter' })
  expect(onSelectSession).toHaveBeenCalledWith('thr_2')

  // Reopen and jump to workbench view
  fireEvent.click(trigger)
  const search2 = screen.getByRole('searchbox', { name: '搜索会话或工作台功能' })
  fireEvent.change(search2, { target: { value: '任务计划' } })
  fireEvent.click(screen.getByRole('button', { name: /任务计划/ }))
  expect(onJumpView).toHaveBeenCalledWith('task-plan')

  // Escape restores focus to trigger
  fireEvent.click(trigger)
  fireEvent.keyDown(screen.getByRole('searchbox', { name: '搜索会话或工作台功能' }), { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: '工作空间快捷面板' })).toBeNull()
  expect(document.activeElement).toBe(trigger)
})

it('keeps pinned topics accessible while collapsing and searching temporary sessions', () => {
  localStorage.setItem('capstone.session-pins:ws-filter', JSON.stringify(['thr_2']))
  const onOpenPalette = vi.fn()

  render(
    <SessionNavigation
      items={sampleSessions}
      currentId="thr_1"
      storageKey="ws-filter"
      onOpenQuickPalette={onOpenPalette}
    />,
  )

  fireEvent.click(screen.getByRole('button', { name: '快捷面板' }))
  expect(onOpenPalette).toHaveBeenCalledTimes(1)

  expect(screen.getByRole('link', { name: /华东省间断面核查/ })).toBeTruthy()
  const temporary = screen.getByRole('button', { name: /^临时会话/ })
  fireEvent.click(temporary)
  expect(temporary.getAttribute('aria-expanded')).toBe('false')
  expect(screen.queryByRole('link', { name: /华东省间断面核查/ })).toBeNull()
  expect(screen.getByRole('link', { name: /青山变电站台账分析/ })).toBeTruthy()

  fireEvent.click(temporary)
  expect(temporary.getAttribute('aria-expanded')).toBe('true')
  fireEvent.change(screen.getByRole('searchbox', { name: '搜索会话' }), { target: { value: '华东' } })
  expect(screen.getByRole('link', { name: /华东省间断面核查/ })).toBeTruthy()
  expect(screen.queryByRole('link', { name: /青山变电站台账分析/ })).toBeNull()
})

it('exposes Copilot and rail compact commands and wires option ARIA selection', () => {
  const onToggleCopilot = vi.fn()
  const onToggleRailCompact = vi.fn()

  render(
    <WorkspaceQuickPalette
      open
      onClose={vi.fn()}
      sessions={sampleSessions}
      currentId="thr_1"
      onToggleCopilot={onToggleCopilot}
      copilotOpen={false}
      onToggleRailCompact={onToggleRailCompact}
      railCompact={false}
    />,
  )

  const search = screen.getByRole('searchbox', { name: '搜索会话或工作台功能' })
  const options = screen.getAllByRole('option')
  expect(options.length).toBeGreaterThanOrEqual(4)
  expect(options[0].getAttribute('aria-selected')).toBe('true')
  expect(search.getAttribute('aria-activedescendant')).toBe(options[0].id)

  fireEvent.keyDown(search, { key: 'ArrowDown' })
  expect(options[1].getAttribute('aria-selected')).toBe('true')
  expect(search.getAttribute('aria-activedescendant')).toBe(options[1].id)

  fireEvent.change(search, { target: { value: '副驾' } })
  fireEvent.click(screen.getByRole('button', { name: /唤起副驾/ }))
  expect(onToggleCopilot).toHaveBeenCalledOnce()

  fireEvent.change(search, { target: { value: '紧凑' } })
  fireEvent.click(screen.getByRole('button', { name: /切换紧凑图标栏/ }))
  expect(onToggleRailCompact).toHaveBeenCalledOnce()
})
