"""An ordinary message can finish before any tool or research state is opened."""
from dataclasses import replace
import json
import shutil
from types import SimpleNamespace

import pytest

from capstone_agent.native_hosted_worker import native_runtime_factory
from capstone_agent.native_task_context import research_policy_capabilities
from capstone_agent.pi_delegation import PiTaskResult
from capstone_agent.session_title_summary import TitleSummaryScheduler
from capstone_agent.thread_service import InMemoryThreadService
from capstone_agent.thread_worker import run_pending_attempt
from test_enterprise_normal_chat import native_executor
from test_thread_postgres import _snapshot, postgres_thread_service
from test_thread_work_execution import command

ENTRY = 'capstone-conversation-entry/1'
PROMPT = '帮我写首诗'
VERSE = '小雨敲窗月未眠，半城灯火落江天。'


def capable_executor():
    executor = native_executor()
    executor.capability.update(
        research_bridge_schemas=['capstone-research-bridge/1'],
        delivery_review_schemas=['capstone-delivery-review/1'],
        research_graph_schemas=['capstone-enterprise-graph/2'],
        research_policy_profiles=research_policy_capabilities(),
        work_runtime={'schema': 'capstone-native-work/2'}, conversation_entry=ENTRY)
    return executor


def chat(executor, session_type=None):
    tid = 'thr_light_conversation'
    store = InMemoryThreadService(replace(_snapshot(tid), active_model_context=None, active_grid_page_id=None,
        minimum_protocol_version=2, session_type=session_type))
    store.set_native_executor(executor)
    return store, tid


def send(store, tid, executor, root, text=PROMPT, *, extra=None, name='initial', work=None):
    payload = {'text': text, **(extra or {})}
    target = {'work_id': work['work_id'], 'revision': work['revision']} if work else {}
    cmd = command(store, tid, 'send_message', name, payload=payload, **target)
    receipt = store.submit_command(cmd)
    assert receipt.status == 'accepted', receipt
    assert store.submit_command(cmd) == receipt
    def forbidden():
        pytest.fail('an ordinary native turn must not add an intent model')
    runtime = native_runtime_factory(executor, research_root=root, environment={}, recognizer_factory=forbidden)
    return run_pending_attempt(store, runtime, worker_id='light', implementation_family='native')


@pytest.mark.parametrize('session_type,extra', [
    (None, {}), ('general-chat', {'work_mode': 'aligned'}), ('enterprise-research', {})])
def test_default_text_can_finish_without_starting_research_or_a_second_model(tmp_path, session_type, extra):
    ex = capable_executor()
    store, tid = chat(ex, session_type)
    titles = []
    store._title_summary_scheduler = TitleSummaryScheduler(lambda *args: (titles.append(1) or '诗歌', {}))
    received = []
    def answer(request, control, on_event, bridge):
        control.checkpoint()
        received.append(request)
        return PiTaskResult(request.task_id, request.parent_attempt_id, ex.identity, 'completed', VERSE, (), (), {})
    ex.execute_with_research = answer
    root = tmp_path / 'research'
    try:
        result = send(store, tid, ex, root, extra=extra)
        assert result.status == 'completed' and VERSE in result.answer
        work, = store.snapshot(tid).works
        result = send(store, tid, ex, root, '请把上一句改成白话。', name='rewrite', work=work)
        assert result.status == 'completed'
    finally:
        store._title_summary_scheduler.pool.shutdown()
    first, second = received
    assert first.instruction == PROMPT
    assert first.native_context.get('conversation_entry') == second.native_context.get('conversation_entry') == ENTRY
    assert any(m['content'] == VERSE for m in second.messages)
    assert not root.exists() and not titles
    events = store.read_events(tid, 0).events
    assert sum(e.event_type == 'attempt_completed' for e in events) == 2
    assert not any(e.event_type in {'research_state_updated', 'session_title_summary'} for e in events)


@pytest.fixture
def live_entry(tmp_path, monkeypatch):
    """Real v2 commands, Worker, Pi HTTP host and relay. Only the provider is scripted."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from capstone_agent import general_pi_server as server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from test_native_work import SDK

    received, replies = [], []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            assert self.path == '/v1/chat/completions'
            assert self.headers['Authorization'] == 'Bearer offline-only'
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            received.append(body)
            if not replies:
                self.send_error(400)
                return
            response = replies.pop(0)
            if callable(response):
                response = response(body)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            if response is None:
                # A successful HTTP status and a first SSE event, followed
                # by a broken stream before any tool was issued.
                self.send_header('Content-Length', '2048')
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"index":0,"delta":{"role":"assistant"}}]}\n\n')
                self.wfile.flush()
                self.close_connection = True
                return
            self.end_headers()
            stop = 'tool_calls' if 'tool_calls' in response else 'stop'
            for delta, reason in [({'role': 'assistant'}, None), (response, None), ({}, stop)]:
                data = {'id': 'offline', 'model': 'fixture', 'created': 1, 'object': 'chat.completion.chunk',
                        'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}
                self.wfile.write(('data: ' + json.dumps(data) + '\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n')
            self.wfile.flush()

    fixture = capable_executor()
    with monkeypatch.context() as scoped:
        scoped.setattr(server.os, 'geteuid', lambda: 0)
        runner = server.NativeTaskRunner(root=tmp_path / 'host', config_root=tmp_path / 'config',
            command=(shutil.which('node'), str(SDK)), model='fixture', relay_origin='http://127.0.0.1', autonomous_work=True)
    host = server.GeneralPiHost(root=runner.root, identity=fixture.identity, run_task=runner)
    assert host.capability['conversation_entry'] == ENTRY
    for key in ('resource_profiles', 'native_tools', 'native_builtin_tools'):
        host.capability[key] = fixture.capability[key]
    def start(srv):
        thread = threading.Thread(target=srv.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
        thread.start()
        return thread
    with ThreadingHTTPServer(('127.0.0.1', 0), Provider) as model, server.make_server(
            host, control_token='test-control', address=('127.0.0.1', 0), runner=runner,
            upstream=f'http://127.0.0.1:{model.server_port}/v1', provider_key='offline-only') as api:
        from capstone_agent.workbench_llm_profiles import ProfileRegistry
        profiles = ProfileRegistry()
        def resolve(selection):
            return {**profiles.resolve(selection), 'model': 'fixture', 'key': 'offline-only',
                    'base_url': f'http://127.0.0.1:{model.server_port}/v1'}
        runner.llm_profiles = SimpleNamespace(
            resolve=resolve,
            thin_context_enabled=profiles.thin_context_enabled,
            conversation_entry_enabled=profiles.conversation_entry_enabled,
        )
        runner.relay_origin = f'http://127.0.0.1:{api.server_port}'
        threads = [start(s) for s in (model, api)]
        try:
            executor = HttpGeneralPiExecutor(runner.relay_origin, identity=host.identity, capability=host.capability,
                                             control_token='test-control')
            store, tid = chat(executor, 'enterprise-research')
            yield SimpleNamespace(host=host, runner=runner, executor=executor, store=store, tid=tid,
                                  received=received, replies=replies, root=tmp_path / 'research')
        finally:
            api.shutdown()
            model.shutdown()
            for thread in threads:
                thread.join(2)


def test_poem_runs_one_real_provider_exchange_and_never_launches_an_execution_workspace(live_entry, monkeypatch):
    from capstone_agent import general_pi_server as server
    case = live_entry
    def forbidden(*args, **kwargs):
        raise AssertionError('unexpected execution setup')
    for name in ('_task_gateway_publication', '_configure_guides', '_configure_research_controls', '_configure_inputs'):
        monkeypatch.setattr(case.runner, name, forbidden)
    monkeypatch.setattr(server, 'native_pi_launch', forbidden)
    case.replies.append({'content': VERSE})
    result = send(case.store, case.tid, case.executor, case.root)
    assert result.status == 'completed' and VERSE in result.answer
    request, = case.received
    assert request['messages'][-1] == {'role':'user', 'content': PROMPT}
    assert [t['function']['name'] for t in request['tools']] == ['agent_open_tools']
    assert len(json.dumps(request, ensure_ascii=False).encode()) < 2200
    assert sum(len(json.dumps(request[key], ensure_ascii=False, separators=(',', ':')).encode())
               for key in ('messages', 'tools')) < 1500
    task, = case.host._tasks.values()
    assert 'research' not in task and 'graph_context' not in task
    assert not case.root.exists() and not (case.runner.root / 'tasks' / task['request'].task_id).exists()
    saved = case.host.recover(task['request'])
    assert saved['usage']['total_model_responses'] == 1
    assert saved['answer'] == VERSE and not saved['artifacts'] and not saved['sources']
    assert len(case.received) == 1


def prepare_workspace(case, monkeypatch):
    """Use the pinned SDK under the test UID. No actual business sources or network credentials."""
    from capstone_agent import general_pi_server as server
    from test_native_work import SDK, ROOT

    assert SDK.is_file(), 'Run make install-pi first'
    settings = json.loads((ROOT / 'configs/runtime/general-pi/settings.json').read_text())
    profiles = case.host.capability['resource_profiles']
    case.runner.resources = SimpleNamespace(
        profiles={k: SimpleNamespace(revision=v['revision']) for k,v in profiles.items()},
        accepted=lambda role, revision: profiles[role],
        task_config=lambda *args, **kwargs: {'settings': {'researchRuntime': settings['researchRuntime']}})
    monkeypatch.setattr(server.os, 'chown', lambda *args, **kwargs: None)
    # The unprivileged test host owns its mirror. Production uses a root host
    # and a separate group-readable Pi sandbox (owner writes bypass mode 0550).
    chmod = server.Path.chmod
    def host_chmod(path, mode, **kwargs):
        if mode == 0o550 and any(part.startswith('.research-pi-') for part in path.parts):
            mode |= 0o200
        return chmod(path, mode, **kwargs)
    monkeypatch.setattr(server.Path, 'chmod', host_chmod)
    process = server.GeneralPiProcess
    monkeypatch.setattr(server, 'GeneralPiProcess', lambda *args, uid, **kwargs: process(*args, **kwargs))


@pytest.mark.parametrize('use_research', [False, True])
def test_open_tools_continues_the_same_task_and_only_research_opens_the_store(live_entry, monkeypatch, use_research):
    from test_native_work import select, DONE
    case = live_entry
    prepare_workspace(case, monkeypatch)
    case.replies.extend([
        select('agent_open_tools', {'query': 'Read current settings'}, 'open_directory'),
        select('agent_research_read', {'section': 'overview'}, 'read_state') if use_research else
        select('read', {'path': '.runtime-capacity.json'}, 'read_settings'),
        DONE,
    ])
    result = send(case.store, case.tid, case.executor, case.root, 'Check the current task settings.')
    assert result.status == 'completed', [e.payload for e in case.store.read_events(case.tid, 0).events
                                        if e.event_type == 'attempt_failed']
    assert len(case.received) == 3
    from test_native_work import work_view
    assert work_view(case.received[1])['tool_directory']['query'] == 'Read current settings'
    initial = {tool['function']['name'] for tool in case.received[1]['tools']}
    following = {tool['function']['name'] for tool in case.received[2]['tools']}
    assert {tool for tool in initial if tool.startswith('agent_research_')} == {'agent_research_read'}
    assert ('agent_research_plan' in following) is use_research
    receipt, = [json.loads(m['content']) for m in case.received[2]['messages'] if m['role'] == 'tool']
    assert receipt['status'] == 'ok'
    if use_research:
        assert receipt['output']['research_revision'] == 0
    else:
        assert 'capstone-capacity-contract/1' in receipt['output']['excerpt']
    task, = case.host._tasks.values()
    assert task['research'].ready.is_set() is use_research
    assert case.root.exists() is use_research
    if not use_research:
        with pytest.raises(ValueError, match='not been requested'):
            case.host.research_control(task['request'].task_id, {'operation': 'bootstrap'})
    assert task['result']['usage']['parent_turns'] == 3
    assert task['result']['usage']['total_model_responses'] == 3
    assert list(task['model_request_pool_bindings']) == ['request-1', 'request-2', 'request-3']
    assert task['model_request_pool_bindings']['request-2']['depends_on'] == ['request-1']
    assert not case.replies

    # Previous execution alone must never lock this Work into a heavy path.
    work, = case.store.snapshot(case.tid).works
    case.replies.append({'content': VERSE})
    followup = send(case.store, case.tid, case.executor, case.root, PROMPT, work=work, name='creative')
    assert followup.status == 'completed' and VERSE in followup.answer
    assert len(case.received) == 4
    assert [t['function']['name'] for t in case.received[-1]['tools']] == ['agent_open_tools']
    assert 'research' not in list(case.host._tasks.values())[-1]


def test_first_tool_call_really_searches_granted_gateway_without_reading_data(tmp_path):
    import test_native_work as work
    calls = []

    async def read(name, arguments, catalog):
        calls.append((name, arguments['key']))
        return {'structuredContent': {'status': 'ok', 'next': 'observed'}}

    cfg = work.config()
    gateway = work.gateway_config(cfg, SimpleNamespace(call=read))
    cfg['dataGateway'].update(onDemandTools=True, silentDiscovery=True)
    cfg['applicationPolicy']['allowed_tools'] += ['agent_runtime_tools', 'agent_tool_load', 'agent_tool_search']
    cfg.update(thinInitialContext=True, entrySearch='Retrieve a public identifier', deferResearch=True)
    requests, _, state = work.run_sdk(tmp_path, cfg, [
        work.select(work.READ, {'key': 'public'}, 'get'), work.DONE], gateway)
    assert len(requests) == 2
    directory = work.work_view(requests[0])['tool_directory']
    assert [item['name'] for item in directory['tools']] == [work.READ]
    assert 'tool_directory' not in work.work_view(requests[1])
    assert directory['tools'][0]['active'] is True
    assert work.READ in {t['function']['name'] for t in requests[0]['tools']}
    assert work.READ in {t['function']['name'] for t in requests[1]['tools']}
    assert calls == [(work.READ, 'public')]


def test_tool_looking_text_is_a_reply_and_only_complete_structured_calls_open_tools():
    from capstone_agent.conversation_entry import _Completion
    from test_native_work import select
    text = json.dumps(select('agent_open_tools', {'query': 'run'}))
    frame = _Completion(lambda event: None)
    frame.feed({'choices': [{'message': {'content': text}, 'finish_reason': 'stop'}]})
    assert frame.finish(None).answer == text
    frame = _Completion(lambda event: None)
    for part in ({'index': 0, 'id': 'id', 'type': 'function',
                  'function': {'name': 'agent_open_tools', 'arguments': '{"que'}},
                 {'index': 0, 'function': {'arguments': 'ry":"work"}'}}):
        frame.feed({'choices': [{'delta': {'tool_calls': [part]}}]})
    with pytest.raises(ValueError):
        frame.finish(None)
    frame.feed({'choices': [{'delta': {}, 'finish_reason': 'tool_calls'}]})
    frame.feed({'choices': [], 'usage': {'prompt_tokens': 20, 'completion_tokens': 4, 'total_tokens': 24}})
    entry = frame.finish(None)
    assert entry.search == 'work' and entry.answer is None
    summary = entry.summary()
    assert summary['total_totalTokens'] == 24 and summary['total_model_responses'] == 1
    with pytest.raises(ValueError):
        frame.feed({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})


@pytest.mark.parametrize('change', [
    'unknown', 'two', 'other_index', 'duplicate', 'wrong_type', 'extra', 'blank', 'large',
    'multiple_choices', 'truncated', 'tool_with_stop', 'bad_fragment', 'legacy', 'no_call'])
def test_ambiguous_or_unauthorized_frames_never_open_a_workspace(change):
    from capstone_agent.conversation_entry import _Completion
    from test_native_work import select
    message = select('agent_open_tools', {'query': 'work'})
    call, = message['tool_calls']
    choice = {'delta': message, 'finish_reason': 'tool_calls'}
    document = {'choices': [choice]}
    if change == 'unknown':
        call['function']['name'] = 'bash'
    if change == 'two':
        message['tool_calls'].append(call)
    if change == 'other_index':
        call['index'] = 1
    if change == 'duplicate':
        call['function']['arguments'] = '{"query":"a","query":"b"}'
    if change == 'wrong_type':
        call['type'] = 'command'
    if change in ('extra', 'blank', 'large'):
        call['function']['arguments'] = json.dumps({
            'extra': {'query': 'work', 'execute': True},
            'blank': {'query': '  '}, 'large': {'query': 'a' * 257}}[change])
    if change == 'multiple_choices':
        document['choices'].append(choice)
    if change == 'truncated':
        choice['finish_reason'] = 'length'
    if change == 'tool_with_stop':
        choice['finish_reason'] = 'stop'
    if change == 'bad_fragment':
        call['function']['arguments'] = {}
    if change == 'legacy':
        message['function_call'] = call['function']
    if change == 'no_call':
        del message['tool_calls']
    with pytest.raises(ValueError):
        response = _Completion(lambda event: None)
        response.feed(document)
        response.finish(None)


def test_rejected_provider_call_is_terminal_and_never_replayed_as_work(live_entry):
    from test_native_work import select
    case = live_entry
    case.replies.append(select('bash', {'command': 'unexpected'}))
    result = send(case.store, case.tid, case.executor, case.root)
    task, = case.host._tasks.values()
    assert result.status == 'failed' and len(case.received) == 1
    assert 'research' not in task and not case.root.exists()
    assert not (case.runner.root / 'tasks' / task['request'].task_id).exists()


@pytest.mark.parametrize('thin,early_answer,interrupted,independent', [
    (False, True, False, True), (True, False, False, True), (True, False, True, True),
    (True, False, True, False),
])
def test_committed_graph_owns_child_dispatch_and_delivery(
        live_entry, monkeypatch, thin, early_answer, interrupted, independent):
    """A real, delegated graph. The model can only select the returned, host-assigned result."""
    import re
    from capstone_agent.native_product_roles import graph_delivery_presentation
    from test_native_work import select

    case = live_entry
    prepare_workspace(case, monkeypatch)
    monkeypatch.setattr(case.runner.llm_profiles, 'thin_context_enabled', lambda _, **kw: thin)
    summary = 'The larger value is 8.'
    plan = {
        'goal': 'Compare the supplied readings', 'output_mode': 'text',
        'requirements': [{'id': 'finding', 'kind': 'finding', 'description': 'Compare the readings.'}],
        'nodes': [{'id': 'compare', 'purpose': 'Compare the pair', 'mode': 'execute',
                   'execution': 'delegated', 'instruction': 'Compare 5 and 8. Return the larger value.',
                   'source_refs': [], 'outputs': [{'slot': 'value', 'kind': 'observation',
                                                   'description': 'The larger reading'}]}],
    }

    if thin:
        for field in ('mode', 'execution', 'outputs'):
            del plan['nodes'][0][field]

    # An invalid reader envelope is corrected in place. It cannot commit a
    # goal review, redispatch workers or disclose the rejected draft.
    repair = interrupted and not independent
    def finish(body, invalid=False):
        names = {t['function']['name'] for t in body['tools']}
        assert ('agent_research_revise' in names) == (invalid or not repair)
        assert not {'agent_research_read', 'agent_research_resolve'} & names
        assert 'The larger reading is 8.' in str(body['messages'])
        refs = set(re.findall(r'"result_ref":"(result:[a-f0-9]{64})"', str(body['messages'])))
        ref, = refs
        return select('agent_research_finish', {
            'outcome': 'success', 'delivery_result_refs': [ref], 'delivery_product_refs': [],
            'limitations': [], 'summary': ('<capstone-answer>NO</capstone-answer>mixed' if invalid else
                                           f'<capstone-answer>{summary}</capstone-answer>' if interrupted else summary),
            'goal_review': {
                'decision': 'complete', 'summary': 'Compared both numbers.',
                'requirements': [{'id': 'finding', 'status': 'satisfied', 'result_refs': [ref],
                                  'explanation': 'The child compared both inputs.'}]}}, 'rejected' if invalid else 'finish')

    def retry(body):
        parameters = next(t['function']['parameters'] for t in body['tools']
                          if t['function']['name'] == 'agent_research_revise')
        action, = parameters['properties']['retry_action_ids']['items']['enum']
        assert action in str(body['messages'])
        return select('agent_research_revise', {
            'reason': 'Recover the interrupted comparison', 'nodes': [], 'rerun': [],
            'retry_action_ids': [action]}, 'retry_failed')

    case.replies.extend([
        select('agent_open_tools', {'query': 'Compare readings', 'independent_tasks': independent}, 'directory'),
        select('agent_research_read', {'section': 'overview'}, 'read_state'),
        select('agent_research_plan', plan, 'plan'),
        *([None, retry] if interrupted else []),
        select('agent_task_return', {'summary': '8 is greater than 5.',
            'outputs': [{'slot': 'finding' if thin else 'value', 'summary': 'The larger reading is 8.'}]}, 'return_reading'),
        *([{'content': '<capstone-answer>Premature delivery.</capstone-answer>'}] if early_answer else []),
        *([lambda body: finish(body, invalid=True)] if repair else []),
        finish,
    ])
    result = send(case.store, case.tid, case.executor, case.root, 'Compare 5 and 8 through independent subtasks.')
    assert result.status == 'completed' and summary in result.answer and 'Premature delivery.' not in result.answer
    task, = case.host._tasks.values()
    requests = case.received
    assert len(requests) == 5 + early_answer + 2 * interrupted + repair and not case.replies
    menus = [{t['function']['name'] for t in req['tools']} for req in requests]
    assert ['agent_task_return' in names for names in menus] == (
        [False] * 3 + [True, False] * interrupted + [True] + [False] * (1 + early_answer + repair))
    assert 'agent_research_finish' in menus[-1] and 'bash' not in menus[-1]
    assert 'agent_research_plan' not in menus[1] and 'agent_research_plan' in menus[2]
    if thin:
        parameters = next(t['function']['parameters'] for t in requests[2]['tools']
                          if t['function']['name'] == 'agent_research_plan')
        entry = parameters['properties']['nodes']['items']
        assert 'source_refs' in entry['required'] and 'execution' not in entry['properties']
        assert 'outputs' not in entry['required'] and 'mode' not in entry['properties']
    assert ('bash' in menus[1]) is not independent
    if independent:
        assert 'agent_tool_load' not in menus[1]
    assert not {'bash', 'agent_tool_load', 'agent_tools_execute'} & menus[2]
    assert 'agent_research_plan' not in menus[-1]
    bindings = task['model_request_pool_bindings']
    assert bindings['request-4']['kind'] == 'analysis' and bindings['request-4']['depends_on'] == []
    assert bindings['request-5']['depends_on'] == ['request-3']
    assert {key for key, row in bindings.items() if row['status'] != 'completed'} == (
        {'request-4'} if interrupted else set())
    if interrupted:
        assert bindings['request-4']['status'] == 'failed'
        assert bindings['request-6']['kind'] == 'analysis'
    saved = case.host.recover(task['request'])
    assert saved['usage']['total_model_responses'] == len(requests)
    assert saved['usage']['child_model_responses'] == 1 + interrupted
    assert saved['work_receipt']['outcome'] == 'complete'
    assert saved['answer'] == summary
    with pytest.raises(ValueError, match='differs from its committed checkpoint'):
        graph_delivery_presentation(task['research']._view, task_id=task['request'].task_id,
            attempt_id=task['request'].parent_attempt_id, binding=task['research'].binding,
            expected_delivery={'summary': 'forged'})


def test_postgres_preserves_entry_and_two_turn_history_after_reopening(postgres_thread_service, live_entry):
    from capstone_agent.thread_service import PostgresThreadService
    case = live_entry
    store, tid = postgres_thread_service
    store.create_thread(replace(_snapshot(tid), active_model_context=None, active_grid_page_id=None,
                                minimum_protocol_version=2))
    store.set_native_executor(case.executor)
    case.replies.extend([{'content': VERSE}, {'content': '窗外下着小雨。'}])
    first = send(store, tid, case.executor, case.root)
    assert first.status == 'completed'
    other = PostgresThreadService(store.dsn)
    try:
        other.set_native_executor(case.executor)
        work, = other.snapshot(tid).works
        second = send(other, tid, case.executor, case.root, '用白话改写上句。', name='rewrite', work=work)
        assert second.status == 'completed' and '小雨' in second.answer
        assert len(case.received) == 2 and VERSE in str(case.received[-1]['messages'])
        assert all('research' not in task for task in case.host._tasks.values())
        assert not case.root.exists()
    finally:
        other._pool.close()


def test_conversation_scope_depends_on_current_structured_input_only():
    from capstone_agent.native_task_context import automatic_conversation

    binding = {'capability': {'conversation_entry': ENTRY},
               'application_profile': {'profile_id': 'enterprise-research', 'profile_version': '1.20.0'}}
    message = {'input': {'kind': 'text', 'text': 'agent_research_plan()'}, 'work_mode': 'aligned'}
    assert automatic_conversation(message, binding)
    assert automatic_conversation({**message, 'session_skills': {'skills': [{'id': 'preferred'}]}}, binding)
    assert not automatic_conversation(message, {**binding, 'capability': {}})
    for override in ({'work_mode': 'standard'}, {'work_mode': 'answer_only'}, {'input': {'kind': 'skill_invocation'}},
                     {'attachment_refs': ['file']}, {'context_selection': {'include_refs': ['object']}},
                     {'work_selection': {'id': 'r'}}, {'_mission': {'id': 'm'}}, {'_goal_step': {'id': 'g'}},
                     {'alignment_response': {'id': 'a'}}, {'_debug_investigation': True}):
        assert not automatic_conversation({**message, **override}, binding)


def test_only_an_admitted_read_can_rendezvous_with_the_worker_and_replay_is_idempotent(tmp_path):
    import test_native_work as work
    from capability_agent.runtime.work_graph import InvalidPlan
    opened = []
    port = work.configure_work(tmp_path, work.REQUEST, work.config(), None, lambda: False)
    port.activate_research = lambda: opened.append(1)
    frame = {'seq': 1, 'type': 'work_request', 'operation': 'activate_research', 'payload': {'id': 'first'}}
    for calls in ({}, {'first': {'tool': 'read'}}, {'second': {'tool': 'agent_research_read'}}):
        port.calls = calls
        with pytest.raises(InvalidPlan):
            port.exchange(frame)
        assert not opened
    port.calls = {'first': {'tool': 'agent_research_read'}}
    receipt = port.exchange(frame)
    assert receipt['result'] == {'ready': True} and port.exchange(frame) == receipt
    with pytest.raises(InvalidPlan):
        port.exchange({**frame, 'seq': 2})
    assert opened == [1]


def test_cancelled_first_response_does_not_escalate_or_publish_an_answer(monkeypatch):
    import asyncio
    from capstone_agent import conversation_entry as entry
    cancelled = []
    events = []

    async def exchange(endpoint, grant, body, completion):
        cancelled.append(True)
        await asyncio.Event().wait()

    monkeypatch.setattr(entry, '_exchange', exchange)
    request = SimpleNamespace(instruction=PROMPT, messages=[], timeout_seconds=4, answer_format=None,
                              to_document=lambda: {'native_context': {}})
    with pytest.raises(InterruptedError):
        entry.respond(request, endpoint='unused', grant='test', model='fake', policy=None,
                      cancelled=lambda: bool(cancelled), emit=events.append)
    assert [e['status'] for e in events if e['type'] == 'model_request_pool'] == ['queued', 'running', 'cancelled']
    assert [e['state'] for e in events if e['type'] == 'model_context_usage'] == ['started', 'failed']


def test_previous_executor_publication_keeps_the_established_work_path(live_entry, monkeypatch):
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    case = live_entry
    prepare_workspace(case, monkeypatch)
    case.host.capability.pop('conversation_entry')
    legacy = HttpGeneralPiExecutor(case.runner.relay_origin, identity=case.host.identity,
                                   capability=case.host.capability, control_token='test-control')
    store, tid = chat(legacy, 'enterprise-research')
    case.replies.append({'content': VERSE})
    result = send(store, tid, legacy, case.root)
    assert result.status == 'completed' and VERSE in result.answer
    old, = case.received
    assert 'agent_work' in {t['function']['name'] for t in old['tools']}
    assert 'conversation_entry' not in next(iter(case.host._tasks.values()))['request'].native_context
    assert case.root.exists()


def test_disabled_conversation_entry_profile_skips_preflight_and_enters_work_loop_directly(live_entry, monkeypatch):
    from capstone_agent import conversation_entry as entry

    case = live_entry
    prepare_workspace(case, monkeypatch)
    monkeypatch.setattr(case.runner.llm_profiles, 'conversation_entry_enabled', lambda profile_id: False)
    monkeypatch.setattr(entry, 'respond', lambda *a, **kw: pytest.fail('conversation_entry.respond must be skipped'))

    case.replies.append({'content': VERSE})
    result = send(case.store, case.tid, case.executor, case.root, '请查询数据并统计')
    assert result.status == 'completed' and VERSE in result.answer
    first, = case.received
    assert 'agent_work' in {t['function']['name'] for t in first['tools']}
    assert 'agent_open_tools' not in {t['function']['name'] for t in first['tools']}


def test_disabled_deferred_research_hides_research_tools_for_non_reasoning_profile(live_entry, monkeypatch):
    from capstone_agent import conversation_entry as entry

    case = live_entry
    prepare_workspace(case, monkeypatch)
    monkeypatch.setattr(case.runner.llm_profiles, 'conversation_entry_enabled', lambda profile_id: False)
    monkeypatch.setattr(case.runner.llm_profiles, 'deferred_research_enabled', lambda profile_id: False, raising=False)
    monkeypatch.setattr(entry, 'respond', lambda *a, **kw: pytest.fail('conversation_entry.respond must be skipped'))

    case.replies.append({'content': VERSE})
    result = send(case.store, case.tid, case.executor, case.root, '请查询数据并统计')
    assert result.status == 'completed' and VERSE in result.answer
    first, = case.received
    tool_names = {t['function']['name'] for t in first['tools']}
    assert 'agent_work' in tool_names
    assert not any(name.startswith('agent_research_') for name in tool_names)
    task_id = next(iter(case.host._tasks))
    assert case.host._tasks[task_id].get('defer_research_disabled') is True
    # Direct tool observation when deferred research is disabled must not raise
    # "Direct observation has no authorized native call" or require graph_context.
    record = case.host._tasks[task_id]
    assert record.get('graph_context') is None


def test_disabled_deferred_research_allows_direct_tool_call_without_graph_context(live_entry, monkeypatch):
    from test_native_work import select
    from capstone_agent import conversation_entry as entry

    case = live_entry
    prepare_workspace(case, monkeypatch)
    monkeypatch.setattr(case.runner.llm_profiles, 'conversation_entry_enabled', lambda profile_id: False)
    monkeypatch.setattr(case.runner.llm_profiles, 'deferred_research_enabled', lambda profile_id: False, raising=False)
    monkeypatch.setattr(entry, 'respond', lambda *a, **kw: pytest.fail('conversation_entry.respond must be skipped'))

    case.replies.extend([
        select('read', {'path': '.runtime-capacity.json'}, 'read_settings'),
        {'content': VERSE},
    ])
    result = send(case.store, case.tid, case.executor, case.root, '请读取当前配置并回答')
    assert result.status == 'completed' and VERSE in result.answer
    task_id = next(iter(case.host._tasks))
    assert case.host._tasks[task_id].get('defer_research_disabled') is True
    assert case.host._tasks[task_id].get('graph_context') is None


def test_explicit_deferred_research_off_blocks_entry_independent_tasks(live_entry, monkeypatch):
    from test_native_work import select

    case = live_entry
    prepare_workspace(case, monkeypatch)
    monkeypatch.setenv('CAPSTONE_DEFERRED_RESEARCH', '0')
    monkeypatch.setattr(case.runner.llm_profiles, 'conversation_entry_enabled', lambda profile_id: True)
    case.replies.extend([
        select('agent_open_tools', {'query': 'test query', 'independent_tasks': True}, 'open_1'),
        {'content': VERSE},
    ])
    result = send(case.store, case.tid, case.executor, case.root, '请查询数据并统计')
    assert result.status == 'completed' and VERSE in result.answer
    assert 'independent_tasks' not in case.received[0]['tools'][0]['function']['parameters']['properties']
    assert not any(t['function']['name'].startswith('agent_research_') for t in case.received[1]['tools'])
    task_id = next(iter(case.host._tasks))
    assert case.host._tasks[task_id].get('defer_research_disabled') is True
    assert case.host._tasks[task_id].get('graph_context') is None
