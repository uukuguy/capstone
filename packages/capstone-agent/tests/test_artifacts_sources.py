import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import pytest

from capstone_agent.artifacts_bridge import ArtifactsBridge
from capstone_agent.artifacts_http import register_artifacts_routes
from capstone_agent.artifacts_sources import (
    MAX_INJECTED_ROWS,
    MAX_INJECTED_SLICE_BYTES,
    SourceImmutabilityError,
    SourceValidationError,
    build_verified_grid_source,
    build_verified_retrieval_source,
)
from capstone_agent.artifacts_store import ArtifactStore


class _FakePrincipal:
    def __init__(self, user_id: str, role: str = 'member') -> None:
        self.user_id = user_id
        self.role = role


class _FakeWorkspaceStore:
    def __init__(self, roles: dict[tuple[str, str], str]) -> None:
        self._roles = roles

    def resolve_user_role(self, workspace_id: str, user_id: str, *, is_admin: bool = False):
        return 'owner' if is_admin else self._roles.get((workspace_id, user_id))


def _make_client(tmp_path):
    app = FastAPI()
    store = ArtifactStore(sqlite_path=str(tmp_path / 'art_sources.db'))
    store.initialize()
    bridge = ArtifactsBridge(
        artifacts_origin='http://artifacts:4900',
        control_token='ctrl-secret',
        token_secret='test-artifacts-secret-at-least-32-chars!!',
    )
    ws_store = _FakeWorkspaceStore({('enterprise', 'usr_editor'): 'editor', ('enterprise', 'usr_viewer'): 'viewer'})

    def authorize(request: Request):
        user_id = request.headers.get('x-test-user')
        if not user_id:
            raise HTTPException(401, {'code': 'auth_required', 'message': 'Sign in required'})
        request.state.principal = _FakePrincipal(user_id)

    register_artifacts_routes(
        app,
        artifact_store=store,
        bridge=bridge,
        workspace_store=ws_store,
        authorize=authorize,
        enabled_fn=lambda: True,
    )
    return TestClient(app), store


def test_verified_grid_source_fingerprint_immutable_across_human_and_copilot_edits(tmp_path):
    client, store = _make_client(tmp_path)
    headers = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}

    art = client.post(
        '/api/v1/threads/thr_1/artifacts',
        headers=headers,
        json={'artifact_type': 'data', 'title': '华北潮流对比', 'origin_channel': 'human'},
    ).json()['artifact']
    art_id = art['artifact_id']

    grid_inj = client.post(
        f'/api/v1/threads/thr_1/artifacts/{art_id}/sources/inject',
        headers=headers,
        json={
            'kind': 'grid_authority',
            'source': {
                'schema': 'capstone-result-projection/1.0',
                'result_id': 'res_ac_001',
                'model_id': 'case39',
                'model_revision': 'rev_10',
                'evidence_refs': ['ev_pf_001'],
                'rows': [{'line': 'L12', 'loading_pct': 98.4}],
                'summary': {'max_loading_pct': 98.4},
            },
        },
    )
    assert grid_inj.status_code == 201
    injected_src = grid_inj.json()['source']
    orig_fp = injected_src['immutable_fingerprint']
    assert injected_src['trust'] == 'verified'
    assert injected_src['editable'] is False
    assert injected_src['model_revision'] == 'rev_10'

    # Tampering or dropping verified sources on human/copilot revision is rejected
    tampered = {**injected_src, 'model_revision': 'rev_forged'}
    with pytest.raises(SourceImmutabilityError):
        store.create_or_revise_artifact(
            workspace_id='enterprise',
            thread_id='thr_1',
            artifact_type='data',
            origin_channel='copilot',
            created_by='usr_editor',
            explicit_artifact_id=art_id,
            source_refs=[tampered],
        )

    bad_http = client.post(
        '/api/v1/threads/thr_1/artifacts',
        headers=headers,
        json={
            'artifact_type': 'data',
            'origin_channel': 'copilot',
            'explicit_artifact_id': art_id,
            'source_refs': [tampered],
        },
    )
    assert bad_http.status_code == 400

    # Valid copilot revision & publish preserve immutable_fingerprint
    ok_http = client.post(
        '/api/v1/threads/thr_1/artifacts',
        headers=headers,
        json={
            'artifact_type': 'data',
            'origin_channel': 'copilot',
            'explicit_artifact_id': art_id,
            'source_refs': [injected_src],
        },
    )
    assert ok_http.status_code == 200
    assert ok_http.json()['artifact']['source_refs_json'][0]['immutable_fingerprint'] == orig_fp


def test_staleness_detection_and_atomic_rebind_preserve_published_history(tmp_path):
    client, _store = _make_client(tmp_path)
    headers_ed = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}
    headers_vw = {'x-test-user': 'usr_viewer', 'x-capstone-workspace': 'enterprise'}

    art_id = client.post(
        '/api/v1/threads/thr_2/artifacts',
        headers=headers_ed,
        json={'artifact_type': 'page', 'title': '电压越限简报', 'origin_channel': 'main_thread'},
    ).json()['artifact']['artifact_id']

    inj = client.post(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/sources/inject',
        headers=headers_ed,
        json={
            'kind': 'grid_authority',
            'source': {
                'schema': 'capstone-result-projection/1.0',
                'result_id': 'res_101',
                'model_id': 'ieee39',
                'model_revision': 'rev_1',
                'evidence_refs': ['ev_101'],
                'rows': [{'bus': 'Bus 31', 'vm_pu': 0.92}],
            },
        },
    )
    assert inj.status_code == 201
    prev_source = inj.json()['source']

    # Publish v1 against rev_1
    pub_v1 = client.post(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/publish',
        headers=headers_ed,
        json={'note': 'v1'},
    )
    assert pub_v1.status_code == 201

    # Upstream model_revision advances to rev_2 -> staleness flagged
    stale_check = client.get(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/sources',
        headers=headers_vw,
        params={'model_revisions': json.dumps({'ieee39': 'rev_2'})},
    )
    assert stale_check.status_code == 200
    body = stale_check.json()
    assert body['edit_layer_trust'] == 'human_or_copilot_edited'
    assert body['has_stale_sources'] is True
    assert body['stale_count'] == 1
    assert body['sources'][0]['freshness'] == 'stale'
    assert body['sources'][0]['latest_ref'] == 'rev_2'

    # Viewer forbidden from inject or rebind
    assert client.post(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/sources/rebind',
        headers=headers_vw,
        json={'previous_source_id': prev_source['source_id'], 'kind': 'grid_authority', 'source': {}},
    ).status_code == 403

    # Editor rebinds to rev_2 -> fresh again while v1 published snapshot keeps rev_1
    reb = client.post(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/sources/rebind',
        headers=headers_ed,
        json={
            'previous_source_id': prev_source['source_id'],
            'kind': 'grid_authority',
            'source': {
                'schema': 'capstone-result-projection/1.0',
                'result_id': 'res_102',
                'model_id': 'ieee39',
                'model_revision': 'rev_2',
                'evidence_refs': ['ev_102'],
                'rows': [{'bus': 'Bus 31', 'vm_pu': 0.98}],
            },
        },
    )
    assert reb.status_code == 200
    assert reb.json()['source']['supersedes_source_id'] == prev_source['source_id']
    assert reb.json()['source']['previous_fingerprint'] == prev_source['immutable_fingerprint']

    fresh_check = client.get(
        f'/api/v1/threads/thr_2/artifacts/{art_id}/sources',
        headers=headers_ed,
        params={'model_revisions': json.dumps({'ieee39': 'rev_2'})},
    )
    assert fresh_check.json()['has_stale_sources'] is False
    assert fresh_check.json()['sources'][0]['freshness'] == 'current'

    revs = client.get(f'/api/v1/threads/thr_2/artifacts/{art_id}/revisions', headers=headers_ed).json()['revisions']
    assert revs[0]['source_refs_json'][0]['model_revision'] == 'rev_1'


def test_gb_scale_bounded_slice_allows_multi_gb_pointer_and_rejects_raw_oversized_payloads(tmp_path):
    bounded = build_verified_retrieval_source(
        {
            'kind': 'reviewed_retrieval',
            'resource_id': 'res_2gb_csv',
            'version': 3,
            'digest': 'd' * 64,
            'display_label': '2 GiB 全网母线历史量测切片',
            'total_bytes': 2 * 1024 * 1024 * 1024,
            'total_rows': 5_000_000,
            'columns': ['ts', 'bus_id', 'vm_pu'],
            'rows': [['2026-12-14T00:00:00Z', 'B01', 1.01] for _ in range(10)],
        }
    )
    assert bounded['bounded_slice']['total_bytes'] == 2 * 1024 * 1024 * 1024
    assert bounded['bounded_slice']['slice_rows'] == 10
    assert bounded['bounded_slice']['truncated'] is True
    assert bounded['bounded_slice']['pointer_only'] is False

    # Reject raw_base64 full-file embedding
    with pytest.raises(SourceValidationError):
        build_verified_retrieval_source(
            {
                'kind': 'enterprise_resource',
                'resource_id': 'res_b64',
                'version': 1,
                'digest': 'e' * 64,
                'display_label': 'bad',
                'raw_base64': 'AAAA',
            }
        )

    # Reject row count above MAX_INJECTED_ROWS
    with pytest.raises(SourceValidationError):
        build_verified_retrieval_source(
            {
                'kind': 'reviewed_retrieval',
                'resource_id': 'res_many',
                'version': 1,
                'digest': 'f' * 64,
                'display_label': 'too many rows',
                'rows': [[i] for i in range(MAX_INJECTED_ROWS + 1)],
            }
        )

    # Reject serialized slice > MAX_INJECTED_SLICE_BYTES
    with pytest.raises(SourceValidationError):
        build_verified_grid_source(
            {
                'schema': 'capstone-result-projection/1.0',
                'result_id': 'res_huge',
                'model_id': 'case39',
                'model_revision': 'rev_1',
                'evidence_refs': ['ev_1'],
                'rows': [{'blob': 'x' * (MAX_INJECTED_SLICE_BYTES + 1024)}],
            }
        )

    # Internal tool inject_source & sources actions work with control token
    client, _ = _make_client(tmp_path)
    headers_ed = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}
    art_id = client.post(
        '/api/v1/threads/thr_pi/artifacts',
        headers=headers_ed,
        json={'artifact_type': 'sheets', 'title': '大表切片分析', 'origin_channel': 'main_thread'},
    ).json()['artifact']['artifact_id']

    ctrl = {'x-capstone-artifacts-control-token': 'ctrl-secret'}
    tool_inj = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl,
        json={
            'action': 'inject_source',
            'workspace_id': 'enterprise',
            'thread_id': 'thr_pi',
            'attempt_id': 'att_pi_1',
            'artifact_id': art_id,
            'kind': 'reviewed_retrieval',
            'source': {
                'resource_id': 'res_2gb_csv',
                'version': 2,
                'digest': 'c' * 64,
                'display_label': '2 GiB 全网历史量测',
                'total_bytes': 2 * 1024 * 1024 * 1024,
                'total_rows': 5_000_000,
                'rows': [['t1', 'B01', 1.0]],
            },
        },
    )
    assert tool_inj.status_code == 200
    assert tool_inj.json()['source']['trust'] == 'verified'

    tool_src = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl,
        json={
            'action': 'sources',
            'workspace_id': 'enterprise',
            'thread_id': 'thr_pi',
            'attempt_id': 'att_pi_1',
            'artifact_id': art_id,
            'resource_versions': {'res_2gb_csv': 3},
        },
    )
    assert tool_src.status_code == 200
    assert tool_src.json()['has_stale_sources'] is True
    assert tool_src.json()['sources'][0]['latest_ref'] == '3'
