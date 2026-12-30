"""Task catalog grants and host-issued gateway observation receipts."""
from copy import deepcopy
from collections import Counter, OrderedDict
from dataclasses import replace
from hashlib import sha256
import asyncio
import json
import math
from pathlib import Path
import re
import stat
import time
import os
from uuid import uuid4
from threading import RLock
from concurrent.futures import Future
from datetime import datetime, timezone

from .application_capacity import limits, require_capacity, CapacityExceeded
from .data_gateway_mcp import GatewayError, TASK_STOP_ERRORS, encode, fingerprint
from .data_gateway_mcp import declared_object_ids, declared_object_tables, measurement_source_error
from .turn_policy import (
    can_repeat, discovery_identity, follow_permitted, navigation_incomplete, navigation_state,
    requires_review, retry_prohibited,
)
from capability_agent.runtime.execution_queue import ExecutionQueue


# One process-wide dispatch budget also covers multiple access objects and tasks.
# It bounds host transport only. Remote execution after cancellation is unknown.
_DISPATCH_QUEUE = ExecutionQueue(capacity=int(os.environ.get('CAPSTONE_GATEWAY_DISPATCH_CAPACITY', '8')),
    provenance='host_transport')


def _is_active_background_job(data) -> bool:
    if not isinstance(data, dict):
        return False
    state = data.get('state')
    return state in {'running', 'queued'} or (state == 'paused' and data.get('background_running') is True)


def _repeatable_choice(source, data, action, resolve):
    """Recheck every receipt, including pages reached without a new model turn."""
    if not follow_permitted(source, action, automatic=True):
        return False
    if data.get('state') is not None and not _is_active_background_job(data):
        return False
    provenance = source.get('provenance', {})
    guidance = provenance.get('agent_guidance', {})
    # An explicit one-step selection can name one alternative. Automatic
    # continuation also needs all other structured offers to agree.
    offers = [data[k] for k in ('next', 'next_action') if isinstance(data.get(k), dict)]
    for group in (provenance, guidance):
        actions = group.get('next_actions', [])
        if not isinstance(actions, list) or len(actions) > 1:
            return False
        offers.extend(actions)
    expected = resolve(action['tool'])
    for other in offers:
        if other is action:
            continue
        if (not isinstance(other, dict) or not isinstance(other.get('tool'), str)
                or resolve(other['tool']) != expected or requires_review(other) or other.get('choice_points')
                or encode(other.get('arguments')) != encode(action['arguments'])
                or encode(other.get('wait_ms', 0)) != encode(action.get('wait_ms', 0))
                or encode(other.get('not_before_seconds', 0)) != encode(action.get('not_before_seconds', 0))):
            return False
    return True


def work_capability_options(catalog, allowed):
    """Bounded, non-executable navigation for an admitted publication.

    Show all granted alternatives at the same level of detail. Never rank
    by a phrase in the instruction or silently drop the last toolset.
    """
    from .data_gateway_mcp import admitted_provider_guidance

    names = sorted(set(catalog["tools"]).intersection(allowed))
    if not names:
        return None
    # Keep complete provider conditions or defer the whole document to
    # the registered guide. A purpose lead is only a navigation label.
    budget = min(24576, limits.history_context_bytes)
    base = {"revision": catalog["revision"], "count": len(names)}
    providers = admitted_provider_guidance(catalog, names)
    if providers:
        if len(encode(providers)) <= budget // 2:
            base["providers"] = providers
        else:
            base["rules_omitted"] = True
    groups = {}
    for name in names:
        tool = catalog["tools"][name]
        meta = tool.get("_meta") or {}
        summary = tool.get("progressive") or {}
        capability = meta.get("data-gateway/capability") or {}
        owner = summary.get("provider_id") or capability.get("provider_id")
        group = summary.get("toolset_id") or meta.get("data-gateway/toolset")
        key = (owner if isinstance(owner, str) else "", group if isinstance(group, str) else "")
        purpose = tool.get("description")
        lead = ""
        if isinstance(purpose, str):
            sentence = re.split(r"(?<=[。！？])|(?<=[.?!])\s+", purpose.strip(), maxsplit=1)[0]
            if len(sentence) <= min(180, limits.tool_summary_chars):
                lead = sentence
        groups.setdefault(key, {})[name] = lead
    for explain in (True, False):
        entries = [{**({"provider": owner} if owner else {}), **({"toolset": group} if group else {}),
                    **({"purposes": tools} if explain else {"names": list(tools)})}
                   for (owner, group), tools in sorted(groups.items())]
        index = {**base, "groups": entries}
        if len(encode(index)) <= budget:
            return index
    return {"revision": catalog["revision"], "count": len(names), "index_omitted": True}


def _returned_columns(sources):
    """Compare typed cells, not business keys or source-wide coverage."""
    arrays = []
    unverified = []
    identities = set()
    for source in sources:
        if (not isinstance(source, dict) or source.get('status') != 'ok' or source.get('error')
                or source.get('gaps')):
            return None
        data = source.get('data')
        if not isinstance(data, (dict, list)):
            return None
        provenance = source.get('provenance', {})
        containers = (source, provenance, data if isinstance(data, dict) else {})
        if any(not isinstance(section, dict) or section.get('next_offset') is not None
               or section.get('has_more') or section.get('truncated') or section.get('complete') is False
               or section.get('gaps') or section.get('next_action') or section.get('next_actions')
               or any((v is False and (k == 'verified' or k.endswith('_complete')
                                       or (section is not provenance and k.endswith('_verified'))))
                      or (v is True and k.endswith('_truncated')) for k, v in section.items())
               for section in containers):
            return None
        # A source may expressly disclaim snapshot verification. Preserve
        # that limit, even if the corresponding body is currently folded.
        limits = [k for k, v in provenance.items() if k.endswith('_verified') and v is False]
        if len(limits) > 8 or any(len(k) > 96 or not k.isprintable() for k in limits):
            return None
        unverified.append(sorted(limits))
        # A changed or missing declared source marker prevents comparison,
        # even within one task and frozen publication.
        identities.add(fingerprint([{k: v for k, v in section.items() if k.endswith('_revision') or k in (
            'revision', 'provider_id', 'registration_id', 'data_environment', 'source_instance', 'service_instance')}
            for section in containers]))
        rows = {'/data': data} if isinstance(data, list) else {
            '/data/' + k.replace('~', '~0').replace('/', '~1'): v for k, v in data.items()
            if isinstance(v, list) and 0 < len(k) <= 96 and k.isprintable()}
        if not rows or len(rows) > 16:
            return None
        arrays.append(rows)
    if len(identities) != 1 or not 2 <= len(arrays) <= 8:
        return None
    checks = []
    cells = 0
    for path in sorted(set.intersection(*(set(a) for a in arrays))):
        groups = [a[path] for a in arrays]
        if (not all(0 < len(g) <= 4096 for g in groups)
                or not all(isinstance(row, dict) and len(row) <= 64 for g in groups for row in g)):
            continue
        if all(len(g) == 1 for g in groups):
            continue
        names = set(groups[0][0])
        for group in groups:
            for row in group:
                cells += len(row)
                if cells > 131072:
                    return None
                names.intersection_update(row)
        fields = {}
        for name in sorted(names):
            if not 0 < len(name) <= 96 or not name.isprintable():
                continue
            columns = [[row.get(name) for row in g] for g in groups]
            kind = type(columns[0][0])
            if kind not in (int, str) or not all(type(x) is kind and (
                    bool(x.strip()) if isinstance(x, str) else abs(x) < 2 ** 53) for c in columns for x in c):
                continue
            counts = [Counter(c) for c in columns]
            distinct = [len(c) for c in counts]
            common = set.intersection(*(set(c) for c in counts))
            shared = len(common)
            once = [sum(n == 1 for n in c.values()) for c in counts]
            fields[name] = dict(type='string' if kind is str else 'integer', distinct=distinct,
                                once=once, repeated=[total - one for total, one in zip(distinct, once)],
                                once_in_each=sum(all(c[x] == 1 for c in counts) for x in common),
                                outside_common=[n - shared for n in distinct],
                                shared=shared, same_set=all(n == shared for n in distinct),
                                same_counts=all(c == counts[0] for c in counts[1:]),
                                same_order=all(c == columns[0] for c in columns[1:]))
        if fields:
            checks.append(dict(path=path, rows=[len(g) for g in groups], fields=fields))
    if not checks:
        return None
    return dict(kind='returned_columns/1', arrays=checks,
                **({'unverified_provenance': unverified} if any(unverified) else {}))


def _checked_request_contract(contract):
    """Match the gateway's query guard protocol, independent of business tool names."""
    scope = contract.get('progressive')
    schema = contract.get('inputSchema')
    if not isinstance(scope, dict) or not isinstance(schema, dict):
        return None
    owner = [scope.get(k) for k in ('provider_id', 'registration_id', 'toolset_id')]
    props = schema.get('properties')
    if (not all(isinstance(v, str) and v for v in owner) or not isinstance(props, dict)
            or not isinstance(props.get('request'), dict) or not isinstance(schema.get('required'), list)
            or 'request' not in schema['required']
            or {'job_ref', 'preparation_ref', 'view_ref', 'parent_view_ref'}.intersection(props)):
        return None
    takes_guard = 'expected_query_ref' in props
    if takes_guard:
        guard = props['expected_query_ref']
        if (not isinstance(guard, dict) or not (guard.get('type') == 'string'
                or isinstance(guard.get('anyOf'), list)
                and any(isinstance(t, dict) and t.get('type') == 'string' for t in guard['anyOf']))):
            return None
    # No other input, constraint, reference definition or default may differ.
    common = {k: v for k, v in schema.items() if k not in ('title', 'properties', 'required')}
    common['properties'] = {k: v for k, v in props.items() if k != 'expected_query_ref'}
    common['required'] = [k for k in schema['required'] if k != 'expected_query_ref']
    return fingerprint([owner, common]), takes_guard


def _checked_request_arguments(source, arguments):
    """Require a successful, bounded preflight for precisely the submitted request."""
    if not isinstance(source, dict) or source.get('status') != 'ok' or source.get('gaps') or source.get('error'):
        return None
    data = source.get('data')
    request = arguments.get('request')
    if not isinstance(data, dict) or not isinstance(request, dict) or 'expected_query_ref' in arguments:
        return None
    if (data.get('execution_allowed') is not True or data.get('query_executed') is not False
            or data.get('scan_risk') != 'bounded_or_indexed'
            or any(data.get(k) for k in ('approval_required', 'requires_confirmation', 'requires_approval',
                                         'next_actions', 'replan_required', 'cost_exceeded', 'truncated'))
            or data.get('retry_same_request') is False
            or not isinstance(data.get('source_revision'), str) or not data['source_revision'].strip()):
        return None
    if ('expected_source_revision' in arguments and arguments['expected_source_revision'] != data['source_revision']):
        return None
    guard = data.get('query_ref')
    if not isinstance(guard, str) or not re.fullmatch(r'[a-f0-9]{64}', guard):
        return None
    # This protocol hashes canonical ASCII JSON, including nulls, order
    # within lists, and exact field presence. Never guess omitted defaults.
    original = json.dumps(request, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)
    if data.get('request_sha256') != sha256(original.encode('ascii')).hexdigest():
        return None
    return {**deepcopy(arguments), 'expected_query_ref': guard}


def work_query_label(arguments):
    """Keep the requested operation visible before long protocol guards.

    Display order only. Never change field presence or the actual request.
    """
    return {k: arguments[k] for k in sorted(arguments, key=lambda k: (k != 'request', k.startswith('expected_')))}


def _summarize_response_schema(content: object) -> dict | None:
    """Summarize domain-neutral structural shape of an upstream tool response without cell values."""
    if not isinstance(content, dict):
        return None
    summary: dict = {'top_keys': sorted(str(key)[:64] for key in content.keys())[:24]}
    status = content.get('status')
    if isinstance(status, str) and len(status) <= 32:
        summary['status'] = status
    data = content.get('data') if isinstance(content.get('data'), dict) else content
    if isinstance(data, dict):
        columns = data.get('columns')
        if isinstance(columns, list):
            summary['columns'] = [str(col)[:64] for col in columns[:64]]
        rows = data.get('rows')
        if isinstance(rows, list):
            summary['row_count'] = len(rows)
            if 'columns' not in summary and rows and isinstance(rows[0], dict):
                summary['columns'] = [str(key)[:64] for key in list(rows[0].keys())[:64]]
    return summary


def load_container_gateway(connection_file, policy_path, *, private_root=Path('/run/capstone-private'), owner_uid=0):
    if not connection_file:
        return None, {'available': False, 'reason': 'not_configured'}
    client = None
    try:
        # This parent belongs to the image filesystem, outside the host bind.
        # Bind-file mode bits alone do not protect data on every host filesystem.
        parent = private_root.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != owner_uid
                or stat.S_IMODE(parent.st_mode) != 0o700
                or Path(connection_file) != private_root / 'data-gateway/connection.json'):
            raise GatewayError('gateway_private_mount_invalid')
        from .data_gateway_mcp import DataGatewayMcp
        client = DataGatewayMcp(Path(connection_file), json.loads(Path(policy_path).read_text()))
        resource = DataGatewayAccess(client, asyncio.run(client.prepare()))
        return resource, resource.publication()
    except GatewayError as error:
        return None, {'available': False, 'reason': str(error), **({'identity': client.public_identity()} if client else {})}
    except CapacityExceeded:
        raise
    except (OSError, ValueError):
        return None, {'available': False, 'reason': 'gateway_private_mount_invalid'}


def research_gateway_tools(native_context, publication):
    if not native_context or not publication.get('available'):
        return set()
    from .native_task_context import POLICY_TEXT, resolve_research_policy
    text = native_context.get('policy', {}).get('system_policy')
    if text != POLICY_TEXT and resolve_research_policy(text) is None:
        return set()
    return set(publication['catalog']['tools'])


def gateway_discovery_tools(native_context, publication, *, gateway_available):
    """The SDK and receipt validator share the same task-scoped discovery grant."""
    admitted = research_gateway_tools(native_context, publication).intersection(
        native_context.get('policy', {}).get('allowed_tools', ())) if native_context else set()
    return {'agent_tool_search', 'agent_tool_load'} if gateway_available and admitted else set()


def stage_gateway_contract_context(inputs, context):
    """Stage host-verified metadata under the task's protected input directory."""
    directory = Path(inputs) / 'gateway-contract-context'
    directory.mkdir(mode=0o700)
    sections = []
    for entry in context['sections']:
        body = encode(entry)
        digest = sha256(body).hexdigest()
        path = directory / (digest + '.json')
        path.write_bytes(body)
        path.chmod(0o440)
        sections.append({key: entry[key] for key in ('tool', 'section', 'contract_revision')} |
                        {'path': str(path), 'sha256': digest, 'size_bytes': len(body)})
    manifest = directory / 'index.json'
    manifest.write_bytes(encode({'catalog_revision': context['catalog_revision'],
                                'instance_id': context['instance_id'], 'sections': sections}))
    manifest.chmod(0o440)
    return manifest


def _job_progress_signature(data: dict) -> tuple[int, int, int, int]:
    """Monotonic numeric progress tuple for a polling measurement job."""
    def _num(key: str) -> int:
        val = data.get(key)
        return val if type(val) is int and val >= 0 else -1
    return (
        _num('completed_shards'),
        _num('point_count'),
        _num('committed_evidence_pages'),
        _num('source_calls'),
    )


def _managed_job_poll_delay(content: dict, data: dict) -> float:
    """Return a bounded delay before the next managed status poll."""
    candidates = []
    for raw in (data.get('poll_after_seconds'), data.get('not_before_seconds')):
        if type(raw) in (int, float) and 0 <= raw <= 15:
            candidates.append(float(raw))
    provenance = content.get('provenance')
    if isinstance(provenance, dict):
        for path in (provenance.get('next_actions'), (provenance.get('agent_guidance') or {}).get('next_actions') if isinstance(provenance.get('agent_guidance'), dict) else None):
            if isinstance(path, list) and len(path) == 1 and isinstance(path[0], dict):
                raw = path[0].get('not_before_seconds')
                if type(raw) in (int, float) and 0 <= raw <= 15:
                    candidates.append(float(raw))
    if candidates:
        return max(candidates)
    return 1.0


def _managed_job_progress_event(name: str, data: dict, *, poll_count: int, elapsed_seconds: float) -> dict:
    """Build a bounded, non-sensitive progress notification payload."""
    event = {
        'tool': name,
        'state': str(data.get('state') or 'running')[:32],
        'poll_count': poll_count,
        'elapsed_seconds': round(elapsed_seconds, 1),
    }
    for key in ('completed_shards', 'total_shards', 'point_count'):
        val = data.get(key)
        if type(val) is int and val >= 0:
            event[key] = val
    job_id = data.get('job_id') or data.get('job_ref')
    if isinstance(job_id, str) and 0 < len(job_id) <= 128:
        event['job_id'] = job_id
    return event


def _configured_managed_job_wait_seconds() -> float:
    raw = os.environ.get('CAPSTONE_MANAGED_JOB_WAIT_SECONDS', '').strip()
    if not raw:
        return 300.0
    try:
        value = float(raw)
    except ValueError:
        return 300.0
    return max(0.0, min(600.0, value))


class DataGatewayAccess:
    def __init__(self, client, catalog, *, contract_context_bytes=None, managed_job_wait_seconds=None):
        self.client, self.catalog = client, deepcopy(catalog)
        from .data_gateway_views import GatewayViewBindings
        self.view_bindings = GatewayViewBindings()
        self._tasks = {}
        self._lock = RLock()
        self._catalogs = ({self.catalog['revision']: deepcopy(self.catalog)} if 'revision' in self.catalog else {})
        self.contract_error = None
        self.contract_request_id = None
        self.contract_checked_at = datetime.now(timezone.utc).isoformat()
        self._contract_context_limit = limits.history_context_bytes if contract_context_bytes is None else contract_context_bytes
        if type(self._contract_context_limit) is not int or self._contract_context_limit <= 0:
            raise ValueError('Invalid contract context capacity')
        if managed_job_wait_seconds is None:
            self._managed_job_wait_seconds = _configured_managed_job_wait_seconds()
        else:
            if type(managed_job_wait_seconds) not in (int, float) or not (0.0 <= float(managed_job_wait_seconds) <= 600.0):
                raise ValueError('Invalid managed_job_wait_seconds')
            self._managed_job_wait_seconds = float(managed_job_wait_seconds)
        self._contract_sections = OrderedDict()
        self._contract_section_bytes = 0
        self._conflicting_contract_tools = set()
        self._bg_measurement_jobs: dict[str, float] = {}
        self._bg_measurement_workers: int = 2

    @staticmethod
    def _is_bg_worker_limit_error(name: str, published_name: str, arguments: dict, result: dict) -> bool:
        if not (name.endswith('fetch_national_measurements') or published_name == 'fetch_national_measurements'):
            return False
        if arguments.get('background') is not True:
            return False
        body = result.get('structuredContent')
        if not isinstance(body, dict) or body.get('status') != 'error':
            return False
        gaps = body.get('gaps')
        if not isinstance(gaps, list) or not any(isinstance(g, dict) and g.get('reason') == 'invalid_query' for g in gaps):
            return False
        provenance = body.get('provenance')
        if not isinstance(provenance, dict):
            return False
        return provenance.get('source_access_attempted') is False and provenance.get('source_requests') == 0

    def _update_bg_measurement_state(
        self, name: str, published_name: str, arguments: dict, result: dict, failed: bool
    ) -> None:
        if failed:
            return
        content = result.get('structuredContent')
        data = content.get('data') if isinstance(content, dict) else None
        if not isinstance(data, dict):
            return
        now = time.monotonic()
        with self._lock:
            if name.endswith('discover_national_measurements') or published_name == 'discover_national_measurements':
                workers = data.get('background_workers')
                if type(workers) is int and 1 <= workers <= 16:
                    self._bg_measurement_workers = workers
            jid = data.get('job_id') or arguments.get('job_id')
            if not isinstance(jid, str) or not jid:
                return
            is_fetch = name.endswith('fetch_national_measurements') or published_name == 'fetch_national_measurements'
            is_status = (
                is_fetch
                or name.endswith('get_national_measurement_query')
                or published_name == 'get_national_measurement_query'
                or name.endswith('cancel_national_measurement_query')
                or published_name == 'cancel_national_measurement_query'
            )
            if is_fetch and (
                data.get('background_running') is True
                or (arguments.get('background') is True and data.get('state') in {'running', 'queued'})
            ):
                self._bg_measurement_jobs[jid] = now
            elif is_status and data.get('background_running') is False and data.get('state') not in {'running', 'queued'}:
                self._bg_measurement_jobs.pop(jid, None)

    async def _wait_for_bg_measurement_slot(
        self,
        catalog: dict,
        job_id: str,
        context: dict | None,
        *,
        wait_seconds: float,
        progress_observer=None,
    ) -> None:
        if wait_seconds <= 0:
            return
        tools = catalog.get('tools') or {}
        get_tool = next(
            (t for t in tools if t == 'get_national_measurement_query' or t.endswith('get_national_measurement_query')),
            None,
        )
        start = time.monotonic()
        poll_count = 0
        while (time.monotonic() - start) < wait_seconds:
            now = time.monotonic()
            with self._lock:
                expired = [j for j, ts in self._bg_measurement_jobs.items() if (now - ts) > 1800.0]
                for j in expired:
                    self._bg_measurement_jobs.pop(j, None)
                other = [j for j in self._bg_measurement_jobs if j != job_id]
                limit = self._bg_measurement_workers
            if len(other) < limit:
                return
            if get_tool is not None:
                for oj in other:
                    try:
                        status_result = await self.client.call(
                            get_tool, {'job_id': oj}, catalog,
                            **({'diagnostics': context} if context is not None else {}),
                        )
                    except (GatewayError, Exception):
                        continue
                    poll_count += 1
                    sc = status_result.get('structuredContent') if isinstance(status_result, dict) else None
                    data = sc.get('data') if isinstance(sc, dict) else None
                    is_err = (
                        status_result.get('isError') is True
                        or (isinstance(sc, dict) and sc.get('status') in {'error', 'failed', 'denied'})
                    )
                    if is_err or (
                        isinstance(data, dict)
                        and data.get('background_running') is not True
                        and data.get('state') not in {'running', 'queued'}
                    ):
                        with self._lock:
                            self._bg_measurement_jobs.pop(oj, None)
                    elif isinstance(data, dict) and callable(progress_observer):
                        try:
                            progress_observer(_managed_job_progress_event(
                                get_tool, data, poll_count=poll_count, elapsed_seconds=time.monotonic() - start,
                            ))
                        except Exception:
                            pass
            with self._lock:
                other_remaining = [j for j in self._bg_measurement_jobs if j != job_id]
                limit = self._bg_measurement_workers
            if len(other_remaining) < limit:
                return
            remaining = wait_seconds - (time.monotonic() - start)
            if remaining <= 0:
                return
            await asyncio.sleep(min(2.0, remaining))

    async def reload_contract(self):
        """Refresh future grants; existing task receipts keep their catalog."""
        try:
            refresh = getattr(self.client, 'refresh_catalog', None)
            catalog = await refresh(self.catalog) if refresh else await self.client.prepare()
            with self._lock:
                if catalog['revision'] != self.catalog.get('revision'):
                    self._contract_sections.clear()
                    self._contract_section_bytes = 0
                    self._conflicting_contract_tools.clear()
                self.catalog = deepcopy(catalog)
                self._catalogs[catalog['revision']] = deepcopy(catalog)
                self.contract_error = None
                self.contract_request_id = None
                self.contract_checked_at = datetime.now(timezone.utc).isoformat()
        except BaseException as error:
            with self._lock:
                self.contract_error = (str(error) if isinstance(error, GatewayError)
                    else 'gateway_timeout' if isinstance(error, asyncio.CancelledError) else 'gateway_connection_failed')
                self.contract_request_id = getattr(error, 'request_id', None)
                self.contract_checked_at = datetime.now(timezone.utc).isoformat()
            raise
        return self.publication()

    def publication(self):
        from .data_gateway_mcp import identity_text, checked_instance_identity
        with self._lock:
            catalog, error = deepcopy(self.catalog), self.contract_error
        identity = self.client.public_identity() if hasattr(self.client, 'public_identity') else {}
        server = catalog.get('server_info', {})
        identity.update({target: server[source] for source, target in (('name', 'server_name'), ('version', 'server_version')) if identity_text(server.get(source))})
        instance = checked_instance_identity(catalog.get('instance'))
        if instance is not None:
            identity.update({key: instance[key] for key in ('instance_id', 'instance_name', 'offline')})
            identity.update(environment_label=instance['environment']['label'], data_source_label=instance['data_source']['label'])
        return ({'available': False, 'reason': error, 'identity': identity,
                 **({'request_id': self.contract_request_id} if self.contract_request_id else {})} if error else
                {'available': True, 'catalog': catalog, 'identity': identity})

    def bind(self, task_id, attempt_id, allowed_tools, *, diagnostics=None, catalog=None,
             registered_dispatch=None, map_observer=None, dossier_observer=None,
             progress_observer=None):
        from .gateway_diagnostics import checked_diagnostics
        context = checked_diagnostics(diagnostics)
        with self._lock:
            if self.contract_error:
                raise GatewayError(self.contract_error)
            catalog = self.catalog if catalog is None else catalog
            if (self._catalogs.get(catalog.get('revision')) != catalog
                    or not isinstance(allowed_tools, (set, frozenset, list, tuple))
                    or any(not isinstance(name, str) or name not in catalog['tools'] for name in allowed_tools)):
                raise GatewayError('gateway_tool_not_admitted')
            if task_id in self._tasks:
                raise GatewayError('gateway_task_already_bound')
            protection = getattr(self.client, 'protected_tools', None)
            protected = protection(catalog) if callable(protection) else frozenset()
            if not isinstance(protected, (frozenset, set)):
                raise GatewayError('gateway_tool_not_admitted')
            self._tasks[task_id] = {'attempt_id': attempt_id, 'catalog': deepcopy(catalog), 'allowed_tools': frozenset(allowed_tools),
                                    'protected': protected.intersection(allowed_tools),
                                    'started': set(), 'issued': {}, 'diagnostics': context, 'diagnostic_calls': [],
                                    'registered_dispatch': registered_dispatch, 'map_observer': map_observer,
                                    'dossier_observer': dossier_observer, 'progress_observer': progress_observer}

    def _is_protected_tool(self, record, name):
        protection = getattr(self.client, 'protected_tools', None)
        live = protection(record['catalog']) if callable(protection) else frozenset()
        with self._lock:
            if isinstance(live, (frozenset, set)) and name in live and name in record['allowed_tools']:
                record['protected'] = record['protected'] | {name}
                return True
            return name in record['protected']

    def admits_tool(self, task_id, name):
        with self._lock:
            record = self._tasks.get(task_id)
            return record is not None and name in record['allowed_tools']

    def work_options(self, task_id, allowed):
        """Use the same frozen publication and task admission as work_grants."""
        with self._lock:
            record = self._tasks.get(task_id)
            if not record or record.get("failure"):
                return None
            catalog = record["catalog"]
            names = record["allowed_tools"].intersection(allowed)
        return work_capability_options(catalog, names)

    def work_grants(self, task_id, allowed):
        """Only published, replay-safe reads are eligible for a declarative plan."""
        from capability_agent.runtime.work_graph import Grant

        def fields(schema):
            scalar = {'string': 'str', 'integer': 'int', 'number': 'number', 'boolean': 'bool'}
            props = schema.get('properties', {}) if isinstance(schema, dict) else {}
            if not isinstance(props, dict):
                return {}
            return {k: scalar[v['type']] for k, v in props.items()
                    if isinstance(v, dict) and isinstance(v.get('type'), str) and v['type'] in scalar}

        def preflight(name, args, *, issued=False):
            # Live jobs and preparation handles require their owning protocol.
            if not issued and {'job_ref', 'preparation_ref'}.intersection(args):
                return False
            try:
                return self.validate_batch(task_id, [{'name': name, 'arguments': args}])['valid']
            except GatewayError:
                return False

        with self._lock:
            record = self._tasks.get(task_id)
            if not record or record.get('failure'):
                return {}
            catalog = record['catalog']
            grants = {}
            for name in record['allowed_tools'].intersection(allowed):
                contract = record.get('exact_tools', {}).get(name, catalog['tools'][name])
                hints = contract.get('annotations') or {}
                if (not isinstance(contract.get('inputSchema'), dict) or hints.get('readOnlyHint') is not True
                        or hints.get('idempotentHint') is not True
                        or hints.get('destructiveHint') is True):
                    continue
                grants[name] = Grant(catalog['tool_hashes'][name], None,
                    lambda args, name=name: preflight(name, args), reusable=True,
                    inputs=fields(contract.get('inputSchema')), outputs=fields(contract.get('outputSchema')),
                    follow=lambda ref, pointer, name=name: self._work_action(task_id, name, ref, pointer),
                    validate_follow=lambda args, name=name: preflight(name, args, issued=True),
                    relate=lambda refs, name=name: self._work_compare(task_id, name, refs),
                    recheck=lambda ref, name=name: self._work_current(task_id, name, ref))
            candidates, receivers = {}, {}
            for name in grants:
                contract = record.get('exact_tools', {}).get(name, catalog['tools'][name])
                matched = _checked_request_contract(contract)
                if matched:
                    pair, takes_guard = matched
                    (receivers if takes_guard else candidates).setdefault(pair, []).append(name)
            for pair, names in receivers.items():
                for target in names:
                    sources = {src: lambda ref, src=src, dst=target: self._work_transfer(task_id, src, dst, ref)
                               for src in candidates.get(pair, ())}
                    if sources:
                        grants[target] = replace(grants[target], transfers=sources,
                            issued=lambda args, dst=target: self._work_completed(task_id, dst, args))
            return grants

    def _work_completed(self, task_id, name, args):
        """Match a previous direct read to the same complete guarded request."""
        with self._lock:
            record = self._tasks.get(task_id)
            if not record:
                return None
            key = fingerprint({'name': name, 'arguments': args})
            receipt = record.get('read_observations', {}).get(key, {}).get('observation', {})
            ref = receipt.get('tool_call_id')
            if ref and self._work_current(task_id, name, ref):
                return ref
            return None

    def _work_transfer(self, task_id, origin, target, ref):
        """The model selected both actions. Recheck their contracts and the original under one lease."""
        with self._lock:
            if not self._work_current(task_id, origin, ref):
                return None
            record = self._tasks[task_id]
            if target not in record['allowed_tools']:
                return None
            pairs = []
            for key in (origin, target):
                contract = record.get('exact_tools', {}).get(key, record['catalog']['tools'][key])
                hints = contract.get('annotations') or {}
                if (hints.get('readOnlyHint') is not True or hints.get('idempotentHint') is not True
                        or hints.get('destructiveHint') is True):
                    return None
                pairs.append(_checked_request_contract(contract))
            if not pairs[0] or pairs[0][1] or pairs[1] != (pairs[0][0], True):
                return None
            issued = record['issued'][ref]
            raw = json.loads(issued['response']['result_json'])
            return _checked_request_arguments(raw.get('structuredContent'), issued['arguments'])

    @staticmethod
    def _work_issued(task_id, record, ref):
        """Caller holds the task lock. Match both halves of the exact receipt."""
        issued = record['issued'].get(ref)
        if not issued:
            return None
        raw = issued['response']
        receipt = raw['observation']
        catalog = record['catalog']
        if (raw['is_error'] or receipt['task_id'] != task_id or receipt['tool_call_id'] != ref
                or receipt['catalog_revision'] != catalog['revision']
                or receipt['parent_attempt_id'] != record['attempt_id']
                or receipt['tool'] not in record['allowed_tools']
                or receipt['tool_schema_sha256'] != catalog['tool_hashes'][receipt['tool']]
                or receipt['output_sha256'] != sha256(raw['result_json'].encode()).hexdigest()
                or receipt['arguments_sha256'] != fingerprint(issued['arguments'])):
            return None
        return issued

    def _work_current(self, task_id, name, ref):
        """Only an unchanged, currently reusable task read can survive a correction."""
        with self._lock:
            record = self._tasks.get(task_id)
            if not record or record.get('failure') or name not in record['allowed_tools']:
                return False
            issued = self._work_issued(task_id, record, ref)
            if not issued or issued['response']['observation']['tool'] != name:
                return False
            args = issued['arguments']
            if {'job_ref', 'preparation_ref', 'view_ref', 'parent_view_ref'}.intersection(args):
                return False
            key = fingerprint({'name': name, 'arguments': args})
            cached = record.get('read_observations', {}).get(key)
            if (not cached or key in record.get('read_pending', {}) or key in record.get('blocked_requests', {})):
                return False
            before = issued['response']['observation']
            current = cached['observation']
            return (not cached['is_error'] and current['tool'] == name
                    and current.get('reused_from', current['tool_call_id']) == before.get('reused_from', ref)
                    and cached['result_json'] == issued['response']['result_json']
                    and self.validate_batch(task_id, [{'name': name, 'arguments': args}])['valid'])

    def _work_compare(self, task_id, name, refs):
        """Check immutable originals only. Never issue a query for a comparison."""
        if not 2 <= len(refs) <= 8 or len(set(refs)) != len(refs):
            return None
        with self._lock:
            record = self._tasks.get(task_id)
            if not record or record.get('failure'):
                return None
            bodies = []
            requests = set()
            for ref in refs:
                item = record['issued'].get(ref)
                if not item:
                    return None
                receipt = item['response']['observation']
                if receipt.get('reused_from') or receipt['arguments_sha256'] in requests:
                    return None
                requests.add(receipt['arguments_sha256'])
                bodies.append(item['response']['result_json'])
            if sum(map(len, bodies)) > 2_000_000:
                return None
            if not all(self._work_current(task_id, name, ref) for ref in refs):
                return None
        return _returned_columns([json.loads(body).get('structuredContent') for body in bodies])

    def _work_action(self, task_id, name, ref, pointer):
        """Resolve a chosen protocol action from this task's original signed-off receipt."""
        choice = self._issued_choice(task_id, ref, pointer)
        return choice[1] if choice and choice[0] == name else None

    def _issued_choice(self, task_id, ref, pointer, *, offer=False):
        """Resolve one signed action. The caller must still select the target contract."""
        from capability_agent.runtime.work_graph import BoundAction

        with self._lock:
            record = self._tasks.get(task_id)
            if not record or record.get('failure'):
                return None
            issued = self._work_issued(task_id, record, ref)
            if not issued:
                return None
            raw = issued['response']
            receipt = raw['observation']
            catalog = record['catalog']
            source = json.loads(raw['result_json']).get('structuredContent')
            if not isinstance(source, dict) or source.get('status') not in ('ok', 'partial'):
                return None
            data = source.get('data', {})
            if not isinstance(data, dict):
                data = {}
            if (data.get('state') in ('completed', 'succeeded', 'cancelled', 'failed', 'denied', 'expired')
                    or data.get('complete') is True or data.get('has_more') is False
                    or data.get('replan_required') or data.get('retry_same_request') is False):
                return None
            if not re.fullmatch(r'/(?:data/(?:next|next_action)|provenance/(?:agent_guidance/)?next_actions/(?:0|[1-9][0-9]{0,4}))', pointer):
                return None
            action = source
            for key in pointer[1:].split('/'):
                if isinstance(action, list) and key.isdigit() and int(key) < len(action):
                    action = action[int(key)]
                elif isinstance(action, dict) and key in action:
                    action = action[key]
                else:
                    return None
            if (not isinstance(action, dict) or not isinstance(action.get('tool'), str)
                    or not follow_permitted(source, action, automatic=offer)):
                return None
            def resolve(tool):
                return {registered for registered in record['allowed_tools']
                        if tool in (registered, catalog['tools'][registered].get('name'))}

            matches = resolve(action['tool'])
            args = action.get('arguments')
            if len(matches) != 1 or not isinstance(args, dict):
                return None
            name, = matches
            # A prepared operation can entail an approval, cost or query
            # comparison. It remains with the application protocol until that
            # protocol can attest equivalence for a declarative plan.
            if 'preparation_ref' in args:
                return None
            if 'job_id' in args:
                issued_job = issued['arguments'].get('job_id', data.get('job_id'))
                if (not isinstance(issued_job, str) or not issued_job or args['job_id'] != issued_job
                        or data.get('job_id', issued_job) != issued_job):
                    return None
                if name != receipt['tool']:
                    def owner_of_job(tool):
                        entry = catalog['tools'][tool]
                        meta = (entry.get('_meta') or {}).get('data-gateway/capability') or {}
                        publication = entry.get('progressive') or {}
                        return tuple(publication.get(k) or meta.get(k) for k in ('provider_id', 'registration_id'))
                    target_owner = owner_of_job(name)
                    if (not (set(args) >= {'job_id'} and set(args) <= {'job_id', 'wait_seconds'})
                            or not _is_active_background_job(data)
                            or target_owner != owner_of_job(receipt['tool'])
                            or (offer and not any(target_owner))):
                        return None
            if 'job_ref' in args:
                job = args['job_ref']
                if (not isinstance(job, str) or data.get('job_ref') != job
                        or ('job_ref', job) not in record.get('issued_operations', {})
                        or record.get('current_job_receipts', {}).get(job) != ref):
                    return None
                if name != receipt['tool']:
                    # A live read may change operation, never owner or scope.
                    def owner(tool):
                        entry = catalog['tools'][tool]
                        meta = (entry.get('_meta') or {}).get('data-gateway/capability') or {}
                        publication = entry.get('progressive') or {}
                        return tuple(publication.get(k) or meta.get(k) for k in ('provider_id', 'registration_id'))
                    target_owner = owner(name)
                    if (set(args) != {'job_ref'} or data.get('state') not in ('queued', 'running')
                            or target_owner != owner(receipt['tool'])
                            or (offer and not any(target_owner))):
                        return None
            waits = [action.get('not_before_seconds', 0), data.get('poll_after_seconds', 0)]
            if 'wait_ms' in action:
                delay = action['wait_ms']
                if type(delay) not in (float, int) or not 0 <= delay <= 120000:
                    return None
                waits.append(delay / 1000)
            if not all(type(v) in (float, int) and 0 <= v <= 120 and math.isfinite(v) for v in waits):
                return None
            since = datetime.fromisoformat(receipt['observed_at']).timestamp()
            live = 'job_ref' in args or 'job_id' in args
            minimum = 1.5 if live and data.get('state') in ('running', 'queued') else 0
            wait_ms = max(0, math.ceil((since + max(minimum, *waits) - time.time()) * 1000))
            repeatable = (not live or bool(minimum)) and _repeatable_choice(source, data, action, resolve)
            return name, BoundAction(deepcopy(args), wait_ms, fresh=live, repeatable=repeatable)

    def work_continuation(self, task_id, name, ref, source, grants):
        """Offer a unique next page or live status read. Never select a business alternative."""
        data = source.get('data')
        if (not isinstance(data, dict) or name not in grants
                or not (data.get('complete') is False or data.get('has_more') is True
                        or _is_active_background_job(data))):
            return None
        pointers = ['/data/' + key for key in ('next_action', 'next') if isinstance(data.get(key), dict)]
        provenance = source.get('provenance') or {}
        if not isinstance(provenance, dict):
            return None
        for prefix, container in (('/provenance', provenance),
                                  ('/provenance/agent_guidance', provenance.get('agent_guidance') or {})):
            if not isinstance(container, dict):
                return None
            if container.get('next_actions'):
                pointers.append(prefix + '/next_actions/0')
        candidates = []
        for pointer in pointers:
            choice = self._issued_choice(task_id, ref, pointer, offer=True)
            if choice is None:
                return None
            target, action = choice
            grant = grants.get(target)
            if (target != name and not action.fresh or not action.repeatable
                    or not grant or not grant.follow or not grant.validate_follow
                    or not grant.validate_follow(action.arguments)):
                return None
            candidates.append((target, pointer, fingerprint(action.arguments)))
        if len({(target, digest) for target, _, digest in candidates}) == 1:
            return candidates[0][:2]
        return None

    def work_observation(self, task_id, call_id, name, result, grant):
        """Extract typed values from the verified source, never from a model preview."""
        raw = result['content'][0]['text']
        args = self.verified_arguments(task_id, call_id, name, result['details'], raw)
        body = json.loads(raw)
        content = body.get('structuredContent') if isinstance(body, dict) else None
        source = content if isinstance(content, dict) else {}
        status = source.get('status')
        data = source.get('data')
        if status in ('failed', 'error', 'cancelled', 'denied'):
            outcome = 'error'
        elif status == 'conflict':
            outcome = 'conflict'
        elif status == 'partial':
            outcome = 'partial'
        elif status == 'ok' and navigation_incomplete(source):
            # Keep the receipt and its usable items, but never infer end of
            # pagination from a refused continuation or a protected window.
            outcome = 'partial'
        elif (source.get('gaps') or status == 'unavailable' or navigation_state(source) in ('stop', 'clarify', 'invalid')
              or isinstance(data, dict) and data.get('query_executed') is False
              and data.get('execution_allowed') is False):
            outcome = 'gap'
        else:
            outcome = 'ok'
        fields = {}
        if outcome == 'ok' and grant:
            from capability_agent.runtime.work_graph import bound_fields
            fields = bound_fields(grant, source)
        return outcome, fields, args, source

    def frozen_catalog(self, revision):
        with self._lock:
            catalog = self._catalogs.get(revision)
            if catalog is None:
                raise GatewayError('gateway_publication_changed')
            return deepcopy(catalog)

    def contract_context(self, task_id):
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise GatewayError('gateway_task_not_admitted')
            catalog = record['catalog']
            allowed = record['allowed_tools']
            sections = ([] if catalog['revision'] != self.catalog.get('revision') or self.contract_error else
                        [entry for entry, _ in self._contract_sections.values()
                         if entry['tool'] in allowed and entry['lookup_tool'] in allowed])
            return {'catalog_revision': catalog['revision'],
                    'instance_id': catalog.get('instance', {}).get('instance_id'), 'sections': deepcopy(sections)}

    def _remember_contract_context(self, entry):
        if entry is None or entry['catalog_revision'] != self.catalog.get('revision'):
            return
        tool = entry['tool']
        if tool in self._conflicting_contract_tools:
            return
        if any(old['tool'] == tool and old['contract_revision'] != entry['contract_revision']
               for old, _ in self._contract_sections.values()):
            self._conflicting_contract_tools.add(tool)
            for key in list(self._contract_sections):
                old, size = self._contract_sections[key]
                if old['tool'] == tool:
                    del self._contract_sections[key]
                    self._contract_section_bytes -= size
            return
        size = len(encode(entry))
        if size > self._contract_context_limit:
            return
        key = (tool, entry['section'])
        previous = self._contract_sections.pop(key, None)
        if previous is not None:
            self._contract_section_bytes -= previous[1]
        while self._contract_section_bytes + size > self._contract_context_limit:
            _, (_, removed) = self._contract_sections.popitem(last=False)
            self._contract_section_bytes -= removed
        self._contract_sections[key] = (deepcopy(entry), size)
        self._contract_section_bytes += size

    def revoke(self, task_id):
        with self._lock:
            self._tasks.pop(task_id, None)

    def restore_operations(self, task_id, current_binding, saved):
        from .structural_context import checked_gateway_operations
        receipt = checked_gateway_operations(saved)
        with self._lock:
            record = self._tasks.get(task_id)
            if (record is None or receipt['binding'] != current_binding
                    or record['catalog']['revision'] != current_binding['catalog_revision']):
                raise GatewayError('gateway_task_not_admitted')
            for item in receipt['operations']:
                if item['kind'] == 'view_ref':
                    record.setdefault('view_refs', {})[item['ref']] = item['view_identity']
                else:
                    record.setdefault('operation_refs', set()).add(item['ref'])

    def issued_operations(self, task_id):
        with self._lock:
            record = self._tasks.get(task_id) or {}
            return deepcopy(list(record.get('issued_operations', {}).values()))

    async def resolve_contracts(self, task_id, names):
        """Read exact metadata only for this frozen task's granted selections."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise GatewayError('gateway_task_not_admitted')
            if record.get('failure'):
                raise GatewayError(record['failure'])
            if (not isinstance(names, list) or not names or len(names) > limits.tool_active_count
                    or any(not isinstance(name, str) or name not in record['allowed_tools'] for name in names)):
                raise GatewayError('gateway_tool_not_admitted')
            catalog = record['catalog']
        tools = await self.client.exact_contracts(names, catalog)
        with self._lock:
            if self._tasks.get(task_id) is not record:
                raise GatewayError('gateway_task_not_admitted')
            record.setdefault('exact_tools', {}).update(deepcopy(tools))
        return {'catalog_revision': catalog['revision'], 'tools': tools,
                'tool_hashes': {name: catalog['tool_hashes'][name] for name in names}, 'executed': False}

    def cached_exact_contracts(self, task_id, names):
        """Return already-cached exact tool schemas for admitted tools without I/O."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None or record.get('failure'):
                return {}
            allowed = [name for name in dict.fromkeys(names) if isinstance(name, str) and name in record['allowed_tools']]
            catalog = record['catalog']
        cached_fn = getattr(self.client, 'cached_exact_contracts', None)
        if not callable(cached_fn) or not allowed:
            return {}
        tools = cached_fn(allowed, catalog)
        if tools:
            with self._lock:
                if self._tasks.get(task_id) is record:
                    record.setdefault('exact_tools', {}).update(deepcopy(tools))
        return tools

    def validate_batch(self, task_id, calls):
        """Check the frozen task contract without connecting or consuming call IDs."""
        from .data_gateway_mcp import validate, argument_validation_details
        from jsonschema.exceptions import ValidationError
        if not isinstance(calls, list) or not calls:
            raise GatewayError('gateway_request_invalid')
        require_capacity('rpc_batch_requests', len(calls), 'gateway_batch_preflight')
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise GatewayError('gateway_task_not_admitted')
            if record.get('failure'):
                raise GatewayError(record['failure'])
            catalog, allowed = record['catalog'], record['allowed_tools']
            errors = []
            for index, item in enumerate(calls):
                if (not isinstance(item, dict) or set(item) != {'name', 'arguments'}
                        or not isinstance(item['name'], str) or not isinstance(item['arguments'], dict)):
                    errors.append({'index': index, 'code': 'gateway_request_invalid'})
                    continue
                name = item['name']
                if name not in allowed or name not in catalog['tools']:
                    errors.append({'index': index, 'code': 'gateway_tool_not_admitted'})
                    continue
                try:
                    exact = record.get('exact_tools', {}).get(name, catalog['tools'][name])
                    validate(exact['inputSchema'], item['arguments'])
                    problem = measurement_source_error(
                        item['arguments'], record.get('object_tables', ()), record.get('object_ids', ())
                    )
                    if problem:
                        errors.append({'index': index, 'code': 'gateway_arguments_invalid',
                                       'validation_errors': [problem]})
                except ValidationError as error:
                    errors.append({'index': index, 'code': 'gateway_arguments_invalid',
                                   'validation_errors': argument_validation_details(error)})
                except Exception:
                    errors.append({'index': index, 'code': 'gateway_catalog_invalid'})
            return {'schema': 'capstone-gateway-preflight/1', 'catalog_revision': catalog['revision'],
                    'valid': not errors, 'errors': errors, 'executed': False}

    async def call(self, task_id, document, *, diagnostics=None, retry_of=None):
        """One task-local reuse boundary for direct and composed readonly calls."""
        if not isinstance(document, dict):
            raise GatewayError('gateway_request_invalid')
        policy = document.get('observation_policy')
        if policy is not None and (not isinstance(policy, dict) or set(policy) != {'refresh_reason'}
                or not isinstance(policy['refresh_reason'], str) or not policy['refresh_reason'].strip()
                or len(policy['refresh_reason']) > 512):
            raise GatewayError('gateway_request_invalid')
        base = {k: v for k, v in document.items() if k != 'observation_policy'}
        with self._lock:
            record = self._tasks.get(task_id)
            tool = {}
            if record and isinstance(base.get('name'), str):
                tool = record.get('exact_tools', {}).get(base['name'], record['catalog']['tools'].get(base['name'], {}))
            hints = tool.get('annotations') or {}
            reusable = (hints.get('readOnlyHint') is True and hints.get('idempotentHint') is True
                        and hints.get('destructiveHint') is not True)
            # Operation polling is live even when directly invoked. These are
            # adapter-owned protocol references, not business tool names.
            if isinstance(base.get('arguments'), dict) and any(k in base['arguments'] for k in ('job_ref', 'job_id', 'preparation_ref')):
                reusable = False
        if not reusable:
            return await self._call(task_id, base, diagnostics=diagnostics, retry_of=retry_of)
        key = fingerprint({'name': base.get('name'), 'arguments': base.get('arguments')})
        pending_key = fingerprint({'name': base.get('name'), 'arguments': discovery_identity(tool, base.get('arguments'))})
        if record is None:
            raise GatewayError('gateway_task_not_admitted')
        while True:
            with self._lock:
                if self._tasks.get(task_id) is not record:
                    raise GatewayError('gateway_task_not_admitted')
                pending = record.setdefault('read_pending', {})
                previous = pending.get(pending_key)
                if previous is None:
                    pending[pending_key] = owned = Future()
                    break
            await asyncio.shield(asyncio.wrap_future(previous))
        try:
            with self._lock:
                saved = record.setdefault('read_observations', {})
                cached = None if policy else saved.get(key)
                if policy:
                    saved.pop(key, None)
            response = await self._call(task_id, base, diagnostics=diagnostics, retry_of=retry_of,
                                        reused=cached, refresh_reason=policy['refresh_reason'] if policy else None)
            payload = json.loads(response['result_json'])
            structured = payload.get('structuredContent')
            if payload.get('isError') is not True and isinstance(structured, dict) and structured.get('status') == 'ok':
                with self._lock:
                    if self._tasks.get(task_id) is record:
                        saved[key] = deepcopy(response)
            return response
        finally:
            with self._lock:
                pending.pop(pending_key, None)
                owned.set_result(None)

    async def _call(self, task_id, document, *, diagnostics=None, retry_of=None, reused=None, refresh_reason=None):
        from .gateway_diagnostics import checked_diagnostics, diagnostic_id, response_diagnostics
        override = checked_diagnostics(diagnostics)
        if retry_of is not None:
            diagnostic_id(retry_of)
        if (not isinstance(document, dict) or set(document) != {'call_id', 'name', 'arguments'}
                or not isinstance(document.get('call_id'), str)
                or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,256}', document['call_id'])
                or not isinstance(document.get('name'), str)
                or not isinstance(document['arguments'], dict)):
            raise GatewayError('gateway_request_invalid')
        call_id, name = document['call_id'], document['name']
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                raise GatewayError('gateway_task_not_admitted')
            catalog = record['catalog']
            if name not in catalog['tools']:
                raise GatewayError('gateway_request_invalid')
            exact = record.get('exact_tools', {}).get(name, catalog['tools'][name])
            if 'progressive' in catalog and 'inputSchema' not in exact:
                raise GatewayError('gateway_contract_not_loaded')
            properties = exact.get('inputSchema', {}).get('properties', {})
            consumes_job = 'job_ref' in properties or 'job_ref' in document['arguments']
            if name not in record['allowed_tools']:
                raise GatewayError('gateway_tool_not_admitted')
            context = override if override is not None else record['diagnostics']
            if override is not None and (record['diagnostics'] is None or any(
                    override[key] != record['diagnostics'][key] for key in ('task_id', 'run_id', 'trace_id'))):
                raise ValueError('gateway_diagnostics_binding_changed')
            if call_id in record['started']:
                raise GatewayError('gateway_call_already_started')
            if record.get('failure'):
                raise GatewayError(record['failure'])
            problem = measurement_source_error(
                document['arguments'], record.get('object_tables', ()), record.get('object_ids', ())
            )
            if problem:
                raise GatewayError('gateway_arguments_invalid', validation_errors=[problem])
            operation_key = fingerprint({'name': name, 'arguments': discovery_identity(exact, document['arguments'])})
            stopped = record.get('blocked_requests', {})
            protected = self._is_protected_tool(record, name)
            restricted = protected and record.get('source_stopped', False) and reused is None
            is_explicit_job_retry = (
                name.endswith('fetch_national_measurements')
                and document['arguments'].get('retry_failed') is True
                and isinstance(document['arguments'].get('job_id'), str)
                and bool(document['arguments']['job_id'].strip())
            )
            if not is_explicit_job_retry and not can_repeat(
                operation_key in stopped, restricted, operation_key in record.get('navigation_seen', ()),
                any(k in document['arguments'] for k in ('job_ref', 'job_id', 'preparation_ref')),
                reused is not None,
            ):
                raise GatewayError('gateway_operation_retry_blocked', stopped.get(operation_key))
            if consumes_job:
                job_ref = document['arguments'].get('job_ref')
                if ('job_ref' not in properties or not isinstance(job_ref, str)
                        or job_ref not in record.get('operation_refs', set())):
                    raise GatewayError('gateway_tool_not_admitted')
            if 'preparation_ref' in document['arguments']:
                ref = document['arguments']['preparation_ref']
                if ('preparation_ref' not in properties or not isinstance(ref, str)
                        or ref not in record.get('operation_refs', set())):
                    raise GatewayError('gateway_tool_not_admitted')
            for field in ('view_ref', 'parent_view_ref'):
                if field in document['arguments']:
                    ref = document['arguments'][field]
                    if (field not in properties or not isinstance(ref, str)
                            or ref not in record.get('view_refs', set())):
                        raise GatewayError('gateway_tool_not_admitted')
            view_identity = record.get('view_refs', {}).get(document['arguments'].get('view_ref'))
            require_capacity('mcp_call_count', len(record['started']) + 1, 'gateway_call')
            record['started'].add(call_id)
            if consumes_job:
                # A lost or in-flight reply cannot authorize another poll.
                current_job = document['arguments']['job_ref']
                record.get('current_job_receipts', {}).pop(current_job, None)
                record.setdefault('current_job_requests', {})[current_job] = call_id
            span = {**(context or {}), 'span_id': uuid4().hex, 'tool_call_id': call_id,
                    'tool': name, 'status': 'sending', **({'retry_of': retry_of} if retry_of is not None else {})}
            # Host-owned leaf identity, independent of model-selected call labels.
            span['client_call_id'] = span['span_id']
            if context is not None:
                context = {**context, 'client_call_id': span['client_call_id']}
            record['diagnostic_calls'].append(span)
        arguments = deepcopy(document['arguments'])
        started = time.monotonic()
        dispatch_receipt = None
        hints = exact.get('annotations') or {}
        published_name = str(exact.get('name') or name)
        is_bg_fetch = (
            (name.endswith('fetch_national_measurements') or published_name == 'fetch_national_measurements')
            and arguments.get('background') is True
            and isinstance(arguments.get('job_id'), str)
            and bool(arguments['job_id'].strip())
        )
        try:
            if reused is not None:
                result = json.loads(reused['result_json'])
            else:
                is_measurement_fetch = (
                    name.endswith('prepare_national_measurement_query')
                    or published_name == 'prepare_national_measurement_query'
                    or name.endswith('fetch_national_measurements')
                    or published_name == 'fetch_national_measurements'
                )
                is_sync_prepare = (
                    is_measurement_fetch
                    and (
                        (isinstance(arguments.get('start_time'), str) and isinstance(arguments.get('end_time'), str))
                        or isinstance(arguments.get('job_id'), str)
                        or isinstance(arguments.get('job_ref'), str)
                    )
                )
                if is_sync_prepare and self._managed_job_wait_seconds > 0:
                    stagger_deadline = time.monotonic() + min(self._managed_job_wait_seconds, 120.0)
                    while time.monotonic() < stagger_deadline:
                        with self._lock:
                            active_waits = record.get('active_managed_waits', 0)
                        if active_waits <= 0:
                            break
                        await asyncio.sleep(0.05)
                task_fetch_lock = None
                if is_measurement_fetch:
                    with self._lock:
                        task_fetch_lock = record.get('_measurement_fetch_lock')
                        if task_fetch_lock is None:
                            task_fetch_lock = asyncio.Semaphore(1)
                            record['_measurement_fetch_lock'] = task_fetch_lock
                dispatch_receipt = _DISPATCH_QUEUE.receipt(task_id=task_id, call_id=call_id)
                dispatch_receipt['schema'] = 'capstone-tool-dispatch/1'
                span['dispatch_receipt'] = dispatch_receipt
                read_only = hints.get('readOnlyHint') is True and hints.get('destructiveHint') is not True
                from contextlib import AsyncExitStack, nullcontext
                from .instance_access import frozen_guard
                async with AsyncExitStack() as stack:
                    if task_fetch_lock is not None:
                        await stack.enter_async_context(task_fetch_lock)
                    if is_bg_fetch and self._managed_job_wait_seconds > 0:
                        await self._wait_for_bg_measurement_slot(
                            catalog, arguments['job_id'], context,
                            wait_seconds=self._managed_job_wait_seconds,
                            progress_observer=record.get('progress_observer'),
                        )
                    bg_retry_delays = (5.0, 10.0, 15.0)
                    bg_retry_deadline = time.monotonic() + self._managed_job_wait_seconds
                    bg_attempt = 0
                    while True:
                        async with _DISPATCH_QUEUE.acquire_async(dispatch_receipt, resource='gateway-transport', read_only=read_only):
                            _DISPATCH_QUEUE.record(dispatch_receipt, 'dispatch_started')
                            try:
                                with frozen_guard(catalog, name) if protected else nullcontext():
                                    register = record.get('registered_dispatch')
                                    result = None
                                    if (bg_attempt == 0 and register is not None and read_only
                                            and hints.get('destructiveHint') is False
                                            and hints.get('openWorldHint') is False
                                            and exact.get('progressive', {}).get('provider_id')):
                                        result = await register(self.client, catalog, name, deepcopy(arguments), context,
                                                                operation=f'{task_id}:{call_id}')
                                    if result is None:
                                        result = await self.client.call(name, deepcopy(arguments), catalog,
                                            **({'diagnostics': context} if context is not None else {}))
                            finally:
                                _DISPATCH_QUEUE.record(dispatch_receipt, 'dispatch_ended')
                        if (not is_bg_fetch or bg_attempt >= len(bg_retry_delays)
                                or self._managed_job_wait_seconds <= 0
                                or not self._is_bg_worker_limit_error(name, published_name, arguments, result)):
                            break
                        remaining = bg_retry_deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        await self._wait_for_bg_measurement_slot(
                            catalog, arguments['job_id'], context,
                            wait_seconds=remaining,
                            progress_observer=record.get('progress_observer'),
                        )
                        remaining = bg_retry_deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        await asyncio.sleep(min(bg_retry_delays[bg_attempt], remaining))
                        bg_attempt += 1
            with self._lock:
                span.update(response_diagnostics(result))
                body = result.get('structuredContent', {})
                failed = result.get('isError') is True or isinstance(body, dict) and body.get('status') in {'error', 'failed', 'denied'}
                span['status'] = 'reused' if reused else 'business_error' if failed else 'received'
                if reused:
                    span['reused_from'] = reused['observation'].get('reused_from', reused['observation']['tool_call_id'])
            self._update_bg_measurement_state(name, published_name, arguments, result, failed)
        except asyncio.CancelledError:
            with self._lock:
                span['status'] = 'cancelled'
                if self._is_protected_tool(record, name):
                    record['source_stopped'] = True
            raise
        except GatewayError as error:
            with self._lock:
                span.update(status='adapter_error', failure_phase='gateway_client')
                if error.result_unknown:
                    span['gateway_result'] = 'unknown'
                if str(error) == 'gateway_result_body_unavailable':
                    span['business_response'] = 'unavailable'
                if error.gateway_observed_status is not None:
                    span['gateway_observed_status'] = error.gateway_observed_status
            transient_pre_call = (
                str(error) == 'gateway_transport_failed'
                and not error.result_unknown
                and hints.get('readOnlyHint') is True
                and hints.get('idempotentHint') is True
                and hints.get('destructiveHint') is not True
            )
            protected = self._is_protected_tool(record, name)
            if error.result_unknown and protected and not error.source_limit:
                error.source_limit = {'reason': 'result_unknown', 'retry_after_seconds': 30}
                error.retryable = False
            if error.source_limit and protected:
                # A source-specific pause must leave materialized job results,
                # cancellation and unprotected local status operations available.
                with self._lock:
                    record['source_stopped'] = True
                    span['source_limit'] = dict(error.source_limit)
            elif transient_pre_call:
                error.retryable = True
            elif str(error) in TASK_STOP_ERRORS:
                with self._lock:
                    if self._tasks.get(task_id) is record:
                        record['failure'] = str(error)
            raise
        except Exception:
            with self._lock:
                span['status'] = 'transport_error'
            raise
        finally:
            with self._lock:
                span['duration_ms'] = (time.monotonic() - started) * 1000
        content = result.get('structuredContent', {})
        data = content.get('data', {}) if isinstance(content, dict) else {}
        read_only = hints.get('readOnlyHint') is True and hints.get('destructiveHint') is not True
        raw_wait_seconds = arguments.get('wait_seconds')
        has_job_handle = any(
            isinstance(arguments.get(k), str) and bool(arguments[k].strip())
            for k in ('job_id', 'job_ref')
        )
        can_manage_wait = (
            reused is None
            and read_only
            and not failed
            and self._managed_job_wait_seconds > 0
            and has_job_handle
            and type(raw_wait_seconds) in (int, float)
            and float(raw_wait_seconds) >= 5.0
            and isinstance(content, dict)
            and content.get('status') == 'partial'
            and isinstance(data, dict)
            and _is_active_background_job(data)
        )
        if can_manage_wait:
            progress_observer = record.get('progress_observer')
            loop_started = started
            poll_count = 1
            stalled_polls = 0
            transient_pause_rechecked = False
            last_sig = _job_progress_signature(data)
            with self._lock:
                record['active_managed_waits'] = record.get('active_managed_waits', 0) + 1
            if callable(progress_observer):
                try:
                    progress_observer(_managed_job_progress_event(
                        name, data, poll_count=poll_count, elapsed_seconds=time.monotonic() - loop_started,
                    ))
                except Exception:
                    pass
            try:
                while (
                    isinstance(content, dict)
                    and content.get('status') == 'partial'
                    and isinstance(data, dict)
                    and data.get('state') in {'running', 'queued', 'paused'}
                    and (time.monotonic() - loop_started) < self._managed_job_wait_seconds
                ):
                    state = data.get('state')
                    if state == 'paused':
                        completed = data.get('completed_shards')
                        total = data.get('total_shards')
                        bg_active = data.get('background_running') is True
                        can_recheck_pause = (
                            (bg_active or not transient_pause_rechecked)
                            and stalled_polls <= (5 if bg_active else 1)
                            and data.get('error') is None
                            and data.get('failure') is None
                            and type(completed) is int
                            and type(total) is int
                            and completed < total
                        )
                        if not can_recheck_pause:
                            break
                        if not bg_active:
                            transient_pause_rechecked = True
                        delay = 2.0
                    else:
                        delay = _managed_job_poll_delay(content, data)
                    remaining = self._managed_job_wait_seconds - (time.monotonic() - loop_started)
                    if remaining <= 0:
                        break
                    await asyncio.sleep(min(delay, remaining))
                    try:
                        async with _DISPATCH_QUEUE.acquire_async(dispatch_receipt, resource='gateway-transport', read_only=True):
                            _DISPATCH_QUEUE.record(dispatch_receipt, 'dispatch_started')
                            try:
                                from contextlib import nullcontext
                                from .instance_access import frozen_guard
                                with frozen_guard(catalog, name) if protected else nullcontext():
                                    next_result = await self.client.call(name, deepcopy(arguments), catalog,
                                        **({'diagnostics': context} if context is not None else {}))
                            finally:
                                _DISPATCH_QUEUE.record(dispatch_receipt, 'dispatch_ended')
                    except GatewayError as poll_error:
                        with self._lock:
                            span['managed_poll_error'] = str(poll_error)
                        break
                    result = next_result
                    poll_count += 1
                    with self._lock:
                        span.update(response_diagnostics(result))
                        span['managed_poll_count'] = poll_count
                        body = result.get('structuredContent', {})
                        failed = result.get('isError') is True or isinstance(body, dict) and body.get('status') in {'error', 'failed', 'denied'}
                        span['status'] = 'business_error' if failed else 'received'
                    content = result.get('structuredContent', {})
                    data = content.get('data', {}) if isinstance(content, dict) else {}
                    if failed or not isinstance(content, dict) or content.get('status') != 'partial' or not isinstance(data, dict):
                        break
                    new_state = data.get('state')
                    new_sig = _job_progress_signature(data)
                    if new_sig > last_sig:
                        last_sig = new_sig
                        stalled_polls = 0
                        if callable(progress_observer):
                            try:
                                progress_observer(_managed_job_progress_event(
                                    name, data, poll_count=poll_count, elapsed_seconds=time.monotonic() - loop_started,
                                ))
                            except Exception:
                                pass
                    else:
                        stalled_polls += 1
                    if new_state == 'paused':
                        if new_data_bg := (data.get('background_running') is True):
                            if stalled_polls >= 6:
                                break
                        elif transient_pause_rechecked and stalled_polls >= 1:
                            break
                    elif new_state not in {'running', 'queued'}:
                        break
                    if stalled_polls >= (6 if new_state == 'queued' else 2):
                        break
            except asyncio.CancelledError:
                with self._lock:
                    span['status'] = 'cancelled'
                    span['managed_poll_count'] = poll_count
                    if self._is_protected_tool(record, name):
                        record['source_stopped'] = True
                raise
            finally:
                with self._lock:
                    span['duration_ms'] = (time.monotonic() - started) * 1000
                    span['managed_poll_count'] = poll_count
                    remaining_waits = record.get('active_managed_waits', 1) - 1
                    if remaining_waits <= 0:
                        record.pop('active_managed_waits', None)
                    else:
                        record['active_managed_waits'] = remaining_waits
            content = result.get('structuredContent', {})
            data = content.get('data', {}) if isinstance(content, dict) else {}
        successful = (result.get('isError') is not True and isinstance(content, dict)
                      and content.get('status') in {'ok', 'partial'})
        if (consumes_job and successful
                and (not isinstance(data, dict) or data.get('job_ref') != arguments.get('job_ref'))):
            raise GatewayError('gateway_output_invalid')
        if view_identity and successful:
            expected = view_identity
            if 'objects' in properties and 'expected_model_revision' in properties:
                expected = {key: value for key, value in expected.items() if key not in ('schema', 'model_ref')}
                if arguments.get('expected_model_revision') != expected['model_revision']:
                    raise GatewayError('gateway_output_invalid')
            if (not isinstance(data, dict) or data.get('view_ref') != arguments['view_ref']
                    or any(data.get(key) != value for key, value in expected.items())
                    or ('stream' in arguments and data.get('stream') != arguments['stream'])):
                raise GatewayError('gateway_output_invalid')
        body = encode(result).decode()
        from .gateway_diagnostics import service_bus_calls
        observation = {'kind': 'external_gateway_observation', 'task_id': task_id,
            'service_bus_calls': service_bus_calls(result),
            'parent_attempt_id': record['attempt_id'], 'tool_call_id': call_id, 'tool': name,
            'catalog_revision': catalog['revision'], 'tool_schema_sha256': catalog['tool_hashes'][name],
            'arguments_sha256': fingerprint(arguments), 'output_sha256': sha256(body.encode()).hexdigest(),
            'observed_at': reused['observation']['observed_at'] if reused else datetime.now(timezone.utc).isoformat(),
            **({'reused_from': reused['observation'].get('reused_from', reused['observation']['tool_call_id'])} if reused else {}),
            **({'refresh_reason': refresh_reason} if refresh_reason else {})}
        response = {'result_json': body, 'is_error': failed, 'observation': observation}
        if dispatch_receipt is not None:
            response['dispatch_receipt'] = deepcopy(dispatch_receipt)
        hints = exact.get('annotations') or {}
        read_only_verified = hints.get('readOnlyHint') is True and hints.get('destructiveHint') is not True
        contract_rev = (
            exact['progressive']['tool_contract_revision']
            if isinstance(exact.get('progressive'), dict)
            and isinstance(exact['progressive'].get('tool_contract_revision'), str)
            else catalog['tool_hashes'][name]
        )
        try:
            encoded_args = encode(arguments)
            bounded_args = json.loads(encoded_args) if len(encoded_args) <= 16384 else None
            args_truncated = len(encoded_args) > 16384
        except (TypeError, ValueError):
            bounded_args = None
            args_truncated = True
        call_trace = {
            'tool_call_id': call_id,
            'registered_tool_name': name,
            'tool_name': str(exact.get('name') or name),
            'read_only_verified': read_only_verified,
            'status': 'error' if failed else 'ok',
            'reused': reused is not None,
            'catalog_revision': catalog['revision'],
            'tool_contract_revision': contract_rev,
            'arguments_sha256': observation['arguments_sha256'],
            'output_sha256': observation['output_sha256'],
            'observed_at': observation['observed_at'],
            'arguments': bounded_args,
            **({'arguments_truncated': True} if args_truncated else {}),
            **({'response_schema_summary': summary}
               if (summary := _summarize_response_schema(content)) is not None else {}),
        }
        require_capacity('mcp_frame_bytes', len(encode(response)), 'gateway_envelope')
        binding_catalog = catalog
        if 'progressive' in catalog:
            # Only declared response continuations justify loading another
            # contract here. Never load schemas for arbitrary business rows.
            targets = set()
            for action in self.view_bindings.candidate_actions(result):
                candidates = [n for n, tool in catalog['tools'].items()
                              if action['tool'] in (n, tool['name']) and n in record['allowed_tools']]
                if len(candidates) == 1:
                    targets.add(candidates[0])
            missing = sorted(targets - record.get('exact_tools', {}).keys())
            for start in range(0, len(missing), limits.tool_active_count):
                try:
                    await self.resolve_contracts(task_id, missing[start:start + limits.tool_active_count])
                except GatewayError as error:
                    # A metadata failure must not erase an already returned
                    # source result. Unresolved continuations remain unbound.
                    span['continuation_contract_error'] = str(error)
                    break
            binding_catalog = {**catalog, 'tools': {**catalog['tools'], **record.get('exact_tools', {})}}
        manifest = self.view_bindings.observe(name, arguments, result, binding_catalog)
        classify_contract = getattr(self.client, 'contract_context_entry', None)
        contract_entry = classify_contract(name, arguments, result, catalog) if classify_contract else None
        with self._lock:
            if self._tasks.get(task_id) is not record:
                raise GatewayError('gateway_task_not_admitted')
            record['issued'][call_id] = {'response': deepcopy(response), 'arguments': arguments, 'trace': deepcopy(call_trace)}
            # Keep only IDs here. The verified trace already lives in issued.
            record.setdefault('pending_trace_ids', {})[call_id] = None
            self._remember_contract_context(contract_entry)
            bg_worker_limited = is_bg_fetch and self._is_bg_worker_limit_error(name, published_name, arguments, result)
            if isinstance(content, dict):
                if navigation_state(content) is not None:
                    record.setdefault('navigation_seen', set()).add(operation_key)
                if retry_prohibited(content) and not bg_worker_limited:
                    from .instance_access import cooldown_seconds
                    if self._is_protected_tool(record, name) and cooldown_seconds(result):
                        record['source_stopped'] = True
                    provenance = content.get('provenance')
                    record.setdefault('blocked_requests', {})[operation_key] = (
                        provenance.get('request_id') if isinstance(provenance, dict) else None)
            # A partial answer can contain an uncertain failed operation.
            # Replay policy is declared execution state, independent of the
            # aggregate success flag. Inspect declared gaps, never business rows.
            from .native_tool_diagnostics import tool_execution_diagnostics
            candidates = [result]
            gaps = content.get('gaps') if isinstance(content, dict) else None
            if isinstance(gaps, list):
                candidates.extend({**content, 'gaps': [gap]} for gap in gaps if isinstance(gap, dict))
            for candidate in candidates:
                if bg_worker_limited:
                    break
                diagnostic = tool_execution_diagnostics(candidate)
                if diagnostic is not None and (diagnostic.get('automatic_retry') is False or
                        diagnostic.get('result_state') == 'unknown' and (
                            diagnostic.get('request_sent') is True or diagnostic.get('remote_execution_possible') is True)):
                    provenance = content.get('provenance', {}) if isinstance(content, dict) else {}
                    record.setdefault('blocked_requests', {})[operation_key] = (
                        provenance.get('request_id') if isinstance(provenance, dict) else None)
                    break
            if successful and isinstance(data, dict) and data.get('state') != 'failed':
                tables = record.setdefault('object_tables', set())
                if len(tables) < 4096:
                    tables.update(declared_object_tables(content))
                object_ids = record.setdefault('object_ids', set())
                if len(object_ids) < 4096:
                    object_ids.update(declared_object_ids(content))
                # Only explicit operation references at the result's data root
                # grant access. Business rows and nested objects never do.
                from .data_gateway_views import view_references
                from .structural_context import merge_gateway_reference
                views = view_references(manifest, data, arguments, properties, binding_catalog, view_identity)
                references = [(field, data.get(field), {}) for field in ('job_ref', 'preparation_ref')]
                references.extend(('view_ref', ref, {'view_identity': identity}) for ref, identity in views.items())
                for field, ref, extra in references:
                    if isinstance(ref, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,512}', ref):
                        issued = record.setdefault('issued_operations', {})
                        require_capacity('context_references', len(issued) + ((field, ref) not in issued), 'gateway_operation')
                        if len(issued) >= 64 and (field, ref) not in issued:
                            raise GatewayError('gateway_output_invalid')
                        item = {'kind': field, 'ref': ref, **extra}
                        if field == 'view_ref':
                            scoped = record.setdefault('view_refs', {})
                            old = {'kind': field, 'ref': ref, 'view_identity': scoped[ref]} if ref in scoped else None
                            try:
                                item = merge_gateway_reference(old, item)
                            except ValueError as error:
                                raise GatewayError('gateway_output_invalid') from error
                            scoped[ref] = item['view_identity']
                        else:
                            record.setdefault('operation_refs', set()).add(ref)
                        issued[field, ref] = item
                        if field == 'job_ref' and not reused:
                            # Keep all observations, but let only the latest
                            # request authorize a new action. A late running
                            # response must not revive a completed operation.
                            latest = record.get('current_job_requests', {}).get(ref)
                            if latest == (call_id if consumes_job else None):
                                record.setdefault('current_job_receipts', {})[ref] = call_id
        if successful and record.get('map_observer') is not None:
            import logging
            import sqlite3
            try:
                await asyncio.to_thread(record['map_observer'], content, observation)
            except (sqlite3.Error, OSError):
                logging.getLogger(__name__).exception('Could not update the gateway discovery map')
        if record.get('dossier_observer') is not None and isinstance(content, dict):
            import logging
            import sqlite3
            try:
                await asyncio.to_thread(record['dossier_observer'], content, observation, call_trace)
            except (sqlite3.Error, OSError, ValueError, TypeError):
                logging.getLogger(__name__).exception('Could not update the gateway instance dossier')
        return response

    def response_loss(self, task_id, call_id, name):
        """Project a host-owned diagnostic without business results or credentials."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                return None
            for span in reversed(record['diagnostic_calls']):
                if (span['tool_call_id'] == call_id and span['tool'] == name
                        and span.get('business_response') == 'unavailable'):
                    catalog = record['catalog']
                    return {
                        'gateway_observed_status': span.get('gateway_observed_status', 'unknown'),
                        'business_response': 'unavailable',
                        'automatic_retry': False,
                        'catalog_revision': catalog['revision'],
                        'instance_id': (catalog.get('instance') or {}).get('instance_id'),
                    }
        return None

    def diagnostic_calls(self, task_id):
        """Host reads before revoke; durable event persistence is the host's job."""
        with self._lock:
            return deepcopy(self._tasks.get(task_id, {}).get('diagnostic_calls', []))

    def verify(self, task_id, call_id, name, observation, result_json):
        with self._lock:
            issued = self._tasks.get(task_id, {}).get('issued', {}).get(call_id)
            expected = issued['response'] if issued else None
            receipt = {key: value for key, value in observation.items() if key != 'native_research_source'}
            return bool(expected and expected['observation'] == receipt
                        and observation['tool'] == name and expected['result_json'] == result_json)

    def verified_arguments(self, task_id, call_id, name, observation, result_json):
        """Read private original arguments only for this host's exact receipt."""
        with self._lock:
            if not self.verify(task_id, call_id, name, observation, result_json):
                raise GatewayError('gateway_observation_not_issued')
            return deepcopy(self._tasks[task_id]['issued'][call_id]['arguments'])

    def verified_call_trace(self, task_id, call_id):
        """Return and mark emitted the sanitized host trace for one verified gateway call."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                return None
            issued = record.get('issued', {}).get(call_id)
            trace = issued.get('trace') if isinstance(issued, dict) else None
            if trace is None:
                return None
            record.get('pending_trace_ids', {}).pop(call_id, None)
            return deepcopy(trace)

    def has_pending_call_traces(self, task_id):
        with self._lock:
            return bool(self._tasks.get(task_id, {}).get('pending_trace_ids'))

    def drain_unemitted_call_traces(self, task_id, *, limit: int = 64):
        """Drain gateway call traces invoked via composed programs that were not directly emitted."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                return []
            from itertools import islice
            pending = record.get('pending_trace_ids', {})
            ids = list(islice(pending, limit))
            for cid in ids:
                del pending[cid]
            return [deepcopy(record['issued'][cid]['trace']) for cid in ids]
