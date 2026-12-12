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
