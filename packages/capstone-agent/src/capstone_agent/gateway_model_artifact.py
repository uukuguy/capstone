"""Host-only gateway transfer into a task-bound Authority input store.

The injected transport selects its own fixed endpoint and authentication. No
archive path or file payload is exposed as a model tool argument. The Authority
owns native-model decoding and numerical admission after this transfer.
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile


QUALITY_FLAGS = ('demo_only', 'power_flow_ready', 'real_power_flow_ready')
PUBLIC_QUALITY_KEYS = frozenset({
    'demo_only', 'power_flow_ready', 'real_power_flow_ready',
    'source_parameters_verified', 'switch_positions_verified',
    'operating_scenario_verified',
    'injection_verified', 'thermal_rating_verified',
})
VALID_AUTHORITIES = frozenset({'grid-simulator', 'pypsa-model-authority'})
ENGINE_AUTHORITIES = {'pandapower': 'grid-simulator', 'pypsa': 'pypsa-model-authority'}
NATIONAL_CASE_KINDS = frozenset({'topology', 'branch', 'section', 'station_equivalent', 'full'})
NATIONAL_QUERY_KEYS = frozenset({'grid', 'case_kind', 'history_at', 'expected_case_id', 'purpose'})
NETCDF_MAGICS = (b'CDF\x01', b'CDF\x02', b'CDF\x05', b'\x89HDF\r\n\x1a\n')
MAX_SECTION_MEMBERS = 10000
_FORBIDDEN_REVIEW_KEYS = frozenset({
    'authority', 'authority_ref', 'authority_refs', 'run_ref', 'result_ref',
    'result_refs', 'evidence_ref', 'evidence_refs', 'model_revision', 'api_key', 'credentials',
    'password', 'token', 'secret', 'endpoint', 'workspace_dir', 'path', 'file_path',
})
_LOCAL_PATH_RE = re.compile(
    r"(?:^|[\s'\"(])(?:file://|~/|/(?:Users|home|var|tmp|etc|opt|srv|private|Volumes)/|[A-Za-z]:\\|\.\./)"
)


class ModelArtifactError(ValueError):
    """Fixed public diagnostic; upstream messages and credentials are excluded."""


def _require(condition, code='model_artifact_invalid'):
    if not condition:
        raise ModelArtifactError(code)


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def _text(value):
    _require(isinstance(value, str) and 0 < len(value) <= 512 and not any(ord(c) < 32 for c in value))
    return value


def _digest(value):
    _require(isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None)
    return value


def _integer(value, minimum=0) -> int:
    if type(value) is not int or value < minimum:
        raise ModelArtifactError('model_artifact_invalid')
    return value


def _finite_number(value):
    _require(type(value) in (int, float))
    try:
        numeric = float(value)
    except OverflowError:
        raise ModelArtifactError('model_artifact_invalid') from None
    _require(math.isfinite(numeric))
    return numeric


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _json(data):
    return json.loads(data, object_pairs_hook=_pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ModelArtifactError('model_artifact_invalid')))


def _private_dir(path):
    _require(not path.is_symlink(), 'model_input_storage_invalid')
    path.mkdir(mode=0o700, exist_ok=True)
    _require(path.is_dir() and not path.stat().st_mode & 0o077, 'model_input_storage_invalid')


def _binding(task_id, attempt_id, authority='grid-simulator'):
    _require(isinstance(authority, str) and authority in VALID_AUTHORITIES,
             'model_input_binding_invalid')
    return {'schema': 'grid-model-input-binding/1', 'task_id': _text(task_id),
            'attempt_id': _text(attempt_id), 'authority': authority}


def _read_binding(workspace, expected):
    path = workspace / 'application-model-input-binding.json'
    _require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 4096,
             'model_input_binding_invalid')
    _require(not path.stat().st_mode & 0o077, 'model_input_binding_invalid')
    _require(_json(path.read_bytes()) == expected, 'model_input_binding_invalid')


def _publish(path, data):
    """Publish without replacing an existing grant, receipt, or revoked record."""
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', suffix='.part', dir=path.parent)
    temporary = Path(temporary)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            _require(not path.is_symlink() and path.is_file() and path.stat().st_size == len(data),
                     'model_input_storage_conflict')
            _require(path.read_bytes() == data, 'model_input_storage_conflict')
    finally:
        temporary.unlink(missing_ok=True)


def install_binding(workspace, task_id, attempt_id, *, authority='grid-simulator'):
    """Provision once from the trusted host; never replace another task binding."""
    workspace = Path(workspace)
    expected = _binding(task_id, attempt_id, authority=authority)
    try:
        _require(not workspace.is_symlink() and workspace.is_dir(), 'model_input_storage_invalid')
        path = workspace / 'application-model-input-binding.json'
        _publish(path, _encode(expected))
        _read_binding(workspace, expected)
    except ModelArtifactError:
        raise
    except Exception:
        raise ModelArtifactError('model_input_binding_invalid') from None


def _validate_case_query(case_query):
    _require(isinstance(case_query, dict))
    _require({'grid', 'case_kind'} <= set(case_query) <= NATIONAL_QUERY_KEYS)
    grid = _text(case_query['grid'])
    _require(grid.strip() != '')
    validated = {'grid': grid, 'case_kind': case_query['case_kind']}
    _require(isinstance(validated['case_kind'], str) and validated['case_kind'] in NATIONAL_CASE_KINDS)
    if 'history_at' in case_query:
        raw = _text(case_query['history_at'])
        try:
            stamp = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except ValueError:
            raise ModelArtifactError('model_artifact_invalid') from None
        _require(stamp.utcoffset() is not None)
        validated['history_at'] = raw
    if 'expected_case_id' in case_query:
        validated['expected_case_id'] = _digest(case_query['expected_case_id'])
    if 'purpose' in case_query:
        purpose = _text(case_query['purpose'])
        _require(re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', purpose) is not None)
        validated['purpose'] = purpose
    return validated


def _sanitize_baseline_review(raw, *, depth=0):
    if not isinstance(raw, dict) or depth > 2:
        return {}
    cleaned = {}
    for key, value in raw.items():
        if len(cleaned) >= 64:
            break
        if not isinstance(key, str) or not key or len(key) > 128:
            continue
        if key in _FORBIDDEN_REVIEW_KEYS or key.startswith('_'):
            continue
        if type(value) in (int, float):
            if math.isfinite(value):
                cleaned[key] = value
        elif type(value) is bool or value is None:
            cleaned[key] = value
        elif isinstance(value, str):
            text = value.strip()
            if (
                0 < len(text) <= 256
                and not any(ord(c) < 32 or ord(c) == 127 for c in text)
                and _LOCAL_PATH_RE.search(text) is None
            ):
                cleaned[key] = text
        elif isinstance(value, dict) and depth < 2:
            nested = _sanitize_baseline_review(value, depth=depth + 1)
            if nested:
                cleaned[key] = nested
    return cleaned


def _optional_ref(*candidates):
    for raw in candidates:
        if raw is not None:
            text = _text(raw)
            _require(text.strip() != '' and _LOCAL_PATH_RE.search(text) is None)
            return text.strip()
    return None


def recalculate_section_case(packet: dict) -> dict:
    """Deterministically sum section member active powers against the reported value."""
    _require(isinstance(packet, dict))
    _require('reported' in packet and 'members' in packet)
    reported = _finite_number(packet['reported'])
    raw_members = packet['members']
    _require(isinstance(raw_members, list) and 0 < len(raw_members) <= MAX_SECTION_MEMBERS)
    seen_ids = set()
    members = []
    powers = []
    for row in raw_members:
        _require(isinstance(row, dict))
        member_id = _text(row.get('id'))
        _require(member_id.strip() != '' and member_id not in seen_ids)
        seen_ids.add(member_id)
        _require('p_mw' in row)
        p_mw = _finite_number(row['p_mw'])
        powers.append(p_mw)
        members.append({'id': member_id, 'p_mw': p_mw})
    try:
        computed_sum = math.fsum(powers)
        delta = computed_sum - reported
    except OverflowError:
        raise ModelArtifactError('model_artifact_invalid') from None
    _require(math.isfinite(computed_sum) and math.isfinite(delta))
    return {
        'reported_mw': reported,
        'computed_sum_mw': computed_sum,
        'delta_mw': delta,
        'member_count': len(members),
        'members': members,
    }


def _parse_utc_expiry(expires_at):
    expiry = datetime.fromisoformat(_text(expires_at).replace('Z', '+00:00'))
    offset = expiry.utcoffset()
    _require(offset is not None and offset.total_seconds() == 0
             and expiry > datetime.now(timezone.utc), 'model_input_expiry_invalid')
    return expiry


def _prepare_workspace(workspace, task_id, attempt_id, authority='grid-simulator'):
    workspace = Path(workspace)
    _require(workspace.is_dir() and not workspace.is_symlink(), 'model_input_storage_invalid')
    binding = _binding(task_id, attempt_id, authority=authority)
    _read_binding(workspace, binding)
    for relative in ('inputs', 'inputs/objects', 'inputs/grants', 'inputs/receipts'):
        _private_dir(workspace / relative)
    return workspace, binding


def _pypsa_fallback_identity(metadata):
    baseline = metadata['baseline']
    if 'scenario_revision' in baseline:
        scenario_revision = _digest(baseline['scenario_revision'])
    elif 'scenario_revision' in metadata:
        scenario_revision = _digest(metadata['scenario_revision'])
    else:
        scenario_revision = metadata['case_id']
    if isinstance(metadata.get('element_map'), dict) and 'sha256' in metadata['element_map']:
        map_sha256 = _digest(metadata['element_map']['sha256'])
    elif 'map_sha256' in metadata:
        map_sha256 = _digest(metadata['map_sha256'])
    else:
        map_sha256 = metadata['sha256']
    return baseline['model_ref'], baseline['model_revision'], scenario_revision, map_sha256


class GatewayModelArtifactBroker:
    """Stream published chunks. Processing budgets do not impose upload quotas."""

    def __init__(self, invoke, *, chunk_bytes=196608, max_map_bytes=64 * 1024 * 1024,
                 max_archive_members=64, max_uncompressed_bytes=8 * 1024 ** 3,
                 max_receipt_bytes=4 * 1024 * 1024, max_bundle_bytes=None):
        _require(callable(invoke))
        _require(type(chunk_bytes) is int and 1 <= chunk_bytes <= 196608)
        for limit in (max_map_bytes, max_archive_members, max_uncompressed_bytes, max_receipt_bytes):
            _integer(limit, 1)
        if max_bundle_bytes is not None:
            _integer(max_bundle_bytes, 1)
        self.invoke = invoke
        self.chunk_bytes = chunk_bytes
        self.max_map_bytes = max_map_bytes
        self.max_archive_members = max_archive_members
        self.max_uncompressed_bytes = max_uncompressed_bytes
        self.max_receipt_bytes = max_receipt_bytes
        self.max_bundle_bytes = max_bundle_bytes

    async def _call(self, tool, arguments):
        response = await self.invoke(tool, arguments)
        _require(isinstance(response, dict) and response.get('status') in {'ok', 'partial'})
        _require(isinstance(response.get('data'), dict))
        _require(len(_encode(response)) <= self.max_receipt_bytes, 'model_artifact_receipt_limit')
        return response

    def _metadata(self, data, artifact_ref, allow_demo):
        _require(data.get('artifact_ref') == artifact_ref)
        _digest(data.get('sha256')); _integer(data.get('bytes'), 1)
        _require(self.max_bundle_bytes is None or data['bytes'] <= self.max_bundle_bytes,
                 'model_artifact_storage_limit')
        _require(data.get('package_format') == 'zip' and data.get('target_format') == 'pandapower'
                 and data.get('engine_version') == '3.4.0')
        transport = data.get('transport', {})
        _require(transport.get('tool') == 'read_network_model_artifact' and transport.get('encoding') == 'base64')
        limit = _integer(transport.get('max_chunk_bytes'), 1)
        _require(limit <= 196608)
        expiration = data.get('expires_at')
        _require(type(expiration) in (int, float) and math.isfinite(expiration)
                 and expiration > datetime.now(timezone.utc).timestamp())
        baseline = data.get('baseline', {})
        _text(baseline.get('model_ref')); _digest(baseline.get('model_revision'))
        mapping = data.get('element_map', {})
        _require(mapping.get('schema') == 'gateway-element-map/1' and mapping.get('file') == 'element-map.json')
        _digest(mapping.get('sha256'))
        quality = data.get('quality', {})
        _require(isinstance(quality, dict) and all(type(quality.get(key)) is bool for key in QUALITY_FLAGS))
        _require(allow_demo or not quality['demo_only'], 'model_artifact_demo_not_authorized')
        _require(isinstance(data.get('source_gaps', []), list))
        return min(self.chunk_bytes, limit)

    def _validate_zip_members(self, archive):
        members = archive.infolist()
        _require(len(members) <= self.max_archive_members)
        names = set()
        total = 0
        for info in members:
            name = info.filename
            parts = PurePosixPath(name).parts
            mode = info.external_attr >> 16
            _require(name and '\\' not in name and '\x00' not in name
                     and not name.startswith('/') and not re.match('[A-Za-z]:', name)
                     and all(p not in {'.', '..'} for p in name.split('/') if p)
                     and parts and name.rstrip('/') == '/'.join(parts))
            _require(name not in names and not info.flag_bits & 1)
            _require(stat.S_IFMT(mode) in {0, stat.S_IFREG, stat.S_IFDIR})
            names.add(name)
            total += info.file_size
            _require(total <= self.max_uncompressed_bytes, 'model_artifact_processing_limit')
        return names

    def _map(self, path, metadata, *, engine='pandapower', engine_version='3.4.0'):
        with zipfile.ZipFile(path) as archive:
            names = self._validate_zip_members(archive)
            _require('element-map.json' in names)
            if engine == 'pandapower' or 'model_file' in metadata:
                _require(metadata.get('model_file') in names
                         and not archive.getinfo(metadata['model_file']).is_dir())
            info = archive.getinfo('element-map.json')
            _require(not info.is_dir() and info.file_size <= self.max_map_bytes,
                     'model_artifact_processing_limit')
            with archive.open(info) as stream:
                raw = stream.read(self.max_map_bytes + 1)
            _require(len(raw) == info.file_size and len(raw) <= self.max_map_bytes)
        _require(hashlib.sha256(raw).hexdigest() == metadata['element_map']['sha256'])
        mapping = _json(raw)
        _require(isinstance(mapping, dict) and mapping.get('schema') == 'gateway-element-map/1')
        for key, expected in {'artifact_ref': metadata['artifact_ref'], 'engine': engine,
                              'engine_version': engine_version, **metadata['baseline']}.items():
            if key in {'artifact_ref', 'engine', 'engine_version', 'model_ref', 'model_revision'}:
                _require(mapping.get(key) == expected)
        _digest(mapping.get('scenario_revision'))
        return mapping

    def _national_metadata(self, data, validated_query, engine, allow_demo, *,
                           require_real_power_flow_ready=False):
        case_id = _digest(data.get('case_id'))
        if 'expected_case_id' in validated_query:
            _require(case_id == validated_query['expected_case_id'])
        _digest(data.get('artifact_ref'))
        _digest(data.get('sha256')); _integer(data.get('bytes'), 1)
        _require(self.max_bundle_bytes is None or data['bytes'] <= self.max_bundle_bytes,
                 'model_artifact_storage_limit')
        package_format = data.get('package_format')
        target_format = data.get('target_format')
        engine_version = data.get('engine_version')
        if engine == 'pandapower':
            _require(package_format == 'zip' and target_format == 'pandapower'
                     and engine_version == '3.4.0')
        else:
            _require(package_format in {'netcdf', 'zip'} and target_format == 'pypsa')
            _require(isinstance(engine_version, str)
                     and re.fullmatch(r'[0-9A-Za-z._+-]{1,64}', engine_version) is not None)
            if package_format == 'netcdf':
                _require(data['bytes'] <= self.max_uncompressed_bytes,
                         'model_artifact_processing_limit')
        transport = data.get('transport', {})
        _require(isinstance(transport, dict)
                 and transport.get('tool') == 'read_national_grid_case'
                 and transport.get('encoding') == 'base64')
        limit = _integer(transport.get('max_chunk_bytes'), 1)
        _require(limit <= 196608)
        expiration = data.get('expires_at')
        _require(type(expiration) in (int, float) and math.isfinite(expiration)
                 and expiration > datetime.now(timezone.utc).timestamp())
        baseline = data.get('baseline', {})
        _require(isinstance(baseline, dict))
        _text(baseline.get('model_ref')); _digest(baseline.get('model_revision'))
        if engine == 'pandapower':
            mapping = data.get('element_map', {})
            _require(isinstance(mapping, dict)
                     and mapping.get('schema') == 'gateway-element-map/1'
                     and mapping.get('file') == 'element-map.json')
            _digest(mapping.get('sha256'))
        elif 'element_map' in data and data['element_map'] is not None:
            mapping = data['element_map']
            _require(isinstance(mapping, dict))
            if package_format == 'zip':
                _require(mapping.get('schema') == 'gateway-element-map/1'
                         and mapping.get('file') == 'element-map.json')
            _digest(mapping.get('sha256'))
        quality = data.get('quality', {})
        _require(isinstance(quality, dict) and all(type(quality.get(key)) is bool for key in QUALITY_FLAGS))
        _require(not (quality['real_power_flow_ready']
                      and (quality['demo_only'] or not quality['power_flow_ready'])))
        _require(allow_demo or not quality['demo_only'], 'model_artifact_demo_not_authorized')
        if require_real_power_flow_ready:
            _require(quality['real_power_flow_ready'] is True, 'model_artifact_real_power_flow_not_ready')
        _require(isinstance(data.get('source_gaps', []), list))
        for ref_key in ('selection_ref', 'source_snapshot_ref'):
            if data.get(ref_key) is not None:
                _optional_ref(data.get(ref_key))
            if baseline.get(ref_key) is not None:
                _optional_ref(baseline.get(ref_key))
        if 'review' in data and data['review'] is not None:
            _require(isinstance(data['review'], dict))
        return min(self.chunk_bytes, limit)

    def _validate_national_payload(self, temporary, metadata, engine):
        if engine == 'pandapower':
            mapping = self._map(temporary, metadata, engine='pandapower', engine_version='3.4.0')
            selection_ref = _optional_ref(
                metadata.get('selection_ref'),
                metadata['baseline'].get('selection_ref'),
                mapping.get('selection_ref'),
            )
            source_snapshot_ref = _optional_ref(
                metadata.get('source_snapshot_ref'),
                metadata['baseline'].get('source_snapshot_ref'),
                mapping.get('source_snapshot_ref'),
            )
            return (
                mapping['model_ref'],
                mapping['model_revision'],
                mapping['scenario_revision'],
                metadata['element_map']['sha256'],
                '.zip',
                selection_ref,
                source_snapshot_ref,
            )
        if metadata['package_format'] == 'zip':
            if metadata.get('element_map') is not None:
                mapping = self._map(temporary, metadata, engine='pypsa',
                                    engine_version=metadata['engine_version'])
                selection_ref = _optional_ref(
                    metadata.get('selection_ref'),
                    metadata['baseline'].get('selection_ref'),
                    mapping.get('selection_ref'),
                )
                source_snapshot_ref = _optional_ref(
                    metadata.get('source_snapshot_ref'),
                    metadata['baseline'].get('source_snapshot_ref'),
                    mapping.get('source_snapshot_ref'),
                )
                return (
                    mapping['model_ref'],
                    mapping['model_revision'],
                    mapping['scenario_revision'],
                    metadata['element_map']['sha256'],
                    '.zip',
                    selection_ref,
                    source_snapshot_ref,
                )
            with zipfile.ZipFile(temporary) as archive:
                names = self._validate_zip_members(archive)
                if 'model_file' in metadata:
                    _require(metadata['model_file'] in names
                             and not archive.getinfo(metadata['model_file']).is_dir())
            model_id, model_revision, scenario_revision, map_sha256 = _pypsa_fallback_identity(metadata)
            selection_ref = _optional_ref(
                metadata.get('selection_ref'),
                metadata['baseline'].get('selection_ref'),
            )
            source_snapshot_ref = _optional_ref(
                metadata.get('source_snapshot_ref'),
                metadata['baseline'].get('source_snapshot_ref'),
            )
            return model_id, model_revision, scenario_revision, map_sha256, '.zip', selection_ref, source_snapshot_ref
        _require(metadata['bytes'] <= self.max_uncompressed_bytes, 'model_artifact_processing_limit')
        with temporary.open('rb') as handle:
            head = handle.read(8)
        _require(any(head.startswith(magic) for magic in NETCDF_MAGICS))
        model_id, model_revision, scenario_revision, map_sha256 = _pypsa_fallback_identity(metadata)
        selection_ref = _optional_ref(
            metadata.get('selection_ref'),
            metadata['baseline'].get('selection_ref'),
        )
        source_snapshot_ref = _optional_ref(
            metadata.get('source_snapshot_ref'),
            metadata['baseline'].get('source_snapshot_ref'),
        )
        return model_id, model_revision, scenario_revision, map_sha256, '.nc', selection_ref, source_snapshot_ref

    async def _stream_chunks_to_part(self, workspace, response, metadata, artifact_ref, length, *,
                                     read_tool, allow_content_base64=False, require_next_offset=True):
        fd, name = tempfile.mkstemp(prefix='artifact-', suffix='.part', dir=workspace / 'inputs/objects')
        temporary = Path(name)
        try:
            offset, digest = 0, hashlib.sha256()
            partial = response['status'] == 'partial'
            observations = {}
            receipt_bytes = len(_encode(response))
            with os.fdopen(fd, 'wb') as stream:
                while offset < metadata['bytes']:
                    chunk_response = await self._call(
                        read_tool, {'artifact_ref': artifact_ref, 'offset': offset, 'length': length},
                    )
                    partial = partial or chunk_response['status'] == 'partial'
                    observation = {key: value for key, value in chunk_response.items() if key != 'data'}
                    encoded_observation = _encode(observation)
                    observation_id = hashlib.sha256(encoded_observation).hexdigest()
                    if observation_id not in observations:
                        receipt_bytes += len(encoded_observation)
                        _require(receipt_bytes <= self.max_receipt_bytes, 'model_artifact_receipt_limit')
                        observations[observation_id] = observation
                    chunk = chunk_response['data']
                    _require(chunk.get('artifact_ref') == artifact_ref
                             and chunk.get('sha256') == metadata['sha256'])
                    _require(type(chunk.get('offset')) is int and chunk['offset'] == offset)
                    _require(type(chunk.get('total_bytes')) is int
                             and chunk['total_bytes'] == metadata['bytes'])
                    size = _integer(chunk.get('bytes'), 1)
                    _require(size == min(length, metadata['bytes'] - offset))
                    if allow_content_base64 and 'content_base64' in chunk:
                        _require('base64' not in chunk)
                        payload = chunk['content_base64']
                    else:
                        payload = chunk.get('base64')
                    _require(isinstance(payload, str) and len(payload) <= 4 * ((length + 2) // 3))
                    part = base64.b64decode(payload, validate=True)
                    _require(len(part) == size)
                    offset += size
                    expected_next = offset if offset < metadata['bytes'] else None
                    if require_next_offset or 'next_offset' in chunk:
                        _require(chunk.get('next_offset') == expected_next
                                 and (expected_next is None or type(chunk['next_offset']) is int))
                    stream.write(part); digest.update(part)
                stream.flush(); os.fsync(stream.fileno())
            _require(offset == metadata['bytes'] and digest.hexdigest() == metadata['sha256'])
            return temporary, partial, observations
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    async def _commit_artifact_and_grant(self, workspace, binding, expiry, temporary, response,
                                         metadata, partial, observations, grant, suffix):
        _read_binding(workspace, binding)
        _require(expiry > datetime.now(timezone.utc), 'model_input_expiry_invalid')
        identifier = hashlib.sha256(_encode(grant)).hexdigest()
        grant['input_ref'] = 'input:sha256:' + identifier
        target = workspace / 'inputs/objects' / (metadata['sha256'] + suffix)
        try:
            os.link(temporary, target)
        except FileExistsError:
            _require(not target.is_symlink() and target.is_file()
                     and target.stat().st_size == metadata['bytes'],
                     'model_input_storage_conflict')
            with target.open('rb') as stream:
                _require(hashlib.file_digest(stream, 'sha256').hexdigest() == metadata['sha256'],
                         'model_input_storage_conflict')
        receipt = {
            'schema': 'capstone-model-artifact-transfer/1',
            'metadata_response': response,
            'input_ref': grant['input_ref'],
            'status': 'partial' if partial else 'ok',
            'transfer_observations': list(observations.values()),
        }
        _publish(workspace / 'inputs/receipts' / (identifier + '.json'), _encode(receipt))
        # Grant is the commit point. Cancellation before it leaves no usable input.
        await asyncio.sleep(0)
        _read_binding(workspace, binding)
        _publish(workspace / 'inputs/grants' / (identifier + '.json'), _encode(grant))
        return identifier, receipt

    async def stage(self, artifact_ref, workspace, task_id, attempt_id, *, allow_demo=False, expires_at):
        """Return opaque input_ref only after complete transfer and grant commit."""
        temporary = None
        try:
            _digest(artifact_ref)
            _require(type(allow_demo) is bool)
            expiry = _parse_utc_expiry(expires_at)
            workspace, binding = _prepare_workspace(workspace, task_id, attempt_id)
            response = await self._call('get_network_model_artifact', {'artifact_ref': artifact_ref})
            metadata = response['data']
            length = self._metadata(metadata, artifact_ref, allow_demo)
            temporary, partial, observations = await self._stream_chunks_to_part(
                workspace, response, metadata, artifact_ref, length,
                read_tool='read_network_model_artifact',
                allow_content_base64=False,
                require_next_offset=True,
            )
            mapping = self._map(temporary, metadata)
            grant = {
                'schema': 'grid-model-input-grant/1', 'task_id': task_id, 'attempt_id': attempt_id,
                'authority': 'grid-simulator', 'artifact_ref': artifact_ref,
                'bundle_sha256': metadata['sha256'], 'bundle_bytes': metadata['bytes'],
                'engine': 'pandapower', 'engine_version': '3.4.0', 'model_id': mapping['model_ref'],
                'model_revision': mapping['model_revision'], 'scenario_revision': mapping['scenario_revision'],
                'map_sha256': metadata['element_map']['sha256'], 'allow_demo': allow_demo,
                'quality': {key: metadata['quality'][key] for key in QUALITY_FLAGS},
                'expires_at': expires_at, 'revoked': False,
            }
            identifier, receipt = await self._commit_artifact_and_grant(
                workspace, binding, expiry, temporary, response, metadata, partial, observations, grant, '.zip',
            )
            return {
                key: grant[key]
                for key in ('input_ref', 'artifact_ref', 'bundle_sha256', 'bundle_bytes',
                            'model_id', 'model_revision', 'scenario_revision', 'map_sha256')
            } | {
                'status': receipt['status'],
                'quality': {
                    key: value for key, value in metadata['quality'].items()
                    if key in PUBLIC_QUALITY_KEYS and type(value) is bool
                },
                'gap_count': len(metadata.get('source_gaps', [])),
                'receipt_ref': 'input-transfer:sha256:' + identifier,
            }
        except ModelArtifactError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception:
            raise ModelArtifactError('model_artifact_transfer_failed') from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    async def stage_national_case(self, case_query, workspace, task_id, attempt_id, *,
                                  engine, allow_demo=False, require_real_power_flow_ready=False,
                                  expires_at):
        """Stream a national grid case artifact and commit an authority-bound grant."""
        temporary = None
        try:
            _require(isinstance(engine, str) and engine in ENGINE_AUTHORITIES)
            _require(type(require_real_power_flow_ready) is bool)
            authority = ENGINE_AUTHORITIES[engine]
            validated_query = _validate_case_query(case_query)
            _require(type(allow_demo) is bool)
            expiry = _parse_utc_expiry(expires_at)
            workspace, binding = _prepare_workspace(workspace, task_id, attempt_id, authority=authority)
            response = await self._call('get_national_grid_case', {**validated_query, 'engine': engine})
            metadata = response['data']
            length = self._national_metadata(
                metadata,
                validated_query,
                engine,
                allow_demo,
                require_real_power_flow_ready=require_real_power_flow_ready,
            )
            artifact_ref = metadata['artifact_ref']
            temporary, partial, observations = await self._stream_chunks_to_part(
                workspace, response, metadata, artifact_ref, length,
                read_tool='read_national_grid_case',
                allow_content_base64=True,
                require_next_offset=False,
            )
            model_id, model_revision, scenario_revision, map_sha256, suffix, selection_ref, source_snapshot_ref = (
                self._validate_national_payload(temporary, metadata, engine)
            )
            grant = {
                'schema': 'grid-model-input-grant/1', 'task_id': task_id, 'attempt_id': attempt_id,
                'authority': authority, 'artifact_ref': artifact_ref,
                'bundle_sha256': metadata['sha256'], 'bundle_bytes': metadata['bytes'],
                'engine': engine, 'engine_version': metadata['engine_version'], 'model_id': model_id,
                'model_revision': model_revision, 'scenario_revision': scenario_revision,
                'map_sha256': map_sha256, 'allow_demo': allow_demo,
                'quality': {key: metadata['quality'][key] for key in QUALITY_FLAGS},
                'expires_at': expires_at, 'revoked': False,
            }
            identifier, receipt = await self._commit_artifact_and_grant(
                workspace, binding, expiry, temporary, response, metadata, partial, observations, grant, suffix,
            )
            baseline_review = (
                _sanitize_baseline_review(metadata['review'])
                if isinstance(metadata.get('review'), dict)
                else {}
            )
            out = {
                key: grant[key]
                for key in (
                    'input_ref', 'authority', 'artifact_ref', 'bundle_sha256', 'bundle_bytes',
                    'engine', 'engine_version', 'model_id', 'model_revision',
                    'scenario_revision', 'map_sha256', 'expires_at',
                )
            } | {
                'case_id': metadata['case_id'],
                'status': receipt['status'],
                'quality': {
                    key: value for key, value in metadata['quality'].items()
                    if key in PUBLIC_QUALITY_KEYS and type(value) is bool
                },
                'gap_count': len(metadata.get('source_gaps', [])),
                'receipt_ref': 'input-transfer:sha256:' + identifier,
            }
            if selection_ref is not None:
                out['selection_ref'] = selection_ref
            if source_snapshot_ref is not None:
                out['source_snapshot_ref'] = source_snapshot_ref
            if baseline_review:
                out['baseline_review'] = baseline_review
            return out
        except ModelArtifactError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception:
            raise ModelArtifactError('model_artifact_transfer_failed') from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
