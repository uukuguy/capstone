------------------------- MODULE Conversation ---------------------------
EXTENDS Naturals
CONSTANT Fault
\* One ordinary provider turn, one optional directory and one graph child.
\* Cancellation or loss of the Worker's authority may race the bootstrap.
VARIABLES first, phase, asked, revoked, openings, returned, published
vars == <<first, phase, asked, revoked, openings, returned, published>>
Init ==
  /\ first \in {"text", "call", "parallel", "invalid", "mixed"} /\ phase = "first"
  /\ asked = FALSE /\ revoked = FALSE /\ openings = 0 /\ returned = FALSE /\ published = FALSE

Respond ==
  /\ phase = "first"
  /\ phase' = IF first \in {"call","parallel"} \/ (Fault = "interpret_text" /\ first = "text")
              \/ (Fault = "foreign_member" /\ first = "mixed")
              THEN "tools" ELSE "closed"
  /\ UNCHANGED <<first, asked, revoked, openings, returned, published>>
Request ==
  /\ phase = "tools" /\ phase' = "waiting"
  /\ asked' = (Fault # "unsolicited")
  /\ UNCHANGED <<first, revoked, openings, returned, published>>
Revoke ==
  /\ phase = "waiting" /\ ~revoked /\ revoked' = TRUE
  /\ UNCHANGED <<first, phase, asked, openings, returned, published>>
Open ==
  /\ (phase = "waiting" \/ (Fault = "duplicate" /\ phase = "opened" /\ openings = 1))
  /\ (asked \/ Fault = "unsolicited") /\ (~revoked \/ Fault = "expired")
  /\ openings' = openings + 1 /\ phase' = "opened"
  /\ UNCHANGED <<first, asked, revoked, returned, published>>
Start ==
  /\ phase = "opened" /\ phase' = "running"
  /\ UNCHANGED <<first, asked, revoked, openings, returned, published>>
Settle ==
  /\ phase = "running" /\ phase' = "review" /\ returned' = TRUE
  /\ UNCHANGED <<first, asked, revoked, openings, published>>
Publish ==
  /\ (phase = "review" \/ (Fault = "early" /\ phase = "running"))
  /\ phase' = "closed" /\ published' = TRUE
  /\ UNCHANGED <<first, asked, revoked, openings, returned>>
\* Also models direct replies from tools/overview and terminal failure or cancellation.
Stop ==
  /\ phase # "closed" /\ phase' = "closed"
  /\ UNCHANGED <<first, asked, revoked, openings, returned, published>>
Next == Respond \/ Request \/ Revoke \/ Open \/ Start \/ Settle \/ Publish \/ Stop
        \/ (phase = "closed" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
DirectoryRequiresCall == first \in {"call","parallel"} \/ phase \in {"first","closed"}
Requested == openings > 0 => asked
OwnerLive == revoked => openings = 0
Once == openings \in 0..1
SettledBeforeDelivery == published => returned
Ends == <>(phase = "closed")
=========================================================================
