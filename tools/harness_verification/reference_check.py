"""Audit the reference resolver. Extract the complete finite decision and effect tables."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Reference.lean").resolve()
TARGET = SPEC.parents[2] / "packages/capability-agent-kernel/src/capability_agent/runtime/reference_policy.py"
PROOFS = {
    "savedIff", "evaluateIff", "recallNeverRecomputes", "mustReuse", "staleBlocked", "revokedBlocked",
    "ambiguousBlocked", "noRediscovery", "lookupOnly", "refreshReadsSource", "retainIff", "boundedChain",
    "comparisonSettled", "canCompareDifferent", "oneRefresh", "lookupPreservesRefresh", "oneLookup",
    "replacementSelected", "replacementOffered", "changedInputRequiresRun",
    "needsChoice", "carryIff", "independentIff", "ordinaryIff",
    "attemptIff", "noReplay", "cappedAttempts",
    "resumeSelected", "resumeOffered", "resumeNeedsSelection", "resumeBounded",
    "exitOfferIff", "noCancelledOffer",
}
GUARD = "allowed && current && unique"
FAULTS = [
    ("noCancelledOffer", "allowed && system && fenced", "allowed && fenced"),
    ("exitOfferIff", "same && allowed && system", "allowed && system"),
    ("exitOfferIff", "same && allowed && system", "same && system"),
    ("exitOfferIff", "system && fenced && idle", "system && idle"),
    ("exitOfferIff", "fenced && idle && observed", "fenced && observed"),
    ("exitOfferIff", "fenced && idle && observed", "fenced && idle"),
    ("resumeSelected", "replaceSource a (retain d s u p) c one x", "replaceSource a (retain d s u p) c one true"),
    ("resumeOffered", "replaceSource a (retain d s u p) c one x", "replaceSource a (retain d s u true) c one x"),
    ("resumeSelected", "replaceSource a (retain d s u p) c one x", "replaceSource a (retain d s true p) c one x"),
    ("resumeOffered", "replaceSource a (retain d s u p) c one x", "replaceSource a (retain 0 s u p) c one x"),
    ("attemptIff", "decide (n = 1) && failed && retry", "decide (n = 1) && retry"),
    ("attemptIff", "decide (n = 1) && failed && retry", "decide (n = 1) && failed"),
    ("attemptIff", "decide (n = 1) && failed", "decide (n ≥ 1) && failed"),
    ("attemptIff", "decide (n = 0) ||", "false ||"),
    ("revokedBlocked", GUARD, "current && unique"),
    ("staleBlocked", GUARD, "allowed && unique"),
    ("ambiguousBlocked", GUARD, "allowed && current"),
    ("savedIff", ".calculate => if exactResult then .saved", ".calculate => if exactResult then .evaluate"),
    ("evaluateIff", ".recall => if exactResult then .saved else .blocked", ".recall => if exactResult then .saved else .evaluate"),
    ("refreshReadsSource", ".refresh => .evaluate", ".refresh => .saved"),
    ("noRediscovery", ".evaluate => [.bind, .run]", ".evaluate => [.preview, .bind, .run]"),
    ("noRediscovery", ".saved => [.lookup]", ".saved => [.model, .lookup]"),
    ("retainIff", "settled && unchanged && passive", "settled && unchanged"),
    ("retainIff", "decide (depth < 8)", "decide (depth ≤ 8)"),
    ("comparisonSettled", "seen || (repeated && equal)", "seen"),
    ("canCompareDifferent", "(repeated && equal)", "repeated"),
    ("oneRefresh", "then !repeated else", "then true else"),
    ("oneLookup", "seen || (repeated && equal)", "repeated && equal"),
    ("replacementSelected", "if selected then .evaluate else .offer", "if selected then .evaluate else .evaluate"),
    ("replacementOffered", "authorized && settled && compatible && single", "authorized && compatible && single"),
    ("changedInputRequiresRun", ".calculate => if exactResult then .saved else .evaluate", ".calculate => .saved"),
    ("needsChoice", "else if independent && opened && !selected then .independent\n  else .blocked",
     "else if independent && opened && !selected then .independent\n  else .ordinary"),
    ("carryIff", "selected && !independent then .carried", "selected && !independent && !opened then .carried"),
    ("independentIff", "independent && opened && !selected", "independent && !selected"),
    ("ordinaryIff", "if selected || independent then .blocked", "if selected then .blocked"),
]
FLAGS = (False, True)


def emit(lean):
    run = subprocess.run([lean, "--run", str(SPEC)], capture_output=True, text=True, timeout=60)
    if run.returncode or run.stderr:
        raise AssertionError((run.stderr + run.stdout)[:2000])
    output = verify_proofs(run.stdout.splitlines(), "Reference", PROOFS)
    routes, effects, retention = {}, {}, set()
    route_names = ("blocked", "saved", "evaluate")
    for key, line in zip(product(("recall", "calculate", "refresh"), *[FLAGS] * 4), output[:48], strict=True):
        intent, *facts = key
        flags = " ".join(str(x).lower() for x in facts)
        tag = line.split(".")[-1]
        if tag not in route_names or line != f"Reference.Request.{intent} {flags} Reference.Route.{tag}":
            raise AssertionError(f"Unexpected route {line}")
        routes[key] = tag
    for route, line in zip(route_names, output[48:51], strict=True):
        prefix = f"Reference.Route.{route} ["
        sequence = tuple(v.rsplit(".", 1)[-1] for v in line[len(prefix):-1].split(", ") if v)
        if any(v not in ("lookup", "bind", "run") for v in sequence) or line != (
                prefix + ", ".join("Reference.Effect." + v for v in sequence) + "]"):
            raise AssertionError(f"Unexpected effect trace {line}")
        effects[route] = sequence
    for key, line in zip(product(range(9), *[FLAGS] * 3), output[51:123], strict=True):
        expected = " ".join(str(x).lower() for x in key)
        if line not in {expected + " true", expected + " false"}:
            raise AssertionError(f"Unexpected retained reference {line}")
        if line.endswith(" true"):
            retention.add(key)
    selectable = set()
    for case, line in zip(product(FLAGS, repeat=4), output[123:139], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        if line not in {expected + " true", expected + " false"}:
            raise AssertionError(f"Unexpected selection availability {line}")
        if line.endswith(" true"):
            selectable.add(case)
    replacement = {}
    for case, line in zip(product(FLAGS, repeat=5), output[139:171], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        value = line.split(".")[-1]
        if value not in {"blocked", "offer", "evaluate"} or line != f"{expected} Reference.Replacement.{value}":
            raise AssertionError(f"Invalid changed-source decision {line}")
        if value != "blocked":
            replacement[case] = value
    choices = {}
    for case, line in zip(product(FLAGS, repeat=4), output[171:187], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        value = line.split(".")[-1]
        if value not in {"blocked", "ordinary", "carried", "independent"} or line != f"{expected} Reference.ScopeUse.{value}":
            raise AssertionError(f"Invalid scope choice {line}")
        if value != "blocked":
            choices[case] = value
    attempts = set()
    for case, line in zip(product(range(3), FLAGS, FLAGS), output[187:199], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        if line not in {expected + " true", expected + " false"}:
            raise AssertionError(f"Unexpected attempt permission {line}")
        if line.endswith(" true"):
            attempts.add(case)
    resumes = {}
    for case, line in zip(product(range(9), *[FLAGS] * 7), output[199:-64], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        value = line.split(".")[-1]
        if value not in {"blocked", "offer", "evaluate"} or line != f"{expected} Reference.Replacement.{value}":
            raise AssertionError(f"Invalid resume route {line}")
        if value != "blocked":
            resumes[case] = value
    recovered = set()
    for case, line in zip(product(FLAGS, repeat=6), output[-64:], strict=True):
        expected = " ".join(str(x).lower() for x in case)
        if line not in {expected + " true", expected + " false"}:
            raise AssertionError(f"Unexpected exit decision {line}")
        if line.endswith(" true"):
            recovered.add(case)
    data = '"""Generated by reference_check.py --write from Reference.lean."""\n\n'
    for name, rows in (("ROUTES", routes), ("EFFECTS", effects), ("REPLACEMENT", replacement),
                       ("CHOICES", choices), ("RESUME", resumes)):
        data += name + " = {\n" + "".join(f"    {k!r}: {v!r},\n" for k, v in rows.items()) + "}\n\n"
    data += "RETAIN = frozenset({\n" + "".join(f"    {k!r},\n" for k in sorted(retention)) + "})\n"
    data += "\nSELECT = frozenset({\n" + "".join(f"    {k!r},\n" for k in sorted(selectable)) + "})\n"
    data += "\nATTEMPT = frozenset({\n" + "".join(f"    {k!r},\n" for k in sorted(attempts)) + "})\n"
    data += "\nRECOVER = frozenset({\n" + "".join(f"    {k!r},\n" for k in sorted(recovered)) + "})\n"
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the checked-in reference policy.")
    lean = lean_binary()
    source = checked_source(SPEC)
    data = emit(lean)
    reject_mutations(lean, source, FAULTS, "Reference")
    if parser.parse_args().write:
        TARGET.write_text(data)
    if TARGET.read_text() != data:
        raise AssertionError("Run reference_check.py --write. Reference tables differ from the proof.")
    print(f"Lean verified {len(PROOFS)} reference theorems, 48 routes, 3 effect traces, 72 retention, "
          "16 repeat-selection, 32 source-replacement, 16 scope choices, 12 attempts, 1152 resume and 64 exit decisions.")


if __name__ == "__main__":
    main()
