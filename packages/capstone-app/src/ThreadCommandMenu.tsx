import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode,type RefObject } from 'react'
import { useAui, useAuiState } from '@assistant-ui/react'
import { Sparkles, CircleCheck, CircleAlert, MessageSquare, Target, Workflow } from 'lucide-react'
import { parseInputCommand, skillCompatible, inputDraftError, type InputCatalog, type InputDraft, type SkillChoice, type SkillRole } from './threadInput'
import ThreadContextPanel from './ThreadContextPanel'
import LlmProfileMenu from './LlmProfileMenu'
import {missionObjectiveFromInput} from './missions'
import {goalObjectiveFromInput} from './goalMode'
import {isHandoffInstruction,isTakeoverInstruction} from './threadWorkProtocol'
import './taskPlanWorkbench.css'

export const DebugCommandAvailable=createContext(false)
const debugCommand={text:"/debug",label:"让 Pi 排查当前会话的问题"}
const commands = [{ text: '/skills', label: '查看已安装技能' }, { text: '/context', label: '查看与选择上下文' }, {text:'/goal',label:'设置持续目标与执行预算'},{text:'/mission',label:'用初步意图创建 Mission'}]
const skillLabels: Record<string, {name: string; description: string}> = {
  'capstone-brainstorming': {name: '问题梳理', description: '澄清分析目标、范围与可行路径。'},
  'capstone-task-planning-and-tracking': {name: '任务规划与跟踪', description: '组织调查任务，跟踪进展和待解决问题。'},
  'capstone-systematic-debugging': {name: '系统排查', description: '围绕证据提出假设，逐步定位问题原因。'},
  'capstone-verification-before-completion': {name: '结论核验', description: '交付前核对结果、依据和未完成事项。'},
  'capstone-data-investigation': {name: '数据调查', description: '根据问题选择数据，组织有边界的调查分析。'},
  'capstone-data-quality-and-comparability': {name: '数据质量与可比性', description: '检查数据质量、口径、单位和时间范围是否可比较。'},
  'anthropic-explore-data': {name: '数据体检', description: '检查数据结构、缺失、重复和分布，提出后续分析建议。'},
  'powerskills-pandapower': {name: '电网分析', description: '辅助检查电网模型、潮流结果与运行约束。'},
}
export default function ThreadCommandMenu({ children, catalog, loading, passthrough=false, onRefresh, draft, onChange, disabled, onBeforeChange,contextTriggerRef,onRemoveMaterial,onManageContext }: {
  children: ReactNode | ((tools: ReactNode, openContextManager: () => void) => ReactNode); catalog?: InputCatalog; loading?: boolean; onRefresh?: () => void; draft: InputDraft; onChange: (value: InputDraft) => void; disabled?: boolean; passthrough?:boolean; onBeforeChange?: () => boolean
  contextTriggerRef?:RefObject<HTMLButtonElement|null>;onRemoveMaterial?:(id:string)=>Promise<void>;onManageContext?:()=>void
}) {
  const aui = useAui()
  const text = useAuiState(state => state.composer.text)
  const [panel, setPanel] = useState<'skills' | 'context' | 'unknown' | null>(null)
  const [modeMenuOpen, setModeMenuOpen] = useState(false)
  const [dismissed, setDismissed] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [index, setIndex] = useState(0)
  const [panelHeight, setPanelHeight] = useState<number>()
  const root = useRef<HTMLDivElement>(null)
  const composing = useRef(false)
  const availableCommands=useContext(DebugCommandAvailable)?[...commands,debugCommand]:commands
  const candidates = !disabled && text.startsWith('/') && /^\/[a-z]*$/.test(text) && text !== dismissed && !panel
    ? availableCommands.filter(item => item.text.startsWith(text)) : []
  const allSkills = Object.entries(catalog?.resource_profiles || {}).flatMap(([role, profile]) => profile!.resources
    .filter(resource => resource.kind === 'skill' && skillCompatible({ role } as SkillChoice, draft.mode))
    .map(resource => ({ ...resource, role: role as SkillRole, revision: profile!.revision })))
  const skills = allSkills.filter(skill => skill.installed === true).filter(skill => `${skillLabels[skill.id]?.name || ''} ${skill.id} ${skill.native_name || ''} ${skill.description || ''} ${skill.source}`.toLowerCase().includes(search.toLowerCase()))
    .sort((left,right)=>(left.native_name||left.id).localeCompare(right.native_name||right.id,'en',{sensitivity:'base'})||left.id.localeCompare(right.id,'en'))
  const panelVisible = Boolean(panel || candidates.length)
  useLayoutEffect(() => {
    if (!panelVisible || !root.current) return
    const controls = root.current
    const boundaries = [controls.closest('.capstone-assistant-thread'), controls.closest('.thread-chat-pane')]
      .filter((element): element is Element => element !== null)
    const measure = () => {
      // The panel opens above the controls, inside the thread's clipping bounds.
      const top = Math.max(8, ...boundaries.map(element => element.getBoundingClientRect().top + 8))
      setPanelHeight(Math.max(0, controls.getBoundingClientRect().top - top - 8))
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? undefined : new ResizeObserver(measure)
    observer?.observe(controls)
    boundaries.forEach(element => observer?.observe(element))
    window.addEventListener('resize', measure)
    document.addEventListener('scroll', measure, true)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', measure)
      document.removeEventListener('scroll', measure, true)
    }
  }, [panelVisible])
  const focus = () => root.current?.querySelector<HTMLTextAreaElement>('textarea')?.focus({ preventScroll: true })
  const taskMode: 'normal' | 'goal' | 'mission' = /^\/goal(?:\s|$)/.test(text) ? 'goal' : /^\/mission(?:\s|$)/.test(text) ? 'mission' : 'normal'
  function close() { setPanel(null); setModeMenuOpen(false); setDismissed(text); focus() }
  function open(value: 'skills' | 'context') {
    if (value === 'context' && onManageContext && (typeof window === 'undefined' || window.innerWidth >= 768)) {
      setPanel(null)
      setModeMenuOpen(false)
      setDismissed(text)
      onRefresh?.()
      onManageContext()
      return
    }
    setModeMenuOpen(false)
    setPanel(value)
    setSearch('')
    onRefresh?.()
  }
  function applyTaskMode(next: 'normal' | 'goal' | 'mission') {
    if (disabled || passthrough) return
    const currentText = aui.composer.getState().text
    const body = currentText.replace(/^(?:\/goal|\/mission)(?:\s+|$)/, '')
    const updated = next === 'normal' ? body : `/${next} ${body}`
    aui.composer.setText(updated)
    setModeMenuOpen(false)
    focus()
  }
  function select(skill: typeof allSkills[number], rest?: string) {
    if (disabled || onBeforeChange?.() === false) return
    onChange({ ...draft, literal: false, skill: { id: skill.id, version: skill.version, role: skill.role, revision: skill.revision } })
    if (rest !== undefined) aui.composer.setText(rest)
    close()
  }
  function consumeCommand(): boolean {
    if (draft.literal) return false
    if(passthrough||goalObjectiveFromInput(text)!==null||missionObjectiveFromInput(text)!==null||isHandoffInstruction(text)||isTakeoverInstruction(text))return false
    const command = parseInputCommand(text)
    if (!command) return false
    if (disabled) return true
    if (command.kind === 'skills' || command.kind === 'context') { aui.composer.setText(command.rest); open(command.kind); return true }
    if (command.kind === 'skill') {
      const byId = allSkills.filter(skill => skill.id === command.name)
      const matching = byId.length ? byId : allSkills.filter(skill => skill.native_name === command.name)
      if (matching.length === 1 && matching[0].ready) select(matching[0], command.rest)
      else { open('skills'); setSearch(command.name) }
      return true
    }
    setPanel('unknown'); return true
  }
  useEffect(() => {
    if (!panel && !candidates.length && !modeMenuOpen) return
    const outside = (event: PointerEvent) => { if (event.target instanceof Node && !root.current?.contains(event.target)) { setPanel(null); setModeMenuOpen(false); setDismissed(text) } }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [panel, candidates.length, modeMenuOpen, text])
  const draftError = inputDraftError(draft, catalog)
  const modeOptions: { id: 'normal' | 'goal' | 'mission'; label: string; hint: string }[] = [
    { id: 'normal', label: '普通对话', hint: '单轮问答' },
    { id: 'goal', label: 'Goal 持续目标', hint: '/goal' },
    { id: 'mission', label: 'Mission 多任务协同', hint: '/mission' },
  ]
  const modeButtonLabel = taskMode === 'goal' ? 'Goal' : taskMode === 'mission' ? 'Mission' : '普通'
  const inputTools = <div className="thread-input-tools">
      <div className="composer-mode-picker">
        <button
          type="button"
          className="thread-settings-trigger"
          aria-label="任务模式"
          aria-haspopup="menu"
          aria-expanded={modeMenuOpen}
          title="切换普通对话 / Goal / Mission 模式"
          disabled={disabled || passthrough}
          onClick={() => { setPanel(null); setModeMenuOpen(openNow => !openNow) }}
        >
          {taskMode === 'goal' ? <Target aria-hidden="true" size={15} /> : taskMode === 'mission' ? <Workflow aria-hidden="true" size={15} /> : <MessageSquare aria-hidden="true" size={15} />}
          <span>{modeButtonLabel}</span>
        </button>
        {modeMenuOpen && (
          <div role="menu" aria-label="选择任务模式" className="composer-mode-popover">
            {modeOptions.map(opt => (
              <button
                key={opt.id}
                type="button"
                role="menuitemradio"
                aria-checked={taskMode === opt.id}
                className="composer-mode-option"
                onClick={() => applyTaskMode(opt.id)}
              >
                <span>{opt.label}</span>
                <small style={{ color: 'var(--wb-muted, #55645c)' }}>{opt.hint}</small>
              </button>
            ))}
          </div>
        )}
      </div>
      <LlmProfileMenu catalog={catalog?.llm_profiles} value={draft.llm_profile_id} disabled={disabled||loading} onChange={id=>{if(onBeforeChange?.()!==false)onChange({...draft,llm_profile_id:id})}}/>

      <button type="button" className="thread-settings-trigger" aria-label="技能目录" title="查看已安装技能" aria-expanded={panel==='skills'} disabled={disabled} onClick={()=>panel==='skills'?close():open('skills')}><Sparkles aria-hidden="true" size={16}/><span>技能目录</span></button>
    </div>
  return <div ref={root} className="thread-input-controls" style={panelHeight === undefined ? undefined : { '--thread-input-panel-space': `${panelHeight}px` } as CSSProperties} onCompositionStart={() => { composing.current = true }} onCompositionEnd={() => { composing.current = false }}
    onClickCapture={event => {
      if (event.target instanceof Element && event.target.closest('.capstone-chat-send') && (composing.current || consumeCommand())) { event.preventDefault(); event.stopPropagation() }
    }}
    onSubmitCapture={event => { if (composing.current || consumeCommand()) { event.preventDefault(); event.stopPropagation() } }}
    onKeyDownCapture={event => {
      if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) {
        if (event.key === 'Enter') { event.preventDefault(); event.stopPropagation() }
        return
      }
      if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); return }
      if (!(event.target instanceof HTMLTextAreaElement)) return
      if (candidates.length && ['ArrowDown', 'ArrowUp', 'Tab', 'Enter'].includes(event.key)) {
        event.preventDefault(); event.stopPropagation()
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') setIndex((index + (event.key === 'ArrowDown' ? 1 : -1) + candidates.length) % candidates.length)
        else {
          const command = candidates[index % candidates.length].text
          if(command==='/debug'||command==='/goal'||command==='/mission'){aui.composer.setText(command+' ');setDismissed(command)}else{aui.composer.setText('');open(command === '/skills' ? 'skills' : 'context')}
        }
      } else if (event.key === 'Enter' && !event.shiftKey && consumeCommand()) { event.preventDefault(); event.stopPropagation() }
    }}>
    {typeof children !== 'function' && inputTools}
    {draftError && <p className="thread-input-warning" role="alert">{draftError}</p>}
    {candidates.length > 0 && <div role="listbox" aria-label="输入命令" className="thread-settings-popover thread-input-panel">{candidates.map((item, i) => <button type="button" role="option" aria-selected={i === index % candidates.length} key={item.text} onClick={() => { if(item.text==='/debug'||item.text==='/goal'||item.text==='/mission'){aui.composer.setText(item.text+' ');setDismissed(item.text);return} aui.composer.setText(''); open(item.text === '/skills' ? 'skills' : 'context') }}>{item.text}<span>{item.label}</span></button>)}</div>}
    {panel === 'skills' && <section role="dialog" aria-label="已安装技能" className="thread-settings-popover thread-input-panel">
      <div className="thread-input-heading"><strong>已安装技能</strong><button type="button" onClick={close}>关闭</button></div>
      <p>无需选择，应用会根据当前问题和上下文按需使用就绪技能。</p>
      <input aria-label="搜索技能" value={search} onChange={event => setSearch(event.target.value)} placeholder="搜索技能名称或用途" />
      {loading && <p role="status">正在读取已安装技能…</p>}
      {!loading && !skills.length && <p role="status">{search?'没有匹配的已安装技能。':'当前没有已安装技能。'}</p>}
      {skills.map(skill => <div className="thread-skill-entry" key={`${skill.role}:${skill.id}`}>
        <div className="thread-skill-title"><strong>{skill.native_name || skill.id}</strong><span className={`thread-skill-status${skill.ready?' is-ready':''}`} role="img" aria-label={skill.ready?'可用':'暂不可用'} title={skill.ready?'可用，可由应用按需使用':`暂不可用：${skill.reason || '当前执行环境尚未就绪。'}`} tabIndex={0}>{skill.ready?<CircleCheck size={14} aria-hidden="true"/>:<CircleAlert size={14} aria-hidden="true"/>}</span></div>
        <span className="thread-skill-summary">{skillLabels[skill.id]?.description || skill.description || '暂无用途说明。'}</span>
        <details className="thread-skill-details"><summary>详情</summary>
          <dl><dt>标识</dt><dd>{skill.id}</dd><dt>版本</dt><dd>{skill.version}</dd><dt>来源</dt><dd>{skill.source}</dd></dl>
          {!skill.ready && <p>{skill.reason || '当前执行环境尚未就绪。'}</p>}
        </details>
      </div>)}
    </section>}
    {panel === 'context' && <ThreadContextPanel disabled={disabled} catalog={catalog} value={draft.context} materialRefs={draft.material_refs} onMaterialRefsChange={material_refs=>{if(onBeforeChange?.()!==false)onChange({...draft,material_refs})}} onRemoveMaterial={onRemoveMaterial} onChange={context => { if (onBeforeChange?.() !== false) onChange({ ...draft, context }) }} onClose={close} />}
    {panel === 'unknown' && <section role="dialog" aria-label="未知命令" className="thread-settings-popover thread-input-panel"><p>未识别此命令。可使用 /skills 或 /context，或按普通文本发送。</p><button disabled={disabled} type="button" onClick={() => { if (onBeforeChange?.() === false) return; onChange({ ...draft, literal: true, skill: undefined }); close() }}>按普通文本发送</button></section>}
    {typeof children === 'function' ? children(inputTools, () => open('context')) : children}
  </div>
}
