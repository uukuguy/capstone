import {applicationCapacity} from './applicationCapacity'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { resetAuthSession, setAuthSession } from './threadAccess'
import { HttpThreadTransport, ThreadTransportError } from './threadHttpTransport'

afterEach(() => {
  resetAuthSession()
})
import { MAX_THREAD_JSON_BYTES } from './networkLimits'
import { sampleDiagramView } from './networkFixture'

const command = {
  schema: 'capstone-command/1' as const, command_id: 'cmd_1', idempotency_key: 'idem_1',
  thread_id: 'thr_demo_39', run_id: 'run_001', kind: 'cancel_live_attempt', expected_event_seq: 7,
  payload: { attempt_id: 'attempt_004a' },
}

describe('HttpThreadTransport', () => {
  it('uses POST for Debug source sync and supports a GET-only host', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('{}', {status: 405}))
      .mockResolvedValueOnce(Response.json({status: 'matched', gateway_revision: 'source-revision'}))
    const transport = new HttpThreadTransport('https://api.example', 'operator', fetcher)
    await expect(transport.debugSourceVersion('thr_demo')).resolves.toBe('当前网关源码 source-revision')
    expect(fetcher.mock.calls.map(([, init]) => init?.method ?? 'GET')).toEqual(['POST', 'GET'])
  })
  it('creates a Debug evidence snapshot with POST and reads a saved snapshot with GET', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('{}'))
      .mockResolvedValueOnce(new Response('{}'))
    const transport = new HttpThreadTransport('https://api.example', 'operator', fetcher)
    await transport.debugEvidence('thr_demo', 'inv_demo')
    await transport.debugEvidence('thr_demo', 'inv_demo', 'snapshot')
    expect(fetcher.mock.calls[0][1]?.method).toBe('POST')
    expect(fetcher.mock.calls[1][1]?.method).toBe('GET')
    expect(fetcher.mock.calls[1][0]).toMatch(/\/evidence\?snapshot_id=snapshot$/)
  })
  it('retains the saved finding when Debug stops before the final answer', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
      status: 'cancelled', finding: {summary: '已核对原回执。'},
    })))
    const transport = new HttpThreadTransport('https://api.example', 'operator', fetcher)
    await expect(transport.watchDebugDiagnosis('thr_demo', 'inv_demo', vi.fn())).rejects.toThrow(
      '诊断已停止。\n\n**已保存的阶段结论**\n\n已核对原回执。',
    )
  })
  it('restores a Debug result with a read and never submits the investigation again', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
      status: 'completed', answer: '已定位异常。',
    })))
    const transport = new HttpThreadTransport('https://api.example', 'operator', fetcher)
    await expect(transport.watchDebugDiagnosis('thr_demo', 'inv_demo', vi.fn())).resolves.toBe('已定位异常。')
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(fetcher.mock.calls[0][0]).toBe('https://api.example/api/v1/threads/thr_demo/debug/investigations/inv_demo/diagnose')
    expect(fetcher.mock.calls[0][1]?.method).toBe('GET')
  })
  it('keeps Debug tool operations visible alongside a published finding and after completion', async () => {
    const progress = [
      {seq: 1, stage: 'tool_started', tool: 'agent_debug_observe', operation: 'source_lines'},
      {seq: 2, stage: 'tool_finished', tool: 'agent_debug_observe', operation: 'source_lines', call_seq: 1, elapsed_ms: 310},
    ]
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({status: 'running', progress, finding: {summary: '已核对证据。'}})))
      .mockResolvedValueOnce(new Response(JSON.stringify({status: 'completed', progress, duration_ms: 1234, answer: '已定位。'})))
    const transport = new HttpThreadTransport('https://api.example', 'operator', fetcher)
    const show = vi.fn()
    await expect(transport.watchDebugDiagnosis('thr_demo', 'inv_demo', show)).resolves.toBe('已定位。')
    const rows = [{id: 1, label: '读取源码行', status: 'completed', elapsedMs: 310}]
    expect(show).toHaveBeenNthCalledWith(1, '已核对证据。', {rows})
    expect(show).toHaveBeenLastCalledWith('诊断已完成', {rows, durationMs: 1234})
  })
  it('opts into Mission records only on compatible Control collection and single-record reads',async()=>{
    const mission={schema:'capstone-control-goal/1',application_kind:'mission',workspace:'enterprise',goal_id:'goal_mission',mission_id:'goal_mission',revision:1,objective_revision:1,objective:'Rough intent',acceptance_criteria:[],max_delegations:8,delegations_admitted:0,deadline_at:'2099-01-01T00:00:00Z',state:'planning',reason:null,acceptance:null,tasks:[],origin:{thread_id:'thr_origin'},plan_revision:1,plan_complete:false,plan_concluded:false}
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async(url)=>new Response(JSON.stringify(new URL(String(url)).pathname.endsWith('/control/goals')?{schema:'capstone-control-goals/1',goals:[mission],next_cursor:null}:mission)))
    const transport=new HttpThreadTransport('https://api.example','operator',fetcher)
    expect((await transport.controlGoals()).goals[0].mission?.missionId).toBe('goal_mission')
    await transport.controlGoals('goal_after')
    await transport.controlGoal('goal_mission')
    const urls=fetcher.mock.calls.map(call=>new URL(String(call[0])))
    expect(urls.map(url=>url.searchParams.get('include_missions'))).toEqual(['true','true','true'])
    expect(urls[1].searchParams.get('after')).toBe('goal_after')
    expect(urls[2].pathname).toBe('/api/v1/control/goals/goal_mission')
  })
  it('reads a fixed Control event prefix with workspace authorization',async()=>{
    const body={schema:'capstone-control-events/1',workspace:'enterprise',goal_id:'goal_a',events:[],
      after_sequence:0,through_sequence:0,next_sequence:0,has_more:false,history_complete:false,first_recorded_goal_revision:null}
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async()=>new Response(JSON.stringify(body)))
    const transport=new HttpThreadTransport('https://api.example','operator',fetcher)
    expect((await transport.controlEvents('goal_a',0,0)).history_complete).toBe(false)
    expect(fetcher.mock.calls[0][0]).toBe('https://api.example/api/v1/control/goals/goal_a/events?after=0&limit=50&through=0')
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer operator')
    await expect(transport.controlEvents('goal_b')).rejects.toThrow()
  })
  it('persists pin operations through the selected workspace transport',async()=>{
    const body={schema:'capstone-session-pins/1',workspace:'研究',revision:1,pins:['thr_a']}
    const fetcher=vi.fn<typeof fetch>().mockImplementation(async()=>new Response(JSON.stringify(body),{headers:{'Capstone-Thread-Version':'2','Capstone-Workspace':encodeURIComponent('研究')}}))
    const transport=new HttpThreadTransport('https://api.example','operator',fetcher,'/api/v1/threads','2','研究')
    expect(await transport.readSessionPins()).toEqual(body)
    expect(await transport.writeSessionPins({thread_id:'thr_a',pinned:true})).toEqual(body)
    expect(fetcher.mock.calls[1][0]).toBe('https://api.example/api/v1/workspace/session-pins')
    expect(fetcher.mock.calls[1][1]?.method).toBe('PUT')
    expect(new Headers(fetcher.mock.calls[1][1]?.headers).get('Capstone-Workspace')).toBe(encodeURIComponent('研究'))
    expect(JSON.parse(fetcher.mock.calls[1][1]?.body as string)).toEqual({thread_id:'thr_a',pinned:true})
  })
  it('delivers named thinking previews without advancing the durable stream cursor',async()=>{
    const preview={thread_id:'thr_demo_39',attempt_id:'attempt_live',batch_id:'batch',text:'Live',created_at:'2026-11-05T00:00:00Z'}
    const durable={event_id:'evt_1',event_seq:1,event_type:'assistant_thinking_delta',event_version:1,thread_id:preview.thread_id,attempt_id:preview.attempt_id,run_id:'run_001',occurred_at:preview.created_at,visibility:'public',payload:{text:'Live',preview_batch_ids:['batch']}}
    const stream=`event:thinking_preview\ndata:${JSON.stringify(preview)}\n\ndata: ${JSON.stringify(durable)}\n\n`
    const transport=new HttpThreadTransport('','',vi.fn<typeof fetch>().mockResolvedValue(new Response(stream)))
    const received=vi.fn(),events=[]
    for await(const event of transport.streamEvents(preview.thread_id,0,undefined,received))events.push(event)
    expect(received).toHaveBeenCalledWith(preview)
    expect(events.map(event=>event.eventSeq)).toEqual([1])
    const wrong=new HttpThreadTransport('','',vi.fn<typeof fetch>().mockResolvedValue(new Response(stream)))
    await expect(wrong.streamEvents('thr_wrong',0,undefined,received).next()).rejects.toThrow('Thinking preview is invalid')
  })
  it('reads global connections using the selected API origin authentication and protocol',async()=>{
    const body={schema:'capstone-workspace-connections/1',data_gateway:{available:true,instance_name:'真实实例',endpoint:'gateway.test:8000'}}
    const fetcher=vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(body),{headers:{'Capstone-Thread-Version':'2'}}))
    const transport=new HttpThreadTransport('https://api.example','operator',fetcher,'/api/v1/threads','2')
    expect(await transport.workspaceConnections()).toEqual(body)
    expect(fetcher.mock.calls[0][0]).toBe('https://api.example/api/v1/workspace/connections')
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer operator')
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Capstone-Thread-Version')).toBe('2')
  })
  it('accepts an empty successful delete response without treating it as invalid JSON',async()=>{
    const fetcher=vi.fn<typeof fetch>().mockResolvedValue(new Response(null,{status:204}))
    const transport=new HttpThreadTransport('','',fetcher)
    await expect(transport.deleteThread('thr_disposable')).resolves.toBeUndefined()
    expect(fetcher.mock.calls[0][1]?.method).toBe('DELETE')
  })
  it('uploads a CSV larger than the obsolete client limit using published material limits', async () => {
    const fetcher=vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({limits:{max_file_bytes:8*1024*1024,supported_extensions:['.csv']}})))
      .mockResolvedValueOnce(new Response('{}'))
    const transport=new HttpThreadTransport('', '', fetcher)
    const file=new File(['x'.repeat(600*1024)],'prices.csv')
    await transport.uploadThreadMaterial('thr_demo_39',file)
    expect(fetcher.mock.calls[1][1]?.body).toBe(file)
    expect(fetcher.mock.calls[1][1]?.method).toBe('POST')
  })
  it('reads mixed-version lists without upgrading the current conversation transport', async () => {
    const page = {schema:'capstone-thread-list/1',threads:[{thread_id:'thr_work',model_id:null,
      implementation_family:null,minimum_protocol_version:2,created_at:'2026-10-17T00:00:00Z',archived:false,last_event_seq:2}],has_more:false,next_before_thread_id:null}
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({error:'protocol_upgrade_required'}),{status:409}))
      .mockResolvedValueOnce(new Response(JSON.stringify(page),{headers:{'Capstone-Thread-Version':'2'}}))
      .mockResolvedValueOnce(new Response('{}',{headers:{'Capstone-Thread-Version':'1'}}))
      .mockResolvedValueOnce(new Response('{}',{headers:{'Capstone-Thread-Version':'1'}}))
    const transport = new HttpThreadTransport('', '', fetcher)
    expect((await transport.listThreads()).threads[0].minimumProtocolVersion).toBe(2)
    await transport.getSnapshot('thr_demo_39')
    await transport.sendCommand(command)
    expect(new Headers(fetcher.mock.calls[1][1]?.headers).get('Capstone-Thread-Version')).toBe('2')
    expect(new Headers(fetcher.mock.calls[3][1]?.headers).get('Capstone-Thread-Version')).toBe('1')
    expect(fetcher.mock.calls.filter(([,init])=>init?.method==='POST')).toHaveLength(1)
  })

  it('declares the supported version for JSON commands and SSE', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('{}', { headers: { 'Capstone-Thread-Version': '1' } }))
      .mockResolvedValueOnce(new Response('{}', { headers: { 'Capstone-Thread-Version': '1' } }))
      .mockResolvedValueOnce(new Response(''))
    const transport = new HttpThreadTransport('', '', fetcher)
    await transport.getSnapshot('thr_demo_39')
    await transport.sendCommand(command)
    for await (const _event of transport.streamEvents('thr_demo_39', 0)) { /* empty stream */ }
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).has('Capstone-Thread-Version')).toBe(false)
    for (const [, init] of fetcher.mock.calls.slice(1)) {
      expect(new Headers(init?.headers).get('Capstone-Thread-Version')).toBe('1')
    }
  })

  it('keeps legacy CORS requests free of unadvertised headers and never resends a write', async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (_url, init) => {
      if (new Headers(init?.headers).has('Capstone-Thread-Version')) throw new TypeError('Legacy CORS preflight denied')
      return new Response('{}')
    })
    const transport = new HttpThreadTransport('https://legacy.example', '', fetcher)
    await transport.getSnapshot('thr_demo_39')
    await transport.sendCommand(command)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })

  it.each(['json', 'stream'])('rejects a mismatched %s response before reading its body', async (kind) => {
    const cancel = vi.fn()
    const body = new ReadableStream({ cancel })
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(body, {
      headers: { 'Capstone-Thread-Version': '2' },
    }))
    const transport = new HttpThreadTransport('', '', fetcher)
    const result = kind === 'json' ? transport.getSnapshot('thr_demo_39')
      : transport.streamEvents('thr_demo_39', 0).next()
    await expect(result).rejects.toMatchObject({
      status: 409, body: { error: 'thread_version_mismatch' },
    })
    expect(cancel).toHaveBeenCalledOnce()
    expect(fetcher).toHaveBeenCalledOnce()
  })

  it.each(['unsupported_thread_version', 'protocol_upgrade_required'])('explains %s without a generic service failure', async (error) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({ error }), { status: 409 }))
    const transport = new HttpThreadTransport('', '', fetcher)
    await expect(transport.getSnapshot('thr_demo_39')).rejects.toThrow(/版本/)
  })

  it('reads only the selected task record page without submitting a command', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
      schema: 'capstone-attempt-records/1', thread_id: 'thr_1', attempt_id: 'attempt_1',
      instruction: 'Original task', model_context: null, events: [], next_after: 7, has_more: false,
    })))
    const transport = new HttpThreadTransport('', 'token-1', fetcher)
    const page = await transport.readAttemptRecords('thr_1', 'attempt_1', 7)
    expect(page.instruction).toBe('Original task')
    expect(fetcher).toHaveBeenCalledOnce()
    const limit = Math.min(applicationCapacity('native_record_count'), applicationCapacity('history_page_items'))
    expect(fetcher.mock.calls[0][0]).toBe(`/api/v1/threads/thr_1/attempts/attempt_1/records?after=7&limit=${limit}`)
    expect(fetcher.mock.calls[0][1]?.body).toBeUndefined()
    expect(fetcher.mock.calls[0][1]?.priority).toBe('high')
  })
  it('passes a low priority hint to a background history page', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({}))
    const transport = new HttpThreadTransport('', 'token-1', fetcher)
    const signal = new AbortController().signal
    await transport.readHistory('thr_1', 7, signal, 'low')
    expect(fetcher).toHaveBeenCalledWith(expect.stringContaining('/history?'), expect.objectContaining({ signal, priority: 'low' }))
  })
  it('bounds each SSE frame rather than a chunk containing multiple complete diagrams', async () => {
    const buses = Array.from({ length: 10000 }, (_, i) => ({
      id: String(i), label: 'x'.repeat(200), x: null, y: null, vn_kv: 220,
    }))
    const frame = (seq: number) => `data: ${JSON.stringify({
      event_id: `evt_${seq}`, event_seq: seq, event_type: 'network_diagram', event_version: 1,
      thread_id: 'thr_demo_39', run_id: 'run_001', occurred_at: '2026-09-30T00:00:00Z',
      visibility: 'public', payload: { diagram: { ...sampleDiagramView.diagram,
        coordinate_system: 'schematic', buses, branches: [] } },
    })}\n\n`
    const bytes = new TextEncoder().encode(frame(1) + frame(2))
    const stream = new ReadableStream<Uint8Array>({ start(controller) { controller.enqueue(bytes); controller.close() } })
    const transport = new HttpThreadTransport('', '', vi.fn<typeof fetch>().mockResolvedValue(new Response(stream)))
    const sequences = []
    for await (const event of transport.streamEvents('thr_demo_39', 0)) sequences.push(event.eventSeq)
    expect(sequences).toEqual([1, 2])
    const oversized = new HttpThreadTransport('', '', vi.fn<typeof fetch>().mockResolvedValue(new Response('x'.repeat(MAX_THREAD_JSON_BYTES + 1))))
    await expect(oversized.getSnapshot('thr_demo_39')).rejects.toThrow(/event_page_bytes/)
  })
  it('reads a snapshot and event page through the configured Thread resource', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ snapshot: true }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ events: true }), { status: 200 }))
    const transport = new HttpThreadTransport('https://api.example.com/', 'token-1', fetcher)

    await expect(transport.getSnapshot('thr_demo_39')).resolves.toEqual({ snapshot: true })
    await expect(transport.readEvents('thr_demo_39', 7)).resolves.toEqual({ events: true })
    expect(fetcher.mock.calls[0][0]).toBe('https://api.example.com/api/v1/threads/thr_demo_39')
    expect(fetcher.mock.calls[1][0]).toBe('https://api.example.com/api/v1/threads/thr_demo_39/events?after=7')
    expect(fetcher.mock.calls[0][1]).toMatchObject({ credentials: 'omit', cache: 'no-store' })
    expect((fetcher.mock.calls[0][1]?.headers as Record<string, string>).Authorization).toBe('Bearer token-1')
  })

  it('reads the bounded Thread control catalog from the Thread resource', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify({ catalog: true }), { status: 200 }))
    const transport = new HttpThreadTransport('https://api.example.com/', 'token-1', fetcher)

    await expect(transport.getCatalog('thr_demo_39')).resolves.toEqual({ catalog: true })
    expect(fetcher).toHaveBeenCalledWith('https://api.example.com/api/v1/threads/thr_demo_39/catalog', expect.objectContaining({ credentials: 'omit' }))
  })

  it('creates a Thread through the same resource root', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify({
      schema: 'capstone-thread-snapshot/1', thread_id: 'thr_new',
    }), { status: 201 }))
    const transport = new HttpThreadTransport('', 'token-1', fetcher)

    await expect(transport.createThread?.()).resolves.toEqual({
      schema: 'capstone-thread-snapshot/1', thread_id: 'thr_new',
    })
    expect(fetcher).toHaveBeenCalledWith('/api/v1/threads', expect.objectContaining({
      method: 'POST', body: '{}',
    }))
  })

  it('posts commands with the original idempotency key and bounded JSON payload', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({ accepted: true }), { status: 200 }))
    const transport = new HttpThreadTransport('', 'token-1', fetcher)

    await expect(transport.sendCommand(command)).resolves.toEqual({ accepted: true })
    expect(fetcher).toHaveBeenCalledWith('/api/v1/threads/thr_demo_39/commands', expect.objectContaining({
      method: 'POST', body: JSON.stringify(command),
    }))
    const headers = fetcher.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Idempotency-Key']).toBe('idem_1')
    expect(headers['Content-Type']).toBe('application/json')
  })

  it('surfaces non-success responses without treating them as receipts', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
      error: 'resync_required', base_event_seq: 3, snapshot: { schema: 'capstone-thread-snapshot/1' },
    }), { status: 409 }))
    const transport = new HttpThreadTransport('', '', fetcher)

    await expect(transport.sendCommand(command)).rejects.toMatchObject({
      status: 409, body: { error: 'resync_required', base_event_seq: 3 },
    })
  })

  it('streams strict Thread events and ignores duplicate SSE cursors', async () => {
    const encoder = new TextEncoder()
    const payload = (sequence: number) => JSON.stringify({
      event_id: `evt_${sequence}`, event_seq: sequence, event_type: 'attempt_progress',
      event_version: 1, thread_id: 'thr_demo_39', run_id: 'run_001',
      occurred_at: '2026-09-30T00:00:00Z', visibility: 'public', payload: { phase: 'running' },
    })
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(`: keepalive\n\nid: 2\nevent: attempt_progress\ndata: ${payload(2)}\n\n`))
        controller.enqueue(encoder.encode(`id: 2\nevent: attempt_progress\ndata: ${payload(2)}\n\nid: 3\ndata: ${payload(3)}\n\n`))
        controller.close()
      },
    })
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(stream, { status: 200 }))
    const transport = new HttpThreadTransport('', 'token-1', fetcher)
    const events = []
    for await (const event of transport.streamEvents('thr_demo_39', 1)) events.push(event)

    expect(events.map((item) => item.eventSeq)).toEqual([2, 3])
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/threads/thr_demo_39/events/stream?after=1&follow=1')
  })
})

it('refreshes session gateway through one backend action and reports its actionable failure',async()=>{
 const fetcher=vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({detail:{code:'gateway_transport_failed',message:'无法连接网关，请检查服务和网络。'}}),{status:503}))
 const transport=new HttpThreadTransport('','',fetcher)
 await expect(transport.refreshThreadGatewayConnections('thr_gateway')).rejects.toThrow('无法连接网关，请检查服务和网络。')
 expect(fetcher.mock.calls[0][0]).toBe('/api/v1/threads/thr_gateway/gateways/refresh')
 expect(fetcher).toHaveBeenCalledTimes(1)
})
it('reads authenticated bounded resource pages and checks detail identity',async()=>{
 const fetcher=vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({schema:'capstone-resource-read-page/1',items:[],next_cursor:null}),{headers:{'Capstone-Thread-Version':'2'}}))
 const transport=new HttpThreadTransport('https://api.example','operator',fetcher,'/api/v1/threads','2')
 const cursor=btoa(JSON.stringify({thread:'thr_one',attempt:'att_one',after:3}))
 await expect(transport.listResourceReads('thr_one','att_one','cursor_next')).rejects.toThrow('资源读取游标无效')
 expect(fetcher).not.toHaveBeenCalled()
 await transport.listResourceReads('thr_one','att_one',cursor)
 expect(fetcher.mock.calls[0][0]).toBe(`https://api.example/api/v1/threads/thr_one/resource-reads?${new URLSearchParams({attempt_id:'att_one',limit:'20',cursor})}`)
 expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer operator')
 fetcher.mockResolvedValue(new Response(JSON.stringify({schema:'capstone-resource-read-page/1',items:[],next_cursor:42}),{headers:{'Capstone-Thread-Version':'2'}}))
 await expect(transport.listResourceReads('thr_one','att_one')).rejects.toThrow('资源读取游标无效')
})

it('sends credentials include and CSRF header in account auth mode and emits auth-expired on 401', async () => {
 setAuthSession({
  mode: 'account',
  authenticated: true,
  bootstrapRequired: false,
  authProviders: ['local'],
  user: {
   user_id: 'usr_1',
   username: 'alice',
   display_name: 'Alice',
   role: 'admin',
   auth_provider: 'local',
   personal_workspace: 'personal-alice',
   default_workspace: 'personal-alice',
  },
 })
 const expired = vi.fn()
 window.addEventListener('capstone-auth-expired', expired)
 try {
  const fetcher = vi.fn<typeof fetch>()
   .mockResolvedValueOnce(new Response(JSON.stringify({
    schema: 'capstone-thread-snapshot/1', thread_id: 'thr_new',
   }), { status: 201, headers: { 'Capstone-Workspace': 'personal-alice', 'Capstone-Thread-Version': '2' } }))
   .mockResolvedValueOnce(new Response(JSON.stringify({ detail: { message: '登录已过期' } }), { status: 401 }))
  const transport = new HttpThreadTransport('https://api.example.com', '', fetcher, '/api/v1/threads', '2', 'personal-alice')
  await transport.createThread?.()
  expect(fetcher.mock.calls[0][1]).toMatchObject({ credentials: 'include', method: 'POST' })
  expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('X-Capstone-CSRF')).toBe('1')
  await expect(transport.getSnapshot('thr_1')).rejects.toThrow('登录已过期')
  expect(expired).toHaveBeenCalledTimes(1)
 } finally {
  window.removeEventListener('capstone-auth-expired', expired)
 }
})

it('reads workspace registry without failing on legacy backends that omit Capstone-Thread-Version', async () => {
 const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
  schema: 'capstone-workspaces/1',
  default_workspace: 'enterprise',
  workspaces: [{
   name: 'enterprise',
   display_name: '默认工作空间',
   description: '',
   is_default: true,
   archived: false,
   thread_count: 1,
   created_at: '2026-12-05T00:00:00Z',
   updated_at: '2026-12-05T00:00:00Z',
  }],
 })))
 const transport = new HttpThreadTransport('', '', fetcher, '/api/v1/threads', '2', 'enterprise')
 const page = await transport.listWorkspaces()
 expect(page.default_workspace).toBe('enterprise')
 expect(page.workspaces).toHaveLength(1)
 expect(fetcher.mock.calls[0][0]).toBe('/api/v1/workspaces')
 expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Capstone-Thread-Version')).toBeNull()
})

it('enforces thread binding, serializes optional filters, and validates payloads in gridCasePage', async () => {
  const validPage = {
    cases: [
      {
        case_id: '1'.repeat(64),
        grid: '测试省网',
        kind: 'topology',
        name: '测试省网 220kV 拓扑模型',
        observation_time: '2026-12-20T23:59:00+08:00',
        demo_only: false,
        power_flow_ready: false,
        real_power_flow_ready: false,
        engines: [],
        capability_tier: 'topology_only',
        allowed_actions: ['open_topology'],
        model_ref: 'grid:test-province',
      },
    ],
    more: false,
    server_filtered: true,
  }
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(validPage))
    .mockResolvedValueOnce(Response.json(validPage))
    .mockResolvedValueOnce(Response.json({ cases: [{ kind: 'topology' }], more: false, server_filtered: true }))

  const unbound = new HttpThreadTransport('https://api.example', 'operator', fetcher)
  await expect(unbound.gridCasePage({ kind: 'topology', page: 1 })).rejects.toThrow('需要会话绑定的数据网关')
  expect(fetcher).not.toHaveBeenCalled()

  const bound = unbound.forThread('thr_case_1')
  const first = await bound.gridCasePage({
    kind: 'topology',
    page: 1,
    grid: ' 测试省网 ',
    history_at: '2026-12-20T23:59:00+08:00',
  })
  expect(first).toEqual(validPage)
  expect(fetcher.mock.calls[0][0]).toBe(
    'https://api.example/api/v1/threads/thr_case_1/grid-sources/data-gateway/cases',
  )
  expect(fetcher.mock.calls[0][1]?.method).toBe('POST')
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({
    kind: 'topology',
    page: 1,
    grid: '测试省网',
    history_at: '2026-12-20T23:59:00+08:00',
  })

  await bound.gridCasePage({ kind: 'topology', page: 2, grid: '   ', history_at: '' })
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toEqual({
    kind: 'topology',
    page: 2,
  })

  await expect(bound.gridCasePage({ kind: 'topology', page: 1 })).rejects.toThrow('算例目录响应无效。')
})

it('enforces thread binding, serializes payload, and validates responses in executeGridCase', async () => {
  const validResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 1,
    case_id: '2'.repeat(64),
    observation_time: '2026-12-20T23:59:00+08:00',
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-1',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: false,
    metrics: { loss_mw: 1.6 },
    gap: null,
    next_offers: ['inspect_results'],
    model_wakes: 0,
  }
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(validResult))
    .mockResolvedValueOnce(Response.json({ schema: 'wrong/1' }))

  const caseItem = {
    case_id: '2'.repeat(64),
    grid: '测试省网',
    kind: 'branch' as const,
    name: '线路甲',
    observation_time: '2026-12-20T23:59:00+08:00',
    demo_only: false,
    power_flow_ready: true,
    real_power_flow_ready: false,
    engines: ['pandapower'],
    capability_tier: 'local_experiment' as const,
    allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const],
    vn_kv: 220,
    ends: ['11', '12'],
    node_ids: ['21', '22'],
    measured: [[10, 2, 3, 4], [-9, 5, 6, 7]],
  }

  const unbound = new HttpThreadTransport('https://api.example', 'operator', fetcher)
  await expect(
    unbound.executeGridCase({ case_item: caseItem, action: 'run_ac_powerflow', engine: 'pandapower' }),
  ).rejects.toThrow('需要会话绑定的数据网关')
  expect(fetcher).not.toHaveBeenCalled()

  const bound = unbound.forThread('thr_case_2')
  const first = await bound.executeGridCase({
    case_item: caseItem,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    expected_revision: 0,
  })
  expect(first).toEqual(validResult)
  expect(fetcher.mock.calls[0][0]).toBe(
    'https://api.example/api/v1/threads/thr_case_2/grid-sources/data-gateway/cases/execute',
  )
  expect(fetcher.mock.calls[0][1]?.method).toBe('POST')
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({
    case_item: caseItem,
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    expected_revision: 0,
  })

  await expect(
    bound.executeGridCase({ case_item: caseItem, action: 'run_ac_powerflow', engine: 'pandapower' }),
  ).rejects.toThrow('算例执行结果响应无效。')
})

it('validates station_equivalent case pages, supported_case_kinds, identity refs, and baseline_review', async () => {
  const sePage = {
    cases: [
      {
        case_id: '5'.repeat(64),
        grid: 'SGAI-AH4',
        kind: 'station_equivalent' as const,
        name: 'SGAI-AH4 四站500kV等值网架 12:38',
        observation_time: '2026-12-18T12:38:00+08:00',
        demo_only: false,
        power_flow_ready: true,
        real_power_flow_ready: false,
        engines: ['pandapower'],
        capability_tier: 'station_equivalent_experiment' as const,
        allowed_actions: ['open_topology' as const, 'run_ac_powerflow' as const],
        series_code: 'SGAI-AH4',
        series_version: 'r39-v1',
        reference_case: true,
        analysis: 'station_equivalent_ac_replay',
        limitations: ['多站等值实验，禁止宣称完整省网历史运行方式'],
        model_ref: 'grid:sgai-ah4',
        preview: {
          stations: ['站甲', '站乙', '站丙', '站丁'],
          buses: 4,
          lines: 6,
          voltage_kv: 500,
          boundaries: 27,
          model_ref: 'grid:sgai-ah4',
        },
      },
    ],
    more: true,
    server_filtered: true,
    supported_case_kinds: ['topology', 'branch', 'section', 'station_equivalent'],
  }
  const seResult = {
    schema: 'capstone-grid-case-execution/1',
    status: 'delivered',
    mode: 'refresh',
    revision: 1,
    case_id: '5'.repeat(64),
    kind: 'station_equivalent',
    observation_time: '2026-12-18T12:38:00+08:00',
    action: 'run_ac_powerflow',
    engine: 'pandapower',
    artifact_ref: 'a'.repeat(64),
    model_revision: 'b'.repeat(64),
    selection_ref: 'sel:sgai-ah4:1238',
    source_snapshot_ref: 'snap:1238',
    scenario_revision: 'c'.repeat(64),
    authority_ref: 'registered:grid-simulator',
    run_ref: 'run-se-1',
    solver_status: 'converged',
    converged: true,
    overlay_allowed: true,
    claim_full_operating_case: false,
    metrics: {
      reference_slack_power_mw: 10.5,
      internal_line_active_loss_mw: 19.699,
      measurement_deviation: { max_p_mw: 0.39 },
    },
    baseline_review: {
      reference_slack_power_mw: 10.2,
      internal_line_active_loss_mw: 19.699,
      measurement_deviation: { max_p_mw: 0.41 },
    },
    gap: null,
    next_offers: ['inspect_results', 'open_topology'],
    model_wakes: 0,
  }
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(sePage))
    .mockResolvedValueOnce(Response.json({ ...sePage, cases: [{ ...sePage.cases[0], preview: { stations: [] } }] }))
    .mockResolvedValueOnce(Response.json(seResult))
    .mockResolvedValueOnce(Response.json({ ...seResult, baseline_review: 'not-an-object' }))
    .mockResolvedValueOnce(Response.json({ ...seResult, kind: 'unknown_kind' }))

  const bound = new HttpThreadTransport('https://api.example', 'operator', fetcher).forThread('thr_se')
  const parsedPage = await bound.gridCasePage({ kind: 'station_equivalent', page: 1 })
  expect(parsedPage).toEqual(sePage)
  await expect(bound.gridCasePage({ kind: 'station_equivalent', page: 1 })).rejects.toThrow('算例目录响应无效。')

  const parsedResult = await bound.executeGridCase({
    case_item: sePage.cases[0],
    action: 'run_ac_powerflow',
    engine: 'pandapower',
  })
  expect(parsedResult).toEqual(seResult)
  await expect(
    bound.executeGridCase({ case_item: sePage.cases[0], action: 'run_ac_powerflow', engine: 'pandapower' }),
  ).rejects.toThrow('算例执行结果响应无效。')
  await expect(
    bound.executeGridCase({ case_item: sePage.cases[0], action: 'run_ac_powerflow', engine: 'pandapower' }),
  ).rejects.toThrow('算例执行结果响应无效。')
})

it('sends Capstone-Thread-Version: 2 on v2 thread-scoped grid-source requests', async () => {
  const page = { cases: [], more: false, server_filtered: true }
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () =>
    Response.json(page, { headers: { 'Capstone-Thread-Version': '2' } }),
  )
  const v2 = new HttpThreadTransport('https://api.example', '', fetcher, '/api/v1/threads', '2').forThread('thr_v2')
  await v2.electricalModels()
  await v2.gridCasePage({ kind: 'station_equivalent', page: 1 })
  expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Capstone-Thread-Version')).toBe('2')
  expect(new Headers(fetcher.mock.calls[1][1]?.headers).get('Capstone-Thread-Version')).toBe('2')
})
