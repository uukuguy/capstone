import { useState } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import CapstoneAssistantThread from './CapstoneAssistantThread'
import ThreadWorkspace from './ThreadWorkspace'
import {WorkspaceNavigationContext} from './workspaceNavigationContext'
import SessionNavigation from './SessionNavigation'

afterEach(() => { cleanup(); sessionStorage.clear();localStorage.clear() })
it('places global gateway metadata in the navigation footer above version information',()=>{
  render(<ThreadWorkspace conversationOnly navigationFooter={<button>全局网关</button>}/>)
  const footer=document.querySelector('.workspace-navfoot')!
  expect(footer.contains(screen.getByRole('button',{name:'全局网关'}))).toBe(true)
  expect(document.querySelector('.workspace-top-actions')?.contains(screen.getByRole('button',{name:'全局网关'}))).toBe(false)
  expect(footer.firstElementChild?.textContent).toBe('全局网关')
})
it('places navigation before the title and keeps workspace actions on the right',()=>{
  render(<ThreadWorkspace conversationOnly heading={<h1>当前会话</h1>} headerActions={<button>网关入口</button>}/>)
  const actions=document.querySelector('.workspace-top-actions')!
  const toggle=screen.getByRole('button',{name:'会话导航'}),title=screen.getByRole('heading',{name:'当前会话'})
  expect(actions.contains(toggle)).toBe(false)
  expect(toggle.compareDocumentPosition(title)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(actions.contains(screen.getByRole('button',{name:'网关入口'}))).toBe(true)
  expect(actions.contains(screen.getByRole('heading',{name:'当前会话'}))).toBe(false)
})
it('keeps pinned sessions after collapsing and reopening the sidebar',()=>{
  localStorage.setItem('capstone.workspace.navigation-open','true')
  const items=['a','b'].map(threadId=>({threadId,modelId:null,sessionTitle:{text:`会话${threadId}`,source:'user' as const,revision:1,source_ref:null}}))
  render(<ThreadWorkspace conversationOnly sidebar={<SessionNavigation items={items}/>}/>)
  fireEvent.contextMenu(screen.getByRole('link',{name:'会话b'}))
  fireEvent.click(screen.getByRole('menuitem',{name:'置顶'}))
  const toggle=screen.getByRole('button',{name:'会话导航'})
  for(let i=0;i<3;i++){
    fireEvent.click(toggle);fireEvent.click(toggle)
    expect(screen.getAllByRole('link')[0].textContent).toBe('会话b')
    expect(JSON.parse(localStorage.getItem('capstone.session-pins:workspace')!)).toEqual(['b'])
  }
})
it('cancels inline rename with Escape while keeping the navigation open',()=>{
  localStorage.setItem('capstone.workspace.navigation-open','true')
  const rename=vi.fn(async()=>{})
  render(<ThreadWorkspace conversationOnly sidebar={<SessionNavigation items={[{threadId:'a',modelId:null,sessionTitle:{text:'测试会话',source:'user',revision:1,source_ref:null}}]} actions={{rename,archive:vi.fn(async()=>{}),remove:vi.fn(async()=>{}),archived:vi.fn(async()=>({threads:[],hasMore:false,nextBeforeThreadId:null}))}}/>}/>)
  fireEvent.contextMenu(screen.getByRole('link',{name:'测试会话'}))
  fireEvent.click(screen.getByRole('menuitem',{name:'改名'}))
  const input=screen.getByRole('textbox',{name:'会话名称'})
  fireEvent.change(input,{target:{value:'不保存的名称'}})
  fireEvent.keyDown(input,{key:'Escape'})
  expect(screen.getByRole('button',{name:'会话导航'}).getAttribute('aria-expanded')).toBe('true')
  expect(screen.queryByRole('textbox',{name:'会话名称'})).toBeNull()
  expect(screen.getByRole('link',{name:'测试会话'})).toBeTruthy()
  expect(rename).not.toHaveBeenCalled()
})

it('keeps both sidebars independently visible and remembers navigation width and visibility',()=>{
  localStorage.setItem('capstone.workspace.navigation-open','true')
  const view=render(<ThreadWorkspace conversationOnly sidebar={<p>会话列表</p>} resourcePanel={<p>成果内容</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace>)
  const toggle=screen.getByRole('button',{name:'会话导航'})
  expect(toggle.getAttribute('aria-expanded')).toBe('true')
  const divider=screen.getByRole('separator',{name:'调整会话栏宽度'})
  fireEvent.keyDown(divider,{key:'ArrowRight'})
  expect(divider.getAttribute('aria-valuenow')).toBe('232')
  fireEvent.click(toggle)
  expect(toggle.getAttribute('aria-expanded')).toBe('false')
  expect(document.querySelector('.has-resource-panel')).toBeTruthy()
  view.unmount()
  render(<ThreadWorkspace conversationOnly sidebar={<p>会话列表</p>} resourcePanel={<p>成果内容</p>} resourcePanelOpen />)
  expect(screen.getByRole('button',{name:'会话导航'}).getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(screen.getByRole('button',{name:'会话导航'}))
  expect(screen.getByRole('separator',{name:'调整会话栏宽度'}).getAttribute('aria-valuenow')).toBe('232')
})

it('closes overlay navigation with its button or outside area, while Escape keeps it open', () => {
  localStorage.setItem('capstone.workspace.navigation-open','false')
  render(<ThreadWorkspace conversationOnly resourcePanel={<p>结果表</p>} resourcePanelOpen sidebar={<p>会话列表</p>}><p>对话</p></ThreadWorkspace>)
  const toggle=screen.getByRole('button',{name:'会话导航'})
  for(const action of ['button','outside']) {
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    if(action==='button')fireEvent.click(screen.getByRole('button',{name:'收起会话导航'}))
    else fireEvent.click(screen.getByRole('button',{name:'关闭会话导航遮罩'}))
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(document.querySelector('.has-resource-panel')).toBeTruthy()
    expect(document.activeElement).toBe(toggle)
  }
  fireEvent.click(toggle)
  fireEvent.keyDown(window,{key:'Escape'})
  expect(toggle.getAttribute('aria-expanded')).toBe('true')
  expect(screen.getByRole('button',{name:'收起会话导航'})).toBeTruthy()
  expect(document.querySelector('.has-resource-panel')).toBeTruthy()
})

it('clamps a narrow window without replacing the preferred split and can reset it', () => {
  localStorage.clear()
  let width=1600
  const rect=vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(()=>({x:0,y:0,left:0,top:0,width,height:800,right:width,bottom:800,toJSON:()=>({})}))
  render(<ThreadWorkspace conversationOnly resourcePanel={<p>结果表</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace>)
  const separator=screen.getByRole('separator')
  fireEvent.keyDown(separator,{key:'End'})
  expect(separator.getAttribute('aria-valuenow')).toBe('70')
  width=800;fireEvent.resize(window)
  expect(Number(separator.getAttribute('aria-valuenow'))).toBeLessThan(70)
  expect(localStorage.getItem('capstone.workspace.conversation-share')).toBe('70')
  width=1600;fireEvent.resize(window)
  expect(separator.getAttribute('aria-valuenow')).toBe('70')
  fireEvent.click(screen.getByRole('button',{name:'完整三栏'}))
  expect(separator.getAttribute('aria-valuenow')).toBe('60')
  rect.mockRestore();localStorage.clear()
})

it('uses the same default split in the enterprise workspace', () => {
  const navigation={enterprise:true,open:false,toggle:vi.fn(),panelId:'navigation',toggleRef:{current:null},
    gateway:undefined,catalog:null,refreshCatalog:vi.fn()}
  render(<WorkspaceNavigationContext.Provider value={navigation}>
    <ThreadWorkspace conversationOnly resourcePanel={<p>结果表</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace>
  </WorkspaceNavigationContext.Provider>)
  const separator=screen.getByRole('separator',{name:'调整对话与成果宽度'})
  expect(separator.getAttribute('aria-valuenow')).toBe('60')
  fireEvent.keyDown(separator,{key:'ArrowLeft'})
  expect(separator.getAttribute('aria-valuenow')).toBe('58')
  fireEvent.click(screen.getByRole('button',{name:'完整三栏'}))
  expect(separator.getAttribute('aria-valuenow')).toBe('60')
})

it('bounds pointer resizing and keeps the split when the product workspace is expanded', () => {
  localStorage.clear()
  vi.stubGlobal('PointerEvent', MouseEvent)
  const rect=vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockReturnValue({x:0,y:0,left:0,top:0,width:1000,height:800,right:1000,bottom:800,toJSON:()=>({})})
  const parentMove=vi.fn()
  render(<div onPointerMove={parentMove}><ThreadWorkspace conversationOnly resourcePanel={<p>结果表</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace></div>)
  const separator=screen.getByRole('separator')
  fireEvent.pointerDown(separator,{button:0,clientX:450})
  fireEvent.pointerMove(separator,{clientX:900})
  expect(separator.getAttribute('aria-valuenow')).toBe('63')
  expect(parentMove).not.toHaveBeenCalled()
  fireEvent.pointerUp(separator)
  fireEvent.click(screen.getByRole('button',{name:'右栏全屏'}))
  expect(document.querySelector('.is-resource-expanded')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'右栏全屏'}))
  expect(document.querySelector('.is-resource-expanded')).toBeNull()
  expect(separator.getAttribute('aria-valuenow')).toBe('63')
  rect.mockRestore();vi.unstubAllGlobals();localStorage.clear()
})

it('lets the keyboard resize and restore the conversation/product split', () => {
  localStorage.clear()
  const view=render(<ThreadWorkspace conversationOnly resourcePanel={<p>真实成果</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace>)
  const separator=screen.getByRole('separator',{name:'调整对话与成果宽度'})
  expect(separator.getAttribute('aria-valuenow')).toBe('60')
  fireEvent.keyDown(separator,{key:'ArrowRight'})
  expect(separator.getAttribute('aria-valuenow')).toBe('62')
  view.unmount()
  render(<ThreadWorkspace conversationOnly resourcePanel={<p>真实成果</p>} resourcePanelOpen><p>对话</p></ThreadWorkspace>)
  expect(screen.getByRole('separator').getAttribute('aria-valuenow')).toBe('62')
  localStorage.clear()
})

it('uses the existing chat and composer for persisted Work messages without execution or model controls', async () => {
  const send = vi.fn(async () => {})
  render(<CapstoneAssistantThread events={[]} projectedMessages={[{ id: 'work_one-message-0', role: 'user', content: '已保存的目标' }]}
    disabled={false} isRunning={false} activity={[]} onSend={send} onCancel={async () => {}}
    composerMode="text" emptyState={<p>描述工作目标</p>} runtimeStatus="已保存，未执行"
    composerLabel="任务目标" sendLabel="保存任务" />)
  expect(screen.getByText('已保存的目标')).toBeTruthy()
  expect(screen.queryByText('实时响应')).toBeNull()
  expect(screen.queryByRole('button', { name: '选择技能' })).toBeNull()
  fireEvent.change(screen.getByRole('textbox', { name: '任务目标' }), { target: { value: '补充资料' } })
  fireEvent.click(screen.getByRole('button', { name: '保存任务' }))
  await waitFor(() => expect(send).toHaveBeenCalledWith('automatic', '补充资料'))
  expect(screen.queryByText('正在生成回答…')).toBeNull()
})

it('switches between one-click default layout presets and clears highlight when dragged away', () => {
  localStorage.setItem('capstone.workspace.navigation-open', 'true')
  const setOpen = vi.fn()
  render(
    <WorkspaceNavigationContext.Provider value={{
      open: true,
      setOpen,
      toggle: vi.fn(),
      panelId: 'nav-panel',
      toggleRef: { current: null },
      gateway: undefined,
      catalog: null,
      refreshCatalog: vi.fn(),
    }}>
      <ThreadWorkspace conversationOnly resourcePanel={<p>成果区</p>} resourcePanelOpen>
        <p>对话区</p>
      </ThreadWorkspace>
    </WorkspaceNavigationContext.Provider>
  )

  const threeCol = screen.getByRole('button', { name: '完整三栏' })
  const splitHalf = screen.getByRole('button', { name: '对半分栏' })
  const wideRight = screen.getByRole('button', { name: '中宽右栏' })
  const fullscreen = screen.getByRole('button', { name: '右栏全屏' })

  fireEvent.click(splitHalf)
  expect(setOpen).not.toHaveBeenCalled()
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('46')
  expect(splitHalf.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(wideRight)
  expect(setOpen).not.toHaveBeenCalled()
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('35')
  expect(wideRight.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(threeCol)
  expect(setOpen).toHaveBeenLastCalledWith(true)
  expect(screen.getByRole('separator', { name: '调整对话与成果宽度' }).getAttribute('aria-valuenow')).toBe('60')
  expect(threeCol.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(fullscreen)
  expect(fullscreen.getAttribute('aria-pressed')).toBe('true')
  expect(document.querySelector('.is-resource-expanded')).toBeTruthy()

  fireEvent.click(fullscreen)
  expect(document.querySelector('.is-resource-expanded')).toBeNull()
  fireEvent.click(splitHalf)
  fireEvent.keyDown(screen.getByRole('separator', { name: '调整对话与成果宽度' }), { key: 'ArrowRight' })
  fireEvent.keyDown(screen.getByRole('separator', { name: '调整对话与成果宽度' }), { key: 'ArrowRight' })
  expect(splitHalf.getAttribute('aria-pressed')).toBe('false')
})

it('uses 50/50 and 40/60 when left sidebar is collapsed and adapts when toggling the sidebar', () => {
  const setOpenSpy = vi.fn()
  function Harness({ initialOpen }: { initialOpen: boolean }) {
    const [open, setOpen] = useState(initialOpen)
    return (
      <WorkspaceNavigationContext.Provider value={{
        open,
        setOpen: (next) => { setOpenSpy(next); setOpen(next) },
        toggle: () => setOpen(value => !value),
        panelId: 'nav-panel',
        toggleRef: { current: null },
        gateway: undefined,
        catalog: null,
        refreshCatalog: vi.fn(),
      }}>
        <ThreadWorkspace conversationOnly resourcePanel={<p>成果区</p>} resourcePanelOpen>
          <p>对话区</p>
        </ThreadWorkspace>
      </WorkspaceNavigationContext.Provider>
    )
  }

  render(<Harness initialOpen={false} />)

  const splitHalf = screen.getByRole('button', { name: '对半分栏' })
  const wideRight = screen.getByRole('button', { name: '中宽右栏' })
  const navToggle = screen.getByRole('button', { name: '会话导航' })
  const separator = () => screen.getByRole('separator', { name: '调整对话与成果宽度' })

  fireEvent.click(splitHalf)
  expect(setOpenSpy).not.toHaveBeenCalled()
  expect(separator().getAttribute('aria-valuenow')).toBe('50')
  expect(splitHalf.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(wideRight)
  expect(setOpenSpy).not.toHaveBeenCalled()
  expect(separator().getAttribute('aria-valuenow')).toBe('40')
  expect(wideRight.getAttribute('aria-pressed')).toBe('true')

  // Expanding left sidebar while 宽右 (40) is active adapts center/right share to 35
  fireEvent.click(navToggle)
  expect(separator().getAttribute('aria-valuenow')).toBe('35')
  expect(wideRight.getAttribute('aria-pressed')).toBe('true')

  // Selecting 对半 while left sidebar is open sets 46, then collapsing adapts to 50
  fireEvent.click(splitHalf)
  expect(separator().getAttribute('aria-valuenow')).toBe('46')
  expect(splitHalf.getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(navToggle)
  expect(separator().getAttribute('aria-valuenow')).toBe('50')
  expect(splitHalf.getAttribute('aria-pressed')).toBe('true')
})

it('renders the topbar copilot trigger inside workspace-session-tools and toggles via shared navigation', () => {
  const toggleCopilot = vi.fn()
  const navigation = {
    enterprise: true,
    open: false,
    toggle: vi.fn(),
    panelId: 'nav',
    toggleRef: { current: null },
    gateway: undefined,
    catalog: null,
    refreshCatalog: vi.fn(),
    copilot: {
      available: true,
      open: false,
      toggle: toggleCopilot,
      summon: vi.fn(),
      triggerRef: { current: null },
    },
  }
  const view = render(
    <WorkspaceNavigationContext.Provider value={navigation}>
      <ThreadWorkspace conversationOnly heading={<h1>会话</h1>}><p>对话</p></ThreadWorkspace>
    </WorkspaceNavigationContext.Provider>,
  )
  const trigger = screen.getByRole('button', { name: '副驾' })
  expect(trigger.closest('.workspace-session-tools')).toBeTruthy()
  expect(trigger.getAttribute('aria-pressed')).toBe('false')
  fireEvent.click(trigger)
  expect(toggleCopilot).toHaveBeenCalledOnce()

  view.rerender(
    <WorkspaceNavigationContext.Provider value={{ ...navigation, copilot: { ...navigation.copilot, open: true } }}>
      <ThreadWorkspace conversationOnly heading={<h1>会话</h1>}><p>对话</p></ThreadWorkspace>
    </WorkspaceNavigationContext.Provider>,
  )
  expect(screen.getByRole('button', { name: '副驾' }).getAttribute('aria-pressed')).toBe('true')
})
