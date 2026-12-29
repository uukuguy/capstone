/- Publication decisions. Classification is performed by the host and is
   checked separately. No decoder failure has an edge to raw presentation. -/
import Std

set_option autoImplicit false

namespace Reader

inductive Shape where
  | prose | structured | internal | invalid
  deriving DecidableEq, Repr
inductive Decode where
  | untouched | data | extracted | failed
  deriving DecidableEq, Repr
inductive Channel where
  | text | data | projected | reject
  deriving DecidableEq, Repr

def choose (pending : Bool) : Shape → Decode → Channel
  | .prose, .untouched => .text
  | .structured, .data => if pending then .reject else .data
  | .structured, .extracted | .internal, .extracted => if pending then .reject else .projected
  | _, _ => .reject

-- A structured head takes precedence over the plain-text fallback.
-- Fence handling, escaped names and schema validation are host obligations.
def classify (trimmed : List Char) (marker invalid otherStructured : Bool) : Shape :=
  if invalid then .invalid
  else if marker then .internal
  else if trimmed.head? == some '{' || otherStructured then .structured
  else .prose

theorem noObjectFallback (tail : List Char) (marker invalid other pending : Bool) (d : Decode) :
    choose pending (classify ('{' :: tail) marker invalid other) d ≠ .text := by
  cases invalid <;> cases marker <;> cases pending <;> cases d <;> simp [classify, choose]

theorem failureHidden (s : Shape) (p : Bool) : choose p s .failed = .reject := by
  cases s <;> rfl

theorem protocolSeparated (p : Bool) (d : Decode) :
    choose p .internal d = .projected ∨ choose p .internal d = .reject := by
  cases p <;> cases d <;> decide

theorem fragmentHidden (s : Shape) (d : Decode) (h : s ≠ .prose) :
    choose true s d = .reject := by
  cases s <;> cases d <;> simp_all [choose]

theorem checkedDataOnly (s : Shape) (d : Decode) (p : Bool) :
    choose p s d = .data ↔ s = .structured ∧ d = .data ∧ p = false := by
  cases p <;> cases d <;> cases s <;> decide

structure Visible (α : Type) where
  body : α
  brief : Option α
  complete : Bool

def publish {α : Type} (channel : Channel) (raw annotated extracted notice : α)
    (brief : Option α) (finished : Bool) : Visible α :=
  match channel with
  | .text => ⟨raw, brief, finished⟩
  | .data => ⟨annotated, brief, finished⟩
  | .projected => ⟨extracted, brief, finished⟩
  | .reject => ⟨notice, none, false⟩

theorem rawIndependent {α : Type} (p : Bool) (s : Shape) (d : Decode) (h : s ≠ .prose)
    (raw₁ raw₂ data answer notice : α) (brief : Option α) (finished : Bool) :
    publish (choose p s d) raw₁ data answer notice brief finished =
    publish (choose p s d) raw₂ data answer notice brief finished := by
  cases p <;> cases s <;> cases d <;> simp_all [choose, publish]

theorem rejectedHasNoBriefOrSuccess {α : Type} (raw data answer notice : α)
    (brief : Option α) (finished : Bool) :
    publish .reject raw data answer notice brief finished = ⟨notice, none, false⟩ := rfl

theorem noCompletionUpgrade {α : Type} (channel : Channel) (raw data answer notice : α)
    (brief : Option α) : (publish channel raw data answer notice brief false).complete = false := by
  cases channel <;> rfl

/- Apply this second decision only to a final answer, after protocol admission.
   A verified question uses the separate input-request contract. -/
inductive Material where
  | ordinary | measured | coverage | partialReport | timeout | blocked | directory
  deriving DecidableEq, Repr

def material (expired product missing : Bool) : Material :=
  if expired then (if product then .timeout else .blocked)
  else if missing then (if product then .partialReport else .coverage)
  else if product then .measured else .ordinary

-- A directory is useful for routing, never for substantiating a result.
-- Keep stronger product, coverage and timeout decisions unchanged.
def checkedMaterial (expired product missing guidanceOnly : Bool) : Material :=
  match material expired product missing with
  | .ordinary => if guidanceOnly then .directory else .ordinary
  | m => m

def resultBody {α : Type} (m : Material) (draft verified notice partialBody timedOut : α) : Option α :=
  match m with
  | .ordinary => some draft
  | .measured => some verified
  | .coverage => some notice
  | .directory => some notice
  | .partialReport => some partialBody
  | .timeout => some timedOut
  | .blocked => none

theorem partialIndependent {α : Type} (p : Bool) (x y verified notice part delay : α) :
    resultBody (material false p true) x verified notice part delay =
    resultBody (material false p true) y verified notice part delay := by
  cases p <;> rfl

theorem preserveVerified (p : Bool) :
    material false p true = (if p then .partialReport else .coverage) := by
  cases p <;> rfl

theorem timeoutNeedsProduct (missing : Bool) :
    material true false missing = .blocked ∧ material true true missing = .timeout := by
  constructor <;> rfl

theorem ordinaryIff (t p g : Bool) :
    material t p g = .ordinary ↔ t = false ∧ p = false ∧ g = false := by
  cases t <;> cases p <;> cases g <;> decide

theorem directoryIndependent {α : Type} (x y verified notice part delay : α) :
    resultBody (checkedMaterial false false false true) x verified notice part delay =
    resultBody (checkedMaterial false false false true) y verified notice part delay := by rfl

theorem directoryOnly (t p g d : Bool) :
    checkedMaterial t p g d = .directory ↔ t = false ∧ p = false ∧ g = false ∧ d = true := by
  cases t <;> cases p <;> cases g <;> cases d <;> decide

theorem checkedPreserved (t p g d : Bool) (h : material t p g ≠ .ordinary) :
    checkedMaterial t p g d = material t p g := by
  unfold checkedMaterial
  cases hval : material t p g <;> simp_all

-- Before the host accepts a draft, keep preparation separate from
-- usable evidence. This never selects a tool or interprets a question.
inductive Draft where
  | review | advance | bind
  deriving DecidableEq, Repr

def draft (active evidence prepared quantity : Bool) : Draft :=
  if !active || evidence then .review
  else if prepared then .advance
  else if quantity then .bind
  else .review

theorem noPrematureReply (q : Bool) : draft true false true q = .advance := by rfl

theorem noUnboundQuantity (p : Bool) : draft true false p true ≠ .review := by
  cases p <;> decide

theorem preserveIndependent : draft true false false false = .review := by rfl

theorem cannotForceWork (e p q : Bool) : draft false e p q = .review := by rfl

theorem reviewVerified (s p q : Bool) : draft s true p q = .review := by
  cases s <;> rfl

-- The parser supplies a role for every decimal position. Nothing about
-- one equation or definition can justify a separate measured value.
inductive Literal where
  | layout | definition | value
  deriving DecidableEq, Repr

def needsBasis (independent earlier : Bool) : Literal → Bool
  | .layout => earlier
  | .definition => earlier || !independent
  | .value => true

def scan (independent earlier : Bool) : List Literal → Bool
  | [] => earlier
  | h :: t => scan independent (needsBasis independent earlier h) t

theorem scanExact (i b : Bool) (xs : List Literal) :
    scan i b xs = true ↔ b = true ∨ .value ∈ xs ∨ (i = false ∧ .definition ∈ xs) := by
  induction xs generalizing b with
  | nil => simp [scan]
  | cons h t ih =>
    rw [scan, ih]
    cases h <;> cases b <;> cases i <;> simp [needsBasis]

theorem mixedClaim (i p : Bool) (xs : List Literal) (h : .value ∈ xs) :
    draft true false p (scan i false xs) ≠ .review := by
  rw [(scanExact i false xs).mpr (Or.inr (Or.inl h))]
  exact noUnboundQuantity p

theorem definitionsOnly (xs : List Literal) (h : Literal.value ∉ xs) :
    draft true false false (scan true false xs) = .review := by
  have clear : scan true false xs ≠ true := by simp [scanExact, h]
  rw [Bool.eq_false_iff.mpr clear]
  exact preserveIndependent

-- A staged fragment is not a result. A same-source predecessor only
-- permits a pointer to an earlier answer, never a new measurement.
inductive Staging where
  | unchanged | limited | previous
  deriving DecidableEq, Repr

def staging (hasBytes other current : Bool) : Staging :=
  if !hasBytes || other then .unchanged
  else if current then .previous else .limited

theorem previousIff (b o c : Bool) :
    staging b o c = .previous ↔ b = true ∧ o = false ∧ c = true := by
  cases b <;> cases o <;> cases c <;> decide

theorem stagedLimited (c : Bool) : staging true false c ≠ .unchanged := by
  cases c <;> decide

theorem keepOtherResult (b c : Bool) : staging b true c = .unchanged := by
  cases b <;> rfl

theorem noStagedBytes (o c : Bool) : staging false o c = .unchanged := by rfl

-- A stopped turn can point to an earlier result or a pending choice.
-- This type has no branch that can start a read or authorize a calculation.
inductive Recovery where
  | keep | previous | pending
  deriving DecidableEq, Repr

def recovery (held passive saved offer : Bool) : Recovery :=
  if !held || !passive || saved == offer then .keep
  else if offer then .pending else .previous

theorem pendingIff (h p s o : Bool) :
    recovery h p s o = .pending ↔ h = true ∧ p = true ∧ s = false ∧ o = true := by
  cases h <;> cases p <;> cases s <;> cases o <;> decide

theorem savedHintIff (h p s o : Bool) :
    recovery h p s o = .previous ↔ h = true ∧ p = true ∧ s = true ∧ o = false := by
  cases h <;> cases p <;> cases s <;> cases o <;> decide

theorem preserveOtherWork (h s o : Bool) : recovery h false s o = .keep := by
  cases h <;> rfl

theorem ambiguousHint (h p s : Bool) : recovery h p s s = .keep := by
  cases h <;> cases p <;> cases s <;> rfl

-- A product is identified by its result, its exact source receipt and the
-- public section rebuilt from that receipt. These are opaque identities.
structure Product where
  result : String
  source : String
  sectionId : String
  deriving DecidableEq

def deliverable (preserved pending proposed offered : Bool) : Bool :=
  preserved && (!pending || proposed) && (!proposed || offered)

def handoff (chosen shown : List Product) (pending : Bool)
    (offers : List String) (next : Option String) : Bool :=
  deliverable (decide (chosen = shown)) pending next.isSome
    (match next with
     | none => false
     | some action => decide (action ∈ offers))

theorem sameProducts {chosen shown : List Product} {pending : Bool}
    {offers : List String} {next : Option String}
    (ok : handoff chosen shown pending offers next = true) : chosen = shown := by
  simp [handoff, deliverable] at ok
  exact ok.1.1

theorem nextStepRequired (chosen shown : List Product) (offers : List String) :
    handoff chosen shown true offers none = false := by
  simp [handoff, deliverable]

theorem nextStepOffered {chosen shown : List Product} {pending : Bool}
    {offers : List String} {action : String}
    (ok : handoff chosen shown pending offers (some action) = true) : action ∈ offers := by
  simp [handoff, deliverable] at ok
  exact ok.2

theorem progressCanShip (products : List Product) (step : String) (offers : List String)
    (available : step ∈ offers) : handoff products products true offers (some step) = true := by
  simp [handoff, deliverable, available]

-- Only current public business entries belong in the progress list.
-- A diagnostic count is not a list of user tasks.
def showEntry (current publicText : Bool) := current && publicText

theorem currentEntryOnly (c p : Bool) :
    showEntry c p = true ↔ c = true ∧ p = true := by simp [showEntry]

inductive Status where
  | complete | reported | limited | needsInput
  deriving DecidableEq, Repr

inductive Display where
  | completed | answered | resume | confirm
  deriving DecidableEq, Repr

def display (consistent : Bool) : Status → Display
  | .complete => if consistent then .completed else .answered
  | .reported => .answered
  | .limited => .resume
  | .needsInput => .confirm

theorem completionOnly (c : Bool) (s : Status) :
    display c s = .completed ↔ c = true ∧ s = .complete := by
  cases c <;> cases s <;> decide

theorem partialCanContinue (c : Bool) : display c .limited = .resume := by rfl

theorem clarificationVisible (c : Bool) : display c .needsInput = .confirm := by rfl

-- Free text can name a receipt without binding a quantity to a field.
-- Preserve links, but do not certify that text as a measured fact.
structure Finding where
  text : String
  status : String
  refs : List String
  targets : List String

def reviewNumber (measured decimal bound notice : Bool) : Bool :=
  measured && ((decimal && !bound) || notice)

def assess (measured decimal bound : Bool) (note : String) (f : Finding) : Finding :=
  if reviewNumber measured decimal bound (f.text == note)
  then {f with text := note, status := "limited"}
  else f

theorem numberNeedsReview (note : String) (f : Finding) :
    assess true true false note f = {f with text := note, status := "limited"} := by
  simp [assess, reviewNumber]

theorem noticeCannotConfirm (d b : Bool) (f : Finding) :
    (assess true d b f.text f).status = "limited" := by simp [assess, reviewNumber]

theorem assessmentLinks (m d b : Bool) (note : String) (f : Finding) :
    (assess m d b note f).refs = f.refs ∧ (assess m d b note f).targets = f.targets := by
  unfold assess
  split <;> exact ⟨rfl, rfl⟩

theorem unrelatedUnchanged (d b : Bool) (note : String) (f : Finding) :
    assess false d b note f = f := by rfl

theorem qualitativeUnchanged (note : String) (f : Finding) (h : f.text ≠ note) :
    assess true false false note f = f := by simp [assess, reviewNumber, h]

theorem boundPreserved (note : String) (f : Finding) (h : f.text ≠ note) :
    assess true true true note f = f := by simp [assess, reviewNumber, h]

/- An optional presentation is a projection of this body. It cannot change
   the body, add another claim or turn a rejected answer into a visible card. -/
def admitView (readable same fields : Bool) : Bool :=
  readable && same && fields

def withView (body projected : String) (readable : Bool) (checks : List Bool) :
    String × Option String :=
  (body, if admitView readable (body == projected) (checks.all id) then some projected else none)

theorem viewExact (r s f : Bool) :
    admitView r s f = true ↔ r = true ∧ s = true ∧ f = true := by
  simp [admitView, and_assoc]

theorem independentBody (body projected : String) (r : Bool) (checks : List Bool) :
    (withView body projected r checks).1 = body := by rfl

theorem visibleView (body projected : String) (r : Bool) (checks : List Bool)
    (ok : (withView body projected r checks).2 = some projected) :
    r = true ∧ body = projected ∧ ∀ f ∈ checks, f = true := by
  simpa [withView, admitView, and_assoc] using ok

/- Pre-commit delivery gate. No draft may commit unless it passes the same
   presentation admission checked at delivery, preventing post-hoc wipes
   after the model exits. -/
inductive CommitDecision where
  | accept | rejectRetry
  deriving DecidableEq, Repr

def commitGate (hasBody hasTag isMeta admitted draftOk : Bool) : CommitDecision :=
  if hasBody && !hasTag && !isMeta && admitted && draftOk
  then .accept
  else .rejectRetry

theorem commitImpliesAdmitted (b t m a d : Bool)
    (h : commitGate b t m a d = .accept) :
    b = true ∧ t = false ∧ m = false ∧ a = true ∧ d = true := by
  cases b <;> cases t <;> cases m <;> cases a <;> cases d <;> simp_all [commitGate]

theorem unadmittedAlwaysRejected (b t m d : Bool) :
    commitGate b t m false d = .rejectRetry := by
  cases b <;> cases t <;> cases m <;> cases d <;> rfl

theorem validCommitAccepted :
    commitGate true false false true true = .accept := by rfl

/- Work-mode entry admission. Capstone text commands enter the verified aligned
   state machine by default. Answer-only is a restrictive request. A caller
   outside the supported text path must never fall back to enabled tools. -/
inductive RequestedMode where
  | omitted | aligned | standard | answer_only
  deriving DecidableEq, Repr

inductive AdmittedMode where
  | aligned | standard | answer_only | reject
  deriving DecidableEq, Repr

def resolveEntryMode (isCapstone isText : Bool) : RequestedMode → AdmittedMode
  | .answer_only => if isCapstone && isText then .answer_only else .reject
  | .standard => .standard
  | .aligned => .aligned
  | .omitted => if isCapstone && isText then .aligned else .standard

theorem answerOnlyExact (c t : Bool) :
    resolveEntryMode c t .answer_only = .answer_only ↔ c = true ∧ t = true := by
  cases c <;> cases t <;> decide

theorem restrictiveNeverWidens (c t : Bool) :
    resolveEntryMode c t .answer_only = .answer_only ∨
    resolveEntryMode c t .answer_only = .reject := by
  cases c <;> cases t <;> decide

theorem defaultEntersAligned :
    resolveEntryMode true true .omitted = .aligned := by rfl

theorem explicitStandardFallback (c t : Bool) :
    resolveEntryMode c t .standard = .standard := by rfl

theorem explicitAlignedPreserved (c t : Bool) :
    resolveEntryMode c t .aligned = .aligned := by rfl

theorem nonCapstoneNeverUpgrades (t : Bool) :
    resolveEntryMode false t .omitted = .standard := by rfl

theorem nonTextNeverUpgrades (c : Bool) :
    resolveEntryMode c false .omitted = .standard := by
  cases c <;> rfl

-- Material input binding for isolated bash commands.
-- An unrelated command must bind no resources; explicit variable/ID references
-- stay specific; dynamic CAPSTONE_INPUT_ iteration or task resources/ root
-- scans select bulk binding (still intersected with opened resources by host).
inductive MaterialBindMode where
  | none | specific | bulk
  deriving DecidableEq, Repr

def resolveMaterialBinding (hasLiteral hasResourceId hasDynamicPrefix hasInputRoot : Bool) : MaterialBindMode :=
  if hasDynamicPrefix || hasInputRoot then .bulk
  else if hasLiteral || hasResourceId then .specific
  else .none

theorem unrelatedCommandBindsNone :
    resolveMaterialBinding false false false false = .none := rfl

theorem specificNeverBulk (l r : Bool) (h : l = true ∨ r = true) :
    resolveMaterialBinding l r false false = .specific := by
  cases l <;> cases r <;> simp_all [resolveMaterialBinding]

theorem bulkOverridesSpecific (l r d p : Bool) (h : d = true ∨ p = true) :
    resolveMaterialBinding l r d p = .bulk := by
  cases l <;> cases r <;> cases d <;> cases p <;> simp_all [resolveMaterialBinding]

theorem bindingRequiresExplicitSignal (l r d p : Bool) :
    resolveMaterialBinding l r d p ≠ .none ↔ l = true ∨ r = true ∨ d = true ∨ p = true := by
  cases l <;> cases r <;> cases d <;> cases p <;> decide

-- Work-tool delivery schema and repair guidance must share one predicate so
-- repair prompts never suggest agent_work.deliver when the schema omits it
-- or while pending reads block delivery.
def allowWorkDeliver (hasBasis indexed pending draftAdvance : Bool) : Bool :=
  hasBasis && indexed && !pending && !draftAdvance

theorem draftAdvanceBlocksDeliver (b i p : Bool) :
    allowWorkDeliver b i p true = false := by
  cases b <;> cases i <;> cases p <;> rfl

theorem pendingBlocksDeliver (b i a : Bool) :
    allowWorkDeliver b i true a = false := by
  cases b <;> cases i <;> cases a <;> rfl

theorem noBasisBlocksDeliver (i p a : Bool) :
    allowWorkDeliver false i p a = false := by
  cases i <;> cases p <;> cases a <;> rfl

theorem repairGuidanceConsistent (b i p a : Bool) :
    allowWorkDeliver b i p a = true ↔ b = true ∧ i = true ∧ p = false ∧ a = false := by
  cases b <;> cases i <;> cases p <;> cases a <;> decide

-- Pure local-file compact sessions (no published gateway read graph) omit the
-- multi-field graph-mutation changes schema (op/reason/bind/follow/repeat).
def allowWorkChanges (compact published hasGrants indexed : Bool) : Bool :=
  if !compact then true
  else if !published then false
  else indexed || hasGrants

theorem compactLocalOmitsChanges (g i : Bool) :
    allowWorkChanges true false g i = false := by
  cases g <;> cases i <;> rfl

theorem nonCompactKeepsChanges (p g i : Bool) :
    allowWorkChanges false p g i = true := by
  cases p <;> cases g <;> cases i <;> rfl

theorem compactGatewayChangesExact (g i : Bool) :
    allowWorkChanges true true g i = true ↔ g = true ∨ i = true := by
  cases g <;> cases i <;> decide

inductive RepairRoute where
  | toolOnly
  | directTextOnly
  | workOrDirectText
  deriving DecidableEq, Repr

-- Repair guidance distinguishes three states so local-file computations with
-- verified basis never get told to re-run bash when a final answer tag slips.
def repairRoute (hasBasis indexed pending draftAdvance : Bool) : RepairRoute :=
  if !hasBasis || draftAdvance then .toolOnly
  else if allowWorkDeliver hasBasis indexed pending draftAdvance then .workOrDirectText
  else .directTextOnly

theorem repairToolOnlyIff (b i p a : Bool) :
    repairRoute b i p a = .toolOnly ↔ b = false ∨ a = true := by
  cases b <;> cases i <;> cases p <;> cases a <;> decide

theorem repairWorkDeliverMatchesSchema (b i p a : Bool) :
    repairRoute b i p a = .workOrDirectText ↔ allowWorkDeliver b i p a = true := by
  cases b <;> cases i <;> cases p <;> cases a <;> decide

theorem repairDirectTextIff (b i p a : Bool) :
    repairRoute b i p a = .directTextOnly ↔ b = true ∧ (i = false ∨ p = true) ∧ a = false := by
  cases b <;> cases i <;> cases p <;> cases a <;> decide

-- Under silent discovery in compact mode, keep agent_tool_load scoped to
-- unloaded local tools until an external gateway tool is published or searched.
def allowOpenToolLoader (compact hasSearch published catalogSearched : Bool) : Bool :=
  !compact || (hasSearch && (published || catalogSearched))

theorem silentLocalUsesLocalLoader (h : Bool) :
    allowOpenToolLoader true h false false = false := by
  cases h <;> rfl

theorem catalogSearchOpensLoader (p : Bool) :
    allowOpenToolLoader true true p true = true := by
  cases p <;> rfl

theorem publishedGatewayOpensLoader (s : Bool) :
    allowOpenToolLoader true true true s = true := by
  cases s <;> rfl

end Reader

#print axioms Reader.noObjectFallback
#print axioms Reader.failureHidden
#print axioms Reader.protocolSeparated
#print axioms Reader.fragmentHidden
#print axioms Reader.checkedDataOnly
#print axioms Reader.rawIndependent
#print axioms Reader.rejectedHasNoBriefOrSuccess
#print axioms Reader.noCompletionUpgrade
#print axioms Reader.partialIndependent
#print axioms Reader.preserveVerified
#print axioms Reader.timeoutNeedsProduct
#print axioms Reader.ordinaryIff
#print axioms Reader.directoryIndependent
#print axioms Reader.directoryOnly
#print axioms Reader.checkedPreserved
#print axioms Reader.noPrematureReply
#print axioms Reader.noUnboundQuantity
#print axioms Reader.preserveIndependent
#print axioms Reader.cannotForceWork
#print axioms Reader.reviewVerified
#print axioms Reader.scanExact
#print axioms Reader.mixedClaim
#print axioms Reader.definitionsOnly
#print axioms Reader.previousIff
#print axioms Reader.stagedLimited
#print axioms Reader.keepOtherResult
#print axioms Reader.noStagedBytes
#print axioms Reader.pendingIff
#print axioms Reader.savedHintIff
#print axioms Reader.preserveOtherWork
#print axioms Reader.ambiguousHint
#print axioms Reader.sameProducts
#print axioms Reader.nextStepRequired
#print axioms Reader.nextStepOffered
#print axioms Reader.progressCanShip
#print axioms Reader.currentEntryOnly
#print axioms Reader.completionOnly
#print axioms Reader.partialCanContinue
#print axioms Reader.clarificationVisible
#print axioms Reader.numberNeedsReview
#print axioms Reader.noticeCannotConfirm
#print axioms Reader.assessmentLinks
#print axioms Reader.unrelatedUnchanged
#print axioms Reader.qualitativeUnchanged
#print axioms Reader.boundPreserved
#print axioms Reader.viewExact
#print axioms Reader.independentBody
#print axioms Reader.visibleView
#print axioms Reader.commitImpliesAdmitted
#print axioms Reader.unadmittedAlwaysRejected
#print axioms Reader.validCommitAccepted
#print axioms Reader.answerOnlyExact
#print axioms Reader.restrictiveNeverWidens
#print axioms Reader.defaultEntersAligned
#print axioms Reader.explicitStandardFallback
#print axioms Reader.explicitAlignedPreserved
#print axioms Reader.nonCapstoneNeverUpgrades
#print axioms Reader.nonTextNeverUpgrades
#print axioms Reader.unrelatedCommandBindsNone
#print axioms Reader.specificNeverBulk
#print axioms Reader.bulkOverridesSpecific
#print axioms Reader.bindingRequiresExplicitSignal
#print axioms Reader.draftAdvanceBlocksDeliver
#print axioms Reader.pendingBlocksDeliver
#print axioms Reader.noBasisBlocksDeliver
#print axioms Reader.repairGuidanceConsistent
#print axioms Reader.compactLocalOmitsChanges
#print axioms Reader.nonCompactKeepsChanges
#print axioms Reader.compactGatewayChangesExact
#print axioms Reader.repairToolOnlyIff
#print axioms Reader.repairWorkDeliverMatchesSchema
#print axioms Reader.repairDirectTextIff
#print axioms Reader.silentLocalUsesLocalLoader
#print axioms Reader.catalogSearchOpensLoader
#print axioms Reader.publishedGatewayOpensLoader

open Reader

def main : IO Unit := do
  for pending in [false, true] do
    for shape in [Shape.prose, .structured, .internal, .invalid] do
      for decoded in [Decode.untouched, .data, .extracted, .failed] do
        let channel := choose pending shape decoded
        let v := publish channel "text" "data" "projected" "reject" (some "brief") true
        IO.println s!"{pending} {repr shape} {repr decoded} {repr channel} {v.body} {v.brief.isSome} {v.complete}"
  for expired in [false, true] do
    for product in [false, true] do
      for missing in [false, true] do
        for directory in [false, true] do
          let source := checkedMaterial expired product missing directory
          let body := resultBody source "ordinary" "measured" "coverage" "partialReport" "timeout"
          IO.println s!"{expired} {product} {missing} {directory} {repr source} {body.getD "blocked"}"
  for s in [false, true] do
    for e in [false, true] do
      for p in [false, true] do
        for q in [false, true] do
          IO.println s!"{s} {e} {p} {q} {repr (draft s e p q)}"
  for b in [false, true] do
    for o in [false, true] do
      for c in [false, true] do
        IO.println s!"{b} {o} {c} {repr (staging b o c)}"
  for i in [false, true] do
    for b in [false, true] do
      for k in [Literal.layout, .definition, .value] do
        IO.println s!"{i} {b} {repr k} {needsBasis i b k}"
  for h in [false, true] do
    for p in [false, true] do
      for s in [false, true] do
        for o in [false, true] do
          IO.println s!"{h} {p} {s} {o} {repr (recovery h p s o)}"
  for kept in [false, true] do
    for pending in [false, true] do
      for proposed in [false, true] do
        for offered in [false, true] do
          IO.println s!"{kept} {pending} {proposed} {offered} {deliverable kept pending proposed offered}"
  for c in [false, true] do
    for p in [false, true] do
      IO.println s!"{c} {p} {showEntry c p}"
  for c in [false, true] do
    for s in [Status.complete, .reported, .limited, .needsInput] do
      IO.println s!"{c} {repr s} {repr (display c s)}"
  for m in [false, true] do
    for d in [false, true] do
      for b in [false, true] do
        for n in [false, true] do
          IO.println s!"{m} {d} {b} {n} {reviewNumber m d b n}"
  for r in [false, true] do
    for s in [false, true] do
      for f in [false, true] do
        IO.println s!"{r} {s} {f} {admitView r s f}"
  for b in [false, true] do
    for t in [false, true] do
      for m in [false, true] do
        for a in [false, true] do
          for d in [false, true] do
            IO.println s!"{b} {t} {m} {a} {d} {repr (commitGate b t m a d)}"
  for c in [false, true] do
    for t in [false, true] do
      for req in [RequestedMode.omitted, .aligned, .standard, .answer_only] do
        IO.println s!"{c} {t} {repr req} {repr (resolveEntryMode c t req)}"
  for l in [false, true] do
    for r in [false, true] do
      for d in [false, true] do
        for p in [false, true] do
          IO.println s!"{l} {r} {d} {p} {repr (resolveMaterialBinding l r d p)}"
  for b in [false, true] do
    for i in [false, true] do
      for p in [false, true] do
        for a in [false, true] do
          IO.println s!"{b} {i} {p} {a} {allowWorkDeliver b i p a}"
  for c in [false, true] do
    for pub in [false, true] do
      for g in [false, true] do
        for idx in [false, true] do
          IO.println s!"{c} {pub} {g} {idx} {allowWorkChanges c pub g idx}"
  for b in [false, true] do
    for i in [false, true] do
      for p in [false, true] do
        for a in [false, true] do
          IO.println s!"{b} {i} {p} {a} {repr (repairRoute b i p a)}"
  for c in [false, true] do
    for h in [false, true] do
      for pub in [false, true] do
        for s in [false, true] do
          IO.println s!"{c} {h} {pub} {s} {allowOpenToolLoader c h pub s}"
