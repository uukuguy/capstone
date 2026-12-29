"""Per-instance progressive data-gateway dossier (verified recipes & data quirks).

Scoped strictly by (workspace, connection_id, instance_id). All stored items are
advisory prior knowledge — never Authority evidence for the current run.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from typing import Any, Mapping, NotRequired, Sequence, TypedDict

DOSSIER_SCHEMA = 'capstone-gateway-dossier/1'
PROPOSAL_SCHEMA = 'gateway-slice-view-proposal/1'
INSTANCE_PROFILE_RESOURCE = 'gateway://instance-profile/v1'
INSTANCE_PROFILE_SCHEMA = 'gateway-instance-profile/1'
MAX_RECIPES_PER_SCOPE = 120
MAX_QUIRKS_PER_SCOPE = 160
MAX_PROFILE_BYTES = 16384

_VOLATILE_PARAM_KEYS = frozenset({
    'start', 'end', 'start_time', 'end_time', 'begin_time', 'finish_time',
    'from', 'to', 'date', 'day', 'month', 'year', 'time_range', 'window',
    'cursor', 'offset', 'limit', 'page', 'page_size', 'after', 'before',
    'request_id', 'trace_id', 'client_call_id', 'token', 'authorization',
    'password', 'secret', 'api_key',
    'job_id', 'job_ref', 'preparation_ref', 'view_ref',
    'wait_seconds', 'max_initial_calls', 'background_if_incomplete',
    'inline_limit', 'retry_failed', 'background',
})

_NON_RECIPE_TOOL_PREFIXES = (
    'list_', 'search_', 'discover_', 'describe_', 'get_catalog', 'inspect_',
)

_PITFALL_ERROR_CODES = frozenset({
    'revalidation_required', 'schema_changed', 'out_of_scope',
    'column_not_found', 'table_not_found', 'unsupported_entity',
    'empty_window', 'invalid_metric', 'invalid_object',
})

_REVALIDATION_CODES = frozenset({'revalidation_required', 'schema_changed'})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_text(value: Any, limit: int = 256) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > limit:
        return None
    if any(ord(ch) < 32 or 127 <= ord(ch) <= 159 for ch in text):
        return None
    return text


def _scalar_id(value: Any, limit: int = 128) -> str | None:
    if type(value) is int:
        return str(value)
    return _clean_text(value, limit)


def _checked_scope(workspace: str, binding: Mapping[str, Any]) -> tuple[str, str, str]:
    ws = _clean_text(workspace, 512)
    conn = _clean_text(binding.get('connection_id'), 256) if isinstance(binding, Mapping) else None
    inst = _clean_text(binding.get('instance_id'), 256) if isinstance(binding, Mapping) else None
    if not ws or not conn or not inst:
        raise ValueError('invalid gateway dossier scope')
    return ws, conn, inst


def _digest(parts: Any, prefix: str) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return f'{prefix}_{hashlib.sha256(raw).hexdigest()[:20]}'


def _scrub_parameter_template(arguments: Any) -> dict[str, Any]:
    """Keep reusable non-temporal scalar/list query parameters; strip windows & secrets."""
    if not isinstance(arguments, Mapping):
        return {}
    template: dict[str, Any] = {}
    for raw_key, value in arguments.items():
        if len(template) >= 12:
            break
        key = _clean_text(raw_key, 64)
        if not key:
            continue
        lowered = key.lower()
        if lowered in _VOLATILE_PARAM_KEYS or any(
            frag in lowered for frag in ('token', 'secret', 'password', 'auth', 'time', 'date', 'cursor')
        ):
            continue
        if type(value) in (bool, int):
            template[key] = value
        elif isinstance(value, str):
            cleaned = _clean_text(value, 160)
            if cleaned is not None:
                template[key] = cleaned
        elif isinstance(value, list):
            items = []
            for elem in value[:12]:
                if type(elem) in (bool, int):
                    items.append(elem)
                elif isinstance(elem, str):
                    cleaned = _clean_text(elem, 96)
                    if cleaned is not None:
                        items.append(cleaned)
            if items:
                template[key] = items
    return template


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _extract_entities_and_metrics(data: Mapping[str, Any], arguments: Mapping[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    entities: dict[tuple[str, str], dict[str, str]] = {}
    metrics: dict[str, dict[str, Any]] = {}

    def add_entity(otype: Any, oid: Any, label: Any = None) -> None:
        oid_s = _scalar_id(oid)
        if not oid_s:
            return
        otype_s = _clean_text(otype, 64) or 'object'
        lbl_s = _clean_text(label, 128) or oid_s
        key = (otype_s, oid_s)
        existing = entities.get(key)
        if existing is None or (existing['label'] == oid_s and lbl_s != oid_s):
            entities[key] = {'object_type': otype_s, 'object_id': oid_s, 'label': lbl_s}

    def add_metric(mid: Any, label: Any = None, unit: Any = None, source_table: Any = None,
                   matched_by: Any = None, table_mismatch: Any = None) -> None:
        mid_s = _scalar_id(mid)
        if not mid_s:
            return
        entry = metrics.get(mid_s) or {'measurement_id': mid_s, 'label': mid_s}
        lbl_s = _clean_text(label, 128)
        if lbl_s:
            entry['label'] = lbl_s
        unit_s = _clean_text(unit, 32)
        if unit_s:
            entry['unit'] = unit_s
        tbl_s = _clean_text(source_table, 128)
        if tbl_s:
            entry['source_table'] = tbl_s
        mb_s = _clean_text(matched_by, 64)
        if mb_s:
            entry['matched_by'] = mb_s
        if table_mismatch is True:
            entry['catalog_table_mismatch'] = True
        metrics[mid_s] = entry

    obj = data.get('object')
    if isinstance(obj, Mapping):
        ref = _mapping(obj.get('object_ref'))
        add_entity(ref.get('object_type') or obj.get('object_type'), ref.get('object_id') or obj.get('object_id'), obj.get('name'))

    for key in ('object_ref', 'target_object'):
        ref = data.get(key)
        if isinstance(ref, Mapping):
            add_entity(ref.get('object_type'), ref.get('object_id'), ref.get('name') or data.get('object_name'))

    if data.get('object_id') is not None:
        add_entity(data.get('object_type'), data.get('object_id'), data.get('object_name') or data.get('name'))
    if arguments.get('object_id') is not None:
        add_entity(arguments.get('object_type'), arguments.get('object_id'), arguments.get('object_name'))
    elif isinstance(arguments.get('object_ids'), list):
        for oid in arguments['object_ids'][:6]:
            if oid is not None:
                add_entity(arguments.get('object_type'), oid, arguments.get('object_name'))
    elif arguments.get('object_code') is not None:
        add_entity(arguments.get('object_type'), arguments.get('object_code'), arguments.get('object_name'))

    for seq_key in ('series', 'measurements', 'metrics', 'bindings', 'resolved_metrics'):
        seq = data.get(seq_key)
        if not isinstance(seq, list):
            continue
        for item in seq[:24]:
            if not isinstance(item, Mapping):
                continue
            mid = item.get('measurement_id') or item.get('metric_id') or item.get('meas_id')
            ev = _mapping(item.get('source_evidence'))
            add_metric(
                mid,
                item.get('name') or item.get('label') or item.get('metric_name'),
                item.get('unit'),
                item.get('source_table') or item.get('defined_table') or ev.get('table'),
                item.get('matched_by'),
                item.get('catalog_table_mismatch'),
            )
            if isinstance(item.get('object_ref'), Mapping):
                oref = item['object_ref']
                add_entity(oref.get('object_type'), oref.get('object_id'), item.get('object_name'))
            elif item.get('object_id') is not None:
                add_entity(item.get('object_type'), item.get('object_id'), item.get('object_name'))

    arg_mids = arguments.get('measurement_ids') or arguments.get('metric_ids')
    if isinstance(arg_mids, list):
        for mid in arg_mids[:12]:
            add_metric(mid)
    elif arguments.get('measurement_id') is not None:
        add_metric(arguments.get('measurement_id'))
    elif arguments.get('metric_id') is not None:
        add_metric(arguments.get('metric_id'))

    return list(entities.values())[:6], list(metrics.values())[:12]


def _has_verified_data_payload(tool_name: str, data: Mapping[str, Any]) -> bool:
    """Return True when the tool executed a concrete data/view query with real output."""
    short = tool_name.split('__')[-1].lower()
    if any(short.startswith(prefix) for prefix in _NON_RECIPE_TOOL_PREFIXES):
        return False
    if 'slice_view' in short and short.startswith('run_'):
        return bool(data) and not data.get('ambiguous_candidates')
    for key in ('series', 'values', 'points', 'rows', 'records', 'measurements', 'result', 'summary', 'source_refs'):
        val = data.get(key)
        if isinstance(val, list) and len(val) > 0:
            return True
        if isinstance(val, Mapping) and len(val) > 0:
            return True
    return False


def _recipe_title(tool_name: str, entities: Sequence[Mapping[str, Any]], metrics: Sequence[Mapping[str, Any]],
                  template: Mapping[str, Any]) -> str:
    short = tool_name.split('__')[-1]
    view_id = _clean_text(template.get('view_id') or template.get('slice_view_id'), 80)
    if view_id:
        prefix = entities[0]['label'] + ' · ' if entities else ''
        return f'{prefix}切片视图 {view_id}'[:120]
    method = _clean_text(template.get('method') or template.get('query_method'), 64)
    head = entities[0]['label'] if entities else (method or short)
    if metrics:
        if len(metrics) == 1:
            return f'{head} · {metrics[0]["label"]}'[:120]
        return f'{head} · {method or short}（{len(metrics)} 项指标）'[:120]
    if method and head != method:
        return f'{head} · {method}'[:120]
    return f'{head} · {short}'[:120]


def extract_dossier_observations(
    content: Mapping[str, Any],
    receipt: Mapping[str, Any],
    *,
    call_trace: Mapping[str, Any] | None = None,
    catalog_revision: str | None = None,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Deterministically extract verified recipes, quirks, pitfalls, and revalidation triggers."""
    if not isinstance(content, Mapping) or not isinstance(receipt, Mapping):
        return {'recipes': [], 'quirks': [], 'invalidate_tools': []}

    tool_name = _clean_text(
        (call_trace or {}).get('tool_name')
        or receipt.get('tool')
        or (call_trace or {}).get('registered_tool_name'),
        160,
    ) or 'gateway_tool'
    arguments = _mapping((call_trace or {}).get('arguments'))
    observed_at = _clean_text(receipt.get('observed_at'), 64) or _now()
    output_sha = _clean_text(receipt.get('output_sha256'), 128)
    status = _clean_text(content.get('status'), 32) or 'unknown'
    data = _mapping(content.get('data'))
    provenance = _mapping(content.get('provenance'))
    resolved_rev = (
        _clean_text(catalog_revision, 128)
        or _clean_text((call_trace or {}).get('catalog_revision'), 128)
        or _clean_text(provenance.get('catalog_revision'), 128)
        or ''
    )
    scope = experience_scope(provenance)
    # Preserve the identifiers of legacy observations. New observations from
    # two sources on the same connection must not share receipts or pin counts.
    source_key = [scope['source_instance']] if scope['source_instance'] else []

    recipes: list[dict[str, Any]] = []
    quirks: list[dict[str, Any]] = []
    invalidate_tools: list[str] = []

    def add_quirk(quirk_type: str, target: str, title: str, summary: str, details: Mapping[str, Any] | None = None) -> None:
        target_s = _clean_text(target, 128) or tool_name
        qid = _digest([quirk_type, target_s, tool_name, *source_key], 'qrk')
        quirks.append({
            'id': qid,
            'kind': 'quirk',
            'quirk_type': quirk_type,
            'target': target_s,
            'title': (_clean_text(title, 120) or target_s),
            'summary': (_clean_text(summary, 240) or title)[:240],
            'tool': tool_name,
            'details': {k: v for k, v in (details or {}).items() if isinstance(k, str) and v is not None},
            'catalog_revision': resolved_rev,
            **scope,
            'observed_count': 1,
            'pinned': False,
            'status': 'active',
            'last_observed_at': observed_at,
        })

    # 1. Extract verified query recipe on successful non-empty data/view queries
    entities, metrics = _extract_entities_and_metrics(data, arguments)
    if status in ('ok', 'partial') and _has_verified_data_payload(tool_name, data):
        template = _scrub_parameter_template(arguments)
        for meta_key in ('data_source_id', 'method', 'view_id', 'slice_view_id', 'sample_seconds'):
            if meta_key not in template and data.get(meta_key) is not None:
                val = data.get(meta_key)
                if type(val) in (int, bool):
                    template[meta_key] = val
                elif isinstance(val, str) and _clean_text(val, 128):
                    template[meta_key] = _clean_text(val, 128)
        sample_grain = (
            data.get('sample_seconds')
            or (provenance.get('semantic_notes') or {}).get('sample_seconds')
            if isinstance(provenance.get('semantic_notes'), Mapping)
            else data.get('sample_seconds')
        )
        recipe_key = [
            tool_name.split('__')[-1],
            sorted(f"{e['object_type']}:{e['object_id']}" for e in entities),
            sorted(m['measurement_id'] for m in metrics),
            sorted((k, str(v)) for k, v in template.items()),
        ]
        if entities or metrics or template:
            recipes.append({
                'id': _digest([*recipe_key, *source_key], 'rcp'),
                'kind': 'recipe',
                'title': _recipe_title(tool_name, entities, metrics, template),
                'tool': tool_name,
                'entity_anchors': entities,
                'metric_bindings': metrics,
                'parameter_template': template,
                **({'sample_grain': sample_grain} if type(sample_grain) in (int, str) else {}),
                'catalog_revision': resolved_rev,
                **scope,
                'hit_count': 1,
                'pinned': False,
                'status': 'active',
                'last_verified_at': observed_at,
                'source_receipt_digests': [output_sha] if output_sha else [],
                **({'last_thread_id': _clean_text(thread_id, 128)} if _clean_text(thread_id, 128) else {}),
            })

    semantic_notes = provenance.get('semantic_notes')
    has_semantic_unit_default = bool(
        isinstance(semantic_notes, Mapping)
        and isinstance(semantic_notes.get('unit_convention'), Mapping)
        and _clean_text(semantic_notes['unit_convention'].get('domain_default'), 32)
    )

    # 2. Extract structured quirks from metric bindings & provenance.semantic_notes
    for m in metrics:
        mid = m['measurement_id']
        if m.get('catalog_table_mismatch') is True:
            defined = m.get('source_table') or '异构定义表'
            resolved_via = m.get('matched_by') or 'object_type_match'
            add_quirk(
                'table_mismatch',
                mid,
                f'指标 {mid} 目录表不一致（可正常查询）',
                f'指标 {m["label"]} ({mid}) 定义表为 {defined}，通过 {resolved_via} 挂接查询有效，勿误判缺表。',
                {'measurement_id': mid, 'defined_table': defined, 'resolved_via': resolved_via},
            )
        if m.get('unit') in ('unknown', 'UNKNOWN') and not has_semantic_unit_default:
            add_quirk(
                'unit_convention',
                mid,
                f'指标 {mid} 按行业缺省量纲解读',
                f'指标 {m["label"]} ({mid}) 未显式返回单位字段，按电网业内常规量纲解读。',
                {'measurement_id': mid, 'declared_unit': 'unknown'},
            )

    if isinstance(semantic_notes, Mapping):
        binding_notes = semantic_notes.get('binding_notes')
        if isinstance(binding_notes, list):
            for note in binding_notes[:12]:
                if not isinstance(note, Mapping):
                    continue
                target = _scalar_id(note.get('measurement_id') or note.get('target')) or tool_name
                kind = _clean_text(note.get('kind'), 48) or 'binding_resolution'
                summary = _clean_text(note.get('note') or note.get('summary'), 240)
                if summary:
                    add_quirk(
                        kind,
                        target,
                        f'{target} 绑定语义说明（{kind}）',
                        summary,
                        {
                            'defined_table': _clean_text(note.get('defined_table'), 128),
                            'resolved_via': _clean_text(note.get('resolved_via'), 64),
                        },
                    )
        unit_conv = semantic_notes.get('unit_convention')
        if isinstance(unit_conv, Mapping) and unit_conv.get('domain_default'):
            default_u = _clean_text(unit_conv.get('domain_default'), 32)
            if default_u:
                basis = _clean_text(unit_conv.get('basis'), 48) or 'grid_industry_default'
                basis_label = (
                    '国调业内缺省' if basis in {'grid_industry_default', 'industry_convention'}
                    else '源端显式声明' if basis == 'source_declared'
                    else basis
                )
                add_quirk(
                    'unit_convention',
                    tool_name,
                    f'网关默认量纲约定：{default_u}',
                    f'{tool_name.split("__")[-1]} 默认量纲为 {default_u}（依据：{basis_label}）。',
                    {'domain_default': default_u, 'declared': unit_conv.get('declared'), 'basis': basis},
                )
        sample_sec = semantic_notes.get('sample_seconds')
        window_sem = _clean_text(semantic_notes.get('window_semantics'), 64)
        tz = _clean_text(semantic_notes.get('timezone'), 64)
        if sample_sec is not None or window_sem:
            parts = []
            if type(sample_sec) is int:
                parts.append(f'采样周期 {sample_sec}s')
            if window_sem:
                parts.append(f'窗口边界 {window_sem}')
            if tz:
                parts.append(f'时区 {tz}')
            add_quirk(
                'time_grain',
                tool_name,
                f'时序采样与窗口语义（{tool_name.split("__")[-1]}）',
                '，'.join(parts),
                {'sample_seconds': sample_sec, 'window_semantics': window_sem, 'timezone': tz},
            )

    # 3. Extract structured pitfalls & revalidation triggers from error/gap codes
    error_candidates: list[tuple[str, str]] = []
    top_code = _clean_text(content.get('code') or data.get('code'), 64)
    if top_code:
        msg = _clean_text(content.get('message') or data.get('message') or content.get('error'), 200) or top_code
        error_candidates.append((top_code, msg))
    for gap_key in ('gaps', 'limitations', 'diagnostics'):
        items = content.get(gap_key) or data.get(gap_key)
        if isinstance(items, list):
            for item in items[:8]:
                if isinstance(item, Mapping):
                    code = _clean_text(item.get('code') or item.get('reason'), 64)
                    if code:
                        msg = _clean_text(item.get('message') or item.get('reason') or item.get('detail'), 200) or code
                        error_candidates.append((code, msg))

    for code, msg in error_candidates:
        if code in _REVALIDATION_CODES:
            invalidate_tools.append(tool_name)
        if code in _PITFALL_ERROR_CODES:
            add_quirk(
                'pitfall',
                f'{tool_name.split("__")[-1]}:{code}',
                f'避坑记录：{code}',
                f'调用 {tool_name.split("__")[-1]} 返回 {code}：{msg}',
                {'code': code, 'tool': tool_name},
            )

    return {'recipes': recipes, 'quirks': quirks, 'invalidate_tools': list(dict.fromkeys(invalidate_tools))}


class ExperienceScope(TypedDict):
    source_instance: str | None
    data_catalog_revision: NotRequired[str | None]
    schema_fingerprint: NotRequired[str | None]


def experience_scope(profile: Mapping[str, Any] | None) -> ExperienceScope:
    """Keep the data catalog and schema distinct from the frozen MCP publication."""
    info = profile or {}
    scope = ExperienceScope(source_instance=_clean_text(info.get('source_instance'), 128))
    if revision := _clean_text(info.get('catalog_revision'), 128):
        scope['data_catalog_revision'] = revision
    if fingerprint := _clean_text(info.get('schema_fingerprint'), 128):
        scope['schema_fingerprint'] = fingerprint
    return scope


def experience_current(item, *, source_instance=None, data_catalog_revision=None, schema_fingerprint=None):
    from .turn_policy import prior_eligible
    # Only a legacy, unscoped reader may use legacy unscoped experience.
    scoped = bool(source_instance or data_catalog_revision or schema_fingerprint)
    item_rev = item.get('data_catalog_revision') or None
    item_fp = item.get('schema_fingerprint') or None
    rev_ok = not scoped or item_rev is None or data_catalog_revision is None or item_rev == data_catalog_revision
    fp_ok = not scoped or item_fp is None or schema_fingerprint is None or item_fp == schema_fingerprint
    return prior_eligible(
        item.get('status', 'active') == 'active' and not item.get('revision_mismatch'),
        (item.get('source_instance') or None) == source_instance,
        rev_ok,
        fp_ok,
    )


def merge_dossier_item(existing: Mapping[str, Any] | None, incoming: Mapping[str, Any]) -> dict[str, Any]:
    """Idempotently merge a newly observed recipe or quirk into the persisted record."""
    if existing is None:
        return dict(incoming)
    merged = {**existing, **incoming}
    if 'source_instance' in incoming:
        for scope_key in ('data_catalog_revision', 'schema_fingerprint'):
            if scope_key not in incoming:
                merged.pop(scope_key, None)
    merged['pinned'] = bool(existing.get('pinned'))
    if existing.get('user_note') and not incoming.get('user_note'):
        merged['user_note'] = existing['user_note']
    if existing.get('kind') == 'recipe':
        old_digests = [d for d in (existing.get('source_receipt_digests') or ()) if isinstance(d, str)]
        new_digests = [d for d in (incoming.get('source_receipt_digests') or ()) if isinstance(d, str)]
        is_new_receipt = bool(new_digests) and any(d not in old_digests for d in new_digests)
        merged['hit_count'] = int(existing.get('hit_count') or 1) + (1 if is_new_receipt else 0)
        merged['source_receipt_digests'] = list(dict.fromkeys([*new_digests, *old_digests]))[:6]
        if existing.get('title') and len(str(existing['title'])) > len(str(incoming.get('title') or '')):
            # Preserve richer label if incoming lacked resolved Chinese names
            if '·' in str(existing['title']) and '（' in str(existing['title']) and '（' not in str(incoming.get('title') or ''):
                merged['title'] = existing['title']
    else:
        merged['observed_count'] = int(existing.get('observed_count') or 1) + 1
    return merged


def reconcile_item_revision(item: Mapping[str, Any], current_catalog_revision: str | None) -> dict[str, Any]:
    """Project live status against the current gateway catalog revision without mutating storage."""
    doc = dict(item)
    cur = _clean_text(current_catalog_revision, 128)
    stored = _clean_text(doc.get('catalog_revision'), 128)
    if cur and stored and cur != stored:
        doc['status'] = 'needs_revalidation'
        doc['revision_mismatch'] = True
    return doc


def normalize_instance_profile(raw: Any) -> dict[str, Any] | None:
    """Validate and bound a gateway://instance-profile/v1 payload for UI & prior consumption."""
    if not isinstance(raw, Mapping) or raw.get('schema') != INSTANCE_PROFILE_SCHEMA:
        return None
    if len(json.dumps(raw, ensure_ascii=False, separators=(',', ':')).encode()) > MAX_PROFILE_BYTES:
        return None

    profile: dict[str, Any] = {'schema': INSTANCE_PROFILE_SCHEMA}
    for key, limit in (
        ('instance_id', 128),
        ('instance_name', 128),
        ('active_source', 128),
        ('provider_id', 128),
        ('source_instance', 128),
        ('data_environment', 64),
        ('catalog_revision', 128),
        ('schema_fingerprint', 128),
        ('data_source_summary', 240),
    ):
        val = _clean_text(raw.get(key), limit)
        if val:
            profile[key] = val

    tc = raw.get('time_coverage')
    if isinstance(tc, Mapping):
        cov: dict[str, Any] = {}
        for key, limit in (('earliest', 64), ('latest', 64), ('default_timezone', 64), ('window_semantics', 64)):
            val = _clean_text(tc.get(key), limit)
            if val:
                cov[key] = val
        samples = tc.get('common_sample_seconds')
        if isinstance(samples, list):
            clean_samples = [s for s in samples[:8] if type(s) is int and 1 <= s <= 86400 * 366]
            if clean_samples:
                cov['common_sample_seconds'] = clean_samples
        if cov:
            profile['time_coverage'] = cov

    ucs = raw.get('unit_conventions')
    if isinstance(ucs, list):
        clean_ucs = []
        for item in ucs[:16]:
            if not isinstance(item, Mapping):
                continue
            domain = _clean_text(item.get('domain'), 64)
            default_unit = _clean_text(item.get('default_unit'), 32)
            if domain and default_unit:
                entry = {'domain': domain, 'default_unit': default_unit}
                note = _clean_text(item.get('note'), 160)
                if note:
                    entry['note'] = note
                clean_ucs.append(entry)
        if clean_ucs:
            profile['unit_conventions'] = clean_ucs

    domains = raw.get('entity_domains')
    if isinstance(domains, list):
        clean_domains = []
        for item in domains[:64]:
            if not isinstance(item, Mapping):
                continue
            otype = _clean_text(item.get('object_type'), 64)
            label = _clean_text(item.get('label'), 80) or otype
            if not otype:
                continue
            entry: dict[str, Any] = {'object_type': otype, 'label': label}
            table = _clean_text(item.get('source_table'), 128)
            if table:
                entry['source_table'] = table
            if type(item.get('approx_count')) is int and item['approx_count'] >= 0:
                entry['approx_count'] = item['approx_count']
            caps = item.get('primary_capabilities')
            if isinstance(caps, list):
                clean_caps = [c for c in (_clean_text(x, 80) for x in caps[:6]) if c]
                if clean_caps:
                    entry['primary_capabilities'] = clean_caps
            clean_domains.append(entry)
        if clean_domains:
            profile['entity_domains'] = clean_domains

    vvs = raw.get('verified_view_summary')
    if isinstance(vvs, Mapping):
        summary_doc: dict[str, Any] = {}
        if type(vvs.get('total_views')) is int and vvs['total_views'] >= 0:
            summary_doc['total_views'] = vvs['total_views']
        cov_list = vvs.get('coverage_by_entity')
        if isinstance(cov_list, list):
            clean_cov = []
            for item in cov_list[:16]:
                if not isinstance(item, Mapping):
                    continue
                etype = _clean_text(item.get('entity_type'), 64)
                if not etype:
                    continue
                c_entry: dict[str, Any] = {'entity_type': etype}
                if type(item.get('count')) is int and item['count'] >= 0:
                    c_entry['count'] = item['count']
                caps = item.get('capabilities')
                if isinstance(caps, list):
                    clean_caps = [c for c in (_clean_text(x, 80) for x in caps[:6]) if c]
                    if clean_caps:
                        c_entry['capabilities'] = clean_caps
                clean_cov.append(c_entry)
            if clean_cov:
                summary_doc['coverage_by_entity'] = clean_cov
        if summary_doc:
            profile['verified_view_summary'] = summary_doc

    return profile


def format_instance_profile_prior(profile: Mapping[str, Any] | None) -> str:
    """Format a compact L0 cold-start summary from gateway://instance-profile/v1 (<= 600 bytes)."""
    if not isinstance(profile, Mapping) or profile.get('schema') != INSTANCE_PROFILE_SCHEMA:
        return ''
    lines: list[str] = []
    head_parts = []
    if profile.get('active_source'):
        head_parts.append(f"活跃单源={profile['active_source']}")
    if profile.get('data_source_summary'):
        head_parts.append(str(profile['data_source_summary']))
    if profile.get('catalog_revision'):
        head_parts.append(f"rev={profile['catalog_revision']}")
    if head_parts:
        lines.append('【当前网关单源画像】' + ' · '.join(head_parts))
    tc = profile.get('time_coverage')
    if isinstance(tc, Mapping):
        bits = []
        if tc.get('earliest') or tc.get('latest'):
            bits.append(f"{str(tc.get('earliest') or '')[:10]}~{str(tc.get('latest') or '')[:10]}")
        if tc.get('default_timezone'):
            bits.append(str(tc['default_timezone']))
        if tc.get('window_semantics'):
            bits.append(str(tc['window_semantics']))
        samples = tc.get('common_sample_seconds')
        if isinstance(samples, list) and samples:
            bits.append('采样=' + '/'.join(
                f"{s // 3600}h" if s >= 3600 and s % 3600 == 0 else f"{s // 60}m" if s >= 60 and s % 60 == 0 else f"{s}s"
                for s in samples[:6]
            ))
        if bits:
            lines.append('时间覆盖与窗口：' + ' · '.join(bits))
    ucs = profile.get('unit_conventions')
    if isinstance(ucs, list) and ucs:
        unit_str = '、'.join(f"{u['domain']}={u['default_unit']}" for u in ucs[:8] if isinstance(u, Mapping) and u.get('domain') and u.get('default_unit'))
        if unit_str:
            lines.append(f'业内缺省量纲：{unit_str}')
    return '\n'.join(lines)


def build_slice_view_proposal(
    workspace: str,
    binding: Mapping[str, Any],
    recipe: Mapping[str, Any],
    quirks: Sequence[Mapping[str, Any]] = (),
    *,
    catalog_revision: str | None = None,
) -> dict[str, Any]:
    """Export a versioned gateway-slice-view-proposal/1 document for data-gateway review."""
    metric_ids = {m.get('measurement_id') for m in (recipe.get('metric_bindings') or ()) if isinstance(m, Mapping)}
    related = []
    for q in quirks:
        if not isinstance(q, Mapping):
            continue
        if q.get('target') in metric_ids or q.get('tool') == recipe.get('tool'):
            related.append({
                'kind': q.get('quirk_type') or 'note',
                'target': q.get('target'),
                'summary': q.get('summary'),
            })
    return {
        'schema': PROPOSAL_SCHEMA,
        'exported_at': _now(),
        'workspace': workspace,
        'gateway': {
            'connection_id': binding.get('connection_id'),
            'instance_id': binding.get('instance_id'),
            'catalog_revision': catalog_revision or recipe.get('catalog_revision') or '',
        },
        'recipe': {
            'recipe_id': recipe.get('id'),
            'title': recipe.get('title'),
            'tool': recipe.get('tool'),
            'entity_anchors': recipe.get('entity_anchors', []),
            'metric_bindings': recipe.get('metric_bindings', []),
            'parameter_template': recipe.get('parameter_template', {}),
            'verified_hit_count': int(recipe.get('hit_count') or 1),
            'last_verified_at': recipe.get('last_verified_at'),
            'source_receipt_digests': recipe.get('source_receipt_digests', []),
        },
        'related_quirks': related[:12],
    }


class SqliteGatewayDossierStore:
    """SQLite-backed per-instance verified recipes & data quirks store."""

    def __init__(self, path: Any) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("""CREATE TABLE IF NOT EXISTS gateway_dossier_item (
            workspace TEXT NOT NULL,
            connection TEXT NOT NULL,
            instance TEXT NOT NULL,
            kind TEXT NOT NULL,
            item_id TEXT NOT NULL,
            document TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (workspace, connection, instance, kind, item_id))""")
        return db

    def observe(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        content: Mapping[str, Any],
        receipt: Mapping[str, Any],
        *,
        call_trace: Mapping[str, Any] | None = None,
        catalog_revision: str | None = None,
        thread_id: str | None = None,
    ) -> int:
        scope = _checked_scope(workspace, binding)
        extracted = extract_dossier_observations(
            content, receipt, call_trace=call_trace, catalog_revision=catalog_revision, thread_id=thread_id
        )
        recipes = extracted['recipes']
        quirks = extracted['quirks']
        invalidate_tools = set(extracted['invalidate_tools'])
        if not recipes and not quirks and not invalidate_tools:
            return 0
        written = 0
        stamp = _now()
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for tool in invalidate_tools:
                rows = db.execute(
                    """SELECT item_id, document FROM gateway_dossier_item
                       WHERE workspace=? AND connection=? AND instance=? AND kind='recipe'""",
                    scope,
                ).fetchall()
                for item_id, raw_doc in rows:
                    doc = json.loads(raw_doc)
                    if doc.get('tool') == tool and doc.get('status') != 'needs_revalidation':
                        doc['status'] = 'needs_revalidation'
                        db.execute(
                            """UPDATE gateway_dossier_item SET document=?, updated_at=?
                               WHERE workspace=? AND connection=? AND instance=? AND kind='recipe' AND item_id=?""",
                            (json.dumps(doc, ensure_ascii=False), stamp, *scope, item_id),
                        )
                        written += 1

            for kind, items, cap in (('recipe', recipes, MAX_RECIPES_PER_SCOPE), ('quirk', quirks, MAX_QUIRKS_PER_SCOPE)):
                for item in items:
                    row = db.execute(
                        """SELECT document FROM gateway_dossier_item
                           WHERE workspace=? AND connection=? AND instance=? AND kind=? AND item_id=?""",
                        (*scope, kind, item['id']),
                    ).fetchone()
                    existing = json.loads(row[0]) if row else None
                    merged = merge_dossier_item(existing, item)
                    db.execute(
                        """INSERT INTO gateway_dossier_item (workspace, connection, instance, kind, item_id, document, updated_at)
                           VALUES (?,?,?,?,?,?,?)
                           ON CONFLICT(workspace, connection, instance, kind, item_id)
                           DO UPDATE SET document=excluded.document, updated_at=excluded.updated_at""",
                        (*scope, kind, item['id'], json.dumps(merged, ensure_ascii=False), stamp),
                    )
                    written += 1
                if items:
                    db.execute(
                        """DELETE FROM gateway_dossier_item
                           WHERE workspace=? AND connection=? AND instance=? AND kind=?
                           AND item_id NOT IN (
                               SELECT item_id FROM gateway_dossier_item
                               WHERE workspace=? AND connection=? AND instance=? AND kind=?
                               ORDER BY updated_at DESC LIMIT ?
                           )""",
                        (*scope, kind, *scope, kind, cap),
                    )
        return written

    def list_items(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        *,
        kind: str | None = None,
        current_catalog_revision: str | None = None,
        limit: int = 100,
    ) -> dict[str, list[dict[str, Any]]]:
        scope = _checked_scope(workspace, binding)
        limit = max(1, min(int(limit), 200))
        with closing(self._connect()) as db:
            if kind in ('recipe', 'quirk'):
                rows = db.execute(
                    """SELECT kind, document FROM gateway_dossier_item
                       WHERE workspace=? AND connection=? AND instance=? AND kind=?
                       ORDER BY updated_at DESC LIMIT ?""",
                    (*scope, kind, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT kind, document FROM gateway_dossier_item
                       WHERE workspace=? AND connection=? AND instance=?
                       ORDER BY updated_at DESC LIMIT ?""",
                    (*scope, limit * 2),
                ).fetchall()
        recipes: list[dict[str, Any]] = []
        quirks: list[dict[str, Any]] = []
        for row_kind, raw_doc in rows:
            doc = reconcile_item_revision(json.loads(raw_doc), current_catalog_revision)
            if row_kind == 'recipe':
                recipes.append(doc)
            elif row_kind == 'quirk':
                quirks.append(doc)
        recipes.sort(key=lambda d: (not bool(d.get('pinned')), d.get('status') == 'needs_revalidation', -int(d.get('hit_count') or 0)))
        quirks.sort(key=lambda d: (not bool(d.get('pinned')), d.get('status') == 'needs_revalidation', -int(d.get('observed_count') or 0)))
        return {'recipes': recipes[:limit], 'quirks': quirks[:limit]}

    def update_item(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        kind: str,
        item_id: str,
        patch: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        if kind not in ('recipe', 'quirk'):
            raise ValueError('invalid dossier item kind')
        scope = _checked_scope(workspace, binding)
        stamp = _now()
        with closing(self._connect()) as db, db:
            row = db.execute(
                """SELECT document FROM gateway_dossier_item
                   WHERE workspace=? AND connection=? AND instance=? AND kind=? AND item_id=?""",
                (*scope, kind, item_id),
            ).fetchone()
            if not row:
                return None
            doc = json.loads(row[0])
            if 'pinned' in patch:
                doc['pinned'] = bool(patch['pinned'])
            if 'user_note' in patch:
                note = _clean_text(patch['user_note'], 300) if patch['user_note'] else None
                if note:
                    doc['user_note'] = note
                else:
                    doc.pop('user_note', None)
            if 'status' in patch and patch['status'] in ('active', 'needs_revalidation'):
                doc['status'] = patch['status']
            db.execute(
                """UPDATE gateway_dossier_item SET document=?, updated_at=?
                   WHERE workspace=? AND connection=? AND instance=? AND kind=? AND item_id=?""",
                (json.dumps(doc, ensure_ascii=False), stamp, *scope, kind, item_id),
            )
            return doc

    def delete_item(self, workspace: str, binding: Mapping[str, Any], kind: str, item_id: str) -> bool:
        if kind not in ('recipe', 'quirk'):
            raise ValueError('invalid dossier item kind')
        scope = _checked_scope(workspace, binding)
        with closing(self._connect()) as db, db:
            cur = db.execute(
                """DELETE FROM gateway_dossier_item
                   WHERE workspace=? AND connection=? AND instance=? AND kind=? AND item_id=?""",
                (*scope, kind, item_id),
            )
        return cur.rowcount > 0

    def counts(self, workspace: str, binding: Mapping[str, Any]) -> dict[str, int]:
        scope = _checked_scope(workspace, binding)
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT kind, COUNT(*) FROM gateway_dossier_item
                   WHERE workspace=? AND connection=? AND instance=? GROUP BY kind""",
                scope,
            ).fetchall()
        out = {'recipes': 0, 'quirks': 0}
        for k, n in rows:
            if k == 'recipe':
                out['recipes'] = int(n)
            elif k == 'quirk':
                out['quirks'] = int(n)
        return out
