import pytest
from capstone_agent.workbench_llm_profiles import ProfileRegistry


def test_local_qwen_preset_is_opt_in_and_keeps_its_endpoint_private():
    profile_id = 'local-qwen4-35b-a3b'
    registry_unconfigured = ProfileRegistry(environment={})
    for legacy_id in ('local-qwen-35b', 'local-qwen-27b', 'local-qwen-38-pi'):
        assert legacy_id not in registry_unconfigured.profiles
    with pytest.raises(ValueError, match='unavailable'):
        registry_unconfigured.freeze(profile_id)
    endpoint = 'http://host.docker.internal:19090/v1'
    registry = ProfileRegistry(environment={'CAPSTONE_LOCAL_QWEN_BASE_URL': endpoint})
    profile = registry.resolve(registry.freeze(profile_id))
    assert profile['base_url'] == endpoint
    assert profile['model'] == 'qwen4-35b-a3b'
    assert profile['icon'] == 'qwen'
    assert profile['context_policy']['context_window_tokens'] == 262144
    assert profile['context_policy']['max_output_tokens'] == 32768
    assert registry.catalog()['default_profile_id'] == 'commercial-deepseek-flash'
    assert endpoint not in str(registry.catalog())


def test_local_llama_profile_preserves_existing_local_selection():
    profile_id = 'local-qwen4-35b-a3b'
    env_name = 'CAPSTONE_LOCAL_QWEN_BASE_URL'
    registry = ProfileRegistry(environment={env_name: 'http://127.0.0.1:19090/v1'})
    policy = registry.profiles[profile_id].pop('request_policy')
    previous = registry.freeze(profile_id)
    registry.profiles[profile_id]['request_policy'] = policy
    assert registry.resolve(previous)['request_policy'] == 'llama-server'
    registry.environment[env_name] = 'http://192.168.1.5:19090/v1'
    with pytest.raises(ValueError, match='unavailable'):
        registry.freeze(profile_id)


@pytest.mark.parametrize('host', ['127.0.0.1', 'host.docker.internal'])
def test_local_llama_profile_accepts_loopback_and_host_gateway(host):
    endpoint = f'http://{host}:19090/v1'
    registry = ProfileRegistry(environment={'CAPSTONE_LOCAL_QWEN_BASE_URL': endpoint})
    resolved = registry.resolve(registry.freeze('local-qwen4-35b-a3b'))
    assert resolved['base_url'] == endpoint


def test_model_context_is_selected_per_profile_and_frozen_by_revision():
    registry = ProfileRegistry(environment={'DEEPSEEK_API_KEY': 'private'})
    selected = registry.freeze('commercial-deepseek-flash')
    policy = registry.resolve(selected)['context_policy']
    assert policy['context_window_tokens'] == 1048576
    assert policy['context_window_tokens'] - policy['compaction_reserve_tokens'] == 983040
    qwen = registry.resolve(registry.freeze('intranet-qwen4-35b-a3b-8016'))['context_policy']
    assert qwen['context_window_tokens'] == 262144
    assert qwen['context_window_tokens'] - qwen['compaction_reserve_tokens'] == 229376
    public = registry.catalog()['profiles'][0]
    assert public['context_policy'] == policy and 'private' not in str(public)
    registry.profiles[selected['profile_id']]['context_policy'] = {**policy, 'context_window_tokens': 524288}
    with pytest.raises(ValueError, match='Frozen workbench LLM profile changed'):
        registry.resolve(selected)


@pytest.mark.parametrize('field,value', [('context_window_tokens', True), ('max_output_tokens', -1),
    ('compaction_reserve_tokens', 1048576), ('compaction_reserve_tokens', 1),
    ('compaction_keep_recent_tokens', 1048576), ('unexpected', 5)])
def test_invalid_context_policy_is_rejected_before_publication(field, value):
    registry = ProfileRegistry(environment={'DEEPSEEK_API_KEY': 'private'})
    registry.profiles['commercial-deepseek-flash']['context_policy'][field] = value
    with pytest.raises(ValueError, match='context policy'):
        registry.freeze('commercial-deepseek-flash')


def test_defaults_and_public_catalog_hide_credentials():
    registry = ProfileRegistry(environment={'DEEPSEEK_API_KEY': 'private'})
    public = registry.catalog()
    assert public['default_profile_id'] == 'commercial-deepseek-flash'
    assert 'private' not in str(public)
    assert 'base_url' not in str(public)
    intranet = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    assert intranet.catalog()['default_profile_id'] == 'intranet-qwen4-35b-a3b-8016'
    selected = intranet.resolve(intranet.freeze())
    assert selected['model'] == 'Qwen4-35B-A3B'
    assert selected['base_url'] == 'http://192.168.72.69:8016/v1'
    assert selected['context_policy']['context_window_tokens'] == 262144
    explicit = intranet.freeze('intranet-deepseek-v41-8015')
    assert intranet.resolve(explicit)['model'] == 'deepseek-v41'


def test_frozen_selection_rejects_changed_identity_and_unknown_profiles():
    registry = ProfileRegistry(environment={})
    selected = registry.freeze('intranet-glm53-8014')
    assert registry.resolve(selected)['model'] == 'glm53'
    assert registry.resolve(selected)['network'] == 'direct'
    for retired in ('intranet-qwen-8011', 'intranet-dsv4-18804', 'intranet-qwen-flash-next-8013'):
        assert retired not in registry.profiles
    with pytest.raises(ValueError):
        registry.resolve({**selected, 'model': 'other'})
    with pytest.raises(ValueError):
        registry.freeze('https://caller.example')
    with pytest.raises(ValueError):
        registry.freeze('configured-openai-compatible')


def test_public_submission_freezes_only_registered_identity():
    from capstone_agent.thread_input import validate_submission
    payload = {'text': 'hello', 'input': {'kind': 'text', 'text': 'hello'}, 'llm_profile_id': 'intranet-deepseek-v41-8015'}
    result = validate_submission(payload, mode='capstone', objects=[])
    assert result['llm_selection']['model'] == 'deepseek-v41'
    assert set(result['llm_selection']) == {'profile_id', 'provider', 'model', 'profile_revision'}
    payload['llm_profile_id'] = 'intranet-qwen4-35b-a3b-8016'
    assert result['llm_selection']['model'] == 'deepseek-v41'


def test_default_submission_freezes_before_deployment_preset_changes(monkeypatch):
    from capstone_agent.thread_input import validate_submission
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only')
    monkeypatch.setenv('CAPSTONE_WORKBENCH_PRESET', 'local')
    submitted = validate_submission({'text': 'hello'}, mode='capstone', objects=[])
    monkeypatch.setenv('CAPSTONE_WORKBENCH_PRESET', 'intranet')
    assert ProfileRegistry().default == 'intranet-qwen4-35b-a3b-8016'
    assert submitted['llm_selection']['profile_id'] == 'commercial-deepseek-flash'
    assert ProfileRegistry().resolve(submitted['llm_selection'])['model'] == 'deepseek-flash'


@pytest.mark.parametrize("llama_server", [False, True])
def test_task_relay_routes_frozen_profile_instead_of_runner_default(tmp_path, llama_server):
    import json
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from types import SimpleNamespace
    import httpx
    from capstone_agent.general_pi_relay import ProviderRelay
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    seen = []
    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            seen.append((self.headers.get('Authorization'), json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"choices":[]}')
    upstream = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
    relay = ProviderRelay()
    relay.register('task', 'grant', time.monotonic() + 10)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=lambda *_: ('unused', {}))
    server = make_server(host, control_token='control', address=('127.0.0.1', 0),
        runner=SimpleNamespace(relay=relay, model='old-model', task_llm_profiles={'task': {
            'model': 'selected-model', 'base_url': f'http://127.0.0.1:{upstream.server_port}', 'key': 'selected-key',
            **({'request_policy': 'llama-server', 'context_policy': {'max_output_tokens': 4096}} if llama_server else {})}}),
        upstream='http://127.0.0.1:1', provider_key='wrong-key')
    for item in (server, upstream):
        threading.Thread(target=item.serve_forever, daemon=True).start()
    try:
        request = {'model': 'selected-model', 'max_completion_tokens': 128, 'messages': [
            {'role': 'system', 'content': 'stable'},
            {'role': 'user', 'content': 'question'},
            {'role': 'assistant', 'content': 'answer', 'reasoning_content': 'previous thinking'},
        ]}
        response = httpx.post(f'http://127.0.0.1:{server.server_port}/provider/task/chat/completions',
            json=request, headers={'Authorization': 'Bearer grant'}, timeout=5, trust_env=False)
        assert response.status_code == 200
        expected = request
        if llama_server:
            expected = {'model': 'selected-model', 'max_tokens': 128, 'messages': [
                *request['messages'][:2], {'role': 'assistant', 'content': 'answer'},
            ]}
        assert seen == [('Bearer selected-key', expected)]
    finally:
        relay.revoke('task')
        for item in (server, upstream):
            item.shutdown()
            item.server_close()


def test_title_and_display_metadata_do_not_change_execution_identity():
    registry = ProfileRegistry(environment={'DEEPSEEK_API_KEY': 'fixture-key'})
    selected = registry.freeze('commercial-deepseek-flash')
    before = registry.resolve(selected)
    profile = registry.profiles['commercial-deepseek-flash']
    profile.update(title_request_options={}, label='New label', icon='new-icon')
    after = registry.resolve(selected)
    assert (before['provider'], before['model'], before['base_url']) == (after['provider'], after['model'], after['base_url'])
    assert before['title_request_revision'] != after['title_request_revision']


@pytest.mark.parametrize('field,value', [('base_url', 'http://different.test/v1'), ('model', 'different-model'), ('credential_env', 'NEW_CREDENTIAL'), ('request_options', {'chat_template_kwargs': {'reasoning_effort': 'high'}})])
def test_execution_changes_still_invalidate_frozen_identity(field, value):
    registry = ProfileRegistry(environment={'NEW_CREDENTIAL': 'fixture-key'})
    selected = registry.freeze('intranet-qwen4-35b-a3b-8016')
    registry.profiles['intranet-qwen4-35b-a3b-8016'][field] = value
    with pytest.raises(ValueError, match='Frozen workbench LLM profile changed'):
        registry.resolve(selected)


def test_pre_split_execution_snapshot_remains_valid_for_unchanged_target():
    import hashlib
    import json
    registry = ProfileRegistry(environment={'DEEPSEEK_API_KEY': 'fixture-key'})
    selected = registry.freeze('commercial-deepseek-flash')
    resolved = registry.resolve(selected)
    previous = {k: v for k, v in registry.profiles[selected['profile_id']].items() if k != 'title_request_options'}
    legacy_revision = hashlib.sha256(json.dumps({'profile': previous, 'model': resolved['model'], 'base_url': resolved['base_url']}, sort_keys=True).encode()).hexdigest()
    legacy = {**selected, 'profile_revision': legacy_revision}
    assert registry.resolve(legacy)['model'] == selected['model']
    registry.profiles[selected['profile_id']]['credential_env'] = 'OTHER_KEY'
    registry.environment['OTHER_KEY'] = 'fixture'
    with pytest.raises(ValueError):
        registry.resolve(legacy)


def test_registered_default_reasoning_capability_is_typed_and_revision_bound():
    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    selected = registry.freeze('intranet-glm53-8014')
    assert registry.resolve(selected)['reasoning'] is True
    registry.profiles[selected['profile_id']]['reasoning'] = False
    assert registry.freeze('intranet-glm53-8014')['profile_revision'] != selected['profile_revision']
    with pytest.raises(ValueError, match='Frozen workbench'):
        registry.resolve(selected)
    for invalid in ('true', 1, None):
        registry.profiles[selected['profile_id']]['reasoning'] = invalid
        with pytest.raises(ValueError, match='reasoning'):
            registry.freeze('intranet-glm53-8014')


def test_thin_context_can_roll_back_a_single_profile_without_invalidating_selection():
    env = {'DEEPSEEK_API_KEY': 'private', 'CAPSTONE_THIN_INITIAL_CONTEXT': '1'}
    initial = ProfileRegistry(environment=env)
    selection = initial.freeze('commercial-deepseek-flash')
    registry = ProfileRegistry(environment={**env, 'CAPSTONE_THIN_CONTEXT_PROFILES':
        '{"commercial-deepseek-flash":false}'})
    assert registry.resolve(selection)['id'] == 'commercial-deepseek-flash'
    assert registry.thin_context_enabled('commercial-deepseek-flash') is False
    assert registry.thin_context_enabled('intranet-qwen4-35b-a3b-8016') is True


def test_thin_context_can_enable_one_profile_with_a_disabled_default():
    registry = ProfileRegistry(environment={'CAPSTONE_THIN_CONTEXT_PROFILES':
        '{"commercial-deepseek-flash":true}'})
    assert registry.thin_context_enabled('commercial-deepseek-flash') is True
    assert registry.thin_context_enabled('intranet-qwen4-35b-a3b-8016') is False


@pytest.mark.parametrize('overrides', ['[]', 'broken', '{"missing":true}', '{"commercial-deepseek-flash":"1"}'])
def test_thin_context_rejects_invalid_profile_overrides(overrides):
    with pytest.raises(ValueError, match='thin context profile overrides'):
        ProfileRegistry(environment={'CAPSTONE_THIN_CONTEXT_PROFILES': overrides})


def test_intranet_dsv4_8012_and_16804_align_to_256k_with_legacy_revision_support():
    import hashlib
    import json

    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    p8012 = registry.resolve(registry.freeze('intranet-dsv4-8012'))
    assert p8012['base_url'] == 'http://192.168.72.69:8012/v1'
    assert p8012['model'] == 'dsv4'
    assert p8012['context_policy']['context_window_tokens'] == 262144

    p16804 = registry.resolve(registry.freeze('intranet-dsv4-16804'))
    assert p16804['context_policy']['context_window_tokens'] == 262144

    prior_profile = {
        **{k: v for k, v in registry.profiles['intranet-dsv4-16804'].items() if k not in {'label', 'icon', 'title_request_options'}},
        'context_policy': {
            'context_window_tokens': 1048576,
            'max_output_tokens': 32768,
            'compaction_reserve_tokens': 65536,
            'compaction_keep_recent_tokens': 20000,
        },
    }
    legacy_revision = hashlib.sha256(
        json.dumps({'profile': prior_profile, 'model': 'dsv4', 'base_url': 'http://192.168.72.69:16804/v1'}, sort_keys=True).encode()
    ).hexdigest()
    resolved_legacy = registry.resolve({
        'profile_id': 'intranet-dsv4-16804',
        'provider': 'openai-compatible',
        'model': 'dsv4',
        'profile_revision': legacy_revision,
    })
    assert resolved_legacy['context_policy']['context_window_tokens'] == 262144


def test_intranet_glm53_8014_profile_resolves_with_reasoning_and_300k_window():
    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    profile = registry.resolve(registry.freeze('intranet-glm53-8014'))
    assert profile['base_url'] == 'http://192.168.72.69:8014/v1'
    assert profile['model'] == 'glm53'
    assert profile['reasoning'] is True
    assert profile['available'] is True
    assert profile['context_policy']['context_window_tokens'] == 300000


def test_intranet_deepseek_v41_8015_profile_resolves_with_1m_window():
    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    profile = registry.resolve(registry.freeze('intranet-deepseek-v41-8015'))
    assert profile['base_url'] == 'http://192.168.72.69:8015/v1'
    assert profile['model'] == 'deepseek-v41'
    assert profile.get('reasoning', False) is False
    assert profile['available'] is True
    assert profile['context_policy']['context_window_tokens'] == 1048576


def test_intranet_qwen4_35b_a3b_18085_profile_resolves_with_256k_window():
    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    profile = registry.resolve(registry.freeze('intranet-qwen4-35b-a3b-18085'))
    assert profile['base_url'] == 'http://192.168.72.80:18085/v1'
    assert profile['model'] == 'Qwen4-35B-A3B'
    assert profile['icon'] == 'server'
    assert profile['available'] is True
    assert profile['context_policy']['context_window_tokens'] == 262144
    assert profile['context_policy']['max_output_tokens'] == 32768
    assert profile['context_policy']['compaction_reserve_tokens'] == 32768
    assert profile['context_policy']['compaction_keep_recent_tokens'] == 20000


def test_intranet_qwen4_35b_a3b_8016_resolves_and_injects_request_options(tmp_path):
    import json
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from types import SimpleNamespace
    import httpx
    from capstone_agent.general_pi_relay import ProviderRelay
    from capstone_agent.general_pi_server import GeneralPiHost, make_server

    registry = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    profile = registry.resolve(registry.freeze('intranet-qwen4-35b-a3b-8016'))
    assert profile['base_url'] == 'http://192.168.72.69:8016/v1'
    assert profile['model'] == 'Qwen4-35B-A3B'
    assert profile['icon'] == 'server'
    assert profile['request_options'] == {'chat_template_kwargs': {'reasoning_effort': 'off'}}
    assert profile['title_request_options'] == {'chat_template_kwargs': {'reasoning_effort': 'off'}}
    assert profile['context_policy']['context_window_tokens'] == 262144
    assert 'request_options' not in str(registry.catalog())

    for bad_opts in ([], {}, {'model': 'override'}, {'messages': []}, {'': 'empty'}):
        bad_reg = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
        bad_reg.profiles['intranet-qwen4-35b-a3b-8016']['request_options'] = bad_opts
        with pytest.raises(ValueError, match='request options'):
            bad_reg.freeze('intranet-qwen4-35b-a3b-8016')

    seen = []
    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"choices":[]}')
    upstream = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
    relay = ProviderRelay()
    relay.register('task-8016', 'grant-8016', time.monotonic() + 10)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=lambda *_: ('unused', {}))
    server = make_server(
        host, control_token='control', address=('127.0.0.1', 0),
        runner=SimpleNamespace(relay=relay, model='old', task_llm_profiles={'task-8016': {
            **profile, 'base_url': f'http://127.0.0.1:{upstream.server_port}'}}),
        upstream='http://127.0.0.1:1', provider_key='wrong-key',
    )
    for item in (server, upstream):
        threading.Thread(target=item.serve_forever, daemon=True).start()
    try:
        response = httpx.post(
            f'http://127.0.0.1:{server.server_port}/provider/task-8016/chat/completions',
            json={'model': 'Qwen4-35B-A3B', 'messages': [{'role': 'user', 'content': 'hi'}]},
            headers={'Authorization': 'Bearer grant-8016'}, timeout=5, trust_env=False,
        )
        assert response.status_code == 200
        assert seen == [{
            'model': 'Qwen4-35B-A3B',
            'messages': [{'role': 'user', 'content': 'hi'}],
            'chat_template_kwargs': {'reasoning_effort': 'off'},
        }]
    finally:
        relay.revoke('task-8016')
        for item in (server, upstream):
            item.shutdown()
            item.server_close()


@pytest.mark.parametrize('mode,ordinary,entry', [(None, False, True), ('auto', False, True),
                                                ('0', False, False), ('1', True, True)])
def test_thin_defaults_only_after_successful_directory_entry(mode, ordinary, entry):
    profile = 'commercial-deepseek-flash'
    env = {} if mode is None else {'CAPSTONE_THIN_INITIAL_CONTEXT': mode}
    registry = ProfileRegistry(environment=env)
    assert registry.thin_context_enabled(profile) is ordinary
    assert registry.thin_context_enabled(profile, progressive_entry=True) is entry
    override = ProfileRegistry(environment={**env, 'CAPSTONE_THIN_CONTEXT_PROFILES':
        '{"commercial-deepseek-flash":false}'})
    assert override.thin_context_enabled(profile, progressive_entry=True) is False


def test_conversation_entry_defaults_off_for_non_reasoning_profiles_and_supports_overrides():
    auto = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    assert auto.conversation_entry_enabled('intranet-qwen4-35b-a3b-8016') is False
    assert auto.conversation_entry_enabled('commercial-deepseek-flash') is True
    assert auto.conversation_entry_enabled('intranet-deepseek-v41-8015') is True

    forced_off = ProfileRegistry(environment={'CAPSTONE_CONVERSATION_ENTRY': '0'})
    assert forced_off.conversation_entry_enabled('commercial-deepseek-flash') is False

    forced_on = ProfileRegistry(environment={'CAPSTONE_CONVERSATION_ENTRY': '1'})
    assert forced_on.conversation_entry_enabled('intranet-qwen4-35b-a3b-8016') is True

    overridden = ProfileRegistry(environment={
        'CAPSTONE_CONVERSATION_ENTRY': 'auto',
        'CAPSTONE_CONVERSATION_ENTRY_PROFILES': '{"intranet-qwen4-35b-a3b-8016":true,"commercial-deepseek-flash":false}',
    })
    assert overridden.conversation_entry_enabled('intranet-qwen4-35b-a3b-8016') is True
    assert overridden.conversation_entry_enabled('commercial-deepseek-flash') is False


@pytest.mark.parametrize('overrides', ['[]', 'broken', '{"missing":true}', '{"commercial-deepseek-flash":"1"}'])
def test_conversation_entry_rejects_invalid_profile_overrides(overrides):
    with pytest.raises(ValueError, match='conversation entry profile overrides'):
        ProfileRegistry(environment={'CAPSTONE_CONVERSATION_ENTRY_PROFILES': overrides})


def test_deferred_research_defaults_off_for_non_reasoning_profiles_and_supports_overrides():
    auto = ProfileRegistry(environment={'CAPSTONE_WORKBENCH_PRESET': 'intranet'})
    assert auto.deferred_research_enabled('intranet-qwen4-35b-a3b-8016') is False
    assert auto.deferred_research_enabled('commercial-deepseek-flash') is True
    assert auto.deferred_research_enabled('intranet-deepseek-v41-8015') is True

    forced_off = ProfileRegistry(environment={'CAPSTONE_DEFERRED_RESEARCH': '0'})
    assert forced_off.deferred_research_enabled('commercial-deepseek-flash') is False

    forced_on = ProfileRegistry(environment={'CAPSTONE_DEFERRED_RESEARCH': '1'})
    assert forced_on.deferred_research_enabled('intranet-qwen4-35b-a3b-8016') is True

    overridden = ProfileRegistry(environment={
        'CAPSTONE_DEFERRED_RESEARCH': 'auto',
        'CAPSTONE_DEFERRED_RESEARCH_PROFILES': '{"intranet-qwen4-35b-a3b-8016":true,"commercial-deepseek-flash":false}',
    })
    assert overridden.deferred_research_enabled('intranet-qwen4-35b-a3b-8016') is True
    assert overridden.deferred_research_enabled('commercial-deepseek-flash') is False

    with pytest.raises(ValueError, match='Invalid deferred research mode'):
        ProfileRegistry(environment={'CAPSTONE_DEFERRED_RESEARCH': 'invalid'}).deferred_research_enabled('commercial-deepseek-flash')


@pytest.mark.parametrize('overrides', ['[]', 'broken', '{"missing":true}', '{"commercial-deepseek-flash":"1"}'])
def test_deferred_research_rejects_invalid_profile_overrides(overrides):
    with pytest.raises(ValueError, match='deferred research profile overrides'):
        ProfileRegistry(environment={'CAPSTONE_DEFERRED_RESEARCH_PROFILES': overrides})
