"""The local images install dependencies before volatile application source."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_native_image_includes_executor_fingerprint_sources():
    import ast
    import shlex
    from fnmatch import fnmatchcase

    package = 'packages/capstone-agent/src/capstone_agent/'
    tree = ast.parse((ROOT / package / 'general_pi_server.py').read_text())
    dependencies = next(
        [element.value for element in node.elts]
        for node in ast.walk(tree)
        if isinstance(node, ast.Tuple) and node.elts
        and all(isinstance(element, ast.Constant) and isinstance(element.value, str)
                for element in node.elts)
        and node.elts[0].value == 'general_pi_server.py'
    )
    copies = [shlex.split(step)[1:] for step in instructions(
        (ROOT / 'deploy/general-pi.Dockerfile').read_text()) if step.startswith('COPY ')]
    sources = [token for copy in copies for token in copy[:-1]]
    destinations = [copy[-1] for copy in copies]
    destinations.extend(copy[-1] + Path(source).name
                        for copy in copies if copy[-1].endswith('/')
                        for source in copy[:-1] if not source.startswith('--'))
    for dependency in dependencies:
        assert ('capstone_agent/' + dependency in destinations
                or any(fnmatchcase(package + dependency, source) for source in sources)), dependency

    # Follow application startup imports independently of both allowlists.
    # A missing source in both lists used to pass until the container started.
    shipped = {path.stem for pattern in sources if pattern.startswith(package) and pattern.endswith(".py")
               for path in ROOT.glob(pattern) if path.parent == ROOT / package and path.is_file()}
    expected = {Path(name).stem for name in dependencies if name.endswith(".py") and "/" not in name}
    assert "general_pi_server" in shipped
    for name in sorted(shipped):
        module = ast.parse((ROOT / package / (name + ".py")).read_text())
        for node in module.body:
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                needed = {node.module} if node.module else {item.name for item in node.names}
                assert needed <= shipped, f"{name} has missing startup imports {needed - shipped}"
    assert shipped == expected, f"Unversioned executor inputs {shipped - expected}"

    # Check the private Kernel closure, including lazy imports.
    kernel = "packages/capability-agent-kernel/src/capability_agent/runtime/"
    identity = next(value for node in ast.walk(tree) if isinstance(node, ast.Dict)
                    for key, value in zip(node.keys, node.values)
                    if isinstance(key, ast.Constant) and key.value == "executor_revision")
    included = {node.value.id for node in ast.walk(identity) if isinstance(node, ast.Attribute)
                and node.attr == "__file__" and isinstance(node.value, ast.Name)}
    assert {"work_runtime", "execution_queue"} <= included
    for name in included:
        assert kernel + name + ".py" in sources
        assert "capability_agent/runtime/" + name + ".py" in destinations
        module = ast.parse((ROOT / kernel / (name + ".py")).read_text())
        for node in ast.walk(module):
            if not isinstance(node, ast.ImportFrom) or node.level != 1:
                continue
            needed = {node.module} if node.module else {item.name for item in node.names}
            assert needed <= included, f"{name} has unversioned imports {needed - included}"


def instructions(dockerfile: str) -> list[str]:
    logical: list[str] = []
    buffer = ""
    for raw in dockerfile.splitlines():
        stripped = raw.strip()
        if not buffer and (not stripped or stripped.startswith("#")):
            continue
        buffer = f"{buffer} {stripped}".strip() if buffer else stripped
        if buffer.endswith("\\"):
            buffer = buffer[:-1].strip()
            continue
        logical.append(" ".join(buffer.split()))
        buffer = ""
    if buffer:
        logical.append(" ".join(buffer.split()))
    return logical


def index_of(steps: list[str], text: str) -> int:
    matches = [index for index, step in enumerate(steps) if text in step]
    assert matches, text
    return matches[0]


def test_backend_installs_dependencies_pi_and_models_before_source():
    steps = instructions((ROOT / "Dockerfile").read_text())
    volatile = index_of(steps, "COPY packages/ packages/")
    earlier = steps[:volatile]
    assert any("uv sync" in step and "--frozen" in step and "--no-install-project" in step for step in earlier)
    assert any("npm ci --prefix packages/pi-capability-tools" in step for step in earlier)
    assert not any("packages/pi-grid-tools" in step for step in steps)
    assert "packages/pi-grid-tools" in (ROOT / ".dockerignore").read_text().splitlines()
    assert any("python deploy/install_pinned_pi.py" in step for step in earlier)
    managed = earlier[index_of(earlier, '-m capstone_agent.resource_installation')]
    assert managed.startswith('RUN --mount=type=cache,id=capstone-python-downloads,target=/root/.cache/uv ')
    assert any("COPY deploy/local-model-assets/ /opt/capstone-models/" in step for step in earlier)
    assert any("pypsa_model_authority.model_library install --all" in step for step in earlier)
    assert all("COPY packages/ packages/" not in step for step in earlier)


def test_native_image_keeps_headroom_below_container_layer_limit():
    steps = instructions((ROOT / 'deploy/general-pi.Dockerfile').read_text())
    start = max(i for i, step in enumerate(steps) if step.startswith('FROM '))
    layers = [step for step in steps[start + 1:] if step.startswith(('COPY ', 'ADD ', 'RUN '))]
    assert len(layers) <= 32, 'Group runtime inputs by responsibility instead of adding per-file layers'


def test_native_image_checks_public_assets_under_an_unprivileged_task_uid():
    steps = instructions((ROOT / "deploy/general-pi.Dockerfile").read_text())
    public = index_of(steps, "chmod -R u=rwX,go=rX capstone_agent/resources")
    assert index_of(steps, "capstone_agent/resources/subagents/") < public
    check = steps[public]
    assert "os.setgroups([]); os.setgid(10000); os.setuid(10000)" in check
    assert check.index("os.setuid(10000)") < check.index("from capstone_agent.bounded_mcp import main")
    assert check.index("os.setuid(10000)") < check.index("general-sdk.mjs")
    assert index_of(steps, "chmod 0644 tools/native_presentation_template.py") < public


def test_native_scientific_install_precedes_volatile_source_and_backend_image():
    steps = instructions((ROOT / "deploy/general-pi.Dockerfile").read_text())
    scientific = index_of(steps, "uv pip install --system --require-hashes --only-binary :all: -r configs/runtime/native-analysis.lock.txt")
    smoke = index_of(steps, "python tools/native_analysis_smoke.py")
    runtime = index_of(steps, "runtime/work_runtime.py")
    assert smoke < runtime and "runtime/work_reference.py" in steps[runtime]
    backend_runtime = index_of(steps, "COPY --from=managed-runtime")
    report = index_of(steps, "/usr/local/bin/capstone-report")
    typescript = index_of(steps, "/opt/pi/node_modules/tsx/dist/cli.mjs /usr/local/bin/tsx")
    executor = index_of(steps, "packages/capstone-agent/src/capstone_agent/general_pi_executor.py")
    guidance = index_of(steps, "packages/capstone-agent/src/capstone_agent/resources/research-guidance.mjs")
    assert scientific < backend_runtime < typescript < report < smoke < executor
    assert scientific < guidance


def test_native_image_includes_every_published_shared_planning_resource():
    from fnmatch import fnmatchcase
    import shlex
    steps = instructions((ROOT / 'deploy/general-pi.Dockerfile').read_text())
    sources = [token for step in steps if step.startswith('COPY ')
               for token in shlex.split(step)[1:-1]]
    resources = ROOT / 'packages/capstone-agent/src/capstone_agent/resources'
    selected = [*resources.glob('task-planning-policy-*.md'), *resources.glob('graph-work-policy-*.json'), resources / 'task-goal-state.mjs', resources / 'task-node-return.mjs', resources / 'research-context-window.mjs', resources / 'tool-result-context.mjs']
    for resource in selected:
        # The runtime tree is flattened. Copy canonical files so staging a
        # symlink cannot leave a dangling input to the executor fingerprint.
        assert any(fnmatchcase(resource.resolve(strict=True).relative_to(ROOT).as_posix(), pattern)
                   for pattern in sources), resource.name


def test_native_image_ships_observation_recovery_dependency():
    steps = instructions((ROOT / 'deploy/general-pi.Dockerfile').read_text())
    assert any('packages/capstone-agent/src/capstone_agent/resources/observation-read-budget.mjs'
               in step for step in steps if step.startswith('COPY '))


def test_pinned_pi_loader_reads_the_shipped_lock_and_installer():
    probe = ROOT / "deploy/install_pinned_pi.py"
    result = subprocess.run(
        [sys.executable, "-c", """
import importlib.util, inspect, json, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("install_pinned_pi", root / "deploy/install_pinned_pi.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
installer, lock_cls = module.load_pi_installer(root)
raw = json.loads((root / "configs/runtime/pi-runtime.lock.json").read_text())
lock = lock_cls.load(root / "configs/runtime/pi-runtime.lock.json")
if lock.package_version != raw["package"]["version"] or lock.commit != raw["source"]["commit"]:
    raise SystemExit("lock mismatch")
found = Path(inspect.getfile(installer)).resolve()
expected = (root / "packages/capability-agent-kernel/src/capability_agent/runtime/installer.py").resolve()
if found != expected:
    raise SystemExit(f"installer path mismatch: {found}")
print("ok")
""", str(ROOT)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
    assert probe.is_file()


def test_local_rebuild_handles_empty_build_options_with_nounset():
    script = (ROOT / 'deploy/rebuild_local.sh').read_text()
    commands = [line for line in script.splitlines() if line.startswith('build_args=(')
                or line.lstrip().startswith('build_args=(build --pull')]
    assert len(commands) == 2
    native = next(line for line in script.splitlines()
                  if line.startswith('"${build_environment[@]}"') and line.endswith('general-pi'))
    probe = '\n'.join(['set -Eu', 'build_options=()', 'build_environment=(env)',
                       'compose=(printf "%s\\n")', *commands,
                       'printf "%s\\n" "${build_args[@]}"', native])
    result = subprocess.run(['/bin/bash', '-c', probe], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        'build', '--pull', 'api', 'worker', 'worker-pypsa', 'worker-native',
        'objects-init', 'build', 'general-pi']
