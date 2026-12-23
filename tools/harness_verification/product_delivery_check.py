"""Check ProductDelivery Lean proofs and generate the runtime policy tables."""
from __future__ import annotations

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("ProductDelivery.lean").resolve()
PY_POLICY = SPEC.parents[2] / "packages/capstone-agent/src/capstone_agent/product_delivery_policy.py"
BOOLS = ("false", "true")
SOURCE_STATUSES = ("running", "completed")
REQUESTED_ROLES = ("primary", "support", "reproduction", "none")
ADMITTED_ROLES = {"primary", "support", "reproduction", "none", "reject"}
SEAL_ACTIONS = {"emit", "noop"}
SETTLEMENTS = {"completed", "limited"}
QUOTAS = ("zero", "one", "two")
INPUT_DECISIONS = {"allow", "reject"}
THEOREMS = {
    "scratchNeverAdmitted",
    "secondPrimaryDemoted",
    "runningNeverPrimary",
    "terminalSealIdempotent",
    "missingRequiredTableLimited",
    "claimedFileWithoutTableLimited",
    "verifiedTableOrReuseCompletes",
    "missingSlotOutputLimited",
    "duplicateDigestCannotSatisfyTwoSlots",
    "staleInputBlocksAdvance",
}
FAULTS = [
    (
        "scratchNeverAdmitted",
        "if scratchPath && !(declared && requestedRole == .reproduction) then .reject",
        "if false then .reject",
    ),
    (
        "secondPrimaryDemoted",
        "if hasPrimaryAlready then .support else .primary",
        "if false then .support else .primary",
    ),
    (
        "runningNeverPrimary",
        "| .primary => .none",
        "| .primary => .primary",
    ),
    (
        "terminalSealIdempotent",
        "| true, true => .noop",
        "| true, true => .emit",
    ),
    (
        "missingRequiredTableLimited",
        "(requiresTable || claimsFile)",
        "(false || claimsFile)",
    ),
    (
        "claimedFileWithoutTableLimited",
        "(requiresTable || claimsFile)",
        "(requiresTable || false)",
    ),
    (
        "verifiedTableOrReuseCompletes",
        "&& !hasVerifiedPrimaryTable && !hasVerifiedPriorReuse",
        "&& !hasVerifiedPriorReuse",
    ),
    (
        "missingSlotOutputLimited",
        "| .two =>\n      match verified with\n      | .two => if distinctDigests then .completed else .limited\n      | _ => .limited",
        "| .two =>\n      match verified with\n      | .two => if distinctDigests then .completed else .limited\n      | _ => .completed",
    ),
    (
        "duplicateDigestCannotSatisfyTwoSlots",
        "| .two => if distinctDigests then .completed else .limited",
        "| .two => if true then .completed else .limited",
    ),
    (
        "staleInputBlocksAdvance",
        "if expectedRevMatches && actualDigestMatches then .allow else .reject",
        "if expectedRevMatches || actualDigestMatches then .allow else .reject",
    ),
]


def parse_rows(
    rows: list[str],
) -> tuple[
    dict[tuple[bool, bool, str, str, bool], str],
    dict[tuple[bool, bool], str],
    dict[tuple[bool, bool, bool, bool], str],
    dict[tuple[str, str, bool], str],
    dict[tuple[bool, bool], str],
]:
    expected_role = [
        f"ROLE|{declared}|{scratch}|{status}|{role}|{has_prim}"
        for declared, scratch, status, role, has_prim in product(
            BOOLS, BOOLS, SOURCE_STATUSES, REQUESTED_ROLES, BOOLS
        )
    ]
    expected_seal = [
        f"SEAL|{is_term}|{sealed}" for is_term, sealed in product(BOOLS, BOOLS)
    ]
    expected_settle = [
        f"SETTLE|{req_table}|{claims}|{has_prim}|{has_reuse}"
        for req_table, claims, has_prim, has_reuse in product(BOOLS, BOOLS, BOOLS, BOOLS)
    ]
    expected_multi = [
        f"MULTI_SETTLE|{req_q}|{ver_q}|{distinct}"
        for req_q, ver_q, distinct in product(QUOTAS, QUOTAS, BOOLS)
    ]
    expected_input = [
        f"INPUT_BIND|{rev_ok}|{dig_ok}"
        for rev_ok, dig_ok in product(BOOLS, BOOLS)
    ]
    expected_all = expected_role + expected_seal + expected_settle + expected_multi + expected_input
    if len(rows) != len(expected_all):
        raise AssertionError(f"Expected {len(expected_all)} rows, got {len(rows)}")

    role_table: dict[tuple[bool, bool, str, str, bool], str] = {}
    seal_table: dict[tuple[bool, bool], str] = {}
    settle_table: dict[tuple[bool, bool, bool, bool], str] = {}
    multi_table: dict[tuple[str, str, bool], str] = {}
    input_table: dict[tuple[bool, bool], str] = {}

    for expected_key, line in zip(expected_all, rows, strict=True):
        key, sep, val = line.partition("=")
        if sep != "=" or key != expected_key:
            raise AssertionError(f"Unexpected policy row: {line}")
        parts = key.split("|")
        kind = parts[0]
        if kind == "ROLE":
            if val not in ADMITTED_ROLES:
                raise AssertionError(f"Unexpected admitted role: {line}")
            role_table[(parts[1] == "true", parts[2] == "true", parts[3], parts[4], parts[5] == "true")] = val
        elif kind == "SEAL":
            if val not in SEAL_ACTIONS:
                raise AssertionError(f"Unexpected seal action: {line}")
            seal_table[(parts[1] == "true", parts[2] == "true")] = val
        elif kind == "SETTLE":
            if val not in SETTLEMENTS:
                raise AssertionError(f"Unexpected settlement: {line}")
            settle_table[
                (parts[1] == "true", parts[2] == "true", parts[3] == "true", parts[4] == "true")
            ] = val
        elif kind == "MULTI_SETTLE":
            if val not in SETTLEMENTS:
                raise AssertionError(f"Unexpected multi settlement: {line}")
            multi_table[(parts[1], parts[2], parts[3] == "true")] = val
        elif kind == "INPUT_BIND":
            if val not in INPUT_DECISIONS:
                raise AssertionError(f"Unexpected input decision: {line}")
            input_table[(parts[1] == "true", parts[2] == "true")] = val
        else:
            raise AssertionError(f"Unexpected table tag: {line}")

    return role_table, seal_table, settle_table, multi_table, input_table


def render_python(
    role_table: dict[tuple[bool, bool, str, str, bool], str],
    seal_table: dict[tuple[bool, bool], str],
    settle_table: dict[tuple[bool, bool, bool, bool], str],
    multi_table: dict[tuple[str, str, bool], str],
    input_table: dict[tuple[bool, bool], str],
) -> str:
    role_entries = [f"    {key!r}: {val!r}," for key, val in role_table.items()]
    seal_entries = [f"    {key!r}: {val!r}," for key, val in seal_table.items()]
    settle_entries = [f"    {key!r}: {val!r}," for key, val in settle_table.items()]
    multi_entries = [f"    {key!r}: {val!r}," for key, val in multi_table.items()]
    input_entries = [f"    {key!r}: {val!r}," for key, val in input_table.items()]
    return "\n".join([
        '"""Generated by tools/harness_verification/product_delivery_check.py from ProductDelivery.lean."""',
        "from __future__ import annotations",
        "",
        "from collections.abc import Mapping",
        "from pathlib import PurePosixPath",
        "from types import MappingProxyType",
        "from typing import Any",
        "",
        'TABLE_SUFFIXES: frozenset[str] = frozenset({".csv", ".xlsx"})',
        "",
        "PUBLISH_ROLE_TABLE: Mapping[tuple[bool, bool, str, str, bool], str] = MappingProxyType({",
        *role_entries,
        "})",
        "",
        "SEAL_EVENT_TABLE: Mapping[tuple[bool, bool], str] = MappingProxyType({",
        *seal_entries,
        "})",
        "",
        "TABLE_SETTLEMENT_TABLE: Mapping[tuple[bool, bool, bool, bool], str] = MappingProxyType({",
        *settle_entries,
        "})",
        "",
        "MULTI_SLOT_SETTLEMENT_TABLE: Mapping[tuple[str, str, bool], str] = MappingProxyType({",
        *multi_entries,
        "})",
        "",
        "INPUT_BINDING_TABLE: Mapping[tuple[bool, bool], str] = MappingProxyType({",
        *input_entries,
        "})",
        "",
        "",
        "def admit_publish_role(",
        "    declared: bool,",
        "    scratch_path: bool,",
        "    source_status: str,",
        "    requested_role: str,",
        "    has_primary_already: bool,",
        ") -> str:",
        "    return PUBLISH_ROLE_TABLE.get(",
        "        (",
        "            bool(declared),",
        "            bool(scratch_path),",
        "            source_status,",
        "            requested_role,",
        "            bool(has_primary_already),",
        "        ),",
        '        "reject",',
        "    )",
        "",
        "",
        "def admit_seal_event(is_terminal: bool, already_sealed: bool) -> str:",
        '    return SEAL_EVENT_TABLE.get((bool(is_terminal), bool(already_sealed)), "noop")',
        "",
        "",
        "def settle_table_delivery(",
        "    requires_table: bool,",
        "    claims_file: bool,",
        "    has_verified_primary_table: bool,",
        "    has_verified_prior_reuse: bool,",
        ") -> str:",
        "    return TABLE_SETTLEMENT_TABLE.get(",
        "        (",
        "            bool(requires_table),",
        "            bool(claims_file),",
        "            bool(has_verified_primary_table),",
        "            bool(has_verified_prior_reuse),",
        "        ),",
        '        "limited",',
        "    )",
        "",
        "",
        "def _quota_tag(count: int) -> str:",
        "    if count <= 0:",
        '        return "zero"',
        "    if count == 1:",
        '        return "one"',
        '    return "two"',
        "",
        "",
        "def settle_multi_slot_delivery(",
        "    required_slots: int,",
        "    verified_distinct_slots: int,",
        "    distinct_digests: bool,",
        ") -> str:",
        "    if required_slots > 2 and verified_distinct_slots < required_slots:",
        '        return "limited"',
        "    return MULTI_SLOT_SETTLEMENT_TABLE.get(",
        "        (_quota_tag(required_slots), _quota_tag(verified_distinct_slots), bool(distinct_digests)),",
        '        "limited",',
        "    )",
        "",
        "",
        "def admit_input_binding(expected_rev_matches: bool, actual_digest_matches: bool) -> str:",
        '    return INPUT_BINDING_TABLE.get((bool(expected_rev_matches), bool(actual_digest_matches)), "reject")',
        "",
        "",
        "def select_unique_primary_index(",
        "    candidates: list[dict[str, Any]],",
        "    *,",
        "    requires_table_delivery: bool,",
        ") -> int | None:",
        '    """Select the unique primary candidate index by deterministic total order."""',
        "    if not candidates:",
        "        return None",
        "",
        "    def _sort_key(index_item: tuple[int, dict[str, Any]]) -> tuple[Any, ...]:",
        "        index, item = index_item",
        '        raw_path = item.get("path")',
        '        path = raw_path if isinstance(raw_path, str) else ""',
        '        raw_declared = item.get("declared_index")',
        "        declared_index = raw_declared if isinstance(raw_declared, int) and not isinstance(raw_declared, bool) else index",
        "        if requires_table_delivery:",
        "            suffix = PurePosixPath(path).suffix.lower()",
        "            is_table = suffix in TABLE_SUFFIXES",
        '            raw_size = item.get("size_bytes")',
        "            size_bytes = raw_size if isinstance(raw_size, int) and not isinstance(raw_size, bool) and raw_size > 0 else 0",
        "            is_nonempty_table = is_table and size_bytes > 0",
        "            tier = 0 if is_nonempty_table else (1 if is_table else 2)",
        "            return (tier, size_bytes if is_nonempty_table else 0, declared_index, path, index)",
        "        return (declared_index, path, index)",
        "",
        "    winner_index, _ = min(enumerate(candidates), key=_sort_key)",
        "    return winner_index",
        "",
    ])


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    lean, source = lean_binary(), checked_source(SPEC)
    output = subprocess.check_output([lean, "--run", str(SPEC)], text=True, timeout=60)
    rows = verify_proofs(output.splitlines(), "ProductDelivery", THEOREMS)
    role_table, seal_table, settle_table, multi_table, input_table = parse_rows(rows)
    reject_mutations(lean, source, FAULTS, "ProductDelivery")

    py_text = render_python(role_table, seal_table, settle_table, multi_table, input_table)
    if args.write:
        PY_POLICY.write_text(py_text, encoding="utf-8")
    if not PY_POLICY.exists() or PY_POLICY.read_text(encoding="utf-8") != py_text:
        raise AssertionError("Python product_delivery_policy.py differs from Lean")
    total = len(role_table) + len(seal_table) + len(settle_table) + len(multi_table) + len(input_table)
    print(f"Verified {len(THEOREMS)} ProductDelivery theorems, {len(FAULTS)} fault mutations, and {total} decisions.")


if __name__ == "__main__":
    main()
