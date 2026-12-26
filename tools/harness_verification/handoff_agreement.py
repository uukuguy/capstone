"""Compare per-section Reader decisions with the WorkTrace contract for the entire report."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from capstone_agent.reader_handoff import Product, handoff
from check import JAR_SHA256S
from trace_check import SPEC, tla


def cases():
    """For each section, vary the source and omit, accept or misplace its action."""
    for size in (1, 2, 3):
        positions = range(1, size + 1)
        for pending in (False, True):
            for choices in product(product((True, False), ("omit", "offer", "other")), repeat=size):
                shown, steps, decisions = [], set(), []
                for i, (same, selection) in enumerate(choices, 1):
                    source = i if same else 0
                    other = 2 if size == 1 else i % size + 1
                    action = {"omit": None, "offer": i, "other": other}[selection]
                    if action is not None:
                        steps.add((i, action))
                    shown.append((i, source, i))
                    decisions.append(handoff(
                        [Product(str(i), str(i), str(i))], [Product(str(i), str(source), str(i))],
                        pending, [str(i)], str(action) if action is not None else None))
                yield dict(selected=tuple((i, i, i) for i in positions), shown=tuple(shown), pending=pending,
                           offers={(i, i) for i in positions}, next=steps, accepted=all(decisions))


def compare_handoffs(jar):
    jar = Path(jar).resolve()
    if sha256(jar.read_bytes()).hexdigest() not in JAR_SHA256S:
        raise ValueError("Expected pinned TLC release")
    rows = tuple(cases())
    # For each length, all sources must match. Pending work needs every action.
    # With no pending work, each action can be omitted or offered.
    assert len(rows) == 516 and sum(1 for row in rows if row["accepted"] is True) == 17
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copy(SPEC, root)
        (root / "Agreement.tla").write_text(
            "---- MODULE Agreement ----\nEXTENDS WorkTrace\nCases == " + tla(rows) + "\n"
            'Choose == pos \\in 1..Len(Cases) /\\ fault = "OK" /\\ planUsed = FALSE\n'
            "Hold == UNCHANGED vars\nAgree == Handoff(Cases[pos]) = Cases[pos].accepted\n====\n")
        (root / "Agreement.cfg").write_text(
            "CONSTANTS Rows = 0\nClosed = FALSE\nManaged = FALSE\nINIT Choose\nNEXT Hold\nINVARIANT Agree\n")
        run = subprocess.run(["java", "-Xmx512m", "-cp", str(jar), "tlc2.TLC", "-workers", "1",
                              "-noGenerateSpecTE", "Agreement"], cwd=root, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=60)
        if (run.returncode or "No error has been found" not in run.stdout
                or f", {len(rows)} distinct states found" not in run.stdout):
            raise RuntimeError(run.stdout[-1400:])
    print("WorkTrace and the per-section Reader guard agree on 516 reports. 17 pass and 499 fail.")
