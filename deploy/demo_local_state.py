"""Validate local-demo runtime identity and restore operator-selected defaults."""

import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen


def verify_build(build, revision, requires_environment):
    """New App receipts distinguish component source from repository HEAD."""
    repository_revision = build.get("repositoryRevision", build.get("revision"))
    environment = build.get("environment")
    return (
        repository_revision == revision
        and build.get("dirty") is False
        and (environment == "local-demo" or ("environment" not in build and not requires_environment))
    )


def restore_pins(path, env_path, origin):
    pins = json.loads(path.read_text())
    if not isinstance(pins, list) or any(not isinstance(pin, str) or not pin for pin in pins):
        raise ValueError("demo pin defaults must be a JSON array of Thread IDs")
    if not pins:
        return
    token = next(
        line.partition("=")[2].strip().strip("\"'")
        for line in env_path.read_text().splitlines()
        if line.startswith("CAPSTONE_OPERATOR_TOKEN=")
    )
    request = Request(
        origin + "/api/v1/workspace/session-pins",
        method="PUT",
        data=json.dumps({"import": pins}).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        if json.load(response).get("schema") != "capstone-session-pins/1":
            raise ValueError("invalid demo pin import receipt")


if __name__ == "__main__":
    revision, checkout, pin_file, env_file = sys.argv[1:]
    requires_environment = (Path(checkout) / "packages/capstone-app/src/appBuild.ts").is_file()
    if not verify_build(json.load(sys.stdin), revision, requires_environment):
        raise SystemExit("local demo: App source differs from the selected clean checkout")
    if pin_file:
        restore_pins(Path(pin_file), Path(env_file), "http://127.0.0.1:18767")
