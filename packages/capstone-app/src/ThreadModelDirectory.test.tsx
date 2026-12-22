import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ThreadModelDirectory from './ThreadModelDirectory'
import type { ThreadCatalogModel } from './threadCatalog'

afterEach(cleanup)
const models: ThreadCatalogModel[] = [
  { modelId: 'grid-a', displayName: 'Grid Alpha', implementationFamily: 'pandapower', authorityModelRef: 'a', diagramProviderId: 'a' },
  { modelId: 'pypsa/grid-b', displayName: 'Grid Beta', implementationFamily: 'pypsa', authorityModelRef: 'b', diagramProviderId: 'b' },
  { modelId: 'grid-c', displayName: 'Grid Offline', implementationFamily: 'pypsa', authorityModelRef: 'c', diagramProviderId: 'c', available: false, unavailableReason: 'worker_unavailable' },
]
const props = { models, currentModelId: 'grid-a', target: 'grid-a', disabled: false, pending: false, onTargetChange: vi.fn(), onSwitch: vi.fn() }

describe('on-demand registered model directory', () => {
  it.each([true,false])('permits closing the last model only with explicit allowEmpty=%s',allowEmpty=>{
    const onClose=vi.fn()
    const model=models[0]
    const workspace={threadId:'thr_native',runId:'run_native',eventSeq:1,currentEntryId:'mdl_one',blockedReason:null,
      models:[{...model,entryId:'mdl_one',modelRevision:'7',authorityModelRef:model.authorityModelRef||null,
        diagramProviderId:model.diagramProviderId||null,lastActiveSeq:0}]}
    render(<ThreadModelDirectory {...props} workspace={workspace} allowEmpty={allowEmpty} onClose={onClose}/>)
    fireEvent.click(screen.getByRole('button',{name:'当前算例：Grid Alpha'}))
    const close=screen.getByRole('button',{name:'关闭 Grid Alpha'}) as HTMLButtonElement
    expect(close.disabled).toBe(!allowEmpty)
    fireEvent.click(close)
    expect(onClose).toHaveBeenCalledTimes(allowEmpty?1:0)
  })
  it('keeps last-model close blocked while pending even when allowEmpty is enabled',()=>{
    const onClose=vi.fn(),model=models[0]
    const workspace={threadId:'thr_native',runId:'run_native',eventSeq:1,currentEntryId:'mdl_one',blockedReason:null,
      models:[{...model,entryId:'mdl_one',modelRevision:'7',authorityModelRef:model.authorityModelRef||null,
        diagramProviderId:model.diagramProviderId||null,lastActiveSeq:0}]}
    const mounted=render(<ThreadModelDirectory {...props} workspace={workspace} allowEmpty onClose={onClose}/>)
    fireEvent.click(screen.getByRole('button',{name:'当前算例：Grid Alpha'}))
    mounted.rerender(<ThreadModelDirectory {...props} workspace={workspace} allowEmpty pending onClose={onClose}/>)
    const close=screen.getByRole('button',{name:'关闭 Grid Alpha'}) as HTMLButtonElement
    expect(close.disabled).toBe(true);fireEvent.click(close);expect(onClose).not.toHaveBeenCalled()
  })
  it('shows opened models first and keeps close independent of activation', () => {
    const onActivate = vi.fn(), onClose = vi.fn()
    const workspace = { threadId: 'thr_demo', runId: 'run_demo', eventSeq: 1, currentEntryId: 'mdl_a', blockedReason: null,
      models: models.slice(0, 2).map((model, index) => ({ ...model, entryId: index ? 'mdl_b' : 'mdl_a', modelRevision: '7',
        authorityModelRef: model.authorityModelRef || null, diagramProviderId: model.diagramProviderId || null, lastActiveSeq: index })) }
    render(<ThreadModelDirectory {...props} workspace={workspace} onActivate={onActivate} onClose={onClose} />)
    const trigger = screen.getByRole('button', { name: /当前算例：Grid Alpha/ })
    fireEvent.click(trigger)
    expect(screen.queryByRole('searchbox')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '关闭 Grid Beta' }))
    expect(onClose).toHaveBeenCalledWith('mdl_b')
    expect(onActivate).not.toHaveBeenCalled()
    fireEvent.click(trigger)
    fireEvent.click(screen.getByRole('button', { name: '设为当前算例：Grid Beta' }))
    expect(onActivate).toHaveBeenCalledWith('mdl_b')
    expect(document.activeElement).toBe(trigger)
    fireEvent.click(trigger)
    fireEvent.click(screen.getByRole('button', { name: '打开其他算例…' }))
    fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Escape' })
    expect(screen.queryByRole('region', { name: '已打开电网算例' })).toBeNull()
    expect(document.activeElement).toBe(trigger)
  })
  it('disables an authority-rejected diagram before a user can open it', () => {
    const onSwitch = vi.fn()
    render(<ThreadModelDirectory models={[{ ...models[0], available: false, unavailableReason: 'diagram_limit' }]} currentModelId="other" target="" disabled={false} pending={false} onTargetChange={() => {}} onSwitch={onSwitch} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    expect((screen.getByRole('option', { name: /超出完整拓扑显示容量/ }) as HTMLOptionElement).disabled).toBe(true)
    fireEvent.change(screen.getByRole('listbox', { name: '目标电网算例' }), { target: { value: models[0].modelId } })
    expect(onSwitch).not.toHaveBeenCalled()
  })
  it('sorts by engine and natural model ID without changing the registered catalog', () => {
    const unsorted = [{ ...models[1], modelId: 'pypsa/grid-2' }, { ...models[0], modelId: 'case14' }, { ...models[0], modelId: 'case9' }]
    render(<ThreadModelDirectory {...props} models={unsorted} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    const ids = Array.from(screen.getByRole('listbox').querySelectorAll('option')).map((item) => item.value).filter(Boolean)
    expect(ids).toEqual(['case9', 'case14', 'pypsa/grid-2'])
    expect(unsorted.map((model) => model.modelId)).toEqual(['pypsa/grid-2', 'case14', 'case9'])
  })
  it('groups SGAI presets under SGAI engine filter first and shows pandapower execution family', () => {
    const onSwitch = vi.fn()
    const withSgai: ThreadCatalogModel[] = [
      ...models,
      { modelId: 'SGAI-AH4', displayName: 'SGAI-AH4 · 安徽四站 500 kV', implementationFamily: 'pandapower', catalogGroup: 'SGAI', authorityModelRef: 'gridctl:SGAI-AH4', diagramProviderId: 'gridctl' },
    ]
    render(<ThreadModelDirectory {...props} models={withSgai} onSwitch={onSwitch} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    const engineSelect = screen.getByRole('combobox', { name: '算例引擎' })
    const engineValues = Array.from(engineSelect.querySelectorAll('option')).map((opt) => opt.value)
    expect(engineValues).toEqual(['', 'SGAI', 'pandapower', 'pypsa'])
    fireEvent.change(engineSelect, { target: { value: 'SGAI' } })
    const option = screen.getByRole('option', { name: /SGAI-AH4 · 安徽四站 500 kV · SGAI \(pandapower\)/ })
    expect(option).toBeTruthy()
    fireEvent.change(screen.getByRole('listbox', { name: '目标电网算例' }), { target: { value: 'SGAI-AH4' } })
    expect(onSwitch).toHaveBeenCalledWith('SGAI-AH4')
  })
  it('dismisses on an outside click and prevents Enter from submitting the surrounding composer', () => {
    const onSubmit = vi.fn((event) => event.preventDefault())
    render(<><form onSubmit={onSubmit}><ThreadModelDirectory {...props} /></form><button type="button">Outside</button></>)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    expect(fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Enter', code: 'Enter' })).toBe(false)
    expect(onSubmit).not.toHaveBeenCalled()
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Outside' }))
    expect(screen.queryByRole('searchbox')).toBeNull()
  })
  it('starts closed, focuses search on open, and restores the opener on Escape', () => {
    render(<ThreadModelDirectory {...props} />)
    expect(screen.queryByRole('listbox', { name: '目标电网算例' })).toBeNull()
    const opener = screen.getByRole('button', { name: '算例目录' })
    fireEvent.click(opener)
    expect(document.activeElement).toBe(screen.getByRole('searchbox', { name: '搜索电网算例' }))
    fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Escape' })
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(document.activeElement).toBe(opener)
  })

  it('filters registered names and IDs by family without enabling a hidden selection', () => {
    render(<ThreadModelDirectory {...props} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    fireEvent.change(screen.getByRole('combobox', { name: '算例引擎' }), { target: { value: 'pypsa' } })
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: ' GRID-B ' } })
    expect(screen.getAllByRole('option').filter((item) => item.parentElement?.getAttribute('aria-label') === '目标电网算例').map((item) => item.getAttribute('value'))).toEqual(['pypsa/grid-b'])
    expect(screen.queryByRole('button', { name: '切换模型' })).toBeNull()
    expect(props.onSwitch).not.toHaveBeenCalled()
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'missing' } })
    expect(screen.getByText(/没有匹配的已注册算例/)).toBeTruthy()
  })

  it.each([true, false])('keeps unavailable models disabled when controlsDisabled=%s', (disabled) => {
    const onSwitch = vi.fn()
    render(<ThreadModelDirectory {...props} disabled={disabled} target="grid-c" onSwitch={onSwitch} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    expect((screen.getByRole('listbox', { name: '目标电网算例' }) as HTMLSelectElement).disabled).toBe(disabled)
    expect((screen.getByRole('option', { name: /Grid Offline.*算例服务未就绪/ }) as HTMLOptionElement).disabled).toBe(true)
    fireEvent.change(screen.getByRole('listbox'), { target: { value: 'grid-c' } })
    expect(onSwitch).not.toHaveBeenCalled()
  })

  it('opens only the explicitly selected available model through the existing callback', () => {
    const onSwitch = vi.fn()
    const { rerender } = render(<ThreadModelDirectory {...props} onSwitch={onSwitch} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    fireEvent.change(screen.getByRole('listbox', { name: '目标电网算例' }), { target: { value: 'pypsa/grid-b' } })
    expect(props.onTargetChange).toHaveBeenCalledWith('pypsa/grid-b')
    expect(onSwitch).toHaveBeenCalledTimes(1)
    expect(onSwitch).toHaveBeenCalledWith('pypsa/grid-b')
    expect(screen.queryByRole('searchbox')).toBeNull()
    rerender(<ThreadModelDirectory {...props} currentModelId="pypsa/grid-b" target="pypsa/grid-b" onSwitch={onSwitch} />)
    expect(screen.queryByRole('searchbox')).toBeNull()
  })
  it('uses Enter to open a keyboard-browsed model without submitting the composer', () => {
    const onSwitch = vi.fn()
    const { rerender } = render(<ThreadModelDirectory {...props} onSwitch={onSwitch} />)
    fireEvent.click(screen.getByRole('button', { name: '算例目录' }))
    const list = screen.getByRole('listbox')
    fireEvent.keyDown(list, { key: 'ArrowDown' })
    fireEvent.change(list, { target: { value: 'pypsa/grid-b' } })
    expect(onSwitch).not.toHaveBeenCalled()
    rerender(<ThreadModelDirectory {...props} target="pypsa/grid-b" onSwitch={onSwitch} />)
    fireEvent.keyDown(list, { key: 'Enter' })
    expect(onSwitch).toHaveBeenCalledWith('pypsa/grid-b')
  })
})
