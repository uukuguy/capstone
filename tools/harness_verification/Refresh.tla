----------------------------- MODULE Refresh -------------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Fault
\* One connection id, at most three probes and three registration epochs.
\* The sequence stores each probe's issuing epoch. A re-added identical
\* configuration still has a new ticket. Retired I/O may finish out of order.
VARIABLES epoch, present, issued, running, slot, superseded, published, closed, atClose
vars == <<epoch, present, issued, running, slot, superseded, published, closed, atClose>>
Init ==
  /\ epoch = 1 /\ present = TRUE /\ issued = <<1>> /\ running = {1}
  /\ slot = 1 /\ superseded = {} /\ published = 0 /\ closed = FALSE /\ atClose = 0

Issue(e) ==
  /\ Len(issued) < 3
  /\ issued' = Append(issued,e)
  /\ slot' = Len(issued) + 1 /\ running' = running \cup {slot'}
RefreshNow ==
  /\ ~closed /\ present /\ (slot = 0 \/ Fault = "duplicate")
  /\ Issue(epoch)
  /\ UNCHANGED <<epoch, present, superseded, published, closed, atClose>>
Reconfigure ==
  /\ ~closed /\ epoch < 3 /\ epoch' = epoch + 1
  /\ present' \in BOOLEAN /\ (present \/ present') /\ published' = 0
  /\ IF present' THEN Issue(epoch')
     ELSE slot' = 0 /\ UNCHANGED <<issued, running>>
  /\ UNCHANGED <<superseded, closed, atClose>>

\* A foreground connection has already supplied a fresher health record.
Supersede ==
  /\ ~closed /\ slot # 0 /\ slot \notin superseded
  /\ superseded' = superseded \cup {slot} /\ published' = 0
  /\ UNCHANGED <<epoch, present, issued, running, slot, closed, atClose>>
Shutdown ==
  /\ ~closed /\ closed' = TRUE /\ atClose' = published
  /\ UNCHANGED <<epoch, present, issued, running, slot, superseded, published>>

Finish(i) ==
  /\ i \in running /\ Fault # "stuck" /\ running' = running \ {i}
  /\ slot' = IF i = slot \/ Fault = "drop_other" THEN 0 ELSE slot
  /\ published' = IF (~closed \/ Fault = "after_close")
                   /\ (i = slot \/ Fault = "old_ticket")
                   /\ (i \notin superseded \/ Fault = "lost_foreground")
                  THEN i ELSE published
  /\ UNCHANGED <<epoch, present, issued, superseded, closed, atClose>>
Next == RefreshNow \/ Reconfigure \/ Supersede \/ Shutdown
        \/ (\E i \in running : Finish(i))
        \/ (closed /\ (running = {} \/ Fault = "stuck") /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
Drains == <>(closed /\ running = {})
\* The pending indicator and admission check must refer to the same future.
ExactSlot == {i \in running : issued[i] = epoch} = (IF slot = 0 THEN {} ELSE {slot})
CurrentPublication == IF published = 0 THEN TRUE ELSE present /\ issued[published] = epoch
PreserveForeground == published \notin superseded
ClosedImmutable == closed => published = atClose
=============================================================================
