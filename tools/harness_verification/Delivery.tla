---------------------------- MODULE Delivery -------------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES input, core, requiredOpen, candidate, saved, seen, count, online, restarted, reviewed
vars == <<input, core, requiredOpen, candidate, saved, seen, count, online, restarted, reviewed>>
inputs == <<input, core, requiredOpen>>
Empty == [body |-> "none", brief |-> "none", complete |-> FALSE, owner |-> 0]
Bad == input \in {"broken", "blank", "mixed"}
NeedsCorrection == input = "correctable" /\ ~reviewed
Body == IF Bad THEN "notice" ELSE IF input = "data" THEN "data" ELSE "text"
Brief == IF ~Bad /\ (core = "clean" \/ input \in {"view", "envelope"}) THEN "clean" ELSE "none"
Expected == [body |-> Body, brief |-> Brief, complete |-> ~Bad /\ ~requiredOpen, owner |-> 1]

Init == /\ input \in {"prose", "envelope", "view", "broken", "blank", "data", "wrapped", "mixed", "correctable"}
        /\ core \in {"clean", "broken", "none"} /\ requiredOpen \in BOOLEAN
        /\ candidate = Empty /\ saved = Empty /\ seen = Empty /\ count = 0
        /\ online = TRUE /\ restarted = FALSE /\ reviewed = FALSE

\* Correcting a rejected summary reuses the existing attempt and evidence.
\* Model one available revision. The sealed failure path is "mixed".
Correct == /\ NeedsCorrection /\ saved = Empty /\ candidate = Empty
           /\ reviewed' = TRUE
           /\ UNCHANGED <<inputs, candidate, saved, seen, count, online, restarted>>

\* Only an admitted immutable body can enter storage. A missing required
\* result and an unreadable body independently prohibit a full delivery.
Prepare == /\ saved = Empty /\ candidate = Empty
           /\ (~NeedsCorrection \/ Fault = "skip_review")
           /\ candidate' = [
                body |-> IF Fault = "leak" /\ Bad THEN "protocol"
                         ELSE IF Fault = "discard" /\ input = "wrapped" THEN "notice" ELSE Body,
                brief |-> IF Fault = "summary" /\ core = "broken" THEN core ELSE Brief,
                complete |-> ~Bad /\ (~requiredOpen \/ Fault = "gap"),
                owner |-> IF Fault = "owner" THEN 2 ELSE 1]
           /\ UNCHANGED <<inputs, saved, seen, count, online, restarted>>

Seal == /\ candidate # Empty /\ saved = Empty
        /\ saved' = candidate /\ candidate' = Empty
        /\ UNCHANGED <<inputs, seen, count, online, restarted>>

Publish == /\ (saved # Empty \/ (Fault = "early" /\ candidate # Empty))
           /\ (count = 0 \/ (Fault = "duplicate" /\ count = 1))
           /\ seen' = IF saved = Empty THEN candidate
                      ELSE IF Fault = "drift" /\ restarted THEN [saved EXCEPT !.body = "changed"]
                      ELSE saved
           /\ count' = count + 1
           /\ UNCHANGED <<inputs, candidate, saved, online, restarted>>

Crash == /\ online /\ ~restarted /\ restarted' = TRUE /\ online' = FALSE
         /\ candidate' = Empty
         /\ saved' = IF Fault = "loss" THEN Empty ELSE saved
         /\ UNCHANGED <<inputs, seen, count>>
Recover == /\ ~online /\ (Fault # "stuck" \/ saved = Empty)
           /\ online' = TRUE
           /\ UNCHANGED <<inputs, candidate, saved, seen, count, restarted>>

Advance == (online /\ Correct) \/ (((online /\ (Prepare \/ Seal \/ Publish)) \/ Recover) /\ UNCHANGED reviewed)
Next == Advance \/ (Crash /\ UNCHANGED reviewed) \/ (count = 1 /\ UNCHANGED vars) \/ (~online /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Advance)
ReviewedBeforeCommit == saved = Empty \/ ~NeedsCorrection
ValidBody == saved = Empty \/ saved.body = Expected.body
ValidCore == saved = Empty \/ saved.brief = Expected.brief
NoFalseCompletion == saved = Empty \/ saved.complete = Expected.complete
OriginalOwner == saved = Empty \/ saved.owner = 1
SavedFirst == count = 0 \/ saved # Empty
AtMostOnce == count <= 1
SameVersion == count = 0 \/ seen = saved
Visible == <>(count = 1)
=============================================================================
