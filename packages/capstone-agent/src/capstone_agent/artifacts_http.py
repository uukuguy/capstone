"""FastAPI HTTP routes for capstone-artifacts management, RBAC, and session tokens."""

from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .artifacts_store import ArtifactLifecycleError, FolderDepthExceeded

MAX_BODY_BYTES = 16384


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {'code': code, 'message': message})


async def _read_json(request: Request) -> dict[str, Any]:
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BODY_BYTES:
            raise _err(413, 'artifacts_payload_too_large', '请求体积超出限制。')
        buf.extend(chunk)
    try:
        parsed = json.loads(buf)
    except (ValueError, UnicodeError) as exc:
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 无效。') from exc
    if not isinstance(parsed, dict):
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 必须为对象。')
    return parsed


def register_artifacts_routes(
    app,
    *,
    artifact_store,
    bridge,
    workspace_store,
    authorize: Callable[[Request], Any],
    enabled_fn: Callable[[], bool],
) -> None:
    def _ensure_enabled() -> None:
        if not enabled_fn():
            raise _err(404, 'artifacts_disabled', '制品工坊功能尚未启用。')

    def _workspace_id(request: Request, explicit: str | None = None) -> str:
        return (explicit or request.headers.get('x-capstone-workspace') or 'enterprise').strip()

    def _require_role(request: Request, workspace_id: str, allowed: set[str]) -> tuple[str, str]:
        principal = getattr(request.state, 'principal', None)
        if principal is None:
            return ('operator', 'owner')
        if workspace_store is None:
            return (principal.user_id, 'owner')
        role = workspace_store.resolve_user_role(
            workspace_id,
            principal.user_id,
            is_admin=getattr(principal, 'role', '') == 'admin',
        )
        if role is None:
            raise _err(403, 'workspace_forbidden', '您无权访问此工作空间制品。')
        if role not in allowed:
            raise _err(403, 'artifact_write_forbidden', '只读成员不可创建、修改或发布制品。')
        return (principal.user_id, role)

    @app.get('/api/v1/threads/{thread_id}/artifacts')
    async def list_thread_artifacts(thread_id: str, request: Request, include_trashed: bool = False):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(artifact_store.list_artifacts, ws, thread_id=thread_id, include_trashed=include_trashed)
        return {'schema': 'capstone-artifacts/1', 'workspace_id': ws, 'thread_id': thread_id, 'artifacts': items}

    @app.post('/api/v1/threads/{thread_id}/artifacts')
    async def create_thread_artifact(thread_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            created = await run_in_threadpool(
                artifact_store.create_artifact,
                workspace_id=ws,
                thread_id=thread_id,
                artifact_type=str(body.get('artifact_type', 'docs')),
                title=str(body.get('title', '未命名制品')),
                source_file_name=body.get('source_file_name'),
                origin_channel=str(body.get('origin_channel', 'human')),
                created_by=user_id,
                folder_id=body.get('folder_id'),
                origin_attempt_id=body.get('origin_attempt_id'),
                origin_copilot_thread_id=body.get('origin_copilot_thread_id'),
                source_refs=body.get('source_refs'),
            )
        except ValueError as exc:
            raise _err(400, 'artifact_invalid', str(exc)) from exc
        return JSONResponse({'schema': 'capstone-artifact/1', 'artifact': created}, status_code=201)

    @app.patch('/api/v1/threads/{thread_id}/artifacts/{artifact_id}')
    async def update_thread_artifact(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            if 'lifecycle_state' in body:
                updated = await run_in_threadpool(
                    artifact_store.transition_lifecycle, ws, artifact_id, str(body['lifecycle_state']), user_id
                )
            else:
                kwargs: dict[str, Any] = {}
                if 'title' in body:
                    kwargs['title'] = str(body['title'])
                if 'folder_id' in body:
                    kwargs['folder_id'] = body['folder_id']
                if 'pinned' in body:
                    kwargs['pinned'] = bool(body['pinned'])
                updated = await run_in_threadpool(artifact_store.update_metadata, ws, artifact_id, **kwargs)
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '制品不存在。') from exc
        except (ValueError, ArtifactLifecycleError) as exc:
            raise _err(400, 'artifact_update_invalid', str(exc)) from exc
        return {'schema': 'capstone-artifact/1', 'artifact': updated}

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/session-token')
    async def issue_artifact_session_token(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, role = _require_role(request, ws, {'owner', 'editor', 'viewer'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        token = bridge.mint_token(user_id=user_id, workspace_id=ws, thread_id=thread_id, artifact_id=artifact_id, role=role)
        return {
            'schema': 'capstone-artifact-session-token/1',
            'artifact_id': artifact_id,
            'role': role,
            'token': token,
            'embed_url': bridge.embed_url(artifact_id=artifact_id, token=token),
            'expires_in_seconds': 600,
        }

    @app.get('/api/v1/workspaces/{workspace_id}/artifacts')
    async def list_workspace_artifacts(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(artifact_store.list_artifacts, workspace_id)
        return {'schema': 'capstone-artifacts/1', 'workspace_id': workspace_id, 'artifacts': items}

    @app.get('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def list_workspace_folders(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        folders = await run_in_threadpool(artifact_store.list_folders, workspace_id)
        return {'schema': 'capstone-artifact-folders/1', 'workspace_id': workspace_id, 'folders': folders}

    @app.post('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def create_workspace_folder(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        user_id, _role = _require_role(request, workspace_id, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            folder = await run_in_threadpool(
                artifact_store.create_folder,
                workspace_id,
                str(body.get('name', '')),
                user_id,
                parent_folder_id=body.get('parent_folder_id'),
                pinned=bool(body.get('pinned', False)),
            )
        except (ValueError, FolderDepthExceeded) as exc:
            raise _err(400, 'artifact_folder_invalid', str(exc)) from exc
        return JSONResponse({'schema': 'capstone-artifact-folder/1', 'folder': folder}, status_code=201)

    @app.delete('/api/v1/workspaces/{workspace_id}/artifact-folders/{folder_id}')
    async def delete_workspace_folder(workspace_id: str, folder_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor'})
        await run_in_threadpool(artifact_store.delete_folder, workspace_id, folder_id)
        return {'schema': 'capstone-artifact-folder-deleted/1', 'folder_id': folder_id}
