"""Application transfer checks use the published gateway metadata/chunk shape."""
import asyncio
import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import stat
import zipfile
import warnings

import pytest

from capstone_agent.gateway_model_artifact import (
    GatewayModelArtifactBroker, ModelArtifactError, install_binding,
)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False).encode()


def fixture_bundle(*, member=None, demo=False):
    mapping = {'schema': 'gateway-element-map/1', 'artifact_ref': 'a' * 64,
               'engine': 'pandapower', 'engine_version': '3.4.0',
               'model_ref': 'grid:arbitrary', 'model_revision': 'b' * 64,
               'scenario_revision': 'c' * 64, 'elements': []}
    map_bytes = encoded(mapping)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('element-map.json', map_bytes)
        archive.writestr('model.pandapower.json', '{}')
        if member is not None:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                archive.writestr(member, 'unsafe')
    data = buffer.getvalue()
    metadata = {'artifact_ref': 'a' * 64, 'sha256': hashlib.sha256(data).hexdigest(),
                'bytes': len(data), 'target_format': 'pandapower', 'engine_version': '3.4.0',
                'package_format': 'zip', 'model_file': 'model.pandapower.json',
                'transport': {'tool': 'read_network_model_artifact', 'encoding': 'base64',
                              'max_chunk_bytes': 196608},
                'baseline': {'model_ref': mapping['model_ref'], 'model_revision': mapping['model_revision']},
                'element_map': {'schema': 'gateway-element-map/1', 'file': 'element-map.json',
                                'sha256': hashlib.sha256(map_bytes).hexdigest()},
                'quality': {'demo_only': demo, 'power_flow_ready': False, 'real_power_flow_ready': False},
                'source_gaps': ['source_connections'],
                'expires_at': (datetime.now(timezone.utc) + timedelta(days=2)).timestamp()}
    return data, metadata


class Transport:
    def __init__(self, data, metadata, *, change=None, fail=None):
        self.data, self.metadata, self.change, self.fail = data, metadata, change, fail
        self.calls = []

    async def __call__(self, tool, arguments):
        self.calls.append((tool, deepcopy(arguments)))
        if tool == 'get_network_model_artifact':
            return {'status': 'partial', 'data': deepcopy(self.metadata), 'gaps': ['source gap']}
        assert tool == 'read_network_model_artifact'
        if self.fail:
            raise self.fail
        offset = arguments['offset']
        part = self.data[offset:offset + arguments['length']]
        chunk = {'artifact_ref': self.metadata['artifact_ref'], 'offset': offset,
                 'bytes': len(part), 'total_bytes': len(self.data),
                 'sha256': self.metadata['sha256'], 'base64': base64.b64encode(part).decode(),
                 'next_offset': offset + len(part) if offset + len(part) < len(self.data) else None}
        if self.change:
            self.change(chunk)
        return {'status': 'ok', 'data': chunk}


def stage(tmp_path, transport, **kwargs):
    install_binding(tmp_path, 'task', 'attempt')
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    return asyncio.run(GatewayModelArtifactBroker(transport, chunk_bytes=80).stage(
        'a' * 64, tmp_path, 'task', 'attempt', expires_at=expiry, **kwargs))


def test_streams_exact_archive_and_issues_task_bound_content_addressed_grant(tmp_path):
    data, metadata = fixture_bundle()
    transport = Transport(data, metadata)
    result = stage(tmp_path, transport)
    digest = result['input_ref'].removeprefix('input:sha256:')
    grant = json.loads((tmp_path / 'inputs/grants' / (digest + '.json')).read_text())
    assert grant['input_ref'] == result['input_ref']
    assert hashlib.sha256(encoded({k: v for k, v in grant.items() if k != 'input_ref'})).hexdigest() == digest
    assert grant['model_id'] == 'grid:arbitrary'
    assert grant['scenario_revision'] == 'c' * 64
    assert grant['authority'] == 'grid-simulator'
    assert grant['task_id'] == 'task' and grant['attempt_id'] == 'attempt'
    assert grant['quality'] == metadata['quality']
    assert (tmp_path / 'inputs/objects' / (metadata['sha256'] + '.zip')).read_bytes() == data
    assert all(c[1]['length'] == 80 for c in transport.calls[1:])
    assert result['status'] == 'partial' and result['gap_count'] == 1
    assert result['receipt_ref'] == 'input-transfer:sha256:' + digest
    receipt = json.loads((tmp_path / 'inputs/receipts' / (digest + '.json')).read_text())
    assert receipt['metadata_response']['gaps'] == ['source gap']
    assert not list(tmp_path.rglob('*.part'))
    assert (tmp_path / 'inputs/grants' / (digest + '.json')).stat().st_mode & 0o077 == 0


@pytest.mark.parametrize('field,value', [
    ('artifact_ref', 'd' * 64), ('offset', 1), ('bytes', 0), ('total_bytes', 1),
    ('sha256', 'e' * 64), ('next_offset', 0), ('next_offset', None), ('base64', '!'),
])
def test_rejects_chunk_drift_without_grant_or_retry(tmp_path, field, value):
    data, metadata = fixture_bundle()
    transport = Transport(data, metadata, change=lambda row: row.update({field: value}))
    with pytest.raises(ModelArtifactError):
        stage(tmp_path, transport)
    assert len(transport.calls) == 2
    assert not list(tmp_path.glob('inputs/grants/*.json'))
    assert not list(tmp_path.rglob('*.part'))


@pytest.mark.parametrize('error', [RuntimeError('private upstream text'), asyncio.CancelledError()])
def test_interrupted_transfer_has_no_grant_and_no_retry(tmp_path, error):
    data, metadata = fixture_bundle()
    transport = Transport(data, metadata, fail=error)
    with pytest.raises(asyncio.CancelledError if isinstance(error, asyncio.CancelledError) else ModelArtifactError):
        stage(tmp_path, transport)
    assert len(transport.calls) == 2
    assert not list(tmp_path.glob('inputs/grants/*.json'))
    assert not list(tmp_path.rglob('*.part'))


@pytest.mark.parametrize('member', ['../bad', '/bad', 'C:/bad', 'a\\bad', 'element-map.json'])
def test_rejects_unsafe_or_duplicate_zip_members(tmp_path, member):
    data, metadata = fixture_bundle(member=member)
    with pytest.raises(ModelArtifactError):
        stage(tmp_path, Transport(data, metadata))
    assert not list(tmp_path.glob('inputs/grants/*.json'))


@pytest.mark.parametrize('mutation', ['bundle_hash', 'map_hash', 'model_revision', 'engine'])
def test_rejects_bundle_map_and_metadata_identity_drift(tmp_path, mutation):
    data, metadata = fixture_bundle()
    if mutation == 'bundle_hash': metadata['sha256'] = '0' * 64
    elif mutation == 'map_hash': metadata['element_map']['sha256'] = '0' * 64
    elif mutation == 'model_revision': metadata['baseline']['model_revision'] = '0' * 64
    else: metadata['target_format'] = 'pypsa'
    with pytest.raises(ModelArtifactError):
        stage(tmp_path, Transport(data, metadata))
    assert not list(tmp_path.glob('inputs/grants/*.json'))


def test_demo_requires_explicit_host_grant(tmp_path):
    data, metadata = fixture_bundle(demo=True)
    with pytest.raises(ModelArtifactError):
        stage(tmp_path, Transport(data, metadata))
    result = stage(tmp_path, Transport(data, metadata), allow_demo=True)
    assert result['quality']['demo_only'] is True


def test_binding_is_installed_separately_and_cannot_be_replaced(tmp_path):
    data, metadata = fixture_bundle()
    broker = GatewayModelArtifactBroker(Transport(data, metadata))
    with pytest.raises(ModelArtifactError):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))
    install_binding(tmp_path, 'other-task', 'other-attempt')
    before = (tmp_path / 'application-model-input-binding.json').read_bytes()
    with pytest.raises(ModelArtifactError): install_binding(tmp_path, 'task', 'attempt')
    with pytest.raises(ModelArtifactError):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))
    assert (tmp_path / 'application-model-input-binding.json').read_bytes() == before


def test_rejects_map_processing_budget_and_symlinked_private_storage(tmp_path):
    data, metadata = fixture_bundle()
    install_binding(tmp_path, 'task', 'attempt')
    broker = GatewayModelArtifactBroker(Transport(data, metadata), max_map_bytes=8)
    with pytest.raises(ModelArtifactError):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))
    other = tmp_path / 'foreign'; other.mkdir()
    (tmp_path / 'inputs/objects').rmdir()
    (tmp_path / 'inputs/objects').symlink_to(other, target_is_directory=True)
    with pytest.raises(ModelArtifactError): stage(tmp_path, Transport(data, metadata))
    assert not list(other.iterdir())


def test_returns_only_bounded_quality_flags_and_keeps_full_private_gaps(tmp_path):
    data, metadata = fixture_bundle()
    metadata['quality']['source_checks'] = [{'missing_ids': list(range(10000))}]
    transport = Transport(data, metadata, change=None)
    original = transport.__class__.__call__

    async def invoke(tool, arguments):
        response = await original(transport, tool, arguments)
        if tool == 'read_network_model_artifact':
            response.update(status='partial', gaps=['chunk gap'], provenance={'source': 'fixed'})
        return response

    result = stage(tmp_path, invoke)
    assert result['quality'] == {'demo_only': False, 'power_flow_ready': False, 'real_power_flow_ready': False}
    assert len(encoded(result)) < 2048
    receipt = json.loads(next(tmp_path.glob('inputs/receipts/*.json')).read_text())
    assert receipt['metadata_response']['data']['quality'] == metadata['quality']
    assert any(row['gaps'] == ['chunk gap'] for row in receipt['transfer_observations'])
    assert all('data' not in row for row in receipt['transfer_observations'])


def test_raw_data_transport_cannot_skip_status_admission(tmp_path):
    data, metadata = fixture_bundle()
    async def invoke(tool, arguments): return metadata
    with pytest.raises(ModelArtifactError): stage(tmp_path, invoke)


def test_cancellation_after_last_chunk_still_has_no_grant(tmp_path):
    data, metadata = fixture_bundle()
    def cancel(chunk):
        if chunk['next_offset'] is None:
            asyncio.current_task().cancel()
    with pytest.raises(asyncio.CancelledError):
        stage(tmp_path, Transport(data, metadata, change=cancel))
    assert not list(tmp_path.glob('inputs/grants/*.json'))
    assert not list(tmp_path.rglob('*.part'))


def test_zip_link_and_declared_uncompressed_budget_rejected(tmp_path):
    data, metadata = fixture_bundle()
    buffer = io.BytesIO(data)
    with zipfile.ZipFile(buffer, 'a') as archive:
        link = zipfile.ZipInfo('link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, '/etc/passwd')
    data = buffer.getvalue()
    metadata.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    with pytest.raises(ModelArtifactError): stage(tmp_path, Transport(data, metadata))
    install_binding(tmp_path, 'task', 'attempt')
    data, metadata = fixture_bundle()
    broker = GatewayModelArtifactBroker(Transport(data, metadata), max_uncompressed_bytes=1)
    with pytest.raises(ModelArtifactError):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))


@pytest.mark.parametrize('expiry', ['2000-01-01T00:00:00Z', '2099-01-01T00:00:00', '2099-01-01T00:00:00+08:00'])
def test_requires_future_utc_grant_expiry(tmp_path, expiry):
    data, metadata = fixture_bundle()
    install_binding(tmp_path, 'task', 'attempt')
    transport = Transport(data, metadata)
    with pytest.raises(ModelArtifactError):
        asyncio.run(GatewayModelArtifactBroker(transport).stage(
            'a' * 64, tmp_path, 'task', 'attempt', expires_at=expiry))
    assert not transport.calls


def test_host_can_set_storage_quota_separate_from_processing_budgets(tmp_path):
    data, metadata = fixture_bundle()
    install_binding(tmp_path, 'task', 'attempt')
    transport = Transport(data, metadata)
    broker = GatewayModelArtifactBroker(transport, max_bundle_bytes=1)
    with pytest.raises(ModelArtifactError, match='storage_limit'):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))
    assert len(transport.calls) == 1


def test_binding_change_during_transfer_cannot_issue_grant(tmp_path):
    data, metadata = fixture_bundle()
    def replace_binding(chunk):
        if chunk['next_offset'] is None:
            path = tmp_path / 'application-model-input-binding.json'
            binding = json.loads(path.read_text()); binding['task_id'] = 'foreign'
            path.write_bytes(encoded(binding))
    with pytest.raises(ModelArtifactError, match='binding_invalid'):
        stage(tmp_path, Transport(data, metadata, change=replace_binding))
    assert not list(tmp_path.glob('inputs/grants/*.json'))


def test_existing_revoked_grant_is_never_replaced(tmp_path):
    data, metadata = fixture_bundle()
    install_binding(tmp_path, 'task', 'attempt')
    broker = GatewayModelArtifactBroker(Transport(data, metadata))
    args = ('a' * 64, tmp_path, 'task', 'attempt')
    expiry = '2099-01-01T00:00:00Z'
    result = asyncio.run(broker.stage(*args, expires_at=expiry))
    path = tmp_path / 'inputs/grants' / (result['input_ref'].split(':')[-1] + '.json')
    grant = json.loads(path.read_text()); grant['revoked'] = True
    path.write_bytes(encoded(grant))
    with pytest.raises(ModelArtifactError, match='storage_conflict'):
        asyncio.run(broker.stage(*args, expires_at=expiry))
    assert json.loads(path.read_text())['revoked'] is True


def test_receipt_budget_rejects_instead_of_truncating_source_gaps(tmp_path):
    data, metadata = fixture_bundle()
    install_binding(tmp_path, 'task', 'attempt')
    transport = Transport(data, metadata)
    broker = GatewayModelArtifactBroker(transport, max_receipt_bytes=1)
    with pytest.raises(ModelArtifactError, match='receipt_limit'):
        asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', expires_at='2099-01-01T00:00:00Z'))
    assert len(transport.calls) == 1
    assert not list(tmp_path.glob('inputs/grants/*.json'))


@pytest.mark.parametrize('flag', ['demo_only', 'power_flow_ready', 'real_power_flow_ready'])
@pytest.mark.parametrize('value', [None, 0, 'false', 'missing'])
def test_all_grant_quality_flags_require_published_exact_booleans(tmp_path, flag, value):
    data, metadata = fixture_bundle()
    if value == 'missing':
        del metadata['quality'][flag]
    else:
        metadata['quality'][flag] = value
    transport = Transport(data, metadata)
    with pytest.raises(ModelArtifactError): stage(tmp_path, transport, allow_demo=True)
    assert len(transport.calls) == 1
    assert not list(tmp_path.glob('inputs/grants/*.json'))


def test_quality_flags_are_digest_bound_without_source_truth_downgrade(tmp_path):
    data, metadata = fixture_bundle(demo=True)
    metadata['quality'].update(power_flow_ready=True, real_power_flow_ready=False)
    metadata['quality']['source_checks'] = [{'missing_ids': ['unverified-source']}]
    install_binding(tmp_path, 'task', 'attempt')
    expiry = '2099-01-01T00:00:00Z'
    broker = GatewayModelArtifactBroker(Transport(data, metadata))
    result = asyncio.run(broker.stage('a' * 64, tmp_path, 'task', 'attempt', allow_demo=True, expires_at=expiry))
    identifier = result['input_ref'].split(':')[-1]
    grant = json.loads((tmp_path / 'inputs/grants' / (identifier + '.json')).read_text())
    assert grant['quality'] == {'demo_only': True, 'power_flow_ready': True, 'real_power_flow_ready': False}
    original = {key: value for key, value in grant.items() if key != 'input_ref'}
    assert hashlib.sha256(encoded(original)).hexdigest() == identifier
    for flag in grant['quality']:
        changed = deepcopy(original)
        changed['quality'][flag] = not changed['quality'][flag]
        assert hashlib.sha256(encoded(changed)).hexdigest() != identifier


def _national_pandapower_bundle(*, demo=False, power_flow_ready=True, real_power_flow_ready=False):
    data, metadata = fixture_bundle(demo=demo)
    metadata['case_id'] = '2' * 64
    metadata['transport']['tool'] = 'read_national_grid_case'
    metadata['quality'] = {
        'demo_only': demo,
        'power_flow_ready': power_flow_ready,
        'real_power_flow_ready': real_power_flow_ready,
    }
    return data, metadata


def _national_pypsa_netcdf(*, demo=False, power_flow_ready=True, real_power_flow_ready=False):
    nc_bytes = b'CDF\x01' + b'\x00' * 64
    nc_sha = hashlib.sha256(nc_bytes).hexdigest()
    exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()
    metadata = {
        'case_id': '2' * 64,
        'artifact_ref': 'a' * 64,
        'sha256': nc_sha,
        'bytes': len(nc_bytes),
        'package_format': 'netcdf',
        'target_format': 'pypsa',
        'engine_version': '0.35.0',
        'expires_at': exp_ts,
        'transport': {'tool': 'read_national_grid_case', 'encoding': 'base64', 'max_chunk_bytes': 64},
        'baseline': {'model_ref': 'grid:test', 'model_revision': 'b' * 64},
        'quality': {
            'demo_only': demo,
            'power_flow_ready': power_flow_ready,
            'real_power_flow_ready': real_power_flow_ready,
        },
        'source_gaps': [],
    }
    return nc_bytes, metadata


class NationalCaseTransport:
    def __init__(self, data, metadata, *, change=None, fail=None, payload_field='content_base64'):
        self.data = data
        self.metadata = metadata
        self.change = change
        self.fail = fail
        self.payload_field = payload_field
        self.calls = []

    async def __call__(self, tool, args):
        self.calls.append((tool, deepcopy(args)))
        if tool == 'get_national_grid_case':
            return {'status': 'ok', 'data': deepcopy(self.metadata)}
        assert tool == 'read_national_grid_case'
        if self.fail:
            raise self.fail
        offset = args['offset']
        chunk = self.data[offset: offset + args['length']]
        body = {
            'artifact_ref': self.metadata['artifact_ref'],
            'sha256': self.metadata['sha256'],
            'offset': offset,
            'total_bytes': len(self.data),
            'bytes': len(chunk),
            self.payload_field: base64.b64encode(chunk).decode('ascii'),
        }
        if self.change:
            self.change(body)
        return {'status': 'ok', 'data': body}


def test_stage_national_case_supports_pandapower_and_pypsa_and_blocks_demo(tmp_path):
    from capstone_agent.gateway_model_artifact import recalculate_section_case

    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {
        'grid': '测试省网',
        'case_kind': 'branch',
        'history_at': '2026-12-20T23:59:00+08:00',
        'expected_case_id': '2' * 64,
    }

    # Test 1: pandapower branch ZIP -> authority='grid-simulator'
    pp_ws = tmp_path / 'pp_ws'
    pp_ws.mkdir(mode=0o700)
    install_binding(pp_ws, 'task-pp', 'att-pp', authority='grid-simulator')
    pp_bytes, pp_meta = _national_pandapower_bundle()
    pp_transport = NationalCaseTransport(pp_bytes, pp_meta)
    pp_grant = asyncio.run(
        GatewayModelArtifactBroker(pp_transport, chunk_bytes=80).stage_national_case(
            query, pp_ws, 'task-pp', 'att-pp', engine='pandapower', expires_at=exp_iso,
        )
    )
    assert pp_grant['authority'] == 'grid-simulator'
    assert pp_grant['engine'] == 'pandapower'
    assert pp_grant['engine_version'] == '3.4.0'
    assert pp_grant['bundle_sha256'] == pp_meta['sha256']
    assert pp_grant['map_sha256'] == pp_meta['element_map']['sha256']
    assert pp_grant['expires_at'] == exp_iso
    assert (pp_ws / 'inputs/objects' / (pp_meta['sha256'] + '.zip')).read_bytes() == pp_bytes
    assert pp_transport.calls[0] == ('get_national_grid_case', {**query, 'engine': 'pandapower'})
    pp_id = pp_grant['input_ref'].removeprefix('input:sha256:')
    pp_persisted = json.loads((pp_ws / 'inputs/grants' / (pp_id + '.json')).read_text())
    assert set(pp_persisted) == {
        'schema', 'input_ref', 'task_id', 'attempt_id', 'authority', 'artifact_ref',
        'bundle_sha256', 'bundle_bytes', 'engine', 'engine_version', 'model_id',
        'model_revision', 'scenario_revision', 'map_sha256', 'allow_demo', 'quality',
        'expires_at', 'revoked',
    }
    assert hashlib.sha256(encoded({k: v for k, v in pp_persisted.items() if k != 'input_ref'})).hexdigest() == pp_id
    assert not list(pp_ws.rglob('*.part'))

    # Test 2: pypsa NetCDF -> authority='pypsa-model-authority'
    pypsa_ws = tmp_path / 'pypsa_ws'
    pypsa_ws.mkdir(mode=0o700)
    install_binding(pypsa_ws, 'task-1', 'att-1', authority='pypsa-model-authority')
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    nc_transport = NationalCaseTransport(nc_bytes, nc_meta)
    broker = GatewayModelArtifactBroker(nc_transport, chunk_bytes=32)
    grant = asyncio.run(
        broker.stage_national_case(
            query, pypsa_ws, 'task-1', 'att-1', engine='pypsa', expires_at=exp_iso,
        )
    )
    assert grant['authority'] == 'pypsa-model-authority'
    assert grant['engine'] == 'pypsa'
    assert grant['engine_version'] == '0.35.0'
    assert grant['bundle_sha256'] == nc_meta['sha256']
    assert grant['model_id'] == 'grid:test'
    assert grant['model_revision'] == 'b' * 64
    assert len(grant['map_sha256']) == 64
    assert (pypsa_ws / 'inputs/objects' / (nc_meta['sha256'] + '.nc')).read_bytes() == nc_bytes
    pypsa_id = grant['input_ref'].removeprefix('input:sha256:')
    pypsa_persisted = json.loads((pypsa_ws / 'inputs/grants' / (pypsa_id + '.json')).read_text())
    assert pypsa_persisted['schema'] == 'grid-model-input-grant/1'
    assert pypsa_persisted['authority'] == 'pypsa-model-authority'
    assert (pypsa_ws / 'inputs/receipts' / (pypsa_id + '.json')).is_file()
    assert not list(pypsa_ws.rglob('*.part'))

    # Test 3: demo_only=True with default allow_demo (omitted -> False) raises ModelArtifactError
    demo_ws = tmp_path / 'demo_ws'
    demo_ws.mkdir(mode=0o700)
    install_binding(demo_ws, 'task-demo', 'att-demo', authority='pypsa-model-authority')
    demo_bytes, demo_meta = _national_pypsa_netcdf(demo=True)
    with pytest.raises(ModelArtifactError, match='model_artifact_demo_not_authorized'):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(demo_bytes, demo_meta), chunk_bytes=32).stage_national_case(
                query, demo_ws, 'task-demo', 'att-demo', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert not list(demo_ws.glob('inputs/grants/*.json'))
    assert not list(demo_ws.rglob('*.part'))
    demo_grant = asyncio.run(
        GatewayModelArtifactBroker(NationalCaseTransport(demo_bytes, demo_meta), chunk_bytes=32).stage_national_case(
            query, demo_ws, 'task-demo', 'att-demo', engine='pypsa', allow_demo=True, expires_at=exp_iso,
        )
    )
    assert demo_grant['quality']['demo_only'] is True

    # Section recalc
    recalc = recalculate_section_case({
        'reported': 100.5,
        'members': [{'id': 'l1', 'p_mw': 60.2}, {'id': 'l2', 'p_mw': 40.0}],
    })
    assert recalc['reported_mw'] == pytest.approx(100.5)
    assert recalc['computed_sum_mw'] == pytest.approx(100.2)
    assert recalc['delta_mw'] == pytest.approx(-0.3)
    assert recalc['member_count'] == 2
    assert recalc['members'] == [{'id': 'l1', 'p_mw': 60.2}, {'id': 'l2', 'p_mw': 40.0}]


def test_install_binding_validates_authority_and_enforces_engine_match(tmp_path):
    default_ws = tmp_path / 'default_ws'
    default_ws.mkdir(mode=0o700)
    install_binding(default_ws, 't1', 'a1')
    assert json.loads((default_ws / 'application-model-input-binding.json').read_text())['authority'] == 'grid-simulator'

    pypsa_ws = tmp_path / 'pypsa_ws'
    pypsa_ws.mkdir(mode=0o700)
    install_binding(pypsa_ws, 't2', 'a2', authority='pypsa-model-authority')
    assert json.loads((pypsa_ws / 'application-model-input-binding.json').read_text())['authority'] == 'pypsa-model-authority'

    bad_ws = tmp_path / 'bad_ws'
    bad_ws.mkdir(mode=0o700)
    for bad_authority in ('unknown-authority', '', None, 123):
        with pytest.raises(ModelArtifactError):
            install_binding(bad_ws, 't3', 'a3', authority=bad_authority)
    assert not (bad_ws / 'application-model-input-binding.json').exists()

    # Cross-authority mismatch is rejected before calling gateway
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    transport = NationalCaseTransport(nc_bytes, nc_meta)
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    with pytest.raises(ModelArtifactError, match='model_input_binding_invalid'):
        asyncio.run(
            GatewayModelArtifactBroker(transport, chunk_bytes=32).stage_national_case(
                query, default_ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert not transport.calls


def test_stage_national_case_supports_pypsa_zip_and_rejects_unsafe_members(tmp_path):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}

    # Case A: PyPSA ZIP with element-map.json
    mapping = {
        'schema': 'gateway-element-map/1',
        'artifact_ref': 'a' * 64,
        'engine': 'pypsa',
        'engine_version': '0.35.0',
        'model_ref': 'grid:pypsa',
        'model_revision': 'b' * 64,
        'scenario_revision': 'c' * 64,
        'elements': [],
    }
    map_bytes = encoded(mapping)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('element-map.json', map_bytes)
        archive.writestr('network.nc', b'CDF\x01' + b'\x00' * 32)
    zip_bytes = buf.getvalue()
    meta = {
        'case_id': '2' * 64,
        'artifact_ref': 'a' * 64,
        'sha256': hashlib.sha256(zip_bytes).hexdigest(),
        'bytes': len(zip_bytes),
        'package_format': 'zip',
        'target_format': 'pypsa',
        'engine_version': '0.35.0',
        'model_file': 'network.nc',
        'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp(),
        'transport': {'tool': 'read_national_grid_case', 'encoding': 'base64', 'max_chunk_bytes': 196608},
        'baseline': {'model_ref': 'grid:pypsa', 'model_revision': 'b' * 64},
        'element_map': {'schema': 'gateway-element-map/1', 'file': 'element-map.json',
                        'sha256': hashlib.sha256(map_bytes).hexdigest()},
        'quality': {'demo_only': False, 'power_flow_ready': True, 'real_power_flow_ready': True},
        'source_gaps': [],
    }
    ws1 = tmp_path / 'ws1'
    ws1.mkdir(mode=0o700)
    install_binding(ws1, 't1', 'a1', authority='pypsa-model-authority')
    grant = asyncio.run(
        GatewayModelArtifactBroker(NationalCaseTransport(zip_bytes, meta), chunk_bytes=128).stage_national_case(
            query, ws1, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
        )
    )
    assert grant['authority'] == 'pypsa-model-authority'
    assert grant['map_sha256'] == meta['element_map']['sha256']
    assert grant['scenario_revision'] == 'c' * 64
    assert (ws1 / 'inputs/objects' / (meta['sha256'] + '.zip')).read_bytes() == zip_bytes

    # Case B: PyPSA ZIP without element_map succeeds with unified fallback identity
    plain_buf = io.BytesIO()
    with zipfile.ZipFile(plain_buf, 'w') as archive:
        archive.writestr('network.nc', b'CDF\x01' + b'\x00' * 32)
    plain_zip = plain_buf.getvalue()
    plain_meta = deepcopy(meta)
    plain_meta.pop('element_map')
    plain_meta.update(
        bytes=len(plain_zip),
        sha256=hashlib.sha256(plain_zip).hexdigest(),
        scenario_revision='d' * 64,
        map_sha256='e' * 64,
    )
    ws_plain = tmp_path / 'ws_plain'
    ws_plain.mkdir(mode=0o700)
    install_binding(ws_plain, 't_plain', 'a_plain', authority='pypsa-model-authority')
    plain_grant = asyncio.run(
        GatewayModelArtifactBroker(NationalCaseTransport(plain_zip, plain_meta), chunk_bytes=128).stage_national_case(
            query, ws_plain, 't_plain', 'a_plain', engine='pypsa', expires_at=exp_iso,
        )
    )
    assert plain_grant['authority'] == 'pypsa-model-authority'
    assert plain_grant['scenario_revision'] == 'd' * 64
    assert plain_grant['map_sha256'] == 'e' * 64
    assert (ws_plain / 'inputs/objects' / (plain_meta['sha256'] + '.zip')).read_bytes() == plain_zip
    assert not list(ws_plain.rglob('*.part'))

    # Case C: PyPSA ZIP with path traversal member is rejected
    bad_buf = io.BytesIO()
    with zipfile.ZipFile(bad_buf, 'w') as archive:
        archive.writestr('network.nc', b'CDF\x01' + b'\x00' * 16)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            archive.writestr('../escape.txt', b'bad')
    bad_zip = bad_buf.getvalue()
    bad_meta = deepcopy(meta)
    bad_meta.pop('element_map')
    bad_meta.update(bytes=len(bad_zip), sha256=hashlib.sha256(bad_zip).hexdigest())
    ws2 = tmp_path / 'ws2'
    ws2.mkdir(mode=0o700)
    install_binding(ws2, 't2', 'a2', authority='pypsa-model-authority')
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(bad_zip, bad_meta), chunk_bytes=128).stage_national_case(
                query, ws2, 't2', 'a2', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert not list(ws2.glob('inputs/grants/*.json'))
    assert not list(ws2.rglob('*.part'))


@pytest.mark.parametrize('quality', [
    {'demo_only': True, 'power_flow_ready': True, 'real_power_flow_ready': True},
    {'demo_only': False, 'power_flow_ready': False, 'real_power_flow_ready': True},
])
def test_stage_national_case_rejects_contradictory_quality_flags(tmp_path, quality):
    ws = tmp_path / 'ws'
    ws.mkdir(mode=0o700)
    install_binding(ws, 't1', 'a1', authority='pypsa-model-authority')
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    nc_meta['quality'] = quality
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(nc_bytes, nc_meta), chunk_bytes=32).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', allow_demo=True, expires_at=exp_iso,
            )
        )
    assert not list(ws.glob('inputs/grants/*.json'))
    assert not list(ws.rglob('*.part'))


def test_stage_national_case_rejects_invalid_inputs_drift_and_cleans_up_part_files(tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir(mode=0o700)
    install_binding(ws, 't1', 'a1', authority='pypsa-model-authority')
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    valid_query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}

    # Invalid engine / case_query rejected before calling gateway
    transport = NationalCaseTransport(nc_bytes, nc_meta)
    broker = GatewayModelArtifactBroker(transport, chunk_bytes=32)
    for bad_engine in ('matpower', '', None):
        with pytest.raises(ModelArtifactError):
            asyncio.run(broker.stage_national_case(valid_query, ws, 't1', 'a1', engine=bad_engine, expires_at=exp_iso))
    for bad_query in (
        'not-a-dict',
        {},
        {'grid': '测试省网'},
        {'case_kind': 'branch'},
        {'grid': '测试省网', 'case_kind': 'invalid'},
        {'grid': '测试省网', 'case_kind': 'branch', 'extra': 'nope'},
        {'grid': '测试省网', 'case_kind': 'branch', 'history_at': 'not-a-timestamp'},
        {'grid': '测试省网', 'case_kind': 'branch', 'expected_case_id': 'bad'},
    ):
        with pytest.raises(ModelArtifactError):
            asyncio.run(broker.stage_national_case(bad_query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso))
    assert not transport.calls

    # Mismatched expected_case_id rejected
    drift_meta = deepcopy(nc_meta)
    drift_meta['case_id'] = '9' * 64
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(nc_bytes, drift_meta), chunk_bytes=32).stage_national_case(
                valid_query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )

    # Corrupted non-NetCDF payload rejected and .part cleaned up
    bad_nc = b'NOT_A_NETCDF_FILE' * 4
    bad_nc_meta = deepcopy(nc_meta)
    bad_nc_meta.update(bytes=len(bad_nc), sha256=hashlib.sha256(bad_nc).hexdigest())
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(bad_nc, bad_nc_meta), chunk_bytes=32).stage_national_case(
                valid_query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert not list(ws.rglob('*.part'))

    # Transport error mid-stream cleans up .part files
    with pytest.raises(ModelArtifactError, match='model_artifact_transfer_failed'):
        asyncio.run(
            GatewayModelArtifactBroker(
                NationalCaseTransport(nc_bytes, nc_meta, fail=RuntimeError('secret upstream')),
                chunk_bytes=32,
            ).stage_national_case(valid_query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso)
        )
    assert not list(ws.glob('inputs/grants/*.json'))
    assert not list(ws.rglob('*.part'))


@pytest.mark.parametrize('packet', [
    'not-a-dict',
    {},
    {'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': None, 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': True, 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': float('nan'), 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': float('inf'), 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': '10.0', 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': 10.0, 'members': []},
    {'reported': 10.0, 'members': 'bad'},
    {'reported': 10.0, 'members': [{'id': '', 'p_mw': 1.0}]},
    {'reported': 10.0, 'members': [{'id': '   ', 'p_mw': 1.0}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': 1.0}, {'id': 'l1', 'p_mw': 2.0}]},
    {'reported': 10.0, 'members': [{'id': 'l1'}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': None}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': False}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': float('nan')}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': float('-inf')}]},
    {'reported': 10**400, 'members': [{'id': 'l1', 'p_mw': 1.0}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': 10**400}]},
    {'reported': 10.0, 'members': [{'id': 'l1', 'p_mw': 1e308}, {'id': 'l2', 'p_mw': 1e308}]},
    {'reported': -1e308, 'members': [{'id': 'l1', 'p_mw': 1e308}]},
])
def test_recalculate_section_case_rejects_invalid_packets(packet):
    from capstone_agent.gateway_model_artifact import recalculate_section_case

    with pytest.raises(ModelArtifactError):
        recalculate_section_case(packet)


def test_recalculate_section_case_uses_fsum_and_sanitizes_members():
    from capstone_agent.gateway_model_artifact import recalculate_section_case

    result = recalculate_section_case({
        'reported': 1.0,
        'members': [{'id': f'l{i}', 'p_mw': 0.1, 'extra': 'ignored'} for i in range(10)],
    })
    assert result['reported_mw'] == 1.0
    assert result['computed_sum_mw'] == 1.0
    assert result['delta_mw'] == 0.0
    assert result['member_count'] == 10
    assert all(set(row) == {'id', 'p_mw'} for row in result['members'])


def test_stage_national_case_cancellation_cleans_up_part_files_without_grant(tmp_path):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    nc_bytes, nc_meta = _national_pypsa_netcdf()

    # Mid-stream CancelledError
    ws1 = tmp_path / 'ws_cancel_mid'
    ws1.mkdir(mode=0o700)
    install_binding(ws1, 't1', 'a1', authority='pypsa-model-authority')
    transport = NationalCaseTransport(nc_bytes, nc_meta, fail=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            GatewayModelArtifactBroker(transport, chunk_bytes=32).stage_national_case(
                query, ws1, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert len(transport.calls) == 2
    assert not list(ws1.glob('inputs/grants/*.json'))
    assert not list(ws1.rglob('*.part'))

    # Cancellation after final chunk before grant commit
    ws2 = tmp_path / 'ws_cancel_last'
    ws2.mkdir(mode=0o700)
    install_binding(ws2, 't2', 'a2', authority='pypsa-model-authority')

    def cancel_on_last(chunk):
        if chunk['offset'] + chunk['bytes'] == chunk['total_bytes']:
            asyncio.current_task().cancel()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            GatewayModelArtifactBroker(
                NationalCaseTransport(nc_bytes, nc_meta, change=cancel_on_last), chunk_bytes=32,
            ).stage_national_case(query, ws2, 't2', 'a2', engine='pypsa', expires_at=exp_iso)
        )
    assert not list(ws2.glob('inputs/grants/*.json'))
    assert not list(ws2.rglob('*.part'))


def test_stage_national_case_station_equivalent_purpose_identity_and_baseline_review(tmp_path):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    pp_ws = tmp_path / 'se_ws'
    pp_ws.mkdir(mode=0o700)
    install_binding(pp_ws, 'task-se', 'att-se', authority='grid-simulator')

    case_id = '5' * 64
    pp_bytes, pp_meta = _national_pandapower_bundle()
    pp_meta['case_id'] = case_id
    pp_meta['selection_ref'] = 'sel:sgai-ah4:1238'
    pp_meta['source_snapshot_ref'] = 'snap:2026-12-18T12:38:00+08:00'
    pp_meta['review'] = {
        'converged': True,
        'reference_slack_power_mw': 12.45,
        'internal_line_active_loss_mw': 19.699,
        'measurement_deviation': {'max_p_mw': 0.35},
        'authority': 'forged-authority-must-strip',
        'model_revision': 'forged-rev-must-strip',
        'doc_path': '/Users/alice/private/report.pdf',
    }
    query = {
        'grid': 'SGAI-AH4',
        'case_kind': 'station_equivalent',
        'history_at': '2026-12-18T12:38:00+08:00',
        'expected_case_id': case_id,
        'purpose': 'open',
    }
    transport = NationalCaseTransport(pp_bytes, pp_meta)
    staged = asyncio.run(
        GatewayModelArtifactBroker(transport, chunk_bytes=128).stage_national_case(
            query, pp_ws, 'task-se', 'att-se', engine='pandapower', expires_at=exp_iso,
        )
    )
    assert transport.calls[0] == ('get_national_grid_case', {**query, 'engine': 'pandapower'})
    assert staged['case_id'] == case_id
    assert staged['artifact_ref'] == pp_meta['artifact_ref']
    assert staged['model_revision'] == pp_meta['baseline']['model_revision']
    assert staged['selection_ref'] == 'sel:sgai-ah4:1238'
    assert staged['source_snapshot_ref'] == 'snap:2026-12-18T12:38:00+08:00'
    assert staged['scenario_revision'] == 'c' * 64
    assert staged['baseline_review'] == {
        'converged': True,
        'reference_slack_power_mw': 12.45,
        'internal_line_active_loss_mw': 19.699,
        'measurement_deviation': {'max_p_mw': 0.35},
    }
    # On-disk grant preserves exact grid-model-input-grant/1 contract for Authorities.
    grant_id = staged['input_ref'].removeprefix('input:sha256:')
    persisted = json.loads((pp_ws / 'inputs/grants' / (grant_id + '.json')).read_text())
    assert set(persisted) == {
        'schema', 'input_ref', 'task_id', 'attempt_id', 'authority', 'artifact_ref',
        'bundle_sha256', 'bundle_bytes', 'engine', 'engine_version', 'model_id',
        'model_revision', 'scenario_revision', 'map_sha256', 'allow_demo', 'quality',
        'expires_at', 'revoked',
    }

    # Mismatched expected_case_id or invalid purpose is rejected without issuing a grant.
    mismatch_ws = tmp_path / 'se_mismatch'
    mismatch_ws.mkdir(mode=0o700)
    install_binding(mismatch_ws, 'task-m', 'att-m', authority='grid-simulator')
    wrong_meta = deepcopy(pp_meta)
    wrong_meta['case_id'] = '6' * 64
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(pp_bytes, wrong_meta), chunk_bytes=128).stage_national_case(
                query, mismatch_ws, 'task-m', 'att-m', engine='pandapower', expires_at=exp_iso,
            )
        )
    assert not list(mismatch_ws.glob('inputs/grants/*.json'))

    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(transport, chunk_bytes=128).stage_national_case(
                {**query, 'purpose': '../bad'}, mismatch_ws, 'task-m', 'att-m', engine='pandapower', expires_at=exp_iso,
            )
        )


def test_stage_national_case_enforces_separate_storage_processing_and_receipt_limits(tmp_path):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    nc_bytes, nc_meta = _national_pypsa_netcdf()

    ws = tmp_path / 'ws_limits'
    ws.mkdir(mode=0o700)
    install_binding(ws, 't1', 'a1', authority='pypsa-model-authority')

    # Storage limit fails fast after metadata call
    t_storage = NationalCaseTransport(nc_bytes, nc_meta)
    with pytest.raises(ModelArtifactError, match='model_artifact_storage_limit'):
        asyncio.run(
            GatewayModelArtifactBroker(t_storage, chunk_bytes=32, max_bundle_bytes=1).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert len(t_storage.calls) == 1

    # Processing limit on NetCDF fails fast before streaming chunks
    t_proc = NationalCaseTransport(nc_bytes, nc_meta)
    with pytest.raises(ModelArtifactError, match='model_artifact_processing_limit'):
        asyncio.run(
            GatewayModelArtifactBroker(t_proc, chunk_bytes=32, max_uncompressed_bytes=1).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert len(t_proc.calls) == 1

    # Receipt limit fails fast
    t_receipt = NationalCaseTransport(nc_bytes, nc_meta)
    with pytest.raises(ModelArtifactError, match='model_artifact_receipt_limit'):
        asyncio.run(
            GatewayModelArtifactBroker(t_receipt, chunk_bytes=32, max_receipt_bytes=1).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert len(t_receipt.calls) == 1
    assert not list(ws.glob('inputs/grants/*.json'))
    assert not list(ws.rglob('*.part'))


@pytest.mark.parametrize('mutation', [
    {'artifact_ref': 'd' * 64},
    {'offset': 1},
    {'bytes': 0},
    {'total_bytes': 1},
    {'sha256': 'e' * 64},
    {'next_offset': 0},
    {'content_base64': '!'},
    {'base64': 'AAAA'},
])
def test_stage_national_case_rejects_chunk_and_sha256_drift(tmp_path, mutation):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    ws = tmp_path / 'ws_drift'
    ws.mkdir(mode=0o700)
    install_binding(ws, 't1', 'a1', authority='pypsa-model-authority')
    transport = NationalCaseTransport(nc_bytes, nc_meta, change=lambda chunk: chunk.update(mutation))
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(transport, chunk_bytes=32).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert len(transport.calls) == 2
    assert not list(ws.glob('inputs/grants/*.json'))
    assert not list(ws.rglob('*.part'))


def test_stage_national_case_rejects_final_sha256_mismatch(tmp_path):
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace('+00:00', 'Z')
    query = {'grid': '测试省网', 'case_kind': 'branch', 'history_at': '2026-12-20T23:59:00+08:00', 'expected_case_id': '2' * 64}
    nc_bytes, nc_meta = _national_pypsa_netcdf()
    nc_meta['sha256'] = '0' * 64
    ws = tmp_path / 'ws_sha'
    ws.mkdir(mode=0o700)
    install_binding(ws, 't1', 'a1', authority='pypsa-model-authority')
    with pytest.raises(ModelArtifactError):
        asyncio.run(
            GatewayModelArtifactBroker(NationalCaseTransport(nc_bytes, nc_meta), chunk_bytes=32).stage_national_case(
                query, ws, 't1', 'a1', engine='pypsa', expires_at=exp_iso,
            )
        )
    assert not list(ws.glob('inputs/grants/*.json'))
    assert not list(ws.rglob('*.part'))
