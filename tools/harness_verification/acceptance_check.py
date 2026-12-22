"""Prove the coverage rules. Check the exact finite table and compare interval folds."""
from argparse import ArgumentParser
from itertools import product
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Acceptance.lean").resolve()
TARGET = SPEC.parents[2] / "packages/capability-agent-kernel/src/capability_agent/runtime/acceptance_policy.py"
PROOFS = {"completeIff", "noVacuousSuccess", "incompleteCoverage", "unresolvedRequirement", "missingBasis",
          "preserveQuestion", "preserveLimit", "reachCovered", "allPositions",
          "amendIff", "preservePlan", "noImplicitChoice", "directIff",
          "reportIff", "noImplicitReport", "noUnverifiedReport", "reportedOnly",
          "outputIff", "outputLimited", "waitForReceipt", "reviewStillOpen", "selectedReadComplete",
          "answeredIff", "unlinkedRemainsOpen", "pendingNeedsReview", "everyGapNamed", "noGapsAllowedOnSuccess"}
GUARD = "registered && covered && resolved && cited"
FAULTS = [
    ("unlinkedRemainsOpen", "if !linked then .unanswered", "if false then .unanswered"),
    ("pendingNeedsReview", "if pending then .review", "if false then .review"),
    ("answeredIff", "supported && verified", "supported"),
    ("answeredIff", "supported && verified", "verified"),
    ("everyGapNamed", "allowsGap complete (listed key)", "allowsGap complete true"),
    ("noGapsAllowedOnSuccess", "!complete && listed", "listed"),
    ("outputIff", "if direct closed verdict", "if direct true verdict"),
    ("outputLimited", "then .publish else .limited", "then .publish else .schedule"),
    ("outputIff", "then .publish else .limited", "then .publish else .publish"),
    ("waitForReceipt", "bound isolated current settled then", "bound isolated current true then"),
    ("reviewStillOpen", "if canReport requested bound", "if canReport true bound"),
    ("noVacuousSuccess", GUARD, "covered && resolved && cited"),
    ("incompleteCoverage", GUARD, "registered && resolved && cited"),
    ("missingBasis", GUARD, "registered && covered && resolved"),
    ("reachCovered", "lo ≤ cursor", "lo ≤ cursor + 1"),
    ("preservePlan", "!planned && current", "current"),
    ("noImplicitChoice", "settled && unique && edit", "settled && edit"),
    ("amendIff", "current && settled && unique", "current && unique"),
    ("directIff", "closed && decide", "decide"),
    ("noImplicitReport", "requested && authorized", "authorized"),
    ("reportIff", "authorized && isolated", "isolated"),
    ("reportIff", "isolated && current", "current"),
    ("reportIff", "isolated && current", "isolated"),
    ("noUnverifiedReport", "current && verified", "current"),
]


def policy(lean):
    run = subprocess.run([lean, "--run", str(SPEC)], capture_output=True, text=True, timeout=60)
    if run.returncode or run.stderr:
        raise AssertionError((run.stderr + run.stdout)[:2000])
    output = verify_proofs(run.stdout.splitlines(), "Acceptance", PROOFS)
    inputs = product(("complete", "limited", "needs_input"), *[("false", "true")] * 4)
    table = {}
    for (phase, *facts), line in zip(inputs, output[:48], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"complete", "reported", "limited", "needs_input"} or line != (
                f"Acceptance.Execution.{phase} {' '.join(facts)} Acceptance.Verdict.{tag}"):
            raise AssertionError(f"Unexpected verdict {line}")
        table[phase, *(fact == "true" for fact in facts)] = tag
    amend, direct = {}, {}
    for facts, line in zip(product(("false", "true"), repeat=5), output[48:80], strict=True):
        tag = line.split()[-1]
        if tag not in {"true", "false"} or line != f"{' '.join(facts)} {tag}":
            raise AssertionError(f"Unexpected amendment {line}")
        amend[tuple(value == "true" for value in facts)] = tag == "true"
    keys = product(("false", "true"), ("complete", "reported", "limited", "needs_input"))
    for (closed, verdict), line in zip(keys, output[80:88], strict=True):
        tag = line.split()[-1]
        if tag not in {"true", "false"} or line != f"{closed} Acceptance.Verdict.{verdict} {tag}":
            raise AssertionError(f"Unexpected direct reply {line}")
        direct[closed == "true", verdict] = tag == "true"
    report = {}
    for facts, line in zip(product(("false", "true"), repeat=5), output[88:120], strict=True):
        tag = line.split()[-1]
        if tag not in {"true", "false"} or line != f"{' '.join(facts)} {tag}":
            raise AssertionError(f"Unexpected selected report {line}")
        report[tuple(value == "true" for value in facts)] = tag == "true"
    read = {}
    cases = product(*[("false", "true")] * 6, ("complete", "reported", "limited", "needs_input"))
    for (*facts, verdict), line in zip(cases, output[120:376], strict=True):
        route = line.split(".")[-1]
        if route not in {"schedule", "publish", "limited"} or line != (
                f"{' '.join(facts)} Acceptance.Verdict.{verdict} Acceptance.Output.{route}"):
            raise AssertionError(f"Unexpected selected read {line}")
        if route != "schedule":
            read[*(flag == "true" for flag in facts), verdict] = route
    reviews, gaps = {}, {}
    for facts, line in zip(product(("false", "true"), repeat=4), output[376:392], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"unanswered", "review", "answered", "limited"} or line != (
                f"{' '.join(facts)} Acceptance.Review.{tag}"):
            raise AssertionError(f"Unexpected question verdict {line}")
        reviews[tuple(v == "true" for v in facts)] = "open" if tag == "unanswered" else tag
    for facts, line in zip(product(("false", "true"), repeat=2), output[392:396], strict=True):
        tag = line.split()[-1]
        if tag not in {"true", "false"} or line != f"{' '.join(facts)} {tag}":
            raise AssertionError(f"Unexpected gap decision {line}")
        gaps[tuple(v == "true" for v in facts)] = tag == "true"
    return table, amend, direct, report, read, reviews, gaps, output[396:]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the checked-in acceptance policy.")
    lean = lean_binary()
    table, amend, direct, report, read, reviews, gaps, cases = policy(lean)
    reject_mutations(lean, checked_source(SPEC), FAULTS, "Acceptance")
    header = '"""Generated by acceptance_check.py --write from Acceptance.lean."""\n\n'
    data = header + "# Execution, registered, covered, resolved, cited.\nVERDICTS = {\n" + "".join(
        f"    {key!r}: {tag!r},\n" for key, tag in table.items()) + "}\n"
    data += "\n# Existing plan, current inputs, settled predecessor, unique operation, explicit parameter.\nAMEND = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in amend.items()) + "}\n"
    data += "\n# Closed contract, verdict.\nDIRECT = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in direct.items()) + "}\n"
    data += "\n# Requested, authorized, isolated, current, verified.\nREPORT = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in report.items()) + "}\n"
    data += "\n# Requested, bound, isolated, current, settled, closed, verdict. Otherwise keep scheduling.\nOUTPUT = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in read.items()) + "}\n"
    data += "\n# Current finding, pending review, supported, verified sources.\nQUESTIONS = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in reviews.items()) + "}\n"
    data += "\n# Complete delivery, this gap listed.\nALLOWS_GAP = {\n"
    data += "".join(f"    {k!r}: {v!r},\n" for k, v in gaps.items()) + "}\n"
    if parser.parse_args().write:
        TARGET.write_text(data)
    if TARGET.read_text() != data:
        raise AssertionError("Run acceptance_check.py --write. The scope policy is stale.")
    from capability_agent.runtime.work_acceptance import reach
    for (a, b, c, d), line in zip(product(range(5), repeat=4), cases, strict=True):
        if line != f"{a} {b} {c} {d} {reach([(a,b), (c,d)])}":
            raise AssertionError(f"Interval fold mismatch {line}")
    print(f"Lean verified {len(PROOFS)} scope theorems. Checked {len(table)} verdicts, {len(amend)} amendments, "
          f"{len(direct)} direct replies, {len(report)} selected reports, 256 output routes, "
          f"{len(reviews)} question decisions, {len(gaps)} gap decisions and {len(cases)} interval pairs.")


if __name__ == "__main__":
    main()
