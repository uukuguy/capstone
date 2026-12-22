import policyTable from './gridCasePolicy.generated.json'

export type CaseKind = 'topology' | 'branch' | 'section' | 'station_equivalent' | 'full'
export type CaseAction =
  | 'open_topology'
  | 'run_ac_powerflow'
  | 'run_section_recalc'
  | 'claim_full_operating_case'
export type CapabilityTier =
  | 'topology_only'
  | 'local_experiment'
  | 'station_equivalent_experiment'
  | 'full_operating_case'

export const ADMITTED_CASE_ENGINES = ['pandapower', 'pypsa'] as const

const table = policyTable as Record<string, boolean>

export function admitCaseAction(params: {
  gatewayBound: boolean
  caseKind: CaseKind
  demoOnly: boolean
  powerFlowReady: boolean
  realPowerFlowReady: boolean
  allowDemo?: boolean
  engineDeclared: boolean
  engineAdmitted: boolean
  action: CaseAction
}): boolean {
  const key = [
    params.gatewayBound,
    params.caseKind,
    params.demoOnly,
    params.powerFlowReady,
    params.realPowerFlowReady,
    params.allowDemo ?? false,
    params.engineDeclared,
    params.engineAdmitted,
    params.action,
  ].join('|')
  return table[key] === true
}
