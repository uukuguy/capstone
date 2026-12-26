"""Private, best-effort wake signal for a sleeping hosted worker."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request
from urllib.parse import urlsplit
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor, as_completed

from fastapi import FastAPI, Header, HTTPException

from .internal_http import urlopen

_IMPLEMENTATION_FAMILY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


def is_valid_implementation_family(value: object) -> bool:
    """Return True when value is a valid lower-case implementation family identifier."""
    return isinstance(value, str) and bool(_IMPLEMENTATION_FAMILY_RE.fullmatch(value))


def wake_token(operator_token: str) -> str:
    return hmac.new(operator_token.encode(), b"capstone-worker-wake-v1",
                    hashlib.sha256).hexdigest()


def _configured_clients(legacy_origin: str | None, family_origins: str,
                        operator_token: str) -> list[tuple[str, WorkerWakeClient]]:
    origins = {legacy_origin: 'worker'} if legacy_origin else {}
    for entry in family_origins.split(','):
        if not entry.strip():
            continue
        family, separator, origin = entry.partition('=')
        if not separator or not family or not origin:
            raise ValueError('CAPSTONE_FAMILY_HEALTH_URLS is invalid')
        origins[origin] = 'worker:' + family
    clients = []
    for origin, component in origins.items():
        parsed = urlsplit(origin)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.path not in {'', '/'} or parsed.query or parsed.fragment:
            raise ValueError('worker origin configuration is invalid')
        clients.append((component, WorkerWakeClient(origin, operator_token)))
    return clients


def _wake_safely(client: WorkerWakeClient, *, attempts: int = 3) -> bool:
    try:
        return client.wake(attempts=attempts)
    except (OSError, TimeoutError):
        return False


def configured_worker_preparation(legacy_origin: str | None, family_origins: str, operator_token: str):
    """Stream actual startup checks; never publish private origins or tokens."""
    clients = _configured_clients(legacy_origin, family_origins, operator_token)
    def prepare():
        if not clients:
            return
        for component, _ in clients:
            yield {'component': component, 'status': 'preparing'}
        with ThreadPoolExecutor(max_workers=len(clients)) as pool:
            pending = {pool.submit(_wake_safely, client, attempts=12): component
                       for component, client in clients}
            for future in as_completed(pending):
                yield {'component': pending[future], 'status': 'ready' if future.result() else 'failed'}
    return prepare


def configured_family_wake(legacy_origin: str | None, family_origins: str,
                           operator_token: str) -> Callable[[str], bool]:
    """Wake the worker that owns one implementation family."""
    clients = dict(_configured_clients(legacy_origin, family_origins, operator_token))

    def wake(family: str) -> bool:
        if not isinstance(family, str) or not family:
            return False
        client = clients.get('worker:' + family)
        if client is None:
            client = clients.get('worker')
        return _wake_safely(client) if client is not None else False

    return wake


def configured_worker_wake(legacy_origin: str | None, family_origins: str, operator_token: str) -> Callable[[], bool] | None:
    """Wake every worker selected by protected host configuration."""
    clients = _configured_clients(legacy_origin, family_origins, operator_token)
    if not clients:
        return None
    def wake_all() -> bool:
        results = []
        for _, client in clients:
            results.append(_wake_safely(client))
        return all(results)
    return wake_all


def configured_model_preparation(legacy_origin: str | None, family_origins: str,
                                 operator_token: str) -> Callable[[str, str], bool]:
    """Prepare only the worker owning the persisted model's selected family."""
    clients = dict(_configured_clients(legacy_origin, family_origins, operator_token))
    def prepare(thread_id: str, family: str) -> bool:
        client = clients.get('worker:' + family)
        if client is None:
            client = clients.get('worker')
        return client.prepare_model(thread_id) if client is not None else False
    return prepare


def create_wake_app(
    wake_event: threading.Event, operator_token: str,
    *, health_check: Callable[[], bool] | None = None,
    runtime_mode: str = "normal", implementation_family: str | None = None,
    resource_status: Callable[[], dict[str, int]] | None = None,
    additional_wake_events: tuple[threading.Event, ...] = (),
    input_catalog: Callable[[str], dict] | None = None,
    thread_family: Callable[[str], str] | None = None,
    prepare_model: Callable[[str], object] | None = None,
    domain_tools: object | None = None,
    allowed_families: Collection[str] | None = None,
) -> FastAPI:
    if runtime_mode not in {"normal", "m11-provider-free"}:
        raise ValueError("worker runtime identity is invalid")
    if implementation_family is not None:
        if not is_valid_implementation_family(implementation_family):
            raise ValueError("worker runtime identity is invalid")
        if allowed_families is not None and implementation_family not in allowed_families:
            raise ValueError("worker runtime identity is invalid")
    app = FastAPI(title="capstone-worker-wake", docs_url=None, redoc_url=None,
                  openapi_url=None)
    expected = "Bearer " + wake_token(operator_token)

    @app.get("/health")
    def health() -> dict[str, object]:
        if health_check is not None and not health_check():
            raise HTTPException(503, "worker scheduler unavailable")
        document: dict[str, object] = {"status": "ready", "runtime_mode": runtime_mode}
        if implementation_family is not None:
            document["implementation_family"] = implementation_family
        if resource_status is not None:
            document['thread_contexts'] = resource_status()
        return document

    @app.post("/wake", status_code=204)
    def wake(authorization: str = Header(default="")) -> None:
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, "unauthorized")
        if health_check is not None and not health_check():
            raise HTTPException(503, "worker scheduler unavailable")
        wake_event.set()
        for event in additional_wake_events:
            event.set()

    @app.get('/threads/{thread_id}/input-resources')
    def resources(thread_id: str, authorization: str = Header(default='')):
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        if input_catalog is None:
            raise HTTPException(503, 'resource catalog unavailable')
        from .thread_service import ThreadNotFound
        try:
            if thread_family is not None and thread_family(thread_id) != implementation_family:
                raise HTTPException(409, 'thread family does not match worker')
            document = input_catalog(thread_id)
            if document.get('implementation_family') != implementation_family:
                raise HTTPException(409, 'thread family does not match worker')
            return document
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
    @app.post('/prepare-model', status_code=204)
    def prepare_thread_model(body: dict[str, object], authorization: str = Header(default='')) -> None:
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        thread_id = body.get('thread_id')
        if set(body) != {'thread_id'} or not isinstance(thread_id, str) or not re.fullmatch(r'thr_[A-Za-z0-9_-]{1,120}', thread_id):
            raise HTTPException(422, 'thread preparation identity is invalid')
        if prepare_model is None or (health_check is not None and not health_check()):
            raise HTTPException(503, 'model preparation unavailable')
        try:
            prepare_model(thread_id)
        except Exception:
            raise HTTPException(503, 'model preparation incomplete') from None

    @app.get('/domain-tools/catalog')
    def domain_catalog(profile_id: str, profile_version: str, authorization: str = Header(default='')):
        catalog = getattr(domain_tools, 'catalog', None)
        if not callable(catalog):
            raise HTTPException(404, 'domain tools are not published by this worker')
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        try:
            return catalog(profile_id, profile_version)
        except KeyError:
            raise HTTPException(404, 'domain pack is not published by this worker') from None

    @app.post('/domain-tools/invoke')
    def domain_invoke(body: dict, authorization: str = Header(default='')):
        invoke = getattr(domain_tools, 'invoke', None)
        if not callable(invoke):
            raise HTTPException(404, 'domain tools are not published by this worker')
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        fields = set(body) if isinstance(body, dict) else set()
        if (not isinstance(body, dict) or not fields <= {'task_id', 'call_id', 'name', 'arguments', 'management', 'thread_context'}
                or not {'task_id', 'call_id', 'name', 'arguments'} <= fields
                or not isinstance(body.get('call_id'), str) or not body['call_id']):
            raise HTTPException(422, 'domain tool call is invalid')
        if 'thread_context' in body:
            tc = body['thread_context']
            if (not isinstance(tc, dict) or not tc or not set(tc) <= {'thread_id', 'workspace_name'}
                    or any(not isinstance(v, str) or not v.strip() or len(v) > 256 for v in tc.values())):
                raise HTTPException(422, 'domain tool call is invalid')
            body = {**body, 'thread_context': {k: v.strip() for k, v in tc.items()}}
        if 'management' in body:
            from .structural_context import checked_management
            try:
                body = {**body, 'management': checked_management(body['management'])}
            except ValueError:
                raise HTTPException(422, 'domain tool call is invalid') from None
        try:
            return invoke(body)
        except KeyError:
            raise HTTPException(404, 'domain tool is not published') from None
        except ValueError:
            raise HTTPException(422, 'domain tool call is invalid') from None

    @app.post('/domain-tools/task-diagram')
    def task_diagram(body: dict, authorization: str = Header(default='')):
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        focused = body.get('focused', False)
        project = getattr(domain_tools, 'project_task_view' if focused else 'project_task_diagram', None)
        if not callable(project):
            raise HTTPException(404, 'task diagram unavailable')
        from .structural_context import checked_authority_references, checked_management
        from .network_diagram import normalize_network_diagram, normalize_network_projection
        try:
            if (type(focused) is not bool or set(body) - {'focused', 'tool_calls'} != {'management', 'references'} or not isinstance(body['references'], list)
                    or not 0 < len(body['references']) <= 64):
                raise ValueError('invalid diagram request')
            tool_calls = body.get('tool_calls', [])
            if (not isinstance(tool_calls, list) or len(tool_calls) > 32 or any(
                    not isinstance(call, dict) or set(call) != {'name', 'arguments'}
                    or not isinstance(call['name'], str) or len(call['name']) > 256
                    or not isinstance(call['arguments'], dict) for call in tool_calls)):
                raise ValueError('invalid saved diagram tool calls')
            checked = {'management': checked_management(body['management']), 'tool_calls': tool_calls,
                       'references': [checked_authority_references(item) for item in body['references']]}
        except (KeyError, TypeError, ValueError):
            raise HTTPException(422, 'invalid diagram request') from None
        try:
            projection = project(checked)
            if focused:
                refs = tuple(ref for receipt in checked['references']
                             for key in ('result_refs', 'evidence_refs') for ref in receipt[key])
                return normalize_network_projection(projection, admitted_refs=refs)
            return normalize_network_diagram(projection)
        except Exception:
            raise HTTPException(404, 'task diagram unavailable') from None

    @app.post('/domain-tools/recover')
    def domain_recover(body: dict, authorization: str = Header(default='')):
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, 'unauthorized')
        recover = getattr(domain_tools, 'recover', None)
        if not callable(recover):
            raise HTTPException(404, 'legacy recovery is not published by this worker')
        from .tool_execution_receipt import checked_execution_receipt
        receipt = checked_execution_receipt(body, task_id=body.get('task_id'), call_id=body.get('call_id'))
        if receipt is None or [event['phase'] for event in receipt['events']] != [
                'submitted', 'queued', 'acquired', 'execution_started', 'execution_ended', 'released']:
            raise HTTPException(422, 'legacy execution receipt is invalid')
        try:
            return recover(receipt)
        except ValueError:
            raise HTTPException(404, 'legacy authority content is unavailable') from None

    return app


class WorkerWakeClient:
    def __init__(self, base_url: str, operator_token: str):
        self.url = base_url.rstrip("/") + "/wake"
        self.authorization = "Bearer " + wake_token(operator_token)

    def prepare_model(self, thread_id: str) -> bool:
        request = Request(self.url.removesuffix('/wake') + '/prepare-model',
            data=json.dumps({'thread_id': thread_id}).encode(), method='POST',
            headers={'Authorization': self.authorization, 'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=30) as response:
                return response.status == 204
        except (HTTPError, URLError, TimeoutError):
            return False

    def wake(self, *, attempts: int = 3, backoff_seconds: float = 0.5) -> bool:
        if attempts < 1 or backoff_seconds < 0:
            raise ValueError("wake retry settings are invalid")
        for attempt in range(attempts):
            request = Request(self.url, data=b"", method="POST",
                              headers={"Authorization": self.authorization})
            try:
                with urlopen(request, timeout=3) as response:
                    if response.status == 204:
                        return True
                    if response.status not in {502, 503, 504}:
                        return False
            except HTTPError as exc:
                if exc.code not in {502, 503, 504}:
                    return False
            except (URLError, TimeoutError, OSError):
                pass
            if attempt + 1 < attempts:
                time.sleep(backoff_seconds * (attempt + 1))
        return False
