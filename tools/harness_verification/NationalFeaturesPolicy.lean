import Std
set_option autoImplicit false

namespace NationalFeaturesPolicy

inductive Coverage where
  | complete | incomplete | incomplete_result | unknown
  deriving Repr, DecidableEq

inductive FeatureObjectType where
  | grid | plant | section | ac_line | generator | transformer_winding | bus | substation | other
  deriving Repr, DecidableEq

inductive ExtremaSemantics where
  | verified_top_level | source_reported_only | unknown
  deriving Repr, DecidableEq

inductive ExtremaMode where
  | top_level_verified | source_reported_only
  deriving Repr, DecidableEq

inductive FailureKind where
  | none | feature_window_empty | proxy_error | service_error | invalid_response | timeout | rate_limit
  deriving Repr, DecidableEq

inductive FailureAction where
  | allow_continue | preserve_empty_no_minute_fallback | stop_batch_immediately
  deriving Repr, DecidableEq

inductive MonthlyVerdict where
  | tool_unavailable | require_unverified_notice | deny_unverified_or_sparse | admit_full_month
  deriving Repr, DecidableEq

inductive LinkageAction where
  | read_case_for_real_powerflow | claim_overload
  deriving Repr, DecidableEq

def admitDailyPeriodClaim (cov : Coverage) : Bool :=
  cov == .complete

def dailyExtremaMode (obj : FeatureObjectType) (sem : ExtremaSemantics) : ExtremaMode :=
  match obj, sem with
  | .grid, .verified_top_level => .top_level_verified
  | _, _ => .source_reported_only

def allowIntegralEnergyClaim (obj : FeatureObjectType) (isSingleDay : Bool) : Bool :=
  if !isSingleDay then false
  else
    match obj with
    | .bus | .substation | .other => false
    | .grid | .plant | .section | .ac_line | .generator | .transformer_winding => true

def featureFailureAction (kind : FailureKind) : FailureAction :=
  match kind with
  | .none => .allow_continue
  | .feature_window_empty => .preserve_empty_no_minute_fallback
  | .proxy_error | .service_error | .invalid_response | .timeout | .rate_limit => .stop_batch_immediately

def admitMonthlyTool (catalogHasMonthTool : Bool) : Bool :=
  catalogHasMonthTool

def evaluateMonthlyClaim
    (catalogHasMonthTool bindingVerified bucketDurationVerified monthCoverageVerified hasCompleteRows : Bool)
    : MonthlyVerdict :=
  if !catalogHasMonthTool then .tool_unavailable
  else if !bucketDurationVerified || !monthCoverageVerified then .require_unverified_notice
  else if !bindingVerified || !hasCompleteRows then .deny_unverified_or_sparse
  else .admit_full_month

def admitFeatureCaseLinkage
    (gatewayBound exactTimeMatch demoOnly pfReady realPfReady thermalRatingVerified : Bool)
    (action : LinkageAction) : Bool :=
  if !gatewayBound then false
  else if !exactTimeMatch then false
  else if demoOnly then false
  else if !pfReady || !realPfReady then false
  else
    match action with
    | .read_case_for_real_powerflow => true
    | .claim_overload => thermalRatingVerified

-- Theorems

theorem onlyCompleteDailyAdmitted (cov : Coverage) :
    admitDailyPeriodClaim cov = true ↔ cov = .complete := by
  cases cov <;> decide

theorem nonGridAlwaysSourceReported (obj : FeatureObjectType) (sem : ExtremaSemantics)
    (h : obj ≠ .grid) :
    dailyExtremaMode obj sem = .source_reported_only := by
  cases obj <;> cases sem <;> simp_all [dailyExtremaMode]

theorem sourceReportedSemanticsNeverPromoted (obj : FeatureObjectType) :
    dailyExtremaMode obj .source_reported_only = .source_reported_only := by
  cases obj <;> rfl

theorem busNeverClaimsIntegralEnergy (single : Bool) :
    allowIntegralEnergyClaim .bus single = false := by
  cases single <;> rfl

theorem multiDayNeverSingleDayIntegral (obj : FeatureObjectType) :
    allowIntegralEnergyClaim obj false = false := by
  cases obj <;> rfl

theorem remoteFailuresAlwaysStopBatch (k : FailureKind)
    (h : k = .proxy_error ∨ k = .service_error ∨ k = .invalid_response ∨ k = .timeout ∨ k = .rate_limit) :
    featureFailureAction k = .stop_batch_immediately := by
  rcases h with rfl | rfl | rfl | rfl | rfl <;> rfl

theorem emptyWindowPreservedWithoutFallback :
    featureFailureAction .feature_window_empty = .preserve_empty_no_minute_fallback := rfl

theorem monthlyHiddenWhenAbsent (b bd mc rows : Bool) :
    admitMonthlyTool false = false ∧
    evaluateMonthlyClaim false b bd mc rows = .tool_unavailable := by
  cases b <;> cases bd <;> cases mc <;> cases rows <;> decide

theorem monthlyUnverifiedRequiresNotice (b rows : Bool) (bd mc : Bool)
    (h : bd = false ∨ mc = false) :
    evaluateMonthlyClaim true b bd mc rows = .require_unverified_notice := by
  rcases h with rfl | rfl
  · cases b <;> cases rows <;> cases mc <;> decide
  · cases b <;> cases rows <;> cases bd <;> decide

theorem monthlySparseOrUnboundDenied (b rows : Bool)
    (h : b = false ∨ rows = false) :
    evaluateMonthlyClaim true b true true rows = .deny_unverified_or_sparse := by
  rcases h with rfl | rfl
  · cases rows <;> decide
  · cases b <;> decide

theorem caseLinkageRequiresExactMatchAndRealPf
    (gb et d pf rpf tr : Bool) (act : LinkageAction)
    (h : admitFeatureCaseLinkage gb et d pf rpf tr act = true) :
    gb = true ∧ et = true ∧ d = false ∧ pf = true ∧ rpf = true := by
  cases gb <;> cases et <;> cases d <;> cases pf <;> cases rpf <;> cases tr <;> cases act <;>
    simp_all [admitFeatureCaseLinkage]

theorem overloadRequiresVerifiedThermalRating
    (gb et d pf rpf : Bool) :
    admitFeatureCaseLinkage gb et d pf rpf false .claim_overload = false := by
  cases gb <;> cases et <;> cases d <;> cases pf <;> cases rpf <;> decide

end NationalFeaturesPolicy

#print axioms NationalFeaturesPolicy.onlyCompleteDailyAdmitted
#print axioms NationalFeaturesPolicy.nonGridAlwaysSourceReported
#print axioms NationalFeaturesPolicy.sourceReportedSemanticsNeverPromoted
#print axioms NationalFeaturesPolicy.busNeverClaimsIntegralEnergy
#print axioms NationalFeaturesPolicy.multiDayNeverSingleDayIntegral
#print axioms NationalFeaturesPolicy.remoteFailuresAlwaysStopBatch
#print axioms NationalFeaturesPolicy.emptyWindowPreservedWithoutFallback
#print axioms NationalFeaturesPolicy.monthlyHiddenWhenAbsent
#print axioms NationalFeaturesPolicy.monthlyUnverifiedRequiresNotice
#print axioms NationalFeaturesPolicy.monthlySparseOrUnboundDenied
#print axioms NationalFeaturesPolicy.caseLinkageRequiresExactMatchAndRealPf
#print axioms NationalFeaturesPolicy.overloadRequiresVerifiedThermalRating

def covName : NationalFeaturesPolicy.Coverage → String
  | .complete => "complete"
  | .incomplete => "incomplete"
  | .incomplete_result => "incomplete_result"
  | .unknown => "unknown"

def objName : NationalFeaturesPolicy.FeatureObjectType → String
  | .grid => "grid"
  | .plant => "plant"
  | .section => "section"
  | .ac_line => "ac_line"
  | .generator => "generator"
  | .transformer_winding => "transformer_winding"
  | .bus => "bus"
  | .substation => "substation"
  | .other => "other"

def semName : NationalFeaturesPolicy.ExtremaSemantics → String
  | .verified_top_level => "verified_top_level"
  | .source_reported_only => "source_reported_only"
  | .unknown => "unknown"

def modeName : NationalFeaturesPolicy.ExtremaMode → String
  | .top_level_verified => "top_level_verified"
  | .source_reported_only => "source_reported_only"

def failName : NationalFeaturesPolicy.FailureKind → String
  | .none => "none"
  | .feature_window_empty => "feature_window_empty"
  | .proxy_error => "proxy_error"
  | .service_error => "service_error"
  | .invalid_response => "invalid_response"
  | .timeout => "timeout"
  | .rate_limit => "rate_limit"

def failActionName : NationalFeaturesPolicy.FailureAction → String
  | .allow_continue => "allow_continue"
  | .preserve_empty_no_minute_fallback => "preserve_empty_no_minute_fallback"
  | .stop_batch_immediately => "stop_batch_immediately"

def monthVerdictName : NationalFeaturesPolicy.MonthlyVerdict → String
  | .tool_unavailable => "tool_unavailable"
  | .require_unverified_notice => "require_unverified_notice"
  | .deny_unverified_or_sparse => "deny_unverified_or_sparse"
  | .admit_full_month => "admit_full_month"

def linkActionName : NationalFeaturesPolicy.LinkageAction → String
  | .read_case_for_real_powerflow => "read_case_for_real_powerflow"
  | .claim_overload => "claim_overload"

def main : IO Unit := do
  let covs : List NationalFeaturesPolicy.Coverage :=
    [.complete, .incomplete, .incomplete_result, .unknown]
  let objs : List NationalFeaturesPolicy.FeatureObjectType :=
    [.grid, .plant, .section, .ac_line, .generator, .transformer_winding, .bus, .substation, .other]
  let sems : List NationalFeaturesPolicy.ExtremaSemantics :=
    [.verified_top_level, .source_reported_only, .unknown]
  let fails : List NationalFeaturesPolicy.FailureKind :=
    [.none, .feature_window_empty, .proxy_error, .service_error, .invalid_response, .timeout, .rate_limit]
  let linkActs : List NationalFeaturesPolicy.LinkageAction :=
    [.read_case_for_real_powerflow, .claim_overload]

  for c in covs do
    IO.println s!"daily_period|{covName c}={NationalFeaturesPolicy.admitDailyPeriodClaim c}"
  for o in objs do
    for s in sems do
      IO.println s!"daily_extrema|{objName o}|{semName s}={modeName (NationalFeaturesPolicy.dailyExtremaMode o s)}"
  for o in objs do
    for sd in [false, true] do
      IO.println s!"daily_integral|{objName o}|{sd}={NationalFeaturesPolicy.allowIntegralEnergyClaim o sd}"
  for f in fails do
    IO.println s!"failure|{failName f}={failActionName (NationalFeaturesPolicy.featureFailureAction f)}"
  for hasM in [false, true] do
    IO.println s!"monthly_tool|{hasM}={NationalFeaturesPolicy.admitMonthlyTool hasM}"
  for hasM in [false, true] do
    for bv in [false, true] do
      for bd in [false, true] do
        for mc in [false, true] do
          for rows in [false, true] do
            IO.println s!"monthly_claim|{hasM}|{bv}|{bd}|{mc}|{rows}={monthVerdictName (NationalFeaturesPolicy.evaluateMonthlyClaim hasM bv bd mc rows)}"
  for gb in [false, true] do
    for et in [false, true] do
      for d in [false, true] do
        for pf in [false, true] do
          for rpf in [false, true] do
            for tr in [false, true] do
              for act in linkActs do
                IO.println s!"case_link|{gb}|{et}|{d}|{pf}|{rpf}|{tr}|{linkActionName act}={NationalFeaturesPolicy.admitFeatureCaseLinkage gb et d pf rpf tr act}"
