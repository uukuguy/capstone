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

inductive RecoveryCheckStatus where
  | transient_unavailable | retention_expired | terminal_observed | recovered | ineligible
  deriving Repr, DecidableEq

inductive ResourceRefState where
  | published_active | cancelled_409 | expired
  deriving Repr, DecidableEq

inductive ScopeItemState where
  | invalidated_must_recompute | preserved_verified | not_yet_verified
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

def admitRecoveryPoll
    (st : RecoveryCheckStatus) (checkLimitReached : Bool) : Bool :=
  match st with
  | .transient_unavailable => !checkLimitReached
  | .retention_expired | .terminal_observed | .recovered | .ineligible => false

def admitResourceRef
    (st : ResourceRefState) (_siblingSameDigest : Bool) : BindingDecision :=
  match st with
  | .published_active => .allow
  | .cancelled_409 | .expired => .reject

def admitStationReuse
    (sameObject sameWindow sameMetric : Bool) : BindingDecision :=
  if sameObject && sameWindow && sameMetric then .allow else .reject

def evaluateScopeChange
    (affectedByChange priorVerified : Bool) : ScopeItemState :=
  if affectedByChange then .invalidated_must_recompute
  else if priorVerified then .preserved_verified
  else .not_yet_verified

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

theorem permanentExpiryNeverRepolled (limitReached : Bool) :
    admitRecoveryPoll .retention_expired limitReached = false := by
  cases limitReached <;> rfl

theorem checkLimitStopsPolling (st : RecoveryCheckStatus) :
    admitRecoveryPoll st true = false := by
  cases st <;> rfl

theorem cancelledRefNeverRevivedBySameDigest (sameDigest : Bool) :
    admitResourceRef .cancelled_409 sameDigest = .reject := by
  cases sameDigest <;> rfl

theorem differentObjectNeverReusesData (sameWindow sameMetric : Bool) :
    admitStationReuse false sameWindow sameMetric = .reject := by
  cases sameWindow <;> cases sameMetric <;> rfl

theorem affectedScopeInvalidatedAndUnaffectedPreserved (prior : Bool) :
    evaluateScopeChange true prior = .invalidated_must_recompute ∧
    evaluateScopeChange false true = .preserved_verified := by
  cases prior <;> exact ⟨rfl, rfl⟩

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
#print axioms RequirementDelivery.permanentExpiryNeverRepolled
#print axioms RequirementDelivery.checkLimitStopsPolling
#print axioms RequirementDelivery.cancelledRefNeverRevivedBySameDigest
#print axioms RequirementDelivery.differentObjectNeverReusesData
#print axioms RequirementDelivery.affectedScopeInvalidatedAndUnaffectedPreserved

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

def recName : RequirementDelivery.RecoveryCheckStatus → String
  | .transient_unavailable => "transient_unavailable"
  | .retention_expired => "retention_expired"
  | .terminal_observed => "terminal_observed"
  | .recovered => "recovered"
  | .ineligible => "ineligible"

def resName : RequirementDelivery.ResourceRefState → String
  | .published_active => "published_active"
  | .cancelled_409 => "cancelled_409"
  | .expired => "expired"

def scopeName : RequirementDelivery.ScopeItemState → String
  | .invalidated_must_recompute => "invalidated_must_recompute"
  | .preserved_verified => "preserved_verified"
  | .not_yet_verified => "not_yet_verified"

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
  for st in [RequirementDelivery.RecoveryCheckStatus.transient_unavailable, .retention_expired, .terminal_observed, .recovered, .ineligible] do
    for lim in [false, true] do
      IO.println s!"recovery_poll|{recName st}|{lim}={RequirementDelivery.admitRecoveryPoll st lim}"
  for rs in [RequirementDelivery.ResourceRefState.published_active, .cancelled_409, .expired] do
    for sd in [false, true] do
      IO.println s!"resource_ref|{resName rs}|{sd}={bindDecName (RequirementDelivery.admitResourceRef rs sd)}"
  for so in [false, true] do
    for sw in [false, true] do
      for sm in [false, true] do
        IO.println s!"station_reuse|{so}|{sw}|{sm}={bindDecName (RequirementDelivery.admitStationReuse so sw sm)}"
  for aff in [false, true] do
    for pv in [false, true] do
      IO.println s!"scope_change|{aff}|{pv}={scopeName (RequirementDelivery.evaluateScopeChange aff pv)}"
