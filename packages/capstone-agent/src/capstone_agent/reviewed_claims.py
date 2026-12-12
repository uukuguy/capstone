"""Deterministic checks over an application-approved, versioned result table.

The Domain Pack owns field meanings, scope, units and thresholds. Only trusted
application code supplies a run receipt and retrieves approved definitions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re

from .data_gateway_mcp import fingerprint


@dataclass(frozen=True)
class Claim:
    claim_id: str
    step_id: str
    subject: str
    window: str
    unit: str
    field: str
    operation: str = 'value'
    threshold: str | None = None
    object_field: str = 'object'
    window_field: str = 'window'
    unit_field: str = 'unit'
    rows_path: tuple[str, ...] = ('rows',)


def _number(value):
    if (type(value) not in (int, float, str, Decimal) or len(str(value)) > 128
            or not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?', str(value))):
        raise ValueError('invalid quantity')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('invalid quantity')
    return result


def _table(uploads, thread, resource, max_bytes):
    key, version = resource['resource_id'], resource['version']
    if resource['thread_id'] != thread or uploads.published(thread, key, version=version) != resource:
        raise ValueError('unknown resource')
    if resource['size_bytes'] > max_bytes:
        raise OverflowError('partition required')
    data = bytearray()
    for part in uploads.read(thread, key, version=version):
        if len(data) + len(part) > max_bytes:
            raise OverflowError('partition required')
        data.extend(part)
    if len(data) != resource['size_bytes'] or sha256(data).hexdigest() != resource['sha256']:
        raise ValueError('resource changed')
    return json.loads(data, parse_float=Decimal)


def _check(table, spec):
    if not all(isinstance(v, str) and v.strip() for v in (
            spec.subject, spec.window, spec.unit, spec.field, spec.object_field,
            spec.window_field, spec.unit_field)):
        raise ValueError('missing context')
    rows = table
    for segment in spec.rows_path:
        rows = rows[segment]
    if not isinstance(rows, list):
        raise ValueError('table required')
    by_subject = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row[spec.window_field], str):
            raise ValueError('unscoped row')
        if row[spec.window_field] != spec.window:
            continue
        obj = row[spec.object_field]
        if (not isinstance(obj, str) or not obj.strip() or obj in by_subject
                or row[spec.unit_field] != spec.unit):
            raise ValueError('ambiguous table')
        by_subject[obj] = (index, _number(row[spec.field]))
    index, value = by_subject[spec.subject]
    if spec.operation == 'above':
        result = value > _number(spec.threshold)
    elif spec.operation == 'rank_desc' and spec.threshold is None:
        result = 1 + sum(other > value for _, other in by_subject.values())
    elif spec.operation == 'value' and spec.threshold is None:
        result = str(value)
    else:
        raise ValueError('unsupported transform')
    return {'row_index': index, 'source_value': str(value), 'result': result}


def review_claims(uploads, run, *, approved_claims, max_bytes):
    """Reauthorize and retrieve the exact claim specs for this method/run.

    A human-readable explanation cannot supply any result or verification flag.
    The bounded reader holds one source table at a time.
    """
    if not run.get('approval') or type(max_bytes) is not int or max_bytes <= 0:
        raise PermissionError('approved run and processing budget required')
    specs = approved_claims(run)
    if not specs or len({c.claim_id for c in specs}) != len(specs):
        raise ValueError('missing or duplicate claim definitions')
    report = {}
    for step_id in dict.fromkeys(c.step_id for c in specs):
        step = run['steps'].get(step_id, {})
        reason, table = 'source_unavailable', None
        if step.get('status') == 'ok':
            if step['observation_only'] or step['coverage'] != 'complete':
                reason = 'coverage_unverified'
            else:
                try:
                    table = _table(uploads, run['thread_id'], step['resource'], max_bytes)
                    reason = 'value_not_resolved'
                except OverflowError:
                    reason = 'partition_required'
                except (ValueError, KeyError, OSError, RecursionError, InvalidOperation):
                    reason = 'source_unavailable'
        for claim in (c for c in specs if c.step_id == step_id):
            row = {'spec': asdict(claim), 'status': 'draft', 'reason': reason}
            if table is not None:
                try:
                    checked = _check(table, claim)
                    row = {'spec': asdict(claim), 'status': 'verified', **checked,
                           'resource': step['resource'], 'input_sha256': step['input_sha256'],
                           'method_sha256': run['method_sha256'], 'approval': run['approval']}
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    pass
            report[claim.claim_id] = row
    return {'schema': 'capstone-claim-review/1', 'claims': report,
            'status': 'ready' if all(c['status'] == 'verified' for c in report.values()) else 'draft'}


def compare_claims(before, after):
    """Return changed report slots, including removed and newly unresolved slots."""
    changes = {}
    for key in sorted(before['claims'].keys() | after['claims'].keys()):
        old, new = before['claims'].get(key), after['claims'].get(key)
        if fingerprint(old) == fingerprint(new):
            continue
        if old is None or new is None:
            reason = 'added' if old is None else 'removed'
        elif old['status'] != 'verified' or new['status'] != 'verified':
            reason = 'review_required'
        elif fingerprint(old['spec']) != fingerprint(new['spec']) or old['method_sha256'] != new['method_sha256']:
            reason = 'method_changed'
        elif old['result'] != new['result']:
            reason = 'value_changed'
        else:
            reason = 'evidence_changed'
        changes[key] = {'reason': reason, 'before': old, 'after': new}
    return changes
