"""Task-bound Provider relay permits and whole-exchange cancellation."""
import asyncio
from dataclasses import dataclass, field
import math
import json
import logging
import re
import secrets
import socket
from threading import Condition, Event, RLock, Thread
import time

import httpx
from .bounded_http_loop import write_http
from .native_timing import NativeTiming

_LOG = logging.getLogger(__name__)


def model_transport_timeout(policy=None):
    """Network silence budget; progressing streams retain the task deadline."""
    import os
    if policy is None:
        from pathlib import Path
        candidates = [Path('/opt/general/config/model-transport.json')]
        candidates.extend(root / 'configs/runtime/general-pi/model-transport.json'
                          for root in Path(__file__).resolve().parents)
        path = next((path for path in candidates if path.is_file()), None)
        if path is None:
            raise ValueError('Model transport policy is not installed')
        policy = json.loads(path.read_text())
        override = os.environ.get('CAPSTONE_MODEL_READ_IDLE_SECONDS')
        if override is not None and override.strip():
            try:
                value = float(override)
            except ValueError:
                raise ValueError('Invalid model transport policy') from None
            policy = {**policy, 'read_idle_seconds': value}
    fields = {'connect_seconds', 'read_idle_seconds', 'write_seconds', 'pool_seconds'}
    if (not isinstance(policy, dict) or set(policy) != fields | {'schema'}
            or policy['schema'] != 'capstone-model-transport/1'
            or any(type(policy[key]) not in (int, float) or not math.isfinite(policy[key])
                   or not 0 < policy[key] <= 3600 for key in fields)):
        raise ValueError('Invalid model transport policy')
    return httpx.Timeout(connect=policy['connect_seconds'], read=policy['read_idle_seconds'],
                         write=policy['write_seconds'], pool=policy['pool_seconds'])

from .application_capacity import limits, current_capacity, CapacityExceeded


_NORMAL_FINISH_REASONS = frozenset({'stop', 'end', 'tool_calls', 'function_call', 'length'})
_SAFE_FINISH_REASON = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,47}$')
_SAFE_ERROR_TOKEN = re.compile(r'^[A-Za-z][A-Za-z0-9_.-]{0,47}$')


class StreamDiagnostics:
    """Read protocol endings, never retain model text or tool arguments."""
    def __init__(self, on_semantic=None):
        self.pending = b''
        self.dropping = False
        self.done = False
        self.finish_reason = None
        self.has_output = False
        self.error_type: str | None = None
        self.on_semantic = on_semantic
        self.semantic = set()

    def feed(self, chunk):
        data = self.pending + chunk
        self.pending = b''
        lines = data.split(b'\n')
        for line in lines[:-1]:
            if self.dropping:
                self.dropping = False
                continue
            if len(line) > 131072 or not line.startswith(b'data:'):
                continue
            value = line[5:].strip()
            if value == b'[DONE]':
                self.done = True
                continue
            try:
                document = json.loads(value)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(document, dict):
                continue
            if 'error' in document and document['error'] is not None:
                error_obj = document['error']
                token = None
                if isinstance(error_obj, dict):
                    for key in ('type', 'code'):
                        candidate = error_obj.get(key)
                        if isinstance(candidate, str) and _SAFE_ERROR_TOKEN.fullmatch(candidate):
                            token = candidate
                            break
                self.error_type = token or 'provider_error'
            for choice in document.get('choices', []) if isinstance(document.get('choices'), list) else []:
                delta = choice.get('delta') if isinstance(choice, dict) else None
                if isinstance(delta, dict):
                    if (any(isinstance(delta.get(key), str) and bool(delta[key])
                            for key in ('content', 'reasoning', 'reasoning_content', 'reasoning_text'))
                            or (isinstance(delta.get('tool_calls'), list) and bool(delta['tool_calls']))
                            or (isinstance(delta.get('function_call'), dict) and bool(delta['function_call']))):
                        self.has_output = True
                    if self.on_semantic is not None:
                        for phase, fields in (('first_thinking', ('reasoning', 'reasoning_content', 'reasoning_text')),
                                              ('first_text', ('content',))):
                            if phase not in self.semantic and any(isinstance(delta.get(key), str) and delta[key].strip() for key in fields):
                                self.semantic.add(phase)
                                self.on_semantic(phase)
                reason = choice.get('finish_reason') if isinstance(choice, dict) else None
                if isinstance(reason, str) and reason:
                    if reason in {'stop', 'end', 'tool_calls', 'function_call', 'length', 'network_error', 'content_filter'}:
                        self.finish_reason = reason
                    elif _SAFE_FINISH_REASON.fullmatch(reason):
                        self.finish_reason = reason.lower()
                    else:
                        self.finish_reason = 'unknown'
        tail = lines[-1]
        if len(tail) > 131072:
            self.dropping = True
        elif not self.dropping:
            self.pending = tail

    def summary(self):
        data = {'stream_done': self.done, 'finish_reason': self.finish_reason}
        if self.error_type is not None:
            data['stream_error_type'] = self.error_type
        if self.done and self.finish_reason is None and not self.has_output and self.error_type is None:
            data['stream_empty'] = True
        return data

    def failure_code(self):
        if self.error_type is not None:
            return 'stream_provider_error'
        if self.finish_reason == 'network_error':
            return 'stream_network_error'
        if self.finish_reason == 'content_filter':
            return 'stream_content_filtered'
        if self.finish_reason == 'abort':
            return 'stream_aborted'
        if self.finish_reason is not None and self.finish_reason not in _NORMAL_FINISH_REASONS:
            return 'stream_error_finish'
        if not self.done and self.finish_reason is None:
            return 'stream_incomplete'
        if self.done and self.finish_reason is None and not self.has_output:
            return 'stream_empty'
        return None


@dataclass(eq=False)
class RelayLease:
    task_id: str
    grant: str
    deadline: float
    downstream: socket.socket
    channel: str = 'provider'
    local_slot: int | None = None
    cancelled: Event = field(default_factory=Event)
    released: Event = field(default_factory=Event)
    loop: asyncio.AbstractEventLoop | None = None
    task: asyncio.Task | None = None
    provider_observed: bool = False
    provider_failure: str | None = None
    provider_detail: dict[str, object] | None = None
    timing: NativeTiming | None = None

    def abort(self):
        self.cancelled.set()
        try:
            self.downstream.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        if self.loop is not None and self.task is not None:
            try:
                self.loop.call_soon_threadsafe(self.task.cancel)
            except RuntimeError:
                pass


class ProviderRelay:
    def __init__(self, *, max_requests=None, per_task=None, gateway_requests=None, gateway_per_task=None):
        max_requests = limits.provider_relay_requests if max_requests is None else max_requests
        per_task = limits.provider_relay_task_requests if per_task is None else per_task
        if max_requests < 1 or per_task < 1:
            raise ValueError('Provider relay limits are invalid')
        self.max_requests, self.per_task = max_requests, per_task
        self.gateway_requests = limits.gateway_relay_requests if gateway_requests is None else gateway_requests
        self.gateway_per_task = limits.gateway_relay_task_requests if gateway_per_task is None else gateway_per_task
        if self.gateway_requests < 1 or self.gateway_per_task < 1:
            raise ValueError('Gateway relay concurrency is invalid')
        self.grants: dict[str, str] = {}
        self.deadlines: dict[str, float] = {}
        self.active: set[RelayLease] = set()
        self.provider_failures: dict[str, str] = {}
        self.provider_details: dict[str, dict[str, object]] = {}
        self.timings = {}
        self.lock = RLock()
        self.available = Condition(self.lock)
        self._watching = False

    def _watch_leases(self):
        while True:
            with self.available:
                leases = [lease for lease in self.active if not lease.cancelled.is_set() and not lease.released.is_set()]
                if not leases:
                    self._watching = False
                    return
                now = time.monotonic()
                expired = [lease for lease in leases if lease.deadline <= now
                           or self.grants.get(lease.task_id) != lease.grant]
                if not expired:
                    self.available.wait(timeout=min(lease.deadline for lease in leases) - now)
                    continue
            for lease in expired:
                if not lease.released.is_set():
                    lease.abort()

    def register(self, task_id, grant, deadline, *, timing=None):
        if not grant or not math.isfinite(deadline) or deadline <= time.monotonic():
            raise ValueError('Provider relay grant is invalid')
        with self.lock:
            self.grants[task_id], self.deadlines[task_id] = grant, deadline
            if timing is not None:
                self.timings[task_id] = timing
            self.provider_failures.pop(task_id, None)
            self.provider_details.pop(task_id, None)
            self.available.notify_all()

    def acquire(self, task_id, grant, downstream, *, channel='provider', wait=True, local_slot=None):
        if channel not in {'provider', 'gateway'}:
            raise ValueError('Unknown relay channel')
        with self.available:
            while True:
                accepted = self.grants.get(task_id)
                deadline = self.deadlines.get(task_id, 0)
                if not accepted or not secrets.compare_digest(accepted, grant) or deadline <= time.monotonic():
                    raise PermissionError('Provider relay grant is unavailable')
                active = [item for item in self.active if item.channel == channel]
                maximum, per_task = ((self.max_requests, self.per_task) if channel == 'provider'
                                    else (self.gateway_requests, self.gateway_per_task))
                blocked = next(((dimension, actual, bound) for dimension, actual, bound in (
                    (f'{channel}_relay_requests', len(active) + 1, maximum),
                    (f'{channel}_relay_task_requests', sum(item.task_id == task_id for item in active) + 1, per_task),
                    (f'{channel}_relay_requests',
                     sum(local_slot is not None and item.local_slot == local_slot for item in active) + 1, 1),
                ) if actual > bound), None)
                if blocked is None:
                    break
                if not wait:
                    raise CapacityExceeded(*blocked, 'relay_admission', mode=current_capacity().mode)
                # This is resource scheduling, including in debug mode. The
                # task grant/deadline stays authoritative while it waits.
                self.available.wait(timeout=max(0, deadline-time.monotonic()))
            lease = RelayLease(task_id, grant, deadline, downstream, channel=channel, local_slot=local_slot)
            lease.timing = self.timings.get(task_id)
            self.active.add(lease)
            if not self._watching:
                self._watching = True
                try:
                    Thread(target=self._watch_leases, daemon=True).start()
                except RuntimeError:
                    self._watching = False
                    self.active.remove(lease)
                    raise
            self.available.notify_all()
        return lease

    def release(self, lease):
        lease.released.set()
        with self.lock:
            self.active.discard(lease)
            if lease.provider_observed and lease.task_id in self.grants:
                if lease.provider_failure:
                    self.provider_failures[lease.task_id] = lease.provider_failure
                else:
                    self.provider_failures.pop(lease.task_id, None)
                if lease.provider_detail:
                    self.provider_details[lease.task_id] = dict(lease.provider_detail)
                else:
                    self.provider_details.pop(lease.task_id, None)
            self.available.notify_all()

    def failure_reason(self, task_id):
        with self.lock:
            return self.provider_failures.get(task_id)

    def failure_detail(self, task_id):
        with self.lock:
            detail = self.provider_details.get(task_id)
            return dict(detail) if detail is not None else None

    def revoke(self, task_id):
        with self.lock:
            self.grants.pop(task_id, None)
            self.deadlines.pop(task_id, None)
            self.provider_failures.pop(task_id, None)
            self.provider_details.pop(task_id, None)
            timing = self.timings.pop(task_id, None)
            leases = [item for item in self.active if item.task_id == task_id]
            self.available.notify_all()
        for lease in leases:
            lease.abort()
        if timing is not None:
            timing.close()


def llama_chat_request(document: dict, output_limit: int) -> dict:
    """Keep the prompt and tool order while adapting the llama-server wire request."""
    request = dict(document)
    requested = request.pop('max_completion_tokens', None)
    requested = request.get('max_tokens', requested)
    request['max_tokens'] = min(requested, output_limit) if type(requested) is int and requested > 0 else output_limit
    request.pop('reasoning_effort', None)
    thinking_fields = {'reasoning_content', 'reasoning', 'reasoning_text', 'reasoning_details'}
    messages = request.get('messages')
    if not isinstance(messages, list) or any(not isinstance(message, dict) for message in messages):
        raise ValueError('Invalid chat messages')
    request['messages'] = [
        {key: value for key, value in message.items() if key not in thinking_fields}
        if message.get('role') == 'assistant' else message
        for message in messages
    ]
    return request


def _request_counts(body):
    """Return sizes only; parsed request fields do not outlive this call."""
    counts = {'request_bytes': len(body)}
    try:
        document = json.loads(body)
        if isinstance(document, dict):
            size = lambda value: len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
            tools = document.get('tools', [])
            if isinstance(tools, list):
                counts.update(tools_count=len(tools), tools_schema_bytes=size(tools))
            messages = document.get('messages', [])
            if isinstance(messages, list):
                system = [item for item in messages if isinstance(item, dict) and item.get('role') in {'system', 'developer'}]
                other = [item for item in messages if not isinstance(item, dict) or item.get('role') not in {'system', 'developer'}]
                counts.update(system_message_bytes=size(system), other_messages_bytes=size(other))
    except (ValueError, UnicodeError, RecursionError):
        pass  # A diagnostic parser cannot alter relay admission.
    return counts


async def forward_provider(handler, lease: RelayLease, upstream: str, body: bytes, key: str):
    """Cancellation closes the httpx stream even while headers are incomplete."""
    lease.loop, lease.task = asyncio.get_running_loop(), asyncio.current_task()
    lease.provider_observed = True
    if lease.cancelled.is_set():
        raise asyncio.CancelledError()
    started, total, status = time.monotonic(), 0, None
    # Keep every first-response phase in the same exchange, even if it has no text.
    timing = lease.timing
    first_exchange = timing is not None and timing.mark('provider_request_started',
        counts=lambda: _request_counts(body))
    mark = timing.mark if timing is not None and first_exchange else lambda phase: None
    stream, diagnostics, failure = False, StreamDiagnostics(on_semantic=mark), None
    try:
        async with httpx.AsyncClient(timeout=model_transport_timeout(), trust_env=False) as client, client.stream(
            'POST', upstream.rstrip('/') + '/chat/completions', content=body,
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key}) as response:
            status = response.status_code
            mark('provider_headers')
            stream = response.headers.get('Content-Type', '').split(';')[0].strip() == 'text/event-stream'
            if lease.cancelled.is_set():
                raise asyncio.CancelledError()
            def headers():
                handler.send_response(response.status_code)
                handler.send_header('Content-Type', response.headers.get('Content-Type', 'application/json'))
                handler.send_header('Connection', 'close')
                handler.end_headers()
                handler.close_connection = True
            await write_http(headers)
            async for chunk in response.aiter_bytes():
                if lease.cancelled.is_set() or time.monotonic() >= lease.deadline:
                    raise asyncio.CancelledError()
                total += len(chunk)
                if chunk:
                    mark('first_bytes')
                if stream and limits.provider_stream_bytes and total > limits.provider_stream_bytes:
                    failure = 'response_limit'
                    raise ValueError('Provider stream exceeds configured capacity')
                if stream:
                    diagnostics.feed(chunk)
                # SSE repeats protocol/usage metadata for each token. This is
                # a bounded-memory relay, not an accumulated document. A total
                # wire-byte cap truncates valid long responses mid-tool-call.
                # Task deadlines/revocation still close the whole exchange.
                if not stream and total > limits.provider_response_bytes:
                    failure = 'response_size_limit'
                    raise ValueError('Provider response exceeds bounds')
                def write(data=chunk):
                    handler.wfile.write(data)
                    handler.wfile.flush()
                await write_http(write)
                if stream and diagnostics.done:
                    # The protocol has finished even if the upstream retains
                    # its TCP connection. Do not keep a completed slot busy.
                    break
    except BaseException as error:
        failure = failure or ('cancelled' if lease.cancelled.is_set() else type(error).__name__)
        raise
    finally:
        if stream and failure is None:
            failure = diagnostics.failure_code()
        lease.provider_failure = (
            'model_read_timeout' if failure == 'ReadTimeout' else
            'model_connection_failed' if failure in {'ConnectError', 'ConnectTimeout', 'ProxyError'} else
            'model_output_rejected' if failure == 'stream_content_filtered' else
            'model_stream_aborted' if failure in {'stream_aborted', 'stream_empty', 'stream_provider_error', 'stream_error_finish'} else
            'model_transport' if failure in {'ReadError', 'WriteError', 'WriteTimeout', 'RemoteProtocolError',
                                           'stream_network_error', 'stream_incomplete'} else None
        )
        if failure or (status is not None and status >= 400):
            lease.provider_detail = {
                'status': status,
                'relay_failure': failure,
                'finish_reason': diagnostics.finish_reason,
                'stream_error_type': diagnostics.error_type,
                'stream_done': diagnostics.done,
                'response_bytes': total,
            }
        if failure or (status is not None and status >= 400) or (stream and (
                not diagnostics.done or diagnostics.finish_reason not in (None, *_NORMAL_FINISH_REASONS))):
            # Only bounded protocol metadata crosses the operator log boundary.
            # No URL, credentials, prompts, output text or exception text.
            _LOG.warning('Provider relay failure: %s', json.dumps({
                'task_id': lease.task_id, 'status': status, 'response_bytes': total,
                'duration_seconds': round(time.monotonic() - started, 3),
                'failure': failure, **diagnostics.summary()}))
