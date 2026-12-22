------------------------------ MODULE GridCase ------------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES bound, revision, activeCase, caseKind, inFlight, deliveredRev,
          persistedRev, solverStatus, modelWakes, recovered

vars == <<bound, revision, activeCase, caseKind, inFlight, deliveredRev,
          persistedRev, solverStatus, modelWakes, recovered>>

ReqTag(r) == IF r = 1 THEN "r1" ELSE "r2"
ReqRev(tag) == IF tag = "r1" THEN 1 ELSE 2

TypeOK ==
    /\ bound \in BOOLEAN
    /\ revision \in 1..2
    /\ activeCase \in {"c1", "c2"}
    /\ caseKind \in {"topology", "branch"}
    /\ inFlight \in {"none", "r1", "r2"}
    /\ deliveredRev \in 0..2
    /\ persistedRev \in 0..2
    /\ solverStatus \in {"none", "converged", "not_converged"}
    /\ modelWakes \in 0..1
    /\ recovered \in BOOLEAN

Init ==
    /\ bound = FALSE
    /\ revision = 1
    /\ activeCase = "c1"
    /\ caseKind \in {"topology", "branch"}
    /\ inFlight = "none"
    /\ deliveredRev = 0
    /\ persistedRev = 0
    /\ solverStatus = "none"
    /\ modelWakes = 0
    /\ recovered = FALSE

BindGateway ==
    /\ ~bound
    /\ bound' = TRUE
    /\ UNCHANGED <<revision, activeCase, caseKind, inFlight, deliveredRev,
                   persistedRev, solverStatus, modelWakes, recovered>>

SwitchCase ==
    /\ bound
    /\ revision = 1
    /\ revision' = 2
    /\ activeCase' = "c2"
    /\ caseKind' \in {"topology", "branch"}
    /\ deliveredRev' = 0
    /\ solverStatus' = "none"
    /\ recovered' = FALSE
    /\ UNCHANGED <<bound, inFlight, persistedRev, modelWakes>>

DispatchSolve ==
    /\ inFlight = "none"
    /\ deliveredRev = 0
    /\ ((bound /\ caseKind = "branch")
        \/ (Fault = "gc1_unbound" /\ ~bound /\ caseKind = "branch")
        \/ (Fault = "gc2_topology_solve" /\ bound /\ caseKind = "topology"))
    /\ inFlight' = ReqTag(revision)
    /\ modelWakes' = IF Fault = "gc4_spurious_wake" /\ modelWakes = 0
                     THEN 1 ELSE modelWakes
    /\ UNCHANGED <<bound, revision, activeCase, caseKind, deliveredRev,
                   persistedRev, solverStatus, recovered>>

SettleSolve(converged) ==
    /\ inFlight /= "none"
    /\ LET reqRev == ReqRev(inFlight)
       IN /\ inFlight' = "none"
          /\ IF reqRev = revision THEN
                IF converged THEN
                    /\ solverStatus' = "converged"
                    /\ deliveredRev' = revision
                    /\ persistedRev' = IF bound /\ caseKind = "branch"
                                       THEN revision ELSE persistedRev
                ELSE
                    /\ solverStatus' = "not_converged"
                    /\ deliveredRev' = IF Fault = "gc5_nonconv_overlay"
                                       THEN revision ELSE 0
                    /\ UNCHANGED persistedRev
             ELSE
                IF Fault = "gc3_stale_deliver" /\ converged /\ caseKind = "branch" THEN
                    /\ solverStatus' = "converged"
                    /\ deliveredRev' = reqRev
                    /\ UNCHANGED persistedRev
                ELSE
                    UNCHANGED <<deliveredRev, persistedRev, solverStatus>>
    /\ UNCHANGED <<bound, revision, activeCase, caseKind, modelWakes, recovered>>

Recover ==
    /\ bound
    /\ ~recovered
    /\ inFlight = "none"
    /\ recovered' = TRUE
    /\ IF Fault = "gc6_lose_receipt" /\ persistedRev = revision /\ persistedRev /= 0 THEN
          /\ deliveredRev' = 0
          /\ solverStatus' = "none"
       ELSE
          /\ deliveredRev' = IF persistedRev = revision THEN persistedRev ELSE deliveredRev
          /\ solverStatus' = IF persistedRev = revision /\ persistedRev /= 0
                             THEN "converged" ELSE solverStatus
    /\ UNCHANGED <<bound, revision, activeCase, caseKind, inFlight, persistedRev, modelWakes>>

Next ==
    \/ BindGateway
    \/ SwitchCase
    \/ DispatchSolve
    \/ (\E ok \in BOOLEAN : SettleSolve(ok))
    \/ Recover
    \/ UNCHANGED vars

Spec == Init /\ [][Next]_vars

GC1_GatewayLocked == ~bound => deliveredRev = 0 /\ inFlight = "none"
GC2_CapabilityEnforced == caseKind = "topology" => solverStatus = "none"
GC3_NoStalePollution == deliveredRev /= 0 => deliveredRev = revision
GC4_NoSpuriousWake == modelWakes = 0
GC5_AuthorityBound == deliveredRev /= 0 => solverStatus = "converged"
GC6_RecoveryPreservesReceipts ==
    recovered =>
        /\ ((persistedRev = revision /\ persistedRev /= 0)
            => (deliveredRev = persistedRev /\ solverStatus = "converged"))
        /\ (deliveredRev /= 0 => solverStatus = "converged")
=============================================================================
