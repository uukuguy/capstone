"""Headless, interactive, and local-service entry points for Capstone."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import socket
import sys
import time
from pathlib import Path
from typing import Any, TextIO

from capstone_agent.registry import build_registry
from capstone_agent.progress import summarize_answer
from capstone_agent.server import create_app
from capstone_agent.case_service import CaseExecutionService
from capstone_agent.session import WorkerRegistry, WorkerSession
from capstone_agent.thread_application import ThreadApplicationAssembly
from capstone_agent.thread_service import ThreadCreator, ThreadModelCatalog
from capstone_agent.thread_startup_timing import record_thread_startup
from capstone_agent.thread_worker import RuntimeFactory, serve_thread_attempts


REQUEST_SCHEMA = "capstone-client-request/1.0"
RESULT_SCHEMA = "capstone-client-result/1.0"
_REQUEST_FIELDS = frozenset({
    "schema", "application_id", "mode", "case_id", "instructions", "provider", "model",
})


def _request(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema") != REQUEST_SCHEMA or set(document) - _REQUEST_FIELDS:
        raise ValueError("client request schema is invalid")
    application_id = document.get("application_id")
    instructions = document.get("instructions")
    if not isinstance(application_id, str) or not application_id:
        raise ValueError("application ID is invalid")
    if not isinstance(instructions, list) or not instructions or any(
        not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value
        for value in instructions
    ):
        raise ValueError("instructions must be an ordered list of single-line text")
    return document


def _run(request_path: Path, registry: WorkerRegistry, output: TextIO, errors: TextIO) -> None:
    values = _request(request_path)
    application_id = values["application_id"]
    spec = registry.resolve(application_id)
    started_at = time.monotonic()
    with WorkerSession(
        spec, mode=values.get("mode", "provider"),
        case_id=values.get("case_id"), provider=values.get("provider"),
        model=values.get("model"),
        on_event=lambda event: _print_progress(event, errors, started_at),
    ) as session:
        print(f"Capstone run {session.run_id} started", file=errors, flush=True)
        for ordinal, instruction in enumerate(values["instructions"], start=1):
            print(f"开始第 {ordinal} 步：{instruction}", file=errors, flush=True)
            answer = session.submit_and_wait(instruction)
            print(
                f"Turn {ordinal}: {summarize_answer(answer.payload['answer_output'], has_references=bool(answer.payload.get('result_refs') or answer.payload.get('evidence_refs')))}",
                file=errors,
                flush=True,
            )
        completed = session.close()
        report_path = completed.payload.get("report_path")
        result = completed.payload["result"]
        if isinstance(result, str):
            result = json.loads(result)
        if output.isatty():
            print(f"运行完成：{session.run_id}（已完成 {len(values['instructions'])} 题）",
                  file=output, flush=True)
        else:
            print(json.dumps({
                "schema": RESULT_SCHEMA, "application_id": application_id,
                "run_id": session.run_id, "status": "completed", "result": result,
            }, ensure_ascii=False), file=output, flush=True)
        if isinstance(report_path, str) and report_path:
            print(f"报告文件：{report_path}", file=errors, flush=True)


def _chat(
    application_id: str, mode: str, case_id: str | None,
    provider: str | None, model: str | None, registry: WorkerRegistry,
    source: TextIO, output: TextIO, errors: TextIO,
) -> None:
    started_at = time.monotonic()
    with WorkerSession(
        registry.resolve(application_id), mode=mode, case_id=case_id,
        provider=provider, model=model,
        on_event=lambda event: _print_progress(event, errors, started_at),
    ) as session:
        print(f"Capstone session {session.run_id} ready; /exit ends this run.",
              file=errors, flush=True)
        while True:
            print("capstone> ", end="", file=errors, flush=True)
            instruction = source.readline()
            if not instruction or instruction.strip() == "/exit":
                break
            if not instruction.strip():
                continue
            answer = session.submit_and_wait(instruction.rstrip("\r\n"))
            print(answer.payload["answer_output"], file=output, flush=True)
            result_count = len(answer.payload.get("result_refs", []))
            evidence_count = len(answer.payload.get("evidence_refs", []))
            if result_count or evidence_count:
                print(f"引用：结果 {result_count} 项、证据 {evidence_count} 项；详见报告",
                      file=output, flush=True)
        completed = session.close()
        report_path = completed.payload.get("report_path")
        print(f"Capstone run {session.run_id} completed.", file=errors, flush=True)
        if isinstance(report_path, str) and report_path:
            print(f"报告文件：{report_path}", file=errors, flush=True)


def _print_progress(event: object, errors: TextIO, started_at: float) -> None:
    if getattr(event, "kind", None) != "progress":
        return
    payload = getattr(event, "payload", {})
    message = payload.get("message") if isinstance(payload, dict) else None
    if isinstance(message, str) and message:
        print(f"[{time.monotonic() - started_at:6.1f}s] {message}", file=errors, flush=True)


def _operator_token(root: Path) -> str:
    directory = root / ".capstone-agent" / "auth"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / "server.token"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError("operator token file permissions are unsafe") from None
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(token + "\n")
    return token


def _read_operator_token(path: Path) -> str:
    """Read an operator token from ignored local auth state without exposing it."""

    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("operator token file permissions are unsafe")
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise ValueError("operator token file is empty")
    return token


def main(
    argv: list[str] | None = None, *, registry: WorkerRegistry | None = None,
    input_stream: TextIO | None = None, output_stream: TextIO | None = None,
    error_stream: TextIO | None = None,
    thread_catalog: ThreadModelCatalog | None = None,
    thread_runtime_factory: RuntimeFactory | None = None,
    thread_application: ThreadApplicationAssembly | None = None,
    thread_case_service: CaseExecutionService | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    headless = commands.add_parser("run", help="Execute an ordered JSON request")
    headless.add_argument("--request", type=Path, required=True)
    chat = commands.add_parser("chat", help="Submit turns in one interactive run")
    chat.add_argument("--application", required=True)
    chat.add_argument("--mode", choices=("provider", "scripted-demo"), default="provider")
    chat.add_argument("--case")
    chat.add_argument("--provider")
    chat.add_argument("--model")
    tui = commands.add_parser("tui", help="Open the Textual Thread workspace")
    tui.add_argument("--api-origin", default=os.environ.get("CAPSTONE_API_ORIGIN", "http://127.0.0.1:8767"))
    tui.add_argument("--operator-token-file", type=Path)
    tui.add_argument("--model-id")
    serve = commands.add_parser("serve", help="Start the local HTTP/SSE service")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8766)
    commands.add_parser("serve-hosted", help="Start the portable PostgreSQL-backed API")
    commands.add_parser("work-hosted", help="Run registered sessions from the command ledger")
    for name in ("auth-import-pi", "auth-login"):
        auth = commands.add_parser(name, help="Configure project-local Pi authentication")
        auth.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    selected_registry = registry or build_registry()
    source = input_stream or sys.stdin
    output = output_stream or sys.stdout
    errors = error_stream or sys.stderr
    try:
        if thread_application is not None:
            if thread_catalog is not None or thread_runtime_factory is not None:
                raise ValueError(
                    "thread_application cannot be combined with individual Thread bindings",
                )
            thread_catalog = thread_application.catalog
            thread_runtime_factory = thread_application.runtime_factory
            if thread_case_service is None:
                candidate = getattr(thread_application, "case_service", None)
                if isinstance(candidate, CaseExecutionService):
                    thread_case_service = candidate
        if args.command in {"auth-import-pi", "auth-login"}:
            from capstone_agent.auth_commands import execute_auth
            print(json.dumps(execute_auth(args.command, args.root)), file=output)
        elif args.command == "run":
            _run(args.request, selected_registry, output, errors)
        elif args.command == "chat":
            _chat(args.application, args.mode, args.case, args.provider, args.model,
                  selected_registry, source, output, errors)
        elif args.command == "tui":
            from capstone_agent.thread_http import HttpThreadSession
            from capstone_agent.thread_tui import run_tui_session

            root = Path(__file__).resolve().parents[4]
            token_path = args.operator_token_file or root / ".capstone-agent" / "auth" / "server.token"
            with HttpThreadSession(args.api_origin, _read_operator_token(token_path)) as session:
                snapshot = session.create(args.model_id)
                catalog = session.catalog()
                model_options = tuple(
                    (entry.model_id, entry.display_name, entry.available, entry.unavailable_reason)
                    for entry in catalog.models
                )
                active_model_id = snapshot.professional_context.model_id
                if not any(model_id == active_model_id for model_id, *_ in model_options):
                    model_options = (*model_options, (active_model_id, active_model_id))
                run_tui_session(
                    session,
                    model_options=model_options,
                )
        elif args.command == "serve":
            if args.host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("server must bind to loopback")
            import uvicorn

            root = Path(__file__).resolve().parents[4]
            token = _operator_token(root)
            print(f"Capstone local token: {root / '.capstone-agent/auth/server.token'}",
                  file=errors, flush=True)
            uvicorn.run(create_app(selected_registry, operator_token=token),
                        host=args.host, port=args.port, log_config=None, access_log=False)
        else:
            from capstone_agent.host_api import create_host_app
            from capstone_agent.host_worker import serve_forever
            from capstone_agent.hosting import build_artifacts, load_host_settings
            from capstone_agent.ledger import Ledger
            from capstone_agent.thread_service import PostgresThreadService
            from capstone_agent.worker_wake import configured_worker_wake, configured_worker_preparation, configured_model_preparation, create_wake_app
            from capstone_agent.hosted_validation import build_validation_status, validation_mode

            settings = load_host_settings(os.environ)
            runtime_mode = validation_mode(os.environ)
            executor_node_id = settings.executor_node_id or re.sub(
                r"[^A-Za-z0-9._-]", "-", f"{settings.execution_lane}-{socket.gethostname()}"
            )[:64]
            ledger = Ledger(settings.database_url)
            ledger.initialize()
            artifacts = build_artifacts(settings, ledger)
            thread_service = PostgresThreadService(
                settings.database_url,
                execution_lane=settings.execution_lane,
                executor_node_id=executor_node_id,
            )
            thread_service.initialize()
            thread_service.set_material_store(artifacts.store)
            from .product_index_host import configured_product_indexes, serve_product_indexes
            product_indexes = configured_product_indexes(os.environ, thread_service, artifacts.store)
            native_executor = None
            if args.command == 'serve-hosted' and os.environ.get('CAPSTONE_GENERAL_EXECUTOR_ORIGIN'):
                from .general_executor_composition import configured_general_executor
                native_executor = configured_general_executor(os.environ)
                if native_executor is not None:
                    thread_service.set_native_executor(native_executor)
            if thread_application is not None:
                # Workers need the same application-owned catalog context as
                # the API so a family-specific runtime can answer cross-family
                # availability questions without gaining another Authority.
                thread_application.thread_creator(thread_service)
            if args.command == "serve-hosted":
                import uvicorn
                if thread_application is not None and thread_application.resource_profiles is None:
                    from .thread_input_catalog import RemoteResourceCatalog, catalog_provider
                    remote_resources = RemoteResourceCatalog(os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''), settings.operator_token)
                    thread_service.set_input_catalog_provider(catalog_provider(thread_service,
                        lambda snapshot: (thread_service.native_resource_profiles()
                            if snapshot.active_model_context is None else remote_resources(snapshot)),
                        family_available=thread_service.is_family_available))

                wake_worker = configured_worker_wake(settings.worker_wake_url,
                    os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''), settings.operator_token)

                app = create_host_app(
                    ledger, selected_registry, operator_token=settings.operator_token,
                    allowed_hosts=set(settings.allowed_hosts),
                    allowed_origins=set(settings.allowed_origins),
                    public_demo=settings.public_demo,
                    thread_open_access=settings.thread_open_access,
                    public_provider=settings.public_provider,
                    public_model=settings.public_model,
                    artifacts=artifacts,
                    wake_worker=wake_worker,
                    prepare_model=configured_model_preparation(settings.worker_wake_url,
                        os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''), settings.operator_token),
                    prepare_workers=configured_worker_preparation(settings.worker_wake_url,
                        os.environ.get('CAPSTONE_FAMILY_HEALTH_URLS', ''), settings.operator_token),
                    validation_status=build_validation_status(os.environ),
                    thread_service=thread_service,
                    native_artifact_executor=native_executor,
                    product_index_service=product_indexes,
                    execution_lane=settings.execution_lane,
                    companion_lanes=settings.companion_lanes,
                    auth_mode=settings.auth_mode,
                    auth_bootstrap_secret=settings.auth_bootstrap_secret,
                    auth_cookie_secure=settings.auth_cookie_secure,
                    auth_session_ttl_seconds=settings.auth_session_ttl_seconds,
                    auth_session_cookie_name=settings.auth_session_cookie_name,
                    sso_trusted_proxy=settings.sso_trusted_proxy,
                    sso_user_header=settings.sso_user_header,
                    sso_display_name_header=settings.sso_display_name_header,
                    sso_proxy_secret=settings.sso_proxy_secret,
                    auth_seamless_workspace_users=dict(settings.auth_seamless_workspace_users),
                    thread_creator=(
                        thread_application.thread_creator(thread_service)
                        if thread_application is not None
                        else (
                            ThreadCreator(thread_service, thread_catalog)
                            if thread_catalog is not None else None
                        )
                    ),
                )
                uvicorn.run(app, host=settings.bind_host, port=settings.port,
                            log_config=None, access_log=False)
            else:
                thread_stop = None
                thread_wake = None
                thread_scheduler = None
                import threading
                index_stop = threading.Event()
                index_scheduler = None
                if product_indexes is not None:
                    index_scheduler = threading.Thread(target=serve_product_indexes,
                        args=(product_indexes,), kwargs={'stop_event': index_stop},
                        name='capstone-product-index-worker', daemon=True)
                    index_scheduler.start()
                if thread_runtime_factory is not None:
                    import threading

                    thread_stop = threading.Event()
                    thread_wake = threading.Event() if settings.worker_wake_url else None
                    thread_scheduler = threading.Thread(
                        target=serve_thread_attempts,
                        args=(thread_service, thread_runtime_factory),
                        kwargs={
                            "stop_event": thread_stop,
                            "wake_event": thread_wake,
                            "case_service": thread_case_service,
                            "implementation_family": settings.thread_family,
                            "turn_router": (
                                thread_application.turn_router_for_worker()
                                if thread_application is not None else None
                            ),
                        },
                        name="capstone-thread-worker", daemon=True,
                    )
                    thread_scheduler.start()
                if settings.worker_wake_url:
                    import threading
                    import uvicorn

                    wake_event = threading.Event()
                    stop_event = threading.Event()
                    scheduler = threading.Thread(
                        target=serve_forever,
                        args=(ledger, selected_registry, artifacts),
                        kwargs={"idle_seconds": settings.session_idle_seconds,
                                "max_sessions": settings.worker_max_sessions,
                                "stop_event": stop_event, "wake_event": wake_event},
                        name="capstone-worker-scheduler", daemon=True,
                    )
                    scheduler.start()
                    def prepare_thread_model(thread_id: str) -> None:
                        started = time.perf_counter()
                        snapshot = thread_service.snapshot(thread_id)
                        if snapshot.run.state != 'open' or thread_service.is_archived(thread_id):
                            raise RuntimeError('thread is not open')
                        if settings.thread_family is not None and snapshot.professional_context.implementation_family != settings.thread_family:
                            raise RuntimeError('model family does not match worker')
                        record_thread_startup(thread_id, 'model_snapshot', started)
                        prepare = getattr(thread_runtime_factory, 'prepare_model', None)
                        if not callable(prepare):
                            raise RuntimeError('model preparation is not registered')
                        started = time.perf_counter()
                        try:
                            prepare(snapshot)
                        finally:
                            record_thread_startup(thread_id, 'model_capabilities', started)
                    try:
                        uvicorn.run(
                            create_wake_app(
                                wake_event, settings.operator_token,
                                additional_wake_events=(thread_wake,) if thread_wake is not None else (),
                                runtime_mode=runtime_mode,
                                implementation_family=settings.thread_family,
                                input_catalog=thread_service.input_catalog,
                                thread_family=lambda thread_id: thread_service.snapshot(thread_id).professional_context.implementation_family,
                                prepare_model=prepare_thread_model,
                                domain_tools=getattr(thread_application, 'domain_tool_service', None),
                                resource_status=(thread_application.capability_context_owner.resource_counts
                                    if thread_application is not None and thread_application.capability_context_owner is not None else None),
                                health_check=lambda: scheduler.is_alive()
                                and (index_scheduler is None or index_scheduler.is_alive())
                                and (thread_scheduler is None or thread_scheduler.is_alive()),
                            ),
                            host=settings.bind_host, port=settings.port,
                            log_config=None, access_log=False,
                        )
                    finally:
                        index_stop.set()
                        if index_scheduler is not None:
                            index_scheduler.join(timeout=3)
                        stop_event.set()
                        wake_event.set()
                        scheduler.join(timeout=3)
                        if thread_stop is not None:
                            thread_stop.set()
                            if thread_wake is not None:
                                thread_wake.set()
                            if thread_scheduler is not None:
                                thread_scheduler.join(timeout=3)
                else:
                    try:
                        serve_forever(ledger, selected_registry, artifacts,
                                      idle_seconds=settings.session_idle_seconds,
                                      max_sessions=settings.worker_max_sessions)
                    finally:
                        index_stop.set()
                        if index_scheduler is not None:
                            index_scheduler.join(timeout=3)
                        if thread_stop is not None:
                            thread_stop.set()
                            if thread_scheduler is not None:
                                thread_scheduler.join(timeout=3)
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"capstone-agent error: {type(exc).__name__}", file=errors, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
