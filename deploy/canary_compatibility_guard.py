#!/usr/bin/env python3
"""Canary compatibility guard for split store/lane Compose topologies and schema diffs."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STORE_COMPOSE = REPO_ROOT / 'deploy' / 'intranet' / 'store-compose.yaml'
DEFAULT_LANE_COMPOSE = REPO_ROOT / 'deploy' / 'intranet' / 'lane-compose.yaml'

FORBIDDEN_PI_ENV_KEYS = frozenset({
    'DATABASE_URL',
    'POSTGRES_PASSWORD',
    'AWS_ACCESS_KEY_ID',
    'AWS_SECRET_ACCESS_KEY',
    'S3_ACCESS_KEY',
    'S3_SECRET_KEY',
})

SQL_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ('sql_drop_table', re.compile(r'\bDROP\s+TABLE\b', re.IGNORECASE), 'Drop table breaks active stable lane queries.'),
    ('sql_drop_column', re.compile(r'\bDROP\s+COLUMN\b', re.IGNORECASE), 'Drop column breaks active stable lane queries.'),
    ('sql_rename_column', re.compile(r'\bRENAME\s+COLUMN\b', re.IGNORECASE), 'Column rename breaks older stable readers/writers.'),
    ('sql_rename_table', re.compile(r'\bALTER\s+TABLE\b[^;\n]*\bRENAME\s+TO\b', re.IGNORECASE), 'Table rename breaks older stable readers/writers.'),
    ('sql_alter_column_type', re.compile(r'\bALTER\s+COLUMN\b[^;\n]*\bTYPE\b', re.IGNORECASE), 'In-place column type change may break older stable decoders.'),
    ('sql_set_not_null', re.compile(r'\bALTER\s+COLUMN\b[^;\n]*\bSET\s+NOT\s+NULL\b', re.IGNORECASE), 'Adding NOT NULL directly breaks older writers during expand/contract.'),
    ('sql_truncate_table', re.compile(r'\bTRUNCATE\s+(?:TABLE\s+)?[a-z_][a-z0-9_]*', re.IGNORECASE), 'Truncate breaks shared stateful data.'),
)

_SKIP_SQL_PATH_PARTS = ('/tests/', 'tests/', 'test_')


@dataclass(frozen=True)
class GuardViolation:
    scope: str
    rule: str
    location: str
    message: str

    def to_document(self) -> dict[str, str]:
        return {
            'scope': self.scope,
            'rule': self.rule,
            'location': self.location,
            'message': self.message,
        }


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for index, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == '\\':
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == '#' and (index == 0 or line[index - 1].isspace()):
                return line[:index]
    return line


def _split_top_level(text: str, sep: str = ',') -> list[str]:
    parts: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    start = 0
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == '\\':
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch in '[{':
                depth += 1
            elif ch in ']}':
                depth = max(0, depth - 1)
            elif ch == sep and depth == 0:
                parts.append(text[start:idx].strip())
                start = idx + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_scalar(raw: str, anchors: dict[str, Any]) -> Any:
    text = raw.strip()
    if not text:
        return ''
    if text.startswith('&'):
        match = re.match(r'^&([A-Za-z0-9_.:-]+)(?:\s+(.*))?$', text)
        if match:
            anchor_name, rest = match.group(1), (match.group(2) or '').strip()
            val = _parse_scalar(rest, anchors) if rest else None
            anchors[anchor_name] = val
            return val
    if text.startswith('*'):
        alias_name = text[1:].strip()
        val = anchors.get(alias_name)
        return dict(val) if isinstance(val, dict) else list(val) if isinstance(val, list) else val
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        return text[1:-1]
    if text in {'true', 'True', 'yes'}:
        return True
    if text in {'false', 'False', 'no'}:
        return False
    if text in {'null', '~'}:
        return None
    if re.fullmatch(r'-?[0-9]+', text):
        return int(text)
    if text.startswith('[') and text.endswith(']'):
        inner = text[1:-1].strip()
        return [_parse_scalar(part, anchors) for part in _split_top_level(inner)] if inner else []
    if text.startswith('{') and text.endswith('}'):
        inner = text[1:-1].strip()
        result: dict[str, Any] = {}
        if inner:
            for item in _split_top_level(inner):
                key, _, value = item.partition(':')
                result[str(_parse_scalar(key, anchors))] = _parse_scalar(value, anchors)
        return result
    return text


def _split_key_value(content: str) -> tuple[str, str | None]:
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for idx, ch in enumerate(content):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == '\\':
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch in '[{':
                depth += 1
            elif ch in ']}':
                depth = max(0, depth - 1)
            elif ch == ':' and depth == 0 and (idx + 1 == len(content) or content[idx + 1].isspace()):
                return content[:idx].strip(), content[idx + 1 :].strip()
    raise ValueError(f'Invalid YAML mapping entry: {content!r}')


def parse_compose_yaml(text: str) -> dict[str, Any]:
    """Parse Compose YAML (with standard x-* anchors/merges) without external deps."""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(' '))
        lines.append((indent, cleaned.lstrip(' ')))
    anchors: dict[str, Any] = {}

    def parse_block(index: int, min_indent: int) -> tuple[Any, int]:
        if index >= len(lines):
            return {}, index
        indent, content = lines[index]
        if indent < min_indent:
            return {}, index
        if content.startswith('- ') or content == '-':
            items: list[Any] = []
            while index < len(lines) and lines[index][0] == indent and (
                lines[index][1].startswith('- ') or lines[index][1] == '-'
            ):
                rest = lines[index][1][1:].strip()
                index += 1
                if not rest:
                    nested, index = parse_block(index, indent + 1)
                    items.append(nested)
                elif re.match(r'^[^"\'\[\{][^:]*:(?:\s|$)', rest):
                    key, val_raw = _split_key_value(rest)
                    item_map: dict[str, Any] = {}
                    if val_raw:
                        item_map[key] = _parse_scalar(val_raw, anchors)
                    elif index < len(lines) and lines[index][0] > indent:
                        nested, index = parse_block(index, indent + 1)
                        item_map[key] = nested
                    else:
                        item_map[key] = None
                    if index < len(lines) and lines[index][0] > indent:
                        extra, index = parse_block(index, indent + 1)
                        if isinstance(extra, dict):
                            item_map.update(extra)
                    items.append(item_map)
                else:
                    items.append(_parse_scalar(rest, anchors))
            return items, index

        mapping: dict[str, Any] = {}
        while index < len(lines) and lines[index][0] == indent:
            cur_content = lines[index][1]
            if cur_content.startswith('- ') or cur_content == '-':
                break
            key, val_raw = _split_key_value(cur_content)
            index += 1
            anchor_name: str | None = None
            if val_raw and val_raw.startswith('&'):
                anchor_match = re.match(r'^&([A-Za-z0-9_.:-]+)(?:\s+(.*))?$', val_raw)
                if anchor_match:
                    anchor_name = anchor_match.group(1)
                    val_raw = (anchor_match.group(2) or '').strip()
            if val_raw:
                value = _parse_scalar(val_raw, anchors)
            elif index < len(lines) and lines[index][0] > indent:
                value, index = parse_block(index, indent + 1)
            else:
                value = {}
            if anchor_name is not None:
                anchors[anchor_name] = value
            if key == '<<' and isinstance(value, dict):
                for merged_k, merged_v in value.items():
                    mapping.setdefault(merged_k, dict(merged_v) if isinstance(merged_v, dict) else merged_v)
            else:
                mapping[key] = value
        return mapping, index

    parsed, _ = parse_block(0, 0)
    if not isinstance(parsed, dict):
        raise ValueError('Top-level Compose document must be a mapping')
    return parsed


def _env_map(environment: Any) -> dict[str, str]:
    if isinstance(environment, dict):
        return {str(key): '' if value is None else str(value) for key, value in environment.items()}
    if isinstance(environment, list):
        mapping: dict[str, str] = {}
        for item in environment:
            if isinstance(item, str):
                key, _, value = item.partition('=')
                mapping[key.strip()] = value.strip()
        return mapping
    return {}


def _env_keys(environment: Any) -> set[str]:
    return set(_env_map(environment))


def _network_names(networks: Any) -> list[str]:
    if isinstance(networks, list):
        return [str(item) for item in networks]
    if isinstance(networks, dict):
        return [str(key) for key in networks]
    return []


_BARE_SHARED_SERVICE_URL = re.compile(
    r'https?://(?:worker-native|worker|worker-pypsa|api):[0-9]+'
)
_LANE_INTERNAL_DNS_ENV_KEYS = (
    'CAPSTONE_WORKER_WAKE_URL',
    'CAPSTONE_FAMILY_HEALTH_URLS',
    'CAPSTONE_THINKING_PREVIEW_ORIGIN',
)


def check_compose_files(
    store_compose_path: Path = DEFAULT_STORE_COMPOSE,
    lane_compose_path: Path = DEFAULT_LANE_COMPOSE,
) -> list[GuardViolation]:
    violations: list[GuardViolation] = []
    store_doc = parse_compose_yaml(store_compose_path.read_text(encoding='utf-8'))
    lane_doc = parse_compose_yaml(lane_compose_path.read_text(encoding='utf-8'))

    store_services = store_doc.get('services') or {}
    store_volumes = store_doc.get('volumes') or {}
    for vol_name in ('postgres-data', 'object-data'):
        vol_cfg = store_volumes.get(vol_name)
        if not isinstance(vol_cfg, dict) or vol_cfg.get('external') is not True:
            violations.append(GuardViolation(
                'compose', 'store_volume_must_be_external',
                f'{store_compose_path}:volumes.{vol_name}',
                f'Volume {vol_name} in store-compose must be external: true to protect data on teardown.',
            ))
    disallowed_in_store = set(store_services) & {'api', 'worker', 'worker-native', 'worker-pypsa', 'general-pi', 'app'}
    if disallowed_in_store:
        violations.append(GuardViolation(
            'compose', 'store_contains_lane_service',
            str(store_compose_path),
            f'store-compose must contain only storage services, found: {sorted(disallowed_in_store)}',
        ))

    lane_services = lane_doc.get('services') or {}
    disallowed_in_lane = set(lane_services) & {'postgres', 'objects', 'objects-init'}
    if disallowed_in_lane:
        violations.append(GuardViolation(
            'compose', 'lane_contains_store_service',
            str(lane_compose_path),
            f'lane-compose must remain stateless without local store services, found: {sorted(disallowed_in_lane)}',
        ))

    pi_cfg = lane_services.get('general-pi')
    if not isinstance(pi_cfg, dict):
        violations.append(GuardViolation(
            'compose', 'lane_missing_general_pi', str(lane_compose_path), 'lane-compose must define general-pi.',
        ))
    else:
        if _env_map(pi_cfg.get('environment')).get('CAPSTONE_AUTONOMOUS_WORK') != '1':
            violations.append(GuardViolation(
                'compose', 'general_pi_autonomous_work_required',
                f'{lane_compose_path}:services.general-pi.environment',
                'Set CAPSTONE_AUTONOMOUS_WORK to "1" for execution progress.',
            ))
        pi_nets = _network_names(pi_cfg.get('networks'))
        if pi_nets != ['lane-internal']:
            violations.append(GuardViolation(
                'compose', 'general_pi_network_not_isolated',
                f'{lane_compose_path}:services.general-pi.networks',
                f'general-pi must attach only to [lane-internal], found {pi_nets}.',
            ))
        leaked_env = sorted(_env_keys(pi_cfg.get('environment')) & FORBIDDEN_PI_ENV_KEYS)
        if leaked_env:
            violations.append(GuardViolation(
                'compose', 'general_pi_forbidden_credentials',
                f'{lane_compose_path}:services.general-pi.environment',
                f'general-pi must not receive DB/S3 credentials: {leaked_env}.',
            ))

    api_cfg = lane_services.get('api')
    worker_cfg = lane_services.get('worker-native')
    if not isinstance(api_cfg, dict) or not isinstance(worker_cfg, dict):
        violations.append(GuardViolation(
            'compose', 'lane_missing_host_services', str(lane_compose_path), 'lane-compose must define api and worker-native.',
        ))
    else:
        if api_cfg.get('image') != worker_cfg.get('image'):
            violations.append(GuardViolation(
                'compose', 'lane_api_worker_image_mismatch',
                str(lane_compose_path),
                f'api ({api_cfg.get("image")}) and worker-native ({worker_cfg.get("image")}) must share the same image spec.',
            ))
        for svc_name, cfg in (('api', api_cfg), ('worker-native', worker_cfg)):
            if 'CAPSTONE_EXECUTION_LANE' not in _env_keys(cfg.get('environment')):
                violations.append(GuardViolation(
                    'compose', 'lane_missing_execution_lane_env',
                    f'{lane_compose_path}:services.{svc_name}.environment',
                    f'{svc_name} must configure CAPSTONE_EXECUTION_LANE.',
                ))

    shared_services = {
        svc_name: cfg for svc_name, cfg in lane_services.items()
        if svc_name != 'general-pi' and isinstance(cfg, dict) and 'shared-store' in _network_names(cfg.get('networks'))
    }
    if shared_services:
        for svc_name, cfg in shared_services.items():
            nets = cfg.get('networks')
            internal_cfg = nets.get('lane-internal') if isinstance(nets, dict) else None
            aliases = internal_cfg.get('aliases') if isinstance(internal_cfg, dict) else None
            if not isinstance(aliases, list) or not any(
                isinstance(alias, str) and '${CAPSTONE_EXECUTION_LANE}' in alias
                for alias in aliases
            ):
                violations.append(GuardViolation(
                    'compose', 'lane_missing_scoped_dns_alias',
                    f'{lane_compose_path}:services.{svc_name}.networks.lane-internal.aliases',
                    f'{svc_name} attaches to shared-store and must define a ${{CAPSTONE_EXECUTION_LANE}} alias on lane-internal.',
                ))
        for svc_name, cfg in lane_services.items():
            if not isinstance(cfg, dict):
                continue
            env_values = _env_map(cfg.get('environment'))
            for key in _LANE_INTERNAL_DNS_ENV_KEYS:
                raw_val = env_values.get(key, '')
                if not raw_val:
                    continue
                if _BARE_SHARED_SERVICE_URL.search(raw_val):
                    violations.append(GuardViolation(
                        'compose', 'lane_shared_dns_collision',
                        f'{lane_compose_path}:services.{svc_name}.environment.{key}',
                        f'{key} uses a bare shared-network service hostname; scope it with ${{CAPSTONE_EXECUTION_LANE}}.',
                    ))
    return violations


def scan_sql_diff(diff_text: str) -> list[GuardViolation]:
    """Inspect unified git diff for destructive SQL DDL statements."""
    violations: list[GuardViolation] = []
    current_file = ''
    current_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith('+++ b/'):
            current_file = raw[6:]
            continue
        if raw.startswith('@@ '):
            match = re.search(r'\+(\d+)', raw)
            current_line = int(match.group(1)) - 1 if match else 0
            continue
        if raw.startswith('+++') or raw.startswith('---') or raw.startswith('diff '):
            continue
        if raw.startswith('+'):
            current_line += 1
            if not current_file or current_file.endswith('.md') or any(part in current_file for part in _SKIP_SQL_PATH_PARTS):
                continue
            added = raw[1:]
            stripped = added.strip()
            if not stripped or stripped.startswith(('#', '--', '//')):
                continue
            for rule, pattern, msg in SQL_RULES:
                if pattern.search(added):
                    violations.append(GuardViolation(
                        'sql-diff', rule, f'{current_file}:{current_line}', f'{msg} Matched: {stripped[:120]}',
                    ))
        elif not raw.startswith('-'):
            current_line += 1
    return violations


def check_git_diff(base_ref: str, head_ref: str, *, repo_root: Path = REPO_ROOT) -> list[GuardViolation]:
    proc = subprocess.run(
        [
            'git', 'diff', '--unified=0', base_ref, head_ref, '--',
            'packages/capstone-agent/src', 'packages/capstone-control/src', 'deploy/intranet',
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    return scan_sql_diff(proc.stdout)


def check_runtime(project: str) -> list[GuardViolation]:
    """Check live Compose consumers after a configuration rollout, without reading secrets."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', project):
        return [GuardViolation('runtime', 'invalid_project', project, 'Invalid Compose project.')]
    roles = ('general-pi', 'worker-native', 'api')
    containers = [f'{project}-{role}-1' for role in roles]
    try:
        result = subprocess.run(
            ['docker', 'inspect', '--format', '{{.State.StartedAt}} {{.State.Health.Status}}', *containers],
            check=True, capture_output=True, text=True, timeout=20,
        )
        rows = result.stdout.splitlines()
        if len(rows) != len(roles) or any(not row.endswith(' healthy') for row in rows):
            raise ValueError('missing or unhealthy role')
        starts = [datetime.fromisoformat(row.split()[0].replace('Z', '+00:00')) for row in rows]
        stale = [role for role, start in zip(roles[1:], starts[1:]) if start <= starts[0]]
        if stale:
            return [GuardViolation('runtime', 'stale_executor_consumer', project,
                f"Verify executor identity before promotion. These services predate general-pi: {', '.join(stale)}.")]
        flag = subprocess.run(
            ['docker', 'exec', containers[0], 'sh', '-ec', 'test "$CAPSTONE_AUTONOMOUS_WORK" = 1'],
            capture_output=True, timeout=20,
        )
        if flag.returncode:
            return [GuardViolation('runtime', 'general_pi_autonomous_work_required', project,
                'Could not confirm CAPSTONE_AUTONOMOUS_WORK=1 on the running executor.')]
    except (OSError, ValueError, subprocess.SubprocessError):
        return [GuardViolation('runtime', 'runtime_unavailable', project,
            'Check Docker access and the health of general-pi, worker-native and api.')]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validate intranet split Compose stacks and canary schema safety.')
    parser.add_argument('--check-compose', action='store_true', help='Verify store-compose.yaml and lane-compose.yaml invariants')
    parser.add_argument('--store-compose', type=Path, default=DEFAULT_STORE_COMPOSE)
    parser.add_argument('--lane-compose', type=Path, default=DEFAULT_LANE_COMPOSE)
    parser.add_argument('--runtime-project', help='Check live executor settings and consumer startup order')
    parser.add_argument('--base', default=None, help='Base git ref (e.g., stable SHA) for SQL compatibility diff check')
    parser.add_argument('--head', default='HEAD', help='Candidate git ref (e.g., canary SHA)')
    parser.add_argument('--json', action='store_true', help='Emit JSON summary')
    args = parser.parse_args(argv)

    if not args.check_compose and not args.base:
        args.check_compose = True

    violations: list[GuardViolation] = []
    if args.runtime_project:
        violations.extend(check_runtime(args.runtime_project))
    if args.check_compose:
        violations.extend(check_compose_files(args.store_compose, args.lane_compose))
    if args.base:
        violations.extend(check_git_diff(args.base, args.head))

    if args.json:
        print(json.dumps({
            'ok': not violations,
            'violations': [item.to_document() for item in violations],
        }, ensure_ascii=False, indent=2))
    else:
        if not violations:
            print('canary-compatibility-guard: OK')
        else:
            for item in violations:
                print(f'ERROR [{item.scope}:{item.rule}] {item.location}: {item.message}', file=sys.stderr)
    return 0 if not violations else 1


if __name__ == '__main__':
    raise SystemExit(main())
