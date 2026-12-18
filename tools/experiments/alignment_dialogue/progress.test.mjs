import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {updates} from './progress.mjs'
import {publication} from './publication.mjs'

const thread='thread', attempt='attempt'
const event=(n,change={})=>({eventType:'runtime_event',visibility:'public',threadId:thread,attemptId:attempt,
  eventSeq:n,payload:{native_type:'reader_update',update:{schema:'capstone-reader-update/1',
    id:'u'+n,thread,attempt,author:'model',kind:'finding',text:'核验 '+n,revision:1,...change}}})
const project=events=>updates(events,thread,attempt).map(r=>r.id)

test('replay across reconnect, out of order arrival and terminal boundary',()=>{
  const events=[event(6),event(1),event(1),event(2,{text:'核验 1'}),event(3,{revision:2}),
    event(4),{...event(5),eventType:'attempt_cancelled'}]
  assert.deepEqual(project(events),['u1','u3'])
})

test('no diagnostic, nested process, foreign scope, tool or answer text',()=>{
  assert.deepEqual(project([{...event(1),visibility:'diagnostic'},event(2,{attempt:'other'}),
    {...event(3),threadId:'other'},event(4,{thread:'other'}),event(5,{text:'<capstone-answer>'}),
    ...['assistant_process_delta','assistant_thinking_delta','assistant_text_delta','tool_completed']
      .map(eventType=>({...event(6),eventType})),event(7,{text:'a'.repeat(241)})]),[])
})

test('only the host may acknowledge a correction',()=>{
  assert.deepEqual(project([event(1,{kind:'applied'}),event(2,{kind:'queued',author:'host'}),
    event(3,{kind:'applied',author:'host',revision:2})]),['u2','u3'])
})

test('preserve real model errors and exercise the proposed publication policy',()=>{
  const trials=JSON.parse(readFileSync(new URL('trials.json',import.meta.url)))
  const state={active:true,revision:1,changed:true,approvedForReader:true}
  const send=(name,i,extra)=>publication({...state,...extra},{...trials[name][i].result,revision:1})
  assert.equal(send('dialogue',0,{approvedForReader:false}),'silent')
  const arm='dialogue-grounded'
  assert.equal(send(arm,0,{}),'update')
  assert.equal(send(arm,1,{changed:false}),'silent')
  assert.equal(send(arm,2,{revision:2}),'silent')
  assert.equal(send(arm,3,{}),'unresolved')
  assert.equal(send(arm,3,{actionableChoice:true,optionCount:2,hasGrounding:true}),'manual')
  assert.equal(trials[arm][4].result.decision,'ask')
  assert.equal(send(arm,4,{blocked:true}),'limited')
  assert.equal(send(arm,4,{blocked:true,independentWork:true}),'continue')
})
