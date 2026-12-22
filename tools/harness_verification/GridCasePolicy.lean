import Std
set_option autoImplicit false

namespace GridCasePolicy

inductive CaseKind where
  | topology | branch | section | station_equivalent | full
  deriving Repr, DecidableEq

inductive CaseAction where
  | open_topology | run_ac_powerflow | run_section_recalc | claim_full_operating_case
  deriving Repr, DecidableEq

def qualityConsistent (demoOnly pfReady realPfReady : Bool) : Bool :=
  !realPfReady || (pfReady && !demoOnly)

def demoPermitted (demoOnly allowDemo : Bool) : Bool :=
  !demoOnly || allowDemo

def admitCaseAction
    (gatewayBound : Bool)
    (kind : CaseKind)
    (demoOnly pfReady realPfReady allowDemo engineDeclared engineAdmitted : Bool)
    (action : CaseAction) : Bool :=
  if !gatewayBound then false
  else if !demoPermitted demoOnly allowDemo then false
  else if !qualityConsistent demoOnly pfReady realPfReady then false
  else
    match action with
    | .open_topology =>
        match kind with
        | .topology | .branch | .station_equivalent | .full => true
        | .section => false
    | .run_ac_powerflow =>
        match kind with
        | .branch | .station_equivalent | .full => pfReady && engineDeclared && engineAdmitted
        | .topology | .section => false
    | .run_section_recalc =>
        kind == .section
    | .claim_full_operating_case =>
        kind == .full && realPfReady && !demoOnly

theorem unboundDenied (k : CaseKind) (d p r a ed ea : Bool) (act : CaseAction) :
    admitCaseAction false k d p r a ed ea act = false := by
  cases k <;> cases act <;> rfl

theorem demoBlockedByDefault (b : Bool) (k : CaseKind) (p r ed ea : Bool) (act : CaseAction) :
    admitCaseAction b k true p r false ed ea act = false := by
  cases b <;> cases k <;> cases p <;> cases r <;> cases ed <;> cases ea <;> cases act <;> decide

theorem contradictoryQualityBlocked
    (b : Bool) (k : CaseKind) (d p a ed ea : Bool) (act : CaseAction)
    (h : p = false ∨ d = true) :
    admitCaseAction b k d p true a ed ea act = false := by
  rcases h with rfl | rfl
  · cases b <;> cases d <;> cases a <;> simp [admitCaseAction, demoPermitted, qualityConsistent]
  · cases b <;> cases p <;> cases a <;> simp [admitCaseAction, demoPermitted, qualityConsistent]

theorem topologyCannotSolve (b d p r a ed ea : Bool) :
    admitCaseAction b .topology d p r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b .topology d p r a ed ea .claim_full_operating_case = false ∧
    admitCaseAction true .topology false false false false false false .open_topology = true := by
  refine ⟨?_, ?_, rfl⟩ <;>
    cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

theorem notPowerFlowReadyCannotSolve (b : Bool) (k : CaseKind) (d r a ed ea : Bool) :
    admitCaseAction b k d false r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b k d false r a ed ea .claim_full_operating_case = false := by
  refine ⟨?_, ?_⟩ <;>
    cases b <;> cases k <;> cases d <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

theorem sectionOnlyRecalc (b d p r a ed ea : Bool) :
    admitCaseAction b .section d p r a ed ea .open_topology = false ∧
    admitCaseAction b .section d p r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b .section d p r a ed ea .claim_full_operating_case = false ∧
    admitCaseAction true .section false false false false false false .run_section_recalc = true ∧
    (∀ k : CaseKind, k ≠ .section → admitCaseAction b k d p r a ed ea .run_section_recalc = false) := by
  refine ⟨?_, ?_, ?_, rfl, ?_⟩
  · cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide
  · cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide
  · cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide
  · intro k hk
    cases k <;> cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;>
      simp_all [admitCaseAction, demoPermitted, qualityConsistent]

theorem localExperimentNoOverclaim (b : Bool) (k : CaseKind) (d p a ed ea : Bool) :
    admitCaseAction b k d p false a ed ea .claim_full_operating_case = false := by
  cases b <;> cases k <;> cases d <;> cases p <;> cases a <;> cases ed <;> cases ea <;> decide

theorem engineMustMatchBothSides (b : Bool) (k : CaseKind) (d p r a ed ea : Bool)
    (h : admitCaseAction b k d p r a ed ea .run_ac_powerflow = true) :
    ed = true ∧ ea = true ∧ p = true ∧ b = true := by
  cases b <;> cases k <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;>
    simp_all [admitCaseAction, demoPermitted, qualityConsistent]

theorem stationEquivalentBounded (b d p r a ed ea : Bool) :
    admitCaseAction b .station_equivalent d p r a ed ea .run_section_recalc = false ∧
    admitCaseAction b .station_equivalent d p r a ed ea .claim_full_operating_case = false ∧
    admitCaseAction true .station_equivalent false true false false true true .open_topology = true ∧
    admitCaseAction true .station_equivalent false true false false true true .run_ac_powerflow = true := by
  refine ⟨?_, ?_, rfl, rfl⟩ <;>
    cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

end GridCasePolicy

#print axioms GridCasePolicy.unboundDenied
#print axioms GridCasePolicy.demoBlockedByDefault
#print axioms GridCasePolicy.contradictoryQualityBlocked
#print axioms GridCasePolicy.topologyCannotSolve
#print axioms GridCasePolicy.notPowerFlowReadyCannotSolve
#print axioms GridCasePolicy.sectionOnlyRecalc
#print axioms GridCasePolicy.localExperimentNoOverclaim
#print axioms GridCasePolicy.engineMustMatchBothSides
#print axioms GridCasePolicy.stationEquivalentBounded

def kindName : GridCasePolicy.CaseKind → String
  | .topology => "topology"
  | .branch => "branch"
  | .section => "section"
  | .station_equivalent => "station_equivalent"
  | .full => "full"

def actionName : GridCasePolicy.CaseAction → String
  | .open_topology => "open_topology"
  | .run_ac_powerflow => "run_ac_powerflow"
  | .run_section_recalc => "run_section_recalc"
  | .claim_full_operating_case => "claim_full_operating_case"

def main : IO Unit := do
  let kinds : List GridCasePolicy.CaseKind := [.topology, .branch, .section, .station_equivalent, .full]
  let actions : List GridCasePolicy.CaseAction :=
    [.open_topology, .run_ac_powerflow, .run_section_recalc, .claim_full_operating_case]
  for b in [false, true] do
    for k in kinds do
      for d in [false, true] do
        for p in [false, true] do
          for r in [false, true] do
            for a in [false, true] do
              for ed in [false, true] do
                for ea in [false, true] do
                  for act in actions do
                    let ok := GridCasePolicy.admitCaseAction b k d p r a ed ea act
                    IO.println s!"{b}|{kindName k}|{d}|{p}|{r}|{a}|{ed}|{ea}|{actionName act}={ok}"
