------------------------------ MODULE Turn ---------------------------------
EXTENDS Naturals
CONSTANT Fault
\* A silent instruction, at most two protected reads and one racing client.
\* A cooldown lasts through this interval. No assumptions about a real clock.
VARIABLES mode, phase, peer, cooled, loaded, sends, receipt, follow, grant
vars == <<mode, phase, peer, cooled, loaded, sends, receipt, follow, grant>>
outcomes == {"offer", "many", "review", "stop", "unknown", "same", "missing"}
Init ==
  /\ mode \in {"answer", "work"} /\ phase = "start" /\ peer = "idle"
  /\ cooled = FALSE /\ loaded = FALSE /\ grant = FALSE /\ sends = 0 /\ receipt = "none" /\ follow = "none"

Admit ==
  /\ phase = "start"
  /\ grant' = (mode = "work" \/ Fault = "answer_granted")
  /\ phase' = "decide"
  /\ UNCHANGED <<mode, peer, cooled, loaded, sends, receipt, follow>>
Select ==
  /\ phase = "decide"
  /\ IF grant THEN phase' = "selected" ELSE phase' = "done"
  /\ loaded' = ((Fault = "prior_on_answer" /\ ~grant) \/ (Fault = "prior_on_work" /\ grant))
  /\ UNCHANGED <<mode, peer, cooled, grant, sends, receipt, follow>>
Activate ==
  /\ phase = "selected"
  /\ loaded' = TRUE /\ phase' = "dispatch"
  /\ UNCHANGED <<mode, peer, cooled, grant, sends, receipt, follow>>

Send ==
  /\ phase = "dispatch"
  /\ (peer # "busy" \/ Fault = "overlap")
  /\ (~cooled \/ Fault = "during_cooldown")
  /\ phase' = "reading" /\ sends' = sends + 1
  /\ UNCHANGED <<mode, peer, cooled, loaded, grant, receipt, follow>>
Observe ==
  /\ phase = "reading" /\ Fault # "stuck"
  /\ receipt' \in outcomes
  /\ cooled' = (receipt' = "unknown")
  /\ phase' = "observed" /\ follow' = "none"
  /\ UNCHANGED <<mode, peer, loaded, grant, sends>>
Continue ==
  /\ phase = "observed" /\ sends = 1
  /\ follow' \in {"chosen", "auto"}
  /\ \/ receipt = "offer"
     \/ /\ receipt \in {"review", "many"} /\ follow' = "chosen"
     \/ Fault = "auto_review" /\ receipt = "review"
     \/ Fault = "auto_many" /\ receipt = "many"
     \/ Fault = "ignore_stop" /\ receipt = "stop"
     \/ Fault = "invent" /\ receipt = "missing"
     \/ Fault = "repeat_live" /\ receipt = "same"
     \/ Fault = "repeat_unknown" /\ receipt = "unknown"
  /\ phase' = "dispatch"
  /\ UNCHANGED <<mode, peer, cooled, loaded, grant, sends, receipt>>
\* A stopped or rejected instruction cannot send. Cancellation of a read is
\* modeled by an unknown outcome. The competing read cannot start in cooldown.
Finish ==
  /\ phase \in {"decide","selected","dispatch","observed"}
  /\ phase' = "done"
  /\ UNCHANGED <<mode, peer, cooled, loaded, grant, sends, receipt, follow>>
Peer ==
  /\ phase # "done"
  /\ \/ /\ peer = "idle" /\ phase # "reading" /\ ~cooled /\ peer' = "busy" /\ UNCHANGED cooled
     \/ /\ peer = "busy" /\ peer' = "done" /\ cooled' \in BOOLEAN
  /\ UNCHANGED <<mode, phase, loaded, grant, sends, receipt, follow>>

Next == Admit \/ Select \/ Activate \/ Send \/ Observe \/ Continue \/ Finish
        \/ Peer \/ (phase = "done" /\ UNCHANGED vars)
        \/ (Fault = "stuck" /\ phase = "reading" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
Completes == <>(phase = "done")
AnswerIsolated == mode = "answer" => ~grant /\ sends = 0
KnowledgeAfterSelection == loaded => mode = "work" /\ grant /\ phase \in {"dispatch","reading","observed","done"}
GuardedRead == phase = "reading" => loaded /\ grant /\ sends \in 1..2
AtMostOne == ~(phase = "reading" /\ peer = "busy")
NoCoolingRead == ~(cooled /\ phase = "reading")
SelectedAction == follow # "none" => receipt \in {"offer","many","review","unknown","same"}
AutomaticOnlyUnique == follow = "auto" => receipt \notin {"many", "review"}
NoUncertainReplay == receipt \in {"unknown","same"} => follow = "none"
=============================================================================
