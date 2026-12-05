import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import CapstoneAssistantThread from './CapstoneAssistantThread'
import type { InputCatalog, InputDraft } from './threadInput'

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

const catalogWithMaterial: InputCatalog = {
  schema: 'capstone-thread-input-catalog/1',
  revision: 'rev_1',
  context_id: 'ctx_1',
  selection_revision: 'sel_1',
  objects: [],
  materials: [
    {
      material_id: 'material_' + 'a'.repeat(32),
      display_name: 'tie_lines.xlsx',
      size_bytes: 4096,
      media_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    },
  ],
  resource_profiles: {},
  operations: [],
}

it('hides Layer 1 context strip when empty, shows it when material is attached, and routes 管理上下文 / /context to onManageContext on desktop', () => {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1280 })
  const onManageContext = vi.fn()
  const storageKey = 'composer-workbench-test-1'

  const { rerender } = render(
    <CapstoneAssistantThread
      storageKey={storageKey}
      events={[]}
      disabled={false}
      isRunning={false}
      activity={[]}
      inputCatalog={catalogWithMaterial}
      onManageContext={onManageContext}
      onSend={async () => {}}
      onCancel={async () => {}}
    />,
  )

  // Layer 1 strip absent when no active inputs
  expect(screen.queryByRole('region', { name: '当前活跃上下文' })).toBeNull()

  // Layer 3 ghost mode toggle switches composer prefix cleanly between 普通 / Goal / Mission
  const input = screen.getByRole('textbox', { name: 'Thread 指令' }) as HTMLTextAreaElement
  fireEvent.change(input, { target: { value: '梳理华东省间断面' } })

  const modeBtn = screen.getByRole('button', { name: '任务模式' })
  fireEvent.click(modeBtn)
  fireEvent.click(screen.getByRole('menuitemradio', { name: /Goal 持续目标/ }))
  expect(input.value).toBe('/goal 梳理华东省间断面')

  fireEvent.click(screen.getByRole('button', { name: '任务模式' }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /Mission 多任务协同/ }))
  expect(input.value).toBe('/mission 梳理华东省间断面')

  fireEvent.click(screen.getByRole('button', { name: '任务模式' }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /普通对话/ }))
  expect(input.value).toBe('梳理华东省间断面')

  // /context slash command routes directly to onManageContext on desktop
  fireEvent.change(input, { target: { value: '/context' } })
  fireEvent.keyDown(input, { key: 'Enter' })
  expect(onManageContext).toHaveBeenCalledTimes(1)

  // Patch draft with an uploaded material -> Layer 1 conditional strip appears with 管理上下文
  const patchedDraft: InputDraft = {
    mode: 'capstone',
    context: { include_refs: [], exclude_refs: [] },
    material_refs: ['material_' + 'a'.repeat(32)],
  }
  rerender(
    <CapstoneAssistantThread
      storageKey={storageKey}
      events={[]}
      disabled={false}
      isRunning={false}
      activity={[]}
      inputCatalog={catalogWithMaterial}
      externalDraftPatch={{ draft: patchedDraft, nonce: 1 }}
      onManageContext={onManageContext}
      onSend={async () => {}}
      onCancel={async () => {}}
    />,
  )

  const strip = screen.getByRole('region', { name: '当前活跃上下文' })
  expect(within(strip).getByText('tie_lines.xlsx')).toBeTruthy()
  fireEvent.click(within(strip).getByRole('button', { name: '管理上下文' }))
  expect(onManageContext).toHaveBeenCalledTimes(2)
})
