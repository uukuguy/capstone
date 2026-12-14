from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from capstone_agent.artifacts_bridge import ArtifactsBridge, verify_artifact_session_token
from capstone_agent.artifacts_http import register_artifacts_routes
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


def _make_client(tmp_path, roles, enabled=True):
    app = FastAPI()
    store = ArtifactStore(sqlite_path=str(tmp_path / 'art_http.db'))
    store.initialize()
    secret = 'test-artifacts-secret-at-least-32-chars!!'
    bridge = ArtifactsBridge(
        artifacts_origin='http://artifacts:4900',
        control_token='ctrl-secret',
        token_secret=secret,
        lane='default',
    )
    ws_store = _FakeWorkspaceStore(roles)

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
        enabled_fn=lambda: enabled,
    )
    return TestClient(app), secret


def test_rbac_enforcement_and_session_token_minting(tmp_path):
    client, secret = _make_client(
        tmp_path,
        {('enterprise', 'usr_editor'): 'editor', ('enterprise', 'usr_viewer'): 'viewer'},
    )
    headers_editor = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}
    headers_viewer = {'x-test-user': 'usr_viewer', 'x-capstone-workspace': 'enterprise'}
    headers_outsider = {'x-test-user': 'usr_outsider', 'x-capstone-workspace': 'enterprise'}

    res_create = client.post(
        '/api/v1/threads/thr_1/artifacts',
        headers=headers_editor,
        json={'artifact_type': 'docs', 'title': '电网日报', 'source_file_name': 'report.md', 'origin_channel': 'human'},
    )
    assert res_create.status_code == 201
    art_id = res_create.json()['artifact']['artifact_id']

    # Viewer cannot create or modify folders/artifacts
    assert client.post('/api/v1/threads/thr_1/artifacts', headers=headers_viewer, json={'artifact_type': 'docs', 'title': 'X', 'origin_channel': 'human'}).status_code == 403
    assert client.patch(f'/api/v1/threads/thr_1/artifacts/{art_id}', headers=headers_viewer, json={'title': 'Hijack'}).status_code == 403
    assert client.post('/api/v1/workspaces/enterprise/artifact-folders', headers=headers_viewer, json={'name': 'Folder'}).status_code == 403

    # Outsider cannot list or mint token
    assert client.get('/api/v1/threads/thr_1/artifacts', headers=headers_outsider).status_code == 403
    assert client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_outsider).status_code == 403

    # Viewer receives read-only viewer token
    tok_res = client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_viewer)
    assert tok_res.status_code == 200
    claims = verify_artifact_session_token(tok_res.json()['token'], secret)
    assert claims is not None
    assert claims['role'] == 'viewer'
    assert claims['artifact_id'] == art_id
