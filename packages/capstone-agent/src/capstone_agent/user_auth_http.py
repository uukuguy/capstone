"""Bounded HTTP adapter for account bootstrap, login, sessions, preferences, and user admin."""

from __future__ import annotations

from collections import deque
import hmac
import json
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .auth_providers import AuthenticatedPrincipal, SESSION_COOKIE_NAME
from .user_auth_store import (
    AccountAlreadyExists,
    AccountNotFound,
    AuthStoreError,
    BootstrapAlreadyCompleted,
    DEFAULT_SESSION_TTL_SECONDS,
)

MAX_AUTH_BODY_BYTES = 8192
_LOGIN_WINDOW_SECONDS = 60.0
_LOGIN_MAX_ATTEMPTS = 12


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code, {"code": code, "message": message})


async def _read_json_body(request: Request) -> dict[str, Any]:
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > MAX_AUTH_BODY_BYTES:
            raise _error(413, "auth_input_invalid", "请求内容超出限制。")
        data.extend(part)
    try:
        parsed = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise _error(400, "auth_input_invalid", "请求格式无效。") from error
    if not isinstance(parsed, dict):
        raise _error(400, "auth_input_invalid", "请求格式无效。")
    return parsed


class _LoginLimiter:
    """In-process sliding-window throttle for failed login attempts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}

    def is_limited(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._failures.get(key)
            if not bucket:
                return False
            while bucket and now - bucket[0] > _LOGIN_WINDOW_SECONDS:
                bucket.popleft()
            if not bucket:
                self._failures.pop(key, None)
                return False
            return len(bucket) >= _LOGIN_MAX_ATTEMPTS

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._failures.setdefault(key, deque())
            while bucket and now - bucket[0] > _LOGIN_WINDOW_SECONDS:
                bucket.popleft()
            bucket.append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def _cookie_secure(request: Request, configured_secure: bool) -> bool:
    if configured_secure:
        return True
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto == "https"


def _set_session_cookie(
    response: JSONResponse,
    request: Request,
    token: str,
    *,
    max_age: int,
    configured_secure: bool,
    cookie_name: str = SESSION_COOKIE_NAME,
) -> None:
    response.set_cookie(
        key=cookie_name,
        value=token,
        max_age=max_age,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request, configured_secure),
    )


def _clear_session_cookie(
    response: JSONResponse,
    request: Request,
    *,
    configured_secure: bool,
    cookie_name: str = SESSION_COOKIE_NAME,
) -> None:
    response.delete_cookie(
        key=cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request, configured_secure),
    )


def _is_loopback_request(request: Request) -> bool:
    host = (request.url.hostname or "").lower()
    client_host = (request.client.host if request.client else "") or ""
    return host in {"127.0.0.1", "localhost", "::1"} and client_host in {
        "",
        "127.0.0.1",
        "::1",
        "localhost",
        "testclient",
    }


def build_principal_from_account(
    account: dict[str, Any],
    *,
    workspace_store: Any,
    fallback_default_workspace: str,
) -> AuthenticatedPrincipal:
    personal = workspace_store.ensure_personal_workspace(
        account["user_id"],
        account["username"],
        account["display_name"],
    )
    personal_name = str(personal["name"])
    preferred = account.get("default_workspace")
    effective_default = personal_name
    if isinstance(preferred, str) and preferred:
        try:
            role = workspace_store.resolve_user_role(
                preferred,
                account["user_id"],
                is_admin=account["role"] == "admin",
            )
            ws = workspace_store.get_workspace(preferred)
            if role is not None and not ws.get("archived"):
                effective_default = str(ws["name"])
        except Exception:
            effective_default = personal_name
    elif fallback_default_workspace:
        try:
            role = workspace_store.resolve_user_role(
                fallback_default_workspace,
                account["user_id"],
                is_admin=account["role"] == "admin",
            )
            if role is not None and not account.get("default_workspace"):
                effective_default = personal_name
        except Exception:
            pass
    return AuthenticatedPrincipal(
        user_id=str(account["user_id"]),
        username=str(account["username"]),
        display_name=str(account["display_name"]),
        role=str(account["role"]),
        auth_provider=str(account.get("auth_provider") or "local"),
        personal_workspace=personal_name,
        default_workspace=effective_default,
        via_cookie=True,
    )


def register_user_auth_routes(
    app,
    *,
    auth_mode: str,
    auth_store: Any,
    workspace_store: Any,
    operator_token: str,
    bootstrap_secret: str | None = None,
    cookie_secure: bool = False,
    session_cookie_name: str = SESSION_COOKIE_NAME,
    resolve_principal: Callable[[Request], AuthenticatedPrincipal | None],
    auth_providers: list[str] | None = None,
    seamless_workspace_users: Mapping[str, str] | None = None,
) -> None:
    """Register account login, bootstrap, session, preferences, and user-admin HTTP routes."""

    limiter = _LoginLimiter()
    ttl = int(getattr(auth_store, "session_ttl_seconds", DEFAULT_SESSION_TTL_SECONDS))
    providers = list(auth_providers or ["local"])
    seamless_map = {
        str(k).strip(): str(v).strip().lower()
        for k, v in (seamless_workspace_users or {}).items()
        if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()
    }

    def _require_account_mode() -> None:
        if auth_mode != "account":
            raise _error(404, "account_auth_disabled", "当前部署未启用账号登录模式。")

    def _require_admin(request: Request) -> AuthenticatedPrincipal | None:
        if getattr(request.state, "product_actor", "") == "operator:authenticated":
            return None
        principal = resolve_principal(request)
        if principal is None:
            raise _error(401, "unauthorized", "请先登录后再执行此操作。")
        if principal.role != "admin":
            raise _error(403, "admin_required", "需要管理员权限。")
        return principal

    @app.get("/api/v1/auth/me")
    async def auth_me(request: Request):
        def load() -> dict[str, Any]:
            bootstrap_required = auth_mode == "account" and not auth_store.has_any_accounts()
            principal = resolve_principal(request) if auth_mode == "account" else None
            return {
                "schema": "capstone-auth-me/1",
                "mode": auth_mode,
                "authenticated": principal is not None,
                "bootstrap_required": bootstrap_required,
                "auth_providers": providers,
                "user": principal.to_user_document() if principal is not None else None,
            }

        return await run_in_threadpool(load)

    @app.post("/api/v1/auth/bootstrap")
    async def auth_bootstrap(request: Request):
        _require_account_mode()
        body = await _read_json_body(request)
        allowed = {"username", "display_name", "password", "bootstrap_secret"}
        if set(body) - allowed or not {"username", "display_name", "password"} <= set(body):
            raise _error(400, "auth_input_invalid", "请填写完整的管理员账号信息。")

        supplied_auth = request.headers.get("authorization", "")
        has_operator = hmac.compare_digest(supplied_auth, "Bearer " + operator_token)
        if bootstrap_secret:
            supplied_secret = body.get("bootstrap_secret")
            if not has_operator and (
                not isinstance(supplied_secret, str)
                or not hmac.compare_digest(supplied_secret, bootstrap_secret)
            ):
                raise _error(403, "bootstrap_secret_invalid", "初始化口令无效。")
        elif not has_operator and not _is_loopback_request(request):
            raise _error(403, "bootstrap_secret_required", "非本机初始化需提供初始化口令或管理员令牌。")

        def run_bootstrap() -> tuple[str, AuthenticatedPrincipal]:
            account = auth_store.create_bootstrap_admin(
                username=body["username"],
                display_name=body["display_name"],
                password=body["password"],
            )
            principal = build_principal_from_account(
                account,
                workspace_store=workspace_store,
                fallback_default_workspace=workspace_store.default_workspace_name(),
            )
            account = auth_store.update_account(
                account["user_id"],
                default_workspace=principal.personal_workspace,
            )
            principal = build_principal_from_account(
                account,
                workspace_store=workspace_store,
                fallback_default_workspace=workspace_store.default_workspace_name(),
            )
            token, _ = auth_store.create_session(
                account["user_id"],
                user_agent=request.headers.get("user-agent", ""),
            )
            return token, principal

        try:
            token, principal = await run_in_threadpool(run_bootstrap)
        except BootstrapAlreadyCompleted as error:
            raise _error(409, error.code, str(error)) from None
        except AuthStoreError as error:
            raise _error(400, error.code, str(error)) from None

        response = JSONResponse(
            {
                "schema": "capstone-auth-me/1",
                "mode": auth_mode,
                "authenticated": True,
                "bootstrap_required": False,
                "auth_providers": providers,
                "user": principal.to_user_document(),
            },
            status_code=201,
        )
        _set_session_cookie(
            response,
            request,
            token,
            max_age=ttl,
            configured_secure=cookie_secure,
            cookie_name=session_cookie_name,
        )
        return response

    @app.post("/api/v1/auth/login")
    async def auth_login(request: Request):
        _require_account_mode()
        body = await _read_json_body(request)
        if set(body) - {"username", "password"} or not {"username", "password"} <= set(body):
            raise _error(400, "auth_input_invalid", "请输入用户名和密码。")
        username = body.get("username")
        password = body.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            raise _error(400, "auth_input_invalid", "请输入用户名和密码。")

        client_ip = (request.client.host if request.client else "") or "unknown"
        limit_key = f"{client_ip}:{username.strip().lower()}"
        if limiter.is_limited(limit_key):
            raise _error(429, "auth_rate_limited", "登录失败次数过多，请稍后再试。")

        def login_sync() -> tuple[str, AuthenticatedPrincipal] | None:
            account = auth_store.authenticate_local(username, password)
            if account is None:
                return None
            principal = build_principal_from_account(
                account,
                workspace_store=workspace_store,
                fallback_default_workspace=workspace_store.default_workspace_name(),
            )
            token, _ = auth_store.create_session(
                account["user_id"],
                user_agent=request.headers.get("user-agent", ""),
            )
            return token, principal

        result = await run_in_threadpool(login_sync)
        if result is None:
            limiter.record_failure(limit_key)
            raise _error(401, "invalid_credentials", "用户名或密码不正确，或账号已停用。")

        limiter.clear(limit_key)
        token, principal = result
        response = JSONResponse(
            {
                "schema": "capstone-auth-me/1",
                "mode": auth_mode,
                "authenticated": True,
                "bootstrap_required": False,
                "auth_providers": providers,
                "user": principal.to_user_document(),
            },
            status_code=200,
        )
        _set_session_cookie(
            response,
            request,
            token,
            max_age=ttl,
            configured_secure=cookie_secure,
            cookie_name=session_cookie_name,
        )
        return response

    @app.post("/api/v1/auth/seamless")
    async def auth_seamless(request: Request):
        _require_account_mode()
        if request.headers.get("x-capstone-csrf") != "1":
            raise _error(403, "csrf_check_failed", "缺少安全请求头。")
        body = await _read_json_body(request)
        if set(body) != {"workspace"} or not isinstance(body.get("workspace"), str):
            raise _error(400, "auth_input_invalid", "工作空间名称无效。")
        workspace_name = body["workspace"].strip()
        target_username = seamless_map.get(workspace_name)
        if not target_username:
            raise _error(404, "seamless_unavailable", "该工作空间未配置无感接入。")

        def issue_seamless() -> tuple[str, AuthenticatedPrincipal] | None:
            account = auth_store.get_account_by_username(target_username)
            if account is None or bool(account.get("disabled")):
                return None
            role = workspace_store.resolve_user_role(
                workspace_name,
                account["user_id"],
                is_admin=(account["role"] == "admin"),
            )
            if role is None:
                return None
            principal = build_principal_from_account(
                account,
                workspace_store=workspace_store,
                fallback_default_workspace=workspace_store.default_workspace_name(),
            )
            token, _ = auth_store.create_session(
                account["user_id"],
                user_agent=request.headers.get("user-agent", ""),
            )
            return token, principal

        result = await run_in_threadpool(issue_seamless)
        if result is None:
            raise _error(404, "seamless_unavailable", "该工作空间未配置无感接入。")
        token, principal = result
        response = JSONResponse(
            {
                "schema": "capstone-auth-me/1",
                "mode": auth_mode,
                "authenticated": True,
                "bootstrap_required": False,
                "auth_providers": providers,
                "user": principal.to_user_document(),
            },
            status_code=200,
        )
        _set_session_cookie(
            response,
            request,
            token,
            max_age=ttl,
            configured_secure=cookie_secure,
            cookie_name=session_cookie_name,
        )
        return response

    @app.post("/api/v1/auth/logout")
    async def auth_logout(request: Request):
        raw_token = request.cookies.get(session_cookie_name, "")
        if raw_token:
            await run_in_threadpool(auth_store.revoke_session, raw_token)
        response = JSONResponse({"schema": "capstone-auth-logout/1", "ok": True})
        _clear_session_cookie(
            response,
            request,
            configured_secure=cookie_secure,
            cookie_name=session_cookie_name,
        )
        return response

    @app.post("/api/v1/auth/password")
    async def auth_change_password(request: Request):
        _require_account_mode()
        principal = resolve_principal(request)
        if principal is None:
            raise _error(401, "unauthorized", "请先登录后再修改密码。")
        body = await _read_json_body(request)
        if set(body) - {"current_password", "new_password"} or not {"current_password", "new_password"} <= set(body):
            raise _error(400, "auth_input_invalid", "请提供当前密码与新密码。")
        if not isinstance(body.get("current_password"), str) or not isinstance(body.get("new_password"), str):
            raise _error(400, "auth_input_invalid", "密码格式无效。")
        current_cookie = request.cookies.get(session_cookie_name, "")

        def update_pw() -> None:
            auth_store.change_own_password(
                principal.user_id,
                current_password=body["current_password"],
                new_password=body["new_password"],
                keep_token=current_cookie or None,
            )

        try:
            await run_in_threadpool(update_pw)
        except AuthStoreError as error:
            status = 403 if error.code == "invalid_current_password" else 400
            raise _error(status, error.code, str(error)) from None
        return {"schema": "capstone-auth-password/1", "ok": True}

    @app.patch("/api/v1/auth/preferences")
    async def auth_update_preferences(request: Request):
        _require_account_mode()
        principal = resolve_principal(request)
        if principal is None:
            raise _error(401, "unauthorized", "请先登录。")
        body = await _read_json_body(request)
        allowed = {"display_name", "default_workspace"}
        if not body or set(body) - allowed:
            raise _error(400, "auth_input_invalid", "请提供有效的偏好更新字段。")
        if "display_name" in body and not isinstance(body["display_name"], str):
            raise _error(400, "auth_input_invalid", "显示名称格式无效。")
        if "default_workspace" in body and body["default_workspace"] is not None and not isinstance(body["default_workspace"], str):
            raise _error(400, "auth_input_invalid", "默认工作空间格式无效。")

        def save_prefs() -> AuthenticatedPrincipal:
            clear_default = "default_workspace" in body and body["default_workspace"] is None
            target_ws = body.get("default_workspace")
            if isinstance(target_ws, str):
                role = workspace_store.resolve_user_role(
                    target_ws,
                    principal.user_id,
                    is_admin=principal.role == "admin",
                )
                if role is None:
                    raise _error(403, "workspace_forbidden", "无权将该工作空间设为默认空间。")
                ws = workspace_store.get_workspace(target_ws)
                if ws.get("archived"):
                    raise _error(409, "workspace_archived_cannot_be_default", "已归档工作空间不可设为默认。")
                target_ws = ws["name"]
            account = auth_store.update_account(
                principal.user_id,
                display_name=body.get("display_name"),
                default_workspace=target_ws,
                clear_default_workspace=clear_default,
            )
            return build_principal_from_account(
                account,
                workspace_store=workspace_store,
                fallback_default_workspace=workspace_store.default_workspace_name(),
            )

        try:
            updated = await run_in_threadpool(save_prefs)
        except AuthStoreError as error:
            raise _error(400, error.code, str(error)) from None
        return {
            "schema": "capstone-auth-me/1",
            "mode": auth_mode,
            "authenticated": True,
            "bootstrap_required": False,
            "auth_providers": providers,
            "user": updated.to_user_document(),
        }

    @app.get("/api/v1/admin/users")
    async def admin_list_users(request: Request):
        _require_account_mode()
        _require_admin(request)
        users = await run_in_threadpool(auth_store.list_accounts)
        return {"schema": "capstone-admin-users/1", "users": users}

    @app.post("/api/v1/admin/users")
    async def admin_create_user(request: Request):
        _require_account_mode()
        _require_admin(request)
        body = await _read_json_body(request)
        allowed = {"username", "display_name", "password", "role"}
        if set(body) - allowed or not {"username", "display_name", "password"} <= set(body):
            raise _error(400, "auth_input_invalid", "请提供用户名、显示名称和密码。")

        def create_user() -> dict[str, Any]:
            account = auth_store.create_account(
                username=body["username"],
                display_name=body["display_name"],
                password=body["password"],
                role=body.get("role", "member"),
            )
            personal = workspace_store.ensure_personal_workspace(
                account["user_id"],
                account["username"],
                account["display_name"],
            )
            return auth_store.update_account(
                account["user_id"],
                default_workspace=personal["name"],
            )

        try:
            created = await run_in_threadpool(create_user)
        except AccountAlreadyExists as error:
            raise _error(409, error.code, str(error)) from None
        except AuthStoreError as error:
            raise _error(400, error.code, str(error)) from None
        return JSONResponse({"schema": "capstone-admin-user/1", "user": created}, status_code=201)

    @app.patch("/api/v1/admin/users/{user_id}")
    async def admin_update_user(user_id: str, request: Request):
        _require_account_mode()
        _require_admin(request)
        body = await _read_json_body(request)
        allowed = {"display_name", "role", "disabled", "password"}
        if not body or set(body) - allowed:
            raise _error(400, "auth_input_invalid", "请提供有效的用户更新字段。")
        if "display_name" in body and not isinstance(body["display_name"], str):
            raise _error(400, "auth_input_invalid", "显示名称无效。")
        if "role" in body and not isinstance(body["role"], str):
            raise _error(400, "auth_input_invalid", "角色无效。")
        if "disabled" in body and type(body["disabled"]) is not bool:
            raise _error(400, "auth_input_invalid", "停用标志无效。")
        if "password" in body and not isinstance(body["password"], str):
            raise _error(400, "auth_input_invalid", "密码格式无效。")

        def patch_user() -> dict[str, Any]:
            return auth_store.update_account(
                user_id,
                display_name=body.get("display_name"),
                role=body.get("role"),
                disabled=body.get("disabled"),
                password=body.get("password"),
            )

        try:
            updated = await run_in_threadpool(patch_user)
        except AccountNotFound:
            raise _error(404, "account_not_found", "用户不存在。") from None
        except AuthStoreError as error:
            status = 409 if error.code == "last_admin_required" else 400
            raise _error(status, error.code, str(error)) from None
        return {"schema": "capstone-admin-user/1", "user": updated}
