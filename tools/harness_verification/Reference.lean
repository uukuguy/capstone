/- A reference names an object. It does not select an action or confer access.
   The application authenticates facts. The resolver cannot read a preview,
   grant a model request, or use a saved value as a new measurement. -/
import Std

set_option autoImplicit false
namespace Reference

inductive Request where
  | recall | calculate | refresh
  deriving DecidableEq, Repr

inductive Route where
  | blocked | saved | evaluate
  deriving DecidableEq, Repr

def resolve (intent : Request) (allowed current unique exactResult : Bool) : Route :=
  if !(allowed && current && unique) then .blocked
  else match intent with
    | .recall => if exactResult then .saved else .blocked
    | .calculate => if exactResult then .saved else .evaluate
    | .refresh => .evaluate

theorem savedIff (i : Request) (a c u e : Bool) :
    resolve i a c u e = .saved ↔
      a = true ∧ c = true ∧ u = true ∧ e = true ∧ i ≠ .refresh := by
  cases i <;> cases a <;> cases c <;> cases u <;> cases e <;> decide

theorem evaluateIff (i : Request) (a c u e : Bool) :
    resolve i a c u e = .evaluate ↔
      a = true ∧ c = true ∧ u = true ∧
        (i = .refresh ∨ (i = .calculate ∧ e = false)) := by
  cases i <;> cases a <;> cases c <;> cases u <;> cases e <;> decide

theorem recallNeverRecomputes (a c u e : Bool) :
    resolve .recall a c u e ≠ .evaluate := by simp [evaluateIff]

theorem mustReuse (i : Request) (ordinary : i ≠ .refresh) :
    resolve i true true true true = .saved := by simp [savedIff, ordinary]

theorem staleBlocked (i : Request) (a u e : Bool) :
    resolve i a false u e = .blocked := by simp [resolve]

theorem revokedBlocked (i : Request) (c u e : Bool) :
    resolve i false c u e = .blocked := by simp [resolve]

theorem ambiguousBlocked (i : Request) (a c e : Bool) :
    resolve i a c false e = .blocked := by simp [resolve]

-- A resolution ends at a verified receipt or a local block. No attempt
-- to rediscover the source is part of either successful trace.
inductive Effect where
  | lookup | bind | run | preview | model
  deriving DecidableEq, Repr

def effects : Route → List Effect
  | .blocked => []
  | .saved => [.lookup]
  | .evaluate => [.bind, .run]

theorem noRediscovery (r : Route) :
    Effect.preview ∉ effects r ∧ Effect.model ∉ effects r := by
  cases r <;> decide

theorem lookupOnly (i : Request) (ordinary : i ≠ .refresh) :
    effects (resolve i true true true true) = [.lookup] := by
  rw [mustReuse i ordinary]; rfl

theorem refreshReadsSource (e : Bool) :
    effects (resolve .refresh true true true e) = [.bind, .run] := by rfl

-- A verified repetition also supplies the earlier result if both digests
-- agree. A disagreement must leave the earlier measurement available.
def canSelect (seen repeated equal fresh : Bool) : Bool :=
  if fresh then !repeated else !(seen || (repeated && equal))

theorem comparisonSettled (seen fresh : Bool) :
    canSelect seen true true fresh = false := by cases fresh <;> simp [canSelect]

theorem canCompareDifferent :
    canSelect false true false false = true := by rfl

theorem oneRefresh (seen equal : Bool) :
    canSelect seen true equal true = false := by rfl

theorem lookupPreservesRefresh (equal : Bool) :
    canSelect true false equal true = true := by rfl

theorem oneLookup (repeated equal : Bool) :
    canSelect true repeated equal false = false := by rfl

-- A changed input may keep an operator's scope but never its result.
-- An offer is inert until a new action selects that input and method.
inductive Replacement where
  | blocked | offer | evaluate
  deriving DecidableEq, Repr

def replaceSource (authorized settled compatible single selected : Bool) : Replacement :=
  if !(authorized && settled && compatible && single) then .blocked
  else if selected then .evaluate else .offer

theorem replacementSelected (a s c u x : Bool) :
    replaceSource a s c u x = .evaluate ↔
      a = true ∧ s = true ∧ c = true ∧ u = true ∧ x = true := by
  cases a <;> cases s <;> cases c <;> cases u <;> cases x <;> decide

theorem replacementOffered (a s c u x : Bool) :
    replaceSource a s c u x = .offer ↔
      a = true ∧ s = true ∧ c = true ∧ u = true ∧ x = false := by
  cases a <;> cases s <;> cases c <;> cases u <;> cases x <;> decide

theorem changedInputRequiresRun (a c u : Bool) :
    Effect.lookup ∉ effects (resolve .calculate a c u false) := by
  cases a <;> cases c <;> cases u <;> decide

-- Opening an input gives access to its bytes. It does not resolve an
-- outstanding choice between previous bounds and the current instruction.
inductive ScopeUse where
  | blocked | ordinary | carried | independent
  deriving DecidableEq, Repr

def selectScope (offered selected independent opened : Bool) : ScopeUse :=
  if !offered then (if selected || independent then .blocked else .ordinary)
  else if selected && !independent then .carried
  else if independent && opened && !selected then .independent
  else .blocked

theorem needsChoice (o : Bool) : selectScope true false false o = .blocked := by
  cases o <;> rfl

theorem carryIff (a s i o : Bool) :
    selectScope a s i o = .carried ↔ a = true ∧ s = true ∧ i = false := by
  cases a <;> cases s <;> cases i <;> cases o <;> decide

theorem independentIff (a s i o : Bool) :
    selectScope a s i o = .independent ↔ a = true ∧ s = false ∧ i = true ∧ o = true := by
  cases a <;> cases s <;> cases i <;> cases o <;> decide

theorem ordinaryIff (a s i o : Bool) :
    selectScope a s i o = .ordinary ↔ a = false ∧ s = false ∧ i = false := by
  cases a <;> cases s <;> cases i <;> cases o <;> decide

-- The same decision is used when offering a selection and when admitting
-- it for execution. Only an explicit, final error can consume a retry.
def mayAttempt (n : Nat) (failed retry : Bool) : Bool :=
  decide (n = 0) || (decide (n = 1) && failed && retry)

theorem attemptIff (n : Nat) (failed retry : Bool) :
    mayAttempt n failed retry = true ↔
      n = 0 ∨ (n = 1 ∧ failed = true ∧ retry = true) := by
  simp [mayAttempt, and_assoc]

theorem noReplay (n : Nat) (retry : Bool) : mayAttempt (n+1) false retry = false := by
  simp [mayAttempt]

theorem cappedAttempts (n : Nat) (f r : Bool) :
    mayAttempt (min n 2) f r = mayAttempt n f r := by
  by_cases h : n ≤ 2
  · rw [show min n 2 = n by omega]
  · rw [show min n 2 = 2 by omega]
    simp [mayAttempt, show n ≠ 0 by omega, show n ≠ 1 by omega]

-- Between selections, only passive, unchanged and settled revisions
-- can carry a reference. Their count is bounded even for a long session.
def retain (depth : Nat) (settled unchanged passive : Bool) : Bool :=
  settled && unchanged && passive && decide (depth < 8)

theorem retainIff (d : Nat) (s u p : Bool) :
    retain d s u p = true ↔ s = true ∧ u = true ∧ p = true ∧ d < 8 := by
  simp [retain, and_assoc]

def through (depth : Nat) : List (Bool × Bool × Bool) → Bool
  | [] => true
  | (s, u, p) :: rest => retain depth s u p && through (depth + 1) rest

theorem boundedChain (rows : List (Bool × Bool × Bool)) (d : Nat)
    (start : d ≤ 8) (accepted : through d rows = true) :
    d + rows.length ≤ 8 ∧ ∀ row ∈ rows, row = (true, true, true) := by
  induction rows generalizing d with
  | nil => simp [start]
  | cons row rest ih =>
    obtain ⟨s,u,p⟩ := row
    simp only [through, Bool.and_eq_true, retainIff] at accepted
    obtain ⟨⟨rfl,rfl,rfl,bound⟩, next⟩ := accepted
    obtain ⟨length, unchanged⟩ := ih (d + 1) (by omega) next
    exact ⟨by simp; omega, by simpa using unchanged⟩

-- An unresolved choice may be offered after a verified, passive transition.
-- The old selection never counts as an action in the receiving instruction.
def resumeSource (d : Nat) (a s u p c one x : Bool) : Replacement :=
  replaceSource a (retain d s u p) c one x

theorem resumeSelected (d : Nat) (a s u p c one x : Bool) :
    resumeSource d a s u p c one x = .evaluate ↔
      a = true ∧ (s = true ∧ u = true ∧ p = true ∧ d < 8) ∧
        c = true ∧ one = true ∧ x = true := by
  simp only [resumeSource, replacementSelected, retainIff]

theorem resumeOffered (d : Nat) (a s u p c one x : Bool) :
    resumeSource d a s u p c one x = .offer ↔
      a = true ∧ (s = true ∧ u = true ∧ p = true ∧ d < 8) ∧
        c = true ∧ one = true ∧ x = false := by
  simp only [resumeSource, replacementOffered, retainIff]

theorem resumeNeedsSelection (d : Nat) (a s u p c one : Bool) :
    resumeSource d a s u p c one false ≠ .evaluate := by
  simp [resumeSelected]

theorem resumeBounded (d : Nat) (a s u p c one x : Bool) (limit : 8 ≤ d) :
    resumeSource d a s u p c one x = .blocked := by
  simp [resumeSource, replaceSource, retain, Nat.not_lt.mpr limit]

-- A different live instruction may see an independently checked product
-- that predates the exit fence. This rule cannot dispatch work or resume a ticket.
def offerAfterExit (same allowed system fenced idle observed : Bool) : Bool :=
  same && allowed && system && fenced && idle && observed

theorem exitOfferIff (s a f e i o : Bool) :
    offerAfterExit s a f e i o = true ↔
      s = true ∧ a = true ∧ f = true ∧ e = true ∧ i = true ∧ o = true := by
  simp [offerAfterExit, and_assoc]

theorem noCancelledOffer (s a e i o : Bool) : offerAfterExit s a false e i o = false := by
  simp [offerAfterExit]

end Reference

#print axioms Reference.savedIff
#print axioms Reference.evaluateIff
#print axioms Reference.recallNeverRecomputes
#print axioms Reference.mustReuse
#print axioms Reference.staleBlocked
#print axioms Reference.revokedBlocked
#print axioms Reference.ambiguousBlocked
#print axioms Reference.noRediscovery
#print axioms Reference.lookupOnly
#print axioms Reference.refreshReadsSource
#print axioms Reference.comparisonSettled
#print axioms Reference.canCompareDifferent
#print axioms Reference.oneRefresh
#print axioms Reference.lookupPreservesRefresh
#print axioms Reference.oneLookup
#print axioms Reference.replacementSelected
#print axioms Reference.replacementOffered
#print axioms Reference.changedInputRequiresRun
#print axioms Reference.needsChoice
#print axioms Reference.carryIff
#print axioms Reference.independentIff
#print axioms Reference.ordinaryIff
#print axioms Reference.attemptIff
#print axioms Reference.noReplay
#print axioms Reference.cappedAttempts
#print axioms Reference.retainIff
#print axioms Reference.boundedChain
#print axioms Reference.resumeSelected
#print axioms Reference.resumeOffered
#print axioms Reference.resumeNeedsSelection
#print axioms Reference.resumeBounded
#print axioms Reference.exitOfferIff
#print axioms Reference.noCancelledOffer

open Reference

def main : IO Unit := do
  for i in [Request.recall, .calculate, .refresh] do
    for a in [false, true] do
      for c in [false, true] do
        for u in [false, true] do
          for e in [false, true] do
            IO.println s!"{repr i} {a} {c} {u} {e} {repr (resolve i a c u e)}"
  for r in [Route.blocked, .saved, .evaluate] do
    IO.println s!"{repr r} {repr (effects r)}"
  for d in [:9] do
    for s in [false, true] do
      for u in [false, true] do
        for p in [false, true] do
          IO.println s!"{d} {s} {u} {p} {retain d s u p}"
  for s in [false, true] do
    for r in [false, true] do
      for e in [false, true] do
        for f in [false, true] do
          IO.println s!"{s} {r} {e} {f} {canSelect s r e f}"
  for a in [false, true] do
    for s in [false, true] do
      for c in [false, true] do
        for u in [false, true] do
          for x in [false, true] do
            IO.println s!"{a} {s} {c} {u} {x} {repr (replaceSource a s c u x)}"
  for a in [false, true] do
    for s in [false, true] do
      for i in [false, true] do
        for o in [false, true] do
          IO.println s!"{a} {s} {i} {o} {repr (selectScope a s i o)}"
  for n in [:3] do
    for f in [false, true] do
      for r in [false, true] do
        IO.println s!"{n} {f} {r} {mayAttempt n f r}"
  for d in [:9] do
    for a in [false, true] do
      for s in [false, true] do
        for u in [false, true] do
          for p in [false, true] do
            for c in [false, true] do
              for b in [false, true] do
                for x in [false, true] do
                  IO.println s!"{d} {a} {s} {u} {p} {c} {b} {x} {repr (resumeSource d a s u p c b x)}"
  for s in [false, true] do
    for a in [false, true] do
      for f in [false, true] do
        for e in [false, true] do
          for i in [false, true] do
            for o in [false, true] do
              IO.println s!"{s} {a} {f} {e} {i} {o} {offerAfterExit s a f e i o}"
