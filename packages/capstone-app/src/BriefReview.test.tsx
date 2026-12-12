import {afterEach,describe,it,expect,vi} from 'vitest'
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import BriefReview from './BriefReview'
import WorkspaceCopilot from './WorkspaceCopilot'
import {CapstoneCopilotClient} from './copilot'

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
    fireEvent.click(screen.getByText('简报审读示例'))
    expect(screen.getByText('开始审读')).toBeTruthy()
    fireEvent.click(screen.getByText('随手问'))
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
