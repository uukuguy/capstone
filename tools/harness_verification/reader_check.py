"""Build both delivery tables from the same proof-checked Lean program."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Reader.lean").resolve()
PACKAGES = SPEC.parents[2] / "packages"
SERVER = PACKAGES / "capstone-agent/src/capstone_agent/reader_policy.py"
CLIENT = PACKAGES / "capstone-app/src/readerPolicy.generated.json"
PROOFS = {"noObjectFallback", "failureHidden", "protocolSeparated", "fragmentHidden",
          "checkedDataOnly", "rawIndependent", "rejectedHasNoBriefOrSuccess", "noCompletionUpgrade"}
FAULTS = [
    ("failureHidden", "| _, _ => .reject", "| _, _ => .text"),
    ("fragmentHidden", "if pending then .reject else .data", ".data"),
    ("rawIndependent", "⟨extracted, brief, finished⟩", "⟨raw, brief, finished⟩"),
    ("rejectedHasNoBriefOrSuccess", "| .reject => ⟨notice, none, false⟩", "| .reject => ⟨notice, brief, finished⟩"),
]


def routes(lean):
    run = subprocess.run([lean, "--run", str(SPEC)], capture_output=True, text=True, timeout=60)
    if run.returncode or run.stderr:
        raise AssertionError((run.stderr + run.stdout)[:2000])
    values = verify_proofs(run.stdout.splitlines(), "Reader", PROOFS)
    table = {}
    inputs = product(("false", "true"), ("prose", "structured", "internal", "invalid"),
                     ("untouched", "data", "extracted", "failed"))
    for (pending, shape, decoded), line in zip(inputs, values, strict=True):
        channel = line.split()[4]
        visible = "false" if channel == "reject" else "true"
        if channel not in ("text", "data", "projected", "reject") or line != (
            f"{pending} Reader.Shape.{shape} Reader.Decode.{decoded} Reader.Channel.{channel}"
            f" {channel} {visible} {visible}"
        ):
            raise AssertionError(f"Unexpected publication {line}")
        stage = "pending" if pending == "true" else "final"
        table[f"{stage}|{shape}|{decoded}"] = channel
    return table


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate both checked-in tables.")
    args = parser.parse_args()
    lean = lean_binary()
    source = checked_source(SPEC)
    table = routes(lean)
    reject_mutations(lean, source, FAULTS, "Reader")
    data = json.dumps(table, indent=4) + "\n"
    py = '"""Generated from Reader.lean by reader_check.py --write."""\n\nROUTES = ' + data
    for path, body in ((CLIENT, data), (SERVER, py)):
        if args.write:
            path.write_text(body)
        if path.read_text() != body:
            raise AssertionError(f"Stale delivery policy {path.name}. Run reader_check.py --write.")
    print(f"Lean verified {len(PROOFS)} publication theorems. Server and App match all {len(table)} routes.")


if __name__ == "__main__":
    main()
