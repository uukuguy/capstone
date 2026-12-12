import {describe, expect, it, vi} from 'vitest'
import {CopilotScenes, resolveScene, type CopilotScene} from './scenes'
import {actionOffers,parseActionOffer} from './actionOffers'

function moduleFor(id:string, revision='1'):CopilotScene {
  const refs = ['a','b'].map(key=>({key,label:key,data:{id,key}}))
  return {id,revision,current:refs[1],resolve:key=>refs.find(ref=>ref.key===key),
    authorize:()=>true,suggestions:[],tools:[],
    actions:[{id:'open',label:'Open',permission:'navigate',run:vi.fn(()=>'Opened')}]}
}

describe('host scene registration',()=>{
  it('accepts only a submitted offer and refuses a candidate rebound to the same action id',async()=>{
    const host=new CopilotScenes(),scene=moduleFor('grid')
    scene.actions[0].candidate='line:1'
    const remove=host.register(scene)
    const [{token}]=actionOffers([{scene,reference:scene.current}])
    const content='等待确认\n[[capstone:'+token+']]'
    expect(parseActionOffer(content,[token])).toEqual({token,text:'等待确认'})
    expect(parseActionOffer(content,[])).toBeNull()
    expect(parseActionOffer(content+' extra',[token])).toBeNull()
    expect(actionOffers([{scene}])).toEqual([])
    remove()
    const next=moduleFor('grid')
    next.actions[0].candidate='line:2'
    host.register(next)
    expect(actionOffers([{scene:next,reference:next.current}])[0].token).not.toBe(token)
    expect((await host.invoke(scene,'open')).status).toBe('unavailable')
    expect(next.actions[0].run).not.toHaveBeenCalled()
  })
  it('isolates independent registries and unregisters only the departing module',()=>{
    const host=new CopilotScenes(),other=new CopilotScenes()
    const notify=vi.fn(),unsubscribe=host.subscribe(notify)
    const remove=host.register(moduleFor('task'))
    host.register(moduleFor('grid'))
    expect(()=>host.register(moduleFor('grid'))).toThrow()
    expect(other.snapshot()).toEqual([])
    expect(host.snapshot()).toHaveLength(2)
    remove()
    expect(host.snapshot().map(item=>item.id)).toEqual(['grid'])
    expect(notify).toHaveBeenCalledTimes(3)
    unsubscribe()
  })
  it('distinguishes follow, pin, removal, invalidation and revoked read access',()=>{
    const scene=moduleFor('grid')
    expect(resolveScene(scene)?.key).toBe('b')
    expect(resolveScene(scene,{pin:'a',excluded:[]})?.key).toBe('a')
    expect(resolveScene(scene,{pin:'unknown',excluded:[]})).toBeUndefined()
    expect(resolveScene(scene,{excluded:['b']})).toBeUndefined()
    expect(resolveScene({...scene,authorize:()=>false})).toBeUndefined()
    expect(resolveScene({...scene,resolve:()=>scene.current},{pin:'a',excluded:[]})).toBeUndefined()
  })
  it('checks live permissions and revisions and never executes a caller callback',async()=>{
    const host=new CopilotScenes(),scene=moduleFor('grid')
    const remove=host.register(scene)
    const receipt=await host.invoke(moduleFor('grid'),'open')
    expect(receipt.status).toBe('applied')
    expect(scene.actions[0].run).toHaveBeenCalledWith(receipt.requestId)
    scene.authorize=()=>false
    expect((await host.invoke(scene,'open')).status).toBe('unavailable')
    remove()
    const next=moduleFor('grid','2')
    host.register(next)
    expect((await host.invoke(scene,'open')).status).toBe('unavailable')
    expect((await host.invoke(next,'unknown')).status).toBe('unavailable')
    expect(next.actions[0].run).not.toHaveBeenCalled()
  })
  it('rejects stale async acknowledgements and keeps internal errors private',async()=>{
    const host=new CopilotScenes(),scene=moduleFor('task')
    const remove=host.register(scene)
    scene.actions[0].run=async()=>{throw new Error('internal details')}
    const result=await host.invoke(scene,'open')
    expect(result.status).toBe('failed')
    expect(JSON.stringify(result)).not.toContain('internal details')
    scene.actions[0].run=async()=>{remove();return 'Opened'}
    expect((await host.invoke(scene,'open')).status).toBe('unavailable')
  })
})
