from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from deploy.intranet.incremental_build import (
    BACKEND_CUT_MARKER,
    NATIVE_CUT_MARKER,
    check_incremental_eligibility,
    generate_app_incremental_dockerfile,
    generate_backend_incremental_dockerfile,
    generate_native_incremental_dockerfile,
    parse_dependency_inputs,
    run_incremental_build,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
REV_77BE = '77becf9d28c592f1012118b92732caf5f264feaa'
REV_5511 = '5511bff40b6dccc1d9ca24a553a678e26aa7a77f'


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


def _init_mini_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init')
    _git(repo, 'config', 'user.email', 'test@example.com')
    _git(repo, 'config', 'user.name', 'Test User')
    (repo / 'deploy').mkdir()
    (repo / 'configs/runtime').mkdir(parents=True)
    (repo / 'packages/capstone-agent/src/capstone_agent').mkdir(parents=True)
    (repo / 'packages/capstone-agent/pyproject.toml').write_text('[project]\nname="capstone-agent"\n')
    (repo / 'packages/capstone-agent/uv.lock').write_text('version = 1\n')
    (repo / 'packages/capstone-agent/src/capstone_agent/relay.py').write_text('x = 1\n')
    (repo / 'configs/runtime/pi-runtime.lock.json').write_text('{}\n')
    (repo / 'configs/runtime/native-analysis.lock.txt').write_text('pkg==1.0\n')
    (repo / 'Dockerfile').write_text(
        'FROM python:3.12-slim\n'
        'COPY packages/capstone-agent/pyproject.toml packages/capstone-agent/uv.lock packages/capstone-agent/\n'
        f'{BACKEND_CUT_MARKER}\n'
        'COPY packages/ packages/\n'
    )
    (repo / 'deploy/general-pi.Dockerfile').write_text(
        'FROM python:3.12-slim\n'
        'COPY configs/runtime/native-analysis.lock.txt configs/runtime/\n'
        f'{NATIVE_CUT_MARKER}\n'
        'COPY packages/capstone-agent/src/capstone_agent/relay.py capstone_agent/\n'
        'RUN --mount=from=managed-runtime,source=/opt,target=/mnt/backend-opt,readonly \\\n'
        '    if [ -d /mnt/backend-opt/capstone-debug-sources ]; then \\\n'
        '        cp -R /mnt/backend-opt/capstone-debug-sources /opt/; \\\n'
        '    fi \\\n'
        '    && python -c "print(1)"\n'
    )
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-m', 'base')
    return repo, _git(repo, 'rev-parse', 'HEAD')


def test_real_repo_eligibility_between_77becf9d2_and_5511bff40():
    elig = check_incremental_eligibility(REPO_ROOT, REV_77BE, REV_5511)
    assert elig.eligible is True
    assert elig.dependency_changes == []
    assert elig.app_changed is True
    assert elig.backend_changed is True
    assert elig.native_changed is True
    exact_files, dir_prefixes = parse_dependency_inputs(REPO_ROOT, REV_5511)
    assert 'configs/runtime/pi-runtime.lock.json' in exact_files
    assert 'packages/pi-capability-tools/package-lock.json' in exact_files
    assert 'deploy/local-model-assets/' in dir_prefixes


@pytest.mark.parametrize(
    'changed_path',
    [
        'Dockerfile',
        'deploy/general-pi.Dockerfile',
        'packages/capstone-agent/pyproject.toml',
        'packages/capstone-agent/uv.lock',
        'configs/runtime/native-analysis.lock.txt',
        'configs/runtime/pi-runtime.lock.json',
    ],
)
def test_incremental_eligibility_fails_closed_on_dependency_change(tmp_path: Path, changed_path: str):
    repo, base_rev = _init_mini_repo(tmp_path)
    target = repo / changed_path
    target.write_text(target.read_text() + '\n# modified\n')
    _git(repo, 'add', changed_path)
    _git(repo, 'commit', '-m', 'dep change')
    target_rev = _git(repo, 'rev-parse', 'HEAD')

    elig = check_incremental_eligibility(repo, base_rev, target_rev)
    assert elig.eligible is False
    assert changed_path in elig.dependency_changes


def test_runtime_copy_migration_replays_sources_without_changing_dependencies(tmp_path):
    repo, _ = _init_mini_repo(tmp_path)
    path = repo / 'deploy/general-pi.Dockerfile'
    module = 'packages/capability-agent-kernel/src/capability_agent/runtime/'
    app = 'packages/capstone-agent/src/capstone_agent/'
    config = 'configs/runtime/'
    kernel_copy = f'COPY {module}execution_queue.py {module}work_runtime.py capability_agent/runtime/\n'
    app_copy = f'COPY {app}__init__.py {app}relay.py capstone_agent/\n'
    settings = ['capacity-policy.json', 'resource-permissions.json', 'ste-controlled-vocabulary.json']
    separate = ''.join(f'COPY {config}{name} {config}{name}\n' for name in settings)
    grouped = 'COPY ' + ' '.join(config + name for name in settings) + ' ' + config + '\n'
    original = path.read_text().replace(NATIVE_CUT_MARKER, kernel_copy + 'RUN echo installed\n' + NATIVE_CUT_MARKER)
    original = original.replace(f'COPY {app}relay.py capstone_agent/\n', app_copy + separate)
    path.write_text(original)
    material = repo / (module + 'work_runtime.py')
    material.parent.mkdir(parents=True)
    material.write_text('version = 1\n')
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-m', 'prior runtime')
    base = _git(repo, 'rev-parse', 'HEAD')
    material.write_text('version = 2\n')
    current = original.replace(kernel_copy, '').replace(app_copy, kernel_copy + app_copy).replace(separate, grouped)
    current = current.replace(module + 'work_runtime.py', module + 'work_runtime.py ' + module + 'work_reference.py')
    current = current.replace(app + 'relay.py', app + 'relay.py ' + app + 'reader_handoff.py')
    path.write_text(current)
    _git(repo, 'commit', '-am', 'replay source groups')
    eligibility = check_incremental_eligibility(repo, base, 'HEAD')
    assert eligibility.eligible and eligibility.native_changed
    native = generate_native_incremental_dockerfile('base', current, REV_5511)
    assert 'work_reference.py' in native and 'work_runtime.py' in native and 'reader_handoff.py' in native
    assert 'RUN echo installed' not in native and 'ste-controlled-vocabulary.json' in native
    for old, new in [('echo installed', 'echo changed'), ('FROM python', 'FROM altered'),
                     (module + 'work_runtime.py ', ''), (app + 'relay.py ', ''),
                     (module + 'work_reference.py', module + '../unsafe.py'),
                     (app + 'reader_handoff.py', app + '*.py'),
                     ('capability_agent/runtime/\n', 'unrelated/\n'), (grouped, 'COPY . .\n'),
                     (grouped, grouped + 'RUN echo altered\n'), ('resource-permissions.json ', '')]:
        assert old in current
        path.write_text(current.replace(old, new))
        _git(repo, 'commit', '-am', 'incompatible')
        rejected = check_incremental_eligibility(repo, base, 'HEAD')
        assert not rejected.eligible and 'deploy/general-pi.Dockerfile' in rejected.dependency_changes


def test_source_only_change_is_eligible_and_tracks_deletions(tmp_path: Path):
    repo, base_rev = _init_mini_repo(tmp_path)
    _git(repo, 'rm', 'packages/capstone-agent/src/capstone_agent/relay.py')
    new_mod = repo / 'packages/capstone-agent/src/capstone_agent/new_mod.py'
    new_mod.parent.mkdir(parents=True, exist_ok=True)
    new_mod.write_text('x = 2\n')
    _git(repo, 'add', '.')
    _git(repo, 'commit', '-m', 'source change')
    target_rev = _git(repo, 'rev-parse', 'HEAD')

    elig = check_incremental_eligibility(repo, base_rev, target_rev)
    assert elig.eligible is True
    assert elig.app_changed is False
    assert 'packages/capstone-agent/src/capstone_agent/relay.py' in elig.deleted_files


def test_generate_backend_incremental_dockerfile_avoids_full_chown_copy():
    df = generate_backend_incremental_dockerfile(
        'capstone-intranet-backend:77becf9d2',
        REV_5511,
        deleted_files=['packages/capstone-agent/src/capstone_agent/obsolete.py', '../outside.py'],
    )
    assert df.startswith('FROM capstone-intranet-backend:77becf9d2\n')
    assert 'COPY --chown=capstone:capstone packages/ packages/' in df
    assert 'chown -R' not in df
    assert '/opt/capstone-models' not in df
    assert 'rm -f /app/packages/capstone-agent/src/capstone_agent/obsolete.py' in df
    assert '../outside.py' not in df
    assert '_editable_impl_*.pth' in df
    assert 'bake_catalog_snapshot.py' in df
    assert 'source-identity.txt' in df
    assert f'LABEL org.opencontainers.image.revision={REV_5511}' in df
    assert 'USER capstone' in df


def test_generate_native_incremental_dockerfile_from_real_dockerfile():
    real_native_df = (REPO_ROOT / 'deploy/general-pi.Dockerfile').read_text()
    df = generate_native_incremental_dockerfile('capstone-intranet-native:77becf9d2', real_native_df, REV_5511)
    assert df.startswith('FROM capstone-intranet-native:77becf9d2\nWORKDIR /opt/general\n')
    assert '--mount=from=managed-runtime' not in df
    assert 'general-sdk.mjs' in df
    assert 'stat.S_IROTH' in df
    assert 'stat.S_IWOTH' in df
    assert 'os.setgroups([]); os.setgid(10000); os.setuid(10000)' in df
    assert 'chmod -R u=rwX,go=rX capstone_agent/resources' in df
    assert 'chmod -R a+rX /opt/general' not in df
    assert f'LABEL org.opencontainers.image.revision={REV_5511}' in df


@pytest.mark.parametrize('lane', ['dky3-canary', 'dky3-stable'])
def test_user_lanes_keep_verified_images_and_always_stamp_the_app(lane):
    plan = run_incremental_build(
        repo_root=REPO_ROOT, host='unused', base_rev=REV_5511, target_rev=REV_5511,
        lane=lane, remote_base='/unused', tag_suffix='', force_app=False,
        skip_preflight=False, dry_run=True,
    )
    assert plan['changed_files_count'] == 0
    assert plan['app_rebuilt'] and plan['reuse_verified_backend']
    assert plan['tags']['app'] == f'capstone-{lane}-app:{REV_5511[:9]}'


def test_generate_app_incremental_dockerfile_and_cli_dry_run(capsys: pytest.CaptureFixture[str]):
    df_rebuild = generate_app_incremental_dockerfile('capstone-dky3-dev-app:77becf9d2', REV_5511)
    assert f'LABEL org.opencontainers.image.revision={REV_5511}' in df_rebuild
    assert df_rebuild.startswith('FROM capstone-dky3-dev-app:77becf9d2\n')
    assert 'caddy:' not in df_rebuild
    assert 'RUN rm -rf /srv/*' in df_rebuild
    assert 'COPY dist/ /srv/' in df_rebuild
    result = run_incremental_build(
        repo_root=REPO_ROOT,
        host='root@192.168.72.66',
        base_rev=REV_77BE,
        target_rev=REV_5511,
        lane='dky3-dev',
        remote_base='/data/capstone-dky3-shared',
        tag_suffix='drytest',
        force_app=False,
        skip_preflight=False,
        dry_run=True,
    )
    assert result['base_rev'] == REV_77BE
    assert result['target_rev'] == REV_5511
    assert result['tags']['backend'] == 'capstone-intranet-backend:5511bff40-drytest'
    assert result['dry_run'] is True
    assert result['app_rebuilt'] and not result['reuse_verified_backend']
    assert json.dumps(result)
