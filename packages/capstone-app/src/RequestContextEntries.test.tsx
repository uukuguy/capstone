import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import RequestContextEntries from './RequestContextEntries'
import {ThreadTransportError} from './threadHttpTransport'

afterEach(cleanup)

it('loads the private index first, then its selected entry and the earlier index',async()=>{
  const entry={index:1,carrier:'system',role:'system',digest:'b'.repeat(64),source_id:'application-policy'}
  const index=(digest:string)=>({schema:'capstone-model-context-snapshot/1',total_entries:1,entries:[{...entry,digest}]})
  const read=vi.fn(async (_attempt:string,ref:string,i?:number)=>{
    return i===undefined?index(ref==='now'?'b'.repeat(64):'a'.repeat(64)):{entry:{...entry,text:'actual input'}}
  })
  render(<RequestContextEntries attempt="a" snapshot="now" previous="before" category="system" read={read}/>)
  const panel=screen.getByRole('region',{name:'实际请求正文'})
  const row=await within(panel).findByRole('button',{name:'1 系统提示'})
  expect(within(panel).queryByText('actual input')).toBeNull()
  fireEvent.click(row)
  expect(await within(panel).findByText('actual input')).toBeTruthy()
  fireEvent.click(within(panel).getByRole('button',{name:'对比上一请求'}))
  expect(await within(panel).findByRole('button',{name:'改写 · 系统提示'})).toBeTruthy()
  expect(within(panel).getByText('actual input')).toBeTruthy()
  fireEvent.click(row)
  expect(within(panel).queryByText('actual input')).toBeNull()
  expect(read.mock.calls.map(call=>[call[1],call[2]])).toEqual([['now',undefined],['now',1],['before',undefined]])
})

it('keeps access errors in the inspector without requesting a credential',async()=>{
  const read=vi.fn(async()=>{throw new ThreadTransportError(403,'denied')})
  render(<RequestContextEntries attempt="a" snapshot="locked" read={read}/>)
  await screen.findByText(/当前入口无法查看受保护正文/)
  expect(read).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('textbox')).toBeNull()
})

it('keeps an open shared message mounted and appends new messages without rereading its body',async()=>{
  const first={index:1,carrier:'messages',role:'user',message_index:1,digest:'a'.repeat(64)}
  const added={index:2,carrier:'messages',role:'assistant',message_index:2,digest:'b'.repeat(64)}
  const read=vi.fn(async (_attempt:string,ref:string,index?:number)=>{
    const entries=ref==='first'?[first]:ref==='second'?[first,added]:[{...first,digest:'c'.repeat(64)},added]
    return index===undefined?{schema:'capstone-model-context-snapshot/1',total_entries:entries.length,entries}
      :{entry:{index,text:ref==='third'?'changed body':'shared body'}}
  })
  const {rerender}=render(<RequestContextEntries attempt="a" snapshot="first" read={read}/>)
  const common=await screen.findByRole('button',{name:'1 用户消息'})
  fireEvent.click(common)
  await screen.findByText('shared body')
  rerender(<RequestContextEntries attempt="a" snapshot="second" read={read}/>)
  await screen.findByRole('button',{name:'2 模型消息'})
  expect(screen.getByRole('button',{name:'1 用户消息'})).toBe(common)
  expect(common.getAttribute('aria-expanded')).toBe('true')
  expect(screen.getByText('shared body')).toBeTruthy()
  expect(read.mock.calls.map(call=>call.slice(1,3))).toEqual([['first',undefined],['first',1],['second',undefined]])
  rerender(<RequestContextEntries attempt="a" snapshot="third" read={read}/>)
  await waitFor(()=>expect(screen.getByRole('button',{name:'1 用户消息'})).not.toBe(common))
  const changed=screen.getByRole('button',{name:'1 用户消息'})
  expect(changed).not.toBe(common)
  expect(changed.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(changed)
  await screen.findByText('changed body')
})

it('presents runtime and handoff sources as expandable request rows',async()=>{
  const entries=[{index:1,carrier:'messages',role:'user',origin:{kind:'runtime',id:'execution-state',revision:'admitted',delivery:'text'}},
    {index:2,carrier:'messages',role:'user',origin:{kind:'handoff',id:'selected-task-handoff',revision:'admitted',delivery:'text'}}]
  const read=vi.fn(async (_attempt:string,_ref:string,index?:number)=>index===undefined
    ? {schema:'capstone-model-context-snapshot/1',total_entries:entries.length,entries}
    : {entry:{index,text:'admitted handoff body'}})
  render(<RequestContextEntries attempt="a" snapshot="now" read={read}/>)
  await screen.findByRole('button',{name:/1 运行环境/})
  fireEvent.click(screen.getByRole('button',{name:/2 任务交接/}))
  expect(await screen.findByText('admitted handoff body')).toBeTruthy()
  expect(read.mock.calls.map(call=>call[2])).toEqual([undefined,2])
  expect(screen.queryByLabelText('按来源筛选')).toBeNull()
})

it('formats and highlights JSON while preserving the captured values',async()=>{
  const entry={index:1,carrier:'tools',role:'definition',name:'example'}
  const raw='{"id":9007199254740993,"options":[true,null,"a\\n"],"id":-1.5e2}'
  const read=vi.fn(async (_attempt:string,_ref:string,index?:number)=>index===undefined
    ? {schema:'capstone-model-context-snapshot/1',total_entries:1,entries:[entry]}
    : {entry:{index,text:raw}})
  const {container}=render(<RequestContextEntries attempt="a" snapshot="now" category="tools" read={read}/>)
  fireEvent.click(await screen.findByRole('button',{name:'1 example'}))
  const json=await screen.findByLabelText('JSON 正文')
  expect(json.textContent).toBe('{\n  "id": 9007199254740993,\n  "options": [\n    true,\n    null,\n    "a\\n"\n  ],\n  "id": -1.5e2\n}')
  expect(container.querySelectorAll('.context-json-key')).toHaveLength(3)
  expect(container.querySelector('.context-json-number')?.textContent).toBe('9007199254740993')
})

it('reads the correct bodies only when a comparison item opens',async()=>{
  const system={carrier:'system',role:'system',source_id:'system-policy'}
  const rows={
    before:[{...system,index:8,digest:'a'.repeat(64)},{index:9,carrier:'tools',role:'definition',name:'retired'}],
    now:[{...system,index:3,digest:'b'.repeat(64)},{index:4,carrier:'tools',role:'definition',name:'added'}],
  }
  const texts:Record<string,string>={'before:8':'old policy','now:3':'new policy','before:9':'old tool','now:4':'new tool'}
  const read=vi.fn(async (_attempt:string,ref:string,index?:number)=>index===undefined
    ? {schema:'capstone-model-context-snapshot/1',total_entries:2,entries:rows[ref as keyof typeof rows]}
    : {entry:{index,text:texts[`${ref}:${index}`]}})
  render(<RequestContextEntries attempt="a" snapshot="now" previous="before" read={read}/>)
  fireEvent.click(await screen.findByRole('button',{name:'对比上一请求'}))
  fireEvent.click(await screen.findByRole('button',{name:'改写 · 系统提示'}))
  expect(await screen.findByText('old policy')).toBeTruthy()
  expect(await screen.findByText('new policy')).toBeTruthy()
  fireEvent.click(await screen.findByRole('button',{name:/移除.*retired/}))
  expect(await screen.findByText('old tool')).toBeTruthy()
  fireEvent.click(await screen.findByRole('button',{name:/新增.*added/}))
  expect(await screen.findByText('new tool')).toBeTruthy()
  expect(read.mock.calls.map(call=>[call[1],call[2]])).toEqual([
    ['now',undefined],['before',undefined],['before',8],['now',3],['before',9],['now',4],
  ])
})

it('shows every captured entry in order while loading bodies on demand',async()=>{
  const entries=Array.from({length:22},(_,i)=>({index:i+1,carrier:'messages',role:'user'}))
  const read=vi.fn(async()=>({schema:'capstone-model-context-snapshot/1',total_entries:entries.length,entries}))
  render(<RequestContextEntries attempt="a" snapshot="now" read={read}/>)
  expect(await screen.findByRole('button',{name:'22 用户消息'})).toBeTruthy()
  expect(screen.getAllByRole('button').map(button=>button.getAttribute('aria-label'))).toEqual(
    entries.map(entry=>`${entry.index} 用户消息`))
  expect(read).toHaveBeenCalledTimes(1)
})

it('keeps request groups separate and uses recorded message boundaries',async()=>{
  const entries=[
    {index:1,carrier:'system',role:'system'},
    {index:2,carrier:'tools',role:'definition',name:'read'},
    {index:3,carrier:'messages',role:'assistant',message_index:1,block_index:1,preview:'I will read the file.'},
    {index:4,carrier:'messages',role:'toolCall',message_index:1,block_index:2,name:'read'},
    {index:5,carrier:'tool_results',role:'toolResult',message_index:2,block_index:1,name:'read'},
  ]
  const read=vi.fn(async()=>({schema:'capstone-model-context-snapshot/1',total_entries:entries.length,entries}))
  const {container}=render(<RequestContextEntries attempt="a" snapshot="now" read={read}/>)
  await screen.findByText('I will read the file.')
  expect([...container.querySelectorAll('details.context-input-group')].every(group=>!group.hasAttribute('open'))).toBe(true)
  expect([...container.querySelectorAll('.context-input-message')].map(group=>group.querySelectorAll('ol > li').length)).toEqual([2,1])
  expect(read).toHaveBeenCalledTimes(1)
})

it('shows per-entry estimated_tokens with projected_bytes fallback, supports search/sort/truncated filter, and expands multiple entries simultaneously',async()=>{
  const entries=[
    {index:1,carrier:'system',role:'system',estimated_tokens:120,projected_bytes:480,truncated:false,redacted:false,preview:'system instructions'},
    {index:2,carrier:'messages',role:'user',message_index:1,block_index:1,projected_bytes:800,truncated:true,redacted:false,preview:'alpha fault data'},
    {index:3,carrier:'messages',role:'assistant',message_index:2,block_index:1,estimated_tokens:50,projected_bytes:120,truncated:false,redacted:true,preview:'beta summary'},
  ]
  const read=vi.fn(async (_attempt:string,_ref:string,index?:number)=>index===undefined
    ? {schema:'capstone-model-context-snapshot/1',total_entries:3,entries}
    : {entry:{index,text:`body-${index}`}})
  render(<RequestContextEntries attempt="a" snapshot="now" read={read}/>)

  // Displays explicit estimated_tokens badge and byte-based fallback badge
  expect(await screen.findByText(/120\s*tok/)).toBeTruthy()
  expect(screen.getByText(/200\s*tok\s*·\s*按字节估算/)).toBeTruthy()

  // Multi-entry simultaneous expand keeps both bodies mounted
  fireEvent.click(screen.getByRole('button',{name:'2 用户消息'}))
  expect(await screen.findByText('body-2')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'3 模型消息'}))
  expect(await screen.findByText('body-3')).toBeTruthy()
  expect(screen.getByText('body-2')).toBeTruthy()

  // Keyword search filters visible items
  const search=screen.getByRole('searchbox',{name:'搜索请求条目'})
  fireEvent.change(search,{target:{value:'alpha'}})
  expect(screen.getByRole('button',{name:'2 用户消息'})).toBeTruthy()
  expect(screen.queryByRole('button',{name:'3 模型消息'})).toBeNull()
  fireEvent.change(search,{target:{value:''}})

  // Sort toggle switches to token descending order (200 -> 50 within messages)
  const sort=screen.getByLabelText('排序方式')
  fireEvent.change(sort,{target:{value:'tokens-desc'}})
  const messageButtons=screen.getAllByRole('button').filter(b=>b.getAttribute('aria-label')?.endsWith('消息'))
  expect(messageButtons.map(b=>b.getAttribute('aria-label'))).toEqual(['2 用户消息','3 模型消息'])

  // Truncated/redacted filter isolates matching rows cleanly
  fireEvent.click(screen.getByRole('checkbox',{name:'仅看截断/遮蔽'}))
  expect(screen.getByRole('button',{name:'2 用户消息'})).toBeTruthy()
  expect(screen.getByRole('button',{name:'3 模型消息'})).toBeTruthy()
})

it('supports comparing against any candidate request via selector',async()=>{
  const rows={
    r1:[{index:1,carrier:'system',role:'system',digest:'a'.repeat(64)}],
    r2:[{index:1,carrier:'system',role:'system',digest:'b'.repeat(64)},{index:2,carrier:'messages',role:'user',digest:'c'.repeat(64)}],
  }
  const read=vi.fn(async (_attempt:string,ref:string,index?:number)=>index===undefined
    ? {schema:'capstone-model-context-snapshot/1',total_entries:rows[ref as keyof typeof rows].length,entries:rows[ref as keyof typeof rows]}
    : {entry:{index,text:`${ref}-${index}`}})
  render(<RequestContextEntries attempt="a" snapshot="r2" previous="r1" compareCandidates={[{ref:'r1',attempt:'a',label:'请求 #1'}]} read={read}/>)
  await screen.findByRole('button',{name:'2 用户消息'})
  fireEvent.change(screen.getByLabelText('选择对比请求'),{target:{value:'a:r1'}})
  fireEvent.click(screen.getByRole('button',{name:'对比上一请求'}))
  expect(await screen.findByRole('button',{name:'新增 · 用户消息'})).toBeTruthy()
})
