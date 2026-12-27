-------------------------- MODULE ResearchRetry --------------------------
EXTENDS Naturals
CONSTANT Fault
\* One logical producer A, parallel B, one explicit retry. A dispatch can
\* finish without a confirmed outcome. A committed retry may lose its ack.
VARIABLES revision, phase, original, starts, evidence, sibling, reviewed, delivered
vars == <<revision, phase, original, starts, evidence, sibling, reviewed, delivered>>
Init == /\ revision = 1 /\ phase = "running" /\ original = "pending"
        /\ starts = 1 /\ evidence = 0 /\ sibling = FALSE /\ reviewed = FALSE /\ delivered = FALSE

Settle(status) ==
  /\ phase = "running" /\ ~delivered
  /\ phase' = status /\ original' = IF revision = 1 THEN status ELSE original
  /\ evidence' = IF status = "ok" THEN revision ELSE 0
  /\ UNCHANGED <<revision, starts, sibling, reviewed, delivered>>

Sibling ==
  /\ ~sibling /\ ~delivered /\ sibling' = TRUE
  /\ UNCHANGED <<revision, phase, original, starts, evidence, reviewed, delivered>>

SelectRetry ==
  /\ revision = 1 /\ ~delivered
  /\ (phase = "failed" \/ (Fault = "unconfirmed" /\ phase = "unknown"))
  /\ revision' = 2 /\ phase' = "committed" /\ evidence' = 0
  /\ sibling' = IF Fault = "lose_sibling" THEN FALSE ELSE sibling
  /\ UNCHANGED <<original, starts, reviewed, delivered>>
Recover ==
  /\ phase = "committed" /\ ~delivered
  /\ phase' = "running" /\ starts' = starts + 1
  /\ UNCHANGED <<revision, original, evidence, sibling, reviewed, delivered>>
Replay ==
  /\ phase = "running" /\ revision = 2 /\ ~delivered /\ Fault = "replay"
  /\ starts' = starts + 1
  /\ UNCHANGED <<revision, phase, original, evidence, sibling, reviewed, delivered>>
Late ==
  /\ phase = "running" /\ revision = 2 /\ ~delivered /\ Fault = "late"
  /\ phase' = "ok" /\ evidence' = 1
  /\ UNCHANGED <<revision, original, starts, sibling, reviewed, delivered>>

Ready == phase = "ok" /\ sibling /\ evidence = revision
Publish ==
  /\ ~delivered /\ (Ready \/ (Fault = "skip_failed" /\ phase = "failed" /\ sibling))
  /\ delivered' = TRUE /\ reviewed' = TRUE
  /\ UNCHANGED <<revision, phase, original, starts, evidence, sibling>>
Premature ==
  /\ ~delivered /\ ~reviewed /\ Fault = "premature" /\ phase = "failed"
  /\ reviewed' = TRUE
  /\ UNCHANGED <<revision, phase, original, starts, evidence, sibling, delivered>>

Next == (\E status \in {"ok", "failed", "cancelled", "unknown"}: Settle(status))
        \/ Sibling \/ SelectRetry \/ (Fault # "stuck" /\ Recover)
        \/ Replay \/ Late \/ Publish \/ Premature \/ UNCHANGED vars
Spec == Init /\ [][Next]_vars /\ WF_vars(Fault # "stuck" /\ Recover) /\ WF_vars(Publish)
OnlyFailed == revision = 2 => original = "failed"
SingleStart == starts <= revision
CurrentOnly == evidence = 0 \/ evidence = revision
NoFalseSuccess == delivered => Ready
AtomicReview == reviewed = delivered
RetainSibling == [][sibling => sibling']_vars
Drains == (phase = "committed" ~> starts = 2) /\ (Ready ~> delivered)
==========================================================================
