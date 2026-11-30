import {render,screen,fireEvent,cleanup,within} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import ControlTaskBoard,{taskColumn,taskIdentity} from './ControlTaskBoard'
import type {ControlGoal,ControlTask} from './controlGoals'

afterEach(cleanup)
function task(id:string,state:string):ControlTask{return {task_id:id,revision:1,objective:id,state,mode:'single',max_attempts:1,
  delivery_requirements:['Save result'],required_products:[],depends_on:[],delegation:null,delivery:null,verification:null}}
function goal(tasks:ControlTask[]):ControlGoal{return {schema:'capstone-control-goal/1',workspace:'enterprise',goal_id:'goal_test',
  revision:1,objective_revision:1,objective:'Report',acceptance_criteria:['Review'],max_delegations:8,delegations_admitted:1,
  deadline_at:'2099-01-01T00:00:00Z',state:'running',reason:null,acceptance:null,tasks}}
it('maps every published task state without treating stopped or failed work as success',()=>{
  const cases:Record<string,string>={pending:'pending',dispatching:'active',running:'active',waiting:'active',paused:'active',
    resume_requested:'active',revoke_requested:'active',blocked:'active',failed:'active',delivered:'review',verified:'done',cancelled:'closed'}
  for(const [state,column] of Object.entries(cases))expect(taskColumn(state)).toBe(column)
  expect(taskColumn('future_state')).toBe('unknown')
})
it('shows planning without a fabricated execution and renders admitted tasks when the plan is ready',()=>{
 const planning={...goal([]),state:'planning',mission:{missionId:'goal_test',objective:'Report',state:'planning',revision:1,planComplete:false,origin:{thread_id:'thr_origin'}}}
 const props={disabled:false,onOpenThread:vi.fn(),onVerify:vi.fn()}
 const view=render(<ControlTaskBoard {...props} goal={planning}/>)
 expect(screen.getByRole('status').textContent).toContain('尚无执行任务')
 expect(screen.queryByRole('button',{name:/打开阶段/})).toBeNull()
 view.rerender(<ControlTaskBoard {...props} goal={{...planning,state:'ready',tasks:[task('first','pending')]}}/>)
 expect(screen.getByRole('button',{name:'查看任务：first'})).toBeTruthy()
})
it('keeps card DOM, selection and focus during same-task state refresh',()=>{
 const first=task('first','running'),second=task('second','pending'),g=goal([first,second])
 const props={goal:g,disabled:false,onOpenThread:vi.fn(),onVerify:vi.fn()}
 const view=render(<ControlTaskBoard {...props}/>)
 const card=screen.getByRole('button',{name:'查看任务：first'})
 card.focus();fireEvent.click(card)
 view.rerender(<ControlTaskBoard {...props} goal={{...g,revision:2,tasks:[{...first,observation:{sequence:1,state:'running',summary:'Still working'}},second]}}/>)
 expect(screen.getByRole('button',{name:'查看任务：first'})).toBe(card)
 expect(document.activeElement).toBe(card)
 expect(card.getAttribute('aria-pressed')).toBe('true')
})
it('uses exact bound session and delivery revision, with cancelled work outside completed',()=>{
 const first={...task('first','delivered'),delegation:{delegation_id:'d1',binding:{thread_id:'thr_one',work_id:'work_one'}},
   delivery:{revision:7,answer_ref:'answer_1',products:[]}}
 const open=vi.fn(),verify=vi.fn()
 render(<ControlTaskBoard goal={goal([first,task('second','cancelled')])} disabled={false} onOpenThread={open} onVerify={verify}/>)
 fireEvent.click(screen.getByRole('button',{name:'查看任务：first'}))
 fireEvent.click(screen.getByRole('button',{name:'打开阶段 1 会话'}))
 expect(open).toHaveBeenCalledWith('thr_one','work_one')
 fireEvent.click(screen.getByRole('button',{name:'确认阶段交付'}))
 expect(verify).toHaveBeenCalledWith('first',7)
 expect(within(screen.getByRole('region',{name:'已完成'})).queryByText('second')).toBeNull()
 expect(within(screen.getByRole('region',{name:'已终止'})).getByRole('button',{name:'查看任务：second'})).toBeTruthy()
})
it('isolates selection identity across objective and task revisions',()=>{
 const t=task('first','running'),g=goal([t])
 expect(taskIdentity(g,t)).not.toBe(taskIdentity({...g,objective_revision:2},t))
 expect(taskIdentity(g,t)).not.toBe(taskIdentity(g,{...t,revision:2}))
 expect(taskIdentity(g,t)).not.toBe(taskIdentity({...g,workspace:'other'},t))
})

it('opens a handoff on the paused child question and respects later operator selection',()=>{
 const question='应使用哪个时间窗？'
 const paused={...task('切片','paused'),observation:{sequence:3,state:'paused',summary:question},
   delegation:{delegation_id:'d2',binding:{thread_id:'thr_child',work_id:'work_child'}}}
 const mission={...goal([task('早期任务','failed'),paused]),state:'paused',reason:'agent_paused'}
 const open=vi.fn()
 render(<ControlTaskBoard goal={mission} disabled={false} onOpenThread={open} onVerify={vi.fn()}/>)
 expect(screen.getByText(question)).toBeTruthy()
 fireEvent.click(screen.getByRole('button',{name:'打开阶段 2 会话'}))
 expect(open).toHaveBeenCalledWith('thr_child','work_child')
 fireEvent.click(screen.getByRole('button',{name:'查看任务：早期任务'}))
 expect(screen.queryByText(question)).toBeNull()
})
