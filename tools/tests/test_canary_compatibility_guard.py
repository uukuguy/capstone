"""Unit tests for deploy/canary_compatibility_guard.py and intranet split Compose files."""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / 'deploy'))

from canary_compatibility_guard import check_compose_files, scan_sql_diff  # noqa: E402


def test_runtime_guard_checks_both_consumers_and_the_effective_flag(monkeypatch) -> None:
    import subprocess
    import canary_compatibility_guard as guard

    def run(command, **kwargs):
        if command[1] == 'exec':
            return subprocess.CompletedProcess(command, flag)
        assert command[1] == 'inspect' and '--format' in command
        return subprocess.CompletedProcess(command, 0, stdout=''.join(
            f'2026-12-20T11:00:{second:02d}.123456789Z healthy\n' for second in times
        ))

    monkeypatch.setattr(guard.subprocess, 'run', run)
    flag = 0
    for times in ((10, 9, 11), (10, 11, 9)):
        assert guard.check_runtime('sample')[0].rule == 'stale_executor_consumer'
    times = (10, 11, 12)
    assert not guard.check_runtime('sample')
    flag = 1
    assert guard.check_runtime('sample')[0].rule == 'general_pi_autonomous_work_required'


def test_require_autonomous_work_in_intranet_executors(tmp_path: Path) -> None:
    from canary_compatibility_guard import parse_compose_yaml

    root = REPO_ROOT / 'deploy' / 'intranet'
    for name in ('compose.yaml', 'lane-compose.yaml'):
        services = parse_compose_yaml((root / name).read_text())['services']
        assert services['general-pi']['environment'].get('CAPSTONE_AUTONOMOUS_WORK') == '1'

    candidate = tmp_path / 'lane.yaml'
    lane = (root / 'lane-compose.yaml').read_text()
    for replacement in ('', 'CAPSTONE_AUTONOMOUS_WORK: "0"'):
        candidate.write_text(lane.replace('CAPSTONE_AUTONOMOUS_WORK: "1"', replacement))
        issues = check_compose_files(root / 'store-compose.yaml', candidate)
        assert 'general_pi_autonomous_work_required' in {issue.rule for issue in issues}


def test_real_intranet_store_and_lane_compose_pass_guard() -> None:
    violations = check_compose_files(
        REPO_ROOT / 'deploy' / 'intranet' / 'store-compose.yaml',
        REPO_ROOT / 'deploy' / 'intranet' / 'lane-compose.yaml',
    )
    assert violations == []


def test_compose_guard_rejects_pi_store_access_and_non_external_volumes(tmp_path: Path) -> None:
    bad_store = tmp_path / 'store.yaml'
    bad_store.write_text(
        """
services:
  postgres:
    image: postgres:17-alpine
volumes:
  postgres-data: {}
  object-data:
    external: true
""",
        encoding='utf-8',
    )
    bad_lane = tmp_path / 'lane.yaml'
    bad_lane.write_text(
        """
services:
  api:
    image: capstone-backend:a
    environment:
      CAPSTONE_EXECUTION_LANE: canary
  worker-native:
    image: capstone-backend:b
    environment:
      CAPSTONE_EXECUTION_LANE: canary
  general-pi:
    image: capstone-general:a
    networks: [lane-internal, shared-store]
    environment:
      DATABASE_URL: postgresql://forbidden
""",
        encoding='utf-8',
    )

    rules = {item.rule for item in check_compose_files(bad_store, bad_lane)}
    assert rules == {
        'store_volume_must_be_external',
        'general_pi_autonomous_work_required',
        'general_pi_network_not_isolated',
        'general_pi_forbidden_credentials',
        'lane_api_worker_image_mismatch',
    }


def test_sql_diff_scanner_admits_additive_changes_and_blocks_destructive_ddl() -> None:
    additive = """diff --git a/packages/capstone-agent/src/capstone_agent/workspace_registry.py b/packages/capstone-agent/src/capstone_agent/workspace_registry.py
--- a/packages/capstone-agent/src/capstone_agent/workspace_registry.py
+++ b/packages/capstone-agent/src/capstone_agent/workspace_registry.py
@@ -10,0 +11,3 @@
+CREATE TABLE IF NOT EXISTS capstone_feature_flags (name text PRIMARY KEY);
+ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS notes text NOT NULL DEFAULT '';
+# DROP TABLE comment should be ignored
"""
    assert scan_sql_diff(additive) == []

    destructive = """diff --git a/packages/capstone-agent/src/capstone_agent/thread_service.py b/packages/capstone-agent/src/capstone_agent/thread_service.py
--- a/packages/capstone-agent/src/capstone_agent/thread_service.py
+++ b/packages/capstone-agent/src/capstone_agent/thread_service.py
@@ -100,0 +101,5 @@
+ALTER TABLE capstone_threads DROP COLUMN workspace_name;
+DROP TABLE capstone_gateway_map_items;
+ALTER TABLE capstone_workspaces RENAME COLUMN display_name TO title;
+ALTER TABLE capstone_workspaces ALTER COLUMN display_name TYPE varchar(64);
+ALTER TABLE capstone_workspaces ALTER COLUMN description SET NOT NULL;
"""
    rules = {item.rule for item in scan_sql_diff(destructive)}
    assert rules == {
        'sql_drop_column',
        'sql_drop_table',
        'sql_rename_column',
        'sql_alter_column_type',
        'sql_set_not_null',
    }

    markdown_doc = """diff --git a/deploy/intranet/README.md b/deploy/intranet/README.md
--- a/deploy/intranet/README.md
+++ b/deploy/intranet/README.md
@@ -10,0 +11,1 @@
+The guard rejects `DROP TABLE` and `DROP COLUMN`.
"""
    assert scan_sql_diff(markdown_doc) == []


def test_compose_guard_rejects_shared_network_bare_dns_urls(tmp_path: Path) -> None:
    store = tmp_path / 'store.yaml'
    store.write_text(
        """
services:
  postgres:
    image: postgres:17-alpine
volumes:
  postgres-data:
    external: true
  object-data:
    external: true
""",
        encoding='utf-8',
    )
    bad_lane = tmp_path / 'lane.yaml'
    bad_lane.write_text(
        """
services:
  general-pi:
    image: capstone-general:a
    networks: [lane-internal]
  api:
    image: capstone-backend:a
    networks: [shared-store, lane-internal]
    environment:
      CAPSTONE_EXECUTION_LANE: ${CAPSTONE_EXECUTION_LANE}
      CAPSTONE_WORKER_WAKE_URL: http://worker-native:8766
      CAPSTONE_FAMILY_HEALTH_URLS: native=http://worker-native:8766
  worker-native:
    image: capstone-backend:a
    networks: [shared-store, lane-internal]
    environment:
      CAPSTONE_EXECUTION_LANE: ${CAPSTONE_EXECUTION_LANE}
      CAPSTONE_THINKING_PREVIEW_ORIGIN: http://api:8766
""",
        encoding='utf-8',
    )

    rules = {item.rule for item in check_compose_files(store, bad_lane)}
    assert 'lane_missing_scoped_dns_alias' in rules
    assert 'lane_shared_dns_collision' in rules
