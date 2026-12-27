/- Decoding and scope validation are host obligations. This machine only moves
   admitted text into storage. Correction never grants a business operation. -/
set_option autoImplicit false
namespace ReaderDelivery
inductive Action where
  | publish | correct | saved | limited
  deriving DecidableEq, Repr

def decideBody (admitted sealed correctable saved : Bool) : Action :=
  if admitted then .publish
  else if !sealed && correctable then .correct
  else if saved then .saved else .limited

theorem publishExact (a s c f : Bool) :
    decideBody a s c f = .publish ↔ a = true := by
  cases a <;> cases s <;> cases c <;> cases f <;> decide

theorem correctionExact (a s c f : Bool) :
    decideBody a s c f = .correct ↔ a = false ∧ s = false ∧ c = true := by
  cases a <;> cases s <;> cases c <;> cases f <;> decide

theorem savedExact (a s c f : Bool) :
    decideBody a s c f = .saved ↔ a = false ∧ (s = true ∨ c = false) ∧ f = true := by
  cases a <;> cases s <;> cases c <;> cases f <;> decide

theorem sealedStable (a f : Bool) :
    decideBody a true true f = decideBody a true false f := by
  simp [decideBody]

structure State where
  evidence : List Nat
  body : Option Nat
  canCorrect : Bool

def advance (s : State) (admitted : Bool) (text : Nat) : State :=
  match s.body with
  | some _ => s
  | none => if decideBody admitted false s.canCorrect false = .publish
            then {s with body := some text}
            else {s with canCorrect := false}

theorem noDraft (s : State) (x : Nat) : (advance s false x).body = s.body := by
  cases h : s.body <;> cases c : s.canCorrect <;> simp [advance,h,c,decideBody]

theorem sealOnce (s : State) (a : Bool) (x : Nat) (h : s.body ≠ none) :
    advance s a x = s := by
  cases k : s.body <;> simp_all [advance]

theorem noReplay (s : State) (x : Nat) (h : s.body = none) :
    (advance s false x).canCorrect = false := by
  cases c : s.canCorrect <;> simp [advance,h,c,decideBody]

theorem retains (s : State) (events : List (Bool × Nat)) :
    (events.foldl (fun z x => advance z x.1 x.2) s).evidence = s.evidence := by
  induction events generalizing s with
  | nil => rfl
  | cons e rest ih =>
    rw [List.foldl_cons, ih]
    cases h : s.body <;> simp [advance,h]
    split <;> rfl
end ReaderDelivery

#print axioms ReaderDelivery.publishExact
#print axioms ReaderDelivery.correctionExact
#print axioms ReaderDelivery.savedExact
#print axioms ReaderDelivery.sealedStable
#print axioms ReaderDelivery.noDraft
#print axioms ReaderDelivery.sealOnce
#print axioms ReaderDelivery.noReplay
#print axioms ReaderDelivery.retains

open ReaderDelivery
def main : IO Unit := do
  let bits := [false,true]
  for a in bits do
    for s in bits do
      for c in bits do
        for f in bits do
          IO.println s!"{a} {s} {c} {f} {repr (decideBody a s c f)}"
