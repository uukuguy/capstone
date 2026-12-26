------------------------------ MODULE Claim --------------------------------
EXTENDS Naturals
CONSTANT Fault
\* One accepted Attempt, two competing workers, at most one domain transfer.
\* Preparation is inside a lock/transaction. Failed preparation is invisible
\* except for a model-only bit bounding the number of failures per epoch.
VARIABLES valid, phase, epoch, owner, starts, failed, late, stale, closeFailed
vars == <<valid, phase, epoch, owner, starts, failed, late, stale, closeFailed>>
Init == /\ valid \in BOOLEAN /\ phase = "accepted" /\ epoch = 0
        /\ owner = 0 /\ starts = 0 /\ failed = FALSE /\ late = FALSE /\ stale = FALSE
        /\ closeFailed = FALSE

Fail(i) ==
  /\ phase = "accepted" /\ valid /\ ~failed /\ failed' = TRUE
  /\ owner' = IF Fault = "owner_early" THEN i ELSE 0
  /\ starts' = IF Fault = "event_early" THEN starts + 1 ELSE starts
  /\ UNCHANGED <<valid, phase, epoch, late, stale, closeFailed>>
Interrupt ==
  /\ phase = "accepted" /\ ~valid /\ phase' = "interrupted"
  /\ UNCHANGED <<valid, epoch, owner, starts, failed, late, stale, closeFailed>>
Acquire(i) ==
  /\ phase = "accepted" \/ (phase = "running" /\ Fault = "twice")
  /\ valid \/ Fault = "drift"
  /\ ~(failed /\ Fault = "stuck")
  /\ phase' = "running" /\ owner' = i /\ starts' = starts + 1
  /\ UNCHANGED <<valid, epoch, failed, late, stale, closeFailed>>
Transfer ==
  /\ phase = "running" /\ epoch = 0 /\ epoch' = 1
  /\ phase' = "accepted" /\ failed' = FALSE
  /\ owner' = IF Fault = "keep_owner" THEN owner ELSE 0
  /\ UNCHANGED <<valid, starts, late, stale, closeFailed>>
LateReply ==
  /\ phase = "running" /\ epoch = 1 /\ ~late /\ late' = TRUE
  /\ stale' = (Fault = "stale")
  /\ UNCHANGED <<valid, phase, epoch, owner, starts, failed, closeFailed>>
\* At most one failure preparing a terminal transition and its successor.
FailClose ==
  /\ phase = "running" /\ ~closeFailed /\ closeFailed' = TRUE
  /\ owner' = IF Fault = "early_release" THEN 0 ELSE owner
  /\ UNCHANGED <<valid, phase, epoch, starts, failed, late, stale>>
Finish ==
  /\ phase = "running" /\ phase' = "completed" /\ owner' = 0
  /\ UNCHANGED <<valid, epoch, starts, failed, late, stale, closeFailed>>
Terminal == phase \in {"completed", "interrupted"}
Next ==
  \/ \E i \in {1,2} : Fail(i) \/ Acquire(i)
  \/ Interrupt \/ Transfer \/ LateReply \/ FailClose \/ Finish
  \/ (Terminal \/ (phase = "accepted" /\ failed /\ Fault = "stuck")) /\ UNCHANGED vars
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

FrozenModel == ~valid => starts = 0
LeaseOwned == (owner # 0) <=> (phase = "running")
ExactStarts == starts = epoch + (IF phase \in {"running", "completed"} THEN 1 ELSE 0)
CurrentLease == ~stale
Settles == <>Terminal
=============================================================================
