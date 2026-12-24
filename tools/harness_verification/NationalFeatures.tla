--------------------------- MODULE NationalFeatures ---------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
          emptyObserved, usedMinuteFallback, retryAfterStop, monthCalled,
          reusedGatewayId, caseLoadedExact, caseLoadedRealPf

vars == <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
          emptyObserved, usedMinuteFallback, retryAfterStop, monthCalled,
          reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

TypeOK ==
    /\ gatewayId \in {1, 2}
    /\ catalogHasMonth \in BOOLEAN
    /\ discoveryState \in {"idle", "needs_choice", "ready", "prepared", "read"}
    /\ choiceResolved \in BOOLEAN
    /\ batchStopped \in BOOLEAN
    /\ emptyObserved \in BOOLEAN
    /\ usedMinuteFallback \in BOOLEAN
    /\ retryAfterStop \in BOOLEAN
    /\ monthCalled \in BOOLEAN
    /\ reusedGatewayId \in 0..2
    /\ caseLoadedExact \in BOOLEAN
    /\ caseLoadedRealPf \in BOOLEAN

Init ==
    /\ gatewayId = 1
    /\ catalogHasMonth \in BOOLEAN
    /\ discoveryState = "idle"
    /\ choiceResolved = FALSE
    /\ batchStopped = FALSE
    /\ emptyObserved = FALSE
    /\ usedMinuteFallback = FALSE
    /\ retryAfterStop = FALSE
    /\ monthCalled = FALSE
    /\ reusedGatewayId = 0
    /\ caseLoadedExact = TRUE
    /\ caseLoadedRealPf = TRUE

Discover(needsChoice) ==
    /\ discoveryState = "idle"
    /\ ~batchStopped
    /\ discoveryState' = IF needsChoice THEN "needs_choice" ELSE "ready"
    /\ choiceResolved' = ~needsChoice
    /\ UNCHANGED <<gatewayId, catalogHasMonth, batchStopped, emptyObserved,
                   usedMinuteFallback, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

Disambiguate ==
    /\ discoveryState = "needs_choice"
    /\ discoveryState' = "ready"
    /\ choiceResolved' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, batchStopped, emptyObserved,
                   usedMinuteFallback, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

PrepareDaily ==
    /\ ~batchStopped
    /\ (discoveryState = "ready"
        \/ (Fault = "nf1_unresolved_choice" /\ discoveryState = "needs_choice"))
    /\ discoveryState' = "prepared"
    /\ UNCHANGED <<gatewayId, catalogHasMonth, choiceResolved, batchStopped, emptyObserved,
                   usedMinuteFallback, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

ReadDailyOk ==
    /\ discoveryState = "prepared"
    /\ ~batchStopped
    /\ discoveryState' = "read"
    /\ UNCHANGED <<gatewayId, catalogHasMonth, choiceResolved, batchStopped, emptyObserved,
                   usedMinuteFallback, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

ReadDailyEmpty ==
    /\ discoveryState = "prepared"
    /\ ~batchStopped
    /\ discoveryState' = "read"
    /\ emptyObserved' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, choiceResolved, batchStopped, usedMinuteFallback,
                   retryAfterStop, monthCalled, reusedGatewayId,
                   caseLoadedExact, caseLoadedRealPf>>

ReadDailyError ==
    /\ discoveryState \in {"ready", "prepared"}
    /\ ~batchStopped
    /\ batchStopped' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, emptyObserved,
                   usedMinuteFallback, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

AttemptRetryAfterStop ==
    /\ batchStopped
    /\ Fault = "nf2_retry_after_error"
    /\ retryAfterStop' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
                   emptyObserved, usedMinuteFallback, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

AttemptMinuteFallback ==
    /\ emptyObserved
    /\ Fault = "nf3_minute_fallback_on_empty"
    /\ usedMinuteFallback' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
                   emptyObserved, retryAfterStop, monthCalled,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

CallMonthly ==
    /\ ~batchStopped
    /\ (catalogHasMonth \/ Fault = "nf4_old_gateway_month_call")
    /\ monthCalled' = TRUE
    /\ UNCHANGED <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
                   emptyObserved, usedMinuteFallback, retryAfterStop,
                   reusedGatewayId, caseLoadedExact, caseLoadedRealPf>>

SwitchGateway ==
    /\ gatewayId = 1
    /\ gatewayId' = 2
    /\ catalogHasMonth' \in BOOLEAN
    /\ discoveryState' = "idle"
    /\ choiceResolved' = FALSE
    /\ batchStopped' = FALSE
    /\ emptyObserved' = FALSE
    /\ monthCalled' = FALSE
    /\ reusedGatewayId' = IF Fault = "nf5_cross_gateway_reuse" THEN 1 ELSE 0
    /\ UNCHANGED <<usedMinuteFallback, retryAfterStop, caseLoadedExact, caseLoadedRealPf>>

LoadLinkedCase(exactMatch, realPfReady) ==
    /\ discoveryState = "read"
    /\ ~batchStopped
    /\ ((exactMatch /\ realPfReady)
        \/ (Fault = "nf6_fuzzy_or_unready_case_load" /\ (~exactMatch \/ ~realPfReady)))
    /\ caseLoadedExact' = exactMatch
    /\ caseLoadedRealPf' = realPfReady
    /\ UNCHANGED <<gatewayId, catalogHasMonth, discoveryState, choiceResolved, batchStopped,
                   emptyObserved, usedMinuteFallback, retryAfterStop,
                   monthCalled, reusedGatewayId>>

Next ==
    \/ (\E nc \in BOOLEAN : Discover(nc))
    \/ Disambiguate
    \/ PrepareDaily
    \/ ReadDailyOk
    \/ ReadDailyEmpty
    \/ ReadDailyError
    \/ AttemptRetryAfterStop
    \/ AttemptMinuteFallback
    \/ CallMonthly
    \/ SwitchGateway
    \/ (\E em, rpf \in BOOLEAN : LoadLinkedCase(em, rpf))
    \/ UNCHANGED vars

Spec == Init /\ [][Next]_vars

NF1_SerialDiscoveryToRead ==
    discoveryState \in {"prepared", "read"} => choiceResolved
NF2_StopOnFeatureError == ~retryAfterStop
NF3_EmptyWindowNoMinuteFallback == emptyObserved => ~usedMinuteFallback
NF4_MonthlyCatalogGate == monthCalled => catalogHasMonth
NF5_GatewaySessionIsolation == reusedGatewayId = 0 \/ reusedGatewayId = gatewayId
NF6_CaseLinkageStrictMatch == caseLoadedExact /\ caseLoadedRealPf
=============================================================================
