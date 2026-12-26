"""Incremental Linux/amd64 image builder and isolated preflight runner for 192.168.72.66."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time


BACKEND_CUT_MARKER = '# Volatile application source.'
NATIVE_CUT_MARKER = '# Frequently changed application modules:'
DEFAULT_HOST = 'root@192.168.72.66'
DEFAULT_REMOTE_BASE = '/data/capstone-dky3-shared'

STATIC_DEPENDENCY_PATHS = frozenset({
    'Dockerfile',
    'deploy/general-pi.Dockerfile',
    'configs/runtime/pi-runtime.lock.json',
    'configs/runtime/power-samples.lock.json',
    'configs/runtime/native-analysis.lock.txt',
    'configs/runtime/native-analysis.json',
    'packages/pi-capability-tools/package.json',
    'packages/pi-capability-tools/package-lock.json',
})

NATIVE_TRIGGER_PREFIXES = (
    'packages/capstone-agent/src/capstone_agent/',
    'packages/capability-agent-kernel/src/capability_agent/runtime/',
    'packages/enterprise-research-domain-pack/src/enterprise_research/',
    'packages/pi-capability-tools/src/',
    'configs/runtime/',
    'configs/llm-providers.json',
)

NATIVE_PREFLIGHT_SCRIPT = r"""#!/usr/bin/env bash
set -euo pipefail
image=$1
name="capstone-dky3-inc-preflight-${RANDOM}-$$"

cleanup() {
    docker rm -f "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run -d --name "$name" --platform linux/amd64 --network none --init \
    --read-only --cap-drop ALL --cap-add SETUID --cap-add SETGID --cap-add CHOWN \
    --cap-add DAC_OVERRIDE --cap-add KILL --cap-add NET_ADMIN --security-opt no-new-privileges \
    --tmpfs /tmp:rw,noexec,nosuid --tmpfs /var/lib/general-pi/tasks:rw,nosuid,mode=0711 \
    --tmpfs /var/lib/general-pi/profiles:rw --tmpfs /var/lib/general-pi/receipts:rw \
    --tmpfs /var/lib/general-pi/inputs:rw --tmpfs /var/lib/general-pi/managed-resources:rw \
    --tmpfs /opt/general/.grid-agent/runtime:rw \
    -e CAPSTONE_DEPLOYMENT_STAGE=local -e CAPSTONE_WORKBENCH_PRESET=intranet \
    -e CAPSTONE_RESOURCE_PERMISSION_PROFILE=intranet \
    -e CAPSTONE_GENERAL_CONTROL_TOKEN=diagnostic.synthetic.local \
    -e CAPSTONE_OPERATOR_TOKEN=diagnostic.synthetic.local \
    "$image" /bin/sh -ec 'nft add table inet capstone_tasks; exec python -m capstone_agent.general_pi_resource_seed' >/dev/null

for _ in $(seq 1 20); do
    if [[ $(docker inspect -f '{{.State.Status}}' "$name") != running ]]; then
        docker logs --tail 25 "$name" >&2
        exit 1
    fi
    if docker exec "$name" python -c 'import json; from urllib.request import urlopen; data=json.load(urlopen("http://127.0.0.1:8790/health/ready",timeout=2)); assert data["status"] == "ready"; print(data["status"])' 2>/dev/null; then
        docker exec -u 10000:10000 "$name" test -r /opt/general/capstone_agent/resources/general-sdk.mjs
        printf 'Isolated deployment readiness passed: %s\n' "$image"
        exit 0
    fi
    sleep 2
done
docker logs --tail 25 "$name" >&2
exit 1
"""


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    base_rev: str
    target_rev: str
    changed_files: list[str]
    deleted_files: list[str]
    dependency_changes: list[str]
    app_changed: bool
    backend_changed: bool
    native_changed: bool


def _git(repo_root: Path, *args: str) -> str:
    return subprocess.check_output(
        ['git', '-C', str(repo_root), *args],
        text=True,
        stderr=subprocess.PIPE,
        timeout=30,
    ).strip()


def _extract_copy_sources(prefix_text: str) -> set[str]:
    joined = prefix_text.replace('\\\n', ' ')
    sources: set[str] = set()
    for raw_line in joined.splitlines():
        line = raw_line.strip()
        if not line.startswith('COPY ') or line.startswith('COPY --from='):
            continue
        tokens = [tok for tok in shlex.split(line)[1:-1] if not tok.startswith('--')]
        for token in tokens:
            sources.add(token.rstrip('/'))
    return sources


def parse_dependency_inputs(repo_root: Path, rev: str) -> tuple[set[str], set[str]]:
    """Return exact dependency files and directory prefixes declared before app-source layers."""
    dockerfile_text = _git(repo_root, 'show', f'{rev}:Dockerfile')
    native_text = _git(repo_root, 'show', f'{rev}:deploy/general-pi.Dockerfile')
    if BACKEND_CUT_MARKER not in dockerfile_text:
        raise ValueError(f'Missing {BACKEND_CUT_MARKER!r} in {rev}:Dockerfile')
    if NATIVE_CUT_MARKER not in native_text:
        raise ValueError(f'Missing {NATIVE_CUT_MARKER!r} in {rev}:deploy/general-pi.Dockerfile')

    backend_prefix = dockerfile_text.split(BACKEND_CUT_MARKER, 1)[0]
    native_prefix = native_text.split(NATIVE_CUT_MARKER, 1)[0]

    exact_files = set(STATIC_DEPENDENCY_PATHS)
    dir_prefixes: set[str] = set()
    for token in _extract_copy_sources(backend_prefix) | _extract_copy_sources(native_prefix):
        if token.endswith('/pyproject.toml') or token.endswith('/uv.lock') or token.endswith('/package-lock.json') or token.endswith('/package.json'):
            exact_files.add(token)
        elif token.endswith('.py') or token.endswith('.json') or token.endswith('.txt') or token.endswith('.md'):
            exact_files.add(token)
        elif any(ch in token for ch in '*?[]'):
            dir_prefixes.add(token.split('*', 1)[0])
        else:
            dir_prefixes.add(token + '/')
    return exact_files, dir_prefixes


def _matches_dependency_input(path: str, exact_files: set[str], dir_prefixes: set[str]) -> bool:
    if path in exact_files:
        return True
    if path.startswith('packages/') and (path.endswith('/pyproject.toml') or path.endswith('/uv.lock')):
        return True
    return any(path.startswith(prefix) for prefix in dir_prefixes)


def native_source_copy_update(before: str, after: str) -> bool:
    """Accept only source additions and the replayable move of the kernel COPY.

    Match the existing, explicit allowlists. Leave all other instructions intact,
    including dependency installation, command order, stage and mount options.
    """
    kernel, app = NATIVE_TRIGGER_PREFIXES[1], NATIVE_TRIGGER_PREFIXES[0]
    groups = ((kernel, 'execution_queue.py', 'capability_agent/runtime/'),
              (app, '__init__.py', 'capstone_agent/'))

    def normal(text: str, *, target: bool) -> tuple[list[str], list[list[str]]]:
        # Keep non-COPY lines byte-for-byte. Neither shell nor JSON forms are
        # permitted for the module lists, and the old wildcard cannot expand.
        lines = [line for line in re.split(r'(?<!\\)\n', text) if line]
        marker, = [i for i, line in enumerate(lines) if line.startswith(NATIVE_CUT_MARKER)]
        modules = []
        for root, first, dest in groups:
            pos, = [i for i, line in enumerate(lines) if line.startswith(f'COPY {root}{first} ')]
            parts = lines[pos].replace('\\\n', ' ').split()
            names = parts[1:-1]
            if (parts[-1] != dest or len(names) != len(set(names)) or
                    any(not re.fullmatch(re.escape(root) + r'[a-zA-Z0-9_]+\.py', name)
                        and name != app + 'managed_resource*.py' for name in names)):
                raise ValueError('Changed module form')
            modules.append(names)
            if root == kernel:
                if pos != marker + 1 and (target or pos > marker):
                    raise ValueError('Kernel must be replayed')
                lines.pop(pos)
                if pos < marker:
                    marker -= 1
            else:
                if pos <= marker:
                    raise ValueError('Application must be replayed')
                lines[pos] = 'COPY <application modules>'
        # Expand only the equivalent, ordered same-path policy copies.
        settings = ['configs/runtime/' + name + '.json' for name in
                    ('capacity-policy', 'resource-permissions', 'ste-controlled-vocabulary')]
        for i in range(marker + 1, len(lines)):
            tokens = lines[i].replace('\\\n', ' ').split()
            if (tokens == ['COPY', *settings, 'configs/runtime/'] or
                    tokens == ['COPY', *settings[:2], 'configs/runtime/']):
                lines[i:i + 1] = [f'COPY {path} {path}' for path in tokens[1:-1]]
                break
        return lines, modules

    try:
        old, original = normal(before, target=False)
        new, updated = normal(after, target=True)
    except ValueError:
        return False
    return old == new and all(
        [path for path in right if path in left] == left and
        all('*' not in path or path in left for path in right)
        for left, right in zip(original, updated, strict=True)
    )


def check_incremental_eligibility(repo_root: Path, base_rev: str, target_rev: str) -> EligibilityResult:
    """Mechanically check whether target_rev can reuse base_rev dependency layers safely."""
    base_sha = _git(repo_root, 'rev-parse', f'{base_rev}^{{commit}}')
    target_sha = _git(repo_root, 'rev-parse', f'{target_rev}^{{commit}}')
    if not re.fullmatch(r'[a-f0-9]{40}', base_sha) or not re.fullmatch(r'[a-f0-9]{40}', target_sha):
        raise ValueError('Invalid base or target commit')

    exact_files, dir_prefixes = parse_dependency_inputs(repo_root, target_sha)
    diff_name_only = _git(repo_root, 'diff', '--name-only', base_sha, target_sha)
    changed_files = [line for line in diff_name_only.splitlines() if line.strip()]
    diff_deleted = _git(repo_root, 'diff', '--diff-filter=D', '--name-only', base_sha, target_sha)
    deleted_files = [line for line in diff_deleted.splitlines() if line.strip()]

    native_file = 'deploy/general-pi.Dockerfile'
    if native_file in changed_files and native_source_copy_update(
        _git(repo_root, 'show', f'{base_sha}:{native_file}'),
        _git(repo_root, 'show', f'{target_sha}:{native_file}'),
    ):
        exact_files.remove(native_file)
    dep_changes = sorted(p for p in changed_files if _matches_dependency_input(p, exact_files, dir_prefixes))
    app_changed = any(p.startswith('packages/capstone-app/') for p in changed_files)
    backend_prefixes = ('packages/', 'configs/', 'validation/', 'tools/', 'scripts/', 'schemas/', 'third-party-notices/', 'deploy/')
    backend_changed = any(p.startswith(backend_prefixes) and not p.startswith('packages/capstone-app/') for p in changed_files)
    native_changed = native_file in changed_files or any(p.startswith(NATIVE_TRIGGER_PREFIXES) for p in changed_files)

    return EligibilityResult(
        eligible=len(dep_changes) == 0,
        base_rev=base_sha,
        target_rev=target_sha,
        changed_files=changed_files,
        deleted_files=deleted_files,
        dependency_changes=dep_changes,
        app_changed=app_changed,
        backend_changed=backend_changed,
        native_changed=native_changed,
    )


def generate_backend_incremental_dockerfile(
    base_image: str,
    target_rev: str,
    deleted_files: list[str] | None = None,
) -> str:
    """Generate a backend Dockerfile layered over base_image without full chown overlay copy."""
    if not re.fullmatch(r'[a-f0-9]{40}', target_rev):
        raise ValueError('target_rev must be a 40-char commit SHA')

    rm_lines = ''
    backend_prefixes = ('packages/', 'configs/', 'validation/', 'tools/', 'scripts/', 'schemas/', 'third-party-notices/', 'deploy/')
    deletable = [p for p in (deleted_files or []) if p.startswith(backend_prefixes) and '..' not in Path(p).parts]
    if deletable:
        quoted = ' '.join(shlex.quote(f'/app/{p}') for p in deletable)
        rm_lines = f'    && rm -f {quoted} \\\n'

    return f"""FROM {base_image}
USER root
WORKDIR /app

COPY --chown=capstone:capstone packages/ packages/
COPY --chown=capstone:capstone configs/ configs/
COPY --chown=capstone:capstone validation/ validation/
COPY --chown=capstone:capstone tools/ tools/
COPY --chown=capstone:capstone scripts/ scripts/
COPY --chown=capstone:capstone schemas/ schemas/
COPY --chown=capstone:capstone third-party-notices/ third-party-notices/
COPY --chown=capstone:capstone Dockerfile Dockerfile
COPY --chown=capstone:capstone deploy/entrypoint.sh deploy/entrypoint.sh
COPY --chown=capstone:capstone deploy/launch_host_runtime.py deploy/launch_host_runtime.py
COPY --chown=capstone:capstone deploy/dev_trial_runtime.py deploy/dev_trial_runtime.py
COPY --chown=capstone:capstone deploy/bake_catalog_snapshot.py deploy/bake_catalog_snapshot.py
COPY --chown=capstone:capstone deploy/ensure_bucket.py deploy/ensure_bucket.py
COPY --chown=capstone:capstone deploy/preserve_local_runtime.py deploy/preserve_local_runtime.py

RUN set -eu \\
{rm_lines}    && for proj in pandapower-application grid-simulator pypsa-agent capstone-agent; do \\
        site="/app/packages/$proj/.venv/lib/python3.12/site-packages"; \\
        test -d "$site"; \\
        ls "$site"/_editable_impl_*.pth >/dev/null; \\
    done \\
    && /app/packages/pandapower-application/.venv/bin/python -c "import capability_agent, capstone_agent, grid_simulator, pandapower_application, pandapower_domain" \\
    && /app/packages/pypsa-agent/.venv/bin/python -c "import pypsa_agent, pypsa_model_authority" \\
    && PYTHONPATH=/app/deploy /app/packages/capstone-agent/.venv/bin/python /app/deploy/bake_catalog_snapshot.py \\
    && python -c 'import hashlib; from pathlib import Path; skip={{"node_modules","__pycache__",".venv"}}; root=Path("packages"); digest=hashlib.sha256(); [digest.update(path.relative_to(root).as_posix().encode()+b"\\0"+path.read_bytes()) for path in sorted(p for p in root.rglob("*") if p.is_file() and skip.isdisjoint(p.parts))]; Path("deploy/source-identity.txt").write_text(digest.hexdigest()+"\\n")' \\
    && printf '%s\\n' {shlex.quote(target_rev)} > /app/deploy/image-source.txt \\
    && chown capstone:capstone /app/deploy/source-identity.txt /app/deploy/image-source.txt /app/.capstone-agent /app/.capstone-agent/federated-catalog.json

LABEL org.opencontainers.image.revision={target_rev}
USER capstone
EXPOSE 8766
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
CMD ["api"]
"""


def generate_native_incremental_dockerfile(
    base_image: str,
    general_pi_dockerfile_text: str,
    target_rev: str,
) -> str:
    """Derive an incremental native executor Dockerfile directly from deploy/general-pi.Dockerfile."""
    if not re.fullmatch(r'[a-f0-9]{40}', target_rev):
        raise ValueError('target_rev must be a 40-char commit SHA')
    if NATIVE_CUT_MARKER not in general_pi_dockerfile_text:
        raise ValueError(f'Missing {NATIVE_CUT_MARKER!r} in deploy/general-pi.Dockerfile')

    tail = general_pi_dockerfile_text.split(NATIVE_CUT_MARKER, 1)[1]
    mount_pattern = re.compile(
        r'RUN\s+--mount=from=managed-runtime,[^\n]+\n\s*if\s+\[\s*-d\s+/mnt/backend-opt/capstone-debug-sources\s*\];\s*then\s*\\\n\s*cp\s+-R\s+/mnt/backend-opt/capstone-debug-sources\s+/opt/;\s*\\\n\s*fi\s*\\\n\s*&&\s*',
        re.MULTILINE,
    )
    updated_tail, replacements = mount_pattern.subn('RUN ', tail, count=1)
    if replacements != 1:
        raise ValueError('Failed to rewrite managed-runtime mount block in deploy/general-pi.Dockerfile')

    # The regular build owns the task UID check. Never grant the task user
    # access to every host configuration as a side effect of incremental builds.
    perm_check = (
        '\nRUN python -c \'import os, stat; mode=os.stat("/opt/general/capstone_agent/resources/general-sdk.mjs").st_mode; assert mode & stat.S_IROTH and not mode & (stat.S_IWOTH | stat.S_IWGRP)\'\n'
        f'\nLABEL org.opencontainers.image.revision={target_rev}\n'
    )
    return f'FROM {base_image}\nWORKDIR /opt/general\n\n{NATIVE_CUT_MARKER}{updated_tail.rstrip()}\n{perm_check}'


def generate_app_incremental_dockerfile(
    base_image: str,
    target_rev: str,
) -> str:
    """Replace the complete bundle with the selected lane and source receipt."""
    if not re.fullmatch(r'[a-f0-9]{40}', target_rev):
        raise ValueError('target_rev must be a 40-char commit SHA')
    return f"""FROM {base_image}
LABEL org.opencontainers.image.revision={target_rev}
COPY Caddyfile /etc/caddy/Caddyfile
RUN rm -rf /srv/*
COPY dist/ /srv/
EXPOSE 3000
"""


def _ssh(host: str, script: str) -> str:
    proc = subprocess.run(
        ['ssh', host, 'bash', '-s'],
        input=script,
        text=True,
        capture_output=True,
        timeout=600,
    )
    if proc.returncode != 0:
        raise RuntimeError(f'Remote command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}')
    return proc.stdout.strip()


def _detect_remote_base_rev(host: str, lane: str) -> str:
    container_map = {
        'dky3-dev': 'capstone-dky3-dev-5176-api-1',
        'dky3-canary': 'capstone-dky3-canary-api-1',
        'dky3-stable': 'capstone-dky3-stable-api-1',
    }
    container = container_map[lane]
    out = _ssh(
        host,
        f'docker inspect -f \'{{{{index .Config.Labels "org.opencontainers.image.revision"}}}}\' {shlex.quote(container)}',
    )
    if not re.fullmatch(r'[a-f0-9]{40}', out):
        raise ValueError(f'Unexpected remote revision on {container}: {out!r}')
    return out


def _build_local_app_dist(repo_root: Path, target_rev: str, lane: str, short: str, work_dir: Path) -> Path:
    from deploy.prepare_app_source import prepare_app_source

    app_stage_rel = Path(f'runs/.inc-app-{short}-{os.getpid()}')
    app_stage = (repo_root / app_stage_rel).resolve()
    try:
        prepare_app_source(repo_root, target_rev, lane, '', app_stage_rel)
        subprocess.run(['chmod', '-R', 'a+rX', str(app_stage)], check=True)
        local_nm = repo_root / 'packages/capstone-app/node_modules'
        local_lock = repo_root / 'packages/capstone-app/package-lock.json'
        stage_lock = app_stage / 'package-lock.json'
        if local_nm.is_dir() and local_lock.exists() and stage_lock.read_bytes() == local_lock.read_bytes():
            shutil.copytree(local_nm, app_stage / 'node_modules', symlinks=True)
        else:
            subprocess.run(['npm', 'ci', '--no-audit', '--no-fund'], cwd=app_stage, check=True)
        subprocess.run(['npm', 'run', 'build'], cwd=app_stage, check=True)
        dist_dir = app_stage / 'dist'
        subprocess.run(['chmod', '-R', 'a+rX', str(dist_dir)], check=True)
        dist_tar = work_dir / 'app-dist.tar.gz'
        with tarfile.open(dist_tar, 'w:gz') as tar:
            tar.add(dist_dir, arcname='dist')
        return dist_tar
    finally:
        shutil.rmtree(app_stage, ignore_errors=True)


def run_incremental_build(
    *,
    repo_root: Path,
    host: str,
    base_rev: str | None,
    target_rev: str,
    lane: str,
    remote_base: str,
    tag_suffix: str,
    force_app: bool,
    skip_preflight: bool,
    dry_run: bool,
) -> dict:
    t0 = time.monotonic()
    resolved_base_rev = base_rev or _detect_remote_base_rev(host, lane)
    elig = check_incremental_eligibility(repo_root, resolved_base_rev, target_rev)
    if not elig.eligible:
        raise RuntimeError(
            'Incremental build refused (dependency inputs changed): '
            + ', '.join(elig.dependency_changes)
        )

    base_short = elig.base_rev[:9]
    target_short = elig.target_rev[:9]
    suffix = f'-{tag_suffix}' if tag_suffix else ''
    base_backend_tag = f'capstone-intranet-backend:{base_short}'
    base_native_tag = f'capstone-intranet-native:{base_short}'
    base_app_tag = f'capstone-{lane}-app:{base_short}'
    out_backend_tag = f'capstone-intranet-backend:{target_short}{suffix}'
    out_native_tag = f'capstone-intranet-native:{target_short}{suffix}'
    out_app_tag = f'capstone-{lane}-app:{target_short}{suffix}'

    general_pi_df = _git(repo_root, 'show', f'{elig.target_rev}:deploy/general-pi.Dockerfile')
    df_backend = generate_backend_incremental_dockerfile(base_backend_tag, elig.target_rev, elig.deleted_files)
    df_native = generate_native_incremental_dockerfile(base_native_tag, general_pi_df, elig.target_rev)
    # The bundle embeds the lane and full revision, including backend-only changes.
    reuse_verified = lane in ('dky3-canary', 'dky3-stable')
    df_app = generate_app_incremental_dockerfile(base_app_tag, elig.target_rev)

    plan = {
        'schema': 'capstone-intranet-incremental-build/1',
        'host': host,
        'lane': lane,
        'base_rev': elig.base_rev,
        'target_rev': elig.target_rev,
        'changed_files_count': len(elig.changed_files),
        'app_rebuilt': True,
        'reuse_verified_backend': reuse_verified,
        'tags': {'backend': out_backend_tag, 'native': out_native_tag, 'app': out_app_tag},
        'dry_run': dry_run,
    }
    if dry_run:
        return plan

    prev_umask = os.umask(0o022)
    try:
        with tempfile.TemporaryDirectory(prefix=f'inc-build-{target_short}-') as tmp:
            work_dir = Path(tmp)
            source_tar = work_dir / 'source.tar.gz'
            subprocess.run(
                ['git', '-C', str(repo_root), 'archive', '--format=tar.gz', '-o', str(source_tar), elig.target_rev],
                check=True,
                timeout=60,
            )
            (work_dir / 'Dockerfile.backend.inc').write_text(df_backend)
            (work_dir / 'Dockerfile.native.inc').write_text(df_native)
            (work_dir / 'Dockerfile.app.inc').write_text(df_app)
            (work_dir / 'native-preflight.sh').write_text(NATIVE_PREFLIGHT_SCRIPT)
            (work_dir / 'native-preflight.sh').chmod(0o755)
            files_to_copy = [
                source_tar,
                work_dir / 'Dockerfile.backend.inc',
                work_dir / 'Dockerfile.native.inc',
                work_dir / 'Dockerfile.app.inc',
                work_dir / 'native-preflight.sh',
            ]
            dist_tar = _build_local_app_dist(repo_root, elig.target_rev, lane, target_short, work_dir)
            shutil.copy2(repo_root / 'deploy/dev-trial/Caddyfile', work_dir / 'Caddyfile')
            files_to_copy.extend([dist_tar, work_dir / 'Caddyfile'])

            # Compute SHA-256 manifest before scp.
            checksum_lines = []
            for path in files_to_copy:
                digest = subprocess.check_output(['shasum', '-a', '256', str(path)], text=True).split()[0]
                checksum_lines.append(f'{digest}  {path.name}')
            checksums = work_dir / 'SHA256SUMS'
            checksums.write_text('\n'.join(checksum_lines) + '\n')
            files_to_copy.append(checksums)

            source_archive_bytes = source_tar.stat().st_size
            remote_dir = f'{remote_base}/inc-build-{target_short}-{os.getpid()}'
            _ssh(host, f'umask 022 && mkdir -p {shlex.quote(remote_dir)}/ctx {shlex.quote(remote_dir)}/app')
            try:
                subprocess.run(
                    ['scp', '-q', *[str(p) for p in files_to_copy], f'{host}:{remote_dir}/'],
                    check=True,
                    timeout=180,
                )
                app_build_cmd = (
                    f'tar -xzf app-dist.tar.gz -C app && cp Caddyfile app/Caddyfile && '
                    f'docker build --pull=false -f Dockerfile.app.inc -t {shlex.quote(out_app_tag)} app'
                )
                preflight_cmd = '' if skip_preflight else f'bash native-preflight.sh {shlex.quote(out_native_tag)}'
                if reuse_verified:
                    backend_cmd = f"""for role in api worker-native general-pi; do
    tag={shlex.quote(out_backend_tag)}
    if [[ "$role" == general-pi ]]; then tag={shlex.quote(out_native_tag)}; fi
    [[ $(docker image inspect -f '{{{{.Id}}}}' "$tag") == $(docker inspect -f '{{{{.Image}}}}' "capstone-dky3-dev-5176-$role-1") ]]
done"""
                else:
                    backend_cmd = f"""docker build --pull=false -f Dockerfile.backend.inc -t {shlex.quote(out_backend_tag)} ctx
docker build --pull=false -f Dockerfile.native.inc -t {shlex.quote(out_native_tag)} ctx"""
                remote_script = f"""set -euo pipefail
umask 022
cd {shlex.quote(remote_dir)}
sha256sum -c SHA256SUMS >/dev/null
for base_img in {shlex.quote(base_backend_tag)} {shlex.quote(base_native_tag)} {shlex.quote(base_app_tag)}; do
    docker image inspect "$base_img" >/dev/null
done
tar -xzf source.tar.gz -C ctx
chmod -R a+rX ctx
{backend_cmd}
{app_build_cmd}
{preflight_cmd}
for img in {shlex.quote(out_backend_tag)} {shlex.quote(out_native_tag)} {shlex.quote(out_app_tag)}; do
    info=$(docker image inspect -f '{{{{.Os}}}}/{{{{.Architecture}}}} {{{{index .Config.Labels "org.opencontainers.image.revision"}}}} {{{{.Id}}}}' "$img")
    echo "INSPECT $img $info"
    [[ "$info" == "linux/amd64 {elig.target_rev} "* ]]
done
echo "TOP_LAYER_BYTES backend $(docker history --no-trunc --format '{{{{.Size}}}}' {shlex.quote(out_backend_tag)} | head -n 5 | tr '\n' ' ')"
"""
                remote_out = _ssh(host, remote_script)
            finally:
                subprocess.run(
                    ['ssh', host, f'rm -rf {shlex.quote(remote_dir)}'],
                    check=False,
                    timeout=30,
                )

        elapsed = round(time.monotonic() - t0, 2)
        plan['elapsed_seconds'] = elapsed
        plan['preflight_passed'] = not skip_preflight
        plan['remote_summary'] = remote_out.splitlines()
        plan['source_archive_bytes'] = source_archive_bytes
        return plan
    finally:
        os.umask(prev_umask)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--base-rev', default=None)
    parser.add_argument('--target-rev', default='HEAD')
    parser.add_argument('--lane', choices=('dky3-dev', 'dky3-canary', 'dky3-stable'), default='dky3-dev')
    parser.add_argument('--remote-base', default=DEFAULT_REMOTE_BASE)
    parser.add_argument('--tag-suffix', default='')
    parser.add_argument('--force-app', action='store_true', help='Compatibility flag. The App is always rebuilt.')
    parser.add_argument('--skip-preflight', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        result = run_incremental_build(
            repo_root=args.repo_root.resolve(),
            host=args.host,
            base_rev=args.base_rev,
            target_rev=args.target_rev,
            lane=args.lane,
            remote_base=args.remote_base,
            tag_suffix=args.tag_suffix,
            force_app=args.force_app,
            skip_preflight=args.skip_preflight,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(json.dumps({'status': 'rejected', 'error': str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
