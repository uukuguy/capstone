"""Spillover storage, unified DataHandle envelopes, and multi-step RetrievalPlan runner."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
import fcntl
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
    'expected_contract_revision',
    'expected_instance_id', 'require_complete',
})


class ReadonlyArtifactStore:
    """Bounded, symlink-safe local spillover storage for readonly gateway invoke results."""

    def __init__(self, root: Path, *, max_items: int = 64, max_total_bytes: int | None = None,
                 ttl_seconds: int = 86400) -> None:
        self.root = Path(root)
        if type(max_items) is not int or max_items < 1 or type(ttl_seconds) is not int or ttl_seconds < 1:
            raise ValueError('invalid artifact store limits')
        self.max_items = max_items
        self.max_total_bytes = max_total_bytes if max_total_bytes is not None else limits.artifact_file_bytes * max_items
        if type(self.max_total_bytes) is not int or self.max_total_bytes < 1:
            raise ValueError('invalid artifact store limits')
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        if self.root.is_symlink():
            raise ValueError('readonly artifact root cannot be a symlink')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        with self._locked():
            self._trim(self._collect(), 0)

    @contextmanager
    def _locked(self):
        with self._lock:
            if self.root.is_symlink():
                raise PermissionError('symlink_not_allowed')
            fd = os.open(str(self.root / '.lock'), os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _remove(self, artifact_id: str) -> None:
        (self.root / f'{artifact_id}.blob').unlink(missing_ok=True)
        (self.root / f'{artifact_id}.json').unlink(missing_ok=True)

    def _trim(self, entries, reserve_bytes: int, reserve_items: int = 0):
        total = sum(entry[2] for entry in entries)
        while entries and (len(entries) + reserve_items > self.max_items
                           or total + reserve_bytes > self.max_total_bytes):
            _, old_id, old_size = entries.pop(0)
            self._remove(old_id)
            total -= old_size

    def _collect(self):
        entries = []
        now = time.time()
        for scratch in self.root.glob('.rart-*'):
            scratch.unlink(missing_ok=True)
        candidates = {p.stem for pattern in ('rart_*.json', 'rart_*.blob') for p in self.root.glob(pattern)
                      if ARTIFACT_ID_PATTERN.fullmatch(p.stem)}
        for artifact_id in candidates:
            meta_path = self.root / f'{artifact_id}.json'
            blob = self.root / f'{artifact_id}.blob'
            try:
                if blob.is_symlink() or meta_path.is_symlink():
                    self._remove(artifact_id)
                    continue
                if not blob.is_file() or not meta_path.is_file():
                    self._remove(artifact_id)
                    continue
                with meta_path.open('rb') as stream:
                    meta = json.loads(stream.read(8192))
                created = datetime.fromisoformat(meta['created_at'].replace('Z', '+00:00')).timestamp()
                expires = datetime.fromisoformat(meta.get('expires_at', meta['created_at']).replace('Z', '+00:00')).timestamp() if 'expires_at' in meta else created + self.ttl_seconds
                if expires <= now:
                    self._remove(artifact_id)
                else:
                    entries.append((created, artifact_id, blob.stat().st_size))
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                self._remove(artifact_id)
        return sorted(entries)

    def _atomic_write(self, path: Path, data: bytes) -> None:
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
        if len(data) > max_bytes or len(data) > self.max_total_bytes:
            raise GatewayError('gateway_response_too_large')
        digest = sha256(data).hexdigest()
        artifact_id = 'rart_' + secrets.token_hex(12)
        blob_path = self.root / f'{artifact_id}.blob'
        meta_path = self.root / f'{artifact_id}.json'
        created_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=self.ttl_seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')
        meta_bytes = encode({
            'artifact_id': artifact_id,
            'sha256': digest,
            'byte_length': len(data),
            'media_type': media_type,
            'created_at': created_at,
            'expires_at': expires_at,
            'scope': 'temporary_gateway_result',
        })
        with self._locked():
            entries = self._collect()
            self._atomic_write(blob_path, data)
            try:
                self._atomic_write(meta_path, meta_bytes)
            except OSError:
                blob_path.unlink(missing_ok=True)
                raise
            self._trim(entries, len(data), 1)
        return {
            'artifact_id': artifact_id,
            'download_path': f'/gateway-connections/readonly-artifacts/{artifact_id}',
            'sha256': digest,
            'byte_length': len(data),
            'media_type': media_type,
            'created_at': created_at,
            'expires_at': expires_at,
            'scope': 'temporary_gateway_result',
        }

    @contextmanager
    def open_verified(self, artifact_id: str):
        if not isinstance(artifact_id, str) or not ARTIFACT_ID_PATTERN.fullmatch(artifact_id):
            raise ValueError('invalid_artifact_id')
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
        with self._locked():
            self._collect()
            meta_fd = os.open(str(self.root / f'{artifact_id}.json'), flags)
            with os.fdopen(meta_fd, 'rb') as meta_stream:
                try:
                    meta = json.loads(meta_stream.read(8192))
                except (ValueError, UnicodeError):
                    raise PermissionError('artifact_integrity_failed') from None
            fd = os.open(str(self.root / f'{artifact_id}.blob'), flags)
        # The descriptor pins this immutable inode across eviction. Never hold
        # the shared store lock while hashing or waiting for the HTTP client.
        with os.fdopen(fd, 'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise PermissionError('path_not_allowed')
            if st.st_size > limits.artifact_file_bytes:
                raise OverflowError('file_too_large')
            digest = sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if (not isinstance(meta, dict) or meta.get('artifact_id') != artifact_id or meta.get('byte_length') != st.st_size
                    or meta.get('sha256') != digest.hexdigest()):
                raise PermissionError('artifact_integrity_failed')
            stream.seek(0)
            yield stream, digest.hexdigest(), meta.get('media_type', 'application/json; charset=utf-8'), st.st_size

    def get(self, artifact_id: str) -> tuple[bytes, str, str]:
        with self.open_verified(artifact_id) as (stream, digest, media_type, _):
            return stream.read(), digest, media_type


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
        expected_revision = step.get('expected_contract_revision')
        expected_instance = step.get('expected_instance_id')
        require_complete = step.get('require_complete', False)
        if expected_instance is not None and (not isinstance(expected_instance, str) or not 0 < len(expected_instance) <= 256):
            raise GatewayError('gateway_connection_input_invalid')
        if type(require_complete) is not bool:
            raise GatewayError('gateway_connection_input_invalid')
        if expected_revision is not None and (not isinstance(expected_revision, str) or not 0 < len(expected_revision) <= 256):
            raise GatewayError('gateway_connection_input_invalid')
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
            'expected_contract_revision': expected_revision,
            'expected_instance_id': expected_instance,
            'require_complete': require_complete,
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
                required_columns=item['required_columns'],
                expected_contract_revision=item['expected_contract_revision'],
                expected_instance_id=item['expected_instance_id'],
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
        validation = invoked['contract_validation']
        missing_cols = validation['missing_columns']
        row_count = validation['row_count']
        if missing_cols:
            step_status = 'contract_drift'
            drift_reason = 'missing_columns:' + ','.join(missing_cols)
            if overall_status == 'ok':
                overall_status = 'drifted'
        elif (validation['coverage'] == 'partial'
              or (item['require_complete'] and validation['coverage'] != 'complete')):
            step_status = 'unverified'
            drift_reason = 'result_partial' if validation['coverage'] == 'partial' else 'result_completeness_unknown'
            overall_status = 'failed'
        elif ((item['required_columns'] and not validation['columns_known'])
              or (item['on_empty'] == 'fail_step' and not validation['row_count_known'])):
            step_status = 'unverified'
            drift_reason = 'result_structure_unknown'
            overall_status = 'failed'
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
        if step_status == 'ok':
            data_handles[step_id] = handle
        step_results.append({
            'step_id': step_id,
            'status': step_status,
            'coverage': validation['coverage'],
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
        if step_status != 'ok' and not item['continue_on_error']:
            break

    return {
        'schema': RETRIEVAL_RECEIPT_SCHEMA,
        'ok': overall_status == 'ok',
        'status': overall_status,
        'duration_ms': max(0, int(round((time.monotonic() - started) * 1000))),
        'steps': step_results,
        'data_handles': data_handles,
    }
