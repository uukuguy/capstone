------------------------------ MODULE Harness ------------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES rev, required, phase, issued, settled, succeeded, basis, wakes, outcome,
          authorized, sentWithoutGrant, crashes, offline
vars == <<rev, required, phase, issued, settled, succeeded, basis, wakes, outcome,
          authorized, sentWithoutGrant, crashes, offline>>

\* One admitted operation per revision. Its request identity is the revision.
Init == /\ rev = 1 /\ required \in BOOLEAN /\ phase = "plan"
        /\ issued = {} /\ settled = {} /\ succeeded = {} /\ basis = 0
        /\ wakes = 0 /\ outcome = "open" /\ authorized = TRUE
        /\ sentWithoutGrant = FALSE /\ crashes = 0 /\ offline = FALSE

Correct == /\ rev = 1 /\ rev' = 2 /\ phase' = "plan" /\ basis' = 0
           /\ required' \in BOOLEAN
           /\ UNCHANGED <<issued, settled, succeeded, wakes, outcome, authorized,
                          sentWithoutGrant, crashes, offline>>

\* Interpret the instruction or synthesize an answer. Never decide a known dispatch.
Wake == /\ phase \in {"plan","review"} \/ (Fault = "wake" /\ phase = "ready")
        /\ wakes' = wakes + 1
        /\ phase' = IF phase = "plan" THEN "ready" ELSE "draft"
        /\ UNCHANGED <<rev, required, issued, settled, succeeded, basis, outcome,
                       authorized, sentWithoutGrant, crashes, offline>>

Dispatch == /\ phase = "ready" /\ (authorized \/ Fault = "grant")
            /\ phase' = "waiting" /\ issued' = issued \cup {rev}
            /\ sentWithoutGrant' = ~authorized
            /\ UNCHANGED <<rev, required, settled, succeeded, basis, wakes, outcome,
                           authorized, crashes, offline>>

Receive(id, ok) ==
    /\ id \in issued \ settled
    /\ settled' = settled \cup {id}
    /\ succeeded' = IF ok THEN succeeded \cup {id} ELSE succeeded
    /\ LET current == phase = "waiting" /\ (id = rev \/ Fault = "stale")
       IN /\ phase' = IF current THEN "review" ELSE phase
          /\ basis' = IF current /\ ok THEN id ELSE basis
    /\ UNCHANGED <<rev, required, issued, wakes, outcome, authorized,
                   sentWithoutGrant, crashes, offline>>

\* No extra progress or wake on a repeated settlement.
Duplicate == /\ settled # {}
             /\ wakes' = IF Fault = "duplicate" THEN wakes + 1 ELSE wakes
             /\ UNCHANGED <<rev, required, phase, issued, settled, succeeded, basis,
                            outcome, authorized, sentWithoutGrant, crashes, offline>>

Finish == /\ phase = "draft" /\ phase' = "done"
          /\ outcome' = IF ~required \/ basis = rev \/ Fault = "timeout"
                        THEN "complete" ELSE "limited"
          /\ UNCHANGED <<rev, required, issued, settled, succeeded, basis, wakes,
                         authorized, sentWithoutGrant, crashes, offline>>

Revoke == /\ authorized /\ phase = "ready" /\ authorized' = FALSE
          /\ UNCHANGED <<rev, required, phase, issued, settled, succeeded, basis, wakes,
                         outcome, sentWithoutGrant, crashes, offline>>
Block == /\ ~authorized /\ phase = "ready" /\ phase' = "done" /\ outcome' = "limited"
         /\ UNCHANGED <<rev, required, issued, settled, succeeded, basis, wakes,
                        authorized, sentWithoutGrant, crashes, offline>>

Restart == /\ offline' = ~offline /\ (offline \/ crashes = 0)
           /\ crashes' = 1
           /\ basis' = IF offline /\ Fault = "restore" THEN 0 ELSE basis
           /\ UNCHANGED <<rev, required, phase, issued, settled, succeeded, wakes,
                          outcome, authorized, sentWithoutGrant>>

Step == /\ phase # "done"
        /\ (Restart \/ (~offline /\ (Correct \/ Revoke \/ Wake \/ Dispatch \/ Block
            \/ Finish \/ (\E id \in issued, ok \in BOOLEAN : Receive(id,ok)))))
Next == Step \/ (~offline /\ phase # "done" /\ Duplicate)
        \/ (phase = "done" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)
NoFalseSuccess == (required /\ outcome = "complete") => rev \in succeeded
CurrentReceipt == basis = IF rev \in succeeded THEN rev ELSE 0
AuthorizedSend == ~sentWithoutGrant
WakeDiscipline == [][wakes' = wakes \/ (wakes' = wakes + 1 /\
                    ((phase = "plan" /\ phase' = "ready") \/
                     (phase = "review" /\ phase' = "draft")))]_vars
Progress == <>(phase = "done")
=============================================================================
