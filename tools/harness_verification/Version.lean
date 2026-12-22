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

def label (dirty known services app : Bool) (revision : String) : Option String :=
  if decideVersion dirty known services app = .verified then some (revision.take 9).toString else none

theorem exact (d k s a : Bool) :
    decideVersion d k s a = .verified ↔ d = false ∧ k = true ∧ s = true ∧ a = true := by
  cases d <;> cases k <;> cases s <;> cases a <;> decide

theorem visible (d k s a : Bool) (revision shown : String)
    (h : label d k s a revision = some shown) :
    d = false ∧ k = true ∧ s = true ∧ a = true ∧ shown = (revision.take 9).toString := by
  simp [label, exact, and_assoc] at h
  exact ⟨h.1, h.2.1, h.2.2.1, h.2.2.2.1, h.2.2.2.2.symm⟩

theorem available (revision : String) :
    label false true true true revision = some (revision.take 9).toString := by rfl

end Version

#print axioms Version.exact
#print axioms Version.visible
#print axioms Version.available

def main : IO Unit := do
  for d in [false, true] do
    for k in [false, true] do
      for s in [false, true] do
        for a in [false, true] do
          IO.println s!"{d} {k} {s} {a} {repr (Version.decideVersion d k s a)}"
