import {cleanup,fireEvent,render,screen} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import GatewayMap from './GatewayMap'
import type {HttpThreadTransport} from './threadHttpTransport'

afterEach(cleanup)
it('reads every page and exposes the receipt on a selected node',async()=>{
  const source_receipt={tool:'directory',tool_call_id:'receipt-one',observed_at:'2026-12-03'}
  const gatewayMapPage=vi.fn().mockResolvedValueOnce({nodes:[{id:'one',label:'张河湾',kind:'object',identity:['local','plant','one'],source_receipt}],edges:[],next_after:1})
    .mockResolvedValueOnce({nodes:[],edges:[],next_after:null})
  render(<GatewayMap transport={{gatewayMapPage} as unknown as HttpThreadTransport} thread="thr1" gateway="本机联调"/>)
  fireEvent.click(await screen.findByRole('button',{name:'业务对象目录'}))
  fireEvent.click(screen.getByRole('button',{name:'plant'}))
  fireEvent.click(screen.getByRole('button',{name:'张河湾'}))
  expect(screen.getByText(/receipt-one/)).toBeTruthy()
  expect(gatewayMapPage.mock.calls.map(call=>call.slice(0,2))).toEqual([['thr1',0],['thr1',1]])
})
it('distinguishes an unavailable gateway from an empty catalog',async()=>{
  render(<GatewayMap transport={{gatewayMapPage:vi.fn().mockRejectedValue(Error())} as unknown as HttpThreadTransport} thread="thr1"/>)
  expect(await screen.findByText(/暂时无法读取/)).toBeTruthy()
  expect(screen.queryByText('尚未探索此网关')).toBeNull()
})

it('opens overflow filter and finds hidden items',async()=>{
  const nodes=Array.from({length:8},(_,i)=>({id:`n${i}`,label:`对象${i}`,kind:'object',identity:['src','type',`${i}`]}))
  render(<GatewayMap transport={{gatewayMapPage:vi.fn().mockResolvedValue({nodes,edges:[],next_after:null})} as unknown as HttpThreadTransport} thread="thr"/>)
  fireEvent.click(await screen.findByRole('button',{name:'业务对象目录'}))
  fireEvent.click(screen.getByRole('button',{name:'type'}))
  fireEvent.click(screen.getByRole('button',{name:'+2 更多…'}))
  fireEvent.change(screen.getByLabelText('筛选子项'),{target:{value:'对象7'}})
  fireEvent.click(screen.getByRole('button',{name:'对象7'}))
  expect(screen.getByRole('heading',{name:'对象7'})).toBeTruthy()
})
