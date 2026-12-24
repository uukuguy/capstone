import Std
set_option autoImplicit false

namespace RequirementDelivery

inductive SourceBindingKind where
  | verified_measurement_source | object_table | object_id | unverified_guess
  deriving Repr, DecidableEq

inductive BindingDecision where
  | allow | reject
  deriving Repr, DecidableEq

inductive ObservationState where
  | verified_points | empty_set | busy | unavailable | pending | error
  deriving Repr, DecidableEq

inductive ObservationVerdict where
  | allow_numeric_claim | forbid_zero_fill
  deriving Repr, DecidableEq

inductive VisibilityState where
  | visible_downloadable | unknown | missing_link | stale_version
  deriving Repr, DecidableEq

inductive ItemSettlement where
  | delivered | limited
  deriving Repr, DecidableEq

inductive DuplicatePublishCount where
  | zero | one | two_plus
  deriving Repr, DecidableEq

inductive CoverageSettlement where
  | all_delivered | partial_limited
  deriving Repr, DecidableEq

def admitSourceBinding (kind : SourceBindingKind) : BindingDecision :=
  match kind with
  | .verified_measurement_source => .allow
  | .object_table | .object_id | .unverified_guess => .reject

def evaluateObservation (st : ObservationState) : ObservationVerdict :=
  match st with
  | .verified_points => .allow_numeric_claim
  | .empty_set | .busy | .unavailable | .pending | .error => .forbid_zero_fill

def settleRequirementItem
    (revMatches sourceVerified readbackMatches : Bool)
    (visibility : VisibilityState)
    (downloadDigestMatches : Bool) : ItemSettlement :=
  if revMatches && sourceVerified && readbackMatches && visibility == .visible_downloadable && downloadDigestMatches then
    .delivered
  else
    .limited

def settleThreeRegionCoverage
    (a b c : ItemSettlement)
    (_dupCount : DuplicatePublishCount)
    (_inputsReadableOnly : Bool) : CoverageSettlement :=
  if a == .delivered && b == .delivered && c == .delivered then
    .all_delivered
  else
    .partial_limited

def claimBusinessCausality
    (fileDelivered dispatchEvidenceVerified : Bool) : Bool :=
  fileDelivered && dispatchEvidenceVerified

-- Theorems

theorem objectIdNeverMeasurementSource :
    admitSourceBinding .object_id = .reject := rfl

theorem objectTableNeverMeasurementSource :
    admitSourceBinding .object_table = .reject := rfl

theorem onlyVerifiedSourceAllowed (k : SourceBindingKind) :
    admitSourceBinding k = .allow ↔ k = .verified_measurement_source := by
  cases k <;> decide

theorem nonVerifiedObservationNeverZeroFilled (st : ObservationState)
    (h : st ≠ .verified_points) :
    evaluateObservation st = .forbid_zero_fill := by
  cases st <;> simp_all [evaluateObservation]

theorem unknownVisibilityNeverDelivered
    (rev src rb dl : Bool) :
    settleRequirementItem rev src rb .unknown dl = .limited := by
  cases rev <;> cases src <;> cases rb <;> cases dl <;> decide

theorem missingLinkOrStaleVersionNeverDelivered
    (rev src rb dl : Bool) (v : VisibilityState)
    (h : v = .missing_link ∨ v = .stale_version) :
    settleRequirementItem rev src rb v dl = .limited := by
  rcases h with rfl | rfl <;> cases rev <;> cases src <;> cases rb <;> cases dl <;> decide

theorem staleRevisionNeverDelivered
    (src rb dl : Bool) (v : VisibilityState) :
    settleRequirementItem false src rb v dl = .limited := by
  cases src <;> cases rb <;> cases dl <;> cases v <;> decide

theorem staleDownloadDigestNeverDelivered
    (rev src rb : Bool) (v : VisibilityState) :
    settleRequirementItem rev src rb v false = .limited := by
  cases rev <;> cases src <;> cases rb <;> cases v <;> decide

theorem unverifiedSourceNeverDelivered
    (rev rb dl : Bool) (v : VisibilityState) :
    settleRequirementItem rev false rb v dl = .limited := by
  cases rev <;> cases rb <;> cases dl <;> cases v <;> decide

theorem duplicatePublishNeverOffsetsMissingRegion
    (a b : ItemSettlement) (dup : DuplicatePublishCount) (inp : Bool) :
    settleThreeRegionCoverage a b .limited dup inp = .partial_limited := by
  cases a <;> cases b <;> cases dup <;> cases inp <;> decide

theorem readableInputsNeverOffsetMissingDelivery
    (a b c : ItemSettlement) (dup : DuplicatePublishCount)
    (h : a = .limited ∨ b = .limited ∨ c = .limited) :
    settleThreeRegionCoverage a b c dup true = .partial_limited := by
  rcases h with rfl | rfl | rfl
  · cases b <;> cases c <;> cases dup <;> decide
  · cases a <;> cases c <;> cases dup <;> decide
  · cases a <;> cases b <;> cases dup <;> decide

theorem downloadNeverImpliesCausality (fileDelivered : Bool) :
    claimBusinessCausality fileDelivered false = false := by
  cases fileDelivered <;> rfl

end RequirementDelivery

#print axioms RequirementDelivery.objectIdNeverMeasurementSource
#print axioms RequirementDelivery.objectTableNeverMeasurementSource
#print axioms RequirementDelivery.onlyVerifiedSourceAllowed
#print axioms RequirementDelivery.nonVerifiedObservationNeverZeroFilled
#print axioms RequirementDelivery.unknownVisibilityNeverDelivered
#print axioms RequirementDelivery.missingLinkOrStaleVersionNeverDelivered
#print axioms RequirementDelivery.staleRevisionNeverDelivered
#print axioms RequirementDelivery.staleDownloadDigestNeverDelivered
#print axioms RequirementDelivery.unverifiedSourceNeverDelivered
#print axioms RequirementDelivery.duplicatePublishNeverOffsetsMissingRegion
#print axioms RequirementDelivery.readableInputsNeverOffsetMissingDelivery
#print axioms RequirementDelivery.downloadNeverImpliesCausality

def srcName : RequirementDelivery.SourceBindingKind → String
  | .verified_measurement_source => "verified_measurement_source"
  | .object_table => "object_table"
  | .object_id => "object_id"
  | .unverified_guess => "unverified_guess"

def bindDecName : RequirementDelivery.BindingDecision → String
  | .allow => "allow"
  | .reject => "reject"

def obsName : RequirementDelivery.ObservationState → String
  | .verified_points => "verified_points"
  | .empty_set => "empty_set"
  | .busy => "busy"
  | .unavailable => "unavailable"
  | .pending => "pending"
  | .error => "error"

def obsVerdictName : RequirementDelivery.ObservationVerdict → String
  | .allow_numeric_claim => "allow_numeric_claim"
  | .forbid_zero_fill => "forbid_zero_fill"

def visName : RequirementDelivery.VisibilityState → String
  | .visible_downloadable => "visible_downloadable"
  | .unknown => "unknown"
  | .missing_link => "missing_link"
  | .stale_version => "stale_version"

def itemName : RequirementDelivery.ItemSettlement → String
  | .delivered => "delivered"
  | .limited => "limited"

def dupName : RequirementDelivery.DuplicatePublishCount → String
  | .zero => "zero"
  | .one => "one"
  | .two_plus => "two_plus"

def covName : RequirementDelivery.CoverageSettlement → String
  | .all_delivered => "all_delivered"
  | .partial_limited => "partial_limited"

def main : IO Unit := do
  for k in [RequirementDelivery.SourceBindingKind.verified_measurement_source, .object_table, .object_id, .unverified_guess] do
    IO.println s!"source_binding|{srcName k}={bindDecName (RequirementDelivery.admitSourceBinding k)}"
  for o in [RequirementDelivery.ObservationState.verified_points, .empty_set, .busy, .unavailable, .pending, .error] do
    IO.println s!"observation|{obsName o}={obsVerdictName (RequirementDelivery.evaluateObservation o)}"
  for rev in [false, true] do
    for src in [false, true] do
      for rb in [false, true] do
        for v in [RequirementDelivery.VisibilityState.visible_downloadable, .unknown, .missing_link, .stale_version] do
          for dl in [false, true] do
            IO.println s!"item|{rev}|{src}|{rb}|{visName v}|{dl}={itemName (RequirementDelivery.settleRequirementItem rev src rb v dl)}"
  for a in [RequirementDelivery.ItemSettlement.delivered, .limited] do
    for b in [RequirementDelivery.ItemSettlement.delivered, .limited] do
      for c in [RequirementDelivery.ItemSettlement.delivered, .limited] do
        for d in [RequirementDelivery.DuplicatePublishCount.zero, .one, .two_plus] do
          for inp in [false, true] do
            IO.println s!"coverage|{itemName a}|{itemName b}|{itemName c}|{dupName d}|{inp}={covName (RequirementDelivery.settleThreeRegionCoverage a b c d inp)}"
  for f in [false, true] do
    for ev in [false, true] do
      IO.println s!"causality|{f}|{ev}={RequirementDelivery.claimBusinessCausality f ev}"
