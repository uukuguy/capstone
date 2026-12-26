"""Check Lean proofs, then compare the executable specification to concrete Kernel guards."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from itertools import product
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from typing import Any

from capability_agent.runtime.work_graph import InvalidPlan, digest

SPEC = Path(__file__).with_name("Control.lean").resolve()
TARGET = SPEC.parents[2] / "packages/capability-agent-kernel/src/capability_agent/runtime/scheduling_policy.py"
VERSION = "4.36.0"
TOOLCHAIN = f"leanprover/lean4:v{VERSION}"
PROOFS = {"readyFirst", "modelBudget", "scheduleRefines", "parallelReads", "oneOwner",
          "preserves", "monotone", "trace", "staleIgnored", "unownedIgnored",
          "deliveredBasis", "terminalStable", "noOpenWork",
          "orderedRecovery", "boundedRecovery", "concurrentReceipt", "heldSchedule",
          "singlePlan", "preservedPlan", "progressResets"}
BITS = (False, True)


def lean_binary() -> str:
    """Resolve an already installed compiler. The verification gate never installs a toolchain."""
    lean = os.environ.get("LEAN4")
    if not lean and (elan := shutil.which("elan")):
        listing = subprocess.check_output([elan, "toolchain", "list"], text=True)
        if TOOLCHAIN in {s.split()[0] for s in listing.splitlines() if s}:
            lean = subprocess.check_output([elan, "which", "lean"], text=True,
                                           env={**os.environ, "ELAN_TOOLCHAIN": TOOLCHAIN}).strip()
    if not lean and not shutil.which("elan"):
        lean = shutil.which("lean")
    if not lean:
        raise SystemExit(f"Install {TOOLCHAIN} or set LEAN4 to the local Lean {VERSION} binary")
    version = subprocess.check_output([lean, "--version"], text=True, timeout=10)
    if not version.startswith(f"Lean (version {VERSION},"):
        raise SystemExit(f"Expected Lean {VERSION}. Got {version.strip()}")
    return lean


def nodes_with_reads(pending, ready) -> dict[str, dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {
        f"job{i}": dict(kind="read", request=f"req{i}", status="running") for i in range(pending)
    }
    if ready:
        nodes["next"] = dict(kind="read", status="planned", depends=[], after=[])
    return nodes


def schedules():
    from capability_agent.runtime import work_runtime

    # Unclaimed, occupied, permitted parallel read, or a read outside the permit.
    for args in product(range(4), BITS, range(3), (1, 2), range(3), (1, 2), range(4), (1, 2, 3), BITS, BITS):
        claimed, ready, pending, capacity, reads, max_reads, models, max_models, held, issue = args
        state: dict[str, Any] = dict(
            status="active", nodes=nodes_with_reads(pending, ready), read_count=reads, max_reads=max_reads,
            model_count=models, max_models=max_models, wake="instruction",
            claim={"request": "m"} if claimed else None, repair={"stage": "held"} if held else None)
        window = work_runtime._Review((), (), ("problem",) if issue else (), (), {})
        if claimed >= 2:
            continuing = {"next": digest(state["nodes"]["next"])} if ready and claimed == 2 else {}
            state.update(revision=1, binding={}, claim=dict(
                request="m", revision=1, permitted=True, dispatch_owner=digest({}), continuing=continuing))
        route = work_runtime._route(state, capacity, window, during="m" if claimed >= 2 else None)
        yield (0, *args), route["action"]


def deliveries():
    from capability_agent.runtime import work_contract, work_runtime

    # Include unbound, absent, stale, foreign, optional and explicitly withdrawn rules.
    for args in product((0, 1), (1, 2), BITS, BITS, (0, 1, 2), (1, 2), BITS, BITS, BITS, BITS, BITS, BITS):
        target, rev, required, withdrawn, source, edition, hard, ok, receipt, running, ready, other = args
        nodes = nodes_with_reads(int(running), ready)
        rule = dict(read=f"raw{target}" if target else None, revision=rev, required=required, withdrawn=withdrawn)
        nodes["need"] = dict(kind="commitment", status="invalidated" if withdrawn else "open",
                             version=1, host_requirement=rule)
        if other:
            nodes["goal"] = dict(kind="goal", status="open")
        if source:
            # Do not create a second, independently mandatory job when testing an optional rule.
            if hard and not (target == source and required and not withdrawn):
                continue
            row: dict[str, Any] = dict(kind="read", host_required=hard, status="ok" if ok else "error",
                                       revision=edition)
            if receipt:
                row["receipt"] = {"ref": "source"}
            nodes[f"raw{source}"] = row
        nodes = work_contract.reconcile(nodes)
        status = "withdrawn" if withdrawn else nodes["need"]["status"]
        try:
            work_runtime._answer(nodes, {"text": "Ready"})
        except InvalidPlan:
            allowed = False
        else:
            allowed = True
        yield (1, *args), f"{status} {str(allowed).lower()}"


def tickets():
    from capability_agent.runtime import work_journal, work_runtime

    for args in product((1, 2), (1, 2), (0, 1), BITS, (1, 2), (1, 2), (1, 2), BITS, BITS, BITS):
        rev, owner, claim, done, request, edition, issuer, revoked, permitted, unchanged = args
        node = dict(kind="read", status="ok", revision=rev)
        pending = dict(request=str(claim), revision=edition, permitted=permitted, withdrawn=revoked,
                       dispatch_owner=digest({"lease": issuer}), dispatch="send",
                       inputs={"read": digest(node) if unchanged else digest({})})
        state = dict(status="done" if done else "active", revision=rev, nodes={"read": node},
                     binding={"lease": owner}, claim=pending if claim else None, model_count=1,
                     action_contract=work_journal.ACTIONS)
        event = dict(control=work_journal.CONTROL, kind="decision",
                     patch={"claim": None}, details={"request": str(request)})
        try:
            work_runtime.Work._claimed(state, str(request), response=True)
        except InvalidPlan:
            accepted = False
        else:
            accepted = True
        try:
            work_journal.verify_transition(state, event)
        except InvalidPlan:
            replay = False
        else:
            replay = True
        if accepted != replay:
            raise AssertionError(f"Live and replay ticket guards disagree for {args}")
        yield (2, *args), str(accepted).lower()


def verify_proofs(lines: list[str], namespace="Control", proofs=PROOFS) -> list[str]:
    verified = set()
    for index, line in enumerate(lines):
        match = re.fullmatch(rf"'{namespace}\.(\w+)' (?:depends on axioms: \[([^]]+)\]|does not depend on any axioms)", line)
        if not match:
            if verified != proofs:
                raise AssertionError(f"Missing checked theorems {proofs - verified}. Output {line[:240]}")
            return lines[index:]
        name, dependencies = match.groups()
        unexpected = set(dependencies.split(", ") if dependencies else ()) - {"propext", "Classical.choice", "Quot.sound"}
        if unexpected or name not in proofs or name in verified:
            raise AssertionError(f"Invalid proof audit: {line}")
        verified.add(name)
    raise AssertionError("No conformance output")


def reject_mutations(lean: str, source: str, faults=None, namespace="Control"):
    # A guard that can be removed without invalidating its theorem is not a gate.
    faults = faults or [
        ("staleIgnored", "(s.revision == t.revision)", "true"),
        ("unownedIgnored", "(s.owner == t.owner)", "true"),
        ("deliveredBasis", "r.ok && r.present", "r.ok"),
        ("readyFirst", "else if executable w then .execute", "else if executable w then .model"),
        ("scheduleRefines", "issue = false ∨ left ≠ .more", "issue = false"),
        ("parallelReads", "if canRun then .execute else .wait", "if canRun then .model else .wait"),
        ("oneOwner", "| .occupied => .wait", "| .occupied => .model"),
        ("orderedRecovery", "| .clear => .correct", "| .clear => .replan"),
        ("boundedRecovery", "| .replan | .held => .held", "| .replan | .held => .correct"),
        ("concurrentReceipt", "if changed then .clear else", "if changed then .correct else"),
        ("heldSchedule", "else if held then (if pending then .wait else .limited)", "else if held then .limited"),
        ("singlePlan", "if planning && used then none", "if false then none"),
        ("preservedPlan", "some (used || planning)", "some planning"),
        ("progressResets", "if progress then some false", "if progress then some true"),
    ]
    with TemporaryDirectory() as tmp:
        spec = Path(tmp) / "Fault.lean"
        for theorem, guard, mutation in faults:
            if source.count(guard) != 1:
                raise AssertionError(f"Update the fault injection for {theorem}")
            spec.write_text(source.replace(guard, mutation))
            result = subprocess.run([lean, str(spec)], capture_output=True, text=True, timeout=30)
            output = result.stdout + result.stderr
            if result.returncode == 0 or not re.search(rf"'{namespace}\.{theorem}' .*sorryAx", output):
                raise AssertionError(f"Expected a failed {theorem} proof. Got {output[:1200]}")
    print(f"Lean rejected {len(faults)} guard mutations")


def checked_source(spec: Path) -> str:
    source = spec.read_text()
    if re.search(r"\b(sorry|admit|axiom|unsafe|native_decide|implemented_by)\b", source):
        raise AssertionError(f"Unapproved proof escape or custom axiom in {spec.name}")
    # The repository specs use one namespace per file and simple declaration
    # names. Catch a new lemma missing from both the audit and the Python list.
    declarations = Counter(re.findall(r"^\s*(?:theorem|lemma)\s+(\w+)", source, re.MULTILINE))
    audited = Counter(re.findall(r"^\s*#print\s+axioms\s+\w+\.(\w+)\s*$", source, re.MULTILINE))
    if not declarations or declarations != audited or any(n != 1 for n in audited.values()):
        raise AssertionError(f"Incomplete theorem audit in {spec.name}: "
                             f"missing {declarations - audited}, unexpected {audited - declarations}")
    return source


def schedule_table(values):
    """Extract exact finite input coordinates from the proved scheduler."""
    header = '"""Generated by lean_check.py --write from Control.lean."""\n\n'
    lines = [header, "from types import MappingProxyType\n\n",
             "# Mode, executable read, held repair, outstanding request, remaining model calls (capped at two).\n",
             "# Values select the next action without and with an issue ready for review.\n",
             "ROUTES = MappingProxyType({\n"]
    count = 0
    for mode, can, held, pending, budget in product(
            ("ordinary", "occupied", "parallel"), BITS, BITS, BITS, ("empty", "last", "more")):
        choices = []
        for issue in BITS:
            line = values[count]
            tag = line.split(".")[-1]
            facts = " ".join(str(b).lower() for b in (can, held, pending))
            expected = f"Control.Mode.{mode} {facts} Control.Budget.{budget} {str(issue).lower()} Control.Route.{tag}"
            if line != expected or tag not in {"wait", "execute", "limited", "model"}:
                raise AssertionError(f"Invalid Lean route {line}")
            choices.append(tag)
            count += 1
        key = mode, can, held, pending, ("empty", "last", "more").index(budget)
        lines.append(f"    {key!r}: {tuple(choices)!r},\n")
    lines.append("})\n\n# Previous repair stage and whether a concurrent observation changed the view.\n")
    lines.append("ON_REJECT = MappingProxyType({\n")
    stages = ("clear", "correct", "replan", "held")
    for stage, changed in product(stages, BITS):
        line = values[count]
        result = line.split(".")[-1]
        if result not in stages or line != f"Control.Repair.{stage} {str(changed).lower()} Control.Repair.{result}":
            raise AssertionError(f"Invalid Lean recovery {line}")
        lines.append(f"    {(stage, changed)!r}: {result!r},\n")
        count += 1
    lines.append("})\n\n# Prior plan, planning event, verified progress. None rejects the event.\n")
    lines.append("PLAN_STEP = MappingProxyType({\n")
    for key in product(BITS, repeat=3):
        line = values[count]
        inputs, _, tag = line.rpartition(" ")
        verdicts = {"block": None, "false": False, "true": True}
        if inputs != " ".join(str(v).lower() for v in key) or tag not in verdicts:
            raise AssertionError(f"Invalid Lean planning row {line}")
        lines.append(f"    {key!r}: {verdicts[tag]!r},\n")
        count += 1
    return "".join(lines) + "})\n", count


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the checked-in scheduler policy.")
    write = parser.parse_args().write
    lean = lean_binary()
    source = checked_source(SPEC)
    # Regeneration must also work when the old policy is absent or invalid.
    cases = [] if write else [*schedules(), *deliveries(), *tickets()]
    data = "".join(" ".join(str(int(v)) for v in vector) + "\n" for vector, _ in cases)
    checked = subprocess.run([lean, "--run", str(SPEC)], input=data, text=True, capture_output=True, timeout=60)
    if checked.returncode or checked.stderr:
        raise AssertionError((checked.stderr + checked.stdout)[:2000])
    values = verify_proofs(checked.stdout.splitlines())
    generated, routes = schedule_table(values)
    reject_mutations(lean, source)
    if write:
        TARGET.write_text(generated)
        print(f"Wrote {routes} scheduling decisions. Run this check again to load the generated policy.")
        return
    if not TARGET.is_file() or TARGET.read_text() != generated:
        raise AssertionError("Run lean_check.py --write. The scheduling policy is stale.")
    for (vector, runtime), formal in zip(cases, values[routes:], strict=True):
        if runtime != formal:
            raise AssertionError(f"Mismatch for {vector}. Kernel {runtime}, Lean {formal}")
    counts = Counter(vector[0] for vector, _ in cases)
    print(f"Lean {VERSION} verified {len(PROOFS)} theorems. Kernel matched {len(cases)} cases "
          f"({counts[0]} routes, {counts[1]} deliveries, {counts[2]} tickets).")
    print(f"Kernel schedule, rejection recovery and planning match all {routes} Lean decision entries.")


if __name__ == "__main__":
    main()
