"""Deterministic checks over an application-approved, versioned result table.

The Domain Pack owns field meanings, scope, units and thresholds. Only trusted
application code supplies a run receipt and retrieves approved definitions.
"""
from __future__ import annotations

from copy import deepcopy
from collections.abc import Callable, Iterable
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


def _index(table, spec):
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
    return by_subject


def _check(by_subject, spec):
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


def _dependency(spec, by_subject, step):
    """Bind a claim to all table facts that can change its result or validity."""
    index, value = by_subject[spec.subject]
    inputs = step.get('inputs')
    if (not isinstance(inputs, dict) or not isinstance(inputs.get('scope_revision'), str)
            or not inputs['scope_revision'].strip()
            or not isinstance(inputs.get('arguments_sha256'), str)
            or not re.fullmatch(r'[0-9a-f]{64}', inputs['arguments_sha256'])
            or not isinstance(inputs.get('dependencies'), dict)
            or any(not isinstance(k, str) or not isinstance(v, str)
                   or not re.fullmatch(r'[0-9a-f]{128}', v)
                   for k, v in inputs['dependencies'].items())):
        return None
    # Rank depends on every value in the selected window. Value and threshold
    # claims depend on their own row after the whole window passes validation.
    selected = ([[key, item[0], str(item[1])] for key, item in sorted(by_subject.items())]
                if spec.operation == 'rank_desc' else [index, str(value)])
    return fingerprint({'spec': asdict(spec), 'values': selected,
                        'arguments_sha256': inputs['arguments_sha256'],
                        'scope_revision': inputs['scope_revision'],
                        'dependencies': inputs['dependencies']})


def _prior_result(old, claim, dependency, run):
    if (dependency is None or not isinstance(old, dict) or old.get('status') != 'verified'
            or old.get('input_valid') is not True or old.get('thread_id') != run['thread_id']
            or old.get('method_sha256') != run['method_sha256'] or old.get('approval') != run['approval']
            or old.get('dependency_sha256') != dependency or old.get('spec') != asdict(claim)):
        return None
    try:
        result = {key: old[key] for key in ('row_index', 'source_value', 'result')}
        if old.get('result_sha256') == fingerprint({'dependency': dependency, 'result': result}):
            return result
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        pass
    return None


def _valid_input(step, step_id):
    digest, inputs = step.get('input_sha256'), step.get('inputs')
    if (not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or not isinstance(inputs, dict) or inputs.get('step_id') != step_id):
        return False
    try:
        return fingerprint(inputs) == digest
    except (TypeError, ValueError, OverflowError, RecursionError):
        return False


def review_claims(uploads, run: dict, *, approved_claims: Callable[[dict], Iterable[Claim] | None],
                  max_bytes: int, prior: dict | None = None):
    """Reauthorize and retrieve the exact claim specs for this method/run.

    A human-readable explanation cannot supply any result or verification flag.
    The bounded reader holds one source table at a time.
    """
    run = deepcopy(run)
    prior = deepcopy(prior)
    if not run.get('approval') or type(max_bytes) is not int or max_bytes <= 0:
        raise PermissionError('approved run and processing budget required')
    specs = deepcopy(tuple(approved_claims(deepcopy(run)) or ()))
    if not specs or len({c.claim_id for c in specs}) != len(specs):
        raise ValueError('missing or duplicate claim definitions')
    def reauthorize():
        if tuple(approved_claims(deepcopy(run)) or ()) != specs:
            raise PermissionError('claim approval changed')

    previous = {}
    if (isinstance(prior, dict) and prior.get('schema') == 'capstone-claim-review/1'
            and prior.get('thread_id') == run['thread_id']
            and prior.get('method_sha256') == run['method_sha256']
            and prior.get('approval') == run['approval']
            and isinstance(prior.get('claims'), dict)):
        previous = prior['claims']
    report = {}
    reused, checked = [], []
    for step_id in dict.fromkeys(c.step_id for c in specs):
        reauthorize()
        step = run['steps'].get(step_id, {})
        reason, table = 'source_unavailable', None
        input_valid = step.get('status') == 'ok' and _valid_input(step, step_id)
        if step.get('status') == 'ok':
            if not input_valid:
                reason = 'source_unavailable'
            elif step.get('observation_only') is not False or step.get('coverage') != 'complete':
                reason = 'coverage_unverified'
            else:
                try:
                    table = _table(uploads, run['thread_id'], step['resource'], max_bytes)
                    reason = 'value_not_resolved'
                except OverflowError:
                    reason = 'partition_required'
                except (ValueError, KeyError, OSError, RecursionError, InvalidOperation):
                    reason = 'source_unavailable'
        indexes = {}
        for claim in (c for c in specs if c.step_id == step_id):
            row = {'spec': asdict(claim), 'status': 'draft', 'reason': reason,
                   'thread_id': run['thread_id'], 'method_sha256': run['method_sha256'],
                   'approval': run['approval'], 'input_sha256': step.get('input_sha256'),
                   'input_valid': input_valid,
                   'resource': deepcopy(step.get('resource'))}
            if table is not None:
                try:
                    group = (tuple(claim.rows_path), claim.window, claim.unit, claim.field,
                             claim.object_field, claim.window_field, claim.unit_field)
                    if group not in indexes:
                        indexes[group] = _index(table, claim)
                    by_subject = indexes[group]
                    dependency = _dependency(claim, by_subject, step)
                    old_result = _prior_result(previous.get(claim.claim_id), claim, dependency, run)
                    if old_result is not None:
                        result = old_result
                        reused.append(claim.claim_id)
                    else:
                        result = _check(by_subject, claim)
                        checked.append(claim.claim_id)
                    row = {**row, 'status': 'verified', **result, 'dependency_sha256': dependency,
                           'result_sha256': fingerprint({'dependency': dependency, 'result': result})}
                    row.pop('reason')
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    pass
            report[claim.claim_id] = row
        reauthorize()
    reauthorize()
    return {'schema': 'capstone-claim-review/1', 'claims': report,
            'thread_id': run['thread_id'], 'method_sha256': run['method_sha256'],
            'approval': run['approval'], 'evaluation': {'reused': reused, 'checked': checked},
            'status': 'ready' if all(c['status'] == 'verified' for c in report.values()) else 'draft'}


def compare_claims(before, after):
    """Return changed report slots, including removed and newly unresolved slots."""
    changes = {}
    for key in sorted(before['claims'].keys() | after['claims'].keys()):
        old, new = before['claims'].get(key), after['claims'].get(key)
        if old is None or new is None:
            reason = 'added' if old is None else 'removed'
        elif (fingerprint(old['spec']) != fingerprint(new['spec'])
              or (old.get('method_sha256') and new.get('method_sha256')
                  and old['method_sha256'] != new['method_sha256'])):
            reason = 'method_changed'
        elif old['status'] != 'verified' or new['status'] != 'verified':
            reason = 'review_required'
        elif fingerprint(old) == fingerprint(new):
            continue
        elif old['result'] != new['result']:
            reason = 'value_changed'
        else:
            reason = 'evidence_changed'
        changes[key] = {'reason': reason, 'before': old, 'after': new}
    return changes
