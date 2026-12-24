"""Run the bounded specification and check that each injected fault is detected."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
JAR_SHA256 = "b6cd3c359d6b9f5ee8af6699fb8e0e87606cbbff644954fbe79fd8f4b68da6f7"
FAULTS = {
    "timeout": "NoFalseSuccess",
    "grant": "AuthorizedSend",
    "stale": "CurrentReceipt",
    "restore": "CurrentReceipt",
    "duplicate": "WakeDiscipline",
    "wake": "WakeDiscipline",
}


DELIVERY_FAULTS = {
    "leak": "ValidBody", "summary": "ValidCore", "gap": "NoFalseCompletion",
    "owner": "OriginalOwner", "early": "SavedFirst", "loss": "SavedFirst",
    "duplicate": "AtMostOnce", "drift": "SameVersion", "stuck": "Visible",
}


SESSION_FAULTS = {
    "retry": "Unique", "drop": "Tracked", "ack": "Proven", "scope": "Scoped",
    "lease": "Exclusive", "old": "CurrentVersion", "reuse": "AdmittedSource",
    "reply": "Readable", "strand": "Exit",
}


GRID_CASE_FAULTS = {
    "gc1_unbound": "GC1_GatewayLocked",
    "gc2_topology_solve": "GC2_CapabilityEnforced",
    "gc3_stale_deliver": "GC3_NoStalePollution",
    "gc4_spurious_wake": "GC4_NoSpuriousWake",
    "gc5_nonconv_overlay": "GC5_AuthorityBound",
    "gc6_lose_receipt": "GC6_RecoveryPreservesReceipts",
}


PRODUCT_DELIVERY_FAULTS = {
    "scratch_leak": "PD1_WhitelistOnly",
    "multi_primary": "PD2_UniquePrimaryPerAttempt",
    "premature_primary": "PD3_NoPrematurePrimary",
    "duplicate_seal": "PD4_IdempotentTerminalSeal",
    "dual_current": "PD5_SingleCurrentVersion",
    "missing_table_complete": "PD6_RequiredTableGate",
    "unverified_reuse_complete": "PD6_RequiredTableGate",
    "stale_input_revision": "PD7_VerifiedInputBinding",
    "duplicate_receipt_padding": "PD8_DistinctMultiSlotDelivery",
}

NATIONAL_FEATURES_FAULTS = {
    "nf1_unresolved_choice": "NF1_SerialDiscoveryToRead",
    "nf2_retry_after_error": "NF2_StopOnFeatureError",
    "nf3_minute_fallback_on_empty": "NF3_EmptyWindowNoMinuteFallback",
    "nf4_old_gateway_month_call": "NF4_MonthlyCatalogGate",
    "nf5_cross_gateway_reuse": "NF5_GatewaySessionIsolation",
    "nf6_fuzzy_or_unready_case_load": "NF6_CaseLinkageStrictMatch",
}

REQUIREMENT_DELIVERY_FAULTS = {
    "rd1_object_id_as_source": "RD1_SourceBindingValid",
    "rd2_empty_as_zero": "RD2_EmptyNeverZero",
    "rd3_stale_revision_receipt": "RD3_CurrentRevisionOnly",
    "rd4_duplicate_offsets_missing": "RD4_NoDuplicateOffset",
    "rd5_unknown_visibility_deliver": "RD5_VisibleReloadRequired",
    "rd6_stale_same_name_download": "RD6_DownloadDigestMatches",
}

OSCILLATION_DELIVERY_FAULTS = {
    "od1_pmu_fallback_synthetic": "OD1_NoSyntheticUpgradeOrFallback",
    "od2_silent_source_substitute": "OD2_ExplicitSourceNoSilentSubstitute",
    "od3_stale_scenario_publish": "OD3_CurrentModelScenarioRevision",
    "od4_disconnected_zero_filled": "OD4_DisconnectedNeverZeroFilled",
    "od5_corrupt_zip_digest_deliver": "OD5_DualArtifactDigestMatch",
    "od6_dynamic_frame_label_jump": "OD6_StaticFixedCameraLabels",
}


def check(jar, directory, fault, expected, *, model="Harness"):
    config = (HERE / f"{model}.cfg").read_text().replace('"none"', json.dumps(fault))
    (directory / f"{model}.cfg").write_text(config)
    trace = directory / f"{fault}.json"
    run = subprocess.run([
        "java", "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(jar), "tlc2.TLC",
        "-workers", "1", "-noGenerateSpecTE", "-dumpTrace", "json", trace.name, model,
    ], cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    if expected is None:
        if run.returncode or "No error has been found" not in run.stdout:
            raise RuntimeError(run.stdout)
        print(model, next(line for line in reversed(run.stdout.splitlines()) if "states generated," in line))
        return
    signature = (f"Temporal property {expected} was violated." if fault in {"strand", "stuck"}
                 else f" {expected} is violated.")
    if run.returncode not in (12, 13) or signature not in run.stdout:
        raise RuntimeError(run.stdout)
    states = [state for _, state in json.loads(trace.read_text())["counterexample"]["state"]]
    print(f"{fault} detected by {expected} in {len(states)-1} transitions")
    return states


def suite(jar, model, faults):
    with TemporaryDirectory() as name:
        directory = Path(name)
        shutil.copy(HERE / f"{model}.tla", directory)
        check(jar, directory, "none", None, model=model)
        return {fault: check(jar, directory, fault, prop, model=model) for fault, prop in faults.items()}


def main():
    if not __debug__:
        raise RuntimeError("Run the verifier with Python assertions enabled")
    jar = Path(sys.argv[1]).resolve()
    if hashlib.sha256(jar.read_bytes()).hexdigest() != JAR_SHA256:
        raise ValueError("Expected the pinned tla2tools.jar release")
    from replay import compare
    compare(suite(jar, "Harness", FAULTS))
    from session_replay import compare_session
    compare_session(suite(jar, "Session", SESSION_FAULTS))
    from delivery_replay import compare_delivery
    compare_delivery(suite(jar, "Delivery", DELIVERY_FAULTS))
    from grid_case_replay import compare_grid_case
    compare_grid_case(suite(jar, "GridCase", GRID_CASE_FAULTS))
    from product_delivery_replay import compare_product_delivery
    compare_product_delivery(suite(jar, "ProductDelivery", PRODUCT_DELIVERY_FAULTS))
    from national_features_replay import compare_national_features
    compare_national_features(suite(jar, "NationalFeatures", NATIONAL_FEATURES_FAULTS))
    from requirement_delivery_replay import compare_requirement_delivery
    compare_requirement_delivery(suite(jar, "RequirementDelivery", REQUIREMENT_DELIVERY_FAULTS))
    from oscillation_delivery_replay import compare_oscillation_delivery
    compare_oscillation_delivery(suite(jar, "OscillationDelivery", OSCILLATION_DELIVERY_FAULTS))
    from trace_replay import compare_observations
    compare_observations(jar)


if __name__ == "__main__":
    main()
