"""Protocol tests: no gateway repository or credentials are required."""
import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from capstone_agent.data_gateway_mcp import DataGatewayMcp, GatewayError, InitializedGatewaySession, fingerprint


EXTENSION = 'data-gateway/progressive-discovery'


def progressive_gateway(tmp_path, *, output=True, extra=False):
    path = tmp_path / 'connection.json'
    path.write_text(json.dumps({'transport': 'streamable-http', 'url': 'http://gateway.test/mcp',
                               'headers': {'Authorization': 'Bearer secret-canary'}}))
    path.chmod(0o600)
    schemas = {'input_schema': {'type': 'object', 'properties': {'value': {'type': 'integer'}},
                                'required': ['value'], 'additionalProperties': False},
               'output_schema': {'type': 'object', 'required': ['value']} if output else None,
               'usage': {'purpose': 'Reusable source action'}}
    item = {'name': 'new_action', 'id': 'action', 'provider_id': 'provider', 'registration_id': 'reg',
            'toolset_id': 'set', 'tool_key': 'k' * 64, 'tool_contract_revision': 't' * 64,
            'summary_revision': 's' * 64, 'effects': {'readOnlyHint': True, 'destructiveHint': False,
                'openWorldHint': False}, 'capability': {'semantics': {'purpose': 'Read a value'}},
            'output_schema_state': 'declared' if output else 'absent',
            'section_fingerprints': {s: fingerprint(v) for s, v in schemas.items()}}
    declaration = {'version': '1', 'identity': {'schema_version': 1, 'instance_id': 'instance',
        'instance_name': 'Local', 'offline': False, 'environment': {'id': 'local', 'label': 'Local'},
        'data_source': {'label': 'Source'}}, 'access_view_id': 'view', 'publication_revision': 'pub',
        'fingerprint_version': 'canonical-json-sha256/1', 'transport': 'resources/read',
        'request_encoding': 'base64url-unpadded-utf8-json',
        'entries': {op: {'uri_template': 'gateway://discovery/v1/' + op + '/{request}',
                        'input_schema': {'type': 'object'}} for op in ('catalog', 'contracts', 'check')},
        'limits': {'catalog_items': 50, 'catalog_bytes': 131072, 'batch_items': 8,
                   'batch_bytes': 524288, 'request_bytes': 16384}}
    entries = [item]
    if extra:
        entries.append({**deepcopy(item), 'name': 'following_action', 'id': 'following', 'tool_key': 'f' * 64})
    class Session:
        def __init__(self):
            self.requests = []
            self.corrupt = False
            self.changed = False
            self.page_mode = False
            self.response_view = 'view'
            self.contract_failure = False
            self.providers = []
            self.provider_drift = False
            self.corrupt_usage = False
            self.slice_views = None
            self.slice_views_set = False
            self.slice_views_drift = False
            self.verified_view_summary = None
            self.verified_view_summary_set = False
            self.verified_view_summary_drift = False
        async def list_tools(self, **kwargs):
            pytest.fail('Progressive path must not call tools/list')
        async def call_tool(self, *args, **kwargs):
            pytest.fail('High-level SDK call_tool can trigger tools/list')
        async def read_resource(self, uri):
            from base64 import urlsafe_b64decode
            op, encoded = str(uri).split('/')[-2:]
            args = json.loads(urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
            self.requests.append((op, args))
            packet = {'protocol_version': '1', 'status': 'ok', 'publication_revision': 'other' if self.changed else declaration['publication_revision'],
                      'access_view_id': self.response_view, 'source_accessed': False}
            if op == 'catalog':
                packet.update(view='tools', items=deepcopy(entries), providers=deepcopy(self.providers), total=len(entries), truncated=False, next_cursor=None)
                if self.slice_views_set:
                    packet['slice_views'] = deepcopy(self.slice_views)
                if self.verified_view_summary_set:
                    packet['verified_view_summary'] = deepcopy(self.verified_view_summary)
                if self.page_mode:
                    packet.update(total=2, truncated=True, next_cursor='c' * 300)
                if self.provider_drift and args.get('cursor'):
                    packet['providers'] = []
                if self.slice_views_drift and args.get('cursor'):
                    packet['slice_views'] = 'Changed slice rule'
                if self.verified_view_summary_drift and args.get('cursor'):
                    packet['verified_view_summary'] = {'total_verified': 0}
            elif op == 'check':
                packet.update(changed=self.changed)
            else:
                packet['items'] = [{**deepcopy(next(e for e in entries if e['tool_key'] == request['tool_key'])), 'status': 'ok',
                    'sections': {s: deepcopy(schemas[s]) for s in request['sections']}} for request in args['requests']]
                if self.corrupt:
                    packet['items'][0]['sections']['input_schema'] = {'type': 'null'}
                if self.corrupt_usage:
                    packet['items'][0]['sections']['usage'] = {'purpose': 'Unverified change'}
                if self.contract_failure:
                    packet.update(status='error', error={'code': 'publication_changed'})
            return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])
        async def send_request(self, request, result_type):
            from mcp.types import CallToolResult, TextContent
            self.requests.append(('tools/call', request.model_dump(by_alias=True, exclude_none=True)))
            return CallToolResult(content=[TextContent(type='text', text='value')], structuredContent={'value': 4})
    session = Session()
    @asynccontextmanager
    async def connect():
        yield InitializedGatewaySession(session, '', {}, declaration['identity'], declaration)
    client = DataGatewayMcp(path, {'schema': 'capstone-data-gateway/2', 'resource_id': 'data-gateway',
                                 'namespace': 'data_gateway_', 'admission': 'trusted-service-safe-effects'}, connect=connect)
    return client, session, declaration


def test_changed_progressive_publication_remains_admitted_after_refresh(tmp_path):
    client, session, declaration = progressive_gateway(tmp_path)
    first = asyncio.run(client.prepare())
    names = ['data_gateway_new_action']
    assert asyncio.run(client.exact_contracts(names, first))
    session.requests.clear()
    declaration['publication_revision'] = 'pub-next'
    second = asyncio.run(client.refresh_catalog(first))
    assert second['revision'] != first['revision']
    assert asyncio.run(client.refresh_catalog(second)) == second
    assert asyncio.run(client.exact_contracts(names, second))
    assert [request['publication_revision'] for op, request in session.requests if op == 'contracts'] == ['pub-next']


def test_progressive_prepare_contains_metadata_without_fake_schema(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    catalog = asyncio.run(client.prepare())
    tool = catalog['tools']['data_gateway_new_action']
    assert 'inputSchema' not in tool and 'outputSchema' not in tool
    assert catalog['progressive']['publication_revision'] == 'pub'
    assert all(op == 'catalog' for op, _ in session.requests)


def test_progressive_provider_rules_are_frozen_with_admitted_provider_identity(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    session.providers = [{'id': 'provider', 'self_description': {'version': 'provider-description/1',
                          'runtime_rules': {'selection': 'Use the requested scope.'}}},
                         {'id': 'hidden-provider', 'self_description': {'purpose': 'Private capability'}}]
    first = asyncio.run(client.prepare())
    assert first['providers'] == session.providers[:1]
    session.providers[0]['self_description']['runtime_rules']['selection'] = 'Changed declaration'
    second = asyncio.run(client.prepare())
    assert first['providers'][0]['self_description']['runtime_rules']['selection'] == 'Use the requested scope.'
    assert first['revision'] != second['revision']


def test_exact_selected_usage_is_verified_and_retained_as_metadata(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    catalog = asyncio.run(client.prepare())
    resolved = asyncio.run(client.exact_contracts(['data_gateway_new_action'], catalog))
    assert resolved['data_gateway_new_action']['usage'] == {'purpose': 'Reusable source action'}
    assert 'usage' in [args for op, args in session.requests if op == 'contracts'][0]['requests'][0]['sections']


def test_provider_drift_between_catalog_pages_is_rejected(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    session.providers = [{'id': 'provider', 'self_description': {'purpose': 'Original'}}]
    session.page_mode = session.provider_drift = True
    with pytest.raises(ValueError, match='gateway_publication_changed'):
        asyncio.run(client.prepare())


@pytest.mark.parametrize('providers', [None, {}, [{'id': 'same'}, {'id': 'same'}], [{'id': ''}]])
def test_malformed_provider_identity_is_not_admitted(tmp_path, providers):
    client, session, _ = progressive_gateway(tmp_path)
    session.providers = providers
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.prepare())


def test_unverified_usage_never_reaches_execution(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    catalog = asyncio.run(client.prepare())
    session.corrupt_usage = True
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.call('data_gateway_new_action', {'value': 4}, catalog))
    assert not any(op == 'tools/call' for op, _ in session.requests)


@pytest.mark.parametrize('output', [True, False])
def test_selected_exact_contract_and_first_execution_never_list_tools(tmp_path, output):
    client, session, _ = progressive_gateway(tmp_path, output=output)
    async def run():
        catalog = await client.prepare()
        await client.call('data_gateway_new_action', {'value': 4}, catalog)
        await client.call('data_gateway_new_action', {'value': 4}, catalog)
    asyncio.run(run())
    loads = [args for op, args in session.requests if op == 'contracts']
    assert len(loads) == 1
    assert loads[0]['requests'][0]['sections'] == (['usage', 'input_schema', 'output_schema'] if output else ['usage', 'input_schema'])
    calls = [args for op, args in session.requests if op == 'tools/call']
    assert len(calls) == 2
    assert calls[0]['params']['_meta'][EXTENSION]['expected_publication_revision'] == 'pub'


def test_corrupt_section_is_rejected_before_execution(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    async def run():
        catalog = await client.prepare()
        session.corrupt = True
        with pytest.raises(ValueError, match='gateway_catalog_invalid'):
            await client.call('data_gateway_new_action', {'value': 4}, catalog)
    asyncio.run(run())
    assert not any(op == 'tools/call' for op, _ in session.requests)


def test_invalid_input_never_dispatches(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    async def run():
        catalog = await client.prepare()
        with pytest.raises(ValueError, match='gateway_arguments_invalid'):
            await client.call('data_gateway_new_action', {'value': 'wrong'}, catalog)
    asyncio.run(run())
    assert not any(op == 'tools/call' for op, _ in session.requests)


def test_task_contract_resolution_preserves_frozen_metadata_and_grants(tmp_path):
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    client, session, _ = progressive_gateway(tmp_path)
    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        access.bind('task', 'attempt', {'data_gateway_new_action'})
        result = await access.resolve_contracts('task', ['data_gateway_new_action'])
        assert result['catalog_revision'] == catalog['revision']
        assert 'inputSchema' in result['tools']['data_gateway_new_action']
        assert 'inputSchema' not in access.frozen_catalog(catalog['revision'])['tools']['data_gateway_new_action']
        assert not access._tasks['task']['issued']
        assert access.validate_batch('task', [{'name': 'data_gateway_new_action', 'arguments': {'value': 4}}])['valid']
        with pytest.raises(ValueError, match='gateway_tool_not_admitted'):
            await access.resolve_contracts('task', ['ungranted'])
    asyncio.run(run())


@pytest.mark.parametrize('kind', ['authorization', 'publication'])
def test_changed_contract_response_never_dispatches(tmp_path, kind):
    client, session, _ = progressive_gateway(tmp_path)
    async def run():
        catalog = await client.prepare()
        if kind == 'authorization':
            session.response_view = 'different'
        else:
            session.changed = True
        with pytest.raises(ValueError, match='gateway_publication_changed'):
            await client.call('data_gateway_new_action', {'value': 4}, catalog)
    asyncio.run(run())
    assert not any(op == 'tools/call' for op, _ in session.requests)


def test_long_cursor_is_forwarded_but_repeated_page_is_rejected(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    session.page_mode = True
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.prepare())
    assert len(session.requests) == 2
    assert session.requests[-1][1]['cursor'] == 'c' * 300


def test_malformed_supported_handshake_is_not_silently_downgraded(tmp_path):
    client, session, declaration = progressive_gateway(tmp_path)
    declaration['entries']['catalog']['uri_template'] = 'file:///private/{request}'
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.prepare())
    assert not session.requests


@pytest.mark.parametrize('extra', [False, True])
def test_progressive_observation_preserves_exact_continuation_binding(tmp_path, extra):
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    client, session, _ = progressive_gateway(tmp_path, extra=extra)
    target = 'following_action' if extra else 'new_action'
    original = session.send_request
    async def with_action(*args):
        response = await original(*args)
        response.structuredContent['status'] = 'ok'
        response.structuredContent['data'] = {'state': 'preparing', 'next_action': {
            'tool': target, 'arguments': {'value': 5}}}
        return response
    session.send_request = with_action
    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        access.bind('task', 'attempt', set(catalog['tools']))
        await access.resolve_contracts('task', ['data_gateway_new_action'])
        await access.call('task', {'call_id': 'one', 'name': 'data_gateway_new_action', 'arguments': {'value': 4}})
        assert access.view_bindings.action({'value': 5}) == {'tool': target, 'arguments': {'value': 5}}
    asyncio.run(run())


def test_continuation_metadata_failure_preserves_completed_source_observation(tmp_path):
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    client, session, _ = progressive_gateway(tmp_path, extra=True)
    original = session.send_request
    async def with_action(*args):
        response = await original(*args)
        response.structuredContent.update(status='ok', data={'next_action': {
            'tool': 'following_action', 'arguments': {'value': 5}}})
        session.contract_failure = True
        return response
    session.send_request = with_action
    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        access.bind('task', 'attempt', set(catalog['tools']))
        await access.resolve_contracts('task', ['data_gateway_new_action'])
        response = await access.call('task', {'call_id': 'one', 'name': 'data_gateway_new_action', 'arguments': {'value': 4}})
        assert response['is_error'] is False and 'one' in access._tasks['task']['issued']
        assert access.view_bindings.action({'value': 5}) is None
        assert access._tasks['task']['diagnostic_calls'][0]['continuation_contract_error'] == 'gateway_publication_changed'
    asyncio.run(run())


def test_gateway_transport_stop_also_blocks_metadata_probes_in_same_task(tmp_path):
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    client, session, _ = progressive_gateway(tmp_path)
    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        access.bind('task', 'attempt', set(catalog['tools']))
        access._tasks['task']['failure'] = 'gateway_transport_failed'
        before = len(session.requests)
        with pytest.raises(ValueError, match='gateway_transport_failed'):
            await access.resolve_contracts('task', ['data_gateway_new_action'])
        assert len(session.requests) == before
    asyncio.run(run())


def test_progressive_slice_views_and_verified_summary_are_frozen_and_fingerprinted(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    session.slice_views_set = True
    session.slice_views = '先用 list_slice_views 检索少量已验证视图。'
    first = asyncio.run(client.prepare())
    assert first['slice_views'] == '先用 list_slice_views 检索少量已验证视图。'
    assert 'verified_view_summary' not in first

    session.slice_views = {
        'version': 'slice-view-guidance/2',
        'guidance': '优先复用已验证语义切片视图。',
    }
    session.verified_view_summary_set = True
    session.verified_view_summary = {
        'version': 'verified-view-summary/1',
        'total_verified': 3,
        'coverage_by_entity': [
            {'entity_type': 'substation', 'count': 2, 'capabilities': ['行政省份与调度省网归属']},
            {'entity_type': 'grid', 'count': 1, 'capabilities': ['电网层级上溯']},
        ],
    }
    second = asyncio.run(client.prepare())
    assert second['slice_views'] == session.slice_views
    assert second['verified_view_summary'] == session.verified_view_summary
    assert second['revision'] != first['revision']

    session.verified_view_summary['total_verified'] = 4
    third = asyncio.run(client.prepare())
    assert second['verified_view_summary']['total_verified'] == 3
    assert third['revision'] != second['revision']


def test_progressive_slice_views_and_summary_drift_between_pages_are_rejected(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    session.slice_views_set = True
    session.slice_views = 'Original slice guidance'
    session.page_mode = session.slice_views_drift = True
    with pytest.raises(ValueError, match='gateway_publication_changed'):
        asyncio.run(client.prepare())

    client2, session2, _ = progressive_gateway(tmp_path)
    session2.verified_view_summary_set = True
    session2.verified_view_summary = {'total_verified': 2, 'coverage_by_entity': []}
    session2.page_mode = session2.verified_view_summary_drift = True
    with pytest.raises(ValueError, match='gateway_publication_changed'):
        asyncio.run(client2.prepare())


@pytest.mark.parametrize('bad_slice_views', [None, '', 123, {}, {'unknown': 'x'}, {'guidance': 'bad\x00ctrl'}])
def test_malformed_progressive_slice_views_is_rejected(tmp_path, bad_slice_views):
    client, session, _ = progressive_gateway(tmp_path)
    session.slice_views_set = True
    session.slice_views = bad_slice_views
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.prepare())


@pytest.mark.parametrize('bad_summary', [
    None,
    'not-a-dict',
    {'total_verified': -1},
    {'total_verified': True},
    {'total_verified': 1, 'extra': 1},
    {'total_verified': 1, 'coverage_by_entity': [{'entity_type': 'a', 'count': 1}, {'entity_type': 'a', 'count': 2}]},
    {'total_verified': 1, 'coverage_by_entity': [{'entity_type': 'a', 'count': 1, 'capabilities': ['ok', '']}]},
])
def test_malformed_progressive_verified_view_summary_is_rejected(tmp_path, bad_summary):
    client, session, _ = progressive_gateway(tmp_path)
    session.verified_view_summary_set = True
    session.verified_view_summary = bad_summary
    with pytest.raises(ValueError, match='gateway_catalog_invalid'):
        asyncio.run(client.prepare())


def test_auto_catalog_refresh_adopts_new_tool_aliases_saved_view_and_isolates_restricted_grant(tmp_path):
    from capstone_agent.data_gateway_mcp import admitted_slice_view_metadata
    from capstone_agent.data_gateway_relay import DataGatewayAccess

    path = tmp_path / 'auto-catalog.json'
    path.write_text(json.dumps({'transport': 'streamable-http', 'url': 'http://gateway.test/mcp',
                                'headers': {'Authorization': 'Bearer secret-canary'}}))
    path.chmod(0o600)

    def make_item(name, tool_key, *, toolset_id=None, semantics=None):
        schemas = {
            'input_schema': {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'additionalProperties': False},
            'output_schema': {'type': 'object', 'properties': {'status': {'type': 'string'}}},
            'usage': {'purpose': f'Use {name}'},
        }
        return {
            'name': name, 'id': name, 'provider_id': 'provider-a', 'registration_id': 'reg-' + name,
            'toolset_id': toolset_id, 'tool_key': tool_key, 'tool_contract_revision': fingerprint({'k': tool_key, 's': semantics}),
            'summary_revision': fingerprint({'summary': tool_key, 's': semantics}),
            'effects': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
            'capability': {'summary_version': 'capability-summary/1', 'declaration_basis': 'provider_declared',
                           'semantics': semantics or {'purpose': f'Run {name}'}},
            'output_schema_state': 'declared',
            'section_fingerprints': {section: fingerprint(body) for section, body in schemas.items()},
        }, schemas

    base_list, list_schemas = make_item('list_slice_views', '1' * 64, semantics={
        'purpose': '检索已验证切片视图', 'search_aliases': ['已验证视图', '切片视图'],
        'companion_tools': ['describe_slice_view', 'run_slice_view'],
    })
    base_describe, desc_schemas = make_item('describe_slice_view', '2' * 64)
    base_run, run_schemas = make_item('run_slice_view', '3' * 64)
    base_weather, weather_schemas = make_item('find_weather_stations', '4' * 64, toolset_id='weather', semantics={
        'purpose': '发现气象站', 'search_aliases': ['气象站', '附近气象站'],
    })
    state = {
        'publication_revision': 'pub-rev-1',
        'access_view_id': 'view-full',
        'items': [base_list, base_describe, base_run, base_weather],
        'schemas': {'1' * 64: list_schemas, '2' * 64: desc_schemas, '3' * 64: run_schemas, '4' * 64: weather_schemas},
        'slice_views': '优先检查已验证切片视图。',
        'verified_view_summary': {
            'version': 'verified-view-summary/1', 'total_verified': 1,
            'coverage_by_entity': [{'entity_type': 'substation', 'count': 1, 'capabilities': ['行政省份与调度省网归属']}],
        },
        'mid_page_change_once': False,
        'connect_count': 0,
        'cursors_seen': [],
    }

    def current_declaration():
        return {
            'version': '1',
            'identity': {'schema_version': 1, 'instance_id': 'inst-auto', 'instance_name': 'Local', 'offline': False,
                         'environment': {'id': 'local', 'label': 'Local'}, 'data_source': {'label': 'Source'}},
            'access_view_id': state['access_view_id'],
            'publication_revision': state['publication_revision'],
            'fingerprint_version': 'canonical-json-sha256/1',
            'transport': 'resources/read',
            'request_encoding': 'base64url-unpadded-utf8-json',
            'entries': {op: {'uri_template': 'gateway://discovery/v1/' + op + '/{request}',
                             'input_schema': {'type': 'object'}} for op in ('catalog', 'contracts', 'check')},
            'limits': {'catalog_items': 2, 'catalog_bytes': 131072, 'batch_items': 8,
                       'batch_bytes': 524288, 'request_bytes': 16384},
        }

    class DynamicSession:
        def __init__(self, decl):
            self.decl = decl

        async def read_resource(self, uri):
            from base64 import urlsafe_b64decode
            op, encoded = str(uri).split('/')[-2:]
            args = json.loads(urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
            if op == 'catalog':
                cursor = args.get('cursor')
                state['cursors_seen'].append((self.decl['publication_revision'], cursor))
                if state['mid_page_change_once'] and cursor == 'page-2':
                    state['mid_page_change_once'] = False
                    state['publication_revision'] = 'pub-rev-3'
                    packet = {'protocol_version': '1', 'status': 'error', 'access_view_id': self.decl['access_view_id'],
                              'publication_revision': state['publication_revision'], 'source_accessed': False,
                              'error': {'code': 'publication_changed'}}
                    return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])
                items = state['items']
                offset = 0 if cursor is None else int(cursor.removeprefix('page-'))
                page_items = items[offset:offset + 2]
                next_cursor = f'page-{offset + 2}' if offset + 2 < len(items) else None
                packet = {
                    'protocol_version': '1', 'status': 'ok', 'view': 'tools',
                    'publication_revision': self.decl['publication_revision'],
                    'access_view_id': self.decl['access_view_id'],
                    'source_accessed': False, 'items': deepcopy(page_items), 'providers': [],
                    'total': len(items), 'truncated': next_cursor is not None, 'next_cursor': next_cursor,
                }
                if state['slice_views'] is not None:
                    packet['slice_views'] = deepcopy(state['slice_views'])
                if state['verified_view_summary'] is not None:
                    packet['verified_view_summary'] = deepcopy(state['verified_view_summary'])
                return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])
            packet = {'protocol_version': '1', 'status': 'ok', 'publication_revision': self.decl['publication_revision'],
                      'access_view_id': self.decl['access_view_id'], 'source_accessed': False, 'items': [
                          {**deepcopy(next(e for e in state['items'] if e['tool_key'] == req['tool_key'])), 'status': 'ok',
                           'sections': {sec: deepcopy(state['schemas'][req['tool_key']][sec]) for sec in req['sections']}}
                          for req in args['requests']]}
            return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])

    @asynccontextmanager
    async def connect():
        state['connect_count'] += 1
        decl = current_declaration()
        yield InitializedGatewaySession(DynamicSession(decl), '', {}, decl['identity'], decl)

    client = DataGatewayMcp(path, {'schema': 'capstone-data-gateway/2', 'resource_id': 'data-gateway',
                                   'namespace': 'data_gateway_', 'admission': 'trusted-service-safe-effects'}, connect=connect)

    async def run():
        # 1. Baseline rev-1 catalog on an authorized session
        baseline = await client.prepare()
        access = DataGatewayAccess(client, baseline)
        access.bind('task-rev1', 'attempt-1', set(baseline['tools']))
        assert baseline['verified_view_summary']['total_verified'] == 1
        assert 'data_gateway_inspect_line_outage' not in baseline['tools']

        # 2. Save a new verified view + publish a new tool with dedicated search_aliases,
        #    AND trigger a mid-pagination publication_changed on the first refresh attempt.
        updated_list, updated_list_schemas = make_item('list_slice_views', '1' * 64, semantics={
            'purpose': '检索已验证切片视图',
            'search_aliases': ['已验证视图', '切片视图', '变电站行政省份与调度省网归属', '线路停电统计视图'],
            'companion_tools': ['describe_slice_view', 'run_slice_view'],
        })
        new_tool, new_tool_schemas = make_item('inspect_line_outage', '5' * 64, toolset_id='outage', semantics={
            'purpose': '查询线路停电事件',
            'search_aliases': ['线路跳闸专查', '停电闭锁记录'],
            'companion_tools': ['run_slice_view'],
        })
        state['items'] = [updated_list, base_describe, base_run, base_weather, new_tool]
        state['schemas']['1' * 64] = updated_list_schemas
        state['schemas']['5' * 64] = new_tool_schemas
        state['verified_view_summary'] = {
            'version': 'verified-view-summary/1', 'total_verified': 2,
            'coverage_by_entity': [
                {'entity_type': 'substation', 'count': 1, 'capabilities': ['行政省份与调度省网归属']},
                {'entity_type': 'line', 'count': 1, 'capabilities': ['线路停电统计']},
            ],
        }
        state['publication_revision'] = 'pub-rev-2'
        state['mid_page_change_once'] = True

        # Trigger normal catalog refresh without changing Capstone config
        pub = await access.reload_contract()
        refreshed = pub['catalog']
        assert refreshed['progressive']['publication_revision'] == 'pub-rev-3'
        assert refreshed['revision'] != baseline['revision']
        assert 'data_gateway_inspect_line_outage' in refreshed['tools']
        assert '线路跳闸专查' in refreshed['tools']['data_gateway_inspect_line_outage']['_meta']['data-gateway/capability']['semantics']['search_aliases']
        assert refreshed['verified_view_summary']['total_verified'] == 2
        assert '线路停电统计视图' in refreshed['tools']['data_gateway_list_slice_views']['_meta']['data-gateway/capability']['semantics']['search_aliases']
        # Mid-pagination publication_changed discarded old cursor and reconnected cleanly at pub-rev-3
        assert ('pub-rev-2', 'page-2') in state['cursors_seen']
        assert ('pub-rev-3', None) in state['cursors_seen']
        # Existing bound task still holds frozen rev-1 catalog
        assert access._tasks['task-rev1']['catalog']['revision'] == baseline['revision']
        # New task receives rev-3 catalog
        access.bind('task-rev3', 'attempt-2', set(refreshed['tools']))
        assert 'data_gateway_inspect_line_outage' in access._tasks['task-rev3']['catalog']['tools']

        # 3. Task-level restricted-grant isolation (withholding slice-view tools strips slice metadata)
        restricted_slice, restricted_summary = admitted_slice_view_metadata(refreshed, {'data_gateway_find_weather_stations'})
        assert restricted_slice is None and restricted_summary is None
        admitted_slice, admitted_summary = admitted_slice_view_metadata(refreshed, {'data_gateway_list_slice_views'})
        assert admitted_slice == state['slice_views']
        assert admitted_summary['total_verified'] == 2

        # 4. Gateway-level authorization view restriction omits slice tools, aliases, and summary
        state['access_view_id'] = 'view-restricted'
        state['publication_revision'] = 'pub-rev-restricted'
        state['items'] = [base_weather]
        state['slice_views'] = None
        state['verified_view_summary'] = None
        restricted_pub = await access.reload_contract()
        restricted_cat = restricted_pub['catalog']
        assert restricted_cat['progressive']['access_view_id'] == 'view-restricted'
        assert list(restricted_cat['tools']) == ['data_gateway_find_weather_stations']
        assert 'verified_view_summary' not in restricted_cat
        assert 'slice_views' not in restricted_cat

    asyncio.run(run())


def _wrap_connect_exception_group(client):
    inner = client.connect

    @asynccontextmanager
    async def wrapped():
        try:
            async with inner() as session:
                yield session
        except BaseException as exc:
            if isinstance(exc, GatewayError):
                raise ExceptionGroup('task group', [exc]) from None
            raise

    client.connect = wrapped


def test_exact_contracts_unwraps_exception_group_gateway_error(tmp_path):
    client, session, _ = progressive_gateway(tmp_path)
    _wrap_connect_exception_group(client)

    async def run():
        catalog = await client.prepare()
        session.changed = True
        with pytest.raises(GatewayError) as exc_info:
            await client.exact_contracts(['data_gateway_new_action'], catalog)
        assert type(exc_info.value) is GatewayError
        assert str(exc_info.value) == 'gateway_publication_changed'

    asyncio.run(run())


def test_continuation_contract_exception_group_preserves_completed_source_observation(tmp_path):
    from capstone_agent.data_gateway_relay import DataGatewayAccess

    client, session, _ = progressive_gateway(tmp_path, extra=True)
    _wrap_connect_exception_group(client)
    original = session.send_request

    async def with_action(*args):
        response = await original(*args)
        response.structuredContent.update(status='ok', data={'next_action': {
            'tool': 'following_action', 'arguments': {'value': 5}}})
        session.changed = True
        return response

    session.send_request = with_action

    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        access.bind('task', 'attempt', set(catalog['tools']))
        await access.resolve_contracts('task', ['data_gateway_new_action'])
        response = await access.call('task', {'call_id': 'one', 'name': 'data_gateway_new_action', 'arguments': {'value': 4}})
        assert response['is_error'] is False and 'one' in access._tasks['task']['issued']
        assert access.view_bindings.action({'value': 5}) is None
        assert access._tasks['task']['diagnostic_calls'][0]['continuation_contract_error'] == 'gateway_publication_changed'

    asyncio.run(run())


def test_refresh_catalog_retries_when_publication_changed_is_wrapped_in_exception_group(tmp_path):
    from capstone_agent.data_gateway_relay import DataGatewayAccess

    client, session, declaration = progressive_gateway(tmp_path)
    inner = client.connect
    calls = {'count': 0}

    @asynccontextmanager
    async def flaky_once():
        calls['count'] += 1
        if calls['count'] == 1:
            raise ExceptionGroup('task group', [GatewayError('gateway_publication_changed')])
        async with inner() as conn:
            yield conn

    async def run():
        catalog = await client.prepare()
        access = DataGatewayAccess(client, catalog)
        declaration['publication_revision'] = 'pub2'
        client.connect = flaky_once
        pub = await access.reload_contract()
        assert calls['count'] == 2
        assert pub['available'] is True
        assert pub['catalog']['progressive']['publication_revision'] == 'pub2'

    asyncio.run(run())


def test_progressive_entry_tools_preresolve_contracts_and_preserve_view_aliases(tmp_path):
    client, session, declaration = progressive_gateway(tmp_path, extra=True)
    # Build 8 admitted items to test entry_tools cap at 6 + filtering to admitted
    base_item = deepcopy(session.__dict__)  # unused; customize read_resource instead
    del base_item
    input_doc = {'type': 'object', 'properties': {'n': {'type': 'integer'}}}
    extra_entries = [
        {
            'name': f'entry_{idx}', 'id': f'entry_{idx}', 'provider_id': 'provider', 'registration_id': f'reg-{idx}',
            'toolset_id': 'set', 'tool_key': f'{idx}' * 64, 'tool_contract_revision': f'{idx}' * 64,
            'summary_revision': 's' * 64, 'effects': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
            'capability': {'semantics': {'purpose': f'Entry {idx}'}}, 'output_schema_state': 'absent',
            'section_fingerprints': {
                'input_schema': fingerprint(input_doc),
                'usage': fingerprint({'purpose': f'Entry {idx}'}),
            },
        }
        for idx in range(1, 8)
    ]
    orig_read_resource = session.read_resource
    declared_entries = ['unadmitted_ghost', *[f'entry_{idx}' for idx in range(1, 8)]]
    declared_aliases = ['省网归属切片', '变电站台账视图']
    mode = {'include_optional': True}

    async def custom_read_resource(uri):
        from base64 import urlsafe_b64decode
        op, encoded = str(uri).split('/')[-2:]
        args = json.loads(urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
        if op == 'catalog':
            session.requests.append((op, args))
            packet = {
                'protocol_version': '1', 'status': 'ok',
                'publication_revision': declaration['publication_revision'],
                'access_view_id': 'view', 'source_accessed': False,
                'view': 'tools', 'items': deepcopy(extra_entries), 'providers': [],
                'total': len(extra_entries), 'truncated': False, 'next_cursor': None,
            }
            if mode['include_optional']:
                packet['entry_tools'] = declared_entries
                packet['view_search_aliases'] = declared_aliases
            return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])
        if op == 'contracts':
            session.requests.append((op, args))
            items_out = []
            for req in args['requests']:
                entry = next(e for e in extra_entries if e['tool_key'] == req['tool_key'])
                section_map = {
                    'input_schema': deepcopy(input_doc),
                    'usage': {'purpose': entry['capability']['semantics']['purpose']},
                }
                items_out.append({
                    **deepcopy(entry),
                    'status': 'ok',
                    'sections': {s: section_map[s] for s in req['sections']},
                })
            packet = {
                'protocol_version': '1', 'status': 'ok',
                'publication_revision': declaration['publication_revision'],
                'access_view_id': 'view', 'source_accessed': False,
                'items': items_out,
            }
            return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(packet))])
        return await orig_read_resource(uri)

    session.read_resource = custom_read_resource

    catalog = asyncio.run(client.prepare())
    # entry_tools skips unadmitted items and caps at 6
    assert catalog['entry_tools'] == [f'data_gateway_entry_{idx}' for idx in range(1, 7)]
    assert catalog['view_search_aliases'] == declared_aliases
    # Exact schemas stay out of the frozen catalog summary
    assert all('inputSchema' not in tool for tool in catalog['tools'].values())
    # Cached exact contracts were pre-resolved during prepare() without another RPC
    cached = client.cached_exact_contracts(catalog['entry_tools'], catalog)
    assert set(cached) == set(catalog['entry_tools'])
    assert all('inputSchema' in cached[name] for name in catalog['entry_tools'])

    # Missing entry_tools / view_search_aliases fallback cleanly to empty / omitted
    mode['include_optional'] = False
    declaration['publication_revision'] = 'pub-no-entry'
    fallback_catalog = asyncio.run(client.prepare())
    assert fallback_catalog['entry_tools'] == []
    assert 'view_search_aliases' not in fallback_catalog
