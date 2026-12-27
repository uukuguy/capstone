/- Authorization of a batch and the execution-revision boundary of a research
   graph. Identity includes owner, attempt and exact action. The host validates
   source grants, dependency versions and persisted receipts. -/
set_option autoImplicit false
namespace ResearchRecovery

def directory (count : Nat) (dense unique allowed : Bool) : Bool :=
  decide (0 < count ∧ count ≤ 4) && dense && unique && allowed

theorem batchExact (n : Nat) (d u a : Bool) :
    directory n d u a = true ↔ 0 < n ∧ n ≤ 4 ∧ d = true ∧ u = true ∧ a = true := by
  simp [directory, and_assoc]

def planning (offered : List Bool) : Bool :=
  !offered.isEmpty && offered.all id

theorem planningExact (offered : List Bool) :
    planning offered = true ↔ offered ≠ [] ∧ ∀ b ∈ offered, b = true := by
  cases offered <;> simp [planning]

def review (opened isolated active packet retry finish revise : Bool) : Bool :=
  opened && isolated && active && packet && !retry && finish && revise

theorem reviewExact (o i a p r f v : Bool) :
    review o i a p r f v = true ↔
    o = true ∧ i = true ∧ a = true ∧ p = true ∧ r = false ∧ f = true ∧ v = true := by
  simp [review, and_assoc]

def receipt (child parentIssued childIssued : Bool) : Bool :=
  if child then childIssued else parentIssued

theorem receiptScope (c p a : Bool) :
    receipt c p a = true ↔ (c = true ∧ a = true) ∨ (c = false ∧ p = true) := by
  cases c <;> simp [receipt]

def canRetry (failed exact sources stable budget : Bool) : Bool :=
  failed && exact && sources && stable && budget

theorem retryExact (f a s d b : Bool) :
    canRetry f a s d b = true ↔
    f = true ∧ a = true ∧ s = true ∧ d = true ∧ b = true := by
  simp [canRetry, and_assoc]

structure Slot where
  revision : Nat
  result : Option Nat
  deriving DecidableEq

def replace (s : Slot) (permitted : Bool) : Slot :=
  if permitted then ⟨s.revision + 1, none⟩ else s

def complete (s : Slot) (receipt : Nat) : Slot :=
  if receipt == s.revision then { s with result := some receipt } else s

theorem fresh (s : Slot) :
    (replace s true).revision = s.revision + 1 ∧ (replace s true).result = none := by
  simp [replace]

theorem stale (s : Slot) (r : Nat) (h : r ≤ s.revision) :
    complete (replace s true) r = replace s true := by
  have old : r ≠ s.revision + 1 := by omega
  simp [complete, replace, old]

def valid (s : Slot) := s.result = none ∨ s.result = some s.revision

inductive Event where
  | retry (permitted : Bool)
  | receipt (revision : Nat)

def step (s : Slot) : Event → Slot
  | .retry p => replace s p
  | .receipt r => complete s r

theorem preserves (s : Slot) (e : Event) (ok : valid s) : valid (step s e) := by
  cases e with
  | retry p => cases p <;> simp [step, replace, valid] at *
               exact ok
  | receipt r =>
    by_cases eq : r = s.revision
    · simp [step, complete, eq, valid]
    · simpa [step, complete, eq] using ok

theorem trace (s : Slot) (events : List Event) (ok : valid s) :
    valid (events.foldl step s) := by
  induction events generalizing s with
  | nil => exact ok
  | cons e rest ih => exact ih (step s e) (preserves s e ok)

def ready (succeeded current known drained : Bool) : Bool :=
  succeeded && current && known && drained

theorem successExact (s c k d : Bool) :
    ready s c k d = true ↔ s = true ∧ c = true ∧ k = true ∧ d = true := by
  simp [ready, and_assoc]

end ResearchRecovery
#print axioms ResearchRecovery.batchExact
#print axioms ResearchRecovery.planningExact
#print axioms ResearchRecovery.reviewExact
#print axioms ResearchRecovery.receiptScope
#print axioms ResearchRecovery.retryExact
#print axioms ResearchRecovery.fresh
#print axioms ResearchRecovery.stale
#print axioms ResearchRecovery.preserves
#print axioms ResearchRecovery.trace
#print axioms ResearchRecovery.successExact

open ResearchRecovery
def main : IO Unit := do
  let bits := [false,true]
  for a in bits do
    for b in bits do
      for c in bits do
        IO.println s!"planning {a} {b} {c} {planning [a,b,c]}"
        IO.println s!"receipt {a} {b} {c} {receipt a b c}"
        for n in [:6] do
          IO.println s!"directory {n} {a} {b} {c} {directory n a b c}"
        for d in bits do
          IO.println s!"ready {a} {b} {c} {d} {ready a b c d}"
          for e in bits do
            for f in bits do
              for g in bits do
                IO.println s!"review {a} {b} {c} {d} {e} {f} {g} {review a b c d e f g}"
            IO.println s!"retry {a} {b} {c} {d} {e} {canRetry a b c d e}"
