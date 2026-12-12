"""Domain-neutral tabular data profiling and bounded sampling over readonly gateway calls."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any

from .data_gateway_mcp import GatewayError
from .gateway_connections_runtime import invoke_readonly_gateway_tool


PROFILE_SCHEMA = 'capstone-data-profile/1'
_PROFILE_ALLOWED_KEYS = frozenset({'connection_id', 'tool_name', 'arguments', 'timeout_ms', 'time_column'})
_TEMPORAL_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$'
)


def extract_tabular_data(payload: object) -> tuple[list[str], list[list[Any]]]:
    """Normalize structured columns/rows or record lists into (columns, rows)."""
    if not isinstance(payload, dict):
        raise ValueError('not_tabular')
    target = payload.get('data') if isinstance(payload.get('data'), dict) else payload
    if not isinstance(target, dict):
        raise ValueError('not_tabular')

    columns = target.get('columns')
    rows = target.get('rows')
    if isinstance(columns, list) and isinstance(rows, list):
        col_names = [str(col) for col in columns]
        if not col_names:
            raise ValueError('not_tabular')
        normalized_rows: list[list[Any]] = []
        for row in rows:
            if isinstance(row, list):
                padded = list(row[:len(col_names)])
                if len(padded) < len(col_names):
                    padded.extend([None] * (len(col_names) - len(padded)))
                normalized_rows.append(padded)
            elif isinstance(row, dict):
                normalized_rows.append([row.get(col) for col in col_names])
            else:
                raise ValueError('not_tabular')
        return col_names, normalized_rows

    records = None
    for key in ('rows', 'records', 'items'):
        candidate = target.get(key)
        if isinstance(candidate, list) and all(isinstance(item, dict) for item in candidate):
            records = candidate
            break
    if records is None or not records:
        raise ValueError('not_tabular')
    seen_cols: list[str] = []
    seen_set: set[str] = set()
    for rec in records:
        for k in rec.keys():
            ks = str(k)
            if ks not in seen_set:
                seen_set.add(ks)
                seen_cols.append(ks)
    return seen_cols, [[rec.get(col) for col in seen_cols] for rec in records]


def _quantile(sorted_vals: list[float], q: float) -> float:
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    low = int(math.floor(pos))
    high = int(math.ceil(pos))
    if low == high:
        return sorted_vals[low]
    frac = pos - low
    return sorted_vals[low] * (1.0 - frac) + sorted_vals[high] * frac


def _is_temporal_str(value: object) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not _TEMPORAL_RE.fullmatch(text):
        return False
    try:
        datetime.fromisoformat(text.replace('Z', '+00:00'))
        return True
    except ValueError:
        return False


def profile_table_data(
    columns: list[str],
    rows: list[list[Any]],
    *,
    time_column: str | None = None,
    max_sample_values: int = 5,
) -> dict[str, Any]:
    """Compute bounded domain-neutral statistical & coverage metrics on tabular data."""
    row_count = len(rows)
    col_profiles: list[dict[str, Any]] = []
    key_candidates: list[str] = []
    detected_time_col: str | None = None

    for idx, name in enumerate(columns):
        non_null = [row[idx] for row in rows if row[idx] is not None and row[idx] != '']
        non_null_count = len(non_null)
        null_count = row_count - non_null_count
        null_rate = round(null_count / row_count, 6) if row_count else 0.0

        seen_distinct: list[Any] = []
        distinct_keys: set[str] = set()
        for val in non_null:
            key = repr((type(val).__name__, val))
            if key not in distinct_keys:
                distinct_keys.add(key)
                seen_distinct.append(val)
        distinct_count = len(seen_distinct)
        uniqueness_ratio = round(distinct_count / non_null_count, 6) if non_null_count else 0.0
        is_key_candidate = bool(row_count > 0 and null_count == 0 and distinct_count == row_count)
        if is_key_candidate:
            key_candidates.append(name)

        bool_vals = [v for v in non_null if isinstance(v, bool)]
        num_vals = [float(v) for v in non_null if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))]
        temp_vals = [str(v).strip() for v in non_null if _is_temporal_str(v)]
        str_vals = [v for v in non_null if isinstance(v, str)]

        if non_null_count == 0:
            inferred_type = 'empty'
        elif len(bool_vals) == non_null_count:
            inferred_type = 'boolean'
        elif len(num_vals) == non_null_count:
            inferred_type = 'integer' if all(isinstance(v, int) and not isinstance(v, bool) for v in non_null) else 'numeric'
        elif len(temp_vals) == non_null_count:
            inferred_type = 'temporal'
            if detected_time_col is None:
                detected_time_col = name
        elif len(str_vals) == non_null_count:
            inferred_type = 'string'
        else:
            inferred_type = 'mixed'

        entry: dict[str, Any] = {
            'name': name,
            'inferred_type': inferred_type,
            'non_null_count': non_null_count,
            'null_count': null_count,
            'null_rate': null_rate,
            'distinct_count': distinct_count,
            'uniqueness_ratio': uniqueness_ratio,
            'is_key_candidate': is_key_candidate,
        }
        if inferred_type in {'integer', 'numeric'} and num_vals:
            sorted_nums = sorted(num_vals)
            zero_count = sum(1 for v in num_vals if v == 0.0)
            entry['numeric'] = {
                'zero_count': zero_count,
                'zero_rate': round(zero_count / len(num_vals), 6),
                'min': sorted_nums[0],
                'max': sorted_nums[-1],
                'mean': round(sum(sorted_nums) / len(sorted_nums), 6),
                'p05': round(_quantile(sorted_nums, 0.05), 6),
                'p50': round(_quantile(sorted_nums, 0.50), 6),
                'p95': round(_quantile(sorted_nums, 0.95), 6),
            }
        else:
            entry['sample_values'] = [
                str(v)[:120] if isinstance(v, str) else v
                for v in seen_distinct[:max_sample_values]
            ]
        col_profiles.append(entry)

    active_time_col = time_column if time_column is not None else detected_time_col
    time_coverage = None
    time_coverage_limitations = []
    if active_time_col is not None and active_time_col not in columns:
        time_coverage_limitations.append('time_column_not_found')
    elif active_time_col is not None:
        t_idx = columns.index(active_time_col)
        t_vals = [row[t_idx] for row in rows if row[t_idx] is not None and row[t_idx] != '']
        parsed = []
        kinds = set()
        for value in t_vals:
            if not _is_temporal_str(value):
                time_coverage_limitations.append('invalid_time_value')
                continue
            raw = value.strip()
            dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            kind = 'date' if len(raw) == 10 else ('aware' if dt.utcoffset() is not None else 'naive')
            kinds.add(kind)
            parsed.append((dt.astimezone(timezone.utc) if kind == 'aware' else dt, raw))
        if len(kinds) > 1:
            time_coverage_limitations.append('mixed_time_types')
        if 'naive' in kinds:
            time_coverage_limitations.append('timezone_missing')
        if parsed and not time_coverage_limitations:
            parsed.sort(key=lambda item: (item[0], item[1]))
            time_coverage = {
                'column': active_time_col,
                'min_timestamp': parsed[0][1],
                'max_timestamp': parsed[-1][1],
                'distinct_timestamps': len({item[0] for item in parsed}),
            }

    return {
        'row_count': row_count,
        'column_count': len(columns),
        'key_candidates': key_candidates,
        'time_coverage': time_coverage,
        **({'time_coverage_limitations': list(dict.fromkeys(time_coverage_limitations))}
           if time_coverage_limitations else {}),
        'columns': col_profiles,
    }


def profile_readonly_gateway_tool(registry, document: object) -> dict[str, Any]:
    """Execute one readonly gateway tool and compute bounded tabular quality/coverage statistics."""
    if (not isinstance(document, dict) or not {'connection_id', 'tool_name'} <= set(document)
            or set(document) - _PROFILE_ALLOWED_KEYS):
        raise GatewayError('gateway_connection_input_invalid')
    time_column = document.get('time_column')
    if time_column is not None and (not isinstance(time_column, str) or not 0 < len(time_column) <= 128):
        raise GatewayError('gateway_connection_input_invalid')

    invoke_doc = {key: value for key, value in document.items() if key != 'time_column'}
    invoked = invoke_readonly_gateway_tool(registry, invoke_doc)
    try:
        columns, rows = extract_tabular_data(invoked['result'])
    except ValueError:
        raise GatewayError('gateway_output_not_tabular') from None

    profile = profile_table_data(columns, rows, time_column=time_column)
    return {
        'schema': PROFILE_SCHEMA,
        'ok': True,
        'connection_id': invoked['connection_id'],
        'tool_name': invoked['tool_name'],
        'read_only_verified': True,
        'duration_ms': invoked['duration_ms'],
        'result_sha256': invoked['result_sha256'],
        'profile': profile,
        'provenance': invoked['provenance'],
    }
