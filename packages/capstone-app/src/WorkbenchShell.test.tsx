import { afterEach, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef, useState } from 'react'
import WorkbenchShell from './WorkbenchShell'
import WorkbenchInspectorDrawer from './WorkbenchInspectorDrawer'

afterEach(() => cleanup())

function Harness() {
  const triggerRef = useRef<HTMLButtonElement>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [narrowOpen, setNarrowOpen] = useState(false)
  const [tab, setTab] = useState('versions')
  return (
    <WorkbenchShell
      ariaLabel="测试工作台"
      narrowSummary={<span>当前文件</span>}
      narrowOpen={narrowOpen}
      onNarrowOpenChange={setNarrowOpen}
      railContent={<button type="button" onClick={() => setNarrowOpen(false)}>条目A</button>}
      documentHeader={<button ref={triggerRef} type="button" onClick={() => setDrawerOpen(v => !v)}>打开检视</button>}
      inspectorOpen={drawerOpen}
      inspector={
        <WorkbenchInspectorDrawer
          open={drawerOpen}
          title="产物检视与治理"
          onClose={() => setDrawerOpen(false)}
          returnFocusTo={triggerRef}
          tabs={[
            { id: 'versions', label: '版本与采用', badge: 2 },
            { id: 'sources', label: '来源与依据' },
          ]}
          selectedTab={tab}
          onSelectTab={setTab}
        >
          <div>{tab === 'versions' ? '版本内容' : '来源内容'}</div>
        </WorkbenchInspectorDrawer>
      }
    >
      <div>主阅读区</div>
    </WorkbenchShell>
  )
}

it('switches inspector tabs and returns focus on Escape', () => {
  render(<Harness />)
  const trigger = screen.getByRole('button', { name: '打开检视' })
  fireEvent.click(trigger)
  expect(screen.getByRole('complementary', { name: '产物检视与治理' })).toBeTruthy()
  expect(screen.getByText('版本内容')).toBeTruthy()

  fireEvent.click(screen.getByRole('tab', { name: '来源与依据' }))
  expect(screen.getByText('来源内容')).toBeTruthy()

  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('complementary', { name: '产物检视与治理' })).toBeNull()
  expect(document.activeElement).toBe(trigger)
})

it('toggles the narrow picker popover and closes on selection', () => {
  render(<Harness />)
  const pickerBtn = screen.getByRole('button', { name: /当前文件/ })
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(pickerBtn)
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('true')
  const items = screen.getAllByRole('button', { name: '条目A' })
  fireEvent.click(items[items.length - 1])
  expect(pickerBtn.getAttribute('aria-expanded')).toBe('false')
})
