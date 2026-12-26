import json
import sqlite3

import pytest
from test_thread_postgres import postgres_thread_service  # fixture for real cursor and admission checks

from capstone_agent.alignment_memory import (
    CARD_SCHEMA, SqliteAlignmentCardStore, checked_alignment_response, checked_card_candidate,
    checked_prior_request, recall_prior)
from capstone_agent.thread_input import InputRejected, validate_submission

BINDING = {'connection_id': 'conn-1', 'instance_id': 'inst-1'}
CHECKPOINT = 'acp_' + 'a' * 20


def response(**overrides):
    value = {'checkpoint_id': CHECKPOINT, 'decisions': [
        {'decision_id': 'scope', 'title': '归属口径', 'option_ids': ['dispatch'], 'option_labels': ['调度省网归属']}]}
    value.update(overrides)
    return value


def candidate(summary='查询某站归属', **overrides):
    value = {'schema': CARD_SCHEMA, 'intent_summary': summary,
             'decisions': [{'title': '归属口径', 'choice_labels': ['调度省网归属']}],
             'anchors': [{'label': '站', 'value': '千松坝站'}],
             'source': {'thread_id': 'thr_1', 'attempt_id': 'att_1', 'checkpoint_id': CHECKPOINT}}
    value.update(overrides)
    return value


def submit(**payload):
    return validate_submission({'text': 'hello', 'input': {'kind': 'text', 'text': 'hello'}, **payload},
                               mode='capstone', objects=[])


def test_standard_submission_has_no_alignment_keys():
    # Omitting work_mode on capstone text enters the verified aligned chain by default.
    default_result = submit()
    assert default_result['work_mode'] == 'aligned' and 'alignment_response' not in default_result
    # Explicit work_mode='standard' selects classic fallback without alignment keys.
    explicit_standard = submit(work_mode='standard')
    assert 'work_mode' not in explicit_standard and 'alignment_response' not in explicit_standard


def test_aligned_submission_and_response_are_validated():
    result = submit(work_mode='aligned', alignment_response=response(note='只看昨天', remember_card=True))
    assert result['work_mode'] == 'aligned'
    assert result['alignment_response']['note'] == '只看昨天'
    for payload in ({'work_mode': 'turbo'}, {'alignment_response': response()},
                    {'work_mode': 'standard', 'alignment_response': response()},
                    {'work_mode': 'aligned', 'alignment_response': response(checkpoint_id='bad')},
                    {'work_mode': 'aligned', 'alignment_response': {**response(), 'extra': 1}}):
        with pytest.raises(InputRejected):
            submit(**payload)


@pytest.mark.parametrize('bad', [
    response(decisions=[{'decision_id': 'Bad Id', 'title': 't', 'option_ids': ['a'], 'option_labels': ['a']}]),
    response(decisions=[{'decision_id': 'd', 'title': 't', 'option_ids': ['a', 'a'], 'option_labels': ['a', 'b']}]),
    response(decisions=[{'decision_id': 'd', 'title': 't', 'option_ids': ['a'], 'option_labels': ['a', 'b']}]),
    response(decisions=[response()['decisions'][0]] * 4),
    response(note='x' * 301),
    response(note='bad\x00note'),
    response(remember_card='yes'),
])
def test_alignment_response_rejects_malformed_documents(bad):
    with pytest.raises(ValueError):
        checked_alignment_response(bad)


def test_free_text_reply_has_no_decisions():
    assert checked_alignment_response(response(decisions=[], note='别查7天'))['decisions'] == []


def test_aligned_mode_reaches_the_claimed_submission():
    from test_thread_input import command, idle_service
    service = idle_service()
    receipt = service.submit_command(command(service, input={'kind': 'text', 'text': 'Use this method'},
        context_selection={'include_refs': [], 'exclude_refs': []}, work_mode='aligned'))
    assert receipt.status == 'accepted'
    assert service.claim_attempt('alignment', 30).submission['work_mode'] == 'aligned'


def test_card_candidate_validation():
    assert checked_card_candidate(candidate())['intent_summary'] == '查询某站归属'
    for bad in (candidate(schema='other'), candidate(summary=''), candidate(decisions=[]),
                candidate(anchors=[{'label': 'x', 'value': 'y'}] * 7), {**candidate(), 'extra': 1},
                candidate(source={'thread_id': 't', 'attempt_id': 'a', 'checkpoint_id': 'nope'})):
        with pytest.raises(ValueError):
            checked_card_candidate(bad)


def test_prior_request_validation():
    good = {'schema': 'capstone-alignment-prior-request/1', 'workspace': 'ws', 'binding': BINDING, 'query': '问题'}
    assert checked_prior_request(good)['query'] == '问题'
    scoped = {**good, 'catalog_revision': 'rev_a', 'source_instance': 'national-a'}
    assert checked_prior_request(scoped)['source_instance'] == 'national-a'
    for invalid in ({'source_instance': 42}, {'source_instance': 'x' * 129}, {'extra': 'x'},
                    {'data_catalog_revision': 'x' * 129}, {'schema_fingerprint': []}, {'catalog_revision': 7}):
        with pytest.raises(ValueError):
            checked_prior_request({**scoped, **invalid})
    with pytest.raises(ValueError):
        checked_prior_request({**good, 'schema': 'x'})


def test_no_active_source_match_cannot_recall_other_nodes():
    old = {'id': '1', 'kind': 'object_type', 'identity': ['old', '01'], 'label': '电网'}
    prior = recall_prior([old], [], [], '电网', source_instance='new')
    assert prior['snapshot']['nodes'] == []
    assert prior['prior_hits']['counts']['atlas'] == 0


def test_prior_matches_source_scoped_object_ids_and_preserves_source_parameter():
    obj = {'id': '1', 'kind': 'object', 'identity': ['live', '01', '001'], 'label': '东部电网'}
    recipe = {'id': 'r', 'source_instance': 'live', 'title': 'read', 'tool': 'demo', 'parameter_template': {
        'limit': 5, 'page': 1, 'wait': 2, 'mode': 'x', 'object_ids': ['001'],
        'metric_id': '101', 'data_source_id': 'source-A'}}
    recalled = recall_prior([obj], [], [], '东部电网出力', recipes=[recipe], source_instance='live')
    assert recalled['prior_hits']['counts']['recipes'] == 1
    assert 'data_source_id=source-A' in recalled['prior_text']
    hit = recalled['prior_hits']['experience'][0]
    assert hit['title'] == '量测取数配方' and '数据源 source-A' in hit['detail']
    other = recall_prior([obj], [], [], '东部电网出力', recipes=[recipe], source_instance='other')
    assert other['prior_hits']['counts']['recipes'] == 0


def test_card_store_save_list_delete_touch_evict_and_isolate(tmp_path):
    store = SqliteAlignmentCardStore(tmp_path / 'cards.sqlite3', max_cards=3)
    first = store.save('ws', BINDING, candidate('第一'))
    assert store.save('ws', BINDING, candidate('第一'))['card_id'] == first['card_id']
    assert len(store.list('ws', BINDING)) == 1
    store.touch('ws', BINDING, [first['card_id'], first['card_id']])
    assert store.list('ws', BINDING)[0]['hit_count'] == 1
    for name in ('第二', '第三', '第四'):
        store.save('ws', BINDING, candidate(name))
    cards = store.list('ws', BINDING)
    assert [card['intent_summary'] for card in cards] == ['第四', '第三', '第二']
    assert store.list('other', BINDING) == []
    assert store.list('ws', {**BINDING, 'instance_id': 'other'}) == []
    assert store.delete('ws', BINDING, cards[0]['card_id']) is True
    assert store.delete('ws', BINDING, cards[0]['card_id']) is False
    with sqlite3.connect(tmp_path / 'cards.sqlite3') as db:
        assert db.execute('SELECT count(*) FROM alignment_card').fetchone()[0] == 2


def nodes():
    return [
        {'id': 'n1', 'kind': 'object', 'identity': ['inst', 'substation', 'S001'], 'label': '千松坝站',
         'type_label': '变电站', 'attributes': {'voltage': '500kV'}, 'source_receipts': [{'tool': 'x'}]},
        {'id': 'n2', 'kind': 'object', 'identity': ['inst', 'substation', 'S002'], 'label': '千松坝候选站',
         'type_label': '变电站', 'candidate': True},
        {'id': 'n3', 'kind': 'metric', 'identity': ['inst', 'station', 'M1'], 'label': '有功功率', 'unit': 'MW'},
        {'id': 'n4', 'kind': 'object', 'identity': ['inst', 'line', 'L1'], 'label': '无关线路'},
    ]


def test_recall_matches_cjk_boosts_confirmed_nodes_and_adds_relations():
    edges = [{'source': 'n1', 'target': 'n3', 'kind': 'metric', 'relation': '含指标', 'field': 'MEAS_ID'}]
    cards = [{'card_id': 'card_x', 'intent_summary': '千松坝站归属口径', 'hit_count': 3,
              'decisions': [{'title': '归属口径', 'choice_labels': ['调度省网归属']}], 'anchors': []}]
    result = recall_prior(nodes(), edges, cards, '千松坝站的有功功率')
    lines = result['prior_text'].splitlines()
    assert lines[0].startswith('口径卡：千松坝站归属口径；选择：归属口径=调度省网归属')
    assert lines.index('对象：千松坝站（变电站 · id=S001）') < lines.index('对象：千松坝候选站（变电站 · id=S002）')
    assert '指标：有功功率（MW）' in lines
    assert '关系：千松坝站 —含指标→ 有功功率' in lines
    assert not any('无关线路' in line for line in lines)
    assert result['card_ids'] == ['card_x']
    assert all('source_receipts' not in node for node in result['snapshot']['nodes'])
    assert {node['id'] for node in result['snapshot']['nodes']} == {'n1', 'n2', 'n3', 'n4'}


def test_recall_without_match_is_empty_and_bytes_are_bounded():
    assert recall_prior(nodes(), [], [], '完全不相关 zzz')['prior_text'] == ''
    many = [{'id': f'n{i}', 'kind': 'object', 'identity': ['i', 't', str(i)], 'label': f'变电站{i}',
             'description': '说明' * 80} for i in range(400)]
    result = recall_prior(many, [], [], '变电站', prior_bytes=300, snapshot_bytes=4000)
    assert len(result['prior_text'].encode()) <= 300
    assert len(json.dumps(result['snapshot'], ensure_ascii=False).encode()) <= 4000
    assert len(recall_prior(many, [], [], '变电站')['snapshot']['nodes']) <= 200


def test_alignment_card_routes_are_thread_bound_and_validated(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent.grid_source_http import register_grid_source_routes

    class Service:
        def read_thread_gateway(self, thread):
            return {'connection_id': 'conn-1', 'instance_id': 'inst-1', 'locked': True}

    store = SqliteAlignmentCardStore(tmp_path / 'cards.sqlite3')
    app = FastAPI()

    @app.middleware('http')
    async def workspace(request, call_next):
        request.state.workspace_name = 'ws'
        return await call_next(request)

    register_grid_source_routes(app, executor_provider=lambda: None, authorize=lambda _: None,
                                thread_service=Service(), alignment_card_store=store)
    with TestClient(app) as client:
        assert client.get('/api/v1/threads/thr_1/alignment-cards').json() == {'cards': []}
        saved = client.post('/api/v1/threads/thr_1/alignment-cards', json=candidate())
        assert saved.status_code == 200
        card_id = saved.json()['card']['card_id']
        assert [card['card_id'] for card in client.get('/api/v1/threads/thr_1/alignment-cards').json()['cards']] == [card_id]
        # A card must come from the thread that saves it.
        wrong = candidate(source={'thread_id': 'thr_other', 'attempt_id': 'att_1', 'checkpoint_id': CHECKPOINT})
        assert client.post('/api/v1/threads/thr_1/alignment-cards', json=wrong).status_code == 400
        assert client.post('/api/v1/threads/thr_1/alignment-cards', json={'bad': 1}).status_code == 400
        assert client.delete(f'/api/v1/threads/thr_1/alignment-cards/{card_id}').status_code == 200
        assert client.delete(f'/api/v1/threads/thr_1/alignment-cards/{card_id}').status_code == 404
    bare = FastAPI()
    register_grid_source_routes(bare, executor_provider=lambda: None, authorize=lambda _: None, thread_service=Service())
    with TestClient(bare) as client:
        assert client.get('/api/v1/threads/thr_1/alignment-cards').status_code == 503


def test_map_store_all_items_is_scoped_and_read_only(tmp_path):
    from capstone_agent.gateway_discovery_map import GatewayMapStore
    store = GatewayMapStore(tmp_path / 'map.sqlite3')
    content = {'status': 'ok', 'data': {'name_match': 'exact', 'objects': [{'object_ref': {'source_instance': 'inst', 'object_type': 'substation', 'object_id': 'S001'}, 'name': '千松坝站', 'object_type_label': '变电站'}]}}
    receipt = {'tool': 'find', 'tool_call_id': 'c1', 'observed_at': '2026-12-08T00:00:00+00:00', 'output_sha256': 'x'}
    store.observe('ws', BINDING, content, receipt)
    nodes, edges = store.all_items('ws', BINDING)
    assert [node['label'] for node in nodes] == ['千松坝站'] and edges == []
    assert store.all_items('ws', {**BINDING, 'instance_id': 'other'}) == ([], [])
    assert store.page('ws', BINDING)['nodes'] == nodes


@pytest.mark.parametrize('postgres', [False, True])
def test_only_an_explicit_current_choice_can_resume_once(request, postgres):
    from dataclasses import replace
    from hashlib import sha256
    from capstone_agent.thread_service import InMemoryThreadService
    from test_enterprise_normal_chat import native_executor
    from test_thread_postgres import _snapshot
    from test_thread_work_execution import command
    if postgres:
        store, tid = request.getfixturevalue('postgres_thread_service')
    else:
        tid = 'thr_alignment'
    snapshot = replace(_snapshot(tid), active_model_context=None, active_grid_page_id=None, minimum_protocol_version=2)
    if postgres:
        store.create_thread(snapshot)
    else:
        store = InMemoryThreadService(snapshot)
    store.set_native_executor(native_executor())
    accepted = store.submit_command(command(store, tid, 'send_message', 'aligned_start',
        payload={'text': '核对两个口径有何差别', 'work_mode': 'aligned'}))
    assert accepted.status == 'accepted'
    claim = store.claim_attempt('native', 30)
    assert claim and claim.submission['work_mode'] == 'aligned'
    source = claim.attempt.attempt_id
    card = {'schema': 'capstone-alignment-checkpoint/2', 'source_attempt_id': source, 'reason': 'ambiguity',
            'summary': '需要确认调度与行政归属的不同范围。', 'confirmed_anchors': [], 'remember_default': False,
            'decisions': [{'id': 'scope', 'title': '归属口径', 'multi_select': False, 'recommended': [],
                'options': [{'id': 'dispatch', 'label': '调度省网归属'}, {'id': 'admin', 'label': '行政省份归属'}]}]}
    stamp = json.dumps(['task', 'call', card], ensure_ascii=False, separators=(',', ':')).encode()
    key = 'acp_' + sha256(stamp).hexdigest()[:20]
    card['checkpoint_id'] = key
    answer = '确认\n\n```capstone-alignment-checkpoint\n' + json.dumps(card, ensure_ascii=False) + '\n```'
    store.append_runtime_event(claim, event_type='runtime_event', visibility='public', payload={
        'native_type': 'tool_execution_end', 'task_id': 'task', 'tool_name': 'agent_align_checkpoint',
        'tool_call_id': 'call', 'is_error': False})
    store.finish_attempt(claim, phase='completed', payload={'answer': answer})
    events = store.read_events(tid, 0).events
    assert next(e.payload for e in events if e.event_type == 'attempt_completed')['alignment_checkpoint_id'] == key

    def reply(name, selected, *, parent=source):
        work = store.snapshot(tid).works[0]
        return command(store, tid, 'send_message', name, work_id=work['work_id'], revision=work['revision'],
                       payload={'text': '按调度口径继续', 'work_mode': 'aligned', 'alignment_response': selected,
                                **({'source_attempt_id': parent} if parent else {})})

    chosen = response(checkpoint_id=key)
    row = chosen['decisions'][0]
    for i, change in enumerate(({'option_ids': ['invented']}, {'option_labels': ['行政省份归属']},
                                 {'decision_id': 'other'}, {'title': '不同问题'},
                                 {'option_ids': ['dispatch', 'admin'], 'option_labels': ['调度省网归属', '行政省份归属']})):
        bad = {**chosen, 'decisions': [{**row, **change}]}
        assert store.submit_command(reply('mismatch'+str(i), bad)).status == 'rejected'
    assert store.submit_command(reply('no_parent', chosen, parent=None)).status == 'rejected'
    assert store.submit_command(reply('wrong_question', response())).status == 'rejected'
    assert store.snapshot(tid).current_attempt is None
    valid = reply('explicit', chosen)
    admitted = store.submit_command(valid)
    assert admitted.status == 'accepted', admitted
    assert store.submit_command(valid) == admitted
    receipts = [e.payload['alignment_choice'] for e in store.read_events(tid, 0).events
                if e.event_type == 'command_accepted' and 'alignment_choice' in e.payload]
    assert receipts == [{'source_attempt_id': source, 'checkpoint_id': key,
                         'decisions': [{'decision_id': 'scope', 'option_ids': ['dispatch']}]}]
    next_claim = store.claim_attempt('native', 30)
    assert next_claim and next_claim.submission['alignment_response'] == chosen
    store.finish_attempt(next_claim, phase='completed', payload={'answer': '已核对。'})
    assert store.submit_command(reply('repeat_with_new_identity', chosen)).status == 'rejected'
    assert store.snapshot(tid).current_attempt is None


@pytest.mark.parametrize('value', [response(decisions=[]), response(decisions=[], note='说明', remember_card=True),
                                   response(decisions=response()['decisions'] * 2)])
def test_no_empty_duplicate_or_implicitly_remembered_choice(value):
    with pytest.raises(ValueError):
        checked_alignment_response(value)
