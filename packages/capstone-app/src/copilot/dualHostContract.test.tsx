import {afterEach, expect, it, vi} from 'vitest'
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react'
import {CapstoneCopilotPanel, type CopilotHostEvent} from './index'
import fixture from './contract-fixtures/thread-v2.json'
import {resetAuthSession} from '../threadAccess'

afterEach(()=>{cleanup();resetAuthSession();vi.restoreAllMocks()})

it('keeps two hosts scoped and applies one confirmed action when the acknowledgment is lost',async()=>{
  const states = {a:'pending',b:'pending'}
  const requests:{host:'a'|'b';status?:string}[] = []
  let finish!:()=>void
  const business = vi.fn(()=>new Promise<void>(resolve=>{finish=resolve}))
  const deniedBusiness = vi.fn()
  const eventsA:CopilotHostEvent[] = [], eventsB:CopilotHostEvent[] = []
  const makeFetch=(host:'a'|'b'):typeof fetch=>async(input,init)=>{
    const url=String(input), workspace=host==='a'?'team-a':'team-b'
    const headers=new Headers(init?.headers)
    expect(headers.get('Capstone-Workspace')).toBe(workspace)
    expect(headers.get('X-Capstone-CSRF')).toBe(host==='a'?'1':null)
    expect(init?.credentials).toBe(host==='a'?'include':'omit')
    const responseHeaders={'Capstone-Thread-Version':'2','Capstone-Workspace':workspace}
    if(url.includes('/proposals/') && url.endsWith('/resolve')) {
      const status=JSON.parse(String(init?.body)).status as string
      requests.push({host,status})
      if(host==='b')return Response.json({error:'denied'},{status:403,headers:responseHeaders})
      states.a=status
      if(status==='applied')throw new TypeError('acknowledgment lost')
      return Response.json({proposal:{...fixture.proposal,status}},{headers:responseHeaders})
    }
    if(url.includes('/proposals?'))return Response.json({
      items:[{...fixture.proposal,status:states[host]}],has_more:false,
    },{headers:responseHeaders})
    if(url.includes('/gateway-calls'))return Response.json({items:[],has_more:false},{headers:responseHeaders})
    if(url.endsWith(`/thr_${host}`))return Response.json(
      {...fixture.snapshot,thread_id:`thr_${host}`},{headers:responseHeaders})
    throw new Error('Unexpected endpoint')
  }
  const fetchA=makeFetch('a'),fetchB=makeFetch('b')
  render(<>
    <CapstoneCopilotPanel title="Host A" threadId="thr_a"
      clientConfig={{workspace:'team-a',authMode:'account',fetchImpl:fetchA}}
      onApplyProposal={business} onHostEvent={event=>{eventsA.push(event)}}/>
    <CapstoneCopilotPanel title="Host B" threadId="thr_b"
      clientConfig={{workspace:'team-b',authMode:'open',fetchImpl:fetchB}}
      onApplyProposal={deniedBusiness} onHostEvent={event=>{eventsB.push(event)}}/>
  </>)
  const a=within(screen.getByRole('complementary',{name:'Host A'}))
  const b=within(screen.getByRole('complementary',{name:'Host B'}))
  await a.findByText('Mark the selected item')
  await b.findByText('Mark the selected item')
  await waitFor(()=>{
    expect(eventsA.some(event=>event.type==='history_loaded')).toBe(true)
    expect(eventsB.some(event=>event.type==='history_loaded')).toBe(true)
  })
  expect(eventsA.every(event=>event.threadId==='thr_a')).toBe(true)
  expect(eventsB.every(event=>event.threadId==='thr_b')).toBe(true)
  fireEvent.click(a.getByRole('button',{name:'Apply'}))
  fireEvent.click(a.getByRole('button',{name:'Apply'}))
  fireEvent.click(b.getByRole('button',{name:'Apply'}))
  await waitFor(()=>expect(business).toHaveBeenCalledTimes(1))
  expect(business).toHaveBeenCalledWith(expect.objectContaining({status:'applying'}),'thr_a:prop_contract')
  await b.findByRole('alert')
  expect(deniedBusiness).not.toHaveBeenCalled()
  finish()
  await waitFor(()=>expect(a.queryByText('Mark the selected item')).toBeNull())
  expect(business).toHaveBeenCalledTimes(1)
  expect(requests).toEqual(expect.arrayContaining([
    {host:'a',status:'applying'},{host:'a',status:'applied'},{host:'b',status:'applying'},
  ]))
})

it('shows a failed business action without acknowledging it as applied',async()=>{
  const resolutions:string[] = []
  const fetchImpl:typeof fetch=async(input,init)=>{
    const url=String(input),headers={'Capstone-Thread-Version':'2','Capstone-Workspace':'team-a'}
    if(url.includes('/proposals/') && url.endsWith('/resolve')) {
      const status=JSON.parse(String(init?.body)).status as string
      resolutions.push(status)
      return Response.json({proposal:{...fixture.proposal,status}},{headers})
    }
    if(url.includes('/proposals?'))return Response.json({items:[fixture.proposal],has_more:false},{headers})
    if(url.includes('/gateway-calls'))return Response.json({items:[],has_more:false},{headers})
    if(url.endsWith('/thr_contract'))return Response.json(fixture.snapshot,{headers})
    throw new Error('Unexpected endpoint')
  }
  const business=vi.fn(async()=>{throw new Error('Host action failed')})
  render(<CapstoneCopilotPanel title="Host" threadId="thr_contract"
    clientConfig={{workspace:'team-a',authMode:'account',fetchImpl}} onApplyProposal={business}/>)
  await screen.findByText('Mark the selected item')
  fireEvent.click(screen.getByRole('button',{name:'Apply'}))
  expect((await screen.findByRole('alert')).textContent).toContain('Host action failed')
  expect(resolutions).toEqual(['applying'])
  expect(business).toHaveBeenCalledTimes(1)
})

it('does not replay an unresolved action after the host reloads',async()=>{
  const resolutions:string[]=[]
  const fetchImpl:typeof fetch=async(input,init)=>{
    const url=String(input),headers={'Capstone-Thread-Version':'2','Capstone-Workspace':'team-a'}
    if(url.includes('/proposals/') && url.endsWith('/resolve')) {
      resolutions.push(JSON.parse(String(init?.body)).status)
      return Response.json({error:'already reserved'},{status:409,headers})
    }
    if(url.includes('/proposals?'))return Response.json(
      {items:[{...fixture.proposal,status:'applying'}],has_more:false},{headers})
    if(url.includes('/gateway-calls'))return Response.json({items:[],has_more:false},{headers})
    if(url.endsWith('/thr_contract'))return Response.json(fixture.snapshot,{headers})
    throw new Error('Unexpected endpoint')
  }
  const business=vi.fn()
  render(<CapstoneCopilotPanel title="Host" threadId="thr_contract"
    clientConfig={{workspace:'team-a',authMode:'account',fetchImpl}} onApplyProposal={business}/>)
  await screen.findByText('Mark the selected item')
  fireEvent.click(screen.getByRole('button',{name:'Apply'}))
  await screen.findByRole('alert')
  expect(resolutions).toEqual(['applying'])
  expect(business).not.toHaveBeenCalled()
})
