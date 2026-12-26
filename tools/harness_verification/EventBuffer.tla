--------------------------- MODULE EventBuffer ----------------------------
EXTENDS Naturals, Sequences
CONSTANT Fault
\* One producer, one owner of the acknowledgement cursor. Each unit includes
\* frame delimiters. A page holds two frames and three units. The receiver
\* sends an acknowledgement only after persisting the corresponding prefix.
VARIABLES issued, floor, pending, closed, atClose
vars == <<issued, floor, pending, closed, atClose>>
Init == /\ issued = 0 /\ floor = 0 /\ pending = <<>>
        /\ closed = FALSE /\ atClose = 0
RECURSIVE Size(_)
Size(xs) == IF xs = <<>> THEN 0 ELSE Head(xs).cost + Size(Tail(xs))

Publish(cost) ==
  /\ issued < 4 /\ (~closed \/ Fault = "late")
  /\ (Len(pending) < 2 \/ Fault = "count")
  /\ (Size(pending) + cost <= 3
      \/ (Fault = "overflow" /\ cost <= 3)
      \/ (Fault = "oversize" /\ cost > 3 /\ pending = <<>>))
  /\ issued' = issued + 1
  /\ pending' = Append(pending, [id |-> issued', cost |-> cost])
  /\ UNCHANGED <<floor, closed, atClose>>

Acknowledge(n) ==
  /\ ~(Fault = "stuck" /\ closed)
  /\ (n \in (floor + 1)..issued
      \/ (Fault = "stale" /\ n < floor)
      \/ (Fault = "future" /\ n > issued))
  /\ floor' = n
  /\ pending' = IF n <= floor THEN pending ELSE
       SubSeq(pending, n - floor + 1, Len(pending))
  /\ UNCHANGED <<issued, closed, atClose>>

Close == /\ ~closed /\ closed' = TRUE /\ atClose' = issued
         /\ UNCHANGED <<issued, floor, pending>>
Next == \/ \E cost \in {1, 2, 4} : Publish(cost)
        \/ \E n \in 0..(issued + 1) : Acknowledge(n)
        \/ Close
        \/ (closed /\ (pending = <<>> \/ Fault = "stuck") /\ UNCHANGED vars)

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
Bounded == Len(pending) <= 2 /\ Size(pending) <= 3
ExactSuffix == /\ floor + Len(pending) = issued
               /\ \A i \in 1..Len(pending) : pending[i].id = floor + i
NoLatePublish == closed => issued = atClose
Drains == <>(closed /\ pending = <<>>)
=============================================================================
