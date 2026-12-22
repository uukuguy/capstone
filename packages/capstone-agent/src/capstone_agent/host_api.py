"""Authenticated, stateless HTTP and SSE adapter over the durable ledger."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from collections.abc import Callable, Iterator, Mapping

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from capstone_agent.thread_startup_timing import record_thread_startup

from capstone_agent.artifacts import ArtifactService
from capstone_agent.catalog import build_catalog
from capstone_agent.debug_commands import debug_commands_enabled
from capstone_agent.case_diagrams import CaseDiagramCache, load_case_diagram
from capstone_agent.case_service import CaseExecutionService
from capstone_agent.ledger import Conflict, Ledger, SessionRecord
from capstone_agent.server import _CreateSession, _TurnInput
from capstone_agent.session import WorkerRegistry, WorkerSession, WorkerSpec
from capstone_agent.thread_application import ThreadApplicationAssembly
from capstone_agent.thread_streams import ThreadStreamBudget
from capstone_agent.thread_protocol import ThreadProtocolError
from capstone_agent.pi_delegation import PiHTTPFailure
from capstone_agent.workspace_scope import DEFAULT_WORKSPACE, WORKSPACE_HEADER, workspace_header, workspace_name
from capstone_agent.thread_service import (
    ThreadCreator,
    ThreadExecutionError,
    ThreadNotFound,
    ThreadProtocolUpgradeRequired,
    ThreadResyncRequired,
    ThreadService,
)


def _status(record: SessionRecord) -> dict[str, object]:
    return {
        "session_id": record.session_id, "run_id": record.run_id,
        "application_id": record.application_id, "state": record.state,
        "error_code": record.error_code,
        "accepted_turns": record.accepted_turns,
        "completed_turns": record.completed_turns,
    }


def create_host_app(
    ledger: Ledger, registry: WorkerRegistry, *, operator_token: str,
    allowed_hosts: set[str], allowed_origins: set[str],
    public_demo: bool = False,
    thread_open_access: bool = False,
    public_provider: str | None = None,
    public_model: str | None = None,
    repo_root: Path | None = None,
    artifacts: ArtifactService | None = None,
    preview_loader: Callable[[WorkerSpec, str], dict[str, object]] | None = None,
    wake_worker: Callable[[], object] | None = None,
    prepare_workers: Callable[[], Iterator[Mapping[str, str]]] | None = None,
    prepare_model: Callable[[str, str], bool] | None = None,
    thread_service: ThreadService | None = None,
    thread_creator: ThreadCreator | None = None,
    thread_application: ThreadApplicationAssembly | None = None,
    application_catalog: Mapping[str, object] | None = None,
    case_service: CaseExecutionService | None = None,
    validation_status: Callable[[], Mapping[str, object]] | None = None,
    native_artifact_executor=None,
    product_index_service=None,
    capacity_profile=None,
    execution_lane: str = "default",
    companion_lanes: tuple[dict[str, str], ...] = (),
    gateway_map_store=None,
    gateway_registry_store=None,
    workspace_store=None,
    auth_mode: str | None = None,
    user_auth_store=None,
    auth_bootstrap_secret: str | None = None,
    auth_cookie_secure: bool = False,
    auth_session_ttl_seconds: int = 7 * 24 * 3600,
    auth_session_cookie_name: str = "capstone_session",
    sso_trusted_proxy: bool = False,
    sso_user_header: str = "X-Forwarded-User",
    sso_display_name_header: str = "X-Forwarded-Display-Name",
    sso_proxy_secret: str | None = None,
    auth_seamless_workspace_users: Mapping[str, str] | None = None,
) -> FastAPI:
    from .application_capacity import initialize_capacity, current_capacity, limits, CapacityExceeded
    if capacity_profile is not None:
        initialize_capacity(capacity_profile)
    if len(operator_token) < 8 or not allowed_hosts or not allowed_origins:
        raise ValueError("host access configuration is invalid")
    effective_auth_mode = (
        auth_mode.strip().lower()
        if isinstance(auth_mode, str) and auth_mode.strip()
        else ("open" if thread_open_access else "operator")
    )
    if effective_auth_mode not in {"open", "operator", "account"}:
        raise ValueError("auth_mode must be open, operator, or account")
    seamless_map = {
        str(k).strip(): str(v).strip().lower()
        for k, v in (auth_seamless_workspace_users or {}).items()
        if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()
    }
    if thread_application is not None:
        if thread_creator is not None:
            raise ValueError("thread_application cannot be combined with thread_creator")
        if thread_service is None:
            raise ValueError("thread_service is required for thread_application")
        thread_creator = thread_application.thread_creator(thread_service)
    if application_catalog is not None and thread_service is not None:
        setter = getattr(thread_service, "set_application_catalog", None) or getattr(
            thread_service, "set_catalog_context", None
        )
        if callable(setter):
            setter(application_catalog)
    if case_service is not None and (
        thread_service is None or case_service.thread_service is not thread_service
    ):
        raise ValueError("case_service must use the configured thread_service")
    demo_token = (hmac.new(operator_token.encode(), b"capstone-public-demo-v1",
                           hashlib.sha256).hexdigest() if public_demo else None)
    catalog = build_catalog(registry, repo_root or Path(__file__).resolve().parents[4])
    public_cases = frozenset(
        (application["application_id"], case["case_id"])
        for application in catalog["applications"]
        for case in application["cases"]
    )
    diagram_cases = {
        (application["application_id"], case["case_id"]): registry.resolve(application["application_id"])
        for application in catalog["applications"] for case in application["cases"]
        if preview_loader is not None or registry.resolve(application["application_id"]).preview_command
    }
    diagrams = CaseDiagramCache(diagram_cases, preview_loader or load_case_diagram)
    last_wake = float('-inf')
    wake_lock = threading.Lock()

    def request_model_preparation(thread_id: str, family: str | None = None) -> None:
        if prepare_model is None:
            return
        started = time.perf_counter()
        try:
            if family is None:
                if thread_service is None:
                    return
                context = thread_service.snapshot(thread_id).active_model_context
                if context is None:
                    return
                family = context.implementation_family
            if not prepare_model(thread_id, family):
                logging.getLogger(__name__).warning('Model preparation incomplete for thread %s', thread_id)
        except Exception:
            logging.getLogger(__name__).warning('Model preparation unavailable for thread %s', thread_id)
        finally:
            record_thread_startup(thread_id, 'model_prepare_request', started)

    def request_worker(session_id: str, *, force: bool = False) -> None:
        nonlocal last_wake
        if wake_worker is None:
            return
        with wake_lock:
            if not force and time.monotonic() - last_wake < 2:
                return
        try:
            result = wake_worker()
        except (OSError, TimeoutError):
            return
        if result is not False:
            with wake_lock:
                last_wake = time.monotonic()

    warm_gateways = None

    async def refresh_gateways():
        while True:
            try:
                await asyncio.to_thread(warm_gateways)
            except Exception as error:
                logging.getLogger(__name__).warning("Gateway initialization unavailable (%s)", type(error).__name__)
            await asyncio.sleep(60)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        diagrams.prewarm()
        refresh = asyncio.create_task(refresh_gateways()) if warm_gateways else None
        try:
            yield
        finally:
            if refresh:
                refresh.cancel()
                await asyncio.gather(refresh, return_exceptions=True)
            diagrams.close()

    app = FastAPI(title="capstone-agent", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)

    resolved_workspace_store = workspace_store
    if resolved_workspace_store is None and (thread_service is not None or effective_auth_mode == "account"):
        thread_dsn_early = getattr(thread_service, 'dsn', None)
        if isinstance(thread_dsn_early, str) and thread_dsn_early:
            from .workspace_registry import PostgresWorkspaceStore
            resolved_workspace_store = PostgresWorkspaceStore(thread_dsn_early)
            resolved_workspace_store.initialize()
        else:
            from .workspace_registry import InMemoryWorkspaceStore
            resolved_workspace_store = InMemoryWorkspaceStore()

    resolved_user_auth_store = user_auth_store
    if resolved_user_auth_store is None and effective_auth_mode == "account":
        thread_dsn_early = getattr(thread_service, 'dsn', None)
        if isinstance(thread_dsn_early, str) and thread_dsn_early:
            from .user_auth_store import PostgresUserAuthStore
            resolved_user_auth_store = PostgresUserAuthStore(
                thread_dsn_early,
                session_ttl_seconds=auth_session_ttl_seconds,
            )
            resolved_user_auth_store.initialize()
        else:
            from .user_auth_store import InMemoryUserAuthStore
            resolved_user_auth_store = InMemoryUserAuthStore(
                session_ttl_seconds=auth_session_ttl_seconds,
            )

    identity_providers = []
    if resolved_user_auth_store is not None:
        from .auth_providers import LocalPasswordProvider, ProxyHeaderIdentityProvider
        identity_providers.append(LocalPasswordProvider(resolved_user_auth_store, cookie_name=auth_session_cookie_name))
        if sso_trusted_proxy and sso_proxy_secret:
            identity_providers.append(
                ProxyHeaderIdentityProvider(
                    resolved_user_auth_store,
                    user_header=sso_user_header,
                    display_name_header=sso_display_name_header,
                    proxy_secret=sso_proxy_secret,
                )
            )
    advertised_auth_providers = [provider.provider_id for provider in identity_providers]

    def resolve_request_principal(request: Request):
        if effective_auth_mode != "account" or resolved_user_auth_store is None or resolved_workspace_store is None:
            return None
        from .user_auth_http import build_principal_from_account
        for provider in identity_providers:
            account, via_cookie = provider.authenticate_request(request)
            if account is not None:
                principal = build_principal_from_account(
                    account,
                    workspace_store=resolved_workspace_store,
                    fallback_default_workspace=resolved_workspace_store.default_workspace_name(),
                )
                return principal if via_cookie else type(principal)(
                    user_id=principal.user_id,
                    username=principal.username,
                    display_name=principal.display_name,
                    role=principal.role,
                    auth_provider=principal.auth_provider,
                    personal_workspace=principal.personal_workspace,
                    default_workspace=principal.default_workspace,
                    via_cookie=False,
                )
        return None
    @app.exception_handler(CapacityExceeded)
    async def capacity_error(_request, error):
        return JSONResponse(status_code=413, content={'detail': error.to_document()})
    app.add_middleware(ThreadStreamBudget,
                       max_streams=int(os.environ.get('CAPSTONE_THREAD_MAX_STREAMS') or str(limits.thread_stream_count)),
                       per_thread=int(os.environ.get('CAPSTONE_THREAD_STREAMS_PER_THREAD') or str(limits.thread_streams_per_thread)))

    @app.middleware("http")
    async def access(request: Request, call_next):
        request.state.public_demo = False
        request.state.principal = None
        thread_resource = (request.url.path == '/api/v1/threads'
                           or request.url.path.startswith('/api/v1/threads/'))
        control_resource = request.url.path.startswith(('/api/v1/control/', '/api/v1/agent/delegations'))
        workspace_registry_resource = (request.url.path == '/api/v1/workspaces'
                                       or request.url.path.startswith('/api/v1/workspaces/'))
        grid_source_resource = (request.url.path == '/api/v1/grid-sources'
                                or request.url.path.startswith('/api/v1/grid-sources/'))
        versioned_resource = (thread_resource or control_resource
                              or workspace_registry_resource or grid_source_resource
                              or request.url.path == '/api/v1/thread-catalog'
                              or request.url.path == '/api/v1/workspace/connections'
                              or request.url.path.startswith('/api/v1/workspace/session-pins')
                              or request.url.path.startswith('/api/v1/workspace/gateways')
                              or request.url.path.startswith('/api/v1/managed-resources'))
        thread_version = request.headers.get('Capstone-Thread-Version', '1')
        if request.url.path != "/health/ready" and request.url.hostname not in allowed_hosts:
            return JSONResponse({"error": "invalid_host"}, status_code=400)
        origin = request.headers.get("origin")
        if origin is not None and origin not in allowed_origins:
            return JSONResponse({"error": "invalid_origin"}, status_code=403)
        if request.method == "OPTIONS" and origin is not None:
            response = Response(status_code=204)
        elif request.url.path in {
            "/api/v1/deployment-version",
            "/health/ready",
            "/api/v1/runtime-capacity",
            "/api/v1/thread-access",
            "/api/v1/workbench-preparation",
            "/api/v1/auth/me",
            "/api/v1/auth/login",
            "/api/v1/auth/logout",
            "/api/v1/auth/bootstrap",
            "/api/v1/auth/seamless",
            "/api/internal/artifacts/tool",
        } or (
            public_demo and request.url.path == "/api/v1/demo-credential"
        ):
            response = await call_next(request)
        else:
            expected = "Bearer " + operator_token
            supplied = request.headers.get("authorization", "")
            authorized = hmac.compare_digest(supplied, expected)
            demo_authorized = demo_token is not None and hmac.compare_digest(
                supplied, "Bearer " + demo_token,
            )
            path = request.url.path
            case_session = path == '/api/v1/sessions' or path.startswith('/api/v1/sessions/')
            demo_resource = case_session or path == '/api/v1/catalog' or path.startswith('/api/v1/cases/')
            principal = None
            if effective_auth_mode == "account" and not authorized and not demo_authorized and not case_session:
                principal = await run_in_threadpool(resolve_request_principal, request)
            open_workspace = (
                effective_auth_mode == "open" and not supplied and not case_session
                and path != '/api/v1/validation/m11'
                and not path.startswith('/api/v1/internal/')
            )
            if demo_authorized and not demo_resource:
                response = JSONResponse({"detail": "not found"}, status_code=404)
            elif not authorized and not demo_authorized and not open_workspace and principal is None:
                response = JSONResponse({"error": "unauthorized"}, status_code=401)
            elif (
                principal is not None
                and principal.via_cookie
                and request.method in {"POST", "PUT", "PATCH", "DELETE"}
                and not (
                    request.headers.get("x-capstone-csrf") == "1"
                    or "capstone-thread-version" in request.headers
                    or "application/json" in (request.headers.get("content-type") or "").lower()
                )
            ):
                response = JSONResponse({"error": "csrf_check_failed"}, status_code=403)
            else:
                request.state.public_demo = demo_authorized
                request.state.principal = principal
                request.state.product_actor = (
                    'operator:authenticated'
                    if authorized
                    else (f'user:{principal.user_id}' if principal is not None else 'workspace:open')
                )
                scope_error = None
                try:
                    request.state.workspace_name = workspace_header(request.headers.get(WORKSPACE_HEADER))
                except ValueError:
                    scope_error = JSONResponse({'error': 'invalid_workspace'}, status_code=422)
                if scope_error is None and principal is not None and resolved_workspace_store is not None:
                    workspace_scoped = (
                        thread_resource
                        or control_resource
                        or grid_source_resource
                        or path == '/api/v1/thread-catalog'
                        or path == '/api/v1/workspace/connections'
                        or path.startswith('/api/v1/workspace/session-pins')
                        or path.startswith('/api/v1/workspace/gateways')
                        or path.startswith('/api/v1/managed-resources')
                    )
                    if workspace_scoped:
                        ws_role = await run_in_threadpool(
                            resolved_workspace_store.resolve_user_role,
                            request.state.workspace_name,
                            principal.user_id,
                            is_admin=principal.role == 'admin',
                        )
                        if ws_role is None:
                            scope_error = JSONResponse(
                                {'error': 'workspace_forbidden', 'message': '您无权访问此工作空间。'},
                                status_code=403,
                            )
                        elif (
                            ws_role == 'viewer'
                            and request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}
                            and not (request.method == 'POST' and '/artifacts/' in path and path.endswith('/session-token'))
                        ):
                            scope_error = JSONResponse(
                                {'error': 'workspace_read_only', 'message': '当前工作空间为只读权限，无法执行修改操作。'},
                                status_code=403,
                            )
                        elif (ws_role == 'editor' and principal.role == 'admin'
                              and request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}):
                            space = await run_in_threadpool(
                                resolved_workspace_store.get_workspace, request.state.workspace_name,
                            )
                            if space['is_personal'] and space['owner_user_id'] != principal.user_id:
                                # A visit supports work on the user's threads, not administration or removal.
                                if not thread_resource or request.method == 'DELETE' or path.rstrip('/').endswith('/archive'):
                                    scope_error = JSONResponse(
                                        {'error': 'workspace_task_access_only', 'message': '管理员访问仅支持查看和执行任务。'},
                                        status_code=403,
                                    )
                                else:
                                    logging.getLogger(__name__).info(
                                        'Admin task access actor=%s owner=%s method=%s',
                                        request.state.product_actor, space['owner_user_id'], request.method,
                                    )
                if scope_error is None:
                    try:
                        # Check every Thread child route after RBAC authorization so
                        # unauthorized callers cannot probe thread existence.
                        parts = request.url.path.split('/')
                        if thread_resource and not demo_authorized and len(parts) >= 5 and parts[4] and thread_service is not None:
                            await run_in_threadpool(thread_service.require_workspace, parts[4], request.state.workspace_name)
                    except ThreadNotFound:
                        scope_error = JSONResponse({'detail': 'thread not found'}, status_code=404)
                if scope_error is not None:
                    response = scope_error
                elif versioned_resource and not demo_authorized and thread_version not in {'1', '2'}:
                    response = JSONResponse({'error': 'unsupported_thread_version',
                                             'supported_versions': [1, 2]}, status_code=406)
                else:
                    upgrade = False
                    if thread_resource and not demo_authorized and thread_version == '1' and thread_service is not None:
                        parts = request.url.path.split('/')
                        if (
                            len(parts) >= 5
                            and parts[4]
                            and not (request.method == 'POST' and parts[-1] == 'commands')
                            and not (request.method == 'GET' and '/artifacts/' in request.url.path and parts[-1] == 'export')
                        ):
                            try:
                                upgrade = (await asyncio.to_thread(thread_service.snapshot, parts[4])).minimum_protocol_version > 1
                            except ThreadNotFound:
                                pass
                    response = (JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
                                if upgrade else await call_next(request))
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if thread_resource or control_resource or request.url.path.startswith('/api/v1/workspace/session-pins'):
            response.headers.append('Vary', WORKSPACE_HEADER)
            selected_workspace = getattr(request.state, 'workspace_name', None)
            if selected_workspace is not None:
                response.headers[WORKSPACE_HEADER] = quote(selected_workspace, safe='')
        if versioned_resource:
            response.headers.append('Vary', 'Capstone-Thread-Version')
            if thread_version in {'1', '2'}:
                response.headers['Capstone-Thread-Version'] = thread_version
        if origin is not None:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers.append("Vary", "Origin")
            if effective_auth_mode == "account" or request.url.path == "/api/v1/thread-access":
                response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = (
                "Authorization, Content-Type, Idempotency-Key, Capstone-Thread-Version, Capstone-Workspace, X-Capstone-CSRF"
            )
            if versioned_resource:
                response.headers['Access-Control-Expose-Headers'] = 'Capstone-Thread-Version, Capstone-Workspace'
        return response

    def get_session(session_id: str, request: Request) -> SessionRecord:
        record = ledger.get_session(session_id)
        if record is None:
            raise HTTPException(404, "session not found")
        if request.state.public_demo and (
            not record.public_demo
            or record.mode != "scripted-demo"
            or (record.application_id, record.case_id) not in public_cases
            or record.provider is not None
            or record.model is not None
        ):
            raise HTTPException(404, "session not found")
        return record

    @app.get("/health/ready")
    def health_ready():
        try:
            if ledger.ping():
                return {"status": "ready", "execution_lane": execution_lane}
        except Exception:
            pass
        raise HTTPException(503, "database unavailable")

    @app.get("/api/v1/deployment-version")
    def deployment_version():
        def commit(value: str) -> str | None:
            return value if re.fullmatch(r"[0-9a-f]{40}", value) else None

        try:
            backend = Path("deploy/image-source.txt").read_text().strip()
        except OSError:
            backend = ""
        return JSONResponse({
            "revision": commit(os.getenv("CAPSTONE_DEPLOYMENT_REVISION", "")),
            "backend": commit(backend),
            "executor": commit(os.getenv("CAPSTONE_EXECUTOR_REVISION", "")),
        }, headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/runtime-capacity")
    def get_runtime_capacity():
        return current_capacity().to_document()

    @app.get("/api/v1/thread-access")
    def get_thread_access(request: Request):
        health_ready()
        principal = resolve_request_principal(request)
        bootstrap_required = (
            effective_auth_mode == "account"
            and resolved_user_auth_store is not None
            and not resolved_user_auth_store.has_any_accounts()
        )
        default_ws = (
            principal.default_workspace
            if principal is not None
            else (
                resolved_workspace_store.default_workspace_name()
                if resolved_workspace_store is not None
                else DEFAULT_WORKSPACE
            )
        )
        return {
            "schema": "capstone-thread-access/1",
            "mode": effective_auth_mode,
            "authenticated": principal is not None,
            "bootstrap_required": bootstrap_required,
            "auth_providers": advertised_auth_providers,
            "seamless_login_available": bool(effective_auth_mode == "account" and seamless_map),
            "user": principal.to_user_document() if principal is not None else None,
            "execution_lane": execution_lane,
            "companion_lanes": [dict(entry) for entry in companion_lanes],
            "default_workspace": default_ws,
            "artifacts_enabled": os.environ.get("CAPSTONE_ARTIFACTS_ENABLED", "0") == "1",
            "capacity": current_capacity().to_document(),
        }

    if resolved_user_auth_store is not None and resolved_workspace_store is not None:
        from .user_auth_http import register_user_auth_routes
        register_user_auth_routes(
            app,
            auth_mode=effective_auth_mode,
            auth_store=resolved_user_auth_store,
            workspace_store=resolved_workspace_store,
            operator_token=operator_token,
            bootstrap_secret=auth_bootstrap_secret,
            cookie_secure=auth_cookie_secure,
            session_cookie_name=auth_session_cookie_name,
            resolve_principal=resolve_request_principal,
            auth_providers=advertised_auth_providers,
            seamless_workspace_users=seamless_map,
        )

    @app.post("/api/v1/workbench-preparation")
    def prepare_workbench():
        def updates():
            def frame(component, status, *, complete=False):
                return json.dumps({'schema': 'capstone-workbench-preparation/1',
                    'component': component, 'status': status, 'complete': complete}) + '\n'
            yield frame('api', 'ready')
            yield frame('database', 'preparing')
            try:
                health_ready()
            except HTTPException:
                yield frame('database', 'failed')
                return
            yield frame('database', 'ready')
            if prepare_workers is not None:
                try:
                    for update in prepare_workers():
                        yield frame(update['component'], update['status'])
                        if update['status'] == 'failed':
                            return
                except (OSError, TimeoutError):
                    yield frame('workbench', 'failed')
                    return
            elif wake_worker is not None:
                yield frame('worker', 'preparing')
                try:
                    ready = wake_worker() is not False
                except (OSError, TimeoutError):
                    ready = False
                yield frame('worker', 'ready' if ready else 'failed')
                if not ready:
                    return
            yield frame('workbench', 'ready', complete=True)
        return StreamingResponse(updates(), media_type='application/x-ndjson',
                                 headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    @app.get("/api/v1/validation/m11")
    def get_validation_status(request: Request):
        if request.state.public_demo or validation_status is None:
            raise HTTPException(404, "validation status not found")
        try:
            return validation_status()
        except (OSError, ValueError):
            raise HTTPException(503, "validation workers are not ready") from None

    @app.get("/api/v1/catalog")
    def get_catalog():
        return catalog

    if thread_service is not None:
        from .thinking_preview import PreviewBus, PREVIEW_METADATA
        from datetime import datetime, timezone
        preview_bus = PreviewBus()
        preview_enabled = os.environ.get('CAPSTONE_THINKING_PREVIEW') == '1'
        preview_wake = asyncio.Condition()
        preview_version = 0

        @app.post('/internal/thinking-preview')
        async def publish_thinking_preview(request: Request):
            nonlocal preview_version
            # Open browser access never grants this backend publishing capability.
            if not hmac.compare_digest(request.headers.get('authorization', ''), 'Bearer ' + operator_token):
                raise HTTPException(401, 'unauthorized')
            if not preview_enabled:
                raise HTTPException(404, 'preview disabled')
            raw = bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw) > 32768:
                    raise HTTPException(413, 'preview too large')
            try:
                body = json.loads(raw)
                fields = ('thread_id', 'attempt_id', 'lease_token', 'workspace_name', 'batch_id', 'text')
                if not isinstance(body, dict) or any(not isinstance(body.get(k), str) or not body[k] for k in fields):
                    raise ValueError('invalid preview')
                if len(body['text'].encode('utf-8')) > 16384 or len(body['batch_id']) != 32:
                    raise ValueError('invalid preview')
                int(body['batch_id'], 16)
                metadata = body.get('payload', {})
                if (not isinstance(metadata, dict) or not set(metadata).issubset(PREVIEW_METADATA)
                    or any(not (isinstance(value, str) and len(value) <= 256
                                or type(value) is int and 0 <= value <= 1_000_000)
                           for value in metadata.values())):
                    raise ValueError('invalid preview metadata')
                await asyncio.to_thread(thread_service.validate_preview_claim,
                    body['thread_id'], body['attempt_id'], body['lease_token'], body['workspace_name'])
            except (ValueError, TypeError, ThreadExecutionError, ThreadNotFound):
                raise HTTPException(409, 'preview claim invalid') from None
            preview_bus.publish({**{key: body[key] for key in ('thread_id', 'attempt_id', 'batch_id', 'text')},
                                 'created_at': datetime.now(timezone.utc).isoformat(),
                                 'payload': metadata})
            async with preview_wake:
                preview_version += 1
                preview_wake.notify_all()
            return Response(status_code=204)

        def require_private_thread(request: Request) -> None:
            if request.state.public_demo:
                raise HTTPException(404, "thread not found")

        from .debug_investigations import InvestigationRegister
        investigations = InvestigationRegister(thread_service)

        def require_debug(request):
            require_private_thread(request)
            if not debug_commands_enabled(os.environ):
                raise HTTPException(403, '当前部署已关闭调试命令。')

        def session_handoff_allowed(request):
            return (request.state.product_actor == 'operator:authenticated'
                    and os.environ.get('CAPSTONE_DEBUG_SESSION_EXPORT', '0') == '1')

        @app.get('/api/v1/threads/{thread_id}/debug/session-handoff')
        def download_session_handoff(thread_id: str, request: Request):
            from functools import partial
            from tempfile import TemporaryFile
            from starlette.background import BackgroundTask
            from .debug_session_handoff import write_session_handoff
            from .debug_sources import packaged_capstone_revision
            from .thread_resources import ResourceUploads

            require_debug(request)
            if not session_handoff_allowed(request):
                raise HTTPException(403, '当前权限不允许外带会话调试包。')
            workspace = request.state.workspace_name
            thread_service.require_workspace(thread_id, workspace)
            through = thread_service.snapshot(thread_id).last_event_seq
            uploads = ResourceUploads(thread_service, material_objects) if material_objects is not None else None
            package = TemporaryFile(mode='w+b')
            try:
                supplements = (session_supplements(workspace, thread_id, through)
                               if os.environ.get('CAPSTONE_DEBUG_TIMELINE_EXPORT', '0') == '1' else None)
                reader = getattr(native_artifact_executor, 'debug_observation', None)
                def original_calls(attempts):
                    if not callable(reader):
                        return {'status': 'read_unavailable'}
                    return reader({}, workspace, thread_id, 'session_offline_evidence', {'attempt_ids': attempts})
                write_session_handoff(package, thread_service, thread_id, through,
                                      uploads=uploads, capstone_revision=packaged_capstone_revision(),
                                      objects=material_objects, native_executor=native_artifact_executor,
                                      supplements=supplements,
                                      read_gateway_calls=original_calls if callable(reader) else None)
                thread_service.require_workspace(thread_id, workspace)
                if not session_handoff_allowed(request):
                    raise HTTPException(403, '当前权限不允许外带会话调试包。')
                size = package.tell()
                package.seek(0)
            except BaseException:
                package.close()
                raise
            return StreamingResponse(
                iter(partial(package.read, 1024 * 1024), b''),
                media_type='application/zip',
                headers={'Cache-Control': 'private, no-store', 'Content-Length': str(size),
                         'Content-Disposition': 'attachment; filename="capstone-debug-session.zip"',
                         'X-Content-Type-Options': 'nosniff'},
                background=BackgroundTask(package.close),
            )

        @app.get('/api/v1/threads/{thread_id}/debug/status')
        def thread_debug_status(thread_id: str, request: Request):
            require_debug(request)
            workspace = request.state.workspace_name
            investigation = investigations.latest(workspace, thread_id)
            if investigation and investigation.get('diagnosis'):
                diagnosis = investigations.read_diagnosis(workspace, thread_id, investigation['investigation_id'],
                                                          native_artifact_executor)
                investigation = {**investigation, 'diagnosis': diagnosis}
            return {'thread_id': thread_id, 'enabled': True,
                    'investigation': investigation,
                    'can_review_export': request.state.product_actor == 'operator:authenticated',
                    'session_handoff_export': session_handoff_allowed(request),
                    'timeline_export': os.environ.get('CAPSTONE_DEBUG_TIMELINE_EXPORT', '0') == '1'}

        @app.get('/api/v1/threads/{thread_id}/debug/investigations')
        def list_debug_investigations(thread_id: str, request: Request):
            require_debug(request)
            rows = investigations.recent(request.state.workspace_name, thread_id)
            return JSONResponse({'investigations': rows}, headers={'Cache-Control': 'no-store'})

        @app.delete('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/diagnose')
        def stop_diagnosis(thread_id: str, investigation_id: str, request: Request):
            require_debug(request)
            try:
                diagnosis = investigations.stop_diagnosis(request.state.workspace_name, thread_id,
                                                          investigation_id, native_artifact_executor)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            except (ValueError, RuntimeError, OSError):
                raise HTTPException(409, '停止尚未确认，请查看原诊断状态。') from None
            return JSONResponse(diagnosis, headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/diagnose')
        def read_diagnosis(thread_id: str, investigation_id: str, request: Request):
            require_debug(request)
            try:
                diagnosis = investigations.read_diagnosis(request.state.workspace_name, thread_id, investigation_id,
                                                          native_artifact_executor)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            return JSONResponse(diagnosis, headers={'Cache-Control': 'no-store'})

        @app.post('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/diagnose')
        def diagnose_investigation(thread_id: str, investigation_id: str, request: Request):
            require_debug(request)
            if not callable(getattr(native_artifact_executor, 'execute', None)):
                raise HTTPException(503, '诊断执行器暂不可用。')
            try:
                result = investigations.enqueue_diagnosis(request.state.workspace_name, thread_id, investigation_id)
            except (KeyError, ThreadNotFound):
                raise HTTPException(404, '找不到本会话的调查或执行记录。') from None
            except (ValueError, RuntimeError, OSError):
                raise HTTPException(409, '本次诊断未能完成。') from None
            return JSONResponse(investigations.public_diagnosis(result),
                                headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/snapshots')
        def investigation_snapshots(thread_id: str, investigation_id: str, request: Request):
            require_debug(request)
            try:
                snapshots = investigations.recent_export_snapshots(request.state.workspace_name, thread_id, investigation_id)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            return JSONResponse({'snapshots': snapshots}, headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/snapshots/{snapshot_id}/finding')
        def read_snapshot_finding(thread_id: str, investigation_id: str, snapshot_id: str, request: Request):
            require_debug(request)
            try:
                finding = investigations.read_snapshot_finding(request.state.workspace_name, thread_id,
                                                               investigation_id, snapshot_id)
            except (KeyError, ThreadNotFound):
                raise HTTPException(404, '找不到本会话的调查快照。') from None
            return JSONResponse({'finding': finding}, headers={'Cache-Control': 'no-store'})

        @app.api_route('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/snapshots/{snapshot_id}/reviewed-export',
                       methods=['PUT', 'DELETE'])
        def set_reviewed_export(thread_id: str, investigation_id: str, snapshot_id: str, request: Request,
                                body: dict | None = None):
            require_debug(request)
            if request.state.product_actor != 'operator:authenticated':
                raise HTTPException(403, '只有已认证的操作员可以核准或撤回外带材料。')
            if request.method == 'PUT':
                if os.environ.get('CAPSTONE_DEBUG_TIMELINE_EXPORT', '0') != '1':
                    raise HTTPException(403, '当前部署仅允许现场查看调试记录。')
                if (not isinstance(body, dict) or set(body) != {'diagnosis_markdown', 'reproduction'}
                        or not isinstance(body['diagnosis_markdown'], str) or not body['diagnosis_markdown'].strip()
                        or not isinstance(body['reproduction'], dict)):
                    raise HTTPException(422, '请提供已审阅的诊断结论和复现数据对象。')
                try:
                    size = len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode())
                except (ValueError, UnicodeError):
                    raise HTTPException(422, '复现材料格式无效。') from None
                if size > 32768:
                    raise HTTPException(422, '审核材料超过 32 KiB。')
            try:
                investigations.set_reviewed_export(request.state.workspace_name, thread_id, investigation_id,
                                                   snapshot_id, body if request.method == 'PUT' else None)
            except (KeyError, ThreadNotFound):
                raise HTTPException(404, '找不到本会话的调查快照。') from None
            return Response(status_code=204, headers={'Cache-Control': 'no-store'})

        def investigation_export(workspace, thread_id, investigation_id, document, reader):
            scope = (workspace, thread_id, investigation_id)
            capture = investigations.read_snapshot_gateway_capture(*scope, document['snapshot_id'])

            def gateway_export(owner):
                binding = investigations.historical_gateway(workspace, thread_id, owner)
                if not callable(reader) or not binding:
                    return {'status': 'export_unavailable', 'events': []}
                if owner not in capture:
                    return {'status': 'snapshot_gateway_evidence_unavailable', 'events': []}
                frozen = capture[owner]
                call_ids = [row['client_call_id'] for row in frozen['receipts']]
                offline = []
                for index, call_id in enumerate(call_ids, 1):
                    try:
                        item = reader(binding, workspace, owner, 'offline_evidence', {'client_call_id': call_id})
                        if not isinstance(item, dict):
                            raise ValueError('invalid offline evidence response')
                    except (KeyError, TypeError, ValueError, RuntimeError, OSError):
                        item = {'status': 'read_unavailable'}
                    offline.append({'entry': index, **item})
                    if item.get('status') in {'capability_unavailable', 'export_not_authorized'}:
                        break
                offline_fields = {'offline_evidence': offline}
                projected_entries = {item['entry'] for item in offline if item['status'] == 'available'}
                try:
                    grant = reader(binding, workspace, owner, 'authorize_snapshot_export',
                                   {'client_call_ids': call_ids})
                    if not isinstance(grant, dict):
                        raise ValueError('invalid evidence grant response')
                    if grant['status'] != 'available':
                        return {'status': grant['status'], 'events': [], **offline_fields}
                    from .gateway_investigation import EXPORT_RECEIPT_FIELDS
                    keys = [key for key in EXPORT_RECEIPT_FIELDS if key in grant['allowed']]
                    visible = set(grant['client_call_ids'])
                    events = [{**({'entry': index} if index in projected_entries else {}),
                               **{key: row[key] for key in keys if key in row}}
                              for index, row in enumerate(frozen['receipts'], 1) if row['client_call_id'] in visible]
                    return {'status': 'available', 'events': events,
                            'truncated': frozen['truncated'] or len(events) != len(call_ids), **offline_fields}
                except (KeyError, TypeError, ValueError, RuntimeError, OSError):
                    return {'status': 'read_unavailable', 'events': [], **offline_fields}

            document['data_gateway'] = {**gateway_export(investigation_id), 'scope': 'snapshot'}
            observation = document.get('observation') or {}
            previous = (document.get('diagnosis') or {}).get('gateway_investigation_id')
            if previous and previous != investigation_id and previous == observation.get('previous_investigation_id'):
                prior = investigations.get(workspace, thread_id, previous)
                if (prior.get('observation') or {}).get('attempt_id') == observation.get('attempt_id'):
                    document['previous_gateway_evidence'] = {'investigation_id': previous, **gateway_export(previous)}
            reviewed = investigations.reviewed_export(*scope, document['snapshot_id'])
            document['reviewed_export'] = ({'status': 'approved', **reviewed} if reviewed is not None
                                           else {'status': 'not_approved'})
            from .debug_investigations import evidence_digest
            document['integrity'] = {'algorithm': 'sha256', 'digest': evidence_digest(document)}
            return document

        def session_supplements(workspace, thread_id, through):
            reader = getattr(native_artifact_executor, 'debug_observation', None)
            for item in investigations.recent(workspace, thread_id):
                owner = item['investigation_id']
                observation = item.get('observation') or {}
                if type(observation.get('through')) is not int or observation['through'] > through:
                    continue
                for snapshot in investigations.recent_export_snapshots(workspace, thread_id, owner):
                    document = investigations.read_export_snapshot(workspace, thread_id, owner, snapshot['snapshot_id'])
                    frozen = document.get('observation') or {}
                    if type(frozen.get('through')) is int and frozen['through'] <= through:
                        yield investigation_export(workspace, thread_id, owner, document, reader)
                        break

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/evidence')
        @app.post('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/evidence')
        def export_investigation_evidence(thread_id: str, investigation_id: str, request: Request,
                snapshot_id: Annotated[str | None, Query(pattern='^[0-9a-f]{64}$')] = None):
            require_debug(request)
            if os.environ.get('CAPSTONE_DEBUG_TIMELINE_EXPORT', '0') != '1':
                raise HTTPException(403, '当前部署仅允许现场查看调试记录。')
            reader = getattr(native_artifact_executor, 'debug_observation', None)
            try:
                scope = (request.state.workspace_name, thread_id, investigation_id)
                if request.method == 'POST':
                    if snapshot_id is not None:
                        raise HTTPException(422, '读取指定调查快照请使用 GET。')
                    document = investigations.save_export_snapshot(*scope, gateway_reader=reader)
                else:
                    if snapshot_id is None:
                        saved = investigations.recent_export_snapshots(*scope)
                        if not saved:
                            raise HTTPException(404, '尚无已保存的调查快照，请先导出。')
                        snapshot_id = saved[0]['snapshot_id']
                    document = investigations.read_export_snapshot(*scope, snapshot_id)
                document = investigation_export(*scope, document, reader)
            except (KeyError, ThreadNotFound):
                raise HTTPException(404, '找不到本会话的调查或执行记录。') from None
            return JSONResponse(document, headers={'Cache-Control': 'no-store',
                'Content-Disposition': 'attachment; filename="debug-evidence.json"'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/records')
        def investigation_records(thread_id: str, investigation_id: str, request: Request,
                                  after: Annotated[int, Query(ge=0)] = 0):
            require_debug(request)
            workspace = request.state.workspace_name
            try:
                investigation = investigations.get(workspace, thread_id, investigation_id)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            observation = investigation.get('observation')
            if not observation:
                raise HTTPException(409, '本调查尚未纳入执行轮次。')
            through = observation['through']
            if after > through:
                raise HTTPException(422, '游标超出调查范围。')
            from .task_record_reader import SelectedTaskRecordReader
            reader = SelectedTaskRecordReader(thread_service, thread_id, observation['attempt_id'],
                                              workspace_name=workspace)
            page = reader.read(after=after)
            page['events'] = [event for event in page['events'] if event['event_seq'] <= through]
            page['next_after'] = min(page['next_after'], through)
            page['has_more'] = page['has_more'] and page['next_after'] < through
            return JSONResponse({**page, 'investigation_id': investigation_id, 'through': through},
                                headers={'Cache-Control': 'no-store'})

        @app.post('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/probe')
        def investigation_probe(thread_id: str, investigation_id: str, request: Request, body: dict,
                                idempotency_key: Annotated[str | None, Header(min_length=1, max_length=200)] = None):
            require_debug(request)
            if (set(body) != {'tool', 'arguments'} or not isinstance(body['tool'], str)
                    or not isinstance(body['arguments'], dict)):
                raise HTTPException(422, '请选择已发布的只读工具并提供参数。')
            scope = (request.state.workspace_name, thread_id, investigation_id)
            try:
                binding = investigations.historical_gateway(*scope)
                reader = getattr(native_artifact_executor, 'debug_observation', None)
                if not binding or not callable(reader):
                    raise HTTPException(409, '原执行轮次的网关绑定暂不可用。')
                from .debug_investigations import evidence_digest
                operation_key = idempotency_key or 'probe-' + evidence_digest(body)
                call_id, new = investigations.reserve_call(*scope, operation_key, body['tool'],
                                                           body['arguments'], evidence_digest(binding))
                query = {**body, 'client_call_id': call_id} if new else {'client_call_id': call_id}
                result = reader(binding, scope[0], investigation_id, 'probe' if new else 'read', query)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            except (RuntimeError, OSError, ValueError):
                raise HTTPException(409, '复验结果暂不可读。请使用同一请求标识查询原回执。') from None
            return JSONResponse(result, headers={'Cache-Control': 'no-store'})

        @app.post('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/observations/{operation}')
        def investigation_observation(thread_id: str, investigation_id: str, operation: str, request: Request, body: dict):
            require_debug(request)
            workspace = request.state.workspace_name
            try:
                investigations.get(workspace, thread_id, investigation_id)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            if operation not in {'list', 'read', 'logs'}:
                raise HTTPException(422, '不支持的调查读取操作。')
            reader = getattr(native_artifact_executor, 'debug_observation', None)
            binding = investigations.historical_gateway(workspace, thread_id, investigation_id)
            if not callable(reader) or not binding:
                raise HTTPException(409, '目标执行轮次缺少可读取记录的网关绑定。')
            try:
                page = reader(binding, workspace, investigation_id, operation, body)
            except (ValueError, RuntimeError, OSError):
                raise HTTPException(409, '网关调查记录暂不可读。') from None
            return JSONResponse(page, headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/sources')
        def investigation_sources(thread_id: str, investigation_id: str, request: Request):
            require_debug(request)
            try:
                sources = investigations.historical_sources(request.state.workspace_name, thread_id, investigation_id)
            except KeyError:
                raise HTTPException(404, '本会话中找不到该调查。') from None
            return JSONResponse({'capstone': sources['capstone'], 'data_gateway': sources['data-gateway']},
                                headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/investigations/{investigation_id}/source')
        def investigation_source_excerpt(thread_id: str, investigation_id: str, request: Request,
                                         repository: Annotated[str, Query(pattern='^(capstone|data-gateway)$')] = 'data-gateway',
                                         path: Annotated[str | None, Query(max_length=300)] = None,
                                         line: Annotated[int, Query(ge=1, le=100000)] = 1,
                                         prefix: Annotated[str, Query(max_length=300)] = '',
                                         offset: Annotated[int, Query(ge=0)] = 0):
            require_debug(request)
            from .debug_sources import read_historical_capstone_source, read_historical_gateway_source
            query = {'path': path, 'line': line, 'prefix': prefix, 'offset': offset}
            try:
                scope = (request.state.workspace_name, thread_id, investigation_id)
                if repository == 'capstone':
                    observation = investigations.get(*scope).get('observation') or {}
                    result = read_historical_capstone_source(observation.get('capstone_revision'), **query)
                else:
                    result = read_historical_gateway_source(investigations.historical_gateway(*scope) or {}, **query)
            except (KeyError, FileNotFoundError):
                raise HTTPException(404, '找不到该调查绑定的历史源码。') from None
            return JSONResponse(result, headers={'Cache-Control': 'no-store'})

        @app.get('/api/v1/threads/{thread_id}/debug/sources')
        @app.post('/api/v1/threads/{thread_id}/debug/sources')
        def thread_debug_sources(thread_id: str, request: Request):
            require_debug(request)
            refresh = request.method == 'POST'
            from .debug_sources import resolve_sources
            reader = getattr(native_artifact_executor, 'thread_gateway_publication', None)
            publication = {}
            if callable(reader):
                binding = thread_service.read_thread_gateway(thread_id)
                try:
                    response = reader(binding, refresh=True) if refresh else reader(binding, cached_only=True)
                    if isinstance(response, dict):
                        publication = response
                except (RuntimeError, ValueError, OSError):
                    publication = {}
            result = resolve_sources(publication or {})
            sync = getattr(native_artifact_executor, 'sync_debug_source', None)
            if refresh and result['status'] == 'source_missing' and callable(sync) and publication.get('connection_id'):
                try:
                    sync(publication['connection_id'], result['instance_id'], result['gateway_revision'])
                except (RuntimeError, ValueError, OSError):
                    result['sync_status'] = 'unavailable'
                else:
                    result = resolve_sources(publication)
            return JSONResponse(result, headers={'Cache-Control':'no-store'})

        @app.post('/api/v1/threads/{thread_id}/debug/investigations')
        def start_debug_investigation(thread_id: str, request: Request, body: dict,
                                      idempotency_key: Annotated[str, Header(min_length=1, max_length=200)]):
            require_debug(request)
            if (set(body) - {'objective','attempt_id','scope'} or not isinstance(body.get('objective'), str)
                    or ('scope' in body and (body['scope'] != 'session' or 'attempt_id' in body))
                    or not body['objective'].strip() or ('attempt_id' in body and not isinstance(body['attempt_id'], str))):
                raise HTTPException(422, '请输入调查目标。')
            from .application_capacity import require_capacity
            objective = body['objective'].strip()
            require_capacity('input_text_chars', len(objective), phase='debug_investigation')
            try:
                return investigations.start(request.state.workspace_name, thread_id, idempotency_key, objective,
                                            body.get('attempt_id'), session_scope=body.get('scope') == 'session')
            except ThreadNotFound:
                raise HTTPException(404, '找不到本会话的执行记录。') from None
            except ThreadProtocolError:
                raise HTTPException(422, '执行轮次标识无效。') from None
            except ValueError as error:
                raise HTTPException(409, str(error)) from None

        @app.get('/api/v1/threads/{thread_id}/debug/attempts/{attempt_id}/timeline')
        def thread_debug_timeline(thread_id: str, attempt_id: str, request: Request,
                                  after: Annotated[int, Query(ge=0)] = 0,
                                  through: Annotated[int | None, Query(ge=0)] = None):
            require_debug(request)
            if os.environ.get('CAPSTONE_DEBUG_TIMELINE_EXPORT', '0') != '1':
                raise HTTPException(403, '当前部署仅允许现场查看调试记录。')
            try:
                if through is None:
                    through = thread_service.snapshot(thread_id).last_event_seq
                page = thread_service.read_attempt_records(thread_id, attempt_id, after=after, limit=32)
            except ThreadNotFound:
                raise HTTPException(404, '执行记录不存在。') from None
            except ThreadProtocolError:
                raise HTTPException(422, '执行记录标识或游标无效。') from None
            events = [{'seq': event['event_seq'], 'type': event['event_type'], 'occurred_at': event['occurred_at']}
                      for event in page['events'] if event['visibility'] == 'public' and event['event_seq'] <= through]
            return JSONResponse({'thread_id': thread_id, 'attempt_id': attempt_id, 'events': events,
                                 'through': through, 'next_after': min(page['next_after'], through),
                                 'has_more': page['has_more'] and page['next_after'] < through},
                                headers={'Cache-Control': 'no-store'})

        from .session_pins import register_session_pin_routes
        register_session_pin_routes(app, service=thread_service, authorize=require_private_thread)
        from .control_host import register_control_routes
        register_control_routes(app, threads=thread_service, authorize=require_private_thread,
                                wake=lambda identity: request_worker(identity, force=True))

        @app.get('/api/v1/workspace/connections')
        def workspace_connections(request: Request):
            require_private_thread(request)
            from .thread_input_catalog import public_gateway_identity
            publication = getattr(native_artifact_executor, 'capability', {}).get('data_gateway')
            identity = public_gateway_identity(publication)
            return {'schema': 'capstone-workspace-connections/1',
                    **({'data_gateway': identity} if identity is not None else {})}

        from .network_policy_http import register_network_policy_routes
        def can_manage_deployment_settings(request):
            principal = getattr(request.state, 'principal', None)
            if principal is not None:
                return principal.role == 'admin'
            return (request.state.product_actor == 'operator:authenticated'
                    or os.environ.get('CAPSTONE_DEPLOYMENT_STAGE', 'local') == 'local')

        register_network_policy_routes(app, executor_provider=lambda: native_artifact_executor,
                                       authorize=require_private_thread, can_change=can_manage_deployment_settings)
        from .managed_resource_http import register_managed_resource_routes
        register_managed_resource_routes(app, executor_provider=lambda: native_artifact_executor,
                                         authorize=require_private_thread)
        if resolved_workspace_store is not None:
            from .workspace_http import register_workspace_routes
            register_workspace_routes(
                app,
                workspace_store=resolved_workspace_store,
                authorize=require_private_thread,
                auth_store=resolved_user_auth_store,
            )
        thread_dsn = getattr(thread_service, 'dsn', None)
        if isinstance(thread_dsn, str) and thread_dsn:
            from .artifacts_bridge import ArtifactsBridge
            from .artifacts_http import register_artifacts_routes
            from .artifacts_store import ArtifactStore

            resolved_artifact_store = ArtifactStore(dsn=thread_dsn)
            resolved_artifact_store.initialize()
            artifacts_bridge = ArtifactsBridge(
                artifacts_origin=os.environ.get('CAPSTONE_ARTIFACTS_ORIGIN', 'http://artifacts:4900'),
                control_token=os.environ.get('CAPSTONE_ARTIFACTS_CONTROL_TOKEN', ''),
                token_secret=os.environ.get('CAPSTONE_ARTIFACTS_TOKEN_SECRET', 'local-dev-artifacts-secret-32-chars!!'),
                lane=os.environ.get('CAPSTONE_EXECUTION_LANE', 'default'),
            )
            def _resolve_product_bytes(tid: str, ref: dict[str, Any]) -> bytes | None:
                import base64
                from .thread_products import checked_ref, resolve_product

                objects = None if artifacts is None else artifacts.store
                origin = checked_ref(ref).get('origin')
                if origin in {'native_file', 'task_delivery'}:
                    resolved_bytes = resolve_product(
                        thread_service,
                        objects,
                        tid,
                        ref,
                        executor=native_artifact_executor,
                        binary=True,
                    )
                    return bytes(resolved_bytes) if isinstance(resolved_bytes, (bytes, bytearray)) else None
                resolved = resolve_product(
                    thread_service,
                    objects,
                    tid,
                    ref,
                    executor=native_artifact_executor,
                    binary=False,
                )
                b64 = resolved.get('content_base64') if isinstance(resolved, dict) else None
                return base64.b64decode(b64) if isinstance(b64, str) and b64 else None

            register_artifacts_routes(
                app,
                artifact_store=resolved_artifact_store,
                bridge=artifacts_bridge,
                workspace_store=resolved_workspace_store,
                authorize=require_private_thread,
                enabled_fn=lambda: os.environ.get('CAPSTONE_ARTIFACTS_ENABLED', '0') == '1',
                product_resolver=_resolve_product_bytes,
            )
        resolved_gateway_registry_store = gateway_registry_store
        if resolved_gateway_registry_store is None and isinstance(thread_dsn, str) and thread_dsn:
            from .gateway_registry_pg import PostgresGatewayRegistryStore
            resolved_gateway_registry_store = PostgresGatewayRegistryStore(thread_dsn)
            resolved_gateway_registry_store.initialize()

        from .gateway_connections_http import register_gateway_connection_routes, sync_executor_gateway_registry
        register_gateway_connection_routes(app, executor_provider=lambda: native_artifact_executor,
                                           authorize=require_private_thread, thread_service=thread_service,
                                           can_manage_registry=can_manage_deployment_settings,
                                           registry_store=resolved_gateway_registry_store)

        from .grid_source_http import register_grid_source_routes

        resolved_gateway_map_store = gateway_map_store
        if resolved_gateway_map_store is None and isinstance(thread_dsn, str) and thread_dsn:
            from .gateway_map_pg import PostgresGatewayMapStore
            resolved_gateway_map_store = PostgresGatewayMapStore(thread_dsn)
            resolved_gateway_map_store.initialize()

        def authorize_grid_source(request: Request) -> None:
            require_private_thread(request)
            if 'thread_id' not in request.path_params and not can_manage_deployment_settings(request):
                raise HTTPException(403, '部署级电网数据需要操作员权限。')

        resolved_alignment_card_store = None
        if isinstance(thread_dsn, str) and thread_dsn:
            from .alignment_cards_pg import PostgresAlignmentCardStore
            resolved_alignment_card_store = PostgresAlignmentCardStore(thread_dsn)
            resolved_alignment_card_store.initialize()

        resolved_gateway_dossier_store = None
        if isinstance(thread_dsn, str) and thread_dsn:
            from .gateway_dossier_pg import PostgresGatewayDossierStore
            resolved_gateway_dossier_store = PostgresGatewayDossierStore(thread_dsn)
            resolved_gateway_dossier_store.initialize()

        warm, seed_gateway = register_grid_source_routes(app, executor_provider=lambda: native_artifact_executor,
                                    authorize=authorize_grid_source,
                                    authorize_knowledge=require_private_thread,
                                    thread_service=thread_service,
                                    gateway_map_store=resolved_gateway_map_store,
                                    alignment_card_store=resolved_alignment_card_store,
                                    gateway_dossier_store=resolved_gateway_dossier_store)
        if callable(getattr(native_artifact_executor, 'gateway_connections', None)):
            warm_gateways = warm

        @app.post("/api/v1/internal/alignment-prior")
        async def post_alignment_prior(request: Request):
            if request.state.public_demo or getattr(request.state, 'product_actor', None) != 'operator:authenticated':
                raise HTTPException(403, 'operator access required')
            raw = await request.body()
            if len(raw) > 65536:
                raise HTTPException(413, 'alignment_prior_request_too_large')
            from .alignment_memory import checked_prior_request, recall_prior
            try:
                document = checked_prior_request(json.loads(raw))
            except (ValueError, UnicodeError):
                raise HTTPException(400, 'alignment_prior_request_invalid') from None
            map_store, card_store, dossier_store = (
                resolved_gateway_map_store, resolved_alignment_card_store, resolved_gateway_dossier_store
            )

            def recall() -> dict:
                seed_gateway(document['workspace'], document['binding'], document.get('source_instance'))
                nodes, edges = ([], []) if map_store is None else map_store.all_items(document['workspace'], document['binding'])
                cards = [] if card_store is None else card_store.list(document['workspace'], document['binding'])
                dossier_items = ({'recipes': [], 'quirks': []} if dossier_store is None else
                                 dossier_store.list_items(
                                     document['workspace'], document['binding'],
                                     current_catalog_revision=document.get('catalog_revision'),
                                 ))
                result = recall_prior(
                    nodes, edges, cards, document['query'],
                    recipes=dossier_items['recipes'], quirks=dossier_items['quirks'],
                    source_instance=document.get('source_instance'),
                )
                if card_store is not None and result['card_ids']:
                    card_store.touch(document['workspace'], document['binding'], result['card_ids'])
                return result

            try:
                return await run_in_threadpool(recall)
            except (KeyError, TypeError, ValueError) as error:
                raise HTTPException(400, 'alignment_prior_request_invalid') from error

        @app.post("/api/v1/internal/gateway-observations")
        async def post_gateway_observation(request: Request):
            if request.state.public_demo or getattr(request.state, 'product_actor', None) != 'operator:authenticated':
                raise HTTPException(403, 'operator access required')
            if resolved_gateway_map_store is None:
                raise HTTPException(503, 'gateway_map_store_unavailable')
            data = bytearray()
            async for part in request.stream():
                if len(data) + len(part) > 2 * 1024 * 1024:
                    raise HTTPException(413, 'gateway_observation_too_large')
                data.extend(part)
            try:
                body = json.loads(data)
                if not isinstance(body, dict) or body.get('schema') != 'capstone-gateway-observation/1':
                    raise ValueError('invalid schema')
                ws = workspace_name(body.get('workspace', ''))
                binding = body.get('binding')
                if not isinstance(binding, dict) or not binding.get('connection_id') or not binding.get('instance_id'):
                    raise ValueError('invalid binding')
                receipt = body.get('receipt')
                content = body.get('content')
                session_call = body.get('session_call')
                if content is not None and (not isinstance(content, dict) or not isinstance(receipt, dict) or not receipt.get('observed_at')):
                    raise ValueError('invalid map observation')
                if session_call is not None and not isinstance(session_call, dict):
                    raise ValueError('invalid session call')
            except (ValueError, UnicodeError) as error:
                raise HTTPException(400, str(error) or 'invalid gateway observation') from None

            store = resolved_gateway_map_store
            dossier_store = resolved_gateway_dossier_store
            dossier_only = body.get('dossier_only') is True
            call_trace = body.get('call_trace') if isinstance(body.get('call_trace'), dict) else None
            def persist() -> int:
                assert store is not None
                written = 0
                if content is not None:
                    assert isinstance(receipt, dict)
                    if not dossier_only:
                        written += int(store.observe(
                            ws, binding, content, receipt,
                            thread_id=body.get('thread_id'),
                            attempt_id=body.get('attempt_id'),
                        ) or 0)
                    if dossier_store is not None:
                        written += int(dossier_store.observe(
                            ws, binding, content, receipt,
                            call_trace=call_trace,
                            catalog_revision=binding.get('catalog_revision') if isinstance(binding, dict) else None,
                            thread_id=body.get('thread_id'),
                        ) or 0)
                if session_call is not None:
                    if store.record_session_call(
                        workspace=ws,
                        thread_id=str(session_call['thread_id']),
                        attempt_id=str(session_call['attempt_id']),
                        operation=str(session_call['operation']),
                        binding=dict(session_call['binding']),
                        digest=str(session_call['digest']),
                        client_call_id=str(session_call['client_call_id']),
                    ):
                        written += 1
                target_thread_id = body.get('thread_id') or (session_call.get('thread_id') if isinstance(session_call, dict) else None)
                if isinstance(target_thread_id, str) and target_thread_id and hasattr(thread_service, 'lock_thread_gateway'):
                    try:
                        getattr(thread_service, 'lock_thread_gateway')(
                            target_thread_id,
                            connection_id=str(binding.get('connection_id')) if binding.get('connection_id') else None,
                            instance_id=str(binding.get('instance_id')) if binding.get('instance_id') else None,
                        )
                    except ThreadNotFound:
                        pass
                return written

            try:
                items = await run_in_threadpool(persist)
            except (KeyError, TypeError, ValueError) as error:
                raise HTTPException(400, str(error) or 'invalid gateway observation') from None
            return {'status': 'recorded', 'items': items}

        from .native_artifact_projection import register_native_artifact_routes
        register_native_artifact_routes(app, service=thread_service,
            executor_provider=lambda: native_artifact_executor, authorize=require_private_thread)
        from .thread_materials import register_material_routes
        material_objects = None if artifacts is None else artifacts.store
        thread_service.set_material_store(material_objects)
        register_material_routes(app, service=thread_service, objects=material_objects, authorize=require_private_thread)
        from .thread_gateway_calls import register_gateway_call_routes
        register_gateway_call_routes(app, service=thread_service, authorize=require_private_thread)
        from .action_proposals import register_action_proposal_routes
        register_action_proposal_routes(app, service=thread_service, authorize=require_private_thread)
        from .thread_resource_http import register_resource_routes
        register_resource_routes(app, service=thread_service, objects=material_objects, authorize=require_private_thread)
        from .presentation_template_http import register_presentation_template_routes
        register_presentation_template_routes(app, service=thread_service, objects=material_objects,
                                             authorize=require_private_thread)
        from .thread_products import register_product_routes
        register_product_routes(app, service=thread_service, objects=material_objects,
            executor_provider=lambda: native_artifact_executor, authorize=require_private_thread)
        from .product_series_service import ProductSeriesService
        from .product_series_http import register_product_series_routes
        register_product_series_routes(app, service=ProductSeriesService(thread_service, material_objects),
            authorize=require_private_thread,
            actor_provider=lambda request: request.state.product_actor + ':' + request.state.workspace_name)
        if product_index_service is not None:
            if product_index_service.threads is not thread_service:
                raise ValueError('product indexes must use the configured thread service')
            from .product_index_http import register_product_index_routes
            register_product_index_routes(app, service=product_index_service,
                                          authorize=require_private_thread,
                                          wake_worker=request_worker)

        @app.get("/api/v1/threads")
        def list_threads(request: Request,
                         before: Annotated[str | None, Query(max_length=64)] = None,
                         limit: Annotated[int, Query(ge=1)] = 20,
                         archived: bool = False):
            require_private_thread(request)
            from .application_capacity import require_capacity
            require_capacity('history_page_items', limit, phase='thread_list')
            try:
                page = thread_service.list_threads(before=before, limit=limit, archived=archived,
                                                   workspace_name=request.state.workspace_name)
                if request.headers.get('Capstone-Thread-Version', '1') == '1' and any(
                        row.get('minimum_protocol_version', 1) > 1 for row in page['threads']):
                    return JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
                return page
            except ThreadNotFound:
                raise HTTPException(404, "thread cursor not found") from None
            except ThreadProtocolError as error:
                raise HTTPException(422, str(error)) from None

        @app.delete('/api/v1/threads/{thread_id}', status_code=204)
        def delete_thread(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                thread_service.delete_thread(thread_id)
            except ThreadNotFound:
                raise HTTPException(404, 'thread not found') from None
            except ThreadExecutionError:
                raise HTTPException(409, 'thread has active work') from None
            return Response(status_code=204)

        @app.post("/api/v1/threads/{thread_id}/archive")
        async def archive_thread(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                body = await request.json()
                if not isinstance(body, dict) or set(body) != {"archived"} or type(body["archived"]) is not bool:
                    raise ThreadProtocolError("archive request requires archived boolean")
                return thread_service.set_archived(thread_id, body["archived"])
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadExecutionError:
                raise HTTPException(409, "thread has active work") from None
            except (ValueError, ThreadProtocolError):
                raise HTTPException(422, "invalid archive request") from None

        @app.get("/api/v1/threads/{thread_id}/metadata")
        def get_thread_metadata(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                return {"thread_id": thread_id, "archived": thread_service.is_archived(thread_id)}
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None

        @app.get("/api/v1/threads/{thread_id}/network-events")
        def get_thread_network_events(thread_id: str, request: Request,
                                     context_id: Annotated[str | None, Query(max_length=64)] = None,
                                     attempt_id: Annotated[str | None, Query(max_length=64)] = None):
            require_private_thread(request)
            try:
                if attempt_id is not None and context_id is None:
                    raise ThreadProtocolError("attempt target requires context")
                return (thread_service.read_network_events(thread_id) if context_id is None else
                        thread_service.read_network_events(thread_id, context_id=context_id, attempt_id=attempt_id))
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadProtocolError:
                raise HTTPException(503, "network context projection unavailable") from None

        @app.get("/api/v1/threads/{thread_id}/history")
        def get_thread_history(thread_id: str, request: Request,
                               before: Annotated[int | None, Query(ge=1)] = None,
                               limit: Annotated[int, Query(ge=1)] = 128,
                               view: Literal['conversation'] | None = None):
            require_private_thread(request)
            from .application_capacity import require_capacity
            require_capacity('history_page_items', limit, phase='thread_history')
            try:
                if view == 'conversation':
                    return thread_service.read_history(thread_id, before=before, limit=limit, conversation=True)
                return thread_service.read_history(thread_id, before=before, limit=limit)
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadProtocolError as error:
                raise HTTPException(422, str(error)) from None

        if thread_creator is not None:
            @app.get('/api/v1/thread-catalog')
            def session_entry_catalog(request: Request):
                require_private_thread(request)
                return thread_creator.entry_catalog()

            @app.post("/api/v1/threads", status_code=201)
            async def create_thread(request: Request, background_tasks: BackgroundTasks, response: Response):
                require_private_thread(request)
                try:
                    body = await request.json()
                    if not isinstance(body, dict):
                        raise ThreadProtocolError("thread creation must be an object")
                    unknown = set(body) - {"model_id", "session_type"}
                    if unknown:
                        raise ThreadProtocolError(
                            "thread creation has unknown field: " + ", ".join(sorted(unknown)),
                        )
                    model_id = body.get("model_id")
                    session_type = body.get('session_type')
                    if session_type is not None and session_type not in {'grid-analysis', 'enterprise-research', 'general-chat'}:
                        raise ThreadProtocolError('invalid session type')
                    if model_id is not None and (
                        not isinstance(model_id, str) or not model_id
                    ):
                        raise ThreadProtocolError("thread creation model_id is invalid")
                    started = time.perf_counter()
                    refresh_contract = getattr(native_artifact_executor, 'refresh_gateway_contract', None)
                    if callable(refresh_contract):
                        try:
                            await run_in_threadpool(refresh_contract)
                            response.headers['Capstone-Gateway-Contract'] = 'current'
                        except Exception:
                            # A missing service must not block an unrelated
                            # conversation. The executor marks future grants
                            # unavailable instead of offering a stale catalog.
                            response.headers['Capstone-Gateway-Contract'] = 'unavailable'
                    model_free = request.headers.get('Capstone-Thread-Version', '1') == '2' and model_id is None
                    workspace = ({} if request.state.workspace_name == DEFAULT_WORKSPACE
                                 else {'workspace_name': request.state.workspace_name})
                    if session_type is not None:
                        snapshot = await run_in_threadpool(thread_creator.create, model_id, model_free=model_free, session_type=session_type, **workspace)
                    else:
                        snapshot = (await run_in_threadpool(thread_creator.create, model_free=True, **workspace) if model_free
                                    else await run_in_threadpool(thread_creator.create, model_id, **workspace))
                    duration = record_thread_startup(snapshot.thread_id, 'thread_create', started)
                    if resolved_workspace_store is not None:
                        await run_in_threadpool(resolved_workspace_store.ensure_workspace, request.state.workspace_name)
                    response.headers['Server-Timing'] = f'thread_create;dur={duration:.3f}'
                    # Start the existing preparation as the response is sent. Task
                    # acquisition still prepares or reuses the same locked context.
                    if snapshot.active_model_context is not None:
                        background_tasks.add_task(request_model_preparation, snapshot.thread_id,
                                                  snapshot.active_model_context.implementation_family)
                    return snapshot.to_document()
                except ThreadProtocolError as error:
                    raise HTTPException(422, str(error)) from None
                except (LookupError, ValueError) as error:
                    raise HTTPException(422, str(error)) from None

        @app.get("/api/v1/threads/{thread_id}")
        def get_thread_snapshot(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                snapshot = thread_service.snapshot(thread_id)
                if snapshot.minimum_protocol_version > int(request.headers.get('Capstone-Thread-Version', '1')):
                    return JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
                return snapshot.to_document()
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None

        @app.get("/api/v1/threads/{thread_id}/instruction-takeover")
        def get_instruction_takeover(thread_id: str, request: Request):
            require_private_thread(request)
            read_takeover = getattr(thread_service, 'instruction_takeover', None)
            return {'takeover': None if read_takeover is None else read_takeover(thread_id)}

        @app.get("/api/v1/threads/{thread_id}/catalog")
        def get_thread_catalog(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                if case_service is not None and thread_service.snapshot(thread_id).active_model_context is not None:
                    return case_service.catalog(thread_id)
                return thread_service.catalog(thread_id)
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None

        @app.get("/api/v1/threads/{thread_id}/models")
        def get_thread_models(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                return thread_service.read_models(thread_id)
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None

        @app.get('/api/v1/threads/{thread_id}/input-catalog')
        def get_input_catalog(thread_id: str, request: Request):
            require_private_thread(request)
            try:
                from .thread_input_catalog import with_case_availability, public_input_catalog
                publication = getattr(native_artifact_executor, 'capability', {}).get('data_gateway')
                reader = getattr(native_artifact_executor, 'thread_gateway_publication', None)
                if callable(reader):
                    saved = thread_service.read_thread_gateway(thread_id)
                    try:
                        publication = reader(saved)
                    except Exception:
                        publication = {'available': False, 'identity': (saved or {}).get('identity', {})}
                document = public_input_catalog(thread_service.input_catalog(thread_id), gateway_publication=publication)
                from .resource_permissions import resource_management_enabled
                document['resource_management']={'enabled':resource_management_enabled(os.environ)}
                return with_case_availability(document, case_service.input_availability(thread_id)) if case_service is not None else document
            except ThreadNotFound:
                raise HTTPException(404, 'thread not found') from None
            except RuntimeError:
                raise HTTPException(503, 'input catalog unavailable') from None
        @app.get('/api/v1/threads/{thread_id}/products')
        def get_process_products(thread_id: str, request: Request,
                                 before: Annotated[int | None, Query(ge=1)] = None,
                                 limit: Annotated[int, Query(ge=1)] = 32):
            require_private_thread(request)
            from .application_capacity import require_capacity
            require_capacity('history_page_items', limit, phase='process_products')
            from .process_products import process_product_page
            try:
                return process_product_page(thread_service, thread_id, before=before, limit=limit)
            except ThreadNotFound:
                raise HTTPException(404, 'thread products not found') from None
            except ThreadProtocolError:
                raise HTTPException(422, 'product cursor is invalid') from None

        # Explicit task delivery uses the same authenticated Thread and ledger.
        @app.get('/api/v1/threads/{thread_id}/deliveries')
        def get_deliveries(thread_id: str, request: Request,
                           before: Annotated[int | None, Query(ge=1)] = None,
                           limit: Annotated[int, Query(ge=1)] = 32):
            require_private_thread(request)
            from .application_capacity import require_capacity
            require_capacity('product_page_items', limit, phase='deliveries')
            from .thread_deliveries import delivery_page
            try:
                return delivery_page(thread_service, thread_id, before=before, limit=limit)
            except ThreadNotFound:
                raise HTTPException(404, 'thread not found') from None

        @app.post('/api/v1/threads/{thread_id}/deliveries')
        async def post_delivery(thread_id: str, request: Request):
            require_private_thread(request)
            if artifacts is None:
                raise HTTPException(503, 'delivery storage unavailable')
            from .thread_deliveries import publish_delivery
            try:
                body = await request.body()
                if len(body) > 32768:
                    raise ValueError('delivery request exceeds bounds')
                document = json.loads(body)
                receipt = await run_in_threadpool(publish_delivery, thread_service,
                                                artifacts.store, thread_id, document,
                                                native_artifact_executor=native_artifact_executor)
                return JSONResponse(receipt.to_document(), status_code=201 if receipt.status == 'accepted' else 409)
            except KeyError:
                raise HTTPException(404, 'thread not found') from None
            except (ValueError, TypeError, UnicodeError):
                raise HTTPException(422, 'invalid or unavailable delivery request') from None
            except OSError:
                raise HTTPException(503, 'delivery content could not be stored') from None

        @app.get('/api/v1/threads/{thread_id}/deliveries/{artifact_id}/revisions/{revision}/content')
        def get_delivery_content(thread_id: str, artifact_id: str, revision: int, request: Request):
            require_private_thread(request)
            if artifacts is None:
                raise HTTPException(503, 'delivery storage unavailable')
            from .thread_deliveries import read_delivery_content, delivery_metadata
            from urllib.parse import quote
            try:
                metadata = delivery_metadata(thread_service, thread_id, artifact_id, revision)
                content = read_delivery_content(thread_service, artifacts.store, thread_id, artifact_id, revision)
            except KeyError:
                raise HTTPException(404, 'delivery revision not found') from None
            except ValueError:
                raise HTTPException(502, 'delivery content failed verification') from None
            except OSError:
                raise HTTPException(503, 'delivery content unavailable') from None
            disposition = ("attachment; filename*=UTF-8''" + quote(metadata['file_name'], safe='')
                           if metadata['format'] == 'native-file' else f'attachment; filename="{artifact_id}-r{revision}.md"')
            return Response(content, media_type=metadata['media_type'], headers={
                'Content-Disposition': disposition,
                'Content-Security-Policy': "default-src 'none'; sandbox",
            })

        @app.get("/api/v1/threads/{thread_id}/attempts/{attempt_id}/task-diagram")
        def get_task_diagram(thread_id: str, attempt_id: str, request: Request, focused: bool = False):
            require_private_thread(request)
            from .domain_tool_client import project_task_diagram
            from .thread_service import saved_task_diagram_inputs
            try:
                thread_service.require_workspace(thread_id, request.state.workspace_name)
                diagram = project_task_diagram(*saved_task_diagram_inputs(thread_service, thread_id, attempt_id, focused=focused),
                                               focused=focused)
            except (ThreadNotFound, ValueError, TypeError, KeyError):
                diagram = None
            if diagram is None:
                raise HTTPException(404, 'task diagram unavailable')
            return diagram

        @app.get("/api/v1/threads/{thread_id}/attempts/{attempt_id}/context-snapshots/{ref}")
        def get_context_snapshot(thread_id: str, attempt_id: str, ref: str, request: Request,
                                 index: Annotated[int | None, Query(ge=1, le=256)] = None):
            from .model_context_diagnostics import diagnostics_enabled, read_snapshot
            if request.state.product_actor != 'operator:authenticated':
                raise HTTPException(403, 'operator access required')
            if not diagnostics_enabled() or material_objects is None:
                raise HTTPException(404, 'context snapshot unavailable')
            try:
                return JSONResponse(read_snapshot(material_objects, thread_id, attempt_id, ref, index),
                                    headers={'Cache-Control': 'no-store'})
            except (KeyError, ValueError):
                raise HTTPException(404, 'context snapshot unavailable') from None

        @app.get("/api/v1/threads/{thread_id}/attempts/{attempt_id}/records")
        def get_attempt_records(thread_id: str, attempt_id: str, request: Request,
                                after: Annotated[int, Query(ge=0)] = 0,
                                limit: Annotated[int, Query(ge=1)] = 32):
            require_private_thread(request)
            from .application_capacity import require_capacity
            require_capacity('history_page_items', limit, phase='attempt_records')
            try:
                return thread_service.read_attempt_records(thread_id, attempt_id, after=after, limit=limit)
            except ThreadNotFound:
                raise HTTPException(404, "task records not found") from None
            except ThreadProtocolError:
                raise HTTPException(422, "task record cursor is invalid") from None

        @app.get("/api/v1/threads/{thread_id}/events")
        def get_thread_events(thread_id: str, request: Request,
                              after: Annotated[int, Query(ge=0)] = 0):
            require_private_thread(request)
            try:
                return thread_service.read_events(thread_id, after,
                    protocol_version=int(request.headers.get('Capstone-Thread-Version', '1'))).to_document()
            except ThreadProtocolUpgradeRequired:
                return JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadResyncRequired as error:
                return JSONResponse(status_code=409, content={
                    "error": "resync_required",
                    "base_event_seq": error.snapshot.base_event_seq,
                    "snapshot": error.snapshot.to_document(),
                })

        @app.post("/api/v1/threads/{thread_id}/commands", status_code=202)
        async def post_thread_command(
            thread_id: str, request: Request, background_tasks: BackgroundTasks,
            idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
        ):
            require_private_thread(request)
            try:
                command = await request.json()
                if not isinstance(command, dict):
                    raise ThreadProtocolError("command must be an object")
                if command.get("thread_id") != thread_id:
                    raise ThreadProtocolError("command.thread_id does not match route")
                version = request.headers.get('Capstone-Thread-Version', '1')
                if command.get('schema') == 'capstone-command/2' and version != '2':
                    raise ThreadProtocolError('command version does not match negotiated version')
                if idempotency_key is not None and command.get("idempotency_key") != idempotency_key:
                    raise HTTPException(400, "Idempotency-Key does not match command")
                kind = command.get("kind")
                payload = command.get('payload')
                if kind in ('send_message', 'work_message', 'queue_instruction',
                            'send_auto', 'send_ordinary', 'send_professional') and isinstance(payload, dict):
                    supplied_text = payload.get('text')
                    if supplied_text is None and isinstance(payload.get('input'), dict):
                        supplied_text = payload['input'].get('text')
                    if isinstance(supplied_text, str) and supplied_text.startswith('/debug') and supplied_text.split(maxsplit=1)[0] == '/debug':
                        if not debug_commands_enabled(os.environ):
                            raise HTTPException(403, '当前部署已关闭调试命令。')
                        raise HTTPException(422, '请通过会话的 Debug 调查入口提交调试命令。')
                if isinstance(kind, str) and kind in {
                    "start_case_execution", "retry_case_step", "resume_case_execution",
                } and await run_in_threadpool(thread_service.is_archived, thread_id):
                    return (await run_in_threadpool(thread_service.record_rejected_command, command, rejection="thread_archived")).to_document()
                service = (
                    case_service
                    if case_service is not None and isinstance(kind, str) and kind in {
                        "start_case_execution",
                        "retry_case_step",
                        "cancel_case_execution",
                        "resume_case_execution",
                    }
                    else thread_service
                )
                scoped_gateway = None
                if isinstance(kind, str) and kind in {'start_work', 'send_message', 'work_message', 'send_auto', 'send_ordinary', 'send_professional', 'start_goal', 'resume_goal', 'continue_goal'}:
                    await run_in_threadpool(sync_executor_gateway_registry, native_artifact_executor, resolved_gateway_registry_store)
                    scoped_reader = getattr(native_artifact_executor, 'thread_gateway_publication', None)
                    if callable(scoped_reader) and hasattr(service, 'read_thread_gateway'):
                        saved = await run_in_threadpool(getattr(service, 'read_thread_gateway'), thread_id)
                        try:
                            scoped_gateway = await run_in_threadpool(scoped_reader, saved, refresh=True)
                        except PiHTTPFailure as error:
                            if (error.diagnostic.get('protocol_code') == 'gateway_connection_not_found'
                                    and resolved_gateway_registry_store is not None):
                                await run_in_threadpool(
                                    sync_executor_gateway_registry,
                                    native_artifact_executor,
                                    resolved_gateway_registry_store,
                                    force=True,
                                )
                                try:
                                    scoped_gateway = await run_in_threadpool(scoped_reader, saved, refresh=True)
                                except Exception:
                                    raise HTTPException(409, {'code': 'gateway_bound_instance_unavailable',
                                        'message': '本会话绑定的网关实例暂不可用，未切换到其他实例。'}) from None
                            else:
                                raise HTTPException(409, {'code': 'gateway_bound_instance_unavailable',
                                    'message': '本会话绑定的网关实例暂不可用，未切换到其他实例。'}) from None
                        except Exception:
                            raise HTTPException(409, {'code': 'gateway_bound_instance_unavailable',
                                'message': '本会话绑定的网关实例暂不可用，未切换到其他实例。'}) from None
                    refresh_contract = getattr(native_artifact_executor, 'refresh_gateway_contract', None)
                    if scoped_gateway is None and callable(refresh_contract):
                        try:
                            await run_in_threadpool(refresh_contract)
                        except Exception:
                            pass  # The gateway publication records failure; unrelated work can proceed.
                        refresh_binding = getattr(service, 'refresh_native_gateway_publication', None)
                        if callable(refresh_binding):
                            await run_in_threadpool(refresh_binding)
                if scoped_gateway is not None:
                    receipt = await run_in_threadpool(getattr(service, 'submit_gateway_command'), command, scoped_gateway)
                else:
                    receipt = await run_in_threadpool(service.submit_command, command)
                if receipt.rejection == 'protocol_upgrade_required':
                    return JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
                if receipt.status == 'accepted':
                    if kind in {'open_model', 'activate_model', 'switch_model', 'reopen_model_context'}:
                        await run_in_threadpool(request_model_preparation, thread_id)
                    if command.get('schema') != 'capstone-command/2' or kind in {
                        'start_work', 'send_message', 'start_goal', 'resume_goal', 'continue_goal',
                        'continue_instruction_takeover',
                    }:
                        background_tasks.add_task(request_worker, thread_id, force=True)
                return receipt.to_document()
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadProtocolError as error:
                raise HTTPException(422, str(error)) from None

        @app.get("/api/v1/threads/{thread_id}/events/stream")
        async def stream_thread_events(thread_id: str, request: Request,
                                       after: Annotated[int, Query(ge=0)] = 0,
                                       follow: Annotated[bool, Query()] = False):
            require_private_thread(request)
            try:
                initial_page = await asyncio.to_thread(thread_service.read_events, thread_id, after,
                    protocol_version=int(request.headers.get('Capstone-Thread-Version', '1')))
            except ThreadProtocolUpgradeRequired:
                return JSONResponse({'error': 'protocol_upgrade_required', 'minimum_protocol_version': 2}, status_code=409)
            except ThreadNotFound:
                raise HTTPException(404, "thread not found") from None
            except ThreadResyncRequired as error:
                return JSONResponse(status_code=409, content={
                    "error": "resync_required",
                    "base_event_seq": error.snapshot.base_event_seq,
                    "snapshot": error.snapshot.to_document(),
                })

            async def events():
                cursor = after
                preview_seen = set()
                durable_preview_ids = set()
                active_preview_attempt = None
                if preview_enabled:
                    snapshot = await asyncio.to_thread(thread_service.snapshot, thread_id)
                    if snapshot.current_attempt is not None:
                        active_preview_attempt = snapshot.current_attempt.attempt_id
                page = initial_page
                first_page = True
                last_heartbeat = asyncio.get_running_loop().time()
                last_worker_keepalive = last_heartbeat
                idle_delay = 0.25
                while True:
                    observed_preview_version = preview_version
                    if not first_page:
                        try:
                            page = await asyncio.to_thread(thread_service.read_events, thread_id, cursor,
                                protocol_version=int(request.headers.get('Capstone-Thread-Version', '1')))
                        except ThreadProtocolUpgradeRequired:
                            yield 'event: protocol_upgrade_required\ndata: {"error":"protocol_upgrade_required","minimum_protocol_version":2}\n\n'
                            return
                        except ThreadNotFound:
                            return
                        except ThreadResyncRequired as error:
                            payload = json.dumps({
                                "error": "resync_required",
                                "base_event_seq": error.snapshot.base_event_seq,
                                "snapshot": error.snapshot.to_document(),
                            }, ensure_ascii=False)
                            yield f"event: resync_required\ndata: {payload}\n\n"
                            return
                    first_page = False
                    if page.events:
                        idle_delay = 0.25
                        for event in page.events:
                            if event.event_type == 'attempt_started':
                                active_preview_attempt = event.attempt_id
                            elif event.event_type in {'attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted'} and event.attempt_id == active_preview_attempt:
                                active_preview_attempt = None
                            durable_preview_ids.update(event.payload.get('preview_batch_ids', ()))
                            preview_bus.discard(event.payload.get('preview_batch_ids', ()))
                            cursor = event.event_seq
                            payload = json.dumps(event.to_document(), ensure_ascii=False)
                            yield f"id: {event.event_seq}\nevent: {event.event_type}\ndata: {payload}\n\n"
                        if not follow:
                            return
                        continue
                    if not follow:
                        yield ": keepalive\n\n"
                        return
                    if await request.is_disconnected():
                        return
                    if preview_enabled:
                        rows = preview_bus.read(thread_id)
                        present = {row['batch_id'] for row in rows}
                        preview_seen.intersection_update(present)
                        durable_preview_ids.intersection_update(present)
                        for row in rows:
                            key = row['batch_id']
                            if active_preview_attempt == row['attempt_id'] and key not in preview_seen and key not in durable_preview_ids:
                                preview_seen.add(key)
                                yield 'event: thinking_preview\ndata: ' + json.dumps(row, ensure_ascii=False) + '\n\n'
                    now = asyncio.get_running_loop().time()
                    if now - last_worker_keepalive >= 120:
                        # A connected workbench is active use. Keep workers
                        # available during reading; disconnect removes this
                        # traffic so the whole compute lane can sleep.
                        await asyncio.to_thread(request_worker, thread_id)
                        last_worker_keepalive = asyncio.get_running_loop().time()
                    if now - last_heartbeat >= 15:
                        yield ": keepalive\n\n"
                        last_heartbeat = now
                    if preview_enabled:
                        async with preview_wake:
                            try:
                                await asyncio.wait_for(preview_wake.wait_for(
                                    lambda: preview_version != observed_preview_version), timeout=idle_delay)
                            except TimeoutError:
                                pass
                    else:
                        await asyncio.sleep(idle_delay)
                    idle_delay = min(idle_delay * 2, 2.0)

            return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/api/v1/demo-credential")
    def get_demo_credential():
        if demo_token is None:
            raise HTTPException(404, "demo access is unavailable")
        return {"token": demo_token}

    @app.get("/api/v1/cases/{application_id}/{case_id}/diagram")
    def get_case_diagram(application_id: str, case_id: str):
        try:
            return diagrams.get(application_id, case_id)
        except KeyError:
            raise HTTPException(404, "case diagram is not registered") from None
        except Exception:
            raise HTTPException(503, "case diagram is unavailable") from None

    @app.post("/api/v1/sessions", status_code=201)
    def create_session(values: _CreateSession, request: Request,
                       idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
        provider = values.provider
        model = values.model
        if request.state.public_demo:
            if values.mode != "scripted-demo" or (values.application_id, values.case_id) not in public_cases:
                raise HTTPException(403, "public demo only accepts registered cases")
            if provider is not None or model is not None:
                raise HTTPException(403, "public demo does not allow provider options")
        try:
            spec = registry.resolve(values.application_id)
        except ValueError:
            raise HTTPException(404, "application is not registered") from None
        try:
            WorkerSession(spec, mode=values.mode, case_id=values.case_id,
                          provider=provider, model=model)
        except ValueError:
            raise HTTPException(422, "application mode or case is invalid") from None
        try:
            record = ledger.create_session(values.application_id, values.mode, values.case_id,
                                           provider, model,
                                           idempotency_key=idempotency_key,
                                           public_demo=request.state.public_demo)
        except Conflict:
            raise HTTPException(409, "session key belongs to another request") from None
        if record.state == "pending":
            request_worker(record.session_id)
        return {"session_id": record.session_id, "run_id": None,
                "application_id": record.application_id, "state": "pending"}

    @app.post("/api/v1/sessions/{session_id}/turns", status_code=202)
    def submit_turn(session_id: str, values: _TurnInput, request: Request,
                    idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
        get_session(session_id, request)
        try:
            command = ledger.accept_turn(session_id, values.instruction,
                                         idempotency_key or secrets.token_urlsafe(24))
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except Conflict:
            raise HTTPException(409, "session cannot accept a turn") from None
        return {"session_id": session_id, "ordinal": command.ordinal, "state": "accepted"}

    @app.post("/api/v1/sessions/{session_id}/close", status_code=202)
    def close_session(session_id: str, request: Request,
                      idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
        get_session(session_id, request)
        try:
            ledger.accept_close(session_id, idempotency_key or secrets.token_urlsafe(24))
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except Conflict:
            raise HTTPException(409, "session cannot close") from None
        return {"session_id": session_id, "state": "closing"}

    @app.post("/api/v1/sessions/{session_id}/disconnect", status_code=200)
    def disconnect_session(session_id: str, request: Request,
                           idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
        get_session(session_id, request)
        try:
            record = ledger.disconnect_session(
                session_id, idempotency_key or secrets.token_urlsafe(24),
            )
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except Conflict:
            raise HTTPException(409, "session cannot disconnect") from None
        return _status(record)

    @app.get("/api/v1/sessions/{session_id}")
    def session_status(session_id: str, request: Request):
        record = get_session(session_id, request)
        if record.state == "pending":
            request_worker(session_id)
        return _status(record)

    @app.get("/api/v1/sessions/{session_id}/turns/{ordinal}")
    def get_turn(session_id: str, ordinal: int, request: Request):
        get_session(session_id, request)
        for event in ledger.events_after(session_id, 0):
            if event.kind == "answer_committed" and event.payload.get("ordinal") == ordinal:
                return event.payload
        raise HTTPException(404, "turn answer not found")

    @app.get("/api/v1/sessions/{session_id}/result")
    def get_result(session_id: str, request: Request):
        get_session(session_id, request)
        for event in ledger.events_after(session_id, 0):
            if event.kind == "completed":
                return event.payload["result"]
        raise HTTPException(409, "session has no final result")

    @app.get("/api/v1/sessions/{session_id}/network")
    def get_network(session_id: str, request: Request,
                    ordinal: Annotated[int, Query(ge=1, le=3)]):
        record = get_session(session_id, request)
        if record.completed_turns < ordinal:
            raise HTTPException(404, "network view not found")
        from capstone_agent.network_diagram import (
            normalize_network_diagram, normalize_network_layer,
        )

        diagrams: dict[str, dict[str, object]] = {}
        admitted: dict[int, tuple[str, ...]] = {}
        for event in ledger.events_after(session_id, 0):
            if event.kind == "answer_committed":
                step = event.payload.get("ordinal")
                refs = event.payload.get("result_refs")
                if type(step) is int and isinstance(refs, list):
                    admitted[step] = tuple(ref for ref in refs if isinstance(ref, str))
            if event.kind == "network_diagram":
                try:
                    diagram = normalize_network_diagram(event.payload.get("diagram"))
                except ValueError:
                    continue
                diagrams[diagram["ref"]] = diagram
            if event.kind == "network_layer" and event.payload.get("ordinal") == ordinal:
                raw = event.payload.get("layer")
                if not isinstance(raw, dict):
                    continue
                diagram_ref = raw.get("diagram_ref")
                if not isinstance(diagram_ref, str):
                    continue
                diagram = diagrams.get(diagram_ref)
                if diagram is None:
                    continue
                try:
                    layer = normalize_network_layer(
                        raw, diagram, ordinal, admitted_refs=admitted.get(ordinal, ()),
                    )
                except ValueError:
                    continue
                return {"schema": "capstone-network-view/2.0", "ordinal": ordinal,
                        "diagram": diagram, "layer": layer}
            if event.kind == "network_view" and event.payload.get("ordinal") == ordinal:
                return event.payload["view"]
        raise HTTPException(404, "network view not found")

    @app.get("/api/v1/sessions/{session_id}/network-story")
    def get_network_story(session_id: str, request: Request):
        record = get_session(session_id, request)
        if record.state != "completed":
            raise HTTPException(409, "network story is not ready")
        from capstone_agent.network_story import normalize_network_story

        story_event = None
        admitted: dict[int, tuple[str, ...]] = {}
        for event in ledger.events_after(session_id, 0):
            if event.kind == "answer_committed":
                ordinal = event.payload.get("ordinal")
                refs = event.payload.get("result_refs")
                if type(ordinal) is int and isinstance(refs, list):
                    admitted[ordinal] = tuple(ref for ref in refs if isinstance(ref, str))
            elif event.kind == "network_story":
                story_event = event.payload.get("story")
        if not isinstance(story_event, dict):
            raise HTTPException(404, "network story not found")
        try:
            return normalize_network_story(
                story_event, admitted_refs_by_ordinal=admitted,
            )
        except ValueError:
            raise HTTPException(502, "network story is invalid") from None

    @app.get("/api/v1/sessions/{session_id}/report")
    def get_report(session_id: str, request: Request):
        get_session(session_id, request)
        if artifacts is None:
            raise HTTPException(404, "report not found")
        try:
            report = artifacts.read_report(session_id)
        except (OSError, ValueError, KeyError):
            raise HTTPException(502, "report is unavailable") from None
        if report is None:
            raise HTTPException(404, "report not found")
        return Response(report, media_type="text/markdown; charset=utf-8")

    @app.get("/api/v1/sessions/{session_id}/evidence")
    def get_evidence(session_id: str, request: Request,
                     ref: Annotated[str, Query(min_length=1, max_length=2048)]):
        get_session(session_id, request)
        if artifacts is None:
            raise HTTPException(404, "evidence reference not found")
        try:
            value = artifacts.read_evidence(session_id, ref)
        except (OSError, ValueError, KeyError):
            raise HTTPException(502, "evidence is unavailable") from None
        if value is None:
            raise HTTPException(404, "evidence reference not found")
        return value

    @app.get("/api/v1/sessions/{session_id}/events")
    async def stream_events(session_id: str, request: Request,
                            after: Annotated[int, Query(ge=0)] = 0):
        initial = get_session(session_id, request)

        async def events():
            cursor = after
            current = initial
            idle_delay = 0.25
            last_heartbeat = asyncio.get_running_loop().time()
            while True:
                rows = await asyncio.to_thread(ledger.events_after, session_id, cursor)
                for event in rows:
                    cursor = event.sequence
                    data = json.dumps({
                        "schema": "capstone-session-event/1.0",
                        "session_id": session_id, "sequence": cursor,
                        "event": event.kind, "payload": event.payload,
                    }, ensure_ascii=False)
                    yield f"id: {cursor}\nevent: {event.kind}\ndata: {data}\n\n"
                    if event.kind in {"completed", "failed"}:
                        return
                # The event read follows this iteration's state read, so it
                # includes the terminal event if that state was terminal.
                if current is None or current.state in {"completed", "failed", "interrupted"}:
                    return
                now = asyncio.get_running_loop().time()
                if now - last_heartbeat >= 15:
                    yield ": keepalive\n\n"
                    last_heartbeat = now
                if rows:
                    idle_delay = 0.25
                await asyncio.sleep(idle_delay)
                idle_delay = min(idle_delay * 2, 2.0)
                current = await asyncio.to_thread(ledger.get_session, session_id)

        return StreamingResponse(events(), media_type="text/event-stream")

    return app
