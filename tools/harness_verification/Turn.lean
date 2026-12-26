/- Finite authorization decisions checked against the live Pi host and SDK. -/
set_option autoImplicit false
namespace Turn

def answer (restricted text emptyGrant external executable : Bool) :=
  restricted && text && emptyGrant && !external && !executable

theorem answerExact (r t g e x : Bool) :
    answer r t g e x = true ↔ r = true ∧ t = true ∧ g = true ∧ e = false ∧ x = false := by
  simp [answer, and_assoc]

/- Only completed provider frames participate. Text is never parsed as a tool.
   Invalid frames, revocation and partial streams are tested at the transport. -/
def entryAction (toolStop call authorized nonempty : Bool) : String :=
  if toolStop && call && authorized then "directory"
  else if !toolStop && !call && nonempty then "answer"
  else "reject"

theorem directoryExact (s f a t : Bool) :
    entryAction s f a t = "directory" ↔ s = true ∧ f = true ∧ a = true := by
  cases s <;> cases f <;> cases a <;> cases t <;> decide

theorem directReplyExact (s f a t : Bool) :
    entryAction s f a t = "answer" ↔ s = false ∧ f = false ∧ t = true := by
  cases s <;> cases f <;> cases a <;> cases t <;> decide

def titleAllowed (completed restricted userNamed automatic : Bool) :=
  completed && !restricted && !userNamed && !automatic

theorem titleExact (c r u a : Bool) :
    titleAllowed c r u a = true ↔ c = true ∧ r = false ∧ u = false ∧ a = false := by
  simp [titleAllowed, and_assoc]

/- Implicit continuation only. Explicit references are resolved by the host
   against the unique completed publication in the current scope. -/
def reuse (claimsFile wrote valid delivered sameDigest : Bool) :=
  !claimsFile && !wrote && valid && delivered && sameDigest

theorem reuseExact (c w v d s : Bool) :
    reuse c w v d s = true ↔ c = false ∧ w = false ∧ v = true ∧ d = true ∧ s = true := by
  simp [reuse, and_assoc]

theorem noImplicitReuseWithoutDelivery (c w v s : Bool) :
    reuse c w v false s = false := by simp [reuse]

def probe (closed sameEntry latest : Bool) :=
  !closed && sameEntry && latest

theorem probeExact (c e l : Bool) :
    probe c e l = true ↔ c = false ∧ e = true ∧ l = true := by
  simp [probe, and_assoc]

theorem retiredCannotCommit (c e : Bool) : probe c e false = false := by
  simp [probe]

/- Structural eligibility before full binding validation and lease commit. -/
def claimContext (present absent active target identity revision native : Bool) :=
  active && target && identity && revision && (if present then !absent else absent && native)

theorem modelClaimExact (a m t i r n : Bool) :
    claimContext true a m t i r n = true ↔
      m = true ∧ t = true ∧ i = true ∧ r = true ∧ a = false := by
  simp [claimContext, and_assoc]

theorem emptyClaimExact (a m t i r n : Bool) :
    claimContext false a m t i r n = true ↔
      m = true ∧ t = true ∧ i = true ∧ r = true ∧ a = true ∧ n = true := by
  simp [claimContext, and_assoc]

/- One resident context at prepare time, before capacity enforcement. -/
def resident (conflict pinned expired selected pressure : Bool) : String :=
  if conflict then "reject"
  else if !pinned && (expired || (pressure && !selected)) then "evict"
  else "keep"

theorem conflictBeforeEviction (p e s m : Bool) :
    resident true p e s m = "reject" := by rfl

theorem pinnedPreserved (e s m : Bool) :
    resident false true e s m = "keep" := by rfl

theorem idleEviction (e s m : Bool) :
    resident false false e s m = (if e = true ∨ (s = false ∧ m = true) then "evict" else "keep") := by
  cases e <;> cases s <;> cases m <;> decide

def knowledgeRoute (work silent bound granted : Bool) : String :=
  if !bound || !granted then "skip" else if work && silent then "defer" else "load"

theorem skippedWithoutAuthority (w s b g : Bool) :
    knowledgeRoute w s b g = "skip" ↔ b = false ∨ g = false := by
  cases w <;> cases s <;> cases b <;> cases g <;> decide

theorem deferredOnlyOnDemand (w s b g : Bool) :
    knowledgeRoute w s b g = "defer" ↔ w = true ∧ s = true ∧ b = true ∧ g = true := by
  cases w <;> cases s <;> cases b <;> cases g <;> decide

theorem immediateOnlyWhenAdmitted (w s b g : Bool) :
    knowledgeRoute w s b g = "load" ↔ (w = false ∨ s = false) ∧ b = true ∧ g = true := by
  cases w <;> cases s <;> cases b <;> cases g <;> decide

def eventStep (individual slot space : Bool) : String :=
  if !individual then "reject" else if slot && space then "publish" else "wait"

theorem eventPublish (i s b : Bool) :
    eventStep i s b = "publish" ↔ i = true ∧ s = true ∧ b = true := by
  cases i <;> cases s <;> cases b <;> decide

theorem noImpossibleWait (s b : Bool) : eventStep false s b = "reject" := by rfl

def canAck (floor after cursor : Nat) :=
  decide (floor ≤ after ∧ after ≤ cursor)

theorem ackRange (f a c : Nat) : canAck f a c = true ↔ f ≤ a ∧ a ≤ c := by
  simp [canAck]

theorem retainedSuffix (f a c : Nat) (h : canAck f a c = true) :
    (a - f) + (c - a) = c - f := by
  have bounds := (ackRange f a c).mp h
  omega

def priorEligible (active sameSource sameRevision sameSchema : Bool) :=
  active && sameSource && sameRevision && sameSchema

theorem priorExact (a s r f : Bool) :
    priorEligible a s r f = true ↔ a = true ∧ s = true ∧ r = true ∧ f = true := by
  simp [priorEligible, and_assoc]

def follow (admitted terminal offered automatic review unique : Bool) :=
  admitted && !terminal && offered && (!automatic || (unique && !review))

theorem selectedOnly (a t o r u : Bool) :
    follow a t o false r u = true ↔ a = true ∧ t = false ∧ o = true := by
  simp [follow, and_assoc]

theorem automaticExact (a t o r u : Bool) :
    follow a t o true r u = true ↔
      a = true ∧ t = false ∧ o = true ∧ u = true ∧ r = false := by
  simp [follow, and_assoc]

theorem closedNeverFollows (a o x r u : Bool) : follow a true o x r u = false := by
  simp [follow]

def repeatRead (unknown prohibited navigation live cached : Bool) :=
  !unknown && !prohibited && (!navigation || (cached && !live))

theorem unknownNeverReplayed (p n l c : Bool) : repeatRead true p n l c = false := by rfl

theorem navigationOnlyFromCache (x p l c : Bool) :
    repeatRead x p true l c = true ↔ x = false ∧ p = false ∧ c = true ∧ l = false := by
  simp [repeatRead, and_assoc]

def sourceRoute (protectedTool busy cooling : Bool) : String :=
  if !protectedTool then "local"
  else if cooling then "cooldown"
  else if busy then "in_flight"
  else "acquire"

theorem exclusive (p b c : Bool) :
    sourceRoute p b c = "acquire" ↔ p = true ∧ b = false ∧ c = false := by
  cases p <;> cases b <;> cases c <;> decide

theorem localAvailable (b c : Bool) : sourceRoute false b c = "local" := by rfl

/- Completion at the receipt boundary is necessary, not sufficient, for
   successful delivery. Pagination and evidence are checked separately. -/
def incomplete (busy unresolved gap more stopped : Bool) : Bool :=
  busy || unresolved || gap || (more && stopped)

theorem candidateForDelivery (b u g m s : Bool) :
    incomplete b u g m s = false ↔ b = false ∧ u = false ∧ g = false ∧
      (m = false ∨ s = false) := by
  cases b <;> cases u <;> cases g <;> cases m <;> cases s <;> decide

theorem refusedPageIncomplete (b u g : Bool) :
    incomplete b u g true true = true := by simp [incomplete]

def validNavigation (state : String) (choice actions : Bool) :=
  if actions then state == "review" || (state == "ready" && !choice)
  else state == "stop" || state == (if choice then "clarify" else "done")

theorem readyRequiresUnambiguousAction (r a : Bool) :
    validNavigation "ready" r a = true ↔ r = false ∧ a = true := by
  cases r <;> cases a <;> decide

theorem noActionOnStop (r : Bool) : validNavigation "stop" r true = false := by decide +revert
theorem clarifyWithoutAction (r a : Bool) :
    validNavigation "clarify" r a = true ↔ r = true ∧ a = false := by
  cases r <;> cases a <;> decide

end Turn

#print axioms Turn.answerExact
#print axioms Turn.directoryExact
#print axioms Turn.directReplyExact
#print axioms Turn.titleExact
#print axioms Turn.reuseExact
#print axioms Turn.noImplicitReuseWithoutDelivery
#print axioms Turn.probeExact
#print axioms Turn.retiredCannotCommit
#print axioms Turn.modelClaimExact
#print axioms Turn.emptyClaimExact
#print axioms Turn.conflictBeforeEviction
#print axioms Turn.pinnedPreserved
#print axioms Turn.idleEviction
#print axioms Turn.eventPublish
#print axioms Turn.noImpossibleWait
#print axioms Turn.ackRange
#print axioms Turn.retainedSuffix
#print axioms Turn.priorExact
#print axioms Turn.skippedWithoutAuthority
#print axioms Turn.deferredOnlyOnDemand
#print axioms Turn.immediateOnlyWhenAdmitted
#print axioms Turn.selectedOnly
#print axioms Turn.automaticExact
#print axioms Turn.closedNeverFollows
#print axioms Turn.unknownNeverReplayed
#print axioms Turn.navigationOnlyFromCache
#print axioms Turn.exclusive
#print axioms Turn.localAvailable
#print axioms Turn.candidateForDelivery
#print axioms Turn.refusedPageIncomplete
#print axioms Turn.readyRequiresUnambiguousAction
#print axioms Turn.noActionOnStop
#print axioms Turn.clarifyWithoutAction

open Turn
def main : IO Unit := do
  for f in [:4] do
    for a in [:4] do
      for c in [:4] do
        IO.println s!"ack {f} {a} {c} {canAck f a c}"
  let bits := [false,true]
  for a in bits do
    for b in bits do
      for c in bits do
        IO.println s!"event {a} {b} {c} {eventStep a b c}"
        IO.println s!"probe {a} {b} {c} {probe a b c}"
        IO.println s!"source {a} {b} {c} {sourceRoute a b c}"
        for d in bits do
          IO.println s!"entry {a} {b} {c} {d} {entryAction a b c d}"
          IO.println s!"title {a} {b} {c} {d} {titleAllowed a b c d}"
          IO.println s!"prior {a} {b} {c} {d} {priorEligible a b c d}"
          IO.println s!"knowledge {a} {b} {c} {d} {knowledgeRoute a b c d}"
          for e in bits do
            IO.println s!"answer {a} {b} {c} {d} {e} {answer a b c d e}"
            IO.println s!"reuse {a} {b} {c} {d} {e} {reuse a b c d e}"
            IO.println s!"repeat {a} {b} {c} {d} {e} {repeatRead a b c d e}"
            IO.println s!"incomplete {a} {b} {c} {d} {e} {incomplete a b c d e}"
            IO.println s!"resident {a} {b} {c} {d} {e} {resident a b c d e}"
            for f in bits do
              IO.println s!"follow {a} {b} {c} {d} {e} {f} {follow a b c d e f}"
              for g in bits do
                IO.println s!"claim {a} {b} {c} {d} {e} {f} {g} {claimContext a b c d e f g}"
  for state in ["review","ready","stop","clarify","done","unknown"] do
    for choice in bits do
      for actions in bits do
        IO.println s!"navigation {state} {choice} {actions} {validNavigation state choice actions}"
