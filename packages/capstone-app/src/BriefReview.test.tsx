import {afterEach,describe,it,expect,vi} from 'vitest'
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import BriefReview from './BriefReview'
import WorkspaceCopilot from './WorkspaceCopilot'
import {CapstoneCopilotClient,CopilotScenes,type CopilotScene} from './copilot'
import {act} from '@testing-library/react'

afterEach(()=>{
  cleanup()
  vi.restoreAllMocks()
})

function hostFixture(){
  const createSession=vi.fn(async()=>({schema:'capstone-thread-snapshot/2',thread_id:'thr_review'}))
  const props={onClose:vi.fn(),transport:{createSession},onCreated:vi.fn(),onOpenSession:vi.fn(),config:{}}
  const client=CapstoneCopilotClient.prototype
  vi.spyOn(client,'fetchProposals').mockResolvedValue({items:[]})
  vi.spyOn(client,'fetchGatewayCalls').mockResolvedValue({items:[]})
  vi.spyOn(client,'readConversation').mockResolvedValue({messages:[],runId:'run_one',cursor:0,attemptId:undefined})
  const send=vi.spyOn(client,'sendTurn').mockResolvedValue({attempt_id:'attempt_one',answer:'请核对分母。'})
  return {props,createSession,send}
}

function setup(){
  const fixture=hostFixture()
  return {...fixture,page:render(<BriefReview {...fixture.props}/>)}
}

describe('workspace copilot',()=>{
  it('keeps host controls available when a reply contains no valid action',async()=>{
    const {props,send}=hostFixture()
    const registry=new CopilotScenes()
    const current={key:'a',label:'模型 A',data:{}}
    const run=vi.fn(()=>'已显示模型 A')
    registry.register({id:'model',revision:'1',current,resolve:()=>current,authorize:()=>true,
      picker:<select aria-label="选择对象"><option>模型 A</option></select>,
      suggestions:[],actions:[{id:'open',label:'打开模型',permission:'navigate',run}],tools:[]})
    send.mockResolvedValue({attempt_id:'attempt_one',answer:'答复格式异常，无法确认正式正文。'})
    render(<WorkspaceCopilot {...props} open registry={registry} quote="" clearQuote={vi.fn()}/>)
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'显示模型'}})
    fireEvent.click(screen.getByText('发送'))
    await screen.findByText(/答复格式异常/)
    expect(run).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '展开' }))
    expect(screen.getByLabelText('选择对象')).toBeTruthy()
    fireEvent.click(screen.getByText('打开模型'))
    await waitFor(()=>expect(run).toHaveBeenCalledOnce())
    expect(send).toHaveBeenCalledOnce()
  })
  it('offers a live host action only after an explicit user confirmation',async()=>{
    const {props,send}=hostFixture()
    const registry=new CopilotScenes()
    const current={key:'a',label:'模型 A',data:{}}
    const run=vi.fn(()=>'已显示模型 A')
    registry.register({id:'model',revision:'1',current,resolve:()=>current,authorize:()=>true,
      suggestions:[],actions:[{id:'open',label:'打开模型',permission:'navigate',run}],tools:[]})
    send.mockImplementation(async(_id,_text,options)=>{
      const actions=options?.appContext?.data.actions as {token:string}[]
      return {attempt_id:'attempt_one',answer:'请确认\n[[capstone:'+actions[0].token+']]'}
    })
    render(<WorkspaceCopilot {...props} open registry={registry} quote="" clearQuote={vi.fn()}/>)
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'显示模型'}})
    fireEvent.click(screen.getByText('发送'))
    const confirm=await screen.findByText('确认打开模型')
    expect(run).not.toHaveBeenCalled()
    fireEvent.click(confirm)
    await waitFor(()=>expect(screen.getByRole('status').textContent).toBe('已显示模型 A'))
    expect(run).toHaveBeenCalledOnce()
    expect(screen.queryByText('确认打开模型')).toBeNull()
  })
  it('restores only scoped thread identifiers and never persists quoted content',async()=>{
    const {props,createSession,send}=hostFixture()
    const dock={...props,open:true,clearQuote:vi.fn(),quote:'private quotation',sessionScope:'account1/thread1'}
    const first=render(<WorkspaceCopilot {...dock}/>)
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'说明'}})
    fireEvent.click(screen.getByText('发送'))
    await waitFor(()=>expect(send).toHaveBeenCalledOnce())
    first.unmount()
    expect(sessionStorage.getItem('capstone.copilot.account1/thread1')).toBe('["thr_review"]')
    const next=render(<WorkspaceCopilot {...dock}/>)
    expect(await screen.findByText('查看完整会话')).toBeTruthy()
    expect(createSession).toHaveBeenCalledOnce()
    next.unmount()
    render(<WorkspaceCopilot {...dock} sessionScope="account2/thread1"/>)
    expect(screen.queryByText('查看完整会话')).toBeNull()
    sessionStorage.clear()
  })
  it('keeps a pinned object across selection changes and sends only the remaining references',async()=>{
    const {props,send}=hostFixture()
    const registry=new CopilotScenes()
    const refs=['A','B','任务'].map(key=>({key,label:key,data:{id:key}}))
    function scene(id:string,index:number):CopilotScene {
      return {id,revision:String(index),current:refs[index],resolve:key=>refs.find(item=>item.key===key),
        authorize:()=>true,suggestions:[],actions:[],tools:[]}
    }
    const remove=registry.register(scene('grid',0))
    render(<WorkspaceCopilot {...props} registry={registry} open clearQuote={vi.fn()} quote=""/>)
    fireEvent.click(screen.getByRole('button', { name: '展开' }))
    fireEvent.click(screen.getByText('固定'))
    act(()=>{remove();registry.register(scene('grid',1));registry.register(scene('task',2))})
    expect(screen.getByText('当前选择 · B')).toBeTruthy()
    fireEvent.click(screen.getAllByText('移除')[1])
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'解释'}})
    fireEvent.click(screen.getByText('发送'))
    await waitFor(()=>expect(send).toHaveBeenCalledOnce())
    expect(send.mock.calls[0][2]?.appContext?.data.references).toEqual([{scene:'grid',key:'A',label:'A',id:'A'}])
  })
  it('keeps a draft across folds and creates a private conversation only on submit',async()=>{
    const {props,createSession,send}=hostFixture()
    const dock={...props,clearQuote:vi.fn(),quote:'选中的原文'}
    const page=render(<WorkspaceCopilot {...dock} open/>)
    const input=screen.getByPlaceholderText(/直接提问/)
    fireEvent.change(input,{target:{value:'解释一下'}})
    page.rerender(<WorkspaceCopilot {...dock} open={false}/>)
    page.rerender(<WorkspaceCopilot {...dock} open/>)
    expect(screen.getByDisplayValue('解释一下')).toBeTruthy()
    expect(createSession).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('发送'))
    await screen.findByText('请核对分母。')
    expect(send).toHaveBeenCalledOnce()
    expect(send.mock.calls[0][2]?.appContext?.data).toEqual({text:'选中的原文'})
    expect(createSession).toHaveBeenCalledOnce()
    expect(screen.queryByText('简报审读示例')).toBeNull()
    fireEvent.click(screen.getByText('新建'))
    expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('1')
    fireEvent.change(screen.getByRole('combobox'),{target:{value:'0'}})
    expect(screen.getByText('请核对分母。')).toBeTruthy()
  })

  it('supports a direct question without any selected text or sample',async()=>{
    const {props,send}=hostFixture()
    render(<WorkspaceCopilot {...props} open clearQuote={vi.fn()} quote=""/>)
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'一般问题'}})
    fireEvent.click(screen.getByText('发送'))
    await waitFor(()=>expect(send).toHaveBeenCalledOnce())
    expect(send.mock.calls[0][2]?.appContext).toBeNull()
  })

  it('clears active conversation, quote, and scene overrides while keeping other sessions intact',async()=>{
    const {props,send}=hostFixture()
    const clearQuote=vi.fn()
    const registry=new CopilotScenes()
    const refs=['A','B'].map(key=>({key,label:key,data:{id:key}}))
    function scene(index:number):CopilotScene {
      return {id:'grid',revision:String(index),current:refs[index],resolve:key=>refs.find(item=>item.key===key),
        authorize:()=>true,suggestions:[],actions:[],tools:[]}
    }
    const remove=registry.register(scene(0))
    const view=render(<WorkspaceCopilot {...props} open registry={registry} clearQuote={clearQuote} quote="引用片段"/>)

    // Pin item A and move workspace to B, send a message in slot 0
    fireEvent.click(screen.getByRole('button', { name: '展开' }))
    fireEvent.click(screen.getByText('固定'))
    act(()=>{remove();registry.register(scene(1))})
    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'第一条提问'}})
    fireEvent.click(screen.getByText('发送'))
    await screen.findByText('请核对分母。')

    // Create slot 1 and send a message there, then switch back to slot 0 and clear slot 0
    fireEvent.click(screen.getByText('新建'))
    const slot1Input=screen.getAllByPlaceholderText(/直接提问/)[1]
    const slot1Send=screen.getAllByText('发送')[1]
    fireEvent.change(slot1Input,{target:{value:'二号会话提问'}})
    fireEvent.click(slot1Send)
    await waitFor(()=>expect(send).toHaveBeenCalledTimes(2))

    fireEvent.change(screen.getByRole('combobox'),{target:{value:'0'}})
    const slot0=view.container.querySelectorAll('section.workspace-ask')[0]
    expect(slot0.textContent).toContain('第一条提问')
    expect(slot0.textContent).toContain('已固定上下文')

    fireEvent.click(screen.getByRole('button',{name:'清空副驾对话'}))
    expect(clearQuote).toHaveBeenCalledOnce()
    const clearedSlot0=view.container.querySelectorAll('section.workspace-ask')[0]
    expect(clearedSlot0.textContent).not.toContain('第一条提问')
    expect(clearedSlot0.textContent).toContain('已对接当前上下文')
    expect(screen.queryByText('查看完整会话')).toBeNull()

    // Rerender without quote, verify slot 1 still retains its own session
    view.rerender(<WorkspaceCopilot {...props} open registry={registry} clearQuote={clearQuote} quote=""/>)
    fireEvent.change(screen.getByRole('combobox'),{target:{value:'1'}})
    expect(screen.getByText('查看完整会话')).toBeTruthy()
  })

  it('hides debug drawer by default, toggles it via 接入调试, and renders 5-state badges for receipts and expired offers',async()=>{
    const {props,send}=hostFixture()
    const registry=new CopilotScenes()
    const current={key:'a',label:'模型 A',data:{}}
    const makeScene=(revision:string):CopilotScene=>({
      id:'model',revision,current,resolve:()=>current,authorize:()=>true,
      suggestions:[],actions:[{id:'open',label:'打开模型',permission:'navigate',run:()=>'已打开模型 A'}],tools:[],
    })
    const remove=registry.register(makeScene('1'))
    send.mockImplementation(async(_id,_text,options)=>{
      const actions=options?.appContext?.data.actions as {token:string}[]
      return {attempt_id:'attempt_one',answer:'已过期\n[[capstone:'+actions[0].token+']]'}
    })

    render(<WorkspaceCopilot {...props} open registry={registry} clearQuote={vi.fn()} quote=""/>)
    expect(screen.queryByText(/下次提问附带的应用上下文/)).toBeNull()
    fireEvent.click(screen.getByRole('button',{name:'接入调试'}))
    expect(screen.getByText(/下次提问附带的应用上下文/)).toBeTruthy()

    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'测试操作'}})
    fireEvent.click(screen.getByText('发送'))
    await screen.findByText('确认打开模型')
    act(()=>{remove();registry.register(makeScene('2'))})
    const expired=await screen.findByText('原操作已失效，请重新选择。')
    expect(expired.className).toContain('sg-badge--gap')

    fireEvent.click(screen.getByRole('button', { name: '展开' }))
    fireEvent.click(screen.getByText('打开模型'))
    const status=await screen.findByRole('status')
    expect(status.className).toContain('sg-badge--verified')
  })

  it('collapses scene cards and quick-action chips by default while keeping summary, handoff, receipts, and quote actions available',async()=>{
    const {props,send}=hostFixture()
    const registry=new CopilotScenes()
    const current={key:'art_1',label:'长文档 · demo-dialog.md (草稿 rev 1)',data:{artifact_id:'art_1'}}
    registry.register({
      id:'artifact-editor',
      revision:'1',
      current,
      resolve:()=>current,
      authorize:()=>true,
      picker:<select aria-label="切换副驾聚焦制品"><option value="art_1">demo-dialog.md</option></select>,
      suggestions:[
        {id:'polish-layout',label:'优化排版与结构',prompt:'优化排版'},
      ],
      actions:[
        {id:'create-artifact',label:'在当前会话新建制品',permission:'write',run:()=>'已新建演示稿'},
        {id:'escalate-main-thread',label:'转交主会话重算/补数',permission:'read',input:'confirmed-draft',run:()=>'已转交主会话'},
      ],
      tools:[],
    })
    send.mockResolvedValue({attempt_id:'attempt_one',answer:'建议先核对第 2 节口径。'})
    const clearQuote=vi.fn()
    const view=render(<WorkspaceCopilot {...props} open registry={registry} clearQuote={clearQuote} quote=""/>)

    const toggle=screen.getByRole('button',{name:'展开'})
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(screen.getByText('已对接当前上下文')).toBeTruthy()
    expect(screen.getByText('长文档 · demo-dialog.md (草稿 rev 1)')).toBeTruthy()
    expect(screen.queryByLabelText('切换副驾聚焦制品')).toBeNull()
    expect(screen.queryByText('在当前会话新建制品')).toBeNull()
    expect(screen.queryByText('优化排版与结构')).toBeNull()

    // Expand context drawer and verify cards + quick actions become visible, then trigger an action receipt
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByLabelText('切换副驾聚焦制品')).toBeTruthy()
    expect(screen.getByText('在当前会话新建制品')).toBeTruthy()
    expect(screen.getByText('优化排版与结构')).toBeTruthy()
    fireEvent.click(screen.getByText('在当前会话新建制品'))
    expect((await screen.findByRole('status')).textContent).toBe('已新建演示稿')

    // Collapse again: receipt stays visible; assistant message handoff draft composer stays accessible
    fireEvent.click(screen.getByRole('button',{name:'收起'}))
    expect(screen.queryByLabelText('切换副驾聚焦制品')).toBeNull()
    expect(screen.queryByText('优化排版与结构')).toBeNull()
    expect(screen.getByRole('status').textContent).toBe('已新建演示稿')

    fireEvent.change(screen.getByPlaceholderText(/直接提问/),{target:{value:'怎么修改？'}})
    fireEvent.click(screen.getByText('发送'))
    const handoffBtn=await screen.findByText('编辑后转交主会话')
    fireEvent.click(handoffBtn)
    expect((screen.getByLabelText(/补充指令 · 仅追加到主会话草稿/) as HTMLTextAreaElement).value).toBe('建议先核对第 2 节口径。')

    // When quote is active, quote quick actions remain visible even with context collapsed
    view.rerender(<WorkspaceCopilot {...props} open registry={registry} clearQuote={clearQuote} quote="选中段落原文"/>)
    expect(screen.getByText('解释选段')).toBeTruthy()
    expect(screen.getByText('检查依据')).toBeTruthy()
  })

  it('resizes the dock separator via keyboard arrows and double-click reset',()=>{
    const {props}=hostFixture()
    const onResize=vi.fn()
    const onResetWidth=vi.fn()
    render(<WorkspaceCopilot {...props} open clearQuote={vi.fn()} quote="" width={420} onResize={onResize} onResetWidth={onResetWidth}/>)
    const sep=screen.getByRole('separator',{name:'调整副驾宽度'})
    fireEvent.keyDown(sep,{key:'ArrowLeft'})
    expect(onResize).toHaveBeenCalledWith(436)
    fireEvent.keyDown(sep,{key:'ArrowRight'})
    expect(onResize).toHaveBeenCalledWith(404)
    fireEvent.doubleClick(sep)
    expect(onResetWidth).toHaveBeenCalledOnce()
  })
})

describe('brief review host',()=>{
  it('freezes the selected paragraphs, observes completion and keeps notes local',async()=>{
    const {props,page,createSession,send}=setup()
    expect(createSession).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('开始审读'))
    await screen.findByText('会话已连接')
    fireEvent.click(screen.getByText('核对数字'))
    expect(screen.getByDisplayValue(/请逐项核对/)).toBeTruthy()
    expect(send).not.toHaveBeenCalled()
    expect(createSession).toHaveBeenCalledWith({session_type:'general-chat'})
    expect(screen.getByLabelText('第 3 段').hasAttribute('disabled')).toBe(true)
    fireEvent.click(screen.getByText('发送'))
    fireEvent.click(await screen.findByText('摘入笔记'))
    const context=send.mock.calls[0][2]?.appContext
    expect(context?.data.paragraphs).toMatchObject([{number:1},{number:2}])
    expect(JSON.stringify(context)).not.toContain('跨组')
    expect(screen.getByDisplayValue(/请核对分母/)).toBeTruthy()
    fireEvent.click(screen.getByText('接入调试'))
    expect(screen.getByText(/已完成 · completed/)).toBeTruthy()
    fireEvent.click(screen.getByText('在主工作台查看会话'))
    expect(props.onOpenSession).toHaveBeenCalledWith('thr_review')
    expect(props.onClose).toHaveBeenCalledOnce()
    page.rerender(<BriefReview {...props}/>)
    fireEvent.click(screen.getByText('笔记'))
    expect(screen.getByDisplayValue(/请核对分母/)).toBeTruthy()
    expect(createSession).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByText('重新选段'))
    expect(screen.queryByText('发送')).toBeNull()
    expect(screen.getByLabelText('第 3 段').hasAttribute('disabled')).toBe(false)
  })
  it('rejects empty and oversized contexts before creating a session',()=>{
    const {createSession}=setup()
    fireEvent.click(screen.getByLabelText('第 1 段'))
    fireEvent.click(screen.getByLabelText('第 2 段'))
    expect(screen.getByText('开始审读').hasAttribute('disabled')).toBe(true)
    fireEvent.click(screen.getByText('粘贴我的简报'))
    fireEvent.change(screen.getByLabelText('简报正文'),{target:{value:'字'.repeat(6000)+'\n第二段'}})
    fireEvent.click(screen.getByText('使用这份简报'))
    expect(screen.getByText(/超过 16 KiB/)).toBeTruthy()
    fireEvent.click(screen.getByText('开始审读'))
    expect(createSession).not.toHaveBeenCalled()
    fireEvent.click(screen.getByLabelText('第 1 段'))
    fireEvent.click(screen.getByLabelText('第 2 段'))
    expect(screen.getByText('开始审读').hasAttribute('disabled')).toBe(false)
  })
  it('preserves the selection if creation is uncertain and does not retry automatically',async()=>{
    const {createSession,props}=setup()
    createSession.mockRejectedValueOnce(new Error('lost response'))
    fireEvent.click(screen.getByLabelText('第 3 段'))
    fireEvent.click(screen.getByText('开始审读'))
    await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('选段已保留'))
    expect(screen.getByText('已选 3 / 3 段')).toBeTruthy()
    expect(createSession).toHaveBeenCalledOnce()
    expect(props.onCreated).not.toHaveBeenCalled()
  })
})
