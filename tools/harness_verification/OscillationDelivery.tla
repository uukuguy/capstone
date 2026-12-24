------------------------ MODULE OscillationDelivery ------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES modelRev, scenarioRev, requestedMode, activeMode,
          sourceStatus, sourceSubstituted,
          disconnectedZeroed,
          artifactModelRev, artifactScenarioRev,
          htmlVerified, zipVerified, digestMatches, replyLinks, auxiliaryOnly,
          labelRanking, delivered

vars == <<modelRev, scenarioRev, requestedMode, activeMode,
          sourceStatus, sourceSubstituted,
          disconnectedZeroed,
          artifactModelRev, artifactScenarioRev,
          htmlVerified, zipVerified, digestMatches, replyLinks, auxiliaryOnly,
          labelRanking, delivered>>

TypeOK ==
    /\ modelRev \in 1..2
    /\ scenarioRev \in 1..2
    /\ requestedMode \in {"synthetic_demo", "pmu_replay"}
    /\ activeMode \in {"none", "synthetic_demo", "pmu_replay"}
    /\ sourceStatus \in {"specified_valid", "specified_missing"}
    /\ sourceSubstituted \in BOOLEAN
    /\ disconnectedZeroed \in BOOLEAN
    /\ artifactModelRev \in 0..2
    /\ artifactScenarioRev \in 0..2
    /\ htmlVerified \in BOOLEAN
    /\ zipVerified \in BOOLEAN
    /\ digestMatches \in BOOLEAN
    /\ replyLinks \in BOOLEAN
    /\ auxiliaryOnly \in BOOLEAN
    /\ labelRanking \in {"static_topology_full_horizon", "per_frame_dynamic_rank"}
    /\ delivered \in BOOLEAN

Init ==
    /\ modelRev = 2
    /\ scenarioRev = 2
    /\ requestedMode = "synthetic_demo"
    /\ activeMode = "none"
    /\ sourceStatus = "specified_valid"
    /\ sourceSubstituted = FALSE
    /\ disconnectedZeroed = FALSE
    /\ artifactModelRev = 0
    /\ artifactScenarioRev = 0
    /\ htmlVerified = FALSE
    /\ zipVerified = FALSE
    /\ digestMatches = FALSE
    /\ replyLinks = FALSE
    /\ auxiliaryOnly = FALSE
    /\ labelRanking = "static_topology_full_horizon"
    /\ delivered = FALSE

RequestPmuWithoutData ==
    /\ Fault = "od1_pmu_fallback_synthetic"
    /\ activeMode = "none"
    /\ requestedMode' = "pmu_replay"
    /\ activeMode' = "synthetic_demo"
    /\ UNCHANGED <<modelRev, scenarioRev, sourceStatus, sourceSubstituted, disconnectedZeroed,
                   artifactModelRev, artifactScenarioRev, htmlVerified, zipVerified, digestMatches,
                   replyLinks, auxiliaryOnly, labelRanking, delivered>>

SilentSourceSubstitute ==
    /\ Fault = "od2_silent_source_substitute"
    /\ activeMode = "none"
    /\ sourceStatus' = "specified_missing"
    /\ sourceSubstituted' = TRUE
    /\ UNCHANGED <<modelRev, scenarioRev, requestedMode, activeMode, disconnectedZeroed,
                   artifactModelRev, artifactScenarioRev, htmlVerified, zipVerified, digestMatches,
                   replyLinks, auxiliaryOnly, labelRanking, delivered>>

RunSimulation ==
    /\ activeMode = "none"
    /\ requestedMode = "synthetic_demo"
    /\ sourceStatus = "specified_valid"
    /\ activeMode' = "synthetic_demo"
    /\ disconnectedZeroed' = (Fault = "od4_disconnected_zero_filled")
    /\ labelRanking' = IF Fault = "od6_dynamic_frame_label_jump"
                       THEN "per_frame_dynamic_rank"
                       ELSE "static_topology_full_horizon"
    /\ artifactModelRev' = modelRev
    /\ artifactScenarioRev' = IF Fault = "od3_stale_scenario_publish" THEN 1 ELSE scenarioRev
    /\ UNCHANGED <<modelRev, scenarioRev, requestedMode, sourceStatus, sourceSubstituted,
                   htmlVerified, zipVerified, digestMatches, replyLinks, auxiliaryOnly, delivered>>

BuildArtifacts ==
    /\ activeMode = "synthetic_demo"
    /\ ~htmlVerified
    /\ htmlVerified' = TRUE
    /\ zipVerified' = TRUE
    /\ digestMatches' = IF Fault = "od5_corrupt_zip_digest_deliver" THEN FALSE ELSE TRUE
    /\ replyLinks' = TRUE
    /\ auxiliaryOnly' = FALSE
    /\ UNCHANGED <<modelRev, scenarioRev, requestedMode, activeMode, sourceStatus,
                   sourceSubstituted, disconnectedZeroed, artifactModelRev, artifactScenarioRev,
                   labelRanking, delivered>>

SettleDelivery ==
    /\ htmlVerified /\ ~delivered
    /\ ( (artifactModelRev = modelRev /\ artifactScenarioRev = scenarioRev
          /\ zipVerified /\ digestMatches /\ replyLinks /\ ~auxiliaryOnly)
         \/ (Fault = "od3_stale_scenario_publish" /\ artifactScenarioRev /= scenarioRev)
         \/ (Fault = "od5_corrupt_zip_digest_deliver" /\ ~digestMatches) )
    /\ delivered' = TRUE
    /\ UNCHANGED <<modelRev, scenarioRev, requestedMode, activeMode, sourceStatus,
                   sourceSubstituted, disconnectedZeroed, artifactModelRev, artifactScenarioRev,
                   htmlVerified, zipVerified, digestMatches, replyLinks, auxiliaryOnly, labelRanking>>

Next ==
    \/ RequestPmuWithoutData
    \/ SilentSourceSubstitute
    \/ RunSimulation
    \/ BuildArtifacts
    \/ SettleDelivery
    \/ UNCHANGED vars

Spec == Init /\ [][Next]_vars

OD1_NoSyntheticUpgradeOrFallback == requestedMode = "pmu_replay" => activeMode /= "synthetic_demo"
OD2_ExplicitSourceNoSilentSubstitute == sourceStatus = "specified_missing" => ~sourceSubstituted
OD3_CurrentModelScenarioRevision == delivered => (artifactModelRev = modelRev /\ artifactScenarioRev = scenarioRev)
OD4_DisconnectedNeverZeroFilled == ~disconnectedZeroed
OD5_DualArtifactDigestMatch == delivered => (htmlVerified /\ zipVerified /\ digestMatches /\ replyLinks /\ ~auxiliaryOnly)
OD6_StaticFixedCameraLabels == labelRanking = "static_topology_full_horizon"
=============================================================================
