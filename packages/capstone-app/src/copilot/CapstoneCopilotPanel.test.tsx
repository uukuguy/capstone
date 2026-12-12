import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { CapstoneCopilotPanel } from './CapstoneCopilotPanel'
import { CapstoneCopilotClient } from './copilotClient'
import { resetAuthSession, setAuthSession } from '../threadAccess'
import type { CapstoneActionProposal, VerifiedGatewayCallTrace } from './types'

afterEach(() => {
  cleanup()
  resetAuthSession()
  vi.restoreAllMocks()
})

const PENDING_PROPOSAL: CapstoneActionProposal = {
  schema: 'capstone-action-proposal/1',
  proposal_id: 'prop_abcd1234',
  action_type: 'update_draft_scope',
  title: 'Apply draft scope for station S1',
  summary: 'Date range 2026-07-01..2026-07-31',
  payload: { station_ids: ['S1'], date_start: '2026-07-01', date_end: '2026-07-31' },
  provenance_refs: ['call_1'],
  requires_confirmation: true,
  status: 'pending',
}

const VERIFIED_TRACE: VerifiedGatewayCallTrace = {
  tool_call_id: 'call_ro_1',
  attempt_id: 'attempt_one',
  registered_tool_name: 'gw_query',
  tool_name: 'query_table',
  read_only_verified: true,
  status: 'ok',
  reused: false,
  connection_id: 'conn-1',
  instance_id: 'inst-1',
  catalog_revision: 'cat-1',
  tool_contract_revision: 'rev-1',
  arguments: { table: 'GEN_TABLE' },
  arguments_sha256: 'a'.repeat(64),
  output_sha256: 'b'.repeat(64),
  observed_at: '2026-12-10T00:00:00Z',
}

describe('CapstoneCopilotPanel', () => {
  it('negotiates Thread v2 when restoring traces and reading or resolving proposals', async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const version = new Headers(init?.headers).get('Capstone-Thread-Version')
      if (version !== '2') return Response.json({error:'protocol_upgrade_required'}, {status:409})
      return Response.json({items:[], proposal:{...PENDING_PROPOSAL, status:'applying'}})
    })
    const client = new CapstoneCopilotClient({fetchImpl:fetcher as typeof fetch})
    await client.fetchGatewayCalls('thr_case_1')
    await client.fetchGatewayCalls('thr_case_1', {attemptId:'attempt_one'})
    await client.fetchProposals('thr_case_1')
    await client.resolveProposal('thr_case_1', PENDING_PROPOSAL.proposal_id, 'applying')
    expect(fetcher).toHaveBeenCalledTimes(4)
  })

  it('uses account cookies and CSRF protection for proposal resolution', async () => {
    setAuthSession({mode:'account',authenticated:true,bootstrapRequired:false,authProviders:[],user:null})
    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({proposal:{...PENDING_PROPOSAL,status:'applying'}}))
    const client = new CapstoneCopilotClient({apiBaseUrl:'https://example.test',fetchImpl:fetcher as typeof fetch})
    await client.resolveProposal('thr_case_1','prop_abcd1234','applying')
    expect(fetcher.mock.calls[0][1]).toMatchObject({credentials:'include',headers:{'X-Capstone-CSRF':'1'}})
  })

  it('does not infer a reservation from another user after an access denial', async () => {
    const fetcher = vi.fn(async () => Response.json({error:'denied'}, {status:403}))
    const client = new CapstoneCopilotClient({fetchImpl:fetcher as typeof fetch})
    await expect(client.resolveProposal('thr_case_1', PENDING_PROPOSAL.proposal_id, 'applying')).rejects.toThrow()
    expect(fetcher).toHaveBeenCalledTimes(1)
  })

  it('stops reconnecting after an authentication failure', async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL) =>
      Response.json({message:'expired'}, {status:401,headers:{'Capstone-Thread-Version':'2'}}))
    const client = new CapstoneCopilotClient({fetchImpl:fetcher as typeof fetch})
    await expect(client.followAttempt('thr_case_1',0,'attempt_one')).rejects.toThrow()
    expect(fetcher).toHaveBeenCalledTimes(1)
  })

  it('cancels a pending event stream when switching away', async () => {
    let signal: AbortSignal | null | undefined
    const fetcher = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      signal = init?.signal
      return await new Promise<Response>((_resolve, reject) =>
        init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted','AbortError')), {once:true}))
    })
    const controller = new AbortController()
    const promise = new CapstoneCopilotClient({fetchImpl:fetcher as typeof fetch})
      .followAttempt('thr_case_1',2,'attempt_one',{signal:controller.signal})
    controller.abort()
    await expect(promise).rejects.toMatchObject({name:'AbortError'})
    expect(signal?.aborted).toBe(true)
    expect(fetcher).toHaveBeenCalledTimes(1)
  })
  it('resumes the current attempt from the saved cursor without repeating its prior text', async () => {
    const host = vi.fn()
    const event = (seq: number, event_type: string, payload: object) => ({event_id:`evt_${seq}`,event_seq:seq,event_type,event_version:1,thread_id:'thr_case_1',run_id:'run_one',attempt_id:'attempt_one',occurred_at:'2026-12-10T00:00:00Z',visibility:'public',payload})
    const streamUrls: string[] = []
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const headers = {'Capstone-Thread-Version':'2'}
      if (url.includes('/proposals?') || url.includes('/gateway-calls')) return Response.json({items: []}, {headers})
      if (url.includes('/events/stream')) {
        streamUrls.push(url)
        const events = streamUrls.length === 1
          ? [event(2,'assistant_text_delta',{text:'past'})]
          : [event(2,'assistant_text_delta',{text:'past'}),
            {...event(3,'attempt_completed',{answer:'private'}),visibility:'diagnostic'},
            event(4,'assistant_text_delta',{text:' next'}),event(5,'attempt_completed',{answer:'past next'})]
        return new Response(events.map(value => `data: ${JSON.stringify(value)}\n\n`).join(''), {headers:{...headers,'content-type':'text/event-stream'}})
      }
      if (url.includes('/events?')) return Response.json({
        schema:'capstone-thread-events/1',thread_id:'thr_case_1',after_event_seq:0,next_event_seq:2,has_more:false,
        events:[event(1,'command_accepted',{kind:'send_auto',payload:{text:'hello'}}),event(2,'assistant_text_delta',{text:'past'})],
      }, {headers})
      return Response.json({schema:'capstone-thread-snapshot/2',thread_id:'thr_case_1',run:{run_id:'run_one',state:'open'},active_model_context:null,active_grid_page_id:null,current_attempt:{turn_id:'turn_one',attempt_id:'attempt_one',phase:'running',target_model_context_id:null,runtime_mode:'capstone',work_id:null},last_event_seq:2,base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]}, {headers})
    })
    render(<CapstoneCopilotPanel threadId="thr_case_1" onHostEvent={host} clientConfig={{fetchImpl:fetcher as typeof fetch}} />)
    expect(await screen.findByText('past next')).toBeTruthy()
    expect(host.mock.calls.map(([event]) => event.type)).toEqual(['history_loaded','resumed','completed'])
    expect(host.mock.calls[2][0]).toMatchObject({attemptId:'attempt_one',threadId:'thr_case_1'})
    expect(streamUrls).toHaveLength(2)
    expect(streamUrls.every(url => url.includes('after=2'))).toBe(true)
  })
  it.each([
    ['thr_case_1', 'work_missing', 'Selected work is unavailable'],
    ['thr_other', undefined, 'Snapshot thread identity mismatch'],
  ] as const)('stops before history or submission for snapshot %s and target %s', async (thread_id, workTargetId, error) => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL) => Response.json({
      schema:'capstone-thread-snapshot/2', thread_id, run:{run_id:'run_one',state:'open'},
      active_model_context:null, active_grid_page_id:null, current_attempt:null, last_event_seq:0,
      base_event_seq:0, minimum_protocol_version:2, selected_model_context_id:null, task_context:null, works:[],
    }, {headers:{'Capstone-Thread-Version':'2'}}))
    const client = new CapstoneCopilotClient({fetchImpl:fetcher, workTargetId})
    await expect(client.readMessages('thr_case_1')).rejects.toThrow(error)
    await expect(client.sendTurn('thr_case_1', 'hello')).rejects.toThrow(error)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
  it.each(['history', 'receipt', 'stream'])('rejects a different run in the %s without reconnecting', async stage => {
    const headers = {'Capstone-Thread-Version':'2'}
    const event = {event_id:'evt_1',event_seq:1,event_type:'attempt_completed',event_version:1,
      thread_id:'thr_case_1',run_id:'run_other',attempt_id:'attempt_one',occurred_at:'2026-12-10T00:00:00Z',
      visibility:'public',payload:{answer:'other answer'}}
    const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/events/stream')) return new Response(`data: ${JSON.stringify(event)}\n\n`,
        {headers:{...headers,'content-type':'text/event-stream'}})
      if (url.includes('/events?')) return Response.json({schema:'capstone-thread-events/1',
        thread_id:event.thread_id,after_event_seq:0,next_event_seq:1,has_more:false,events:[event]}, {headers})
      if (url.endsWith('/commands')) {
        const {thread_id,command_id,idempotency_key} = JSON.parse(String(init?.body))
        return Response.json({schema:'capstone-command-receipt/1',thread_id,command_id,idempotency_key,
          run_id:stage === 'receipt' ? 'run_other' : 'run_one',status:'accepted',target:{attempt_id:'attempt_one'}}, {headers})
      }
      return Response.json({schema:'capstone-thread-snapshot/2',thread_id:event.thread_id,run:{run_id:'run_one',state:'open'},
        active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:stage === 'history' ? 1 : 0,
        base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]}, {headers})
    })
    const client = new CapstoneCopilotClient({fetchImpl:fetcher})
    const onEvent = vi.fn()
    const result = stage === 'history' ? client.readMessages(event.thread_id) : client.sendTurn(event.thread_id,'hello',{onEvent})
    await expect(result).rejects.toThrow(/identity mismatch/)
    expect(onEvent).not.toHaveBeenCalled()
    expect(fetcher).toHaveBeenCalledTimes(stage === 'stream' ? 3 : 2)
  })
  it('keeps task-only history out of a new conversation and allows an explicit task', async () => {
    const thread_id = 'thr_case_1', work_id = 'work_one'
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const body = String(input).includes('/events?') ? {
        schema:'capstone-thread-events/1',thread_id,after_event_seq:0,next_event_seq:1,has_more:false,
        events:[{event_id:'evt_1',event_seq:1,event_type:'command_accepted',event_version:1,thread_id,
          run_id:'run_one',attempt_id:'attempt_one',occurred_at:'2026-12-10T00:00:00Z',visibility:'public',
          payload:{work_id,kind:'send_auto',payload:{text:'task input'}}}],
      } : {schema:'capstone-thread-snapshot/2',thread_id,run:{run_id:'run_one',state:'open'},
        active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:1,base_event_seq:0,
        minimum_protocol_version:2,selected_model_context_id:null,task_context:null,
        works:[{work_id,goal:'task',goal_revision:1,revision:1,status:'ready',blocked_reason:null,messages:['task input'],
          task_context:{binding:{thread_id,work_id},goal_revision:1,model_contexts:[],resource_refs:[]}}]}
      return Response.json(body,{headers:{'Capstone-Thread-Version':'2'}})
    })
    const client = new CapstoneCopilotClient({fetchImpl:fetcher})
    expect(await client.readMessages(thread_id)).toEqual([])
    expect(fetcher).toHaveBeenCalledTimes(1)
    const selected = new CapstoneCopilotClient({fetchImpl:fetcher,workTargetId:work_id})
    expect((await selected.readMessages(thread_id))[0].content).toBe('task input')
  })
  it('restores an admitted conversation and the final answer from history', async () => {
    const event = (seq: number, event_type: string, payload: object) => ({event_id:`evt_${seq}`,event_seq:seq,event_type,event_version:1,thread_id:'thr_case_1',run_id:'run_one',attempt_id:'attempt_one',occurred_at:'2026-12-10T00:00:00Z',visibility:'public',payload})
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const body = url.includes('/events?') ? {
        schema:'capstone-thread-events/1',thread_id:'thr_case_1',after_event_seq:0,next_event_seq:3,has_more:false,
        events:[event(1,'command_accepted',{kind:'send_auto',payload:{text:'hello'}}),event(2,'assistant_text_delta',{text:'draft'}),event(3,'attempt_completed',{answer:'final'})],
      } : {schema:'capstone-thread-snapshot/2',thread_id:'thr_case_1',run:{run_id:'run_one',state:'open'},active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:3,base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]}
      return Response.json(body,{headers:{'Capstone-Thread-Version':'2'}})
    })
    const messages = await new CapstoneCopilotClient({fetchImpl:fetcher as typeof fetch}).readMessages('thr_case_1')
    expect(messages.map(message => [message.role,message.content])).toEqual([['user','hello'],['assistant','final']])
  })
  it('does not allow solidification when the selected attempt has an incomplete trace', async () => {
    const onDistill = vi.fn()
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/gateway-calls')) return Response.json({
        items: [VERIFIED_TRACE], through_event_seq: 10, has_more: false,
        complete: !url.includes('attempt_id='), limitations: url.includes('attempt_id=') ? ['trace_truncated'] : [],
      })
      return Response.json({items: []})
    })
    render(<CapstoneCopilotPanel threadId="thr_case_1" clientConfig={{fetchImpl: fetchMock as typeof fetch}} onDistill={onDistill} />)
    await screen.findByRole('combobox')
    fireEvent.change(screen.getByRole('combobox'), {target:{value:'attempt_one'}})
    expect(await screen.findByText('Call trace is incomplete')).toBeTruthy()
    expect((screen.getByText('Solidify Verified Calls') as HTMLButtonElement).disabled).toBe(true)
    expect(onDistill).not.toHaveBeenCalled()
  })
  it('customizes the panel and lets the host prepare a draft without sending it', async () => {
    const fetchImpl = vi.fn(async (input: RequestInfo | URL) =>
      Response.json(String(input).endsWith('/thr_host')
        ? {schema:'capstone-thread-snapshot/2',thread_id:'thr_host',run:{run_id:'run_one',state:'open'},
          active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:0,
          base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]}
        : {items:[]}, {headers:{'Capstone-Thread-Version':'2'}}))
    const host = vi.fn()
    const close = vi.fn()
    const props = {threadId:'thr_host',clientConfig:{fetchImpl},className:'host-theme',
      headerActions:<button onClick={close}>收起</button>,emptyState:<p>选择一个对象</p>,
      labels:{send:'发送'},quickActions:[{id:'draft',label:'起草',prompt:'检查所选对象',behavior:'draft' as const}]}
    const page = render(<CapstoneCopilotPanel {...props} onHostEvent={host}/>)
    await waitFor(() => expect(host).toHaveBeenCalledTimes(1))
    expect(screen.getByRole('complementary').classList.contains('host-theme')).toBe(true)
    expect(screen.getByText('选择一个对象')).toBeTruthy()
    fireEvent.click(screen.getByText('收起'))
    expect(close).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByText('起草'))
    expect(document.activeElement).toBe(screen.getByRole('textbox'))
    expect(screen.getByDisplayValue('检查所选对象')).toBeTruthy()
    expect(screen.getByText('发送')).toBeTruthy()
    page.rerender(<CapstoneCopilotPanel {...props} onHostEvent={vi.fn()}/>)
    expect(fetchImpl.mock.calls.every(([url]) => !String(url).includes('/commands'))).toBe(true)
    expect(fetchImpl).toHaveBeenCalledTimes(3)
    page.rerender(<CapstoneCopilotPanel {...props} threadId={null}/>)
    expect(screen.queryByDisplayValue('检查所选对象')).toBeNull()
  })

  it('submits app_context + work_mode, resolves proposals, and triggers distill callback', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const host = vi.fn(event => {
      if (event.type === 'sending') throw new Error('observer failed')
      if (event.type === 'accepted') return Promise.reject(new Error('async observer failed'))
    })
    const commandBodies: string[] = []
    let lost = true
    let acceptedCommand = ''
    let committed = false
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/proposals?')) {
        return new Response(JSON.stringify({ items: [committed ? {...PENDING_PROPOSAL, status:'applied'} : PENDING_PROPOSAL] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.includes('/gateway-calls')) {
        const selected = url.includes('attempt_id=')
        const second = url.includes('cursor=')
        return new Response(JSON.stringify({ items: second ? [{...VERIFIED_TRACE, tool_call_id:'call_ro_2'}] : [VERIFIED_TRACE], through_event_seq: 1, has_more: selected && !second, next_cursor: selected && !second ? 'page2' : null, complete: !selected || second, limitations: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.endsWith('/proposals/prop_abcd1234/resolve')) {
        if (JSON.parse(String(init?.body)).status === 'applied') {
          committed = true
          throw new TypeError('lost acknowledgment after commit')
        }
        return new Response(
          JSON.stringify({ proposal: { ...PENDING_PROPOSAL, status: JSON.parse(String(init?.body)).status } }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (url.endsWith('/thr_case_1')) {
        return Response.json({schema:'capstone-thread-snapshot/2',thread_id:'thr_case_1',run:{run_id:'run_one',state:'open'},active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:0,base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]})
      }
      if (url.endsWith('/commands')) {
        commandBodies.push(String(init?.body))
        const sent = JSON.parse(String(init?.body))
        acceptedCommand = sent.command_id
        expect(sent.payload.work_mode).toBe('aligned')
        expect(sent.payload.app_context.source).toBe('host-workbench')
        expect(sent.payload.app_context.data.active_id).toBe('case-1')
        if (lost) { lost = false; throw new TypeError('response lost') }
        return Response.json({schema:'capstone-command-receipt/1',thread_id:sent.thread_id,command_id:sent.command_id,idempotency_key:sent.idempotency_key,status:'accepted',target:{}})
      }
      if (url.includes('/events/stream')) {
        const event = (seq: number, event_type: string, payload: object) => ({event_id:`evt_${seq}`,event_seq:seq,event_type,event_version:1,thread_id:'thr_case_1',run_id:'run_one',attempt_id:'attempt_one',occurred_at:'2026-12-10T00:00:00Z',visibility:'public',payload})
        return new Response([event(1,'command_accepted',{command_id:acceptedCommand}),event(2,'assistant_text_delta',{text:'Checked station S1 safely.'}),event(3,'attempt_completed',{})].map(value => `data: ${JSON.stringify(value)}\n\n`).join(''),{headers:{'content-type':'text/event-stream'}})
      }
      return new Response('{}', { status: 404 })
    })

    const onApplyProposal = vi.fn()
    const onDistill = vi.fn()

    render(
      <CapstoneCopilotPanel
        threadId="thr_case_1"
        clientConfig={{ apiBaseUrl: 'http://host.local', fetchImpl: (async (...args: Parameters<typeof fetch>) => { const response = await fetchMock(...args); response.headers.set("Capstone-Thread-Version", "2"); return response }) as typeof fetch }}
        appContext={{ source: 'host-workbench', summary: 'Case 1 active', data: { active_id: 'case-1' } }}
        onHostEvent={host}
        renderMessageContent={message => <strong data-testid={message.role}>{message.content}</strong>}
        workMode="aligned"
        onApplyProposal={onApplyProposal}
        onDistill={onDistill}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('Apply draft scope for station S1')).toBeTruthy()
      expect(screen.getByText('Solidify Verified Calls')).toBeTruthy()
    })

    fireEvent.change(screen.getByRole('combobox'), {target:{value:'attempt_one'}})
    await screen.findByText('query_table (call_ro_1)')
    expect(screen.getByText('query_table (call_ro_2)')).toBeTruthy()
    fireEvent.click(screen.getByRole('checkbox', {name:'query_table (call_ro_1)'}))
    fireEvent.click(screen.getByText('Solidify Verified Calls'))
    expect(onDistill).toHaveBeenCalledWith([VERIFIED_TRACE])

    fireEvent.click(screen.getByText('Apply'))
    fireEvent.click(screen.getByText('Apply'))
    await waitFor(() => {
      expect(onApplyProposal).toHaveBeenCalledWith({...PENDING_PROPOSAL, status:'applying'}, `thr_case_1:${PENDING_PROPOSAL.proposal_id}`)
      expect(onApplyProposal).toHaveBeenCalledTimes(1)
      expect(screen.queryByText('Apply draft scope for station S1')).toBeNull()
    })

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Check missing log' } })
    fireEvent.click(screen.getByText('Send'))
    await waitFor(() => {
      expect(screen.getByText('Checked station S1 safely.')).toBeTruthy()
    })
    expect(commandBodies).toHaveLength(2)
    expect(commandBodies[0]).toBe(commandBodies[1])
    expect(screen.getByTestId('assistant').textContent).toBe('Checked station S1 safely.')
    const events = host.mock.calls.map(([event]) => event)
    expect(events.map(event => event.type)).toEqual(['history_loaded','sending','accepted','completed'])
    expect(events[2].commandId).toBe(acceptedCommand)
    expect(events[3]).toEqual({schema:'capstone-copilot-event/1',type:'completed',threadId:'thr_case_1',
      messageId:events[1].messageId,attemptId:'attempt_one'})
    expect(warn).toHaveBeenCalledTimes(2)
  })

  it.each(['stop', 'reject'])('reports %s without claiming backend cancellation or completion', async action => {
    const host = vi.fn()
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = {'Capstone-Thread-Version':'2'}
      if (url.endsWith('/commands')) {
        if (action === 'reject') return Response.json({}, {status:403,headers})
        return new Promise<Response>((_,reject) => init?.signal?.addEventListener('abort',
          () => reject(new DOMException('Aborted','AbortError'))))
      }
      return Response.json(url.endsWith('/thr_host')
        ? {schema:'capstone-thread-snapshot/2',thread_id:'thr_host',run:{run_id:'run_one',state:'open'},
          active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:0,
          base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]}
        : {items:[]}, {headers})
    })
    render(<CapstoneCopilotPanel threadId="thr_host" clientConfig={{fetchImpl}} onHostEvent={host}
      labels={{stop:'停止接收'}} quickActions={[{id:'query',label:'查询',prompt:'private input'}]}/>)
    await waitFor(() => expect(host).toHaveBeenCalledTimes(1))
    fireEvent.click(screen.getByText('查询'))
    await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => String(url).endsWith('/commands'))).toBe(true))
    if (action === 'stop') fireEvent.click(screen.getByText('停止接收'))
    await waitFor(() => expect(host.mock.calls.map(([event]) => event.type)).toEqual([
      'history_loaded','sending',action === 'stop' ? 'detached' : 'failed',
    ]))
    expect(JSON.stringify(host.mock.calls)).not.toContain('private input')
  })

  it('aborts in-flight stream and clears stale state immediately on threadId switch', async () => {
    const host = vi.fn()
    let capturedSignal: AbortSignal | undefined
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/thr_a/commands')) {
        capturedSignal = init?.signal ?? undefined
        return await new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            reject(new DOMException('Aborted', 'AbortError'))
          })
        })
      }
      if (url.endsWith('/thr_a')) return Response.json({schema:'capstone-thread-snapshot/2',thread_id:'thr_a',run:{run_id:'run_a',state:'open'},active_model_context:null,active_grid_page_id:null,current_attempt:null,last_event_seq:0,base_event_seq:0,minimum_protocol_version:2,selected_model_context_id:null,task_context:null,works:[]})
      if (url.includes('/proposals') || url.includes('/gateway-calls')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response('{}', { status: 404 })
    })

    function Harness() {
      const [tid, setTid] = useState('thr_a')
      return (
        <div>
          <button type="button" onClick={() => setTid('thr_b')}>
            SwitchToB
          </button>
          <CapstoneCopilotPanel
            threadId={tid}
            onHostEvent={host}
            clientConfig={{ apiBaseUrl: 'http://host.local', fetchImpl: (async (...args: Parameters<typeof fetch>) => { const response = await fetchMock(...args); response.headers.set("Capstone-Thread-Version", "2"); return response }) as typeof fetch }}
          />
        </div>
      )
    }

    render(<Harness />)

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Prompt for Case A' } })
    fireEvent.click(screen.getByText('Send'))
    await waitFor(() => {
      expect(capturedSignal).toBeDefined()
      expect(screen.getByText('Prompt for Case A')).toBeTruthy()
    })

    fireEvent.click(screen.getByText('SwitchToB'))
    expect(capturedSignal?.aborted).toBe(true)
    await waitFor(() => {
      expect(screen.queryByText('Prompt for Case A')).toBeNull()
      expect(host.mock.calls.some(([event]) => event.threadId === 'thr_b' && event.type === 'history_failed')).toBe(true)
      expect(host.mock.calls.some(([event]) => ['detached','completed','failed'].includes(event.type))).toBe(false)
    })
  })

  it('submits on Enter, skips Shift+Enter and IME composition, and supports hideHeader with Stop in composer', async () => {
    let abortSignal: AbortSignal | undefined
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = { 'Capstone-Thread-Version': '2', 'Content-Type': 'application/json' }
      if (url.endsWith('/commands')) {
        abortSignal = init?.signal ?? undefined
        return await new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true }),
        )
      }
      if (url.includes('/events?') || url.includes('/proposals') || url.includes('/gateway-calls')) {
        return new Response(JSON.stringify({ items: [], events: [], after_event_seq: 0, next_event_seq: 0, has_more: false }), { headers })
      }
      return new Response(JSON.stringify({
        schema: 'capstone-thread-snapshot/2',
        thread_id: 'thr_enter',
        run: { run_id: 'run_one', state: 'open' },
        active_model_context: null,
        active_grid_page_id: null,
        current_attempt: null,
        last_event_seq: 0,
        base_event_seq: 0,
        minimum_protocol_version: 2,
        selected_model_context_id: null,
        task_context: null,
        works: [],
      }), { headers })
    })

    const { container } = render(
      <CapstoneCopilotPanel
        hideHeader
        threadId="thr_enter"
        labels={{ send: '发送', stop: '停止接收' }}
        clientConfig={{ apiBaseUrl: 'http://host.local', fetchImpl: fetchMock as typeof fetch }}
      />,
    )

    expect(container.querySelector('.capstone-copilot__header')).toBeNull()
    const input = screen.getByRole('textbox')
    fireEvent.change(input, { target: { value: '第一行' } })

    // Shift+Enter does not submit
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/commands'))).toBe(false)

    // IME composition Enter does not submit
    const imeEvent = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    Object.defineProperty(imeEvent, 'isComposing', { value: true })
    fireEvent(input, imeEvent)
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/commands'))).toBe(false)

    // Plain Enter submits and exposes Stop in composer when hideHeader is true
    fireEvent.keyDown(input, { key: 'Enter' })
    const stopBtn = await screen.findByRole('button', { name: '停止接收' })
    expect(stopBtn.closest('.capstone-copilot__composer')).toBeTruthy()
    fireEvent.click(stopBtn)
    await waitFor(() => expect(abortSignal?.aborted).toBe(true))
  })
})
