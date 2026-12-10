"""Spillover storage, unified DataHandle envelopes, and multi-step RetrievalPlan runner."""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time
from typing import Any

from .application_capacity import limits
from .data_gateway_mcp import GatewayError, encode
from .gateway_connections_runtime import invoke_readonly_gateway_tool


RETRIEVAL_PLAN_SCHEMA = 'capstone-retrieval-plan/1'
RETRIEVAL_RECEIPT_SCHEMA = 'capstone-retrieval-plan-receipt/1'
DATA_HANDLE_SCHEMA = 'capstone-data-handle/1'
ARTIFACT_ID_PATTERN = re.compile(r'^rart_[a-f0-9]{24}$')
_STEP_ID_PATTERN = re.compile(r'^[A-Za-z0-9_.:-]{1,64}$')
_TEMPLATE_REF_PATTERN = re.compile(r'^\$\{([A-Za-z0-9_.-]{1,128})\}$')
_PARTIAL_TEMPLATE_PATTERN = re.compile(r'\$\{[^}]*\}')
_PLAN_KEYS = frozenset({'schema', 'params', 'steps'})
_STEP_KEYS = frozenset({
    'step_id', 'connection_id', 'tool_name', 'args_template',
    'required_columns', 'on_empty', 'timeout_ms',
    'allow_artifact_spillover', 'continue_on_error',
})


class ReadonlyArtifactStore:
    """Bounded, symlink-safe local spillover storage for readonly gateway invoke results."""

    def __init__(self, root: Path, *, max_items: int = 64) -> None:
        self.root = Path(root)
        self.max_items = max_items
        self._lock = threading.Lock()
        self._order: OrderedDict[str, tuple[str, str]] = OrderedDict()
        if self.root.is_symlink():
            raise ValueError('readonly artifact root cannot be a symlink')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)

    def _atomic_write(self, path: Path, data: bytes) -> None:
        fd, tmp_name = os.pipe() if False else (0, '')  # placeholder typing
        import tempfile
        fd, tmp_name = tempfile.mkstemp(prefix='.rart-', dir=self.root)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, path)
        finally:
            Path(tmp_name).unlink(missing_ok=True)

    def put(self, data: bytes, *, media_type: str = 'application/json; charset=utf-8') -> dict[str, Any]:
        max_bytes = limits.artifact_file_bytes
        if len(data) > max_bytes:
            raise GatewayError('gateway_response_too_large')
        digest = sha256(data).hexdigest()
        artifact_id = 'rart_' + secrets.token_hex(12)
        blob_path = self.root / f'{artifact_id}.blob'
        meta_path = self.root / f'{artifact_id}.json'
        created_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        meta_bytes = encode({
            'artifact_id': artifact_id,
            'sha256': digest,
            'byte_length': len(data),
            'media_type': media_type,
            'created_at': created_at,
        })
        with self._lock:
            self._atomic_write(blob_path, data)
            self._atomic_write(meta_path, meta_bytes)
            self._order[artifact_id] = (digest, media_type)
            while len(self._order) > self.max_items:
                old_id, _ = self._order.popitem(last=False)
                (self.root / f'{old_id}.blob').unlink(missing_ok=True)
                (self.root / f'{old_id}.json').unlink(missing_ok=True)
        return {
            'artifact_id': artifact_id,
            'download_path': f'/gateway-connections/readonly-artifacts/{artifact_id}',
            'sha256': digest,
            'byte_length': len(data),
            'media_type': media_type,
            'created_at': created_at,
        }

    def get(self, artifact_id: str) -> tuple[bytes, str, str]:
        if not isinstance(artifact_id, str) or not ARTIFACT_ID_PATTERN.fullmatch(artifact_id):
            raise ValueError('invalid_artifact_id')
        if self.root.is_symlink():
            raise PermissionError('symlink_not_allowed')
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
        blob_path = self.root / f'{artifact_id}.blob'
        meta_path = self.root / f'{artifact_id}.json'
        fd = None
        try:
            fd = os.open(str(blob_path), flags)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise PermissionError('path_not_allowed')
            max_bytes = limits.artifact_file_bytes
            if st.st_size > max_bytes:
                raise OverflowError('file_too_large')
            with os.fdopen(fd, 'rb') as stream:
                fd = None
                data = stream.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise OverflowError('file_too_large')
        finally:
            if fd is not None:
                os.close(fd)

        expected_sha = sha256(data).hexdigest()
        media_type = 'application/json; charset=utf-8'
        meta_fd = None
        try:
            meta_fd = os.open(str(meta_path), flags)
            with os.fdopen(meta_fd, 'rb') as mstream:
                meta_fd = None
                meta = json.loads(mstream.read(8192))
            if isinstance(meta, dict):
                if isinstance(meta.get('media_type'), str):
                    media_type = meta['media_type']
                if isinstance(meta.get('sha256'), str) and meta['sha256'] != expected_sha:
                    raise PermissionError('artifact_integrity_failed')
        except FileNotFoundError:
            pass
        finally:
            if meta_fd is not None:
                os.close(meta_fd)
        return data, expected_sha, media_type


def _lookup_param(params: dict[str, Any], expr: str) -> Any:
    parts = expr.split('.')
    if parts[0] == 'params' and 'params' not in params and len(parts) > 1:
        parts = parts[1:]
    current: Any = params
    for segment in parts:
        if not isinstance(current, dict) or segment not in current:
            raise GatewayError('gateway_connection_input_invalid')
        current = current[segment]
    return current


def render_args_template(template: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Resolve exact ${field} placeholders strictly without string interpolation."""
    if not isinstance(template, dict) or not isinstance(params, dict):
        raise GatewayError('gateway_connection_input_invalid')

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {key: _walk(val) for key, val in node.items()}
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, str):
            exact = _TEMPLATE_REF_PATTERN.fullmatch(node)
            if exact:
                return _lookup_param(params, exact.group(1))
            if _PARTIAL_TEMPLATE_PATTERN.search(node):
                raise GatewayError('gateway_connection_input_invalid')
            return node
        return node

    rendered = _walk(template)
    try:
        encode(rendered)
    except (TypeError, ValueError):
        raise GatewayError('gateway_connection_input_invalid') from None
    return rendered


def build_data_handle(
    *,
    source_kind: str,
    ref: str,
    sha256_hex: str,
    byte_length: int,
    media_type: str,
    schema_summary: dict[str, Any] | None,
    observed_at: str,
) -> dict[str, Any]:
    """Construct a canonical domain-neutral DataHandle provenance envelope."""
    return {
        'schema': DATA_HANDLE_SCHEMA,
        'source_kind': source_kind,
        'ref': ref,
        'sha256': sha256_hex,
        'byte_length': byte_length,
        'media_type': media_type,
        'schema_summary': schema_summary,
        'observed_at': observed_at,
    }


def run_readonly_retrieval_plan(
    registry,
    document: object,
    *,
    artifact_store: ReadonlyArtifactStore | None = None,
) -> dict[str, Any]:
    """Validate and execute a declarative multi-step read-only gateway retrieval plan."""
    if not isinstance(document, dict) or 'steps' not in document or set(document) - _PLAN_KEYS:
        raise GatewayError('gateway_connection_input_invalid')
    schema = document.get('schema', RETRIEVAL_PLAN_SCHEMA)
    if schema != RETRIEVAL_PLAN_SCHEMA:
        raise GatewayError('gateway_connection_input_invalid')
    params = document.get('params', {})
    if not isinstance(params, dict):
        raise GatewayError('gateway_connection_input_invalid')
    steps = document.get('steps')
    if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
        raise GatewayError('gateway_connection_input_invalid')

    validated_steps: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for step in steps:
        if (not isinstance(step, dict) or not {'step_id', 'connection_id', 'tool_name'} <= set(step)
                or set(step) - _STEP_KEYS):
            raise GatewayError('gateway_connection_input_invalid')
        step_id = step.get('step_id')
        if not isinstance(step_id, str) or not _STEP_ID_PATTERN.fullmatch(step_id) or step_id in seen_ids:
            raise GatewayError('gateway_connection_input_invalid')
        seen_ids.add(step_id)
        args_template = step.get('args_template', {})
        if not isinstance(args_template, dict):
            raise GatewayError('gateway_connection_input_invalid')
        rendered_args = render_args_template(args_template, params)
        req_cols = step.get('required_columns', [])
        if (not isinstance(req_cols, list) or len(req_cols) > 64
                or any(not isinstance(c, str) or not c or len(c) > 128 for c in req_cols)):
            raise GatewayError('gateway_connection_input_invalid')
        on_empty = step.get('on_empty', 'allow_empty')
        if on_empty not in {'allow_empty', 'fail_step'}:
            raise GatewayError('gateway_connection_input_invalid')
        allow_spillover = step.get('allow_artifact_spillover', True)
        continue_on_error = step.get('continue_on_error', False)
        if type(allow_spillover) is not bool or type(continue_on_error) is not bool:
            raise GatewayError('gateway_connection_input_invalid')
        invoke_doc: dict[str, Any] = {
            'connection_id': step['connection_id'],
            'tool_name': step['tool_name'],
            'arguments': rendered_args,
            'allow_artifact_spillover': allow_spillover and artifact_store is not None,
        }
        if 'timeout_ms' in step:
            invoke_doc['timeout_ms'] = step['timeout_ms']
        validated_steps.append({
            'step_id': step_id,
            'invoke_doc': invoke_doc,
            'required_columns': list(req_cols),
            'on_empty': on_empty,
            'continue_on_error': continue_on_error,
        })

    started = time.monotonic()
    step_results: list[dict[str, Any]] = []
    data_handles: dict[str, dict[str, Any]] = {}
    overall_status = 'ok'

    for item in validated_steps:
        step_id = item['step_id']
        try:
            invoked = invoke_readonly_gateway_tool(
                registry,
                item['invoke_doc'],
                artifact_store=artifact_store,
            )
        except GatewayError as error:
            if not item['continue_on_error'] and len(validated_steps) == 1:
                raise
            step_results.append({
                'step_id': step_id,
                'status': 'error',
                'error': str(error),
            })
            overall_status = 'failed'
            if not item['continue_on_error']:
                break
            continue

        raw_summary = invoked.get('schema_summary')
        summary_dict: dict[str, Any] = raw_summary if isinstance(raw_summary, dict) else {}
        actual_cols = set(summary_dict.get('columns') or [])
        missing_cols = [col for col in item['required_columns'] if col not in actual_cols]
        row_count = summary_dict.get('row_count')
        if missing_cols:
            step_status = 'contract_drift'
            drift_reason = 'missing_columns:' + ','.join(missing_cols)
            if overall_status == 'ok':
                overall_status = 'drifted'
        elif item['on_empty'] == 'fail_step' and row_count == 0:
            step_status = 'empty'
            drift_reason = None
            overall_status = 'failed'
        else:
            step_status = 'ok'
            drift_reason = None

        provenance = invoked['provenance']
        ref_str = (
            invoked['artifact_ref']['download_path']
            if invoked.get('spilled') and isinstance(invoked.get('artifact_ref'), dict)
            else f"inline://{step_id}/{invoked['result_sha256']}"
        )
        handle = build_data_handle(
            source_kind='gateway_readonly_spillover' if invoked.get('spilled') else 'gateway_readonly_inline',
            ref=ref_str,
            sha256_hex=invoked['result_sha256'],
            byte_length=provenance['byte_length'],
            media_type='application/json; charset=utf-8',
            schema_summary=summary_dict,
            observed_at=provenance['invoked_at_utc'],
        )
        data_handles[step_id] = handle
        step_results.append({
            'step_id': step_id,
            'status': step_status,
            **({'drift_reason': drift_reason} if drift_reason else {}),
            'connection_id': invoked['connection_id'],
            'tool_name': invoked['tool_name'],
            'duration_ms': invoked['duration_ms'],
            'spilled': invoked.get('spilled', False),
            'result': invoked.get('result'),
            **({'artifact_ref': invoked['artifact_ref']} if 'artifact_ref' in invoked else {}),
            'schema_summary': summary_dict,
            'result_sha256': invoked['result_sha256'],
            'provenance': provenance,
        })
        if step_status in {'contract_drift', 'empty'} and not item['continue_on_error']:
            break

    return {
        'schema': RETRIEVAL_RECEIPT_SCHEMA,
        'ok': overall_status == 'ok',
        'status': overall_status,
        'duration_ms': max(0, int(round((time.monotonic() - started) * 1000))),
        'steps': step_results,
        'data_handles': data_handles,
    }
