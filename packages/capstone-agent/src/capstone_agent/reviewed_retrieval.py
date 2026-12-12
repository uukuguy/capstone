"""Trusted application adapter for selected, reviewed, read-only Thread calls.

The application supplies policy checks and its private review ledger. Never
accept callbacks, approval receipts, or prior results from an untrusted client.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
import re

from .data_gateway_mcp import GatewayError, encode, fingerprint
from .thread_gateway_calls import extract_thread_gateway_calls


@dataclass(frozen=True)
class Selection:
    step_id: str
    call_id: str
    parameters: tuple[str, ...] = ()
    required_columns: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    # An observation can support evidence of presence, never absence or rank.
    observation_only: bool = False


@dataclass(frozen=True)
class Grant:
    """Resolved by the host against current permissions and source metadata."""
    scope_revision: str
    snapshot_revision: str | None = None


class _RunAuthorizationExpired(PermissionError):
    """The Thread or the application approval no longer authorizes this run."""


def _selected_calls(service, thread, attempt, selections):
    if not thread or not attempt or not 1 <= len(selections) <= 32:
        raise ValueError('invalid selection')
    ids, wanted = set(), set()
    for item in selections:
        if (not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}', item.step_id)
                or item.step_id in ids or not item.call_id or item.call_id in wanted
                or not set(item.depends_on) <= ids or type(item.observation_only) is not bool):
            raise ValueError('invalid step or dependency')
        ids.add(item.step_id)
        wanted.add(item.call_id)
    selected = {}
    cursor = None
    while True:
        page = extract_thread_gateway_calls(service, thread, attempt_id=attempt, cursor=cursor)
        for trace in page['items']:
            call = trace['tool_call_id']
            if call in wanted:
                if call in selected or fingerprint(trace['arguments']) != trace['arguments_sha256']:
                    raise ValueError('ambiguous or changed trace')
                selected[call] = trace
        cursor = page['next_cursor']
        if not cursor:
            if not page['complete'] or selected.keys() != wanted:
                raise ValueError('incomplete selection')
            return selected


def _resolve(service, thread, attempt, selections, purpose_revision):
    if not isinstance(purpose_revision, str) or not purpose_revision.strip():
        raise ValueError('application method revision required')
    calls = _selected_calls(service, thread, attempt, selections)
    steps = []
    for item in selections:
        trace = calls[item.call_id]
        if not set(item.parameters) <= trace['arguments'].keys():
            raise ValueError('unknown parameter')
        steps.append({**asdict(item), **{k: trace[k] for k in (
            'event_seq', 'trace_index', 'connection_id', 'instance_id',
            'registered_tool_name', 'tool_contract_revision', 'arguments_sha256', 'output_sha256')}})
    method = {'schema': 'capstone-reviewed-retrieval/1', 'thread_id': thread,
              'attempt_id': attempt, 'purpose_revision': purpose_revision, 'steps': steps}
    return {**method, 'method_sha256': fingerprint(method)}, calls


@contextmanager
def _source(step, open_artifact):
    if step['spilled']:
        ref = step['artifact_ref']
        if ref['sha256'] != step['result_sha256'] or ref['scope'] != 'temporary_gateway_result':
            raise ValueError('invalid spill reference')
        with open_artifact(ref['artifact_id']) as (stream, digest, _, length):
            if digest != ref['sha256'] or length != ref['byte_length']:
                raise ValueError('changed artifact')
            yield stream
    else:
        data = encode(step['result'])
        if sha256(data).hexdigest() != step['result_sha256']:
            raise ValueError('changed inline result')
        yield BytesIO(data)


def _publish(uploads, thread, step, open_artifact):
    """Promote a bounded inline result or a streamed, verified spill object."""
    digest = step['result_sha256']
    length = step['provenance']['byte_length']
    if not re.fullmatch('[0-9a-f]{64}', digest) or type(length) is not int or length < 1:
        raise ValueError('invalid result metadata')
    state = uploads.begin(thread, f'gateway-{digest}.json', length, 'gateway_' + digest)
    resource = state['resource']
    if not resource:
        with _source(step, open_artifact) as stream:
            actual = sha256()
            for i, start in enumerate(range(0, length, state['chunk_bytes'])):
                count = min(state['chunk_bytes'], length - start)
                chunk = stream.read(count)
                if len(chunk) != count:
                    raise ValueError('short result')
                actual.update(chunk)
                if state['part_sha256'].get(str(i)) != sha256(chunk).hexdigest():
                    uploads.part(thread, state['upload_id'], i, chunk)
            if stream.read(1) or actual.hexdigest() != digest:
                raise ValueError('result digest mismatch')
        resource = uploads.complete(thread, state['upload_id'])
    if resource['sha256'] != digest or resource['thread_id'] != thread or resource['size_bytes'] != length:
        raise ValueError('published digest mismatch')
    return resource


class ReviewedRetrieval:
    """Use one instance per authenticated application request.

    authorize() checks Thread access. resolve_grant() rechecks the exact
    rendered request and returns a Grant or raises PermissionError. review()
    looks up the application's approved method and parameter scope.
    """

    def __init__(self, *, service, uploads, authorize, resolve_grant, review, execute, open_artifact):
        self.service, self.uploads = service, uploads
        self.authorize, self.resolve_grant, self.review = authorize, resolve_grant, review
        self.execute, self.open_artifact = execute, open_artifact

    def candidate(self, thread, attempt, selections, purpose_revision):
        if self.authorize(thread, attempt) is not True:
            raise PermissionError('thread access denied')
        return _resolve(self.service, thread, attempt, selections, purpose_revision)[0]

    def replay(self, thread, attempt, selections, purpose_revision, *, parameters=None,
               rehearsal=False, prior=None):
        if self.authorize(thread, attempt) is not True:
            raise PermissionError('thread access denied')
        method, calls = _resolve(self.service, thread, attempt, selections, purpose_revision)
        version = method['method_sha256']
        values = parameters if parameters is not None else {}
        if not isinstance(values, dict) or not values.keys() <= {s.step_id for s in selections}:
            raise ValueError('unknown parameter step')
        for spec in selections:
            overrides = values.get(spec.step_id, {})
            if not isinstance(overrides, dict) or not overrides.keys() <= set(spec.parameters):
                raise ValueError('unapproved parameter')
        if type(rehearsal) is not bool or (rehearsal and (values or prior)):
            raise ValueError('rehearsal requires original inputs')
        approval = None if rehearsal else self.review(version, values)
        if not rehearsal and (not isinstance(approval, str) or not approval.strip()):
            raise PermissionError('method not approved')

        def check_run_authorization():
            try:
                if self.authorize(thread, attempt) is not True:
                    raise PermissionError
                if not rehearsal and self.review(version, values) != approval:
                    raise PermissionError
            except PermissionError as exc:
                raise _RunAuthorizationExpired('run authorization changed') from exc

        previous = prior['steps'] if prior and prior.get('method_sha256') == version and (
            prior.get('approval') == approval) else {}
        steps = {}
        for spec in selections:
            check_run_authorization()
            key = spec.step_id
            if any(steps[k]['status'] != 'ok' for k in spec.depends_on):
                steps[key] = {'status': 'blocked', 'reason': 'dependency_unavailable'}
                continue
            overrides = values.get(key, {})
            trace = calls[spec.call_id]
            args = {**trace['arguments'], **overrides}
            upstream = {k: steps[k]['input_sha256'] + steps[k]['resource']['sha256'] for k in spec.depends_on}
            try:
                steps[key] = self._run_step(thread, spec, trace, args, upstream, previous.get(key),
                                            check_run_authorization)
            except _RunAuthorizationExpired:
                raise
            except PermissionError:
                steps[key] = {'status': 'blocked', 'reason': 'access_or_integrity'}
            except (ValueError, OSError, KeyError, OverflowError) as exc:
                steps[key] = {'status': 'failed', 'reason': str(exc) if isinstance(exc, GatewayError)
                              else 'result_unavailable'}
        # A later step may have outlived an earlier source's authorization or
        # snapshot. Recheck successful steps in dependency order before return.
        for spec in selections:
            check_run_authorization()
            key = spec.step_id
            if steps[key]['status'] != 'ok':
                continue
            if any(steps[dep]['status'] != 'ok' for dep in spec.depends_on):
                steps[key] = {'status': 'blocked', 'reason': 'dependency_unavailable'}
                continue
            trace = calls[spec.call_id]
            args = {**trace['arguments'], **values.get(key, {})}
            saved = steps[key]['inputs']
            expected = Grant(saved['scope_revision'], saved['snapshot_revision'])
            try:
                if self.resolve_grant(trace, args) != expected:
                    raise PermissionError
            except PermissionError:
                steps[key] = {'status': 'blocked', 'reason': 'access_or_integrity'}
            except (ValueError, OSError, KeyError, OverflowError) as exc:
                steps[key] = {'status': 'failed', 'reason': str(exc) if isinstance(exc, GatewayError)
                              else 'result_unavailable'}
        check_run_authorization()
        return {'schema': 'capstone-reviewed-run/1', 'method_sha256': version,
                'approval': approval, 'thread_id': thread, 'attempt_id': attempt,
                'status': 'ready' if all(x['status'] == 'ok' for x in steps.values()) else 'partial',
                'steps': steps}

    def _run_step(self, thread, spec, trace, args, upstream, previous, check_run_authorization):
        grant = self.resolve_grant(trace, args)
        if (not isinstance(grant, Grant) or not isinstance(grant.scope_revision, str)
                or not grant.scope_revision.strip()
                or (grant.snapshot_revision is not None and (
                    not isinstance(grant.snapshot_revision, str) or not grant.snapshot_revision.strip()))):
            raise PermissionError
        check_run_authorization()
        inputs = {'step_id': spec.step_id, 'arguments_sha256': fingerprint(args),
                  'scope_revision': grant.scope_revision, 'snapshot_revision': grant.snapshot_revision,
                  'dependencies': upstream}
        key = fingerprint(inputs)
        if (grant.snapshot_revision and previous and previous.get('status') == 'ok'
                and previous['input_sha256'] == key):
            ref = previous['resource']
            try:
                current = self.uploads.published(thread, ref['resource_id'], version=ref['version'])
            except (ValueError, FileNotFoundError, KeyError):
                current = None
            if self.resolve_grant(trace, args) != grant:
                raise PermissionError
            check_run_authorization()
            if current == ref:
                return {**previous, 'reused': True}
        request = {'step_id': spec.step_id, 'connection_id': trace['connection_id'],
                   'tool_name': trace['registered_tool_name'],
                   'expected_instance_id': trace['instance_id'],
                   'expected_contract_revision': trace['tool_contract_revision'],
                   'required_columns': list(spec.required_columns),
                   'require_complete': not spec.observation_only,
                   'allow_artifact_spillover': True,
                   'args_template': {name: '${arg' + str(i) + '}' for i, name in enumerate(args)}}
        receipt = self.execute({'steps': [request], 'params': {
            'arg' + str(i): v for i, v in enumerate(args.values())}})
        check_run_authorization()
        entry, = receipt['steps']
        if not receipt['ok'] or entry['status'] != 'ok':
            return {'status': 'failed', 'reason': entry.get('drift_reason') or entry['status']}
        provenance = entry['provenance']
        if (entry['step_id'] != spec.step_id or entry['tool_name'] != request['tool_name']
                or provenance['connection_id'] != request['connection_id']
                or provenance['instance_id'] != request['expected_instance_id']
                or provenance['contract_revision'] != request['expected_contract_revision']
                or entry['coverage'] not in (('unknown', 'complete') if spec.observation_only else ('complete',))):
            raise ValueError('receipt does not match request')
        if self.resolve_grant(trace, args) != grant:
            raise PermissionError
        check_run_authorization()
        resource = _publish(self.uploads, thread, entry, self.open_artifact)
        check_run_authorization()
        if self.resolve_grant(trace, args) != grant:
            raise PermissionError
        return {'status': 'ok', 'input_sha256': key, 'inputs': inputs, 'reused': False,
                'resource': resource, 'provenance': provenance, 'coverage': entry['coverage'],
                'observation_only': spec.observation_only}
