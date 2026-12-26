"""Check the header decision table against its Lean specification."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Version.lean").resolve()
TABLE = SPEC.parents[2] / "packages/capstone-app/src/versionPolicy.generated.json"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    lean, source = lean_binary(), checked_source(SPEC)
    output = subprocess.check_output([lean, "--run", str(SPEC)], text=True, timeout=45)
    rows = verify_proofs(output.splitlines(), "Version", {"exact", "visible", "available", "visibleRevision", "availableRevision"})
    table = {}
    for flags, line in zip(product(("false", "true"), repeat=4), rows, strict=True):
        state = line.split(".")[-1]
        if state not in ("pending", "changed", "mixed", "verified") or line != " ".join(flags) + " Version.State." + state:
            raise AssertionError("Unexpected version policy")
        table["|".join(flags)] = state
    reject_mutations(lean, source, [
        ("exact", "if dirty then", "if false then"),
        ("exact", "if !known then", "if false then"),
        ("exact", "services && app", "app"),
        ("exact", "services && app", "services"),
        ("visible", "then some (abbreviate 9)", "then some (abbreviate 12)"),
    ], "Version")
    text = json.dumps(table, indent=2) + "\n"
    if args.write:
        TABLE.write_text(text)
    if TABLE.read_text() != text:
        raise AssertionError("The App version policy differs from Lean")
    print("Verified five version properties and all 16 display decisions.")


if __name__ == "__main__":
    main()
