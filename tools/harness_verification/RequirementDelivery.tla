------------------------- MODULE RequirementDelivery -------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES revision, sourceKind, obsState, zeroClaimed,
          aDone, bDone, cPublished, cReadbackOk, cVisibility, cDownloadMatches,
          cRev, cDelivered, dupPublishes, overallDelivered

vars == <<revision, sourceKind, obsState, zeroClaimed,
          aDone, bDone, cPublished, cReadbackOk, cVisibility, cDownloadMatches,
          cRev, cDelivered, dupPublishes, overallDelivered>>

TypeOK ==
    /\ revision \in 1..2
    /\ sourceKind \in {"verified", "object_id"}
    /\ obsState \in {"verified_points", "empty_set"}
    /\ zeroClaimed \in BOOLEAN
    /\ aDone \in BOOLEAN
    /\ bDone \in BOOLEAN
    /\ cPublished \in BOOLEAN
    /\ cReadbackOk \in BOOLEAN
    /\ cVisibility \in {"unknown", "visible_downloadable"}
    /\ cDownloadMatches \in BOOLEAN
    /\ cRev \in 0..2
    /\ cDelivered \in BOOLEAN
    /\ dupPublishes \in 0..2
    /\ overallDelivered \in BOOLEAN

Init ==
    /\ revision = 2
    /\ sourceKind = "verified"
    /\ obsState = "verified_points"
    /\ zeroClaimed = FALSE
    /\ aDone = TRUE
    /\ bDone = TRUE
    /\ cPublished = FALSE
    /\ cReadbackOk = FALSE
    /\ cVisibility = "unknown"
    /\ cDownloadMatches = FALSE
    /\ cRev = 0
    /\ cDelivered = FALSE
    /\ dupPublishes = 0
    /\ overallDelivered = FALSE

DuplicatePublishAB ==
    /\ dupPublishes < 2
    /\ dupPublishes' = dupPublishes + 1
    /\ overallDelivered' = IF Fault = "rd4_duplicate_offsets_missing" /\ dupPublishes' = 2 /\ ~cDelivered
                           THEN TRUE ELSE overallDelivered
    /\ UNCHANGED <<revision, sourceKind, obsState, zeroClaimed, aDone, bDone,
                   cPublished, cReadbackOk, cVisibility, cDownloadMatches, cRev, cDelivered>>

BadSourceQuery ==
    /\ Fault = "rd1_object_id_as_source"
    /\ sourceKind = "verified"
    /\ sourceKind' = "object_id"
    /\ UNCHANGED <<revision, obsState, zeroClaimed, aDone, bDone,
                   cPublished, cReadbackOk, cVisibility, cDownloadMatches, cRev, cDelivered,
                   dupPublishes, overallDelivered>>

EmptySetAsZero ==
    /\ Fault = "rd2_empty_as_zero"
    /\ obsState = "verified_points"
    /\ obsState' = "empty_set"
    /\ zeroClaimed' = TRUE
    /\ UNCHANGED <<revision, sourceKind, aDone, bDone,
                   cPublished, cReadbackOk, cVisibility, cDownloadMatches, cRev, cDelivered,
                   dupPublishes, overallDelivered>>

PublishC ==
    /\ ~cPublished
    /\ cPublished' = TRUE
    /\ cReadbackOk' = TRUE
    /\ cRev' = IF Fault = "rd3_stale_revision_receipt" THEN 1 ELSE revision
    /\ UNCHANGED <<revision, sourceKind, obsState, zeroClaimed, aDone, bDone,
                   cVisibility, cDownloadMatches, cDelivered, dupPublishes, overallDelivered>>

ReloadVerifyC ==
    /\ cPublished /\ cReadbackOk
    /\ cVisibility = "unknown"
    /\ cVisibility' = "visible_downloadable"
    /\ cDownloadMatches' = IF Fault = "rd6_stale_same_name_download" THEN FALSE ELSE TRUE
    /\ UNCHANGED <<revision, sourceKind, obsState, zeroClaimed, aDone, bDone,
                   cPublished, cReadbackOk, cRev, cDelivered, dupPublishes, overallDelivered>>

MarkCDelivered ==
    /\ cPublished /\ cReadbackOk /\ ~cDelivered
    /\ ( (cRev = revision /\ cVisibility = "visible_downloadable" /\ cDownloadMatches)
         \/ (Fault = "rd3_stale_revision_receipt" /\ cRev /= revision)
         \/ (Fault = "rd5_unknown_visibility_deliver" /\ cVisibility = "unknown")
         \/ (Fault = "rd6_stale_same_name_download" /\ cVisibility = "visible_downloadable" /\ ~cDownloadMatches) )
    /\ cDelivered' = TRUE
    /\ overallDelivered' = (aDone /\ bDone)
    /\ UNCHANGED <<revision, sourceKind, obsState, zeroClaimed, aDone, bDone,
                   cPublished, cReadbackOk, cVisibility, cDownloadMatches, cRev, dupPublishes>>

Next ==
    \/ DuplicatePublishAB
    \/ BadSourceQuery
    \/ EmptySetAsZero
    \/ PublishC
    \/ ReloadVerifyC
    \/ MarkCDelivered
    \/ UNCHANGED vars

Spec == Init /\ [][Next]_vars

RD1_SourceBindingValid == sourceKind = "verified"
RD2_EmptyNeverZero == obsState = "empty_set" => ~zeroClaimed
RD3_CurrentRevisionOnly == cDelivered => cRev = revision
RD4_NoDuplicateOffset == overallDelivered => (aDone /\ bDone /\ cDelivered)
RD5_VisibleReloadRequired == cDelivered => cVisibility = "visible_downloadable"
RD6_DownloadDigestMatches == cDelivered => cDownloadMatches
=============================================================================
