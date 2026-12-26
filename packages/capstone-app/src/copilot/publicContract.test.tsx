import {afterEach, describe, expect, it, vi} from 'vitest'
import {cleanup, fireEvent, render, screen} from '@testing-library/react'
import {
  CapstoneCopilotClient,
  CapstoneCopilotPanel,
  CopilotScenes,
  actionOffers,
  useCapstoneCopilot,
  type CapstoneAppContext,
  type CapstoneCopilotPanelProps,
  type CopilotHostEvent,
} from './index'
import fixture from './contract-fixtures/thread-v2.json'
import {resetAuthSession} from '../threadAccess'

afterEach(() => { cleanup(); resetAuthSession(); vi.restoreAllMocks() })

// This host only uses the public barrel. These assignments check the source
// interface at compile time and the examples below check its wire behavior.
const context: CapstoneAppContext = {
  source: 'sample-host', summary: 'Selected item', data: {item_id: 'item_1'},
}
const hostProps: CapstoneCopilotPanelProps = {
  threadId: 'thr_contract',
  appContext: context,
  quickActions: [{id:'inspect', label:'Inspect', prompt:'Inspect selected item', behavior:'draft'}],
  onHostEvent: (event: CopilotHostEvent) => { void event.threadId },
  onApplyProposal: async (proposal, operationId) => { void proposal.proposal_id; void operationId },
}

describe('published Copilot source contract', () => {
  it('isolates explicitly configured hosts across direct and Thread transport requests', async () => {
    const requests: {workspace: string|null; csrf: string|null; credentials: RequestCredentials|undefined}[] = []
    const fetchImpl: typeof fetch = async (_input, init) => {
      const headers = new Headers(init?.headers)
      const workspace = headers.get('Capstone-Workspace')
      requests.push({workspace, csrf:headers.get('X-Capstone-CSRF'),credentials:init?.credentials})
      const body = String(_input).includes('/proposals') ? {items:[],has_more:false} : fixture.snapshot
      return Response.json(body,{headers:{'Capstone-Thread-Version':'2','Capstone-Workspace':workspace ?? 'enterprise'}})
    }
    const first = new CapstoneCopilotClient({workspace:'team-a',authMode:'account',fetchImpl,
      headers:{'capstone-workspace':'other','x-capstone-csrf':'wrong'}})
    const second = new CapstoneCopilotClient({workspace:'team-b',authMode:'open',fetchImpl})
    await first.fetchProposals('thr_contract')
    await second.fetchProposals('thr_contract')
    await first.readConversation('thr_contract')
    await second.readConversation('thr_contract')
    expect(requests).toEqual([
      {workspace:'team-a',csrf:'1',credentials:'include'},
      {workspace:'team-b',csrf:null,credentials:'omit'},
      {workspace:'team-a',csrf:'1',credentials:'include'},
      {workspace:'team-b',csrf:null,credentials:'omit'},
    ])
  })

  it('rejects a response scoped to another workspace', async () => {
    const fetchImpl: typeof fetch = async () => Response.json(
      {items:[],has_more:false}, {headers:{'Capstone-Workspace':'other'}})
    await expect(new CapstoneCopilotClient({workspace:'team-a',authMode:'account',fetchImpl})
      .fetchProposals('thr_contract')).rejects.toThrow('Workspace response')
  })

  it('rejects invalid explicit scope before sending a request', () => {
    expect(()=>new CapstoneCopilotClient({workspace:'\u0000'})).toThrow()
    expect(()=>new CapstoneCopilotClient({authMode:'unknown' as 'open'})).toThrow()
  })

  it('reports explicit account expiry without resetting the workspace application', async () => {
    const expired = vi.fn()
    window.addEventListener('capstone-auth-expired',expired)
    try {
      const fetchImpl: typeof fetch = async () => Response.json({error:'expired'}, {status:401})
      await expect(new CapstoneCopilotClient({workspace:'team-a',authMode:'account',fetchImpl})
        .readConversation('thr_contract')).rejects.toThrow()
      expect(expired).not.toHaveBeenCalled()
    } finally {
      window.removeEventListener('capstone-auth-expired',expired)
    }
  })

  it('rejects an unknown snapshot schema before writing a command', async () => {
    const fetchImpl = vi.fn(async () => Response.json(
      {...fixture.snapshot, schema:'capstone-thread-snapshot/99'},
      {headers:{'Capstone-Thread-Version':'2'}},
    ))
    await expect(new CapstoneCopilotClient({fetchImpl}).sendTurn(
      'thr_contract','Inspect selected item',{appContext:context},
    )).rejects.toThrow()
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })

  it('exposes the host entry points from the public barrel', () => {
    expect(CapstoneCopilotClient).toBeTypeOf('function')
    expect(CapstoneCopilotPanel).toBeTypeOf('function')
    expect(useCapstoneCopilot).toBeTypeOf('function')
    expect(CopilotScenes).toBeTypeOf('function')
    expect(actionOffers).toBeTypeOf('function')
  })

  it('supports a host-owned draft action through the public panel export', () => {
    render(<CapstoneCopilotPanel {...hostProps} threadId={null} createThread={async()=> 'thr_contract'} />)
    fireEvent.click(screen.getByRole('button', {name:'Inspect'}))
    expect((screen.getByRole('textbox') as HTMLTextAreaElement).value).toBe('Inspect selected item')
  })

  it('rejects unknown modes from JavaScript clients before reading or sending a turn', async () => {
    const fetchImpl = vi.fn()
    const client = new CapstoneCopilotClient({fetchImpl})
    await expect(client.sendTurn('thr_contract', 'Explain', {workMode:'unknown' as never})).rejects.toThrow('工作模式无效')
    expect(fetchImpl).not.toHaveBeenCalled()
  })

  it.each(['standard', 'aligned', 'answer_only', undefined] as const)('keeps mode %s, identity and context when an acknowledgment is lost', async (workMode) => {
    const commands: {body:string; idempotency:string|null}[] = []
    const onDelta = vi.fn()
    const fetchImpl: typeof fetch = async (input, init) => {
      const path = new URL(String(input), 'https://capstone.example').pathname
      const headers = new Headers(init?.headers)
      expect(headers.get('capstone-thread-version')).toBe('2')
      const responseHeaders = {'Capstone-Thread-Version':'2'}
      if (path.endsWith('/thr_contract')) return Response.json(fixture.snapshot, {headers:responseHeaders})
      if (path.endsWith('/commands')) {
        commands.push({body:String(init?.body), idempotency:headers.get('Idempotency-Key')})
        if (commands.length === 1) throw new TypeError('response lost after acceptance')
        const command = JSON.parse(String(init?.body))
        return Response.json({schema:'capstone-command-receipt/1', thread_id:'thr_contract',
          run_id:'run_contract', command_id:command.command_id, idempotency_key:command.idempotency_key,
          status:'accepted', target:{attempt_id:'attempt_contract'}}, {headers:responseHeaders})
      }
      if (path.endsWith('/events/stream')) {
        const event = (seq:number, type:string, payload:object) => ({
          event_id:`evt_${seq}`,event_seq:seq,event_type:type,event_version:1,
          thread_id:'thr_contract',run_id:'run_contract',attempt_id:'attempt_contract',
          occurred_at:'2026-12-12T00:00:00Z',visibility:'public',payload,
        })
        const events = [event(1,'assistant_text_delta',{text:'Observed data.'}),
          event(2,'attempt_completed',{answer:'Observed data.'})]
        return new Response(events.map(item=>`data: ${JSON.stringify(item)}\n\n`).join(''),
          {headers:{...responseHeaders,'Content-Type':'text/event-stream'}})
      }
      throw new Error(`Unexpected endpoint ${path}`)
    }
    const result = await new CapstoneCopilotClient({fetchImpl}).sendTurn(
      'thr_contract','Inspect selected item',{appContext:context,onDelta,workMode})
    expect(commands).toHaveLength(2)
    expect(commands[1]).toEqual(commands[0])
    const command = JSON.parse(commands[0].body)
    expect(commands[0].idempotency).toBe(command.idempotency_key)
    expect(command.payload.app_context).toEqual({...context,schema:'capstone-app-context/1'})
    expect(command.payload.work_mode).toBe(workMode)
    expect(result).toMatchObject({attempt_id:'attempt_contract',answer:'Observed data.'})
    expect(onDelta).toHaveBeenCalledWith('Observed data.')
  })

  it('reads a lost proposal acknowledgment without replaying the resolution', async () => {
    const requests:string[] = []
    const fetchImpl: typeof fetch = async (input, init) => {
      const url = new URL(String(input), 'https://capstone.example')
      requests.push(`${init?.method ?? 'GET'} ${url.pathname}${url.search}`)
      expect(new Headers(init?.headers).get('capstone-thread-version')).toBe('2')
      if (url.pathname.endsWith('/resolve')) throw new TypeError('acknowledgment lost')
      return Response.json({items:[{...fixture.proposal,status:'applied'}],has_more:false,next_cursor:null})
    }
    const result = await new CapstoneCopilotClient({fetchImpl}).resolveProposal(
      'thr_contract','prop_contract','applied')
    expect(result.status).toBe('applied')
    expect(requests).toEqual([
      'POST /api/v1/threads/thr_contract/proposals/prop_contract/resolve',
      'GET /api/v1/threads/thr_contract/proposals?status=all&after=0',
    ])
  })

  it('does not read proposal state or infer success after access is denied', async () => {
    const fetchImpl = vi.fn<typeof fetch>(async () =>
      Response.json({error:'access denied'}, {status:403}))
    await expect(new CapstoneCopilotClient({fetchImpl}).resolveProposal(
      'thr_contract','prop_contract','applied')).rejects.toThrow('HTTP 403')
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })
})
