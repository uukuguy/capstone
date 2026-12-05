"""Safety guard and CLI tests for deploy/intranet/clone_snapshot.sh."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy' / 'intranet' / 'clone_snapshot.sh'


def test_clone_snapshot_script_syntax_is_valid():
    result = subprocess.run(['bash', '-n', str(SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    'target_project',
    [
        'capstone',
        'capstone-dky3-stable',
        'capstone-dky3-store',
        'capstone-dky3-dev',
        'capstone-demo-local',
        'capstone-intranet',
    ],
)
def test_clone_snapshot_rejects_protected_targets(tmp_path: Path, target_project: str):
    env_file = tmp_path / 'target.env'
    env_file.write_text('CAPSTONE_APP_PORT=5176\n', encoding='utf-8')
    result = subprocess.run(
        [
            'bash',
            str(SCRIPT),
            '--source-project',
            'capstone-dky3-store' if target_project != 'capstone-dky3-store' else 'capstone-dky3-dev',
            '--target-project',
            target_project,
            '--target-env',
            str(env_file),
            '--dry-run',
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert 'Refusing to overwrite' in result.stderr


def test_clone_snapshot_rejects_same_source_and_target(tmp_path: Path):
    env_file = tmp_path / 'target.env'
    env_file.write_text('CAPSTONE_APP_PORT=5176\n', encoding='utf-8')
    result = subprocess.run(
        [
            'bash',
            str(SCRIPT),
            '--source-project',
            'capstone-dky3-dev-next',
            '--target-project',
            'capstone-dky3-dev-next',
            '--target-env',
            str(env_file),
            '--dry-run',
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert 'must differ' in result.stderr


@pytest.mark.parametrize(
    'env_content,expected',
    [
        ('CAPSTONE_APP_PORT=5173\n', 'port 5173'),
        ('CAPSTONE_APP_PORT=5175\nCAPSTONE_EXECUTION_LANE=canary\n', 'stable or canary'),
        ('CAPSTONE_APP_PORT=5175\nCAPSTONE_EXECUTION_LANE=stable\n', 'stable or canary'),
    ],
)
def test_clone_snapshot_rejects_port_5173_or_trial_lanes(tmp_path: Path, env_content: str, expected: str):
    env_file = tmp_path / 'target.env'
    env_file.write_text(env_content, encoding='utf-8')
    result = subprocess.run(
        [
            'bash',
            str(SCRIPT),
            '--source-project',
            'capstone-dky3-dev',
            '--target-project',
            'capstone-dky3-dev-next',
            '--target-env',
            str(env_file),
            '--dry-run',
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert expected in result.stderr


def test_clone_snapshot_dry_run_succeeds_for_isolated_target(tmp_path: Path):
    env_file = tmp_path / 'target.env'
    env_file.write_text('CAPSTONE_APP_PORT=5176\nCAPSTONE_EXECUTION_LANE=dev\n', encoding='utf-8')
    result = subprocess.run(
        [
            'bash',
            str(SCRIPT),
            '--source-project',
            'capstone-dky3-dev',
            '--target-project',
            'capstone-dky3-dev-next',
            '--target-env',
            str(env_file),
            '--dry-run',
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert 'DRY-RUN OK' in result.stdout
    assert 'capstone-dky3-dev-next' in result.stdout
