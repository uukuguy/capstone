--------------------------- MODULE ProductDelivery ---------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES turn, captured, scratchPublished, runningPrimaryCount,
          terminalPrimaryCount, sealCount, currentVersionCount,
          settledStatus, requiresTable, hasVerifiedTable,
          hasVerifiedReuse, staleInputAdmitted, requiredSlots,
          verifiedDistinctSlots, online, restarted

vars == <<turn, captured, scratchPublished, runningPrimaryCount,
          terminalPrimaryCount, sealCount, currentVersionCount,
          settledStatus, requiresTable, hasVerifiedTable,
          hasVerifiedReuse, staleInputAdmitted, requiredSlots,
          verifiedDistinctSlots, online, restarted>>

TypeOK ==
    /\ turn \in 1..2
    /\ captured \in BOOLEAN
    /\ scratchPublished \in BOOLEAN
    /\ runningPrimaryCount \in 0..1
    /\ terminalPrimaryCount \in 0..2
    /\ sealCount \in 0..2
    /\ currentVersionCount \in 0..2
    /\ settledStatus \in {"none", "completed", "limited"}
    /\ requiresTable \in BOOLEAN
    /\ hasVerifiedTable \in BOOLEAN
    /\ hasVerifiedReuse \in BOOLEAN
    /\ staleInputAdmitted \in BOOLEAN
    /\ requiredSlots \in 1..2
    /\ verifiedDistinctSlots \in 0..2
    /\ online \in BOOLEAN
    /\ restarted \in BOOLEAN

Init ==
    /\ turn = 1
    /\ captured = FALSE
    /\ scratchPublished = FALSE
    /\ runningPrimaryCount = 0
    /\ terminalPrimaryCount = 0
    /\ sealCount = 0
    /\ currentVersionCount = 0
    /\ settledStatus = "none"
    /\ requiresTable \in BOOLEAN
    /\ hasVerifiedTable = FALSE
    /\ hasVerifiedReuse = FALSE
    /\ staleInputAdmitted = FALSE
    /\ requiredSlots = IF Fault = "duplicate_receipt_padding" THEN 2 ELSE 1
    /\ verifiedDistinctSlots = 0
    /\ online = TRUE
    /\ restarted = FALSE

CaptureRunning ==
    /\ online
    /\ ~captured
    /\ sealCount = 0
    /\ settledStatus = "none"
    /\ captured' = TRUE
    /\ runningPrimaryCount' = IF Fault = "premature_primary" THEN 1 ELSE 0
    /\ staleInputAdmitted' = IF Fault = "stale_input_revision" THEN TRUE ELSE staleInputAdmitted
    /\ UNCHANGED <<turn, scratchPublished, terminalPrimaryCount, sealCount,
                   currentVersionCount, settledStatus, requiresTable,
                   hasVerifiedTable, hasVerifiedReuse, requiredSlots,
                   verifiedDistinctSlots, online, restarted>>

SealTerminal(mode) ==
    /\ online
    /\ settledStatus = "none"
    /\ IF sealCount = 0 THEN
          /\ (mode # "reuse" \/ (turn = 2 /\ currentVersionCount = 1))
          /\ sealCount' = 1
          /\ runningPrimaryCount' = 0
          /\ scratchPublished' = IF Fault = "scratch_leak" THEN TRUE ELSE scratchPublished
          /\ IF mode = "table" THEN
                /\ hasVerifiedTable' = TRUE
                /\ hasVerifiedReuse' = FALSE
                /\ terminalPrimaryCount' = IF Fault = "multi_primary" THEN 2 ELSE 1
                /\ verifiedDistinctSlots' = IF requiredSlots = 2 /\ Fault # "duplicate_receipt_padding" THEN 2 ELSE 1
                /\ currentVersionCount' = IF Fault = "dual_current" /\ currentVersionCount = 1
                                          THEN 2 ELSE 1
             ELSE IF mode = "reuse" THEN
                /\ hasVerifiedTable' = FALSE
                /\ hasVerifiedReuse' = TRUE
                /\ terminalPrimaryCount' = 0
                /\ verifiedDistinctSlots' = requiredSlots
                /\ UNCHANGED currentVersionCount
             ELSE
                /\ hasVerifiedTable' = FALSE
                /\ hasVerifiedReuse' = FALSE
                /\ terminalPrimaryCount' = 0
                /\ verifiedDistinctSlots' = 0
                /\ UNCHANGED currentVersionCount
          /\ UNCHANGED <<turn, captured, settledStatus, requiresTable, staleInputAdmitted, requiredSlots, online, restarted>>
       ELSE
          /\ Fault = "duplicate_seal"
          /\ sealCount = 1
          /\ hasVerifiedTable
          /\ mode = "table"
          /\ sealCount' = 2
          /\ UNCHANGED <<turn, captured, scratchPublished, runningPrimaryCount,
                         terminalPrimaryCount, currentVersionCount, settledStatus,
                         requiresTable, hasVerifiedTable, hasVerifiedReuse,
                         staleInputAdmitted, requiredSlots, verifiedDistinctSlots,
                         online, restarted>>

SettleTurn ==
    /\ online
    /\ sealCount >= 1
    /\ settledStatus = "none"
    /\ settledStatus' =
          IF requiredSlots = 2 /\ verifiedDistinctSlots < 2 THEN
             IF Fault = "duplicate_receipt_padding" THEN "completed" ELSE "limited"
          ELSE IF requiresTable /\ ~hasVerifiedTable /\ ~hasVerifiedReuse THEN
             IF (Fault = "missing_table_complete" /\ currentVersionCount = 0)
                \/ (Fault = "unverified_reuse_complete" /\ turn = 2 /\ currentVersionCount = 1)
             THEN "completed"
             ELSE "limited"
          ELSE "completed"
    /\ UNCHANGED <<turn, captured, scratchPublished, runningPrimaryCount,
                   terminalPrimaryCount, sealCount, currentVersionCount,
                   requiresTable, hasVerifiedTable, hasVerifiedReuse,
                   staleInputAdmitted, requiredSlots, verifiedDistinctSlots,
                   online, restarted>>

NextTurn ==
    /\ online
    /\ turn = 1
    /\ settledStatus # "none"
    /\ turn' = 2
    /\ captured' = FALSE
    /\ runningPrimaryCount' = 0
    /\ terminalPrimaryCount' = 0
    /\ sealCount' = 0
    /\ settledStatus' = "none"
    /\ requiresTable' \in BOOLEAN
    /\ hasVerifiedTable' = FALSE
    /\ hasVerifiedReuse' = FALSE
    /\ verifiedDistinctSlots' = 0
    /\ UNCHANGED <<scratchPublished, currentVersionCount, staleInputAdmitted, requiredSlots, online, restarted>>

Crash ==
    /\ online
    /\ ~restarted
    /\ online' = FALSE
    /\ restarted' = TRUE
    /\ UNCHANGED <<turn, captured, scratchPublished, runningPrimaryCount,
                   terminalPrimaryCount, sealCount, currentVersionCount,
                   settledStatus, requiresTable, hasVerifiedTable,
                   hasVerifiedReuse, staleInputAdmitted, requiredSlots,
                   verifiedDistinctSlots>>

Recover ==
    /\ ~online
    /\ online' = TRUE
    /\ UNCHANGED <<turn, captured, scratchPublished, runningPrimaryCount,
                   terminalPrimaryCount, sealCount, currentVersionCount,
                   settledStatus, requiresTable, hasVerifiedTable,
                   hasVerifiedReuse, staleInputAdmitted, requiredSlots,
                   verifiedDistinctSlots, restarted>>

Advance ==
    \/ (\E mode \in {"table", "reuse", "empty"} : SealTerminal(mode))
    \/ SettleTurn
    \/ Recover

Next ==
    \/ CaptureRunning
    \/ (\E mode \in {"table", "reuse", "empty"} : SealTerminal(mode))
    \/ SettleTurn
    \/ NextTurn
    \/ Crash
    \/ Recover
    \/ (settledStatus # "none" /\ UNCHANGED vars)

Spec == Init /\ [][Next]_vars /\ WF_vars(Advance)

PD1_WhitelistOnly == ~scratchPublished
PD2_UniquePrimaryPerAttempt == terminalPrimaryCount <= 1
PD3_NoPrematurePrimary == runningPrimaryCount = 0
PD4_IdempotentTerminalSeal == sealCount <= 1
PD5_SingleCurrentVersion == currentVersionCount <= 1
PD6_RequiredTableGate ==
    (settledStatus = "completed" /\ requiresTable) => (hasVerifiedTable \/ hasVerifiedReuse)
PD7_VerifiedInputBinding == ~staleInputAdmitted
PD8_DistinctMultiSlotDelivery ==
    (settledStatus = "completed" /\ requiredSlots = 2) => verifiedDistinctSlots = 2
TerminalVisible == []<>(settledStatus # "none")
=============================================================================
