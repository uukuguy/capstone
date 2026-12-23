import Std
set_option autoImplicit false

namespace ProductDelivery

inductive SourceStatus where
  | running | completed
  deriving Repr, DecidableEq

inductive RequestedRole where
  | primary | support | reproduction | none
  deriving Repr, DecidableEq

inductive AdmittedRole where
  | primary | support | reproduction | none | reject
  deriving Repr, DecidableEq

inductive SealAction where
  | emit | noop
  deriving Repr, DecidableEq

inductive Settlement where
  | completed | limited
  deriving Repr, DecidableEq

def admitPublishRole
    (declared scratchPath : Bool)
    (sourceStatus : SourceStatus)
    (requestedRole : RequestedRole)
    (hasPrimaryAlready : Bool) : AdmittedRole :=
  if scratchPath && !(declared && requestedRole == .reproduction) then .reject
  else
    match sourceStatus with
    | .running =>
        match requestedRole with
        | .primary => .none
        | .support => .support
        | .reproduction => if declared then .reproduction else .reject
        | .none => .none
    | .completed =>
        match requestedRole with
        | .primary => if hasPrimaryAlready then .support else .primary
        | .support => .support
        | .reproduction => if declared then .reproduction else .reject
        | .none => .none

def admitSealEvent (isTerminal alreadySealed : Bool) : SealAction :=
  match isTerminal, alreadySealed with
  | true, true => .noop
  | false, true => .noop
  | true, false => .emit
  | false, false => .emit

def settleTableDelivery
    (requiresTable claimsFile hasVerifiedPrimaryTable hasVerifiedPriorReuse : Bool) : Settlement :=
  if (requiresTable || claimsFile) && !hasVerifiedPrimaryTable && !hasVerifiedPriorReuse then
    .limited
  else
    .completed

theorem scratchNeverAdmitted
    (declared : Bool) (st : SourceStatus) (req : RequestedRole) (hasPrim : Bool)
    (h : declared = false ∨ req ≠ .reproduction) :
    admitPublishRole declared true st req hasPrim = .reject := by
  rcases h with rfl | hne
  · cases st <;> cases req <;> cases hasPrim <;> rfl
  · cases declared <;> cases st <;> cases req <;> cases hasPrim <;> simp_all [admitPublishRole]

theorem secondPrimaryDemoted
    (declared scratchPath : Bool) (st : SourceStatus) (req : RequestedRole) :
    admitPublishRole declared scratchPath st req true ≠ .primary ∧
    (scratchPath = false → admitPublishRole declared false .completed .primary true = .support) := by
  refine ⟨?_, ?_⟩
  · cases declared <;> cases scratchPath <;> cases st <;> cases req <;> decide
  · intro _
    cases declared <;> rfl

theorem runningNeverPrimary
    (declared scratchPath : Bool) (req : RequestedRole) (hasPrim : Bool) :
    admitPublishRole declared scratchPath .running req hasPrim ≠ .primary := by
  cases declared <;> cases scratchPath <;> cases req <;> cases hasPrim <;> decide

theorem terminalSealIdempotent (isTerminal : Bool) :
    admitSealEvent true true = .noop ∧
    admitSealEvent true false = .emit ∧
    admitSealEvent isTerminal true = .noop := by
  cases isTerminal <;> exact ⟨rfl, rfl, rfl⟩

theorem missingRequiredTableLimited (claimsFile : Bool) :
    settleTableDelivery true claimsFile false false = .limited := by
  cases claimsFile <;> rfl

theorem claimedFileWithoutTableLimited (requiresTable : Bool) :
    settleTableDelivery requiresTable true false false = .limited := by
  cases requiresTable <;> rfl

theorem verifiedTableOrReuseCompletes
    (requiresTable claimsFile hasPrim hasReuse : Bool)
    (h : hasPrim = true ∨ hasReuse = true) :
    settleTableDelivery requiresTable claimsFile hasPrim hasReuse = .completed := by
  rcases h with rfl | rfl
  · cases requiresTable <;> cases claimsFile <;> cases hasReuse <;> rfl
  · cases requiresTable <;> cases claimsFile <;> cases hasPrim <;> rfl

end ProductDelivery

#print axioms ProductDelivery.scratchNeverAdmitted
#print axioms ProductDelivery.secondPrimaryDemoted
#print axioms ProductDelivery.runningNeverPrimary
#print axioms ProductDelivery.terminalSealIdempotent
#print axioms ProductDelivery.missingRequiredTableLimited
#print axioms ProductDelivery.claimedFileWithoutTableLimited
#print axioms ProductDelivery.verifiedTableOrReuseCompletes

def statusName : ProductDelivery.SourceStatus → String
  | .running => "running"
  | .completed => "completed"

def requestedRoleName : ProductDelivery.RequestedRole → String
  | .primary => "primary"
  | .support => "support"
  | .reproduction => "reproduction"
  | .none => "none"

def admittedRoleName : ProductDelivery.AdmittedRole → String
  | .primary => "primary"
  | .support => "support"
  | .reproduction => "reproduction"
  | .none => "none"
  | .reject => "reject"

def sealActionName : ProductDelivery.SealAction → String
  | .emit => "emit"
  | .noop => "noop"

def settlementName : ProductDelivery.Settlement → String
  | .completed => "completed"
  | .limited => "limited"

def main : IO Unit := do
  let statuses : List ProductDelivery.SourceStatus := [.running, .completed]
  let roles : List ProductDelivery.RequestedRole := [.primary, .support, .reproduction, .none]
  for declared in [false, true] do
    for scratchPath in [false, true] do
      for st in statuses do
        for req in roles do
          for hasPrim in [false, true] do
            let out := ProductDelivery.admitPublishRole declared scratchPath st req hasPrim
            IO.println s!"ROLE|{declared}|{scratchPath}|{statusName st}|{requestedRoleName req}|{hasPrim}={admittedRoleName out}"
  for isTerm in [false, true] do
    for alreadySealed in [false, true] do
      let out := ProductDelivery.admitSealEvent isTerm alreadySealed
      IO.println s!"SEAL|{isTerm}|{alreadySealed}={sealActionName out}"
  for reqTable in [false, true] do
    for claimsFile in [false, true] do
      for hasPrim in [false, true] do
        for hasReuse in [false, true] do
          let out := ProductDelivery.settleTableDelivery reqTable claimsFile hasPrim hasReuse
          IO.println s!"SETTLE|{reqTable}|{claimsFile}|{hasPrim}|{hasReuse}={settlementName out}"
