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


def check(jar, directory, fault, expected):
    config = (HERE / "Harness.cfg").read_text().replace('"none"', json.dumps(fault))
    (directory / "Harness.cfg").write_text(config)
    trace = directory / f"{fault}.json"
    run = subprocess.run([
        "java", "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(jar), "tlc2.TLC",
        "-workers", "1", "-noGenerateSpecTE", "-dumpTrace", "json", trace.name, "Harness",
    ], cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    if expected is None:
        if run.returncode or "No error has been found" not in run.stdout:
            raise RuntimeError(run.stdout)
        print(next(line for line in reversed(run.stdout.splitlines()) if "states generated," in line))
        return
    if run.returncode not in (12, 13) or f" {expected} is violated." not in run.stdout:
        raise RuntimeError(run.stdout)
    states = [state for _, state in json.loads(trace.read_text())["counterexample"]["state"]]
    print(f"{fault} detected by {expected} in {len(states)-1} transitions")
    return states


def main():
    jar = Path(sys.argv[1]).resolve()
    if hashlib.sha256(jar.read_bytes()).hexdigest() != JAR_SHA256:
        raise ValueError("Expected the pinned tla2tools.jar release")
    with TemporaryDirectory() as name:
        directory = Path(name)
        shutil.copy(HERE / "Harness.tla", directory)
        check(jar, directory, "none", None)
        traces = {fault: check(jar, directory, fault, prop) for fault, prop in FAULTS.items()}
    from replay import compare
    compare(traces)


if __name__ == "__main__":
    main()
