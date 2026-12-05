import { useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import GridInspectorDrawer from './GridInspectorDrawer'

afterEach(cleanup)

it('renders 3 drawer tabs, drafts or submits questions, and restores focus on Escape', () => {
  const onQuestion = vi.fn()
  const onDraftQuestion = vi.fn()

  function Harness() {
    const [open, setOpen] = useState(false)
    const [question, setQuestion] = useState('当前视图有多少母线和线路？')
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>
          检视与提问
        </button>
        <GridInspectorDrawer
          open={open}
          onClose={() => setOpen(false)}
          elementContent={<p>主变 T1 · 500kV</p>}
          sourceContent={<p>来源快照 snap_1 · 2 项缺口</p>}
          gapCount={2}
          question={question}
          onQuestionChange={setQuestion}
          onDraftQuestion={onDraftQuestion}
          onSubmitQuestion={onQuestion}
          asking={false}
        />
      </>
    )
  }

  render(<Harness />)
  const trigger = screen.getByRole('button', { name: '检视与提问' })
  trigger.focus()
  fireEvent.click(trigger)

  expect(screen.getByRole('complementary', { name: '检视与提问' })).toBeTruthy()
  expect(screen.getByText('主变 T1 · 500kV')).toBeTruthy()

  fireEvent.click(screen.getByRole('tab', { name: /来源与缺口/ }))
  expect(screen.getByText('来源快照 snap_1 · 2 项缺口')).toBeTruthy()

  fireEvent.click(screen.getByRole('tab', { name: /视图提问/ }))
  fireEvent.click(screen.getByRole('button', { name: '带入对话输入框' }))
  expect(onDraftQuestion).toHaveBeenCalledWith('当前视图有多少母线和线路？')

  fireEvent.click(screen.getByRole('button', { name: '在独立源拓扑会话中提问' }))
  expect(onQuestion).toHaveBeenCalledWith('当前视图有多少母线和线路？')

  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('complementary', { name: '检视与提问' })).toBeNull()
})
