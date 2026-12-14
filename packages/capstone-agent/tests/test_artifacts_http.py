import io
import zipfile

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from capstone_agent.artifacts_bridge import (
    ArtifactsBridge,
    inline_local_markdown_images,
    inspect_html_self_contained,
    verify_artifact_session_token,
)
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


def _make_client(tmp_path, roles, enabled=True, local_images=None, product_resolver=None, bridge=None):
    app = FastAPI()
    store = ArtifactStore(sqlite_path=str(tmp_path / 'art_http.db'))
    store.initialize()
    secret = 'test-artifacts-secret-at-least-32-chars!!'
    active_bridge = bridge or ArtifactsBridge(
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

    def resolver(ws: str, thread_id: str, src: str):
        return (local_images or {}).get((ws, thread_id, src))

    register_artifacts_routes(
        app,
        artifact_store=store,
        bridge=active_bridge,
        workspace_store=ws_store,
        authorize=authorize,
        enabled_fn=lambda: enabled,
        local_image_resolver=resolver,
        product_resolver=product_resolver,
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

    folder_res = client.post('/api/v1/workspaces/enterprise/artifact-folders', headers=headers_editor, json={'name': '目录A'})
    assert folder_res.status_code == 201
    folder_id = folder_res.json()['folder']['folder_id']

    # Viewer cannot create, mutate, publish, dispatch comments, convert, or rename folders
    assert client.post('/api/v1/threads/thr_1/artifacts', headers=headers_viewer, json={'artifact_type': 'docs', 'title': 'X', 'origin_channel': 'human'}).status_code == 403
    assert client.patch(f'/api/v1/threads/thr_1/artifacts/{art_id}', headers=headers_viewer, json={'title': 'Hijack'}).status_code == 403
    assert client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/publish', headers=headers_viewer, json={}).status_code == 403
    assert client.post('/api/v1/threads/thr_1/artifacts/from-product', headers=headers_viewer, json={'file_name': 'a.html'}).status_code == 403
    assert client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/dispatch-comments', headers=headers_viewer, json={'target': 'copilot', 'anchors': ['p1']}).status_code == 403
    assert client.post('/api/v1/workspaces/enterprise/artifact-folders', headers=headers_viewer, json={'name': 'Folder'}).status_code == 403
    assert client.patch(f'/api/v1/workspaces/enterprise/artifact-folders/{folder_id}', headers=headers_viewer, json={'name': 'Hijack'}).status_code == 403

    # Outsider cannot list, export, read revisions, or mint token
    assert client.get('/api/v1/threads/thr_1/artifacts', headers=headers_outsider).status_code == 403
    assert client.get(f'/api/v1/threads/thr_1/artifacts/{art_id}/revisions', headers=headers_outsider).status_code == 403
    assert client.get(f'/api/v1/threads/thr_1/artifacts/{art_id}/export', headers=headers_outsider).status_code == 403
    assert client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_outsider).status_code == 403

    # Viewer receives read-only viewer token and can inspect revisions/export
    tok_res = client.post(f'/api/v1/threads/thr_1/artifacts/{art_id}/session-token', headers=headers_viewer)
    assert tok_res.status_code == 200
    claims = verify_artifact_session_token(tok_res.json()['token'], secret)
    assert claims is not None
    assert claims['role'] == 'viewer'
    assert claims['artifact_id'] == art_id
    assert client.get(f'/api/v1/threads/thr_1/artifacts/{art_id}/revisions', headers=headers_viewer).status_code == 200
    exp_res = client.get(f'/api/v1/threads/thr_1/artifacts/{art_id}/export?format=oa.zip', headers=headers_viewer)
    assert exp_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exp_res.content)) as zf:
        assert 'manifest.json' in zf.namelist()


def test_html_self_contained_from_product_publish_dispatch_and_folder_update(tmp_path):
    client, _secret = _make_client(tmp_path, {('enterprise', 'usr_editor'): 'editor'})
    headers = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}

    html_body = (
        '<!doctype html><html><head><title>华东电网潮流月报</title></head>'
        '<body><h1>潮流结果</h1><img src="https://evil.example.com/pixel.png"><img src="data:image/png;base64,AA=="></body></html>'
    )
    check = inspect_html_self_contained(html_body)
    assert check['self_contained'] is False
    assert check['blocked_external_refs'] == ['https://evil.example.com/pixel.png']

    conv_res = client.post(
        '/api/v1/threads/thr_2/artifacts/from-product',
        headers=headers,
        json={
            'file_name': 'report.html',
            'content': html_body,
            'product_ref': {'schema': 'capstone-product-ref/1', 'origin': 'native_file', 'artifact_id': 'file_1'},
        },
    )
    assert conv_res.status_code == 201
    art = conv_res.json()['artifact']
    assert art['artifact_type'] == 'page'
    assert art['title'] == '华东电网潮流月报'
    assert conv_res.json()['self_contained_check']['self_contained'] is False

    pub_res = client.post(
        f"/api/v1/threads/thr_2/artifacts/{art['artifact_id']}/publish",
        headers=headers,
        json={'note': '正式发布 v1', 'export_format': 'html', 'content': html_body},
    )
    assert pub_res.status_code == 201
    pub_data = pub_res.json()
    assert pub_data['revision']['revision'] == 1
    assert pub_data['product_ref']['schema'] == 'capstone-product-ref/1'
    assert pub_data['blocked_external_refs'] == ['https://evil.example.com/pixel.png']

    revs_res = client.get(f"/api/v1/threads/thr_2/artifacts/{art['artifact_id']}/revisions", headers=headers)
    assert revs_res.status_code == 200
    assert len(revs_res.json()['revisions']) == 1

    disp_res = client.post(
        f"/api/v1/threads/thr_2/artifacts/{art['artifact_id']}/dispatch-comments",
        headers=headers,
        json={'target': 'copilot', 'anchors': ['table#bus-voltages'], 'instruction': '补充越限母线说明'},
    )
    assert disp_res.status_code == 200
    assert 'table#bus-voltages' in disp_res.json()['draft_prompt']

    folder_res = client.post('/api/v1/workspaces/enterprise/artifact-folders', headers=headers, json={'name': '旧目录'})
    fid = folder_res.json()['folder']['folder_id']
    upd_folder = client.patch(f'/api/v1/workspaces/enterprise/artifact-folders/{fid}', headers=headers, json={'name': '正式汇报', 'pinned': True})
    assert upd_folder.status_code == 200
    assert upd_folder.json()['folder']['name'] == '正式汇报'
    assert upd_folder.json()['folder']['pinned'] is True


def test_markdown_inline_images_and_internal_control_tool_auth_and_collision_guard(tmp_path):
    inlined, blocked = inline_local_markdown_images(
        '![局部图](./charts/bus.png)\n![外链](https://cdn.example.com/leak.png)',
        lambda src: (b'PNGDATA', 'image/png') if src == './charts/bus.png' else None,
    )
    assert 'data:image/png;base64,UE5HREFUQQ==' in inlined
    assert '[已拦截外部图片: 外链]' in inlined
    assert blocked == ['https://cdn.example.com/leak.png']

    client, _ = _make_client(tmp_path, {('enterprise', 'usr_editor'): 'editor'})
    # Missing or invalid control token rejected with 401
    assert client.post('/api/internal/artifacts/tool', json={'action': 'list', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_1'}).status_code == 401
    assert client.post('/api/internal/artifacts/tool', headers={'x-capstone-artifacts-control-token': 'wrong'}, json={'action': 'list', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_1'}).status_code == 401

    ctrl_headers = {'x-capstone-artifacts-control-token': 'ctrl-secret'}
    r1 = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl_headers,
        json={'action': 'create', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_1', 'artifact_type': 'docs', 'source_file_name': 'report.md', 'content': '# 电网日报\n第一轮'},
    )
    assert r1.status_code == 200
    a1 = r1.json()['artifact']

    r2 = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl_headers,
        json={'action': 'create', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_2', 'artifact_type': 'docs', 'source_file_name': 'report.md', 'content': '# 电网日报\n第二轮'},
    )
    assert r2.status_code == 200
    a2 = r2.json()['artifact']
    assert a1['artifact_id'] != a2['artifact_id']
    assert a2['title'] == '电网日报 · 第2轮'

    # Mutating without explicit artifact_id rejected with 400
    no_id = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl_headers,
        json={'action': 'data_op', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_3'},
    )
    assert no_id.status_code == 400

    # Publishing with explicit artifact_id succeeds
    pub = client.post(
        '/api/internal/artifacts/tool',
        headers=ctrl_headers,
        json={'action': 'publish', 'workspace_id': 'enterprise', 'thread_id': 'thr_pi', 'attempt_id': 'att_3', 'artifact_id': a1['artifact_id'], 'note': 'Pi 交付'},
    )
    assert pub.status_code == 200
    assert pub.json()['revision']['revision'] == 1


def test_capstone_workspace_header_accepted_alongside_x_capstone_workspace(tmp_path):
    client, _ = _make_client(tmp_path, {('ws_alpha', 'usr_editor'): 'editor'})
    headers = {'x-test-user': 'usr_editor', 'capstone-workspace': 'ws_alpha'}
    res = client.post(
        '/api/v1/threads/thr_ws/artifacts',
        headers=headers,
        json={'artifact_type': 'docs', 'title': '空间头测试', 'origin_channel': 'human'},
    )
    assert res.status_code == 201
    assert res.json()['artifact']['workspace_id'] == 'ws_alpha'


def test_from_product_resolves_binary_and_deduplicates_with_backfill(tmp_path):
    ensure_calls: list[dict] = []

    class _RecordingBridge(ArtifactsBridge):
        def ensure_remote_artifact(self, **kwargs):
            ensure_calls.append(kwargs)
            return True

    bridge = _RecordingBridge(
        artifacts_origin='http://artifacts:4900',
        control_token='ctrl-secret',
        token_secret='test-artifacts-secret-at-least-32-chars!!',
    )
    sample_pptx = b'PK\x03\x04FAKE_PPTX_BYTES'
    sample_pdf = b'%PDF-1.4\nFAKE_PDF'

    def resolve_bytes(thread_id: str, ref: dict) -> bytes | None:
        if ref.get('product_id') == 'prod_pptx':
            return sample_pptx
        if ref.get('product_id') == 'prod_pdf':
            return sample_pdf
        return None

    client, _ = _make_client(
        tmp_path,
        {('enterprise', 'usr_editor'): 'editor'},
        product_resolver=resolve_bytes,
        bridge=bridge,
    )
    headers = {'x-test-user': 'usr_editor', 'x-capstone-workspace': 'enterprise'}
    pptx_ref = {'schema': 'capstone-product-ref/1', 'origin': 'native_file', 'product_id': 'prod_pptx', 'digest': 'sha_1'}

    first = client.post(
        '/api/v1/threads/thr_prod/artifacts/from-product',
        headers=headers,
        json={'file_name': '总结.pptx', 'title': '电网总结.pptx', 'product_ref': pptx_ref},
    )
    assert first.status_code == 201
    first_art = first.json()['artifact']
    assert first.json()['reused'] is False
    assert first_art['artifact_type'] == 'slides'
    assert len(ensure_calls) == 1
    assert ensure_calls[0]['content_bytes'] == sample_pptx
    assert ensure_calls[0]['file_name'] == '总结.pptx'
    assert ensure_calls[0]['overwrite_if_empty'] is False

    # Re-opening the same product_ref reuses the artifact (no '第2轮' duplicate) and sets overwrite_if_empty=True
    second = client.post(
        '/api/v1/threads/thr_prod/artifacts/from-product',
        headers=headers,
        json={'file_name': '总结.pptx', 'title': '电网总结.pptx', 'product_ref': pptx_ref},
    )
    assert second.status_code == 200
    assert second.json()['reused'] is True
    assert second.json()['artifact']['artifact_id'] == first_art['artifact_id']
    assert len(ensure_calls) == 2
    assert ensure_calls[1]['overwrite_if_empty'] is True
    assert ensure_calls[1]['content_bytes'] == sample_pptx

    # PDF resolves cleanly as docs
    pdf_res = client.post(
        '/api/v1/threads/thr_prod/artifacts/from-product',
        headers=headers,
        json={
            'file_name': '分析报告.pdf',
            'title': '分析报告.pdf',
            'product_ref': {'schema': 'capstone-product-ref/1', 'origin': 'native_file', 'product_id': 'prod_pdf', 'digest': 'sha_2'},
        },
    )
    assert pdf_res.status_code == 201
    assert pdf_res.json()['artifact']['artifact_type'] == 'docs'
    assert ensure_calls[2]['content_bytes'] == sample_pdf
