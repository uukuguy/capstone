"""Authoritative source provenance validation, immutability guards, staleness detection, and GB-scale slice bounds."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any
import uuid

MAX_INJECTED_SLICE_BYTES = 512 * 1024
MAX_INJECTED_ROWS = 1000
MAX_INLINE_DATA_URI_CHARS = 65536
VALID_SOURCE_KINDS = ('reviewed_retrieval', 'grid_authority', 'enterprise_resource', 'product_ref')


class SourceValidationError(ValueError):
    pass


class SourceImmutabilityError(ValueError):
    pass


def compute_source_fingerprint(canonical_identity: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest over authoritative source identity fields."""
    fields = (
        'kind',
        'result_id',
        'evidence_refs',
        'model_id',
        'model_revision',
        'resource_id',
        'version',
        'digest',
        'product_id',
        'attempt_id',
    )
    payload = {key: canonical_identity.get(key) for key in fields if canonical_identity.get(key) is not None}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _reject_full_file_base64(value: Any, *, depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(value, dict):
        if 'raw_base64' in value and value['raw_base64']:
            raise SourceValidationError('Full-file base64 payloads (raw_base64) are forbidden by GB-scale policy')
        for key, item in value.items():
            if isinstance(key, str) and key.endswith('_base64') and isinstance(item, str) and len(item) > MAX_INLINE_DATA_URI_CHARS:
                raise SourceValidationError(f'Oversized base64 field {key} forbidden by GB-scale policy')
            _reject_full_file_base64(item, depth=depth + 1)
    elif isinstance(value, list):
        for item in value:
            _reject_full_file_base64(item, depth=depth + 1)
    elif isinstance(value, str):
        if value.startswith('data:') and len(value) > MAX_INLINE_DATA_URI_CHARS:
            raise SourceValidationError('Inline data URI exceeds 64 KiB bounded limit')


def _check_serialized_budget(payload: Any) -> int:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(raw) > MAX_INJECTED_SLICE_BYTES:
        raise SourceValidationError(f'Injected slice size {len(raw)} exceeds MAX_INJECTED_SLICE_BYTES ({MAX_INJECTED_SLICE_BYTES})')
    return len(raw)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_verified_grid_source(projection: dict[str, Any], *, max_rows: int = MAX_INJECTED_ROWS) -> dict[str, Any]:
    """Validate a pandapower/pypsa result projection into a read-only verified source record."""
    if not isinstance(projection, dict):
        raise SourceValidationError('Grid authority projection must be an object')
    _reject_full_file_base64(projection)

    schema = projection.get('schema')
    if schema is not None and schema != 'capstone-result-projection/1.0':
        raise SourceValidationError(f'Unsupported grid projection schema: {schema}')

    result_id = str(projection.get('result_id') or '').strip()
    model_id = str(projection.get('model_id') or '').strip()
    model_revision = str(projection.get('model_revision') or '').strip()
    evidence_refs = projection.get('evidence_refs') or []
    result_ref = projection.get('result_ref')

    if not result_id or not model_id or not model_revision:
        raise SourceValidationError('Grid authority source requires result_id, model_id, and model_revision')
    if not evidence_refs and not result_ref:
        raise SourceValidationError('Grid authority source requires non-empty evidence_refs or result_ref')

    row_limit = min(max(1, int(max_rows)), MAX_INJECTED_ROWS)
    raw_rows = projection.get('rows')
    sliced_rows: list[Any] = []
    total_rows = int(projection.get('total_rows') or 0)
    truncated = bool(projection.get('truncated', False))

    if isinstance(raw_rows, list):
        total_rows = max(total_rows, len(raw_rows))
        if len(raw_rows) > row_limit:
            sliced_rows = raw_rows[:row_limit]
            truncated = True
        else:
            sliced_rows = raw_rows
    elif isinstance(projection.get('tables'), list):
        all_rows: list[Any] = []
        for table in projection['tables']:
            if isinstance(table, dict) and isinstance(table.get('rows'), list):
                all_rows.extend(table['rows'])
        total_rows = max(total_rows, len(all_rows))
        if len(all_rows) > row_limit:
            sliced_rows = all_rows[:row_limit]
            truncated = True
        else:
            sliced_rows = all_rows

    slice_payload = {
        'rows': sliced_rows,
        'summary': projection.get('summary'),
    }
    slice_bytes = _check_serialized_budget(slice_payload)
    if total_rows > len(sliced_rows):
        truncated = True

    display_label = str(
        projection.get('display_label')
        or (projection.get('presentation') or {}).get('group_title')
        or f'{model_id} ({result_id})'
    ).strip()

    canonical = {
        'kind': 'grid_authority',
        'result_id': result_id,
        'evidence_refs': list(evidence_refs),
        'model_id': model_id,
        'model_revision': model_revision,
        'attempt_id': projection.get('attempt_id'),
    }
    fingerprint = compute_source_fingerprint(canonical)
    return {
        'source_id': f'src_{uuid.uuid4().hex[:16]}',
        'kind': 'grid_authority',
        'trust': 'verified',
        'editable': False,
        'immutable_fingerprint': fingerprint,
        'display_label': display_label,
        'model_id': model_id,
        'model_revision': model_revision,
        'result_id': result_id,
        'result_ref': result_ref,
        'evidence_refs': list(evidence_refs),
        'attempt_id': projection.get('attempt_id'),
        'bounded_slice': {
            'total_rows': total_rows,
            'slice_rows': len(sliced_rows),
            'slice_bytes': slice_bytes,
            'truncated': truncated,
            'pointer_only': len(sliced_rows) == 0 and bool(result_ref),
            'rows': sliced_rows,
            'summary': projection.get('summary'),
        },
        'captured_at': _now_iso(),
    }


def build_verified_retrieval_source(payload: dict[str, Any], *, max_rows: int = MAX_INJECTED_ROWS) -> dict[str, Any]:
    """Validate reviewed_retrieval / general-pi / enterprise_resource provenance with GB-scale bounded slice guard."""
    if not isinstance(payload, dict):
        raise SourceValidationError('Retrieval source payload must be an object')
    _reject_full_file_base64(payload)

    kind = str(payload.get('kind') or 'reviewed_retrieval').strip()
    if kind not in ('reviewed_retrieval', 'enterprise_resource', 'product_ref'):
        raise SourceValidationError(f'Unsupported retrieval/resource source kind: {kind}')

    resource_id = str(payload.get('resource_id') or '').strip() or None
    version = payload.get('version')
    digest = str(payload.get('digest') or '').strip() or None
    product_id = str(payload.get('product_id') or '').strip() or None
    display_label = str(payload.get('display_label') or payload.get('title') or payload.get('file_name') or '').strip()

    has_resource_id = bool(resource_id and version is not None and digest)
    has_product_id = bool(product_id and digest)
    if not (has_resource_id or has_product_id):
        raise SourceValidationError('Source requires (resource_id + version + digest) or (product_id + digest)')
    if not display_label:
        raise SourceValidationError('Source requires non-empty display_label')

    row_limit = min(max(1, int(max_rows)), MAX_INJECTED_ROWS)
    raw_rows = payload.get('rows')
    if raw_rows is not None:
        if not isinstance(raw_rows, list):
            raise SourceValidationError('rows must be a list when provided')
        if len(raw_rows) > row_limit:
            raise SourceValidationError(f'Row count {len(raw_rows)} exceeds MAX_INJECTED_ROWS ({row_limit}); pre-slice on server')
    rows = raw_rows or []

    total_bytes = int(payload.get('total_bytes') or 0)
    total_rows = int(payload.get('total_rows') or len(rows))
    if total_rows < len(rows):
        total_rows = len(rows)

    slice_body = {
        'rows': rows,
        'columns': payload.get('columns'),
        'summary': payload.get('summary'),
    }
    slice_bytes = _check_serialized_budget(slice_body)
    if payload.get('slice_bytes') is not None and int(payload['slice_bytes']) > MAX_INJECTED_SLICE_BYTES:
        raise SourceValidationError('Declared slice_bytes exceeds MAX_INJECTED_SLICE_BYTES')

    truncated = bool(payload.get('truncated', False)) or (total_rows > len(rows)) or (total_bytes > slice_bytes)
    pointer_only = bool(payload.get('pointer_only', False)) or (len(rows) == 0 and total_bytes > 0)

    canonical = {
        'kind': kind,
        'resource_id': resource_id,
        'version': version,
        'digest': digest,
        'product_id': product_id,
        'attempt_id': payload.get('attempt_id'),
    }
    fingerprint = compute_source_fingerprint(canonical)
    return {
        'source_id': f'src_{uuid.uuid4().hex[:16]}',
        'kind': kind,
        'trust': 'verified',
        'editable': False,
        'immutable_fingerprint': fingerprint,
        'display_label': display_label,
        'resource_id': resource_id,
        'version': version,
        'digest': digest,
        'product_id': product_id,
        'attempt_id': payload.get('attempt_id'),
        'bounded_slice': {
            'total_bytes': total_bytes,
            'slice_bytes': slice_bytes,
            'total_rows': total_rows,
            'slice_rows': len(rows),
            'truncated': truncated,
            'pointer_only': pointer_only,
            'columns': payload.get('columns'),
            'rows': rows,
            'summary': payload.get('summary'),
        },
        'captured_at': _now_iso(),
    }


def verify_verified_sources_preserved(
    existing_sources: list[dict[str, Any]],
    candidate_sources: list[dict[str, Any]],
) -> None:
    """Ensure human/Copilot revisions never modify, forge, or silently drop verified upstream sources."""
    candidate_by_id: dict[str, dict[str, Any]] = {}
    for item in candidate_sources:
        if isinstance(item, dict) and item.get('source_id'):
            candidate_by_id[str(item['source_id'])] = item

    for existing in existing_sources:
        if not isinstance(existing, dict) or existing.get('trust') != 'verified':
            continue
        src_id = str(existing.get('source_id') or '')
        if not src_id or src_id not in candidate_by_id:
            raise SourceImmutabilityError(f'Verified source {src_id or "<unknown>"} cannot be removed outside rebind')
        candidate = candidate_by_id[src_id]
        expected_fp = existing.get('immutable_fingerprint')
        if not expected_fp or candidate.get('immutable_fingerprint') != expected_fp:
            raise SourceImmutabilityError(f'Verified source {src_id} immutable_fingerprint mismatch')
        if compute_source_fingerprint(candidate) != expected_fp:
            raise SourceImmutabilityError(f'Verified source {src_id} identity fields tampered')


def evaluate_sources_freshness(
    sources: list[dict[str, Any]],
    *,
    current_model_revisions: dict[str, str] | None = None,
    current_resource_versions: dict[str, int | str] | None = None,
    current_product_digests: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compare bound verified sources against current Authority revisions and resource/product versions."""
    model_revs = current_model_revisions or {}
    resource_vers = current_resource_versions or {}
    product_digests = current_product_digests or {}

    evaluated: list[dict[str, Any]] = []
    stale_count = 0

    for src in sources:
        if not isinstance(src, dict):
            continue
        item = dict(src)
        kind = item.get('kind')
        freshness = 'unknown'
        stale_reason: str | None = None
        latest_ref: str | None = None

        if kind == 'grid_authority':
            model_id = str(item.get('model_id') or '')
            bound_rev = str(item.get('model_revision') or '')
            if model_id and model_id in model_revs:
                current_rev = str(model_revs[model_id])
                if current_rev != bound_rev:
                    freshness = 'stale'
                    stale_reason = '电网模型修订已更新'
                    latest_ref = current_rev
                else:
                    freshness = 'current'
        else:
            res_id = str(item.get('resource_id') or '')
            prod_id = str(item.get('product_id') or '')
            bound_ver = item.get('version')
            bound_digest = item.get('digest')

            if res_id and res_id in resource_vers:
                current_ver = resource_vers[res_id]
                if str(current_ver) != str(bound_ver):
                    freshness = 'stale'
                    stale_reason = '上游检索资源版本已更新'
                    latest_ref = str(current_ver)
                else:
                    freshness = 'current'

            digest_key = prod_id or res_id
            if freshness != 'stale' and digest_key and digest_key in product_digests:
                current_digest = str(product_digests[digest_key])
                if bound_digest and current_digest != str(bound_digest):
                    freshness = 'stale'
                    stale_reason = '上游数据摘要已更新'
                    latest_ref = current_digest
                else:
                    freshness = 'current'

        if freshness == 'stale':
            stale_count += 1
        item['freshness'] = freshness
        if stale_reason:
            item['stale_reason'] = stale_reason
        if latest_ref:
            item['latest_ref'] = latest_ref
        evaluated.append(item)

    return {
        'has_stale_sources': stale_count > 0,
        'stale_count': stale_count,
        'sources': evaluated,
    }
