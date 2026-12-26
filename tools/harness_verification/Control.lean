/- Lean projection of the active Work scheduler and the complete-answer path.
   The host owns current bindings, receipt admission and the reviewed graph. -/
import Std

set_option autoImplicit false

namespace Control

structure Window where
  ready : Bool
  pending : Nat
  capacity : Nat
  reads : Nat
  maxReads : Nat
  models : Nat
  maxModels : Nat
  held : Bool
  issue : Bool

inductive Route where
  | wait | execute | limited | model
  deriving DecidableEq, Repr

def executable (w : Window) : Bool :=
  w.ready && decide (w.pending < w.capacity) && decide (w.reads < w.maxReads)

/-- Active state, ordinary dispatch. Parallel reads during a model call use a separate permit. -/
def route (claimed : Bool) (w : Window) : Route :=
  if claimed then .wait
  else if executable w then .execute
  else if w.held then (if w.pending > 0 then .wait else .limited)
  else if w.pending > 0 ∧ (w.issue = false ∨ w.models + 1 ≥ w.maxModels) then .wait
  else if w.models ≥ w.maxModels then .limited
  else .model

theorem readyFirst (w : Window) (ready : w.ready = true)
    (room : w.pending < w.capacity) (budget : w.reads < w.maxReads) :
    route false w = .execute := by
  simp [route, executable, ready, room, budget]

theorem modelBudget (claimed : Bool) (w : Window) (h : route claimed w = .model) :
    claimed = false ∧ executable w = false ∧ w.held = false ∧ w.models < w.maxModels ∧
    (w.pending > 0 → w.issue = true ∧ w.models + 1 < w.maxModels) := by
  unfold route at h
  repeat' split at h
  all_goals simp_all
  all_goals omega

/- Compile the unbounded scheduler to a finite table. The independent specification
   above still works on the original counters. An in-flight model can never be
   woken again. Its pre-authorized independent reads have their own route. -/
inductive Mode where
  | ordinary | occupied | parallel
  deriving DecidableEq, Repr

inductive Budget where
  | empty | last | more
  deriving DecidableEq, Repr

def budget (w : Window) : Budget :=
  if w.models ≥ w.maxModels then .empty
  else if w.models + 1 ≥ w.maxModels then .last else .more

def schedule (m : Mode) (canRun held pending : Bool) (left : Budget) (issue : Bool) : Route :=
  match m with
  | .occupied => .wait
  | .parallel => if canRun then .execute else .wait
  | .ordinary =>
    if canRun then .execute
    else if held then (if pending then .wait else .limited)
    else if pending = true ∧ (issue = false ∨ left ≠ .more) then .wait
    else if left = .empty then .limited
    else .model

theorem scheduleRefines (claimed : Bool) (w : Window) :
    schedule (if claimed then .occupied else .ordinary) (executable w) w.held
      (decide (w.pending > 0)) (budget w) w.issue = route claimed w := by
  have last : budget w ≠ .more ↔ w.models + 1 ≥ w.maxModels := by
    unfold budget
    split
    · simp; omega
    · split <;> simp_all
  have empty : budget w = .empty ↔ w.models ≥ w.maxModels := by
    unfold budget
    split <;> simp_all
    split <;> simp_all
  cases claimed <;> simp [schedule, route, last, empty]

theorem parallelReads (w : Window) :
    schedule .parallel (executable w) w.held (decide (w.pending > 0)) (budget w) w.issue =
      (if w.ready = true ∧ w.pending < w.capacity ∧ w.reads < w.maxReads then .execute else .wait) := by
  simp [schedule, executable, and_assoc]

theorem oneOwner (r h p i : Bool) (b : Budget) :
    schedule .occupied r h p b i = .wait := by rfl

-- The counter belongs to the work, not a diagnostic string or dispatch id.
-- An observation that arrived during the decision belongs to a new view.
inductive Repair where
  | clear | correct | replan | held
  deriving DecidableEq, Repr

def onReject (r : Repair) (changed : Bool) : Repair :=
  if changed then .clear else
    match r with
    | .clear => .correct
    | .correct => .replan
    | .replan | .held => .held

theorem orderedRecovery :
    onReject .clear false = .correct ∧ onReject .correct false = .replan := by decide

theorem boundedRecovery (r : Repair) :
    onReject (onReject (onReject r false) false) false = .held := by cases r <;> decide

theorem concurrentReceipt (r : Repair) :
    onReject r true = .clear := by rfl

theorem heldSchedule (canRun pending issue : Bool) (left : Budget) :
    schedule .ordinary canRun true pending left issue =
      (if canRun then .execute else if pending then .wait else .limited) := by
  cases canRun <;> rfl

-- One plan can precede an action. A new name, focus, ticket or retry
-- does not replenish that allowance. none rejects the proposal.
def planStep (used planning progress : Bool) : Option Bool :=
  if progress then some false
  else if planning && used then none
  else some (used || planning)

theorem singlePlan :
    planStep false true false = some true ∧ planStep true true false = none := by decide

theorem preservedPlan (used : Bool) : planStep used false false = some used := by
  cases used <;> decide

theorem progressResets (used planning : Bool) :
    planStep used planning true = some false := by rfl

structure Receipt where
  key : Nat
  revision : Nat
  required : Bool
  ok : Bool
  present : Bool

structure Need where
  read : Option Nat
  revision : Nat
  required : Bool
  withdrawn : Bool
  receipt : Option Receipt

/-- A retained rule keeps its own edition. A replacement has a new edition. -/
def matchesRead (n : Need) (r : Receipt) : Bool :=
  (n.read == some r.key) && (n.revision == r.revision) && (n.required == r.required) &&
    r.ok && r.present

def fulfilled (n : Need) : Bool :=
  n.receipt.any (matchesRead n)

def clear (n : Need) : Bool :=
  n.withdrawn || !n.required || fulfilled n

structure Facts where
  needs : List Need
  running : Bool
  ready : Bool
  otherOpen : Bool

def complete (f : Facts) : Bool :=
  !f.running && !f.ready && !f.otherOpen && f.needs.all clear

structure Ticket where
  request : Nat
  revision : Nat
  owner : Nat
  withdrawn : Bool
  permitted : Bool
  stableInputs : Bool

structure State where
  revision : Nat
  owner : Nat
  request : Option Nat
  facts : Facts
  done : Bool

/-- Only dispatched decisions enter this projection. -/
def accepts (s : State) (t : Ticket) : Bool :=
  !s.done && (s.request == some t.request) && (s.revision == t.revision) &&
    (s.owner == t.owner) && !t.withdrawn && t.permitted && t.stableInputs

inductive Event where
  | revise (owner : Nat) (facts : Facts)
  | handoff (owner : Nat)
  | claim (request : Nat) (window : Window)
  | update (facts : Facts)
  | deliver (ticket : Ticket)

def step (s : State) : Event → State
  | .revise owner f => ⟨s.revision + 1, owner, none, f, false⟩
  | .handoff owner => if s.done then s else {s with owner := owner}
  | .claim request w =>
    if !s.done && route s.request.isSome w == .model then
      {s with request := some request}
    else s
  | .update f => if s.done then s else {s with facts := f}
  | .deliver t =>
    if accepts s t && complete s.facts then {s with done := true, request := none}
    else s

def Safe (s : State) : Prop :=
  s.done = true → s.request = none ∧ complete s.facts = true

theorem preserves (s : State) (e : Event) (h : Safe s) : Safe (step s e) := by
  cases e <;> simp [step, Safe] at * <;> split <;> simp_all

theorem monotone (s : State) (e : Event) : s.revision ≤ (step s e).revision := by
  cases e <;> simp [step] <;> split <;> simp

def run (s : State) (events : List Event) : State := events.foldl step s

theorem trace (s : State) (events : List Event) (h : Safe s) :
    Safe (run s events) ∧ s.revision ≤ (run s events).revision := by
  induction events generalizing s with
  | nil => exact ⟨h, Nat.le_refl _⟩
  | cons e es ih =>
    have tail := ih (step s e) (preserves s e h)
    exact ⟨tail.1, Nat.le_trans (monotone s e) tail.2⟩

theorem staleIgnored (s : State) (events : List Event) (h : Safe s)
    (t : Ticket) (old : t.revision < s.revision) :
    step (run s events) (.deliver t) = run s events := by
  have diff : (run s events).revision ≠ t.revision :=
    Nat.ne_of_gt (Nat.lt_of_lt_of_le old (trace s events h).2)
  simp [step, accepts, diff]

theorem unownedIgnored (s : State) (t : Ticket)
    (wrong : t.owner ≠ s.owner ∨ s.request ≠ some t.request ∨ t.withdrawn = true ∨
      t.permitted = false ∨ t.stableInputs = false) :
    step s (.deliver t) = s := by
  rcases wrong with h | h | h | h | h <;> simp [step, accepts, h, Ne.symm]

theorem deliveredBasis (s : State) (events : List Event) (h : Safe s)
    (done : (run s events).done = true) (n : Need)
    (member : n ∈ (run s events).facts.needs)
    (required : n.required = true) (active : n.withdrawn = false) :
    ∃ r, n.receipt = some r ∧ n.read = some r.key ∧ n.revision = r.revision ∧
      r.required = true ∧ r.ok = true ∧ r.present = true := by
  have valid := ((trace s events h).1 done).2
  simp only [complete, Bool.and_eq_true, List.all_eq_true] at valid
  have good := valid.2 n member
  cases hx : n.receipt with
  | none => simp [clear, active, required, fulfilled, hx] at good
  | some r =>
    refine ⟨r, rfl, ?_⟩
    simp [clear, active, required, fulfilled, hx, matchesRead] at good
    exact ⟨good.1.1.1.1, good.1.1.1.2, good.1.1.2, good.1.2, good.2⟩

theorem terminalStable (s : State) (e : Event) (closed : s.done = true)
    (same : (step s e).revision = s.revision) : step s e = s := by
  cases e <;> simp [step, closed, accepts] at *

theorem noOpenWork (s : State) (events : List Event) (h : Safe s)
    (done : (run s events).done = true) :
    (run s events).facts.running = false ∧ (run s events).facts.ready = false ∧
    (run s events).facts.otherOpen = false := by
  have valid := ((trace s events h).1 done).2
  simp [complete] at valid
  exact ⟨valid.1.1.1, valid.1.1.2, valid.1.2⟩

end Control

#print axioms Control.readyFirst
#print axioms Control.modelBudget
#print axioms Control.preserves
#print axioms Control.monotone
#print axioms Control.trace
#print axioms Control.staleIgnored
#print axioms Control.unownedIgnored
#print axioms Control.deliveredBasis
#print axioms Control.terminalStable
#print axioms Control.noOpenWork
#print axioms Control.scheduleRefines
#print axioms Control.parallelReads
#print axioms Control.oneOwner
#print axioms Control.orderedRecovery
#print axioms Control.boundedRecovery
#print axioms Control.concurrentReceipt
#print axioms Control.heldSchedule
#print axioms Control.singlePlan
#print axioms Control.preservedPlan
#print axioms Control.progressResets

open Control

private def flag (v : Nat) := v == 1
private def key (v : Nat) : Option Nat := if v == 0 then none else some v

-- The offline conformance driver sends numbers, never user inputs or file content.
private def evaluate : List Nat → Option String
  | [0, claimed, ready, pending, capacity, reads, maxReads, models, maxModels, held, issue] =>
    let w : Window := ⟨flag ready, pending, capacity, reads, maxReads, models, maxModels,
                       flag held, flag issue⟩
    let actual := if claimed == 2 then (if executable w then Route.execute else .wait)
                  else if claimed == 3 then Route.wait else route (flag claimed) w
    some (match actual with
      | .execute => "execute"
      | .model => "model"
      | .wait => "wait"
      | .limited => "limited")
  | [1, read, ver, req, revoked, source, edition, hard, ok, present, running, ready, other] =>
    let receipt := (key source).map fun k => Receipt.mk k edition (flag hard) (flag ok) (flag present)
    let n : Need := ⟨key read, ver, flag req, flag revoked, receipt⟩
    let f : Facts := ⟨[n], flag running, flag ready, flag other⟩
    let status := if n.withdrawn then "withdrawn" else if fulfilled n then "resolved" else "open"
    some s!"{status} {complete f}"
  | [2, ver, owner, claim, done, request, edition, issuer, revoked, sent, unchanged] =>
    let s : State := ⟨ver, owner, key claim, ⟨[], false, false, false⟩, flag done⟩
    let t : Ticket := ⟨request, edition, issuer, flag revoked, flag sent, flag unchanged⟩
    some (toString (accepts s t))
  | _ => none

def main : IO Unit := do
  for mode in [Mode.ordinary, .occupied, .parallel] do
    for canRun in [false, true] do
      for held in [false, true] do
        for pending in [false, true] do
          for left in [Budget.empty, .last, .more] do
            for issue in [false, true] do
              let result := schedule mode canRun held pending left issue
              IO.println s!"{repr mode} {canRun} {held} {pending} {repr left} {issue} {repr result}"
  for r in [Repair.clear, .correct, .replan, .held] do
    for changed in [false, true] do
      IO.println s!"{repr r} {changed} {repr (onReject r changed)}"
  for used in [false, true] do
    for planning in [false, true] do
      for progress in [false, true] do
        let verdict := match planStep used planning progress with
          | none => "block"
          | some b => toString b
        IO.println s!"{used} {planning} {progress} {verdict}"
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let some answer := (line.trimAscii.toString.splitOn " ").mapM String.toNat? >>= evaluate
      | throw (IO.userError "Invalid conformance vector")
    IO.println answer
