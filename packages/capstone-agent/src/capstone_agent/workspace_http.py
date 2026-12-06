"""Bounded HTTP adapter for workspace listing, creation, metadata updates, defaults, and RBAC."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .user_auth_store import AccountNotFound
from .workspace_registry import (
    WorkspaceAlreadyExists,
    WorkspaceNotFound,
    WorkspacePolicyError,
)

MAX_WORKSPACE_BODY_BYTES = 8192


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code, {'code': code, 'message': message})


async def _read_json_body(request: Request) -> dict[str, Any]:
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > MAX_WORKSPACE_BODY_BYTES:
            raise _error(413, 'workspace_input_invalid', '请求内容超出限制。')
        data.extend(part)
    try:
        parsed = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise _error(400, 'workspace_input_invalid', '请求格式无效。') from error
    if not isinstance(parsed, dict):
        raise _error(400, 'workspace_input_invalid', '请求格式无效。')
    return parsed


def register_workspace_routes(app, *, workspace_store, authorize, auth_store=None) -> None:
    """Register managed workspace and membership routes over an authenticated Thread host."""

    def _principal(request: Request):
        return getattr(request.state, 'principal', None)

    def _require_role(name: str, request: Request, allowed_roles: set[str]) -> Any:
        principal = _principal(request)
        if principal is None:
            return None
        role = workspace_store.resolve_user_role(
            name,
            principal.user_id,
            is_admin=principal.role == 'admin',
        )
        if role is None:
            raise _error(403, 'workspace_forbidden', '您无权访问此工作空间。')
        if role not in allowed_roles:
            raise _error(403, 'workspace_owner_required', '只有工作空间所有者可以管理设置或成员。')
        return principal

    @app.get('/api/v1/workspaces')
    async def list_workspaces(request: Request, include_archived: bool = Query(default=False)):
        authorize(request)
        principal = _principal(request)

        def load() -> dict[str, Any]:
            if principal is not None:
                items = workspace_store.list_workspaces_for_user(
                    principal.user_id,
                    is_admin=principal.role == 'admin',
                    include_archived=include_archived,
                )
                return {
                    'schema': 'capstone-workspaces/1',
                    'default_workspace': principal.default_workspace,
                    'workspaces': items,
                }
            return {
                'schema': 'capstone-workspaces/1',
                'default_workspace': workspace_store.default_workspace_name(),
                'workspaces': workspace_store.list_workspaces(include_archived=include_archived),
            }

        return await run_in_threadpool(load)

    @app.post('/api/v1/workspaces')
    async def create_workspace(request: Request):
        authorize(request)
        principal = _principal(request)
        body = await _read_json_body(request)
        if set(body) - {'name', 'display_name', 'description', 'visibility'} or 'name' not in body:
            raise _error(400, 'workspace_input_invalid', '请检查工作空间名称和说明。')
        if not isinstance(body.get('name'), str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间名称。')
        if 'display_name' in body and not isinstance(body['display_name'], str):
            raise _error(400, 'workspace_input_invalid', '请检查显示名称。')
        if 'description' in body and not isinstance(body['description'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间说明。')
        if 'visibility' in body and not isinstance(body['visibility'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间可见性。')

        def create() -> dict[str, Any]:
            ws = workspace_store.create_workspace(
                name=body['name'],
                display_name=body.get('display_name'),
                description=body.get('description', ''),
                visibility=body.get('visibility', 'shared'),
                owner_user_id=principal.user_id if principal is not None else None,
            )
            if principal is not None:
                ws['my_role'] = 'owner'
            return ws

        try:
            created = await run_in_threadpool(create)
        except WorkspaceAlreadyExists:
            raise _error(409, 'workspace_already_exists', '该工作空间名称已存在。') from None
        except WorkspacePolicyError as error:
            raise _error(400, error.code, str(error)) from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error) or '请检查工作空间名称和说明。') from None
        return JSONResponse({'schema': 'capstone-workspace/1', 'workspace': created}, status_code=201)

    @app.patch('/api/v1/workspaces/{name}')
    async def update_workspace(name: str, request: Request):
        authorize(request)
        body = await _read_json_body(request)
        allowed = {'display_name', 'description', 'archived', 'visibility'}
        if not body or set(body) - allowed:
            raise _error(400, 'workspace_input_invalid', '请提供有效的工作空间更新字段。')
        if 'display_name' in body and not isinstance(body['display_name'], str):
            raise _error(400, 'workspace_input_invalid', '请检查显示名称。')
        if 'description' in body and not isinstance(body['description'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间说明。')
        if 'archived' in body and type(body['archived']) is not bool:
            raise _error(400, 'workspace_input_invalid', '归档标志必须为布尔值。')
        if 'visibility' in body and not isinstance(body['visibility'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间可见性。')

        def update() -> dict[str, Any]:
            try:
                workspace_store.get_workspace(name)
            except WorkspaceNotFound:
                raise
            principal = _require_role(name, request, {'owner'})
            ws = workspace_store.update_workspace(
                name,
                display_name=body.get('display_name'),
                description=body.get('description'),
                archived=body.get('archived'),
                visibility=body.get('visibility'),
            )
            if principal is not None:
                ws['my_role'] = workspace_store.resolve_user_role(
                    ws['name'],
                    principal.user_id,
                    is_admin=principal.role == 'admin',
                )
            return ws

        try:
            updated = await run_in_threadpool(update)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except WorkspacePolicyError as error:
            raise _error(409, error.code, str(error)) from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error) or '请检查工作空间更新内容。') from None
        return {'schema': 'capstone-workspace/1', 'workspace': updated}

    @app.post('/api/v1/workspaces/{name}/set-default')
    async def set_default_workspace(name: str, request: Request):
        authorize(request)
        principal = _principal(request)
        if principal is not None and principal.role != 'admin':
            raise _error(403, 'admin_required', '只有管理员可以修改全局默认工作空间。')

        def promote() -> dict[str, Any]:
            return workspace_store.set_default(name)

        try:
            updated = await run_in_threadpool(promote)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except WorkspacePolicyError as error:
            raise _error(409, error.code, str(error)) from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error) or '工作空间名称无效。') from None
        return {
            'schema': 'capstone-workspace/1',
            'workspace': updated,
            'default_workspace': updated['name'],
        }

    def _enrich_members(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if auth_store is None:
            return members
        enriched = []
        for item in members:
            row = dict(item)
            if not row.get('username'):
                try:
                    acct = auth_store.get_account(row['user_id'])
                    row['username'] = acct['username']
                    row['display_name'] = acct['display_name']
                except AccountNotFound:
                    pass
            enriched.append(row)
        return enriched

    @app.get('/api/v1/workspaces/{name}/members')
    async def list_workspace_members(name: str, request: Request):
        authorize(request)

        def load() -> dict[str, Any]:
            workspace_store.get_workspace(name)
            _require_role(name, request, {'owner', 'editor', 'viewer'})
            members = _enrich_members(workspace_store.list_members(name))
            return {
                'schema': 'capstone-workspace-members/1',
                'workspace': name,
                'members': members,
            }

        try:
            return await run_in_threadpool(load)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error)) from None

    @app.get('/api/v1/workspaces/{name}/member-candidates')
    async def list_member_candidates(name: str, request: Request, q: str = Query(default='', max_length=64)):
        authorize(request)

        def load() -> dict[str, Any]:
            workspace_store.get_workspace(name)
            _require_role(name, request, {'owner'})
            candidates = auth_store.search_candidates(q, limit=20) if auth_store is not None else []
            return {
                'schema': 'capstone-workspace-member-candidates/1',
                'workspace': name,
                'candidates': candidates,
            }

        try:
            return await run_in_threadpool(load)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error)) from None

    @app.put('/api/v1/workspaces/{name}/members/{user_id}')
    async def upsert_workspace_member(name: str, user_id: str, request: Request):
        authorize(request)
        body = await _read_json_body(request)
        if set(body) - {'role'} or 'role' not in body or not isinstance(body['role'], str):
            raise _error(400, 'workspace_input_invalid', '请提供有效的成员角色。')

        def save() -> dict[str, Any]:
            workspace_store.get_workspace(name)
            principal = _require_role(name, request, {'owner'})
            if auth_store is not None:
                try:
                    acct = auth_store.get_account(user_id)
                except AccountNotFound:
                    raise _error(404, 'account_not_found', '目标用户不存在。') from None
                if acct.get('disabled'):
                    raise _error(409, 'account_disabled', '已停用的账号不能加入工作空间。')
            member = workspace_store.upsert_member(
                name,
                user_id,
                body['role'],
                added_by=principal.user_id if principal is not None else None,
            )
            enriched = _enrich_members([member])[0]
            return {'schema': 'capstone-workspace-member/1', 'member': enriched}

        try:
            return await run_in_threadpool(save)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except WorkspacePolicyError as error:
            status = 409 if error.code in {'workspace_last_owner_required', 'workspace_personal_single_owner'} else 400
            raise _error(status, error.code, str(error)) from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error)) from None

    @app.delete('/api/v1/workspaces/{name}/members/{user_id}')
    async def delete_workspace_member(name: str, user_id: str, request: Request):
        authorize(request)

        def remove() -> dict[str, Any]:
            workspace_store.get_workspace(name)
            principal = _principal(request)
            if principal is not None and principal.user_id != user_id:
                _require_role(name, request, {'owner'})
            elif principal is not None:
                _require_role(name, request, {'owner', 'editor', 'viewer'})
            workspace_store.remove_member(name, user_id)
            return {'schema': 'capstone-workspace-member-removed/1', 'workspace': name, 'user_id': user_id}

        try:
            return await run_in_threadpool(remove)
        except WorkspaceNotFound:
            raise _error(404, 'workspace_not_found', '工作空间不存在。') from None
        except WorkspacePolicyError as error:
            raise _error(409, error.code, str(error)) from None
        except ValueError as error:
            raise _error(400, 'workspace_input_invalid', str(error)) from None
