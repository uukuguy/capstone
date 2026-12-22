/- I5. A successful execution is distinct from acceptance of the selected scope.
   The host authenticates sources and maps Unicode ranges and receipts to facts. -/
import Std

set_option autoImplicit false

namespace Acceptance

inductive Execution where
  | complete | limited | needs_input
  deriving DecidableEq, Repr

inductive Verdict where
  | complete | reported | limited | needs_input
  deriving DecidableEq, Repr

def decideScope (phase : Execution) (registered covered resolved cited : Bool) : Verdict :=
  match phase with
  | .limited => .limited
  | .needs_input => .needs_input
  | .complete =>
      if registered && covered && resolved && cited then .complete else .reported

-- A parameter edit continues a single selected, current operation. It
-- cannot replace an explicit plan or choose between competing products.
def canAmend (planned current settled unique edit : Bool) : Bool :=
  !planned && current && settled && unique && edit

theorem amendIff (p c s u e : Bool) :
    canAmend p c s u e = true ↔
      p = false ∧ c = true ∧ s = true ∧ u = true ∧ e = true := by
  simp [canAmend, and_assoc]

theorem preservePlan (c s u e : Bool) :
    canAmend true c s u e = false := by rfl

theorem noImplicitChoice (p c s e : Bool) :
    canAmend p c s false e = false := by simp [canAmend]

-- A direct application reply may avoid model interpretation only under
-- a closed contract and the usual full-scope acceptance conditions.
def direct (closed : Bool) (v : Verdict) : Bool :=
  closed && decide (v = .complete)

-- An application may publish an explicitly selected result without
-- inferring that a natural-language instruction was fully covered.
def canReport (requested authorized isolated current verified : Bool) : Bool :=
  requested && authorized && isolated && current && verified

theorem reportIff (r a i c v : Bool) :
    canReport r a i c v = true ↔
      r = true ∧ a = true ∧ i = true ∧ c = true ∧ v = true := by
  simp [canReport, and_assoc]

theorem noImplicitReport (a i c v : Bool) :
    canReport false a i c v = false := by rfl

theorem noUnverifiedReport (r a i c : Bool) :
    canReport r a i c false = false := by simp [canReport]

theorem reportedOnly (c s b : Bool) :
    decideScope .complete false c s b = .reported ∧
    direct true (decideScope .complete false c s b) = false := by
  constructor <;> rfl

theorem completeIff (p : Execution) (r c s b : Bool) :
    decideScope p r c s b = .complete ↔
      p = .complete ∧ r = true ∧ c = true ∧ s = true ∧ b = true := by
  cases p <;> cases r <;> cases c <;> cases s <;> cases b <;> decide

theorem directIff (closed : Bool) (p : Execution) (r c s b : Bool) :
    direct closed (decideScope p r c s b) = true ↔
      closed = true ∧ p = .complete ∧ r = true ∧ c = true ∧ s = true ∧ b = true := by
  simp [direct, completeIff]

-- Only the application can close a selected read. An unmet obligation
-- consumes neither a model permit nor a new tool call after settlement.
inductive Output where
  | schedule | publish | limited
  deriving DecidableEq, Repr

def finishRead (requested bound isolated current settled closed : Bool) (verdict : Verdict) : Output :=
  if canReport requested bound isolated current settled then
    if direct closed verdict then .publish else .limited
  else .schedule

theorem outputIff (r b i c s z : Bool) (v : Verdict) :
    finishRead r b i c s z v = .publish ↔
      (r = true ∧ b = true ∧ i = true ∧ c = true ∧ s = true) ∧ z = true ∧ v = .complete := by
  simp [finishRead, reportIff, direct]
  split <;> simp_all

theorem outputLimited (r b i c s z : Bool) (v : Verdict) :
    finishRead r b i c s z v = .limited ↔
      (r = true ∧ b = true ∧ i = true ∧ c = true ∧ s = true) ∧ ¬ (z = true ∧ v = .complete) := by
  simp [finishRead, reportIff, direct]
  split <;> simp_all

theorem waitForReceipt (r b i c z : Bool) (v : Verdict) :
    finishRead r b i c false z v = .schedule := by
  simp [finishRead, canReport]

theorem reviewStillOpen (b i c s z : Bool) (v : Verdict) :
    finishRead false b i c s z v = .schedule := by rfl

theorem selectedReadComplete (p : Execution) (r c s b : Bool) :
    finishRead true true true true true true (decideScope p r c s b) = .publish ↔
      p = .complete ∧ r = true ∧ c = true ∧ s = true ∧ b = true := by
  simp [outputIff, completeIff]

theorem noVacuousSuccess (p : Execution) (c s b : Bool) :
    decideScope p false c s b ≠ .complete := by
  cases p <;> simp [decideScope]

theorem incompleteCoverage (p : Execution) (r s b : Bool) :
    decideScope p r false s b ≠ .complete := by
  cases p <;> simp [decideScope]

theorem unresolvedRequirement (p : Execution) (r c b : Bool) :
    decideScope p r c false b ≠ .complete := by
  cases p <;> simp [decideScope]

theorem missingBasis (p : Execution) (r c s : Bool) :
    decideScope p r c s false ≠ .complete := by
  cases p <;> simp [decideScope]

theorem preserveQuestion (r c s b : Bool) :
    decideScope .needs_input r c s b = .needs_input := by rfl

theorem preserveLimit (r c s b : Bool) :
    decideScope .limited r c s b = .limited := by rfl

-- Links are explicit and scoped to the current version of each question.
-- The producer checks receipt identity. No count can stand in for a link.
inductive Review where
  | unanswered | review | limited | answered
  deriving DecidableEq, Repr

def question (linked pending supported verified : Bool) : Review :=
  if !linked then .unanswered
  else if pending then .review
  else if supported && verified then .answered else .limited

theorem answeredIff (l p s v : Bool) :
    question l p s v = .answered ↔ l = true ∧ p = false ∧ s = true ∧ v = true := by
  cases l <;> cases p <;> cases s <;> cases v <;> decide

theorem unlinkedRemainsOpen (p s v : Bool) : question false p s v = .unanswered := by
  simp [question]

theorem pendingNeedsReview (s v : Bool) : question true true s v = .review := by
  simp [question]

def allowsGap (complete listed : Bool) : Bool := !complete && listed

def preservesGaps (complete : Bool) (unresolved : List Nat) (listed : Nat → Bool) : Bool :=
  unresolved.all fun key => allowsGap complete (listed key)

theorem everyGapNamed {key : Nat} {complete : Bool} {unresolved : List Nat} {listed : Nat → Bool}
    (member : key ∈ unresolved) (ok : preservesGaps complete unresolved listed = true) :
    complete = false ∧ listed key = true := by
  simp only [preservesGaps, List.all_eq_true] at ok
  simpa [allowsGap] using ok key member

theorem noGapsAllowedOnSuccess (keys : List Nat) (listed : Nat → Bool) :
    preservesGaps true keys listed = true ↔ keys = [] := by
  cases keys <;> simp [preservesGaps, allowsGap]

abbrev Span := Nat × Nat

-- Use half-open ranges. No sorting assumption is necessary for soundness.
def reach (cursor : Nat) : List Span → Nat
  | [] => cursor
  | (lo, hi) :: rest =>
      if lo ≤ cursor then reach (max cursor hi) rest else cursor

theorem reachCovered (pairs : List Span) (cursor k : Nat)
    (after : cursor ≤ k) (within : k < reach cursor pairs) :
    ∃ p ∈ pairs, p.1 ≤ k ∧ k < p.2 := by
  induction pairs generalizing cursor with
  | nil => simp [reach] at within; omega
  | cons pair rest ih =>
    obtain ⟨lo, hi⟩ := pair
    simp only [reach] at within
    split at within
    · by_cases beforeEnd : k < hi
      · exact ⟨(lo, hi), by simp, by simp; omega⟩
      · obtain ⟨q, mem, h⟩ := ih (max cursor hi) (by omega) within
        exact ⟨q, List.mem_cons_of_mem _ mem, h⟩
    · omega

theorem allPositions (pairs : List Span) (len : Nat)
    (covered : len ≤ reach 0 pairs) (k : Nat) (inside : k < len) :
    ∃ p ∈ pairs, p.1 ≤ k ∧ k < p.2 :=
  reachCovered pairs 0 k (Nat.zero_le _) (by omega)

end Acceptance

#print axioms Acceptance.completeIff
#print axioms Acceptance.amendIff
#print axioms Acceptance.preservePlan
#print axioms Acceptance.noImplicitChoice
#print axioms Acceptance.directIff
#print axioms Acceptance.reportIff
#print axioms Acceptance.noImplicitReport
#print axioms Acceptance.noUnverifiedReport
#print axioms Acceptance.reportedOnly
#print axioms Acceptance.noVacuousSuccess
#print axioms Acceptance.incompleteCoverage
#print axioms Acceptance.unresolvedRequirement
#print axioms Acceptance.missingBasis
#print axioms Acceptance.preserveQuestion
#print axioms Acceptance.preserveLimit
#print axioms Acceptance.reachCovered
#print axioms Acceptance.allPositions
#print axioms Acceptance.outputIff
#print axioms Acceptance.outputLimited
#print axioms Acceptance.waitForReceipt
#print axioms Acceptance.reviewStillOpen
#print axioms Acceptance.selectedReadComplete
#print axioms Acceptance.answeredIff
#print axioms Acceptance.unlinkedRemainsOpen
#print axioms Acceptance.pendingNeedsReview
#print axioms Acceptance.everyGapNamed
#print axioms Acceptance.noGapsAllowedOnSuccess

open Acceptance

def main : IO Unit := do
  for p in [Execution.complete, .limited, .needs_input] do
    for r in [false, true] do
      for c in [false, true] do
        for s in [false, true] do
          for b in [false, true] do
            IO.println s!"{repr p} {r} {c} {s} {b} {repr (decideScope p r c s b)}"
  for p in [false, true] do
    for c in [false, true] do
      for s in [false, true] do
        for u in [false, true] do
          for e in [false, true] do
            IO.println s!"{p} {c} {s} {u} {e} {canAmend p c s u e}"
  for closed in [false, true] do
    for v in [Verdict.complete, .reported, .limited, .needs_input] do
      IO.println s!"{closed} {repr v} {direct closed v}"
  for r in [false, true] do
    for a in [false, true] do
      for i in [false, true] do
        for c in [false, true] do
          for v in [false, true] do
            IO.println s!"{r} {a} {i} {c} {v} {canReport r a i c v}"
  for r in [false, true] do
    for b in [false, true] do
      for i in [false, true] do
        for c in [false, true] do
          for s in [false, true] do
            for z in [false, true] do
              for v in [Verdict.complete, .reported, .limited, .needs_input] do
                IO.println s!"{r} {b} {i} {c} {s} {z} {repr v} {repr (finishRead r b i c s z v)}"
  for l in [false, true] do
    for p in [false, true] do
      for s in [false, true] do
        for v in [false, true] do
          IO.println s!"{l} {p} {s} {v} {repr (question l p s v)}"
  for c in [false, true] do
    for b in [false, true] do
      IO.println s!"{c} {b} {allowsGap c b}"
  for a in [:5] do
    for b in [:5] do
      for c in [:5] do
        for d in [:5] do
          IO.println s!"{a} {b} {c} {d} {reach 0 [(a,b),(c,d)]}"
