from pathlib import Path
import sys
import threading
import time

import httpx
import pytest

from capstone_agent.pi_delegation import PiTaskRequest, HttpGeneralPiExecutor
from capstone_agent.request_intent import NodeControl


@pytest.mark.parametrize('granted', [True, False])
def test_paging_receipts_follow_composition_grant_in_full_context(tmp_path, granted):
    from types import SimpleNamespace
    from capstone_agent.general_pi_server import NativeTaskRunner

    runner = SimpleNamespace(gateway_observation_reader=lambda **_: ('{}', 'a' * 64))
    request = SimpleNamespace(managed_workspace='workspace', business_context={'workspace_id': 'thread'})
    allowed = ['agent_tools_execute'] if granted else []
    config = {
        'applicationPolicy': {'allowed_tools': allowed}, 'toolComposition': {'max_calls': 2},
        'dataGateway': {'catalog': {'tool_hashes': {'read_page': 'b' * 64}}},
        'selectedTaskRecords': [{'thread_id': 'thread', 'attempt_id': 'attempt', 'events': [
            {'payload': {'native_type': 'tool_execution_end', 'tool_name': 'read_page',
                         'task_id': 'task', 'tool_call_id': 'call'}}]}],
    }
    files = NativeTaskRunner._selected_gateway_files(
        runner, request, {'business_context': request.business_context}, tmp_path,
        {'instance_id': 'instance'}, config)
    assert len(files) == int(granted)
    assert config['applicationPolicy']['allowed_tools'] == allowed
    if granted:
        assert config['selectedGatewayObservations'][0]['arguments_sha256'] == 'a' * 64


def test_executor_identity_is_independent_of_mutable_gateway_publication(monkeypatch):
    import json
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent import gateway_connections_runtime, native_environment, native_network_policy, workbench_llm_profiles

    class CapturedIdentity(Exception):
        pass

    identities = []
    publication = {'available': True, 'catalog': {'revision': 'first'}}
    environment = ['stable runtime']
    original_read = Path.read_bytes

    def read(path):
        if str(path) == '/opt/general/pi-runtime.lock.json':
            return json.dumps({'source': {'commit': 'fixture'}}).encode()
        return original_read(path)

    def capture(**kwargs):
        identities.append(kwargs['identity'])
        raise CapturedIdentity()

    monkeypatch.setenv('CAPSTONE_GENERAL_SANDBOX', 'container')
    monkeypatch.setenv('CAPSTONE_NATIVE_INTERNAL_ENDPOINTS', '[]')
    monkeypatch.setattr(Path, 'read_bytes', read)
    monkeypatch.setattr(workbench_llm_profiles, 'ProfileRegistry', lambda: SimpleNamespace(
        freeze=lambda: {}, resolve=lambda _: {'model': 'fixture', 'provider': 'fixture', 'key': 'fixture', 'base_url': ''}))
    monkeypatch.setattr(native_network_policy, 'NativeNetworkPolicy', lambda **_: SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(gateway_connections_runtime, 'load_gateway_connections', lambda *a, **k: (None, None, publication))
    monkeypatch.setattr(native_environment, 'environment_context', lambda: environment[0])
    monkeypatch.setattr(module, 'NativeTaskRunner', lambda **_: SimpleNamespace())
    monkeypatch.setattr(module, 'GeneralPiHost', capture)

    with pytest.raises(CapturedIdentity):
        module.main()
    publication.update(available=False, catalog={'revision': 'second', 'name': 'renamed'})
    with pytest.raises(CapturedIdentity):
        module.main()
    assert identities[0] == identities[1]
    environment[0] = 'changed runtime'
    with pytest.raises(CapturedIdentity):
        module.main()
    assert identities[2]['config_revision'] != identities[1]['config_revision']


@pytest.mark.parametrize('publication,grant,accepted', [(True, True, True), (False, True, False), ('changed', True, False), (True, False, False)])
def test_composition_observation_requires_exact_capability_and_child_grant(tmp_path, monkeypatch, publication, grant, accepted):
    from dataclasses import replace
    from capstone_agent import general_pi_server as module
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from capstone_agent.native_task_context import POLICY_TEXT
    from test_native_graph_progress import test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease

    class CompositionHost(module.GeneralPiHost):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            if publication == 'changed':
                self.capability['tool_composition'] = {}

        def submit(self, request):
            native = {'policy': {'schema': 'capstone-conversation-policy/1', 'system_policy': POLICY_TEXT,
                'allowed_tools': ['agent_tools_execute'] if grant else [], 'external_lookup_enabled': False},
                'selected_task_records': [], 'selected_task_source': None, 'records_truncated': False,
                **({'tool_composition': COMPOSITION_POLICY} if publication else {})}
            return super().submit(replace(request, native_context=native))

    monkeypatch.setattr(module, 'GeneralPiHost', CompositionHost)
    if publication is False or publication == 'changed':
        with pytest.raises(ValueError, match='composition policy|unpublished tool'):
            test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease(tmp_path, 'child', 'agent_tools_execute', accepted)
    else:
        test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease(tmp_path, 'child', 'agent_tools_execute', accepted)


@pytest.mark.parametrize('tool_name,grant,accepted', [
    ('agent_tool_search', True, True),
    ('agent_tool_load', True, True),
    ('agent_tool_search', False, False),
    ('agent_tool_load', False, False),
    ('agent_tool_unpublished', True, False),
    ('agent_tool_search', 'gateway', True),
    ('agent_tool_load', 'gateway', True),
    ('agent_tool_search', 'gateway-unavailable', False),
    ('agent_tool_unpublished', 'gateway', False),
])
def test_child_tool_discovery_observation_requires_its_exact_application_grant(tmp_path, monkeypatch, tool_name, grant, accepted):
    from dataclasses import replace
    from capstone_agent import general_pi_server as module
    from capstone_agent.native_task_context import POLICY_TEXT
    from test_native_graph_progress import test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease

    class DiscoveryHost(module.GeneralPiHost):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capability['native_tools'] = [tool_name]
            if isinstance(grant, str):
                # Match production ownership: NativeTaskRunner holds the gateway.
                self._run.gateway = object() if grant == 'gateway' else None
                self.capability['data_gateway'] = {'available': True, 'catalog': {'tools': {'data_gateway_fixture': {}}}}

        def submit(self, request):
            native = {'policy': {'schema': 'capstone-conversation-policy/1', 'system_policy': POLICY_TEXT,
                'allowed_tools': ['data_gateway_fixture'] if isinstance(grant, str) else [tool_name] if grant else [], 'external_lookup_enabled': False},
                'selected_task_records': [], 'selected_task_source': None, 'records_truncated': False}
            return super().submit(replace(request, native_context=native))

    monkeypatch.setattr(module, 'GeneralPiHost', DiscoveryHost)
    test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease(
        tmp_path, 'child', tool_name, accepted)


@pytest.mark.parametrize('tool_name,publication,grant,accepted', [
    ('agent_diagnosis_guide', True, True, True),
    ('agent_diagnosis_record', True, True, True),
    ('agent_diagnosis_guide', False, False, False),
    ('agent_diagnosis_record', False, False, False),
    ('agent_diagnosis_guide', True, False, False),
    ('agent_diagnosis_record', True, False, False),
    ('agent_diagnosis_guide', 'host_mismatch', True, False),
    ('agent_diagnosis_record', 'host_mismatch', True, False),
    ('agent_diagnosis_unpublished', True, False, False),
])
def test_child_diagnosis_observation_uses_exact_host_publication_and_grant(
        tmp_path, monkeypatch, tool_name, publication, grant, accepted):
    from dataclasses import replace
    from capstone_agent import general_pi_server as module
    from capstone_agent.native_diagnosis import DIAGNOSIS_POLICY
    from capstone_agent.native_task_context import POLICY_TEXT
    from capstone_agent.native_research_bridge import SourceReceiptCache
    from test_native_graph_progress import test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease

    # Reuse the full real-host sequence: committed checkpoint, delegated child
    # start, bound tool call, saved bytes, tool end, observation and source grant.
    hosts = []
    class DiagnosticHost(module.GeneralPiHost):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            if publication == 'host_mismatch':
                self.capability['systematic_diagnosis'] = {}
            hosts.append(self)

        def submit(self, request):
            native = {'policy': {'schema': 'capstone-conversation-policy/1', 'system_policy': POLICY_TEXT,
                'allowed_tools': [tool_name] if grant else [], 'external_lookup_enabled': False},
                'selected_task_records': [], 'selected_task_source': None, 'records_truncated': False,
                **({'systematic_diagnosis': DIAGNOSIS_POLICY} if publication else {})}
            return super().submit(replace(request, native_context=native))

    monkeypatch.setattr(module, 'GeneralPiHost', DiagnosticHost)
    test_task_return_observation_crosses_the_host_only_for_the_exact_child_lease(
        tmp_path, 'child', tool_name, accepted)
    host = hosts[0]
    result = host.read('task_graph')['result']
    pending = host.research_control('task_graph', {'operation': 'pending', 'owner': 'b' * 64})
    assert len(pending['source_refs']) == int(accepted)
    # This is the same source-receipt admission used by WorkerResearchBridge.
    # It has no tool-name bypass: only exact task-bound observation receipts pass.
    cache = SourceReceiptCache(tmp_path / 'accepted-sources.json', {'thread_id': 'thread_graph'})
    cache.accept(pending['source_refs'])
    assert len(cache.records) == int(accepted)
    if accepted:
        observation = result['sources'][0]
        assert observation['kind'] == 'native_tool_observation'
        assert observation['metadata']['tool_name'] == tool_name
        assert observation['metadata']['source_ref'] in cache.records


@pytest.mark.parametrize('equipment_name',['write','data_gateway_discover_network_models'])
def test_frozen_mission_equipment_reaches_actual_native_sdk_launch(tmp_path,monkeypatch,equipment_name):
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path,monkeypatch,'1.20.0',False,False,equipment_name=equipment_name)


@pytest.mark.parametrize('resource_protocol',[True,'delegated','denied'])
def test_frozen_mission_resource_helpers_reach_actual_sdk_registration(tmp_path,monkeypatch,resource_protocol):
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path,monkeypatch,'1.20.0',False,False,equipment_name='write',resource_protocol=resource_protocol)


@pytest.mark.parametrize('mission_case', ['bound start', 'bound ordinary', 'unbound start'])
def test_explicit_mission_delivery_guidance_reaches_actual_sdk_config(tmp_path, monkeypatch, mission_case):
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path, monkeypatch, '1.20.0', False, False, mission_case=mission_case)


def test_available_domain_publication_enters_actual_sdk_config_on_demand(tmp_path, monkeypatch):
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path, monkeypatch, '1.20.0', False, False, domain_available=True)


def test_mission_domain_pack_grants_tools_without_granting_shell(tmp_path, monkeypatch):
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path, monkeypatch, '1.20.0', False, False, domain_available=True, equipment_name='fixture-pack@1')


@pytest.mark.parametrize('configured,expected', [
    (None, None),
    ('*', None),
    ('', []),
    (' data_gateway_discover_network_models , data_gateway_other ', [
        'data_gateway_discover_network_models', 'data_gateway_other']),
])
def test_gateway_code_mode_scope_reaches_native_sdk_config(tmp_path, monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv('CAPSTONE_GATEWAY_CODE_MODE_TOOLS', raising=False)
    else:
        monkeypatch.setenv('CAPSTONE_GATEWAY_CODE_MODE_TOOLS', configured)
    test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(
        tmp_path, monkeypatch, '1.20.0', False, False, expected_program_scope=(expected,))


@pytest.mark.parametrize('version', ['1.12.0', '1.13.0', '1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'])
@pytest.mark.parametrize('choice', [None, False, True])
@pytest.mark.parametrize('experimental_llm_pool', [False, True])
def test_selected_work_publication_reaches_actual_native_sdk_config_with_trusted_attempt_origin(tmp_path, monkeypatch, version, choice, experimental_llm_pool, domain_available=False, equipment_name=None, resource_protocol=False, mission_case=None, expected_program_scope=()):
    if choice is not None and version != '1.20.0':
        pytest.skip('Explicit UI control is verified against the current publication')
    import json
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for, research_policy_capabilities
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from test_enterprise_normal_chat import native_executor
    from test_native_graph_progress import graph_fixture
    executor = native_executor()
    gateway_publication = {'available': True, 'catalog': {'instructions': 'SERVICE_GUIDANCE_SENTINEL', 'revision': 'catalog-revision', 'tool_hashes': {
        'data_gateway_discover_network_models': 'hash-one', 'data_gateway_other': 'hash-two'}, 'tools': {
        'data_gateway_discover_network_models': {'name': 'discover_network_models'},
        'data_gateway_other': {'name': 'other'}}}}
    gateway_publication['catalog']['entry_tools'] = ['data_gateway_discover_network_models', 'data_gateway_other']
    gateway_publication['catalog']['providers'] = [
        {'id': 'visible-provider', 'self_description': {'version': 'provider-description/1', 'purpose': 'VISIBLE_PROVIDER_RULE'}},
        {'id': 'hidden-provider', 'self_description': {'version': 'provider-description/1', 'purpose': 'HIDDEN_PROVIDER_RULE'}}]
    for name, provider in [('data_gateway_discover_network_models', 'visible-provider'), ('data_gateway_other', 'hidden-provider')]:
        gateway_publication['catalog']['tools'][name]['_meta'] = {'data-gateway/capability': {'provider_id': provider}}
    executor.capability = {**executor.capability, 'research_bridge_schemas': ['capstone-research-bridge/1'],
        'research_graph_schemas': ['capstone-enterprise-graph/2'], 'research_policy_profiles': research_policy_capabilities(),
        'data_gateway': gateway_publication, 'tool_composition': COMPOSITION_POLICY,
        'native_builtin_tools': ['bash', 'write', 'read', 'edit']}
    selected = executor_binding(executor, profile_version=version)
    native = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z'), selected)
    assert native['tool_composition'] == COMPOSITION_POLICY
    assert 'agent_tools_execute' in native['policy']['allowed_tools']
    unexpected_prefix = {**selected, 'capability': {**selected['capability'],
        'data_gateway': {'available': False},
        'native_builtin_tools': ['bash', 'write', 'data_gateway_unregistered']}}
    unregistered = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z'), unexpected_prefix)
    assert 'agent_tools_execute' not in unregistered['policy']['allowed_tools']
    native['policy']['allowed_tools'].remove('data_gateway_other')
    instruction = 'Prepare the useful requested output'
    if mission_case in {'bound start', 'unbound start'}:
        instruction = '/mission ' + instruction
    if mission_case in {'bound start', 'bound ordinary'}:
        from capstone_agent.native_mission import CATALOG, SCHEMA
        native['mission_binding'] = {'schema': SCHEMA, 'mission_id': 'goal_fixture',
                                     'origin': {'thread_id': 'thread_fixture'}}
        native['policy']['allowed_tools'].extend(CATALOG)
    from capstone_agent.workbench_llm_profiles import ProfileRegistry
    registry = ProfileRegistry(environment={})
    native['llm_selection'] = registry.freeze('intranet-glm53-8014')
    if choice is not None:
        native['deep_research'] = choice
    if experimental_llm_pool and choice is False:
        from capstone_agent.native_llm_pool import LLM_CALL_POOL_POLICY, LLM_CALL_POOL_TOOLS
        native['llm_call_pool'] = dict(LLM_CALL_POOL_POLICY)
        native['policy']['allowed_tools'].extend(LLM_CALL_POOL_TOOLS)
    if equipment_name is not None:
        allowed = [] if '@' in equipment_name else [equipment_name]
        native['mission_equipment'] = dict(schema='capstone-mission-tool-selection/1',allowed_tools=allowed,denied_tools=[])
        if '@' in equipment_name:
            native['mission_equipment']['domain_profiles'] = [equipment_name]
        native['policy']['allowed_tools'] = list(allowed)
    if resource_protocol:
        from capstone_agent.resource_manifest import checked_resource
        native['resource_manifests']=[checked_resource(dict(schema='capstone-resource/1',resource_id='resource_'+'a'*32,
            version=1,thread_id='thread_1',file_name='source.txt',size_bytes=5,sha256='b'*64))]
        if resource_protocol!='denied':
            native['policy']['allowed_tools'].append('agent_resource_open')
            if resource_protocol!='delegated':native['policy']['allowed_tools'].append('agent_resource_read')
        else:
            native['mission_equipment']['denied_tools']=['agent_resource_open','agent_resource_read']
    binding, task, _, _ = graph_fixture()
    binding['graph_work_edition'] = 'capstone-graph-work/1'
    captured = []
    class Captured(Exception):
        pass
    def launch(**kwargs):
        assert kwargs['model'] == 'glm53'
        assert kwargs['model_reasoning'] is True
        assert kwargs['context_policy']['context_window_tokens'] == 300000
        capacity_guidance = next(item['content'] for item in kwargs['sdk_config']['contextFiles']
                                 if item['path'] == 'effective-runtime-capacity')
        assert 'model_context_tokens=300000 tokens' in capacity_guidance
        assert 'mcp_call_count=0 means no total-call ceiling' in capacity_guidance
        assert '.runtime-capacity.json' in capacity_guidance
        assert 'deadline_at_ms=' not in capacity_guidance
        assert kwargs['sdk_config']['context']['execution_state']['deadline_at_ms'] == kwargs['sdk_config']['deadlineAt']
        assert runner.task_llm_profiles[task]['base_url'] == 'http://192.168.72.69:8014/v1'
        captured.append(json.loads(json.dumps(kwargs['sdk_config'])))
        if resource_protocol:
            import subprocess
            config_path=tmp_path/'mission-resource-sdk.json'
            config_path.write_text(json.dumps(kwargs['sdk_config']))
            fixture=Path(__file__).parent/'fixtures/mission-resource-registration.mjs'
            result=subprocess.run(['node',str(fixture),str(config_path)],capture_output=True,text=True,check=True)
            assert json.loads(result.stdout)['tools']==sorted(kwargs['sdk_config']['applicationPolicy']['allowed_tools'])
        raise Captured()
    monkeypatch.setattr(module, 'native_pi_launch', launch)
    from capstone_agent import domain_tool_client
    domain_catalog = {'tools': {'pack_inspect': {'description': 'Inspect registered data', 'inputSchema': {'type': 'object'}}}}
    monkeypatch.setattr(domain_tool_client, 'load_domain_tool_catalogs',
        lambda _: (domain_catalog, {}, ['fixture-pack@1']) if domain_available else ({}, {}, []))
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790', llm_profiles=registry,
        experimental_llm_pool=experimental_llm_pool)
    # Exercise the checked-in settings through the actual publication overlay,
    # rather than constructing researchRuntime flags only inside a fixture.
    settings_path = Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json'
    published_settings = json.loads(settings_path.read_text())
    runner.resources = SimpleNamespace(
        profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': published_settings, 'mcp': None})
    runner.environment_context = 'HOST VERIFIED ENVIRONMENT: offline libraries and report renderer'
    if resource_protocol:
        runner.bind_resource_staging(SimpleNamespace(remove_inputs=lambda *_:None))
        monkeypatch.setattr(module.os,'chown',lambda *_:None)
    gateway_bindings = []
    runner.gateway = SimpleNamespace(publication=lambda: gateway_publication,
        bind=lambda *args, **kwargs: gateway_bindings.append(args), revoke=lambda *_: None,
        contract_context=lambda _: {'catalog_revision': 'catalog-revision', 'instance_id': 'instance',
            'sections': [{'tool': 'data_gateway_discover_network_models', 'section': 'usage',
                'contract_revision': 'contract-r', 'data': {'usage': 'EXACT_CONTRACT_DATA'}}]})
    ready = threading.Event()
    ready.set()
    runner.bind_research_reader(lambda _: SimpleNamespace(root=tmp_path / 'channel', ready=ready))
    runner.bind_graph_context_provider(lambda *_: SimpleNamespace(root=tmp_path / 'contexts'))
    request = PiTaskRequest(task, binding['attempt_id'], 'direct', instruction, (), (), {'engine': 'pi'}, 1800,
        business_context=BusinessContext.empty('workspace', 0), resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': instruction}, native_context=native, research_binding=binding,
        domain_tools={'schema': 'capstone-domain-tool-grant/1', 'profiles': [
            {'profile_id': 'fixture-pack', 'profile_version': '1', 'implementation_family': 'fixture'}]})
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)
    assert task not in runner.task_llm_profiles
    if expected_program_scope:
        assert captured[0].get('gatewayCodeModeTools') == expected_program_scope[0]
        assert 'data_gateway_discover_network_models' in captured[0]['applicationPolicy']['allowed_tools']
    if mission_case is not None:
        assert ('missionTools' in captured[0]) == (mission_case != 'unbound start')
        has_delivery_guidance = any('agent_mission_bind_origin_execution' in prompt
                                    for prompt in captured[0].get('appendSystemPrompt', []))
        assert has_delivery_guidance == (mission_case == 'bound start')
    assert runner.relay.timings == {}
    if equipment_name is not None:
        from collections.abc import Mapping
        assert isinstance(request.native_context['mission_equipment'], Mapping)
        assert not isinstance(request.native_context['mission_equipment'], dict)
        expected = {equipment_name}
        if '@' in equipment_name:
            expected = {'pack_inspect', 'agent_tool_search', 'agent_tool_load'}
        if equipment_name.startswith('data_gateway_'):
            expected.update({'agent_tool_search','agent_tool_load'})
        if resource_protocol:
            if resource_protocol!='denied':expected.add('agent_resource_open')
            if resource_protocol not in {'delegated','denied'}:expected.add('agent_resource_read')
        assert set(captured[0]['applicationPolicy']['allowed_tools']) == expected
        assert 'bash' not in expected and 'read' not in expected and 'edit' not in expected
        return
    actual = captured[0]['researchRuntime']
    if domain_available:
        assert captured[0]['domainTools']['onDemandTools'] is True
        assert captured[0]['domainTools']['catalog'] == domain_catalog
        assert {'pack_inspect', 'agent_tool_search', 'agent_tool_load'} <= set(captured[0]['applicationPolicy']['allowed_tools'])
    else:
        domain_status = next(item['content'] for item in captured[0]['contextFiles']
                             if item['path'] == 'unavailable-domain-tools')
        assert 'fixture-pack@1' in domain_status
        assert 'unavailable' in domain_status
        assert 'not evidence that source data is absent' in domain_status
        assert 'domainTools' not in captured[0]
    assert ('modelRequestPool' in captured[0]) is (experimental_llm_pool and choice is not True)
    assert ('llmCallPool' in captured[0]) is (experimental_llm_pool and choice is False)
    gateway_context = next(item['content'] for item in captured[0]['contextFiles'] if item['path'] == 'registered-production-data')
    cached_context = next(item['content'] for item in captured[0]['contextFiles'] if item['path'] == 'gateway-contract-context')
    assert 'gateway-contract-context/index.json' in cached_context
    assert 'EXACT_CONTRACT_DATA' not in cached_context
    assert 'not live source availability' in cached_context
    assert 'scope.executed true means the statement was cancelled' not in gateway_context
    assert 'When no next action is returned, select the next operation from the current published contract' in gateway_context
    assert 'empty next_actions: [] list' in gateway_context
    assert 'do not replace a wait duration with 0 for rapid empty polling' in gateway_context
    assert 'do not split a returned batched array argument into serial single-item calls' in gateway_context
    assert 'state="succeeded" with complete aggregates, time-bucket summaries' in gateway_context
    assert 'A successful tool call does not prove that its job succeeded' in gateway_context
    assert 'complete partition coverage, use agent_tools_execute paged_table if admitted' in gateway_context
    assert 'agent_runtime_tools and activate it with agent_tool_load' in gateway_context
    assert 'use this connected gateway capability snapshot to decompose' in gateway_context
    assert 'Missing capability metadata remains unknown' in gateway_context
    assert 'Structured table queries are also a fallback' not in gateway_context
    assert 'Use native SQL as advanced exploration only when no admitted tool' not in gateway_context
    assert gateway_bindings == [(task, binding['attempt_id'], {'data_gateway_discover_network_models'})]
    catalog = captured[0]['dataGateway']['catalog']
    assert captured[0]['dataGateway']['onDemandTools'] is True
    assert catalog['entry_tools'] == ['data_gateway_discover_network_models']
    guidance = next(item['content'] for item in captured[0]['contextFiles'] if item['path'] == 'registered-data-gateway-guidance')
    assert 'SERVICE_GUIDANCE_SENTINEL' in guidance
    provider_context = next(item['content'] for item in captured[0]['contextFiles']
                            if item['path'] == 'registered-data-gateway-provider-guidance')
    assert 'VISIBLE_PROVIDER_RULE' in provider_context
    assert 'HIDDEN_PROVIDER_RULE' not in provider_context
    import re
    markers = []
    for source, expected in ((guidance, 'SERVICE_GUIDANCE_SENTINEL'), (provider_context, 'VISIBLE_PROVIDER_RULE')):
        framed = re.search(r'\nBEGIN REGISTERED GATEWAY GUIDANCE ([0-9a-f]{32})\n(.*)\nEND REGISTERED GATEWAY GUIDANCE \1\Z', source, re.S)
        assert framed and expected in framed[2]
        markers.append(framed[1])
    assert markers[0] != markers[1]
    assert len(catalog['providers']) == 1
    if version == '1.20.0' and choice is None and not experimental_llm_pool:
        import subprocess
        sdk_config_path = tmp_path / 'provider-sdk-config.json'
        sdk_config_path.write_text(json.dumps(captured[0]))
        fixture = Path(__file__).parent / 'fixtures/provider-guidance-sdk.mjs'
        checked = subprocess.run(['node', str(fixture), str(sdk_config_path)],
                                 capture_output=True, text=True, timeout=30)
        assert checked.returncode == 0, checked.stderr
    assert 'only after selecting this service as relevant' in guidance
    assert 'do not determine which service to select' in guidance
    assert 'Do not query this service merely because another capability is unavailable' in gateway_context
    assert 'data_gateway_' in guidance
    assert {'agent_tool_search', 'agent_tool_load'} <= set(captured[0]['applicationPolicy']['allowed_tools'])
    assert set(catalog['tools']) == {'data_gateway_discover_network_models'}
    assert catalog['tool_hashes'] == {'data_gateway_discover_network_models': 'hash-one'}
    assert catalog['revision'] == 'catalog-revision'
    assert 'data_gateway_other' in gateway_publication['catalog']['tools']
    assert 'Use prepare_data_query before execute_data_query' not in gateway_context
    assert 'then reopen after success' not in gateway_context
    assert 'Read groups first' not in gateway_context
    assert 'power-flow' not in gateway_context
    assert 'source view' not in gateway_context
    assert 'topology' not in gateway_context
    assert 'For an inventory request' in gateway_context
    assert 'leading index prefix the tool reports' in gateway_context
    assert 'Compose published data_gateway_ tools' in gateway_context
    assert 'current published access-selection policy' in gateway_context
    assert 'When no suitable dedicated operation can express the needed analysis' in gateway_context
    assert 'One unavailable tool does not make other business tools unavailable' in gateway_context
    assert 'Do not issue a probe only to validate input schemas' in gateway_context
    assert 'independently of menu activation' in gateway_context
    assert 'Use admitted SQL only within its published read-only scope' in gateway_context
    assert 'For a suspected defect' in gateway_context
    assert 'actual observation reference' in gateway_context
    assert 'DATASOURCE_ID' not in gateway_context
    assert 'summary/default arguments' in gateway_context
    assert 'Use discover_data_capabilities and discover_business_services first' not in gateway_context
    assert 'Model operations are not enabled.' not in gateway_context
    assert actual.get('nodeReviewMode') == 'advisory'
    assert 'nodeReviewMode' not in captured[0]['settings'].get('retry', {})
    assert captured[0]['runtimeEnvironment'] == runner.environment_context
    assert actual['adaptiveAgentLoop'] is True
    assert actual['deepResearch'] is False
    assert all('Deep Research' not in prompt for prompt in captured[0]['appendSystemPrompt'])
    assert actual['isolatedTaskExecution'] is (version in {'1.14.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'})
    assert actual['goalDrivenExecution'] is (version in {'1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'})
    assert actual['lightweightTaskNodes'] is (version in {'1.17.0', '1.18.0', '1.19.0', '1.20.0'})
    assert actual['graphWorkEdition'] == 'capstone-graph-work/1'
    assert actual['graphWorkStartedAt'] == native['graph_work']['started_at_ms']
    assert actual['graphWork'] == {'schema': 'capstone-graph-work/1', 'mode': 'off' if version in {'1.16.0', '1.17.0', '1.18.0', '1.19.0', '1.20.0'} else 'usable_draft',
        'target_seconds': 240, 'integration_reserve_seconds': 60, 'child_wrapup_seconds': 15}
    assert captured[0]['deadlineAt'] > actual['graphWorkStartedAt']


@pytest.mark.parametrize('version,controls', [
    ('1.1.0', ['agent_research_cycle']),
    ('1.2.0', ['agent_research_plan', 'agent_research_record', 'agent_research_assess']),
])

def test_host_retains_selected_control_interface_and_requires_research_binding(tmp_path, version, controls):
    from dataclasses import replace
    from types import SimpleNamespace
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.general_pi_server import GeneralPiHost
    from capstone_agent.native_task_context import native_context_for
    from capstone_agent.native_conversation import executor_binding
    from test_enterprise_normal_chat import native_executor
    from test_native_research_bridge import _cycle_progress_fixture, research
    from capstone_agent.native_research_bridge import WorkerResearchBridge
    worker = research(tmp_path / 'research')
    binding, _, _, _ = _cycle_progress_fixture(tmp_path / 'fixture', worker=worker)
    bridge = WorkerResearchBridge(worker.channel, owner_id='a' * 64, producer_binding=binding)
    from test_research_policy_compatibility import registered_binding
    selected = registered_binding(version)
    context = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None), selected)
    context['policy']['allowed_tools'] = controls
    received = []
    host = GeneralPiHost(root=tmp_path / 'host', identity={'engine': 'pi'},
        run_task=lambda request, *_: received.append(request) or ('Answer', {}))
    request = PiTaskRequest('control-interface', binding['attempt_id'], 'direct', 'Explain', (), (), host.identity, 2,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Explain'}, native_context=context)
    with pytest.raises(ValueError, match='unpublished tool'):
        host.submit(request)
    admitted = replace(request, research_binding=binding)
    host.submit(admitted)
    host.research_mirror(admitted.task_id).bootstrap('a' * 64, bridge.bootstrap())
    deadline = time.monotonic() + 2
    while host.read(admitted.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    host.submit(admitted)
    assert len(received) == 1
    assert received[0].to_document()['native_context']['policy']['allowed_tools'] == controls
    assert host.read(admitted.task_id)['result']['status'] == 'completed'


@pytest.mark.parametrize('version,variant,expected', [('1.3.0', 'default', 'completed'),
    ('1.3.0', 'initial-review', 'completed'), ('1.4.0', 'default', 'completed'), ('1.2.0', 'default', 'failed')])
def test_host_assess_review_requires_reviewed_profile(tmp_path, version, variant, expected):
    import json
    from types import SimpleNamespace
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.general_pi_server import GeneralPiHost
    from capstone_agent.native_task_context import native_context_for
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_research_bridge import WorkerResearchBridge, write_json
    from test_enterprise_normal_chat import native_executor
    from test_native_research_bridge import _branch_progress_fixture, research
    worker = research(tmp_path / 'research')
    binding, task, view, branch = _branch_progress_fixture(tmp_path / 'fixture', worker=worker)
    saved = json.loads(view['state']['notes'][0]['text'])
    saved['snapshot']['pending_action']['kind'] = 'assess'
    view['state']['notes'][0]['text'] = json.dumps(saved)
    branch['review_mode'] = 'delivery'
    bridge = WorkerResearchBridge(worker.channel, owner_id='a' * 64, producer_binding=binding)
    from test_research_policy_compatibility import registered_binding
    selected = registered_binding(version, variant)
    context = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None), selected)
    context['policy']['allowed_tools'] = ['agent_delegate']
    def run(request, cancelled, emit):
        write_json(host.research_mirror(task).root / 'view.json', view)
        emit({'type': 'tool_execution_start', 'toolName': 'agent_delegate', 'toolCallId': 'delegate-call'})
        emit(branch)
        emit({**branch, 'type': 'delegation_child_finished', 'status': 'completed',
              'result_summary': 'Text review completed.'})
        return 'Reviewed answer', {}
    host = GeneralPiHost(root=tmp_path / 'host', identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest(task, binding['attempt_id'], 'direct', 'Review', (), (), host.identity, 2,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Review'}, native_context=context, research_binding=binding)
    host.submit(request)
    host.research_mirror(task).bootstrap('a' * 64, bridge.bootstrap())
    deadline = time.monotonic() + 2
    while host.read(task)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    result = host.read(task)
    assert result['status'] == expected
    if expected == 'completed':
        branches = [event for event in result['events'] if event['type'].startswith('delegation_child_')]
        assert len(branches) == 2
        assert all(event['review_mode'] == 'delivery' for event in branches)
    else:
        assert result['result']['failure']['code'] == 'native_research_branch_invalid'


@pytest.mark.parametrize("outcome,open_question", [("complete", False), ("limited", True), ("limited", False)])
def test_committed_work_recovery_and_binding(tmp_path, outcome, open_question):
    from capability_agent.runtime.work_journal import WorkJournal
    from capability_agent.runtime.work_runtime import Access, Work
    from capstone_agent.general_pi_server import GeneralPiHost, WorkReply
    from capstone_agent.pi_delegation import PiTaskResult

    def run(req, cancelled, emit):
        path = tmp_path / "receipts" / "work" / req.task_id / "events.sqlite3"
        path.parent.mkdir(parents=True)
        journal = WorkJournal(path, req.task_id, req.parent_attempt_id)
        work = Work(journal, lambda: Access("s", "r", "l", "scope", "catalog", {}))
        work.instruct(req.task_id, req.instruction, scope={}, expected=0,
                      predecessor=dict(work_id="parent", run="prior", revision=40, through=500, digest="base"))
        if open_question:
            work.decide(work.claim()["request"], {"changes": [
                dict(kind="question", id="need", version=0, text="private need", status="open")]})
        work.deliver(dict(text="Saved", outcome=outcome, limits=["need"] if open_question else []))
        return WorkReply("Saved", {})

    host = GeneralPiHost(root=tmp_path, identity={"engine": "pi"}, run_task=run)
    request = PiTaskRequest("task", "attempt", "direct", "Explain", (), (), host.identity, 3)
    host.submit(request)
    deadline = time.monotonic() + 3
    while host.read("task")["status"] in {"running", "queued"} and time.monotonic() < deadline:
        time.sleep(.005)
    result = host.read("task")["result"]
    assert result["schema"] == "capstone-pi-task-result/3"
    receipt = result["work_receipt"]
    assert receipt["revision"] == 41 and receipt["through"] < 41
    assert receipt["outcome"] == outcome
    assert receipt["gaps"] == ({"question": 1} if open_question else {})
    assert "private need" not in str(receipt)
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity,
                              run_task=lambda *_: pytest.fail("must not replay"))
    assert restarted.recover(request) == result
    restarted.submit(request)
    assert restarted.read("task")["result"] == result
    for patch in [dict(owner="0"*64), dict(through=True), dict(gaps={"question": False}),
                  dict(schema="other"), dict(outcome="other"), dict(extra="private")]:
        with pytest.raises(ValueError):
            PiTaskResult.from_document(dict(result, work_receipt={**receipt, **patch}), request)
    for patch in [dict(answer="changed"), dict(status="failed"), dict(schema="capstone-pi-task-result/1")]:
        with pytest.raises(ValueError):
            PiTaskResult.from_document({**result, **patch}, request)
    stale = dict(result, work_receipt=dict(receipt, through=receipt["through"] + 1))
    with pytest.raises(ValueError, match="no longer matches"):
        restarted._receipt_result(request, {"result": stale})


def test_no_progress_rpc_failure_retains_actual_files_and_safe_public_reason(tmp_path, native_single_child_cleanup):
    import json
    import sys
    from capstone_agent.general_pi_executor import GeneralPiProcess
    from capstone_agent.general_pi_server import GeneralPiHost
    script = tmp_path / 'no_progress.py'
    script.write_text("import json,sys\nfrom pathlib import Path\nsys.stdin.readline()\n"
                      "Path('retained.md').write_text('Previously generated actual output')\n"
                      "print(json.dumps({'type':'response','success':False,'code':'continuation_no_progress',"
                      "'message':'PRIVATE model diagnostics'}),flush=True)\n")
    def run(request, cancelled, emit):
        workspace = tmp_path / 'tasks' / request.task_id
        workspace.mkdir(parents=True)
        process = GeneralPiProcess((sys.executable, str(script)), {'PATH': '/usr/bin'}, workspace)
        return process.run(request.instruction, timeout=2, cancelled=cancelled, on_event=emit), process.usage
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('no-progress', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    result = host.read(request.task_id)['result']
    assert result['status'] == 'failed'
    assert result['failure'] == {'code': 'native_continuation_no_progress', 'phase': 'execution'}, (
        result['failure'], (tmp_path / 'receipts/failures/no-progress.json').read_text())
    assert any(artifact['metadata']['path'] == 'retained.md' for artifact in result['artifacts'])
    assert 'PRIVATE' not in str(result)


@pytest.mark.parametrize('cancel', [False, True])
def test_actual_usage_receipt_survives_host_failure_cancellation_and_restart(tmp_path, cancel):
    from capstone_agent.general_pi_server import GeneralPiHost
    ready = threading.Event()
    usage = {'parent_model_responses': 3, 'child_model_responses': None,
             'parent_input': 12, 'child_input': None, 'total_input': None,
             'usage_complete': False, 'cost_status': 'unknown'}
    def run(request, cancelled, emit):
        ready.set()
        if cancel:
            while not cancelled():
                time.sleep(.005)
        error = InterruptedError() if cancel else RuntimeError('private transport details')
        error.saved_usage = usage
        raise error
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('usage-task', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    assert ready.wait(1)
    if cancel:
        host.cancel(request.task_id)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    result = host.read(request.task_id)['result']
    assert result['status'] == ('cancelled' if cancel else 'failed')
    assert result['usage'] == usage
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity, run_task=lambda *_: pytest.fail('must not replay'))
    restarted.submit(request)
    assert restarted.read(request.task_id)['result']['usage'] == usage


@pytest.mark.parametrize('origin', ['authority_inactive', 'host_cancel', 'capacity', 'runner_interrupted', 'task_deadline'])
def test_private_stop_origin_is_stable_and_never_authenticates_an_answer(tmp_path, origin, caplog):
    import json
    from capstone_agent.application_capacity import CapacityExceeded
    from capstone_agent.general_pi_server import GeneralPiHost
    from capstone_agent.native_execution_authority import SCHEMA
    entered, release = threading.Event(), threading.Event()
    def run(request, cancelled, emit):
        entered.set()
        assert release.wait(2)
        if origin == 'runner_interrupted':
            raise InterruptedError('private input')
        if origin == 'task_deadline':
            while not cancelled():
                time.sleep(.005)
        assert cancelled()
        return 'Late result', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('interrupted-task', 'attempt', 'direct', 'private input', (), (), host.identity,
                            1 if origin == 'task_deadline' else 5)
    grant = dict(schema=SCHEMA, generation='a'*64, capability='b'*64)
    host.submit(request, execution_authority=grant)
    assert entered.wait(1)
    try:
        if origin == 'host_cancel':
            host.cancel(request.task_id)
        if origin == 'capacity':
            host.interrupt_capacity(request.task_id, CapacityExceeded('native_storage_bytes', 2049, 2048, 'persistence'))
        if origin not in {'runner_interrupted', 'task_deadline'}:
            host._tasks[request.task_id]['execution_authority'].revoke()
    finally:
        release.set()
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    result = host.read(request.task_id)['result']
    assert result['status'] == ('cancelled' if origin == 'host_cancel' else 'failed')
    if origin == 'authority_inactive':
        assert result['failure'] == dict(code='native_execution_interrupted', phase='execution')
    if origin == 'host_cancel':
        assert 'failure' not in result
    assert 'Late result' not in str(result) and 'stop_origin' not in str(result)
    diagnostic = json.loads((tmp_path / 'receipts/failures/interrupted-task.json').read_text())
    assert diagnostic == dict(schema='capstone-pi-private-failure/1', task_id=request.task_id,
                              phase='task_runner', reason_code=origin)
    assert 'private input' not in caplog.text and grant['capability'] not in caplog.text


def test_isolated_runtime_projection_needs_only_python_standard_library():
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[2]
    source = root / 'capability-agent-kernel/src/capability_agent/runtime/step_events.py'
    code = ("import runpy,sys; m=runpy.run_path(sys.argv[1]); "
            "assert m['project_runtime_action']({'type':'turn_start'}) == "
            "{'type':'runtime_action','phase':'started'}; "
            "assert not any(k.startswith('capability_agent') for k in sys.modules)")
    subprocess.run([sys.executable, '-I', '-S', '-c', code, str(source)], check=True)


def test_compaction_lifecycle_survives_host_without_becoming_model_turn(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, cancelled, emit):
        emit({'type': 'compaction_start', 'reason': 'threshold', 'private': 'PRIVATE'})
        emit({'type': 'compaction_end', 'reason': 'threshold', 'status': 'completed',
              'willRetry': False, 'result': {'summary': 'PRIVATE'},
              'first_kept_entry_id': 'entry_abc', 'tokens_before': 5200})
        emit({'type': 'compaction_start', 'reason': 'threshold'})
        emit({'type': 'compaction_end', 'reason': 'threshold', 'status': 'failed'})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('compact', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    events = host.read(request.task_id)['events']
    assert [event['type'] for event in events] == ['runtime_phase'] * 4
    assert [event['runtime_phase']['state'] for event in events] == ['started', 'completed', 'started', 'failed']
    assert [event['runtime_phase']['compaction_index'] for event in events] == [1, 1, 2, 2]
    assert events[-1]['runtime_phase']['elapsed_ms'] >= 0
    assert events[1]['runtime_phase']['first_kept_entry_id'] == 'entry_abc'
    assert events[1]['runtime_phase']['tokens_before'] == 5200
    assert 'first_kept_entry_id' not in events[-1]['runtime_phase']
    assert 'PRIVATE' not in str(events)


def test_native_turn_boundaries_survive_bounded_host_projection(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, cancelled, emit):
        emit({'type': 'turn_start'})
        emit({'type': 'message_end', 'message': {'role': 'assistant',
            'content': [{'type': 'thinking', 'thinking': 'PRIVATE'},
                        {'type': 'toolCall', 'name': 'bash', 'arguments': {'secret': 'PRIVATE'}}],
            'usage': {'input': 23, 'output': 4, 'cost': {'private': 'PRIVATE'}}}})
        emit({'type': 'turn_end'})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('turns', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    events = host.read(request.task_id)['events']
    assert [e.get('phase') for e in events] == ['started', 'response_completed', 'completed']
    assert events[1]['response_kind'] == 'tools'
    assert events[1]['usage'] == {'input': 23, 'output': 4}
    assert 'PRIVATE' not in str(events)


@pytest.mark.parametrize('fails', [False, True])
def test_host_streams_only_displayable_sdk_thinking_with_bounded_ordered_chunks(tmp_path, fails, monkeypatch):
    from capstone_agent.general_pi_server import GeneralPiHost
    monkeypatch.setenv('CAPSTONE_THINKING_PREVIEW', '1')
    thought = '核对当前任务。' * 900
    tail = '再选择工具。'
    def run(request, cancelled, emit):
        emit({'type': 'turn_start'})
        emit({'type': 'message_end', 'message': {'role': 'assistant', 'content': [
            {'type': 'thinking', 'thinking': 'PRIVATE_RAW_THINKING', 'signature': 'PRIVATE_SIGNATURE'}]}})
        for char in thought:
            emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': char}})
        emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'text_delta', 'delta': 'DRAFT_ANSWER'}})
        for kind in ('thinking_end', 'thinking_signature', 'redacted_thinking'):
            emit({'type': 'message_update', 'assistantMessageEvent': {'type': kind, 'delta': 'PRIVATE'}})
        emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': tail}})
        emit({'type': 'tool_execution_start', 'toolName': 'read', 'toolCallId': 'read-1'})
        if fails:
            raise RuntimeError('PRIVATE_DIAGNOSTIC')
        return 'Final answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('thinking-task', 'thinking-attempt', 'direct', 'Explain', (), (), host.identity, 3)
    host.submit(request)
    deadline = time.monotonic() + 3
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    receipt = host.read(request.task_id)
    events = receipt['events']
    thinking = [event for event in events if event['type'] == 'assistant_thinking_delta']
    assert ''.join(event['text'] for event in thinking) == thought + tail
    assert all(0 < len(event['text']) <= 256 for event in thinking)
    assert [event['event_id'] for event in events] == ['event-' + str(index + 1) for index in range(len(events))]
    draft_index = next(index for index, event in enumerate(events) if event['type'] == 'assistant_delta')
    assert ''.join(event['text'] for event in events[:draft_index] if event['type'] == 'assistant_thinking_delta') == thought
    tool_index = next(index for index, event in enumerate(events) if event['type'] == 'tool_execution_start')
    assert all(events.index(event) < tool_index for event in thinking)
    assert 'PRIVATE' not in str(receipt)
    assert receipt['result']['answer'] == ('Final answer' if not fails else '')
    assert receipt['result']['sources'] == []


def test_preview_idle_callback_flushes_thinking_before_the_next_model_frame(tmp_path, monkeypatch):
    from capstone_agent.general_pi_server import GeneralPiHost
    monkeypatch.setenv('CAPSTONE_THINKING_PREVIEW', '1')
    observed = []
    def run(request, cancelled, emit):
        for text in ('a', 'b'):
            emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': text}})
        time.sleep(.1)
        emit.on_idle()
        observed.extend(event['text'] for event in host.read(request.task_id)['events']
                        if event['type'] == 'assistant_thinking_delta')
        return 'Done', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('idle-thinking-task', 'idle-attempt', 'direct', 'Explain', (), (), host.identity, 3)
    host.submit(request)
    deadline = time.monotonic() + 3
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    assert observed == ['a', 'b']


def test_cancelled_native_thinking_drops_pending_and_late_text(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    ready, release = threading.Event(), threading.Event()
    def run(request, cancelled, emit):
        emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': 'Visible before cancel'}})
        emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': 'PENDING'}})
        ready.set()
        release.wait(2)
        if cancelled():
            raise InterruptedError('cancelled')
        emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'thinking_delta', 'delta': 'LATE'}})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('cancel-thinking', 'attempt-cancel', 'direct', 'Explain', (), (), host.identity, 3)
    host.submit(request)
    assert ready.wait(2)
    host.cancel(request.task_id)
    release.set()
    deadline = time.monotonic() + 3
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.005)
    receipt = host.read(request.task_id)
    assert receipt['result']['status'] == 'cancelled'
    assert ''.join(event.get('text', '') for event in receipt['events']) == 'Visible before cancel'


@pytest.mark.parametrize('fails', [False, True])
def test_host_coalesces_text_before_sequence_assignment_and_flushes_before_tools_and_failure(tmp_path, fails):
    from capstone_agent.general_pi_server import GeneralPiHost
    prefix = '甲乙丙丁' * 100
    tail = '结束前的最后一段'
    def run(request, cancelled, emit):
        emit({'type': 'turn_start'})
        for index, char in enumerate(prefix):
            emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'text_delta', 'delta': char}})
            if index == 0:
                assert host.read(request.task_id)['events'][-1]['text'] == char
        emit({'type': 'tool_execution_start', 'toolName': 'read', 'toolCallId': 'read-1'})
        for char in tail:
            emit({'type': 'message_update', 'assistantMessageEvent': {'type': 'text_delta', 'delta': char}})
        if fails:
            raise RuntimeError('PRIVATE runtime failure')
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('stream-task', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    result = host.read(request.task_id)
    assert result['status'] == ('failed' if fails else 'completed')
    events = result['events']
    assert [e['event_id'] for e in events] == ['event-' + str(n) for n in range(1, len(events) + 1)]
    text_events = [e for e in events if e['type'] == 'assistant_delta']
    assert ''.join(e['text'] for e in text_events) == prefix + tail
    assert len(text_events) < 10
    tool_index = next(i for i, e in enumerate(events) if e['type'] == 'tool_execution_start')
    assert ''.join(e.get('text', '') for e in events[:tool_index]) == prefix
    assert 'PRIVATE' not in str(result)


@pytest.mark.parametrize('error,code', [
    ('continuation_no_progress', 'native_continuation_no_progress'),
    ('task_goal_blocked', 'native_goal_blocked'),
    ('model_output_limit', 'native_model_output_limit'),
    ('model_rate_limit', 'native_model_rate_limit'),
    ('model_output_rejected', 'native_model_output_rejected'),
    ('General Pi did not complete', 'native_model_turn_incomplete'),
    (ValueError('General Pi answer is invalid'), 'native_model_empty_answer'),
    ('General Pi ended before completion', 'native_executor_process_ended'),
    ('General Pi rejected request', 'native_executor_request_rejected'),
    (ValueError('research branch does not belong to the committed parent action'), 'native_research_branch_invalid'),
    (ValueError('research branch identity changed'), 'native_research_branch_invalid'),
    ('PRIVATE provider detail', 'native_execution_error'),
    (ModuleNotFoundError('PRIVATE dependency path'), 'native_runtime_dependency_missing'),
])
def test_native_failure_reason_survives_host_result_and_restart(tmp_path, error, code):
    from capstone_agent.general_pi_server import GeneralPiHost
    def fail(*args):
        if isinstance(error, Exception):
            raise error
        raise RuntimeError(error)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=fail)
    request = PiTaskRequest('failure-task', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    result = host.read(request.task_id)['result']
    assert result['failure'] == {'code': code, 'phase': 'execution'}
    assert 'PRIVATE' not in str(result)
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity,
        run_task=lambda *_: pytest.fail('Task repeated'))
    restarted.submit(request)
    assert restarted.read(request.task_id)['result']['failure'] == result['failure']


@pytest.mark.parametrize('later_main', [False, True])
def test_host_retains_main_request_deadline_in_failure_and_trace(tmp_path, later_main):
    from capstone_agent.general_pi_server import GeneralPiHost, _task_record

    def fail(req, cancelled, emit, **kwargs):
        emit({'type': 'message_end', 'message': {
            'role': 'assistant', 'content': [], 'stopReason': 'error',
            'errorCode': 'model_turn_incomplete',
        }})
        raise RuntimeError('General Pi did not complete')

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=fail)
    request = PiTaskRequest('pi-' + 'b' * 64, 'attempt', 'direct', 'Explain', (), (), host.identity, 60)
    bindings = {
        'request-1': {'kind': 'main', 'status': 'cancelled', 'cancel_reason': 'timeout'},
        'request-2': {'kind': 'analysis', 'status': 'cancelled', 'cancel_reason': 'timeout'},
    }
    if later_main:
        bindings['request-3'] = {'kind': 'main', 'status': 'failed'}
    (tmp_path / 'storage').mkdir(exist_ok=True)
    record = _task_record(request)
    record['model_request_pool_bindings'] = bindings
    host._tasks[request.task_id] = record
    host._execute(request, record)
    reason = 'model_turn_incomplete' if later_main else 'model_request_timeout'
    assert record['result']['failure']['code'] == 'native_' + reason
    assert any(e.get('phase') == 'response_completed' and e.get('error_code') == reason
               for e in host.read(request.task_id)['events'])


def test_host_prefers_recorded_model_connection_failure_over_incomplete_turn(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def fail(*args):
        error = RuntimeError('General Pi did not complete')
        error.provider_failure = 'model_connection_failed'
        raise error
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=fail)
    request = PiTaskRequest('network-failure-task', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    assert host.read(request.task_id)['result']['failure']['code'] == 'native_model_connection_failed'


def test_host_persists_stream_aborted_receipt_with_sanitized_diagnostics(tmp_path):
    import json
    from capstone_agent.general_pi_server import GeneralPiHost

    def fail(*args):
        error = RuntimeError('model_stream_aborted')
        error.provider_failure = 'model_stream_aborted'
        error.provider_detail = {
            'status': 200,
            'relay_failure': 'stream_aborted',
            'finish_reason': 'abort',
            'stream_done': True,
            'response_bytes': 128,
            'secret_leak': 'PRIVATE_SECRET',
        }
        error.model_diagnostic = {
            'finish_reason': 'abort',
            'empty_error': False,
            'pattern': 'finish_reason',
            'raw': 'PRIVATE_SECRET',
        }
        raise error

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=fail)
    request = PiTaskRequest('stream-abort-task', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    assert host.read(request.task_id)['result']['failure'] == {'code': 'native_model_stream_aborted', 'phase': 'execution'}
    receipt = json.loads((host.storage.root / 'failures' / f'{request.task_id}.json').read_text())
    assert receipt['reason_code'] == 'model_stream_aborted'
    assert receipt['provider_detail'] == {
        'status': 200,
        'relay_failure': 'stream_aborted',
        'finish_reason': 'abort',
        'stream_done': True,
        'response_bytes': 128,
    }
    assert receipt['model_diagnostic'] == {
        'finish_reason': 'abort',
        'empty_error': False,
        'pattern': 'finish_reason',
    }
    assert 'PRIVATE_SECRET' not in json.dumps(receipt)


def test_v2_service_advertises_support_and_retains_public_context(tmp_path):
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.general_pi_server import GeneralPiHost
    received = []
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'},
        run_task=lambda request, *_: received.append(request) or ('Answer', {}))
    assert host.capability['task_schemas'] == ['capstone-pi-task/1', 'capstone-pi-task/2']
    request = PiTaskRequest('task-v2', 'attempt', 'direct', 'Explain', (), (), host.identity, 2,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Explain'})
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    assert received[0].business_context == request.business_context
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity,
        run_task=lambda *_: pytest.fail('Task repeated'))
    restarted.submit(request)
    assert restarted.read(request.task_id)['result']['answer'] == 'Answer'


@pytest.mark.parametrize('gateway_reason', ['not_configured', 'gateway_endpoint_rejected', 'PRIVATE_CANARY'])
def test_native_runner_writes_business_context_as_private_data(tmp_path, monkeypatch, gateway_reason):
    import capstone_agent.general_pi_server as module
    from capstone_agent.business_context import BusinessContext
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setattr(module.os, 'chown', lambda *_: None)
    captured = []
    captured_files = []
    def launch(**kwargs):
        assert 'applicationPolicy' not in kwargs['sdk_config'], 'network state must not invent a tool allowlist'
        kwargs['workspace'].mkdir(parents=True)
        (kwargs['workspace'].parent / ('.inputs-' + kwargs['workspace'].name)).mkdir()
        captured.append(__import__('json').dumps(kwargs['sdk_config']['context']))
        captured_files.extend(kwargs['sdk_config']['contextFiles'])
        return ('pi',), {}
    monkeypatch.setattr(module, 'native_pi_launch', launch)
    class Process:
        def __init__(self, argv, environment, workspace, **kwargs):
            self.usage = {}
        def run(self, *_args, **kwargs):
            return 'Answer'
        def stop(self):
            pass
    monkeypatch.setattr(module, 'GeneralPiProcess', Process)
    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    from capstone_agent.native_network_policy import NativeNetworkPolicy
    network_policy = NativeNetworkPolicy(apply_rules=lambda _: None)
    network_policy.start()
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790', network_policy=network_policy)
    runner.gateway_publication = {'available': False, 'reason': gateway_reason}
    context = BusinessContext.empty('workspace', 0)
    request = PiTaskRequest('task', 'attempt', 'direct', 'Explain', (), (), {'engine': 'pi'}, 2,
        business_context=context, resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Explain'})
    runner(request, lambda: False, lambda _: None)
    import json
    assert json.loads(captured[0])['business_context'] == context.to_document()
    gateway_status = next(item['content'] for item in captured_files if item['path'] == 'registered-data-gateway-status')
    assert (gateway_reason if gateway_reason != 'PRIVATE_CANARY' else 'gateway_unavailable') in gateway_status
    assert 'PRIVATE_CANARY' not in gateway_status
    state = json.loads(captured[0])['execution_state']
    assert state['task_id'] == request.task_id
    assert state['parent_attempt_id'] == request.parent_attempt_id
    assert state['task_status'] == 'running'
    assert state['scope'] == 'current_native_task_only'
    assert state['operating_system_processes_observed'] is False
    assert state['other_tasks_observed'] is False
    assert isinstance(state['observed_at_ms'], int)
    capacity = json.loads((root / 'tasks' / request.task_id / '.runtime-capacity.json').read_text())
    assert capacity['execution']['timeout_seconds'] == request.timeout_seconds
    assert capacity['dimensions']['gateway_relay_task_requests']['effective'] == 8
    assert capacity['dimensions']['mcp_call_count']['effective'] == 0


@pytest.mark.parametrize('raw,tamper,completed', [
    ('{"number":1.0,"text":"电网"}', False, True),
    ('{"number":1.0,"text":"电网"}', True, False),
    ('{"number":NaN}', False, False),
])
def test_mcp_observation_is_host_bound_external_data(tmp_path, raw, tamper, completed):
    import json
    from capstone_agent.general_pi_server import GeneralPiHost
    descriptor_sha, tool_sha = 'a' * 64, 'b' * 64
    def run(request, _cancelled, emit):
        emit({'type': 'tool_execution_end', 'toolName': 'audit_network', 'toolCallId': 'call-1',
            'result': {'content': [{'type': 'text', 'text': raw}], 'details': {
                'kind': 'external_mcp_observation', 'task_id': request.task_id,
                'parent_attempt_id': request.parent_attempt_id, 'descriptor_sha256': descriptor_sha,
                'tool': 'audit_network', 'tool_schema_sha256': tool_sha,
                'output_sha256': __import__('hashlib').sha256((raw + ' ' if tamper else raw).encode()).hexdigest()}}})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    host.capability['resource_profiles'] = {'direct_pi': {'load_receipt': {
        'descriptor_sha256': descriptor_sha, 'tool_schema_hashes': {'audit_network': tool_sha}}}}
    request = PiTaskRequest('task-mcp', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    result = host.read(request.task_id)['result']
    if not completed:
        assert result['status'] == 'failed'
        assert not result['sources']
        return
    source = result['sources'][0]
    assert source['kind'] == 'external_mcp_observation'
    assert source['metadata']['tool_schema_sha256'] == tool_sha
    assert 'result_refs' not in json.dumps(result) and 'evidence_refs' not in json.dumps(result)


def test_missing_validator_dependency_returns_a_confirmed_pre_admission_error(tmp_path, monkeypatch):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server

    def missing_module(_document):
        raise ModuleNotFoundError('fixture private module')

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'},
                         run_task=lambda *_: pytest.fail('Task was admitted'))
    monkeypatch.setattr(PiTaskRequest, 'from_document', staticmethod(missing_module))
    server = make_server(host, control_token='fixture-token', address=('127.0.0.1', 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        response = httpx.post(f'http://127.0.0.1:{server.server_port}/tasks', json={},
                              headers={'Authorization': 'Bearer fixture-token'})
        assert response.status_code == 503
        assert response.json() == {'error': 'executor_validation_unavailable'}
        assert not host._tasks
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_executor_service_binds_identity_and_control_authorization(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'},
                         run_task=lambda request, cancelled, emit: ('General answer', {}))
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        ready = httpx.get(origin + '/health/ready')
        assert ready.status_code == 200 and ready.json() == {'status': 'ready'}
        assert ready.headers['cache-control'] == 'no-store'
        discovery = httpx.get(origin + '/health/ready', headers={'Authorization': 'Bearer host-secret'})
        assert discovery.json() == {'identity': host.identity, 'capability': host.capability}
        assert httpx.post(origin + '/tasks', json={}).status_code == 401
        client = HttpGeneralPiExecutor(origin, identity=host.identity, capability=host.capability,
                                      control_token='host-secret')
        request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
            'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
            'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
        result = client.execute(request, NodeControl(lambda: None, time.monotonic()+2), lambda _: None)
        assert result.answer == 'General answer'
        assert result.status == 'completed'
        assert client.observe_task_contact('t1', 'a1', host.identity) == 'completed'
        assert client.observe_task_contact('t1', 'other_attempt', host.identity) == 'unknown'
        assert list(tmp_path.glob('receipts/records/*.json'))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize('operation', ['capstone_records', 'capstone_excerpt'])
def test_debug_record_paging_crosses_the_leased_http_channel(tmp_path, monkeypatch, operation):
    from types import SimpleNamespace
    from capstone_agent.debug_investigations import InvestigationRegister
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from test_attempt_records import completed_task

    monkeypatch.setenv('CAPSTONE_DEPLOYMENT_STAGE', 'local')
    monkeypatch.setenv('CAPSTONE_DEBUG_COMMANDS', '1')
    service, claim = completed_task()
    register = InvestigationRegister(service)
    scope = (claim.workspace_name, claim.thread_id)
    row = register.start(*scope, 'http-debug', '读取事件', claim.attempt.attempt_id)
    failure = row['observation']['first_failure']['seq']
    received = []

    def acquire(task_id, grant, _socket, *, channel):
        if grant != 'fixture-internal-grant' or channel != 'gateway':
            raise PermissionError()
        return task_id

    class Runner:
        relay = SimpleNamespace(acquire=acquire, release=lambda _: None)

        def __call__(self, request, cancelled, emit):
            url = f'{origin}/debug-tools/{request.task_id}'
            query = ({'after': failure - 1} if operation == 'capstone_records'
                     else {'event_seq': failure, 'field': 'input_excerpt', 'offset': 1000})
            request_body = {'call_id': 'page-one', 'name': 'agent_debug_observe',
                            'arguments': {'operation': operation, 'query': query}}
            denied = httpx.post(url, json=request_body)
            assert denied.status_code == 403
            headers = {'Authorization': 'Bearer fixture-internal-grant'}
            for _ in range(40):
                assert not cancelled()
                response = httpx.post(url, headers=headers, json=request_body)
                response.raise_for_status()
                packet = response.json()
                if not packet.get('pending'):
                    received.append(packet)
                    return '已读取调查事件。', {}
                time.sleep(0.025)
            raise AssertionError('Debug paging receipt did not arrive')

    runner = Runner()
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'}, run_task=runner)
    host.capability['resource_profiles'] = {'direct_pi': {'revision': 'fixture'}}
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        client = HttpGeneralPiExecutor(origin, identity=host.identity, capability=host.capability,
                                       control_token='host-secret')
        diagnosis = register.diagnose(*scope, row['investigation_id'], client)
        assert diagnosis['status'] == 'completed'
        if operation == 'capstone_records':
            assert received[0]['is_error'] is False
            assert received[0]['result']['attempt_id'] == claim.attempt.attempt_id
            assert received[0]['result']['events'][0]['event_seq'] == failure
        else:
            assert received[0]['is_error'] is False
            assert received[0]['result'] == {
                'attempt_id': claim.attempt.attempt_id, 'event_seq': failure,
                'event_type': 'validation_observation', 'field': 'input_excerpt', 'status': 'not_applicable',
            }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_network_control_requires_host_credential_and_returns_applied_state(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.native_network_policy import NativeNetworkPolicy
    policy = NativeNetworkPolicy(apply_rules=lambda _: None)
    policy.start()
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'},
                         run_task=lambda *_: ('Answer', {}))
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0), network_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        assert httpx.get(origin + '/network-policy').status_code == 401
        assert httpx.post(origin + '/network-policy', json={'external_access': True}).status_code == 401
        headers = {'Authorization': 'Bearer host-secret'}
        assert httpx.get(origin + '/network-policy', headers=headers).json()['external_access'] is False
        response = httpx.post(origin + '/network-policy', headers=headers, json={'external_access': True})
        assert response.status_code == 200
        assert response.json() == {'external_access': True, 'enforced': True}
        audit = (tmp_path / 'receipts' / 'network-policy.jsonl').read_text()
        assert '"external_access": true' in audit
        assert httpx.post(origin + '/network-policy', headers=headers,
                          json={'external_access': 'yes'}).status_code == 400
        def disk_full(*_):
            raise OSError('audit disk is full')
        host.record_network_policy = disk_full
        assert httpx.post(origin + '/network-policy', headers=headers,
                          json={'external_access': False}).status_code == 503
        assert policy.state()['external_access'] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_gateway_controls_refresh_actual_publication_and_preserve_active_task_source(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server

    class Access:
        catalog = {'tools': {}, 'revision': 'one'}
        def __init__(self, name):
            self.name = name
        def publication(self):
            return {'available': True, 'catalog': self.catalog, 'identity': {'instance_name': self.name}}

    class Registry:
        current_access = Access('first')
        selected = 'first'
        def publication_for(self, binding, *, refresh, cached_only):
            assert (binding, refresh, cached_only) == ({'connection_id': 'first'}, False, True)
            return self.current_access.publication()
        def snapshot(self):
            return {'schema': 'capstone-gateway-connections/1', 'revision': 1,
                    'selected_id': self.selected, 'entries': [], 'checking': False}
        def select(self, identifier, *, commit_guard=None):
            from contextlib import nullcontext
            with commit_guard() if commit_guard is not None else nullcontext():
                self.selected = identifier
                self.current_access = Access(identifier)
            return self.snapshot()
        def refresh(self):
            return {**self.snapshot(), 'checking': True}
        def reload_contract(self):
            self.current_access.catalog = {'tools': {}, 'revision': 'refreshed'}
            return {**self.snapshot(), 'checking': True}

    class Runner:
        gateway_registry = Registry()
        gateway = gateway_registry.current_access
        def __call__(self, *_):
            return 'Answer', {}

    runner = Runner()
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'}, run_task=runner)
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    headers = {'Authorization': 'Bearer host-secret'}
    try:
        assert httpx.get(origin + '/gateway-connections').status_code == 401
        assert httpx.get(origin + '/gateway-connections', headers=headers).status_code == 200
        client = HttpGeneralPiExecutor(origin, identity=host.identity, capability=host.capability, control_token='host-secret')
        assert client.capability['data_gateway']['identity']['instance_name'] == 'first'
        cached = client.thread_gateway_publication({'connection_id': 'first'}, cached_only=True)
        assert cached['identity']['instance_name'] == 'first'
        host._tasks['active'] = {'status': 'running'}
        assert httpx.post(origin + '/gateway-connections/select', headers=headers, json={'id': 'second'}).status_code == 409
        assert runner.gateway.name == 'first'
        host._tasks.pop('active')
        response = client.control_gateway_connections('select', {'id': 'second'})
        assert response['selected_id'] == 'second'
        assert runner.gateway.name == 'second'
        assert client.capability['data_gateway']['identity']['instance_name'] == 'second'
        assert client.control_gateway_connections('refresh', {})['checking'] is True
        assert client.capability['data_gateway']['catalog']['revision'] == 'refreshed'
        # A selected service may recover after startup failed. Health prepares
        # its access independently; publication applies only when idle.
        runner.gateway = None
        host.capability['data_gateway'] = {'available': False, 'reason': 'gateway_timeout'}
        runner.gateway_registry.current_access = Access('recovered')
        host._tasks['active'] = {'status': 'running'}
        assert client.capability['data_gateway']['available'] is False
        host._tasks.pop('active')
        assert client.capability['data_gateway']['identity']['instance_name'] == 'recovered'
        assert runner.gateway.name == 'recovered'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_cancel_service_stops_child_and_duplicate_tasks_do_not_repeat_actions(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    calls = []
    def run(request, cancelled, emit):
        calls.append(request.task_id)
        while not cancelled():
            time.sleep(0.01)
        raise InterruptedError()
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'delegated', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    host.submit(request)
    host.cancel('t1')
    deadline = time.monotonic()+2
    while host.read('t1')['status'] in {'queued', 'running'} and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls == ['t1']
    assert host.read('t1')['result']['status'] == 'cancelled'


def test_service_restart_replays_receipt_without_repeating_work(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'delegated', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': {'engine': 'pi'}, 'timeout_seconds': 2})
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
                         run_task=lambda *_: ('Saved answer', {}))
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    restarted = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
        run_task=lambda *_: (_ for _ in ()).throw(AssertionError('repeated work')))
    restarted.submit(request)
    assert restarted.read('t1')['result']['answer'] == 'Saved answer'
    assert restarted.task_contact('t1', 'a1') == {'status': 'completed'}


def test_task_contact_distinguishes_saved_admission_from_missing_record(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
                         run_task=lambda *_: pytest.fail('contact query started work'))
    request = PiTaskRequest('t1', 'a1', 'direct', 'Explain', (), (), host.identity, 2)
    assert host.task_contact('t1', 'a1') == {'status': 'unknown'}
    host.storage.save(request.to_document(), None)
    assert host.task_contact('t1', 'a1') == {'status': 'admitted'}
    assert host.task_contact('t1', 'a2') == {'status': 'unknown'}
    assert not host._tasks


def test_launch_failure_saves_terminal_proof_and_does_not_repeat(tmp_path, monkeypatch):
    from capstone_agent.general_pi_server import GeneralPiHost
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
                         run_task=lambda *_: pytest.fail('task must not run'))
    request = PiTaskRequest('t1', 'a1', 'direct', 'Explain', (), (), host.identity, 2)

    def fail_start(_thread):
        raise RuntimeError('test launch failure')

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, 'start', fail_start)
        host.submit(request)
    receipt = host.read('t1')['result']
    assert receipt['failure'] == {'code': 'native_launch_not_started', 'phase': 'execution'}
    assert host.storage.load('t1')['result'] == receipt
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity,
                               run_task=lambda *_: pytest.fail('saved failure must not replay'))
    restarted.submit(request)
    assert restarted.read('t1')['result'] == receipt


def test_contact_recovers_exact_historical_executor_receipts(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    old = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'before'},
                        run_task=lambda *_: ('Old saved answer', {}))
    completed = PiTaskRequest('t_done', 'a_done', 'direct', 'Explain', (), (), old.identity, 2)
    admitted = PiTaskRequest('t_admitted', 'a_admitted', 'direct', 'Explain', (), (), old.identity, 2)
    old.submit(completed)
    deadline = time.monotonic() + 3
    while old.read('t_done')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    assert old.read('t_done')['status'] == 'completed'
    old.storage.save(admitted.to_document(), None)
    new = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'after'},
                        run_task=lambda *_: pytest.fail('contact query started work'))
    server = make_server(new, control_token='fixture-token', address=('127.0.0.1', 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = HttpGeneralPiExecutor(f'http://127.0.0.1:{server.server_port}',
            identity=new.identity, capability=new.capability, control_token='fixture-token')
        assert client.observe_task_contact('t_admitted', 'a_admitted', old.identity) == 'admitted'
        assert client.observe_task_contact('t_admitted', 'wrong_parent', old.identity) == 'unknown'
        assert client.observe_task_contact('t_admitted', 'a_admitted', new.identity) == 'unknown'
        assert client.observe_terminal_task('t_admitted', 'a_admitted', old.identity) is None
        result = client.observe_terminal_task('t_done', 'a_done', old.identity)
        assert result is not None and result.answer == 'Old saved answer'
        assert client.observe_terminal_task('t_done', 'wrong_parent', old.identity) is None
        assert not new._tasks
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_task_runner_failure_retains_private_category_without_error_message(tmp_path):
    import json
    from capstone_agent.general_pi_server import GeneralPiHost
    def broken(*args):
        raise OSError(30, 'PRIVATE_SENSITIVE_MESSAGE')
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=broken)
    request = PiTaskRequest('task-private-failure', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    record = json.loads((tmp_path / 'receipts/failures/task-private-failure.json').read_text())
    assert all(item['module'].startswith('capstone_agent.') for item in record.pop('origin'))
    assert record == {'schema': 'capstone-pi-private-failure/1', 'task_id': request.task_id,
                      'phase': 'task_runner', 'exception_type': 'OSError', 'errno': 30}
    assert 'PRIVATE_SENSITIVE_MESSAGE' not in json.dumps(record)


@pytest.mark.parametrize('message,reason', [
    ('General Pi frame exceeds bounds', 'rpc_frame_too_large'),
    ('General Pi ended before completion', 'rpc_process_ended'),
    ('General Pi rejected request', 'rpc_request_rejected'),
    ('General Pi did not complete', 'model_turn_incomplete'),
    ('model_context_limit', 'model_context_limit'),
    ('General Pi task deadline exceeded', 'task_deadline_exceeded'),
])
def test_private_frame_failure_has_fixed_operator_reason(tmp_path, message, reason):
    import json
    from capstone_agent.general_pi_server import GeneralPiHost
    def broken(*args):
        raise RuntimeError(message)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=broken)
    request = PiTaskRequest('task-frame-failure', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    record = json.loads((tmp_path / 'receipts/failures/task-frame-failure.json').read_text())
    assert record['reason_code'] == reason


def test_host_publishes_owner_receipt_in_bounded_tool_activity(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    from test_tool_execution_receipt import receipt
    value = receipt()
    value.update(task_id='t1', call_id='call-1')
    def run(request, cancelled, emit):
        emit({'type': 'tool_execution_end', 'toolName': 'published', 'toolCallId': 'call-1',
              'result': {'details': {'execution_receipt': value}}})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest('t1', 'attempt', 'direct', 'Explain', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    assert host.read('t1')['events'][0]['activity']['execution_receipt'] == value


def test_sources_reference_actual_host_observed_tool_results(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, cancelled, emit):
        emit({'type': 'tool_execution_end', 'toolName': 'bash', 'toolCallId': 'call-1',
              'isError': True, 'result': {'content': [{'type': 'text', 'text': 'Observed output'}]}})
        return 'Answer', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    sources = host.read('t1')['result']['sources']
    assert len(sources) == 1
    assert sources[0]['kind'] == 'native_tool_observation'
    assert sources[0]['task_id'] == 't1'
    assert sources[0]['metadata']['tool_name'] == 'bash'
    assert host.read('t1')['events'][0] == {'event_id': 'event-1', 'type': 'tool_execution_end',
        'tool_name': 'bash', 'tool_call_id': 'call-1', 'is_error': True,
        'activity': {'output_excerpt': 'Observed output'}}
    assert list((tmp_path / 'receipts/observations/t1').glob('*.json'))


@pytest.mark.parametrize('mode',['valid','unpresentable','forged'])
@pytest.mark.parametrize('electrical', [False, True])
def test_gateway_source_hint_requires_host_receipt_even_after_capture_budget(tmp_path,monkeypatch,mode,electrical):
    import asyncio
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    from capstone_agent.general_pi_server import GeneralPiHost
    import capstone_agent.general_pi_server as server_module
    from test_grid_source_topology import Gateway
    original=server_module.limits
    class NoCapture:
        def __getattr__(self,name):
            return 0 if name=='context_references' else getattr(original,name)
    monkeypatch.setattr(server_module,'limits',NoCapture())
    client=Gateway()
    tool_name = 'registered_view' if mode == 'valid' else 'data_gateway_renamed_view'
    client.catalog['tools'][tool_name]=client.catalog['tools'].pop('data_gateway_get_network_topology_view')
    client.catalog['tool_hashes'][tool_name]=client.catalog['tool_hashes'].pop('data_gateway_get_network_topology_view')
    arguments={'scope_id':'north','level':'region'}
    if electrical:
        from test_grid_electrical_view import v2_manifest
        client.data=v2_manifest()
        arguments={'model_ref':'model:one','view_schema':'gateway-electrical-view/2'}
    if mode=='unpresentable':
        if electrical:client.data['state']='preparing'
        else:client.data['next_node_offset']=0
    gateway=DataGatewayAccess(client,client.catalog)
    class Runner:
        def __call__(self,request,cancelled,emit):
            gateway.bind(request.task_id,request.parent_attempt_id, {tool_name})
            response=asyncio.run(gateway.call(request.task_id,{'call_id':'view-one',
                'name':tool_name,'arguments':arguments}))
            details=response['observation']
            if mode=='forged':details={**details,'output_sha256':'forged'}
            emit({'type':'tool_execution_end','toolName':tool_name,
                'toolCallId':'view-one','isError':False,'result':{
                    'content':[{'type':'text','text':response['result_json']}],'details':details}})
            return 'Answer',{}
    runner=Runner();runner.gateway=gateway
    host=GeneralPiHost(root=tmp_path,identity={'engine':'pi'},run_task=runner)
    request=PiTaskRequest('hint-task','hint-attempt','direct','Read source',(),(),host.identity,2)
    host.submit(request)
    deadline=time.monotonic()+2
    while host.read(request.task_id)['status']=='running' and time.monotonic()<deadline:time.sleep(.005)
    saved=host.read(request.task_id)
    assert saved['result']['status']==('failed' if mode=='forged' else 'completed')
    hints=[event['source_view'] for event in saved['events'] if 'source_view' in event]
    assert len(hints)==(1 if mode=='valid' else 0)
    assert len([event for event in saved['events']
                if event.get('gateway_event_provenance') == 'host_verified']) == (0 if mode == 'forged' else 1)
    if hints:
        assert hints[0]['schema']==('capstone-electrical-view-request/1' if electrical else 'capstone-grid-source-view-request/1')
        if electrical:assert hints[0]['model_revision']=='revision-one'
        else:assert hints[0]['scope_name']=='North'
        assert 'nodes' not in hints[0]


def test_gateway_response_loss_uses_host_call_identity(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost

    diagnostic = {'business_response': 'unavailable', 'automatic_retry': False,
                  'gateway_observed_status': 'ok', 'catalog_revision': 'revision-one',
                  'instance_id': 'instance-one'}

    class Gateway:
        def response_loss(self, task_id, call_id, name):
            if (task_id, call_id, name) == ('diagnostic-task', 'call-one', 'registered_query'):
                return diagnostic
            return None

    class Runner:
        task_gateways = {'diagnostic-task': Gateway()}

        def __call__(self, task, cancelled, emit):
            for call_id in ('call-one', 'call-two'):
                emit({'type': 'tool_execution_end', 'toolName': 'registered_query',
                      'toolCallId': call_id, 'isError': True, 'result': {}})
            return 'No response available', {}

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=Runner())
    request = PiTaskRequest('diagnostic-task', 'diagnostic-attempt', 'direct',
                            'Check registered source', (), (), host.identity, 2)
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read(request.task_id)['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.005)
    saved = host.read(request.task_id)
    assert saved['result']['status'] == 'completed'
    assert [(event['tool_call_id'], event['gateway_response_loss'])
            for event in saved['events'] if 'gateway_response_loss' in event] == [('call-one', diagnostic)]
    assert [event['tool_call_id'] for event in saved['events']
            if event.get('gateway_event_provenance') == 'host_verified'] == ['call-one']


@pytest.mark.parametrize('forged',[False,True])
@pytest.mark.parametrize('failed',[False,True])
def test_service_bus_public_event_uses_host_issued_receipt(tmp_path,forged,failed):
    import asyncio
    from capstone_agent.general_pi_server import GeneralPiHost
    from test_data_gateway_relay import access,request as gateway_request
    gateway=access()
    async def call(*args,**kwargs):
        return {'isError':failed,'structuredContent':{'status':'error' if failed else 'success',
            'provenance':{'service_bus_calls':{'scope':'current_tool_call','attempt_count':17,
                'response_count':16,'details_truncated':True,'details':[]}},
            'data':{'service_bus_calls':{'scope':'job_business_fetch','attempt_count':999}}}}
    gateway.client.call=call
    class Runner:
        def __call__(self,task,cancelled,emit):
            gateway.bind(task.task_id,task.parent_attempt_id,set(gateway.catalog['tools']))
            response=asyncio.run(gateway.call(task.task_id,gateway_request()))
            details=response['observation']
            if forged:details={**details,'service_bus_calls':{**details['service_bus_calls'],'attempt_count':999}}
            emit({'type':'tool_execution_end','toolName':gateway_request()['name'],
                'toolCallId':gateway_request()['call_id'],'isError':failed,'result':{
                    'content':[{'type':'text','text':response['result_json']}],'details':details}})
            return 'Answer',{}
    runner=Runner();runner.gateway=gateway
    host=GeneralPiHost(root=tmp_path,identity={'engine':'pi'},run_task=runner)
    task=PiTaskRequest('service-bus-task','service-bus-attempt','direct','Read source',(),(),host.identity,2)
    host.submit(task)
    deadline=time.monotonic()+2
    while host.read(task.task_id)['status']=='running' and time.monotonic()<deadline:time.sleep(.005)
    saved=host.read(task.task_id)
    assert saved['result']['status']==('failed' if forged else 'completed')
    calls=[event['activity']['service_bus_calls'] for event in saved['events']
        if isinstance(event.get('activity'),dict) and 'service_bus_calls' in event['activity']]
    assert len(calls)==(0 if forged else 1)
    if calls:assert calls[0]['attempt_count']==17 and calls[0]['reused'] is False


@pytest.mark.parametrize('success',[False,True])
def test_failed_requested_render_cannot_become_completed_prose(tmp_path,success):
    from capstone_agent.general_pi_server import GeneralPiHost
    from hashlib import sha256
    class Runner:
        def __call__(self,request,cancelled,emit):
            emit({'type':'tool_execution_start','toolName':'agent_presentations','toolCallId':'deck',
                'args':{'operation':'render','document':{'spec':'slides.json','output':'report.pptx','pdf':False}}})
            if success:
                workspace=tmp_path/'tasks'/request.task_id;workspace.mkdir(parents=True,exist_ok=True)
                (workspace/'report.pptx').write_bytes(b'saved renderer output')
            emit({'type':'tool_execution_end','toolName':'agent_presentations','toolCallId':'deck',
                'isError':not success,'result':{'details':{'capability':'agent_presentations','ok':success,
                    'result':{'schema':'capstone-presentation-library-render/1','output':'report.pptx',
                        'output_sha256':sha256(b'saved renderer output').hexdigest()}}}})
            return 'I will fix the report.',{}
    host=GeneralPiHost(root=tmp_path,identity={'engine':'pi'},run_task=Runner())
    request=PiTaskRequest('report-failure','attempt','direct','Render saved report',(),(),host.identity,2)
    host.submit(request)
    deadline=time.monotonic()+2
    while host.read(request.task_id)['status']=='running' and time.monotonic()<deadline:time.sleep(.005)
    result=host.read(request.task_id)['result']
    assert result['status']==('completed' if success else 'failed')
    if not success:
        assert result['failure']['code']=='native_product_delivery_incomplete'
        assert not result['answer']


@pytest.fixture
def small_answer_envelope():
    from capstone_agent.application_capacity import initialize_capacity
    initialize_capacity({'control_document_bytes': 65536})
    yield
    initialize_capacity()


def test_verified_electrical_descriptor_keeps_v2_open_arguments():
    import json
    from capstone_agent.general_pi_server import _electrical_view_from_verified_result
    from test_grid_electrical_view import v2_manifest
    def result(data):
        return {'content': [{'text': json.dumps({'structuredContent': {'status': 'ok', 'data': data}})}]}
    root = _electrical_view_from_verified_result(result(v2_manifest()), {
        'model_ref': 'model:one', 'view_schema': 'gateway-electrical-view/2', 'selection_profile': 'station'})
    # A returned poll/read action can publish the same ready manifest with
    # view identity arguments, without repeating the original open selectors.
    assert _electrical_view_from_verified_result(result(v2_manifest()), {'job_ref': 'job-one'}) is not None
    assert _electrical_view_from_verified_result(result(v2_manifest()), {'view_ref': 'changed'}) is None
    assert root['view_schema'] == 'gateway-electrical-view/2'
    assert root['selection_profile'] == 'station'
    child = _electrical_view_from_verified_result(result(v2_manifest(view_ref='child', target='station-one')), {
        'model_ref': 'model:one', 'parent_view_ref': 'actual-parent',
        'expected_model_revision': 'revision-one', 'target': 'station-one'})
    assert child['parent_view_ref'] == 'actual-parent'
    assert 'selection_profile' not in child
    assert _electrical_view_from_verified_result(result(v2_manifest()), {
        'model_ref': 'model:one', 'view_schema': 'gateway-electrical-view/1'}) is None


def test_executor_revision_changes_when_the_published_v2_schema_changes(tmp_path):
    import ast
    from types import SimpleNamespace
    from capability_agent.runtime import (acceptance_policy, execution_queue, reference_policy, scheduling_policy,
                                          work_acceptance, work_contract, work_graph, work_journal, work_reference,
                                          work_runtime)
    from hashlib import sha256
    from pathlib import Path
    import capstone_agent.general_pi_server as server_module
    tree = ast.parse(Path(server_module.__file__).read_text())
    expressions = [value for node in ast.walk(tree) if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant) and key.value == 'executor_revision']
    assert len(expressions) == 1
    expression = expressions[0]
    resources = next(node for node in ast.walk(expression) if isinstance(node, ast.Tuple)
        and any(isinstance(item, ast.Constant) and item.value == 'general_pi_server.py' for item in node.elts))
    for item in resources.elts:
        path = tmp_path / item.value
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'fixed-resource')
    schema = tmp_path / 'resources/gateway-electrical-view-v2.schema.json'
    schema.write_bytes(Path(server_module.__file__).parent.joinpath(
        'resources/gateway-electrical-view-v2.schema.json').read_bytes())
    # Exercise the exact production hash expression without starting services.
    compiled = compile(ast.Expression(expression), '<executor_revision>', 'eval')
    namespace = {'sha256': sha256, 'Path': Path, '__file__': str(tmp_path / 'general_pi_server.py'),
                 'acceptance_policy': acceptance_policy, 'work_acceptance': work_acceptance,
                 'reference_policy': reference_policy, 'work_reference': work_reference,
                 'scheduling_policy': scheduling_policy,
                 'execution_queue': execution_queue, 'work_graph': work_graph, 'work_runtime': work_runtime,
                 'work_journal': work_journal, 'work_contract': work_contract}
    before = eval(compiled, namespace)
    for name in ('reader_policy.py', 'reader_handoff.py', 'reader_notation.py',
                 'turn_policy.py', 'instance_access.py', 'gateway_metadata.py', 'stream_progress.py',
                 'gateway_instance_dossier.py', 'gateway_connections.py', 'resources/observed-action.mjs'):
        policy = tmp_path / name
        original_policy = policy.read_bytes()
        policy.write_bytes(original_policy + b'\n')
        assert eval(compiled, namespace) != before
        policy.write_bytes(original_policy)
    for module in (acceptance_policy, work_acceptance, scheduling_policy, reference_policy, work_reference):
        module_path = Path(module.__file__)
        changed = tmp_path / module_path.name
        changed.write_bytes(module_path.read_bytes() + b'\n')
        assert eval(compiled, namespace | {module_path.stem: SimpleNamespace(__file__=str(changed))}) != before
    schema.write_bytes(schema.read_bytes() + b'\n')
    assert eval(compiled, namespace) != before


def test_verified_scope_root_descriptor_uses_the_gateway_returned_model_reference():
    import json
    from capstone_agent.general_pi_server import _electrical_view_from_verified_result
    from test_grid_electrical_view import v2_manifest
    result = {'content': [{'text': json.dumps({'structuredContent': {'status': 'ok',
        'data': v2_manifest(model_ref='opaque:gateway-returned-model')}})}]}
    arguments = {'scope': {'source_instance': 'source-one', 'object_type': 'grid', 'object_id': '000123'},
        'view_schema': 'gateway-electrical-view/2', 'selection_profile': 'station'}
    descriptor = _electrical_view_from_verified_result(result, arguments)
    assert descriptor['model_ref'] == 'opaque:gateway-returned-model'
    assert descriptor['selection_profile'] == 'station'
    assert _electrical_view_from_verified_result(result, {**arguments, 'model_ref': 'caller-ref'}) is None
    assert _electrical_view_from_verified_result(result, {**arguments, 'scope': {'object_type': 'grid'}}) is None


def test_invalid_native_answer_finishes_failed_instead_of_stranding_task(tmp_path, small_answer_envelope):
    from capstone_agent.general_pi_server import GeneralPiHost
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
                         run_task=lambda *_: ('字' * 64000, {}))
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic()+0.3
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    assert host.read('t1')['status'] == 'failed'


def test_missing_query_delivery_fails_the_task_instead_of_stranding_it(tmp_path, monkeypatch):
    import sys
    from capstone_agent.general_pi_server import GeneralPiHost
    monkeypatch.setitem(sys.modules, 'capstone_agent.query_delivery', None)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
                         run_task=lambda *_: ('三行均高于 0.95。', {}))
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't-delivery',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'List', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic() + 5
    while host.read('t-delivery')['status'] in {'queued', 'running'} and time.monotonic() < deadline:
        time.sleep(0.01)
    assert host.read('t-delivery')['status'] == 'failed'


def test_artifact_bytes_persist_and_workspaces_are_released(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, cancelled, emit):
        work = tmp_path / 'tasks' / request.task_id
        work.mkdir(parents=True)
        (work / 'output.txt').write_text('Saved product')
        return 'Done', {}
    identity = {'engine': 'pi'}
    host = GeneralPiHost(root=tmp_path, identity=identity, run_task=run)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not (tmp_path / 'tasks/t1').exists()
    result = host.read('t1')['result']
    artifact = result['artifacts'][0]
    restarted = GeneralPiHost(root=tmp_path, identity=identity, run_task=run)
    assert restarted.read_artifact('t1', artifact['artifact_id']) == b'Saved product'


def test_retention_keeps_tombstone_and_cannot_repeat_expired_side_effect(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    calls = []
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'},
        run_task=lambda request, *_: (calls.append(request.task_id) or 'Done', {}), retention_seconds=0.05)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.06)
    host.sweep()
    host.submit(request)
    assert calls == ['t1']
    assert host.read('t1')['result']['status'] == 'failed'
    assert 'not repeated' in host.read('t1')['result']['answer']


@pytest.mark.parametrize('mode', ['normal', 'debug'])
def test_storage_quota_rejects_new_work_without_losing_saved_products(tmp_path, monkeypatch, mode):
    import capstone_agent.application_capacity as capacity
    monkeypatch.setattr(capacity, '_current', capacity._profile(mode=mode))
    from capstone_agent.general_pi_storage import GeneralPiStorage
    storage = GeneralPiStorage(tmp_path, max_bytes=1024, max_receipts=1)
    storage.save({'task_id': 'first'}, {'answer': 'kept'})
    with pytest.raises(OSError, match='capacity'):
        storage.save({'task_id': 'second'}, None)
    from capstone_agent.application_capacity import CapacityExceeded
    with pytest.raises(CapacityExceeded, match='native_storage_bytes'):
        storage.observation('first', 'large', b'x' * 1024)
    assert storage.load('first')['result']['answer'] == 'kept'
    assert storage.load('second') is None


@pytest.mark.parametrize('mode', ['normal', 'debug'])
def test_record_cache_evicts_completed_records_and_keeps_durable_receipts(tmp_path, monkeypatch, mode):
    import capstone_agent.application_capacity as capacity
    from capstone_agent.general_pi_server import GeneralPiHost
    monkeypatch.setattr(capacity, '_current', capacity._profile(mode=mode))
    host = GeneralPiHost(root=tmp_path, identity={}, run_task=lambda *_: None, max_records=1)
    host.storage.save({'task_id': 'completed'}, {'answer': 'kept'})
    host._tasks['completed'] = {'status': 'completed'}
    host._make_room()
    assert host._tasks == {}
    assert host.storage.load('completed')['result']['answer'] == 'kept'
    host._tasks['active'] = {'status': 'running'}
    with pytest.raises(capacity.CapacityExceeded, match='native_record_count'):
        host._make_room()
    assert host._tasks == {'active': {'status': 'running'}}


def test_artifact_persistence_failure_settles_failed_and_preserves_workspace(tmp_path, monkeypatch, caplog):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, *_):
        workspace = tmp_path / 'tasks' / request.task_id
        workspace.mkdir(parents=True)
        (workspace / 'product.txt').write_text('Product')
        return 'Done', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    def fail(*_):
        raise OSError('Private storage unavailable')
    monkeypatch.setattr(host.storage, 'artifacts', fail)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic()+2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    assert host.read('t1')['status'] == 'failed'
    assert (tmp_path / 'tasks/t1/product.txt').read_text() == 'Product'
    assert host.storage.load('t1')['result']['status'] == 'failed'
    assert 'Native result persistence failed' in caplog.text
    assert 'Private storage unavailable' not in caplog.text


def test_products_over_eight_megabytes_use_the_configured_storage_quota(tmp_path):
    from capstone_agent.general_pi_storage import GeneralPiStorage
    from capstone_agent.general_pi_executor import collect_artifacts
    storage = GeneralPiStorage(tmp_path / 'receipts', max_bytes=32 * 1024**2)
    workspace = tmp_path / 'work'
    workspace.mkdir()
    for index in range(3):
        (workspace / f'data-{index}.csv').write_bytes(bytes([65 + index]) * (3 * 1024**2))
    artifacts = collect_artifacts(workspace, 'task', 'attempt')
    storage.artifacts('task', workspace, artifacts)
    storage.save({'task_id': 'task'}, {'artifacts': artifacts})
    for artifact in artifacts:
        assert len(storage.read_artifact('task', artifact['artifact_id'])) == 3 * 1024**2


def test_receipt_quota_failure_settles_and_keeps_verified_file_metadata(tmp_path, monkeypatch):
    from capstone_agent.application_capacity import CapacityExceeded
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, *_):
        workspace = tmp_path / 'tasks' / request.task_id
        workspace.mkdir(parents=True)
        (workspace / 'product.txt').write_text('Product')
        return 'Done', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    original = host.storage.save
    def save(request, result):
        if result is not None:
            raise CapacityExceeded('native_storage_bytes', 2049, 2048, 'persistence')
        return original(request, result)
    monkeypatch.setattr(host.storage, 'save', save)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    result = host.read('t1')['result']
    assert result['status'] == 'failed'
    assert result['failure']['capacity']['limit'] == 2048
    assert len(result['artifacts']) == 1
    assert (tmp_path / 'tasks/t1/product.txt').read_text() == 'Product'


def test_partial_persistence_keeps_verified_saved_descriptors(tmp_path, monkeypatch):
    from capstone_agent.general_pi_storage import GeneralPiStorage
    from capstone_agent.general_pi_executor import collect_artifacts
    storage = GeneralPiStorage(tmp_path / 'receipts')
    workspace = tmp_path / 'work'
    workspace.mkdir()
    (workspace / 'a.txt').write_text('first')
    (workspace / 'b.txt').write_text('second')
    original = storage.artifact_file
    calls = []
    def write(task_id, path, artifact, **kwargs):
        calls.append(path)
        if len(calls) == 2:
            raise OSError('storage unavailable')
        original(task_id, path, artifact, **kwargs)
    monkeypatch.setattr(storage, 'artifact_file', write)
    with pytest.raises(OSError) as failure:
        storage.artifacts('task', workspace, collect_artifacts(workspace, 'task', 'attempt'))
    assert [item['metadata']['path'] for item in failure.value.saved_artifacts] == ['a.txt']


def test_runner_failure_is_not_replaced_by_concurrent_cancellation(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    def run(request, cancelled, emit):
        host.cancel(request.task_id)
        raise ValueError('model_output_invalid')
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    result = host.read('t1')['result']
    assert result['status'] == 'failed'
    assert result['failure']['code'] == 'native_model_output_invalid'


def test_terminal_receipt_failure_settles_and_prevents_replay(tmp_path, monkeypatch, caplog):
    from capstone_agent.general_pi_server import GeneralPiHost
    calls = []
    def run(request, *_):
        calls.append(request.task_id)
        workspace = tmp_path / 'tasks' / request.task_id
        workspace.mkdir(parents=True)
        (workspace / 'product.txt').write_text('Retain this product')
        return 'Done', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=run)
    original_save = host.storage.save
    def save(request, result):
        if result is not None:
            raise OSError('private receipt path and credentials')
        return original_save(request, result)
    monkeypatch.setattr(host.storage, 'save', save)
    request = PiTaskRequest.from_document({'schema': 'capstone-pi-task/1', 'task_id': 't1',
        'parent_attempt_id': 'a1', 'entrypoint': 'direct', 'instruction': 'Explain', 'messages': [],
        'dependency_results': [], 'executor_identity': host.identity, 'timeout_seconds': 2})
    host.submit(request)
    deadline = time.monotonic() + 2
    while host.read('t1')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(.01)
    assert host.read('t1')['result']['failure']['code'] == 'native_artifact_persistence_failed'
    assert (tmp_path / 'tasks/t1/product.txt').read_text() == 'Retain this product'
    assert 'Native terminal failure receipt persistence failed' in caplog.text
    assert 'private receipt path and credentials' not in caplog.text
    restarted = GeneralPiHost(root=tmp_path, identity=host.identity, run_task=run)
    restarted.submit(request)
    assert calls == ['t1']


@pytest.mark.parametrize('requested_tool,accepted', [('data_gateway_bound_only', True), ('data_gateway_default_only', False)])
def test_admission_uses_bound_gateway_catalog_instead_of_default(tmp_path, monkeypatch, requested_tool, accepted):
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import POLICY_TEXT
    class Admitted(Exception):
        pass
    catalog = {'revision': 'bound-revision', 'tools': {'data_gateway_bound_only': {}}}
    access = SimpleNamespace(publication=lambda: {'available': True, 'catalog': catalog},
                             frozen_catalog=lambda revision: catalog if revision == 'bound-revision' else {})
    bindings = []
    def access_for(connection, instance):
        bindings.append((connection, instance))
        return connection, access
    def runner(*args):
        raise AssertionError('Admission test must not execute a task')
    runner.gateway_registry = SimpleNamespace(access_for=access_for)
    runner.gateway_publication = {'available': True, 'catalog': {'tools': {'data_gateway_default_only': {}}}}
    host = module.GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=runner)
    native = {'policy': {'schema': 'capstone-conversation-policy/1', 'system_policy': POLICY_TEXT,
        'allowed_tools': [requested_tool], 'external_lookup_enabled': False},
        'selected_task_records': [], 'selected_task_source': None, 'records_truncated': False,
        'gateway_binding': {'connection_id': 'selected', 'instance_id': 'bound-instance', 'catalog_revision': 'bound-revision'}}
    request = PiTaskRequest('bound-admission', 'attempt', 'direct', 'Explain', (), (), host.identity, 2,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Explain'}, native_context=native)
    monkeypatch.setattr(host, '_make_room', lambda: (_ for _ in ()).throw(Admitted()))
    with pytest.raises(Admitted if accepted else ValueError):
        host.submit(request)
    assert bindings == [('selected', 'bound-instance')]


@pytest.mark.parametrize('terminal', [False, True])
@pytest.mark.parametrize('request_digest', [None, 'a' * 64])
def test_selected_gateway_observation_reads_exact_bound_receipt_after_reopen(tmp_path, terminal, request_digest):
    import json
    from hashlib import sha256
    from capstone_agent.general_pi_storage import GeneralPiStorage

    task, attempt, tool, call = 'pi-source', 'attempt-source', 'data_gateway_read', 'call-source'
    binding = {'connection_id': 'one', 'instance_id': 'instance', 'catalog_revision': 'revision'}
    scope = dict(task_id=task, attempt_id=attempt, call_id=call, tool=tool,
                 workspace='enterprise', thread_id='thread-one', binding=binding, tool_hash='schema')
    raw = '{"data":{"data_ref":"opaque","points":[1,2,3]},"provenance":{"request_id":"original"}}'
    details = dict(kind='external_gateway_observation', task_id=task, parent_attempt_id=attempt,
                   tool_call_id=call, tool=tool, catalog_revision='revision', tool_schema_sha256='schema',
                   output_sha256=sha256(raw.encode()).hexdigest())
    if request_digest:
        details['arguments_sha256'] = request_digest
    body = json.dumps({'details': details, 'content': [{'type': 'text', 'text': raw}]}).encode()
    source_id = 'observation-0-' + sha256(body).hexdigest()
    storage = GeneralPiStorage(tmp_path)
    request = {'task_id': task, 'parent_attempt_id': attempt, 'managed_workspace': 'enterprise',
               'business_context': {'workspace_id': 'thread-one'}, 'native_context': {'gateway_binding': binding}}
    if terminal:
        storage.save(request, {'sources': [{'source_id': source_id,
            'metadata': {'tool_call_id': call, 'tool_name': tool}}]})
        storage.observation(task, source_id, body)
    else:
        storage.save(request, None)
        storage.observation(task, source_id, body, verified_gateway_call=call)
    reopened = GeneralPiStorage(tmp_path)
    assert reopened.selected_gateway_observation(**scope) == raw
    assert reopened.selected_gateway_observation(**scope, include_request_digest=True) == (raw, request_digest)
    for key, value in [('workspace', 'other'), ('thread_id', 'other'), ('attempt_id', 'other'),
                       ('call_id', 'other'), ('tool', 'other'), ('tool_hash', 'other'), ('binding', {})]:
        assert reopened.selected_gateway_observation(**{**scope, key: value}) is None
    if not terminal:
        reopened.save(request, {'status': 'failed', 'sources': []})
        assert reopened.selected_gateway_observation(**scope) == raw
    storage.observation(task, source_id, b'corrupt')
    assert reopened.selected_gateway_observation(**scope) is None


def test_bearer_token_requires_bearer_prefix_and_next_uid_is_atomic(tmp_path):
    import os
    import stat
    from tempfile import NamedTemporaryFile
    from capstone_agent.general_pi_server import _bearer_token
    from capstone_agent.general_pi_relay import ProviderRelay

    assert _bearer_token(None) == ''
    assert _bearer_token('raw-secret') == ''
    assert _bearer_token('Bearer raw-secret') == 'raw-secret'

    relay = ProviderRelay()
    relay.register('t-relay', 'secret-grant', time.monotonic() + 30)
    with pytest.raises(PermissionError):
        relay.acquire('t-relay', _bearer_token('secret-grant'), object(), channel='gateway')
    lease = relay.acquire('t-relay', _bearer_token('Bearer secret-grant'), object(), channel='gateway')
    relay.release(lease)

    counter = tmp_path / 'receipts' / 'next-uid'
    counter.parent.mkdir(parents=True, exist_ok=True)
    counter.write_text('10042')
    uid = int(counter.read_text())
    assert uid == 10042
    with NamedTemporaryFile('w', dir=counter.parent, encoding='utf-8', delete=False) as h:
        tmp = Path(h.name)
        h.write(str(uid + 1))
        h.flush()
        os.fsync(h.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, counter)
    assert counter.read_text() == '10043'
    assert stat.S_IMODE(counter.stat().st_mode) == 0o600
    assert [p.name for p in counter.parent.iterdir()] == ['next-uid']


def test_progressive_slice_metadata_and_thin_gateway_guide_preserve_published_rules(tmp_path, monkeypatch):
    import json
    import re
    import threading
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.pi_delegation import PiTaskRequest
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for, research_policy_capabilities
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from test_enterprise_normal_chat import native_executor
    from test_native_graph_progress import graph_fixture

    class Captured(Exception):
        pass

    captured = []
    def launch(**kwargs):
        captured.append(json.loads(json.dumps(kwargs['sdk_config'])))
        raise Captured()

    monkeypatch.setattr(module, 'native_pi_launch', launch)
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setenv('CAPSTONE_THIN_INITIAL_CONTEXT', '1')

    gateway_publication = {
        'available': True,
        'catalog': {
            'revision': 'catalog-revision',
            'progressive': {'version': '1', 'publication_revision': 'pub-1'},
            'entry_tools': [],
            'instructions': 'GATEWAY_INSTRUCTIONS_SENTINEL',
            'slice_views': 'SLICE_VIEW_RULE_SENTINEL',
            'verified_view_summary': {
                'version': 'verified-view-summary/1',
                'total_verified': 2,
                'coverage_by_entity': [
                    {'entity_type': 'substation', 'count': 2, 'capabilities': ['归属查询']},
                ],
            },
            'providers': [
                {'id': 'provider-a', 'self_description': {'runtime_rules': {'selection': 'PROVIDER_RULE_SENTINEL'}}},
            ],
            'tools': {
                'data_gateway_sample': {
                    'name': 'sample',
                    'description': 'Sample action',
                    'progressive': {'provider_id': 'provider-a', 'tool_contract_revision': 'rev-1'},
                },
            },
            'tool_hashes': {'data_gateway_sample': 'rev-1'},
        },
    }
    executor = native_executor()
    executor.capability = {
        **executor.capability,
        'research_bridge_schemas': ['capstone-research-bridge/1'],
        'research_graph_schemas': ['capstone-enterprise-graph/2'],
        'research_policy_profiles': research_policy_capabilities(),
        'data_gateway': gateway_publication,
        'tool_composition': COMPOSITION_POLICY,
        'native_builtin_tools': ['bash', 'write', 'read', 'edit'],
    }
    selected = executor_binding(executor, profile_version='1.20.0')
    native = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z'), selected)
    native['deep_research'] = False
    binding, task, _, _ = graph_fixture()
    binding['graph_work_edition'] = 'capstone-graph-work/1'

    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790')
    settings_path = Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json'
    published_settings = json.loads(settings_path.read_text())
    runner.resources = SimpleNamespace(
        profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': published_settings, 'mcp': None})
    runner.gateway = SimpleNamespace(
        publication=lambda: gateway_publication,
        bind=lambda *args, **kwargs: None,
        revoke=lambda *_: None,
    )
    ready = threading.Event()
    ready.set()
    runner.bind_research_reader(lambda _: SimpleNamespace(root=tmp_path / 'channel', ready=ready))
    runner.bind_graph_context_provider(lambda *_: SimpleNamespace(root=tmp_path / 'contexts'))

    request = PiTaskRequest(task, binding['attempt_id'], 'direct', 'Check entity', (), (), {'engine': 'pi'}, 1800,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Check entity'}, native_context=native, research_binding=binding)
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)

    sdk_config = captured[0]
    assert sdk_config['thinInitialContext'] is True
    progressive = next(item['content'] for item in sdk_config['contextFiles']
                       if item['path'] == 'registered-gateway-progressive-discovery')
    assert re.search(r'BEGIN REGISTERED GATEWAY GUIDANCE ([0-9a-f]{32})\n[^\n]*substation[^\n]*\nEND REGISTERED GATEWAY GUIDANCE \1', progressive, re.S)
    assert re.search(r'BEGIN REGISTERED GATEWAY GUIDANCE ([0-9a-f]{32})\nSLICE_VIEW_RULE_SENTINEL\nEND REGISTERED GATEWAY GUIDANCE \1', progressive, re.S)
    assert 'apply only after selecting this service as relevant' in progressive
    assert 'Admitted gateway toolsets for this task' in progressive
    assert 'platform: sample' in progressive
    guide = sdk_config['gatewayGuide']
    assert 'agent_tools_execute' in guide
    assert 'GATEWAY_INSTRUCTIONS_SENTINEL' in guide
    assert 'PROVIDER_RULE_SENTINEL' in guide


def test_restricted_task_grant_withholding_slice_ops_strips_slice_summary_and_guidance(tmp_path, monkeypatch):
    import json
    import threading
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.pi_delegation import PiTaskRequest
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for, research_policy_capabilities
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from test_enterprise_normal_chat import native_executor
    from test_native_graph_progress import graph_fixture

    captured = []
    class Captured(Exception):
        pass

    def launch(**kwargs):
        captured.append(json.loads(json.dumps(kwargs['sdk_config'])))
        raise Captured()

    monkeypatch.setattr(module, 'native_pi_launch', launch)
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setenv('CAPSTONE_THIN_INITIAL_CONTEXT', '1')

    gateway_publication = {
        'available': True,
        'catalog': {
            'revision': 'catalog-revision-restricted',
            'progressive': {'version': '1', 'publication_revision': 'pub-1'},
            'entry_tools': [],
            'instructions': 'GATEWAY_INSTRUCTIONS_SENTINEL',
            'slice_views': 'SLICE_VIEW_RULE_SENTINEL',
            'verified_view_summary': {
                'version': 'verified-view-summary/1',
                'total_verified': 2,
                'coverage_by_entity': [
                    {'entity_type': 'substation', 'count': 2, 'capabilities': ['行政省份与调度省网归属']},
                ],
            },
            'providers': [],
            'tools': {
                'data_gateway_find_weather_stations': {
                    'name': 'find_weather_stations',
                    'description': 'Find weather stations',
                    '_meta': {'data-gateway/toolset': 'weather'},
                    'progressive': {'provider_id': 'weather', 'tool_contract_revision': 'rev-1'},
                },
                'data_gateway_list_slice_views': {
                    'name': 'list_slice_views',
                    'description': 'List verified slice views',
                    '_meta': {'data-gateway/toolset': None},
                    'progressive': {'provider_id': 'platform', 'tool_contract_revision': 'rev-2'},
                },
            },
            'tool_hashes': {
                'data_gateway_find_weather_stations': 'rev-1',
                'data_gateway_list_slice_views': 'rev-2',
            },
        },
    }
    executor = native_executor()
    executor.capability = {
        **executor.capability,
        'research_bridge_schemas': ['capstone-research-bridge/1'],
        'research_graph_schemas': ['capstone-enterprise-graph/2'],
        'research_policy_profiles': research_policy_capabilities(),
        'data_gateway': gateway_publication,
        'tool_composition': COMPOSITION_POLICY,
        'native_builtin_tools': ['bash', 'write', 'read', 'edit'],
    }
    selected = executor_binding(executor, profile_version='1.20.0')
    native = native_context_for(SimpleNamespace(submission=None, selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z'), selected)
    native['deep_research'] = False
    # Restrict task policy so slice-view tools are NOT granted
    native['policy'] = {
        **native['policy'],
        'allowed_tools': [t for t in native['policy']['allowed_tools'] if t != 'data_gateway_list_slice_views'],
    }
    binding, task, _, _ = graph_fixture()
    binding['graph_work_edition'] = 'capstone-graph-work/1'

    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790')
    settings_path = Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json'
    published_settings = json.loads(settings_path.read_text())
    runner.resources = SimpleNamespace(
        profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': published_settings, 'mcp': None})
    runner.gateway = SimpleNamespace(
        publication=lambda: gateway_publication,
        bind=lambda *args, **kwargs: None,
        revoke=lambda *_: None,
    )
    ready = threading.Event()
    ready.set()
    runner.bind_research_reader(lambda _: SimpleNamespace(root=tmp_path / 'channel', ready=ready))
    runner.bind_graph_context_provider(lambda *_: SimpleNamespace(root=tmp_path / 'contexts'))

    request = PiTaskRequest(task, binding['attempt_id'], 'direct', 'Check weather', (), (), {'engine': 'pi'}, 1800,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Check weather'}, native_context=native, research_binding=binding)
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)

    sdk_config = captured[0]
    task_cat = sdk_config['dataGateway']['catalog']
    assert 'verified_view_summary' not in task_cat
    assert 'slice_views' not in task_cat
    assert list(task_cat['tools']) == ['data_gateway_find_weather_stations']
    progressive = next(item['content'] for item in sdk_config['contextFiles']
                       if item['path'] == 'registered-gateway-progressive-discovery')
    assert 'SLICE_VIEW_RULE_SENTINEL' not in progressive
    assert '行政省份与调度省网归属' not in progressive
    assert 'weather: find_weather_stations' in progressive


@pytest.mark.parametrize('relay_reason,raw_code,expected_code', [
    ('model_read_timeout', 'model_transport', 'model_read_timeout'),
    ('model_connection_failed', 'model_turn_incomplete', 'model_connection_failed'),
    ('model_stream_aborted', 'model_turn_incomplete', 'model_stream_aborted'),
    (None, 'model_transport', 'model_transport'),
])
def test_host_execute_enriches_message_end_error_from_relay_failure_reason(
    tmp_path, relay_reason, raw_code, expected_code,
):
    from types import SimpleNamespace
    from capstone_agent.general_pi_server import GeneralPiHost, _task_record
    from capstone_agent.pi_delegation import BusinessContext, PiTaskRequest

    def fake_run(req, cancelled, emit, **_kwargs):
        emit({
            'type': 'message_end',
            'message': {
                'role': 'assistant',
                'content': [],
                'stopReason': 'error',
                'errorCode': raw_code,
            },
        })
        return 'done', {}

    fake_run.relay = SimpleNamespace(failure_reason=lambda task_id: relay_reason)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=fake_run)
    req = PiTaskRequest(
        'pi-' + 'a' * 64, 'attempt_retry_enrich', 'direct', 'hello', (), (), {'engine': 'pi'}, 60,
    )
    (tmp_path / 'storage').mkdir(parents=True, exist_ok=True)
    record = _task_record(req)
    host._tasks[req.task_id] = record
    host._execute(req, record)
    events = host.read(req.task_id)["events"]
    response_events = [item for item in events if item.get('type') == 'runtime_action' and item.get('phase') == 'response_completed']
    assert response_events and response_events[-1]['error_code'] == expected_code


def test_host_execute_preserves_completed_answer_and_reserves_slot_when_cleanup_unconfirmed(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, _task_record, _execution_reserved
    from capstone_agent.pi_delegation import PiTaskRequest

    class UnconfirmedRunner:
        def __call__(self, req, cancelled, emit, **_kwargs):
            return 'Completed report.', {}

        def take_unconfirmed_cleanup(self, task_id):
            return task_id == 'pi-' + 'b' * 64

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=UnconfirmedRunner())
    req = PiTaskRequest('pi-' + 'b' * 64, 'attempt_keep_answer', 'delegated', 'hello', (), (), {'engine': 'pi'}, 60)
    record = _task_record(req)
    host._tasks[req.task_id] = record
    host._execute(req, record)
    assert record['status'] == 'completed'
    assert record['result']['answer'] == 'Completed report.'
    assert record['cleanup_unconfirmed'] is True
    assert _execution_reserved(record) is True


def test_relay_data_gateway_returns_structured_503_on_retryable_or_unwrapped_transport_error(tmp_path):
    from types import SimpleNamespace
    from capstone_agent.data_gateway_mcp import GatewayError
    from capstone_agent.general_pi_server import GeneralPiHost, make_server

    class FakeRelay:
        def __init__(self):
            self.released = 0
            self.release_changed = threading.Condition()

        def acquire(self, task_id, grant, connection, channel='provider'):
            return SimpleNamespace(
                task_id=task_id, grant=grant, deadline=time.monotonic() + 30,
                cancelled=threading.Event(), loop=None, task=None,
            )

        def release(self, lease):
            with self.release_changed:
                self.released += 1
                self.release_changed.notify_all()

    class BrokenGateway:
        def __init__(self):
            self.mode = 'retryable'
            self.catalog = {'tools': {}}

        def publication(self):
            return {'available': False, 'reason': 'test'}

        async def call(self, task_id, document):
            if self.mode == 'retryable':
                raise GatewayError('gateway_transport_failed', retryable=True)
            raise ExceptionGroup('uncaught transport error', [httpx.ReadError('')])

    class Runner:
        def __init__(self):
            self.relay = FakeRelay()
            self.gateway = BrokenGateway()

        def __call__(self, *args):
            return 'ok', {}

    runner = Runner()
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=runner)
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_port}/data-gateway/task-1'
    try:
        res1 = httpx.post(url, json={'call_id': 'c1', 'name': 'data_gateway_search', 'arguments': {}},
                          headers={'Authorization': 'Bearer grant'})
        assert res1.status_code == 503
        assert res1.json() == {'error': 'gateway_transport_failed', 'executed': False, 'retryable': True}

        runner.gateway.mode = 'unwrapped'
        res2 = httpx.post(url, json={'call_id': 'c2', 'name': 'data_gateway_search', 'arguments': {}},
                          headers={'Authorization': 'Bearer grant'})
        assert res2.status_code == 503
        assert res2.json() == {'error': 'gateway_transport_failed'}
        # The HTTP response can arrive before the handler's finally block.
        with runner.relay.release_changed:
            assert runner.relay.release_changed.wait_for(lambda: runner.relay.released == 2, timeout=2)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_thin_followup_inherits_recent_gateway_tools_and_resolves_progressive_schemas(tmp_path, monkeypatch):
    import json
    import threading
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.pi_delegation import PiTaskRequest
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for, research_policy_capabilities
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from test_enterprise_normal_chat import native_executor
    from test_native_graph_progress import graph_fixture

    captured = []

    class Captured(Exception):
        pass

    def launch(**kwargs):
        captured.append(json.loads(json.dumps(kwargs['sdk_config'])))
        raise Captured()

    monkeypatch.setattr(module, 'native_pi_launch', launch)
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setenv('CAPSTONE_THIN_INITIAL_CONTEXT', '1')

    schema_station = {'type': 'object', 'properties': {'station': {'type': 'string'}}}
    progressive_tools = {
        f'data_gateway_tool_{idx}': {
            'name': f'tool_{idx}',
            'description': f'Progressive tool {idx}',
            '_meta': {'data-gateway/toolset': 'grid'},
            'progressive': {'provider_id': 'grid', 'tool_contract_revision': f'rev-{idx}'},
        }
        for idx in range(15)
    }
    gateway_publication = {
        'available': True,
        'catalog': {
            'revision': 'catalog-rev-inherit',
            'progressive': {'version': '1', 'publication_revision': 'pub-inherit'},
            'entry_tools': ['data_gateway_tool_0'],
            'instructions': '',
            'providers': [],
            'tools': progressive_tools,
            'tool_hashes': {name: f'rev-{idx}' for idx, name in enumerate(progressive_tools)},
        },
    }

    executor = native_executor()
    executor.capability = {
        **executor.capability,
        'research_bridge_schemas': ['capstone-research-bridge/1'],
        'research_graph_schemas': ['capstone-enterprise-graph/2'],
        'research_policy_profiles': research_policy_capabilities(),
        'data_gateway': gateway_publication,
        'tool_composition': COMPOSITION_POLICY,
        'native_builtin_tools': ['bash', 'write', 'read', 'edit'],
    }
    selected = executor_binding(executor, profile_version='1.20.0')
    record_events = [
        {'payload': {'native_type': 'tool_execution_end', 'tool_name': f'data_gateway_tool_{idx}', 'is_error': False}}
        for idx in range(1, 14)  # 13 successful tools -> capped at 12
    ] + [
        {'payload': {'native_type': 'tool_execution_end', 'tool_name': 'data_gateway_unadmitted', 'is_error': False}},
        {'payload': {'native_type': 'tool_execution_end', 'tool_name': 'data_gateway_tool_14', 'is_error': True}},
    ]
    native = native_context_for(SimpleNamespace(
        submission=None,
        selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z',
    ), selected)
    native['deep_research'] = False
    native['selected_task_source'] = {'thread_id': 'thread-1', 'attempt_id': 'attempt-0'}
    native['selected_task_records'] = [{
        'schema': 'capstone-selected-task-records/1',
        'historical_only': True,
        'has_more': False,
        'events': record_events,
        'next_after': 1,
        'thread_id': 'thread-1',
        'attempt_id': 'attempt-0',
    }]
    native['policy'] = {
        **native['policy'],
        'allowed_tools': list(dict.fromkeys([*native['policy']['allowed_tools'], *progressive_tools.keys()])),
    }

    binding, task, _, _ = graph_fixture()
    binding['graph_work_edition'] = 'capstone-graph-work/1'

    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790')
    settings_path = Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json'
    published_settings = json.loads(settings_path.read_text())
    runner.resources = SimpleNamespace(
        profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': published_settings, 'mcp': None})
    cached_calls = []

    def cached_exact_contracts(task_id, names):
        cached_calls.append(list(names))
        return {
            name: {**progressive_tools[name], 'inputSchema': schema_station}
            for name in names if name in progressive_tools
        }

    runner.gateway = SimpleNamespace(
        publication=lambda: gateway_publication,
        bind=lambda *args, **kwargs: None,
        revoke=lambda *_: None,
        cached_exact_contracts=cached_exact_contracts,
    )
    ready = threading.Event()
    ready.set()
    runner.bind_research_reader(lambda _: SimpleNamespace(root=tmp_path / 'channel', ready=ready))
    runner.bind_graph_context_provider(lambda *_: SimpleNamespace(root=tmp_path / 'contexts'))

    request = PiTaskRequest(task, binding['attempt_id'], 'direct', 'Follow up', (), (), {'engine': 'pi'}, 1800,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': 'Follow up'}, native_context=native, research_binding=binding)
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)

    sdk_config = captured[0]
    inherited = sdk_config.get('initialActiveGatewayTools')
    assert inherited is not None
    assert len(inherited) == 12
    assert 'data_gateway_unadmitted' not in inherited
    assert 'data_gateway_tool_14' not in inherited
    assert 'data_gateway_tool_7' in inherited
    assert len(cached_calls) >= 1
    assert 'data_gateway_tool_0' in cached_calls[0]
    assert 'inputSchema' in sdk_config['dataGateway']['catalog']['tools']['data_gateway_tool_7']


# ---- Collaborative alignment mode (explicit opt-in) ----

def _alignment_request(native=None, workspace='ws'):
    from types import SimpleNamespace
    return SimpleNamespace(native_context=native, managed_workspace=workspace, parent_attempt_id='att_1')


def _alignment_sdk_config(text='查询千松坝站的有功功率'):
    return {'input': {'kind': 'text', 'text': text}, 'contextFiles': [{'path': 'existing', 'content': 'kept'}],
            'applicationPolicy': {'allowed_tools': ['bash', 'agent_tool_search']}}


ALIGNMENT_BINDING = {'connection_id': 'conn-1', 'instance_id': 'inst-1'}
ALIGNMENT_RESPONSE = {'checkpoint_id': 'acp_' + 'a' * 20, 'note': '只看昨天', 'decisions': [
    {'decision_id': 'scope', 'title': '归属口径', 'option_ids': ['dispatch'], 'option_labels': ['调度省网归属']}]}


def _seed_alignment_stores(root):
    from capstone_agent.alignment_memory import SqliteAlignmentCardStore
    from capstone_agent.gateway_discovery_map import GatewayMapStore
    (root / 'receipts').mkdir(parents=True, exist_ok=True)
    GatewayMapStore(root / 'receipts' / 'gateway-map.sqlite3').observe(
        'ws', ALIGNMENT_BINDING,
        {'status': 'ok', 'data': {'name_match': 'exact', 'objects': [{'object_ref': {'source_instance': 'inst', 'object_type': 'substation', 'object_id': 'S001'}, 'name': '千松坝站', 'object_type_label': '变电站'}]}},
        {'tool': 'find', 'tool_call_id': 'c1', 'observed_at': '2026-12-08T00:00:00+00:00', 'output_sha256': 'x'})
    SqliteAlignmentCardStore(root / 'receipts' / 'alignment-cards.sqlite3').save('ws', ALIGNMENT_BINDING, {
        'schema': 'capstone-alignment-card/1', 'intent_summary': '千松坝站有功功率口径',
        'decisions': [{'title': '归属口径', 'choice_labels': ['调度省网归属']}], 'anchors': [],
        'source': {'thread_id': 'thr_1', 'attempt_id': 'att_0', 'checkpoint_id': 'acp_' + 'b' * 20}})


def test_standard_task_never_reaches_alignment_code(tmp_path, monkeypatch):
    import copy
    from capstone_agent.general_pi_server import _configure_alignment
    monkeypatch.setenv('CAPSTONE_PRESENTATION_API_ORIGIN', 'http://api.invalid')
    monkeypatch.setenv('CAPSTONE_OPERATOR_TOKEN', 'secret')
    for native in (None, {}, {'deep_research': False}):
        sdk_config = _alignment_sdk_config()
        before = copy.deepcopy(sdk_config)
        _configure_alignment(_alignment_request(native), sdk_config)
        assert sdk_config == before and 'alignment' not in sdk_config


def test_aligned_task_uses_local_workspace_memory_and_confirmed_response(tmp_path, monkeypatch):
    from capstone_agent.general_pi_server import _configure_alignment, _configure_gateway_knowledge
    monkeypatch.delenv('CAPSTONE_PRESENTATION_API_ORIGIN', raising=False)
    monkeypatch.delenv('CAPSTONE_OPERATOR_TOKEN', raising=False)
    _seed_alignment_stores(tmp_path)
    sdk_config = _alignment_sdk_config()
    native = {'work_mode': 'aligned', 'alignment_response': ALIGNMENT_RESPONSE}
    request = _alignment_request(native)
    _configure_gateway_knowledge(tmp_path, request, sdk_config, ALIGNMENT_BINDING)
    _configure_alignment(request, sdk_config)
    assert sdk_config['applicationPolicy']['allowed_tools'] == [
        'bash', 'agent_tool_search', 'agent_workspace_memory', 'agent_align_checkpoint']
    alignment = sdk_config['alignment']
    assert alignment['mode'] == 'aligned' and alignment['attemptId'] == 'att_1'
    assert alignment['response'] == ALIGNMENT_RESPONSE
    assert '千松坝站' in alignment['prior'] and any(node['label'] == '千松坝站' for node in alignment['snapshot']['nodes'])
    files = {item['path']: item['content'] for item in sdk_config['contextFiles']}
    assert files['existing'] == 'kept'
    policy = files['workspace-alignment-policy']
    assert 'gateway-instance-knowledge' not in files
    assert '工作空间已知线索（参考，非本轮证据）' in policy and '口径卡：千松坝站有功功率口径' in policy
    assert '用户已确认：归属口径=调度省网归属；补充：只看昨天' in policy
    assert 'Do not repeat completed discovery' in policy
    assert 'must first' not in policy.lower()
    from capstone_agent.alignment_memory import SqliteAlignmentCardStore
    assert SqliteAlignmentCardStore(tmp_path / 'receipts' / 'alignment-cards.sqlite3').list(
        'ws', ALIGNMENT_BINDING)[0]['hit_count'] == 1


def test_written_clarification_does_not_adopt_a_recommendation(tmp_path, monkeypatch):
    from capstone_agent.general_pi_server import _configure_alignment
    monkeypatch.delenv('CAPSTONE_PRESENTATION_API_ORIGIN', raising=False)
    monkeypatch.delenv('CAPSTONE_OPERATOR_TOKEN', raising=False)
    sdk_config = _alignment_sdk_config()
    response = {**ALIGNMENT_RESPONSE, 'decisions': []}
    native = {'work_mode': 'aligned', 'alignment_response': response}
    _configure_alignment(_alignment_request(native), sdk_config)
    policy = sdk_config['contextFiles'][-1]['content']
    assert '用户已确认' not in policy and '未选择任何选项' in policy and '只看昨天' in policy


def test_aligned_task_prior_comes_from_the_internal_api_when_configured(tmp_path, monkeypatch):
    from capstone_agent import general_pi_server as module
    import json
    calls = []

    class Client:
        def __init__(self, **kwargs):
            calls.append(('client', kwargs))
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json=None, headers=None):
            calls.append(('post', url, json, headers))
            return httpx.Response(200, json={'prior_text': '对象：API 线索', 'snapshot': {'nodes': [], 'edges': [], 'cards': []}},
                                  request=httpx.Request('POST', url))

    monkeypatch.setattr(module.httpx, 'Client', Client)
    monkeypatch.setenv('CAPSTONE_PRESENTATION_API_ORIGIN', 'http://api.invalid/')
    monkeypatch.setenv('CAPSTONE_OPERATOR_TOKEN', 'secret-token')
    sdk_config = _alignment_sdk_config()
    request = _alignment_request({'work_mode': 'aligned'})
    module._configure_gateway_knowledge(tmp_path, request, sdk_config, ALIGNMENT_BINDING)
    module._configure_alignment(request, sdk_config)
    assert sdk_config['alignment']['prior'] == '对象：API 线索'
    assert calls[0][1] == {'timeout': 3.0, 'follow_redirects': False, 'trust_env': False}
    _, url, body, headers = calls[1]
    assert url == 'http://api.invalid/api/v1/internal/alignment-prior'
    assert body == {'schema': 'capstone-alignment-prior-request/1', 'workspace': 'ws',
                    'binding': ALIGNMENT_BINDING, 'query': '查询千松坝站的有功功率'}
    assert headers == {'Authorization': 'Bearer secret-token'}
    assert 'secret-token' not in json.dumps(sdk_config)

    # Exercise the actual executor payload against the API contract, including the profile scope.
    from capstone_agent.alignment_memory import checked_prior_request
    module._configure_gateway_knowledge(
        tmp_path, _alignment_request({'work_mode': 'aligned'}), _alignment_sdk_config(),
        {**ALIGNMENT_BINDING, 'catalog_revision': 'r1'}, instance_profile={'source_instance': 'live'})
    scoped = checked_prior_request(calls[-1][2])
    assert (scoped['source_instance'], scoped['catalog_revision']) == ('live', 'r1')


@pytest.mark.parametrize('failure', ['connect', 'status', 'shape', 'no_binding'])
def test_aligned_task_still_launches_when_prior_knowledge_is_unavailable(tmp_path, monkeypatch, caplog, failure):
    from capstone_agent import general_pi_server as module

    class Client:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json=None, headers=None):
            if failure == 'connect':
                raise httpx.ConnectError('secret-detail')
            request = httpx.Request('POST', url)
            if failure == 'status':
                return httpx.Response(503, request=request)
            return httpx.Response(200, json={'prior_text': 'x', 'snapshot': {'nodes': []}}, request=request)

    monkeypatch.setattr(module.httpx, 'Client', Client)
    monkeypatch.setenv('CAPSTONE_PRESENTATION_API_ORIGIN', 'http://api.invalid')
    monkeypatch.setenv('CAPSTONE_OPERATOR_TOKEN', 'secret-token')
    sdk_config = _alignment_sdk_config()
    binding = None if failure == 'no_binding' else ALIGNMENT_BINDING
    with caplog.at_level('WARNING'):
        request = _alignment_request({'work_mode': 'aligned'})
        module._configure_gateway_knowledge(tmp_path, request, sdk_config, binding)
        module._configure_alignment(request, sdk_config)
    assert sdk_config['alignment']['prior'] == ''
    assert sdk_config['alignment']['snapshot'] == {
        'nodes': [], 'edges': [], 'cards': [], 'recipes': [], 'quirks': [],
    }
    assert 'agent_align_checkpoint' in sdk_config['applicationPolicy']['allowed_tools']
    assert 'secret-detail' not in caplog.text and 'secret-token' not in caplog.text


@pytest.mark.parametrize('outcome', ['match', 'empty', 'timeout'])
def test_work_uses_one_source_scoped_lookup_and_keeps_confirmation(tmp_path, monkeypatch, outcome):
    from capstone_agent import general_pi_server as module
    scopes = []

    def lookup(*args, **kwargs):
        scopes.append(kwargs)
        if outcome == 'timeout':
            raise TimeoutError()
        return ('advisory-marker' if outcome == 'match' else ''), module._EMPTY_ALIGNMENT_SNAPSHOT, None

    monkeypatch.setattr(module, '_alignment_prior', lookup)
    request = _alignment_request({'work_mode': 'aligned', 'alignment_response': ALIGNMENT_RESPONSE})
    config = _alignment_sdk_config()
    config['researchRuntime'] = {'deepResearch': False}
    module._configure_gateway_knowledge(tmp_path, request, config, {**ALIGNMENT_BINDING, 'catalog_revision': 'r1'},
                                        instance_profile={'source_instance': 's1'})
    module._configure_alignment(request, config, autonomous=True)
    assert scopes == [{'catalog_revision': 'r1', 'source_instance': 's1'}]
    assert config['alignment']['response'] == ALIGNMENT_RESPONSE
    assert config['alignment']['prior'] == ('advisory-marker' if outcome == 'match' else '')
    assert all('advisory-marker' not in item['content'] for item in config['contextFiles'])
    assert any('用户已确认' in item['content'] for item in config['contextFiles'])


def test_alignment_is_skipped_without_an_application_policy(tmp_path):
    from capstone_agent.general_pi_server import _configure_alignment
    sdk_config = {'input': {'kind': 'text', 'text': 'q'}}
    _configure_alignment(_alignment_request({'work_mode': 'aligned'}), sdk_config)
    assert sdk_config == {'input': {'kind': 'text', 'text': 'q'}}


@pytest.mark.parametrize('aligned', [False, True])
def test_launch_adds_alignment_only_when_the_mode_was_chosen(tmp_path, monkeypatch, aligned):
    import json
    import threading
    from types import SimpleNamespace
    from capstone_agent import general_pi_server as module
    from capstone_agent.pi_delegation import PiTaskRequest
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for, research_policy_capabilities
    from capstone_agent.native_conversation import executor_binding
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    from test_enterprise_normal_chat import native_executor
    from test_native_graph_progress import graph_fixture

    captured = []

    class Captured(Exception):
        pass

    def launch(**kwargs):
        captured.append(json.loads(json.dumps(kwargs['sdk_config'])))
        raise Captured()

    monkeypatch.setattr(module, 'native_pi_launch', launch)
    monkeypatch.setattr(module.os, 'geteuid', lambda: 0)
    monkeypatch.setenv('CAPSTONE_THIN_INITIAL_CONTEXT', '1')
    monkeypatch.delenv('CAPSTONE_PRESENTATION_API_ORIGIN', raising=False)
    monkeypatch.delenv('CAPSTONE_OPERATOR_TOKEN', raising=False)
    gateway_publication = {'available': True, 'catalog': {
        'revision': 'catalog-revision-alignment', 'progressive': {'version': '1', 'publication_revision': 'pub-1'},
        'entry_tools': [], 'instructions': '', 'providers': [],
        'tools': {'data_gateway_find_weather_stations': {
            'name': 'find_weather_stations', 'description': 'Find weather stations',
            '_meta': {'data-gateway/toolset': 'weather'},
            'progressive': {'provider_id': 'weather', 'tool_contract_revision': 'rev-1'}}},
        'tool_hashes': {'data_gateway_find_weather_stations': 'rev-1'}}}
    executor = native_executor()
    executor.capability = {**executor.capability,
        'research_bridge_schemas': ['capstone-research-bridge/1'],
        'research_graph_schemas': ['capstone-enterprise-graph/2'],
        'research_policy_profiles': research_policy_capabilities(),
        'data_gateway': gateway_publication, 'tool_composition': COMPOSITION_POLICY,
        'native_builtin_tools': ['bash', 'write', 'read', 'edit']}
    selected = executor_binding(executor, profile_version='1.20.0')
    submission = {'work_mode': 'aligned', 'alignment_response': ALIGNMENT_RESPONSE} if aligned else None
    native = native_context_for(SimpleNamespace(submission=submission, selected_task_reader=None,
        started_at='2026-10-21T06:00:00Z'), selected)
    native['deep_research'] = False
    assert ('work_mode' in native) is aligned
    binding, task, _, _ = graph_fixture()
    binding['graph_work_edition'] = 'capstone-graph-work/1'
    root = tmp_path / 'private'
    (root / 'receipts').mkdir(parents=True)
    runner = module.NativeTaskRunner(root=root, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790')
    published_settings = json.loads((Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json').read_text())
    runner.resources = SimpleNamespace(profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': published_settings, 'mcp': None})
    runner.gateway = SimpleNamespace(publication=lambda: gateway_publication,
        bind=lambda *args, **kwargs: None, revoke=lambda *_: None)
    ready = threading.Event()
    ready.set()
    runner.bind_research_reader(lambda _: SimpleNamespace(root=tmp_path / 'channel', ready=ready))
    runner.bind_graph_context_provider(lambda *_: SimpleNamespace(root=tmp_path / 'contexts'))
    request = PiTaskRequest(task, binding['attempt_id'], 'direct', '查询天气', (), (), {'engine': 'pi'}, 1800,
        business_context=BusinessContext.empty('workspace', 0),
        resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
        input={'kind': 'text', 'text': '查询天气'}, native_context=native, research_binding=binding)
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)
    sdk_config = captured[0]
    tools = sdk_config['applicationPolicy']['allowed_tools']
    paths = [item['path'] for item in sdk_config['contextFiles']]
    names = {'agent_workspace_memory', 'agent_align_checkpoint'}
    if aligned:
        assert names <= set(tools) and 'workspace-alignment-policy' in paths
        assert sdk_config['alignment']['response'] == ALIGNMENT_RESPONSE
        assert sdk_config['alignment']['attemptId'] == binding['attempt_id']
    else:
        assert not names & set(tools) and 'workspace-alignment-policy' not in paths
        assert 'alignment' not in sdk_config


def test_host_propagates_requires_table_delivery_for_compact_ranking_csv_scenario_a(tmp_path):
    import json
    from capstone_agent.general_pi_server import GeneralPiHost

    def run(request, *_):
        workspace = tmp_path / 'tasks' / request.task_id
        workspace.mkdir(parents=True)
        # Scenario A: 52 MB long CSV declared first vs compact 3 KB ranking CSV declared second.
        long_csv = workspace / 'power_long.csv'
        with long_csv.open('wb') as handle:
            handle.write(b'station,ts,power\n')
            handle.truncate(52 * 1024 * 1024)
        ranking_csv = workspace / 'station_max_peak_valley_ranking.csv'
        ranking_csv.write_bytes(b'station,peak_valley\n' + (b'S1,12.34\n' * 340))
        (workspace / '.capstone-products.json').write_text(json.dumps({
            'schema': 'capstone-workspace-products/1',
            'products': [
                {'path': 'power_long.csv', 'role': 'primary'},
                {'path': 'station_max_peak_valley_ranking.csv', 'role': 'primary'},
            ],
        }))
        return 'Done', {}

    host = GeneralPiHost(
        root=tmp_path,
        identity={'engine': 'pi'},
        run_task=run,
        max_storage_bytes=128 * 1024**2,
    )
    # Default False stays omitted for full v1/v2 backward compatibility.
    default_req = PiTaskRequest('t-default', 'a1', 'direct', 'Explain', (), (), host.identity, 2)
    assert 'requires_table_delivery' not in default_req.to_document()
    assert PiTaskRequest.from_document(default_req.to_document()).requires_table_delivery is False

    # Non-boolean values are rejected by schema validation.
    with pytest.raises(ValueError):
        PiTaskRequest('t-bad', 'a1', 'direct', 'Explain', (), (), host.identity, 2, requires_table_delivery='yes')

    # Propagating requires_table_delivery=True survives serialization and selects compact 3 KB CSV.
    req = PiTaskRequest(
        't-table-a', 'a1', 'direct', 'Generate ranking CSV', (), (), host.identity, 5,
        requires_table_delivery=True,
    )
    doc = req.to_document()
    assert doc['requires_table_delivery'] is True
    roundtripped = PiTaskRequest.from_document(doc)
    assert roundtripped.requires_table_delivery is True

    host.submit(roundtripped)
    deadline = time.monotonic() + 10
    while host.read('t-table-a')['status'] == 'running' and time.monotonic() < deadline:
        time.sleep(0.01)
    result = host.read('t-table-a')['result']
    assert result['status'] == 'completed'
    by_path = {item['metadata']['path']: item['metadata'] for item in result['artifacts']}
    assert by_path['station_max_peak_valley_ranking.csv']['presentation_role'] == 'primary'
    assert by_path['power_long.csv']['presentation_role'] == 'support'
    primaries = [
        item['metadata']['path']
        for item in result['artifacts']
        if item['metadata'].get('presentation_role') == 'primary'
    ]
    assert primaries == ['station_max_peak_valley_ranking.csv']


@pytest.mark.parametrize('tool,args,expected', [
    ('gw', {}, True),
    ('agent_tool_load', {'names': ['gw']}, True),
    ('agent_tool_load', {'names': [None, {}]}, False),
    ('agent_tools_execute', {'calls': [{'tool': 'gw'}]}, True),
    ('agent_tools_execute', {'tools': ['gw']}, True),
    ('agent_tools_execute', {'paged_table': {'tool': 'gw'}}, True),
    ('agent_tools_execute', {'partitioned_pages': {'tool': 'gw'}}, True),
    ('agent_tools_execute', {'paired_rollup': {'partitions': [{'primary': {'tool': 'gw'}}]}}, True),
    ('agent_tools_execute', {'conditional_coverage': {'partitions': [{'followups': [{'tool': 'gw'}]}]}}, True),
    ('agent_tools_execute', {'calls': [{'tool': 'other', 'arguments': {'tool': 'gw'}}]}, False),
    ('agent_tools_execute', {'program': 'gw', 'tools': ['other']}, False),
    ('other', {'names': ['gw']}, False),
])
def test_only_gateway_selection_announces_instance_knowledge(tool, args, expected):
    from capstone_agent.general_pi_server import _gateway_selected
    event = {'type': 'tool_execution_start', 'toolName': tool, 'args': args}
    assert _gateway_selected(event, {'gw'}) is expected
    assert not _gateway_selected({**event, 'type': 'tool_execution_end'}, {'gw'})


@pytest.mark.parametrize("cancel_first", [False, True])
def test_event_acknowledgement_and_cancel_release_a_blocked_writer(tmp_path, monkeypatch, cancel_first):
    from capstone_agent import general_pi_server as server

    blocked = threading.Event()

    class OneFrame(server.TaskEventBuffer):
        def publish(self, payload, max_count, max_bytes):
            accepted = super().publish(payload, 1, max_bytes)
            if not accepted:
                blocked.set()
            return accepted

    def run(request, cancelled, emit):
        emit({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": "a" * 4097}})
        return "done", {}

    monkeypatch.setattr(server, "TaskEventBuffer", OneFrame)
    host = server.GeneralPiHost(root=tmp_path, identity={"engine": "pi"}, run_task=run)
    req = PiTaskRequest("ack-task", "attempt", "direct", "hello", (), (), host.identity, 6)
    host.submit(req)
    assert blocked.wait(3)
    first = host.read(req.task_id, 0)
    assert first["event_cursor"] == 1 and first["events"][0]["text"] == "a" * 4096
    if cancel_first:
        host.cancel(req.task_id)
        assert host.read(req.task_id, 0)["events"] == first["events"]
    second = host.read(req.task_id, 1)
    deadline = time.monotonic() + 3
    while second["status"] == "running" and time.monotonic() < deadline:
        time.sleep(.005)
        second = host.read(req.task_id, 1)
    assert second["status"] == ("cancelled" if cancel_first else "completed")
    assert second["event_cursor"] == (1 if cancel_first else 2)
    assert second["events"] == ([] if cancel_first else [
        {"type": "assistant_delta", "text": "a", "event_id": "event-2"}])
    with pytest.raises(ValueError):
        host.read(req.task_id, 0)
    assert not host.read(req.task_id, second["event_cursor"])["events"]
