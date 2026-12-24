import Std
set_option autoImplicit false

namespace OscillationPolicy

inductive DynamicMode where
  | topology_only | synthetic_demo | pro_dynamic_sim | pmu_replay
  deriving Repr, DecidableEq

inductive ModeVerdict where
  | allow_mode | block_missing_authority | reject_topology_cannot_close
  deriving Repr, DecidableEq

inductive SourceStatus where
  | specified_valid | specified_missing | specified_ambiguous | specified_disconnected | auto_recommended | no_candidate
  deriving Repr, DecidableEq

inductive SourceVerdict where
  | use_specified | use_recommended | block_disambiguate | block_no_source
  deriving Repr, DecidableEq

inductive NodeReachability where
  | computed_reached | computed_below_threshold | disconnected_uncomputed
  deriving Repr, DecidableEq

inductive NodeResponsePolicy where
  | report_arrival_and_waveform | report_waveform_not_reached | keep_unknown_forbid_zero
  deriving Repr, DecidableEq

inductive DeliverySettlement where
  | delivered | partial_limited | reject_stale_revision
  deriving Repr, DecidableEq

inductive LabelRankingMode where
  | static_topology_full_horizon | per_frame_dynamic_rank
  deriving Repr, DecidableEq

inductive LabelLayoutDecision where
  | admit_fixed_camera | reject_frame_jumping
  deriving Repr, DecidableEq

def admitMode
    (requested : DynamicMode)
    (hasConnectedModel hasProSolver hasPmuData : Bool) : ModeVerdict :=
  match requested with
  | .topology_only => .reject_topology_cannot_close
  | .synthetic_demo =>
      if hasConnectedModel then .allow_mode else .block_missing_authority
  | .pro_dynamic_sim =>
      if hasConnectedModel && hasProSolver then .allow_mode else .block_missing_authority
  | .pmu_replay =>
      if hasConnectedModel && hasPmuData then .allow_mode else .block_missing_authority

def allowUpgradeReadiness (mode : DynamicMode) : Bool :=
  match mode with
  | .topology_only | .synthetic_demo => false
  | .pro_dynamic_sim | .pmu_replay => false

def allowSilentFallbackToSynthetic
    (requested : DynamicMode) (_hasRequiredAuthority : Bool) : Bool :=
  match requested with
  | .synthetic_demo => true
  | .topology_only | .pro_dynamic_sim | .pmu_replay => false

def selectDisturbanceSource (st : SourceStatus) : SourceVerdict :=
  match st with
  | .specified_valid => .use_specified
  | .specified_missing | .specified_ambiguous | .specified_disconnected => .block_disambiguate
  | .auto_recommended => .use_recommended
  | .no_candidate => .block_no_source

def evaluateNodeResponse (r : NodeReachability) : NodeResponsePolicy :=
  match r with
  | .computed_reached => .report_arrival_and_waveform
  | .computed_below_threshold => .report_waveform_not_reached
  | .disconnected_uncomputed => .keep_unknown_forbid_zero

def settleOscillationDelivery
    (modelRevMatches scenarioRevMatches : Bool)
    (mode : DynamicMode)
    (htmlVerified zipVerified digestMatches replyLinksPresent auxiliaryOnly : Bool) : DeliverySettlement :=
  if !modelRevMatches || !scenarioRevMatches then
    .reject_stale_revision
  else if mode == .topology_only then
    .partial_limited
  else if htmlVerified && zipVerified && digestMatches && replyLinksPresent && !auxiliaryOnly then
    .delivered
  else
    .partial_limited

def admitFixedCameraLabels (fixedCamera : Bool) (ranking : LabelRankingMode) : LabelLayoutDecision :=
  if !fixedCamera then
    .admit_fixed_camera
  else
    match ranking with
    | .static_topology_full_horizon => .admit_fixed_camera
    | .per_frame_dynamic_rank => .reject_frame_jumping

-- Proven Safety Theorems (14)

theorem topologyOnlyNeverClosesMode (c p m : Bool) :
    admitMode .topology_only c p m = .reject_topology_cannot_close := rfl

theorem proDynamicRequiresSolver (c m : Bool) :
    admitMode .pro_dynamic_sim c false m = .block_missing_authority := by
  cases c <;> rfl

theorem pmuReplayRequiresPmuData (c p : Bool) :
    admitMode .pmu_replay c p false = .block_missing_authority := by
  cases c <;> rfl

theorem syntheticNeverUpgradesSourceReadiness :
    allowUpgradeReadiness .synthetic_demo = false := rfl

theorem proAndPmuNeverFallbackToSynthetic (a : Bool) :
    allowSilentFallbackToSynthetic .pro_dynamic_sim a = false ∧
    allowSilentFallbackToSynthetic .pmu_replay a = false := ⟨rfl, rfl⟩

theorem missingAmbiguousOrDisconnectedSpecifiedSourceNeverSubstituted :
    selectDisturbanceSource .specified_missing = .block_disambiguate ∧
    selectDisturbanceSource .specified_ambiguous = .block_disambiguate ∧
    selectDisturbanceSource .specified_disconnected = .block_disambiguate := ⟨rfl, rfl, rfl⟩

theorem disconnectedStationAlwaysUnknownForbidZero :
    evaluateNodeResponse .disconnected_uncomputed = .keep_unknown_forbid_zero := rfl

theorem staleModelOrScenarioRevisionRejected
    (m : DynamicMode) (h z d l a : Bool) :
    settleOscillationDelivery false true m h z d l a = .reject_stale_revision ∧
    settleOscillationDelivery true false m h z d l a = .reject_stale_revision := ⟨rfl, rfl⟩

theorem topologyModeNeverSettlesDelivered
    (mr sr h z d l a : Bool) :
    settleOscillationDelivery mr sr .topology_only h z d l a ≠ .delivered := by
  cases mr <;> cases sr <;> cases h <;> cases z <;> cases d <;> cases l <;> cases a <;> decide

theorem auxiliaryOnlyNeverSettlesDelivered
    (mr sr h z d l : Bool) (m : DynamicMode) :
    settleOscillationDelivery mr sr m h z d l true ≠ .delivered := by
  cases mr <;> cases sr <;> cases m <;> cases h <;> cases z <;> cases d <;> cases l <;> decide

theorem missingZipOrCorruptDigestNeverSettlesDelivered
    (mr sr h l a : Bool) (m : DynamicMode) :
    settleOscillationDelivery mr sr m h false true l a ≠ .delivered ∧
    settleOscillationDelivery mr sr m h true false l a ≠ .delivered := by
  constructor <;> cases mr <;> cases sr <;> cases m <;> cases h <;> cases l <;> cases a <;> decide

theorem missingHtmlOrReplyLinksNeverSettlesDelivered
    (mr sr z d a : Bool) (m : DynamicMode) :
    settleOscillationDelivery mr sr m false z d true a ≠ .delivered ∧
    settleOscillationDelivery mr sr m true z d false a ≠ .delivered := by
  constructor <;> cases mr <;> cases sr <;> cases m <;> cases z <;> cases d <;> cases a <;> decide

theorem fixedCameraRejectsPerFrameDynamicRanking :
    admitFixedCameraLabels true .per_frame_dynamic_rank = .reject_frame_jumping := rfl

theorem fixedCameraAdmitsStaticFullHorizonRanking :
    admitFixedCameraLabels true .static_topology_full_horizon = .admit_fixed_camera := rfl

private def bStr (b : Bool) : String := if b then "true" else "false"

private def modeStr : DynamicMode → String
  | .topology_only => "topology_only"
  | .synthetic_demo => "synthetic_demo"
  | .pro_dynamic_sim => "pro_dynamic_sim"
  | .pmu_replay => "pmu_replay"

private def modeVerdictStr : ModeVerdict → String
  | .allow_mode => "allow_mode"
  | .block_missing_authority => "block_missing_authority"
  | .reject_topology_cannot_close => "reject_topology_cannot_close"

private def srcStatusStr : SourceStatus → String
  | .specified_valid => "specified_valid"
  | .specified_missing => "specified_missing"
  | .specified_ambiguous => "specified_ambiguous"
  | .specified_disconnected => "specified_disconnected"
  | .auto_recommended => "auto_recommended"
  | .no_candidate => "no_candidate"

private def srcVerdictStr : SourceVerdict → String
  | .use_specified => "use_specified"
  | .use_recommended => "use_recommended"
  | .block_disambiguate => "block_disambiguate"
  | .block_no_source => "block_no_source"

private def reachStr : NodeReachability → String
  | .computed_reached => "computed_reached"
  | .computed_below_threshold => "computed_below_threshold"
  | .disconnected_uncomputed => "disconnected_uncomputed"

private def respStr : NodeResponsePolicy → String
  | .report_arrival_and_waveform => "report_arrival_and_waveform"
  | .report_waveform_not_reached => "report_waveform_not_reached"
  | .keep_unknown_forbid_zero => "keep_unknown_forbid_zero"

private def settleStr : DeliverySettlement → String
  | .delivered => "delivered"
  | .partial_limited => "partial_limited"
  | .reject_stale_revision => "reject_stale_revision"

private def rankStr : LabelRankingMode → String
  | .static_topology_full_horizon => "static_topology_full_horizon"
  | .per_frame_dynamic_rank => "per_frame_dynamic_rank"

private def labelDecStr : LabelLayoutDecision → String
  | .admit_fixed_camera => "admit_fixed_camera"
  | .reject_frame_jumping => "reject_frame_jumping"

private def allModes : List DynamicMode :=
  [.topology_only, .synthetic_demo, .pro_dynamic_sim, .pmu_replay]

private def allSourceStatuses : List SourceStatus :=
  [.specified_valid, .specified_missing, .specified_ambiguous, .specified_disconnected, .auto_recommended, .no_candidate]

private def allReach : List NodeReachability :=
  [.computed_reached, .computed_below_threshold, .disconnected_uncomputed]

private def allRankings : List LabelRankingMode :=
  [.static_topology_full_horizon, .per_frame_dynamic_rank]

private def bools : List Bool := [false, true]

def emitTables : IO Unit := do
  for m in allModes do
    for c in bools do
      for p in bools do
        for d in bools do
          IO.println s!"mode|{modeStr m}|{bStr c}|{bStr p}|{bStr d}={modeVerdictStr (admitMode m c p d)}"
  for m in allModes do
    IO.println s!"upgrade_readiness|{modeStr m}={bStr (allowUpgradeReadiness m)}"
  for m in allModes do
    for a in bools do
      IO.println s!"fallback_synthetic|{modeStr m}|{bStr a}={bStr (allowSilentFallbackToSynthetic m a)}"
  for st in allSourceStatuses do
    IO.println s!"source_selection|{srcStatusStr st}={srcVerdictStr (selectDisturbanceSource st)}"
  for r in allReach do
    IO.println s!"node_response|{reachStr r}={respStr (evaluateNodeResponse r)}"
  for mr in bools do
    for sr in bools do
      for m in allModes do
        for h in bools do
          for z in bools do
            for dg in bools do
              for l in bools do
                for aux in bools do
                  let key := s!"delivery|{bStr mr}|{bStr sr}|{modeStr m}|{bStr h}|{bStr z}|{bStr dg}|{bStr l}|{bStr aux}"
                  IO.println s!"{key}={settleStr (settleOscillationDelivery mr sr m h z dg l aux)}"
  for fc in bools do
    for rk in allRankings do
      IO.println s!"label_layout|{bStr fc}|{rankStr rk}={labelDecStr (admitFixedCameraLabels fc rk)}"

end OscillationPolicy

#print axioms OscillationPolicy.topologyOnlyNeverClosesMode
#print axioms OscillationPolicy.proDynamicRequiresSolver
#print axioms OscillationPolicy.pmuReplayRequiresPmuData
#print axioms OscillationPolicy.syntheticNeverUpgradesSourceReadiness
#print axioms OscillationPolicy.proAndPmuNeverFallbackToSynthetic
#print axioms OscillationPolicy.missingAmbiguousOrDisconnectedSpecifiedSourceNeverSubstituted
#print axioms OscillationPolicy.disconnectedStationAlwaysUnknownForbidZero
#print axioms OscillationPolicy.staleModelOrScenarioRevisionRejected
#print axioms OscillationPolicy.topologyModeNeverSettlesDelivered
#print axioms OscillationPolicy.auxiliaryOnlyNeverSettlesDelivered
#print axioms OscillationPolicy.missingZipOrCorruptDigestNeverSettlesDelivered
#print axioms OscillationPolicy.missingHtmlOrReplyLinksNeverSettlesDelivered
#print axioms OscillationPolicy.fixedCameraRejectsPerFrameDynamicRanking
#print axioms OscillationPolicy.fixedCameraAdmitsStaticFullHorizonRanking

def main : IO Unit := OscillationPolicy.emitTables
