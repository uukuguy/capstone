import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import WorkspaceProducts from './WorkspaceProducts'
import { orderResourceViews } from './ThreadWorkAdapter'

afterEach(() => cleanup())

it('orders right-panel tabs with 制品 first and debug strictly last without process-products when product index is supported', () => {
  const views = orderResourceViews({
    supportsProductIndex: true,
    taskViews: [{ id: 'task-plan', label: '任务计划', content: <div /> }],
    contextViews: [
      { id: 'instruction-context', label: '上下文', content: <div /> },
    ],
    taskDiagramViews: [],
    formalModelPanel: null,
    productsPanel: <div />,
    processPanel: <div />,
    nativeChat: true,
    sourceTopologyView: null,
    debugView: { id: 'debug', label: 'Debug', content: <div /> },
  })
  expect(views.map(v => v.id)).toEqual(['products', 'task-plan', 'instruction-context', 'debug'])

  render(<WorkspaceProducts views={views} selectedId="products" onSelect={vi.fn()} actions={<span />} />)
  const tabs = screen.getAllByRole('tab').map(el => el.textContent)
  expect(tabs).toEqual(['制品', '任务计划', '上下文', 'Debug'])
})
