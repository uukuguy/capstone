import {describe,it,expect,vi} from 'vitest'
import {sampleDiagramView as view} from './networkFixture'
import {lineReferences,taskScene} from './workspaceScenes'
import type {ResultProjection,EventEnvelope} from './threadProtocol'
import {CopilotScenes} from './copilot'

const scope={threadId:'thr_one',runId:'run_one',attemptId:'attempt_one'}
const context={id:'ctx_one',modelId:view.diagram.model.id,modelRevision:view.diagram.model.revision,
  implementationFamily:'pypsa',selectionRevision:'one',enabledProfiles:[]}
const result:ResultProjection={...scope,turnId:'turn_one',resultId:'one',resultRef:'result:one',evidenceRefs:['evidence:one'],
  modelId:context.modelId,modelContextId:context.id,modelRevision:context.modelRevision,status:'completed',
  source:{implementationFamily:'pypsa',capabilityId:'power',domainPackId:'power'},
  summary:[],tables:[],elementRefs:[{elementKind:'line',elementId:'line:1'}]}

describe('workspace copilot references',()=>{
  it('labels the referenced execution from its own ledger and scopes progress questions to it',()=>{
    const completion:EventEnvelope={...scope,eventId:'evt',eventVersion:1,eventType:'attempt_completed',
      occurredAt:'now',visibility:'public',payload:{},eventSeq:17}
    const scene=taskScene(scope,undefined,[completion,{...completion,attemptId:'unrelated',eventType:'attempt_failed'}],
      [],async()=>true,()=>true)
    expect(scene.current.label).toContain('主任务 · 已完成')
    expect(scene.current.data.status).toBe('completed')
    expect(scene.suggestions.every(item=>item.prompt.includes(scope.attemptId))).toBe(true)
  })
  it('accepts only exact line identities with a matching diagram and authority lineage',()=>{
    const refs=lineReferences(scope,context,view,[result])
    expect(refs).toHaveLength(1)
    expect(refs[0].data).toMatchObject({...scope,elementId:'line:1',from:'DE0',to:'DE1',evidence:['evidence:one']})
    for(const patch of [{threadId:'other'},{attemptId:'other'},{runId:'other'},{modelId:'other'},
      {modelContextId:'other'},{modelRevision:'other'},{evidenceRefs:[]},{resultRef:undefined},
      {source:{...result.source,implementationFamily:'other'}},
      {elementRefs:[{elementKind:'line',elementId:'Line 1'}]},
      {elementRefs:[{elementKind:'line',elementId:'transformer:2'}]}]){
      expect(lineReferences(scope,context,view,[{...result,...patch}])).toEqual([])
    }
    expect(lineReferences(scope,context,{...view,layer:{...view.layer,diagram_ref:'other'}},[result])).toEqual([])
  })
  it('preserves separate candidates and excludes overlays attributed to another result',()=>{
    const overlay={metric:'loading_percent',unit:'%',sourceRef:'result:one',values:[{elementId:'line:1',value:78}]}
    const other={...result,resultRef:'result:two',overlay}
    const refs=lineReferences(scope,context,view,[{...result,overlay},other])
    expect(refs[0].key).not.toBe(refs[1].key)
    expect(refs[0].data.value).toBe(78)
    expect(refs[1].data.value).toBeUndefined()
  })
  it('projects bounded public events without payloads and checks navigation outcome',async()=>{
    const event:EventEnvelope={...scope,eventId:'evt',eventVersion:1,eventType:'attempt_started',
      occurredAt:'now',visibility:'public',payload:{private:'excluded'},eventSeq:1}
    const locate=vi.fn(async()=>false)
    const scene=taskScene(scope,undefined,[event,{...event,attemptId:'other'},
      {...event,visibility:'diagnostic'}],[result],locate,()=>true)
    expect(scene.current.data.events).toEqual([{seq:1,type:'attempt_started',time:'now'}])
    const registry=new CopilotScenes()
    registry.register(scene)
    expect((await registry.invoke(scene,'locate')).status).toBe('failed')
    expect(locate).toHaveBeenCalledOnce()
  })
})
