"""Bounded HTTP adapter for workspace listing, creation, metadata updates, and defaults."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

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


def register_workspace_routes(app, *, workspace_store, authorize) -> None:
    """Register managed workspace endpoints over an authenticated Thread host."""

    @app.get('/api/v1/workspaces')
    async def list_workspaces(request: Request, include_archived: bool = Query(default=False)):
        authorize(request)
        def load() -> dict[str, Any]:
            return {
                'schema': 'capstone-workspaces/1',
                'default_workspace': workspace_store.default_workspace_name(),
                'workspaces': workspace_store.list_workspaces(include_archived=include_archived),
            }
        return await run_in_threadpool(load)

    @app.post('/api/v1/workspaces')
    async def create_workspace(request: Request):
        authorize(request)
        body = await _read_json_body(request)
        if set(body) - {'name', 'display_name', 'description'} or 'name' not in body:
            raise _error(400, 'workspace_input_invalid', '请检查工作空间名称和说明。')
        if not isinstance(body.get('name'), str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间名称。')
        if 'display_name' in body and not isinstance(body['display_name'], str):
            raise _error(400, 'workspace_input_invalid', '请检查显示名称。')
        if 'description' in body and not isinstance(body['description'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间说明。')

        def create() -> dict[str, Any]:
            return workspace_store.create_workspace(
                name=body['name'],
                display_name=body.get('display_name'),
                description=body.get('description', ''),
            )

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
        allowed = {'display_name', 'description', 'archived'}
        if not body or set(body) - allowed:
            raise _error(400, 'workspace_input_invalid', '请提供有效的工作空间更新字段。')
        if 'display_name' in body and not isinstance(body['display_name'], str):
            raise _error(400, 'workspace_input_invalid', '请检查显示名称。')
        if 'description' in body and not isinstance(body['description'], str):
            raise _error(400, 'workspace_input_invalid', '请检查工作空间说明。')
        if 'archived' in body and type(body['archived']) is not bool:
            raise _error(400, 'workspace_input_invalid', '归档标志必须为布尔值。')

        def update() -> dict[str, Any]:
            return workspace_store.update_workspace(
                name,
                display_name=body.get('display_name'),
                description=body.get('description'),
                archived=body.get('archived'),
            )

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
