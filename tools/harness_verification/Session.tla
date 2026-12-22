----------------------------- MODULE Session -------------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES owner, submissions, row, committed, applied, saved, edition, replies,
          online, restarted, other, staleDispatch, source, granted, reused
vars == <<owner, submissions, row, committed, applied, saved, edition, replies,
          online, restarted, other, staleDispatch, source, granted, reused>>

\* One Thread, the original Attempt and one racing submission. The first
\* writer can complete before send, during transport, or after a Work commit.
Init == /\ owner = 1 /\ submissions = 0 /\ row = "absent"
        /\ committed = FALSE /\ applied = FALSE /\ saved = 0 /\ edition = 0 /\ replies = 0
        /\ online = TRUE /\ restarted = FALSE /\ other = 0 /\ staleDispatch = FALSE
        /\ source = 1 /\ granted = TRUE /\ reused = FALSE

Submit == /\ submissions = 0 /\ submissions' = 1
          /\ row' = IF owner = 1 THEN "pending" ELSE "primary"
          /\ owner' = IF owner = 1 THEN 1 ELSE 2
          /\ UNCHANGED <<committed, applied, saved, edition, replies, online, restarted,
                         other, staleDispatch, source, granted, reused>>

Retry == /\ submissions = 1 /\ submissions' = IF Fault = "retry" THEN 2 ELSE submissions
         /\ UNCHANGED <<owner, row, committed, applied, saved, edition, replies, online,
                        restarted, other, staleDispatch, source, granted, reused>>

Reserve == /\ owner = 1 /\ row = "pending" /\ row' = "sending"
           /\ UNCHANGED <<owner, submissions, committed, applied, saved, edition, replies, online,
                          restarted, other, staleDispatch, source, granted, reused>>

Withdraw == /\ row = "pending" /\ row' = "withdrawn"
            /\ UNCHANGED <<owner, submissions, committed, applied, saved, edition, replies, online,
                           restarted, other, staleDispatch, source, granted, reused>>

Commit == /\ owner = 1 /\ row = "sending" /\ ~committed /\ committed' = TRUE
          /\ UNCHANGED <<owner, submissions, row, applied, saved, edition, replies, online,
                         restarted, other, staleDispatch, source, granted, reused>>

Ack == /\ owner = 1 /\ row = "sending" /\ (committed \/ Fault = "ack")
       /\ applied' = TRUE /\ row' = "admitted"
       /\ UNCHANGED <<owner, submissions, committed, saved, edition, replies, online,
                      restarted, other, staleDispatch, source, granted, reused>>

\* The application sees a verified, complete journal on publication. Without
\* a corresponding commit, an in-flight instruction remains explicitly unknown.
Seal == /\ owner = 1 /\ saved' = 1
        /\ replies' = IF Fault = "reply" THEN 0 ELSE 1
        /\ edition' = IF committed /\ Fault # "old" THEN 2 ELSE 1
        /\ applied' = committed
        /\ row' = CASE committed -> "admitted"
                    [] row = "pending" -> IF Fault = "drop" THEN "absent" ELSE "primary"
                    [] row = "sending" -> "unknown"
                    [] OTHER -> row
        /\ owner' = IF row' = "primary" THEN 2 ELSE 0
        /\ reused' = (row' = "primary" /\ ((granted /\ source = 1) \/ Fault = "reuse"))
        /\ UNCHANGED <<submissions, committed, online, restarted, other, staleDispatch, source, granted>>

Finish == /\ owner = 2 /\ Fault # "strand"
          /\ owner' = 0 /\ row' = "answered" /\ saved' = 2 /\ replies' = 2
          /\ UNCHANGED <<submissions, committed, applied, edition, online, restarted, other,
                         staleDispatch, source, granted, reused>>

\* Losing the process is distinct from losing accepted input or durable proof.
Crash == /\ ~restarted /\ online' = FALSE /\ restarted' = TRUE
         /\ UNCHANGED <<owner, submissions, row, committed, applied, saved, edition, replies,
                        other, staleDispatch, source, granted, reused>>
Recover == /\ ~online /\ online' = TRUE
           /\ UNCHANGED <<owner, submissions, row, committed, applied, saved, edition, replies,
                          restarted, other, staleDispatch, source, granted, reused>>

Observe == /\ other' = IF Fault = "scope" THEN 1 ELSE other
           /\ UNCHANGED <<owner, submissions, row, committed, applied, saved, edition, replies,
                          online, restarted, staleDispatch, source, granted, reused>>
Late == /\ owner = 2 /\ staleDispatch' = (Fault = "lease")
        /\ UNCHANGED <<owner, submissions, row, committed, applied, saved, edition, replies,
                       online, restarted, other, source, granted, reused>>
Change == /\ (granted \/ source = 1)
          /\ ((source' = 2 /\ UNCHANGED granted) \/ (granted' = FALSE /\ UNCHANGED source))
          /\ reused' = FALSE
          /\ UNCHANGED <<owner, submissions, row, committed, applied, saved, edition, replies,
                         online, restarted, other, staleDispatch>>

Advance == Recover \/ (online /\ (Seal \/ Finish))
Next == Advance \/ (online /\ (Submit \/ Retry \/ Reserve \/ Withdraw \/ Commit \/ Ack
                               \/ Crash \/ Observe \/ Late \/ Change))
Spec == Init /\ [][Next]_vars /\ WF_vars(Advance)
Unique == submissions <= 1
Tracked == submissions = 0 \/ row # "absent"
Proven == /\ (applied => committed) /\ (saved > 0 => (applied = committed))
          /\ (row \in {"primary", "answered", "unknown", "withdrawn"} => ~applied)
Scoped == other = 0
Exclusive == ~staleDispatch /\ (owner = 2 => saved = 1 /\ row = "primary")
CurrentVersion == saved = 0 \/ edition = (IF committed THEN 2 ELSE 1)
AdmittedSource == reused => (source = 1 /\ granted)
Readable == saved = replies /\ (owner = 0 => replies > 0)
Exit == /\ <>(saved > 0)
        /\ (submissions = 1 ~> (owner = 0 /\ row \in {"admitted","unknown","withdrawn","answered"}))
=============================================================================
