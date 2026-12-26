import { describe, expect, it } from 'vitest'
import { parseInputCommand, buildInputSubmission, readInputDraft, writeInputDraft,parseInputCatalog,inputDraftError } from './threadInput'
import {parseProductRef} from './threadProducts'

describe('typed composer input', () => {
  it('does not silently turn an unknown explicit execution mode into aligned work', () => {
    const draft = {mode:'capstone' as const, context:{include_refs:[],exclude_refs:[]}, work_mode:'unknown' as never}
    expect(inputDraftError(draft)).toBe('工作模式无效')
    expect(() => buildInputSubmission('Explain',draft)).toThrow('工作模式无效')
  })
  it('preserves the server deployment gate and rejects a non-boolean gate',()=>{
    const base={schema:'capstone-thread-input-catalog/1',revision:'r',objects:[],materials:[],resource_profiles:{},operations:[]}
    expect(parseInputCatalog({...base,resource_management:{enabled:false}}).resource_management?.enabled).toBe(false)
    expect(()=>parseInputCatalog({...base,resource_management:{enabled:'false'}})).toThrow('资源管理配置无效')
  })
  it('uses deployment catalog defaults and rejects missing or disabled saved profiles',()=>{
    const base={schema:'capstone-thread-input-catalog/1',revision:'r',objects:[],materials:[],resource_profiles:{},operations:[]}
    const catalog=parseInputCatalog({...base,llm_profiles:{default_profile_id:'intranet',profiles:[{id:'intranet',label:'Server default',model:'dsv4',available:true},{id:'custom',label:'Custom',model:'',available:false}]}})
    expect(catalog.llm_profiles?.default_profile_id).toBe('intranet')
    const draft={mode:'capstone' as const,context:{include_refs:[],exclude_refs:[]},llm_profile_id:'intranet'}
    expect(inputDraftError(draft,catalog)).toBeUndefined()
    expect(inputDraftError({...draft,llm_profile_id:'custom'},catalog)).toContain('未配置')
    expect(inputDraftError({...draft,llm_profile_id:'removed'},catalog)).toContain('已从预设目录移除')
    expect(()=>parseInputCatalog({...base,llm_profiles:{default_profile_id:'missing',profiles:[]}})).toThrow()
    expect(()=>buildInputSubmission('text',{...draft,llm_profile_id:'https://caller'})).toThrow()
  })
  it('retains a session LLM choice across refresh and freezes the submitted ID',()=>{
    const state={mode:'capstone' as const,llm_profile_id:'internal-choice',context:{include_refs:[],exclude_refs:[]}}
    writeInputDraft('session-llm-one',state)
    expect(readInputDraft('session-llm-one')?.llm_profile_id).toBe('internal-choice')
    expect(readInputDraft('session-llm-other')?.llm_profile_id).toBeUndefined()
    const submitted=buildInputSubmission('hello',state)
    state.llm_profile_id='other-choice'
    expect(submitted.llm_profile_id).toBe('internal-choice')
  })
  it('stores and submits exact historical product versions without turning them into current evidence',()=>{
    const ref=parseProductRef({schema:'capstone-product-ref/1',thread_id:'thr_one',product_id:'delivery_one',origin:'task_delivery',scope:'task',event_seq:12,revision:2,digest:'a'.repeat(64),work_id:'old_work',attempt_id:'old_attempt',producer_attempt_id:null})
    const state={mode:'capstone' as const,context:{include_refs:[],exclude_refs:[]},context_product_refs:[{ref,purpose:'historical-context' as const}]}
    expect(buildInputSubmission('继续分析',state).context_product_refs).toEqual(state.context_product_refs)
    writeInputDraft('product-test',state)
    expect(readInputDraft('product-test')?.context_product_refs).toEqual(state.context_product_refs)
    expect(()=>buildInputSubmission('继续分析',{...state,context_product_refs:[...state.context_product_refs,...state.context_product_refs]})).toThrow()
  })
  it('retains explicit material choices while absence keeps session defaults', () => {
    const state = {mode: 'capstone' as const, context: {include_refs: [], exclude_refs: []},
      material_refs: ['material_' + 'a'.repeat(32)]}
    expect(buildInputSubmission('Read', state).material_refs).toEqual(state.material_refs)
    writeInputDraft('material-test', state)
    expect(readInputDraft('material-test')?.material_refs).toEqual(state.material_refs)
    expect(buildInputSubmission('Read', {mode: 'capstone', context: state.context})).not.toHaveProperty('material_refs')
  })
  it('parses only a leading standalone command position', () => {
    expect(parseInputCommand('/skills')).toEqual({ kind: 'skills', rest: '' })
    expect(parseInputCommand('/context task')).toEqual({ kind: 'context', rest: 'task' })
    expect(parseInputCommand('/skill:power-a explain')).toEqual({ kind: 'skill', name: 'power-a', rest: 'explain' })
    for (const text of ['/debug 查失败记录', '/tmp/path', 'read /skills', '```\n/skills\n```', 'https://host/skills', ' /skills']) expect(parseInputCommand(text)).toBeNull()
    expect(parseInputCommand('/unknown')).toEqual({ kind: 'unknown', name: 'unknown', rest: '' })
  })
  it('retains resource identity, context choices and role through storage', () => {
    const state = { mode: 'capstone' as const, skill: { id: 'a', version: 'v1', role: 'delegated_pi' as const, revision: 'exact' },
      context: { include_refs: ['current'], exclude_refs: ['old'] }, literal: true }
    writeInputDraft('input-test', state)
    expect(readInputDraft('input-test')).toEqual(state)
    expect(buildInputSubmission(' task ', state)).toEqual({
      input: { kind: 'skill_invocation', text: ' task ', skill_id: 'a', skill_version: 'v1' },
      resource_profile: { profile_id: 'delegated_pi', revision: 'exact' }, context_selection: state.context,
    })
    expect(() => buildInputSubmission('task', { ...state, mode: 'pi_reference' })).toThrow(/重新选择/)
  })
  it('retains explicit aligned work_mode across draft persistence and composer submission', () => {
    const baseCatalog = { schema: 'capstone-thread-input-catalog/1', revision: 'r', objects: [], materials: [], resource_profiles: {}, operations: [] }
    expect(parseInputCatalog({ ...baseCatalog, alignment_mode: { enabled: true, auto_continue_seconds: 45 } }).alignment_mode).toEqual({ enabled: true, auto_continue_seconds: 45 })
    expect(() => parseInputCatalog({ ...baseCatalog, alignment_mode: { enabled: 'yes' } })).toThrow('对齐模式配置无效')
    for (const invalid of [-1, 1.5, '30', 601]) {
      expect(() => parseInputCatalog({ ...baseCatalog, alignment_mode: { enabled: true, auto_continue_seconds: invalid } })).toThrow('对齐模式配置无效')
    }

    const aligned = { mode: 'capstone' as const, work_mode: 'aligned' as const, context: { include_refs: [], exclude_refs: [] } }
    writeInputDraft('aligned-session', aligned)
    expect(readInputDraft('aligned-session')?.work_mode).toBe('aligned')
    expect(buildInputSubmission('查询变电站', aligned).work_mode).toBe('aligned')
    expect(buildInputSubmission('查询变电站', aligned, false).work_mode).toBe('standard')
    const disabled = { ...aligned, work_mode: 'standard' as const }
    writeInputDraft('disabled-session', disabled)
    expect(readInputDraft('disabled-session')?.work_mode).toBe('standard')
    expect(buildInputSubmission('查询变电站', disabled).work_mode).toBe('standard')
    expect(buildInputSubmission('查询变电站', disabled, null).work_mode).toBe('standard')
    expect(buildInputSubmission('查询变电站', { ...disabled, mode: 'pi_reference' })).not.toHaveProperty('work_mode')
    sessionStorage.setItem('invalid-session.input',JSON.stringify({...aligned,work_mode:'unverified'}))
    expect(readInputDraft('invalid-session')).toBeUndefined()
    // Default capstone text draft uses aligned execution when capability is enabled,
    // and falls back cleanly when disabled or explicitly set to standard.
    expect(buildInputSubmission('查询变电站', { mode: 'capstone', context: aligned.context }, true).work_mode).toBe('aligned')
    expect(buildInputSubmission('查询变电站', { mode: 'capstone', context: aligned.context }, false).work_mode).toBe('standard')
    expect(buildInputSubmission('查询变电站', { mode: 'capstone', context: aligned.context }, null)).not.toHaveProperty('work_mode')
  })
})

it('never converts restrictive drafts to an executable instruction',async()=>{
  const {buildSendMessageCommand}=await import('./threadWorkProtocol')
  const draft={mode:'capstone' as const,work_mode:'answer_only' as const,context:{include_refs:[],exclude_refs:[]}}
  for(const published of [true,false,null]){
    const submission=buildInputSubmission('Explain',draft,published)
    expect(submission.work_mode).toBe('answer_only')
    const args=['thread','run','cmd','idem','new',0,'Explain'] as const
    expect(buildSendMessageCommand(...args,submission).payload.work_mode).toBe('answer_only')
    expect(()=>buildSendMessageCommand(...args,submission,'source')).toThrow('工具已禁用')
    expect(()=>buildSendMessageCommand(...args,{...submission,attachment_refs:['resource_'+'a'.repeat(32)]})).toThrow('工具已禁用')
  }
  for(const changed of [{...draft,mode:'pi_reference' as const},{...draft,context:{include_refs:['model'],exclude_refs:[]}}]){
    expect(inputDraftError(changed)).toContain('工具已禁用')
    expect(()=>buildInputSubmission('Explain',changed)).toThrow('工具已禁用')
  }
})
