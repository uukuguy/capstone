import Std
set_option autoImplicit false

namespace Version

inductive State where
  | changed | pending | mixed | verified
  deriving Repr, DecidableEq

def decideVersion (dirty known services app : Bool) : State :=
  if dirty then .changed
  else if !known then .pending
  else if services && app then .verified
  else .mixed

-- Prove the display rule for every abbreviate function. A wrong length then
-- fails by comparing natural numbers, without normalizing String internals.
def render (dirty known services app : Bool) (abbreviate : Nat → String) : Option String :=
  if decideVersion dirty known services app = .verified then some (abbreviate 9) else none

theorem exact (d k s a : Bool) :
    decideVersion d k s a = .verified ↔ d = false ∧ k = true ∧ s = true ∧ a = true := by
  cases d <;> cases k <;> cases s <;> cases a <;> decide

theorem visible (d k s a : Bool) (abbreviate : Nat → String) (shown : String)
    (h : render d k s a abbreviate = some shown) :
    d = false ∧ k = true ∧ s = true ∧ a = true ∧ shown = abbreviate 9 := by
  simp [render, exact, and_assoc] at h
  exact ⟨h.1, h.2.1, h.2.2.1, h.2.2.2.1, h.2.2.2.2.symm⟩

theorem available (abbreviate : Nat → String) :
    render false true true true abbreviate = some (abbreviate 9) := by rfl

def label (d k s a : Bool) (revision : String) :=
  render d k s a (fun n => (revision.take n).toString)

theorem visibleRevision (d k s a : Bool) (revision shown : String)
    (h : label d k s a revision = some shown) :
    d = false ∧ k = true ∧ s = true ∧ a = true ∧ shown = (revision.take 9).toString :=
  visible d k s a (fun n => (revision.take n).toString) shown h

theorem availableRevision (revision : String) :
    label false true true true revision = some (revision.take 9).toString :=
  available (fun n => (revision.take n).toString)

end Version

#print axioms Version.exact
#print axioms Version.visible
#print axioms Version.available
#print axioms Version.visibleRevision
#print axioms Version.availableRevision

def main : IO Unit := do
  for d in [false, true] do
    for k in [false, true] do
      for s in [false, true] do
        for a in [false, true] do
          IO.println s!"{d} {k} {s} {a} {repr (Version.decideVersion d k s a)}"
