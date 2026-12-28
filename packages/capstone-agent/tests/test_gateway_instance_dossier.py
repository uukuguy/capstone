"""Focused unit tests for per-instance gateway dossier & all-mode prior recall."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from capstone_agent.alignment_memory import recall_prior
from capstone_agent.gateway_instance_dossier import (
    PROPOSAL_SCHEMA,
    SqliteGatewayDossierStore,
    build_slice_view_proposal,
    extract_dossier_observations,
)
from capstone_agent.general_pi_server import _configure_alignment, _configure_gateway_knowledge
from capstone_agent.thread_management import gateway_summary, thread_descriptor
from capstone_agent.thread_protocol import ThreadSnapshot


def _anhui_receipt(sha: str = 'sha256:aaa111', observed_at: str = '2026-12-19T20:20:00Z') -> dict:
    return {
        'tool': 'query_measurement_series',
        'tool_call_id': f'call_{sha[-6:]}',
        'observed_at': observed_at,
        'output_sha256': sha,
    }


def _anhui_content() -> dict:
    return {
        'status': 'ok',
        'data': {
            'object': {
                'object_ref': {'object_type': 'pwrgrid', 'object_id': '0101340000'},
                'name': '安徽电网',
            },
            'datasource_id': '0021340000',
            'method': 'PwrgridConMeasure',
            'sample_seconds': 60,
            'series': [
                {
                    'measurement_id': '16012001',
                    'name': '调度口径风电有功功率',
                    'unit': 'unknown',
                    'source_table': 'SG_CON_PWRGRID_B',
                },
                {
                    'measurement_id': '51032001',
                    'name': '含低压分布式口径发受电有功功率',
                    'unit': 'unknown',
                    'source_table': 'SG_DEV_GENERATOR_B',
                    'matched_by': 'object_type_match',
                    'catalog_table_mismatch': True,
                },
            ],
        },
        'provenance': {
            'catalog_revision': 'rev_20261219_01',
            'semantic_notes': {
                'sample_seconds': 60,
                'window_semantics': 'left_closed_right_open',
                'timezone': 'Asia/Shanghai',
                'unit_convention': {'declared': None, 'domain_default': 'MW', 'basis': 'industry_convention'},
            },
        },
    }


def test_dossier_extracts_recipe_and_quirks_and_increments_hits(tmp_path: Path) -> None:
    store = SqliteGatewayDossierStore(tmp_path / 'dossier.sqlite3')
    binding = {'connection_id': 'conn_dky3', 'instance_id': 'inst_dky3'}
    call_trace = {
        'tool_name': 'query_measurement_series',
        'catalog_revision': 'rev_20261219_01',
        'arguments': {
            'object_id': '0101340000',
            'datasource_id': '0021340000',
            'method': 'PwrgridConMeasure',
            'start_time': '2026-12-01T00:00:00+08:00',
            'end_time': '2026-12-02T00:00:00+08:00',
        },
    }

    written1 = store.observe('enterprise', binding, _anhui_content(), _anhui_receipt('sha256:aaa111'),
                             call_trace=call_trace, catalog_revision='rev_20261219_01', thread_id='thr_1')
    assert written1 >= 4

    # Different date window, different receipt -> same recipe id, hit_count increments to 2
    call_trace2 = {
        **call_trace,
        'arguments': {**call_trace['arguments'], 'start_time': '2026-12-02T00:00:00+08:00'},
    }
    store.observe('enterprise', binding, _anhui_content(), _anhui_receipt('sha256:bbb222'),
                  call_trace=call_trace2, catalog_revision='rev_20261219_01', thread_id='thr_2')

    listed = store.list_items('enterprise', binding, current_catalog_revision='rev_20261219_01')
    assert len(listed['recipes']) == 1
    recipe = listed['recipes'][0]
    assert recipe['hit_count'] == 2
    assert recipe['status'] == 'active'
    assert 'start_time' not in recipe['parameter_template']
    assert 'end_time' not in recipe['parameter_template']
    assert recipe['parameter_template']['datasource_id'] == '0021340000'
    assert recipe['parameter_template']['method'] == 'PwrgridConMeasure'

    quirk_types = {q['quirk_type'] for q in listed['quirks']}
    assert {'table_mismatch', 'unit_convention', 'time_grain'} <= quirk_types

    # When gateway catalog revision advances, items reconcile as needs_revalidation
    stale_listed = store.list_items('enterprise', binding, current_catalog_revision='rev_20261220_99')
    assert stale_listed['recipes'][0]['status'] == 'needs_revalidation'
    assert stale_listed['recipes'][0]['revision_mismatch'] is True


def test_revalidation_required_marks_matching_recipes_stale(tmp_path: Path) -> None:
    store = SqliteGatewayDossierStore(tmp_path / 'dossier.sqlite3')
    binding = {'connection_id': 'conn_dky3', 'instance_id': 'inst_dky3'}
    store.observe(
        'enterprise', binding, _anhui_content(), _anhui_receipt('sha256:aaa111'),
        call_trace={'tool_name': 'query_measurement_series', 'arguments': {'object_id': '0101340000'}},
        catalog_revision='rev_1',
    )
    err_content = {'status': 'error', 'code': 'revalidation_required', 'message': 'SG_CON_PWRGRID_B column changed'}
    store.observe(
        'enterprise', binding, err_content, _anhui_receipt('sha256:err999'),
        call_trace={'tool_name': 'query_measurement_series', 'arguments': {}},
        catalog_revision='rev_1',
    )
    listed = store.list_items('enterprise', binding, current_catalog_revision='rev_1')
    assert listed['recipes'][0]['status'] == 'needs_revalidation'
    assert any(q['quirk_type'] == 'pitfall' and 'revalidation_required' in q['summary'] for q in listed['quirks'])


def test_recall_prior_includes_recipes_quirks_and_proposal(tmp_path: Path) -> None:
    store = SqliteGatewayDossierStore(tmp_path / 'dossier.sqlite3')
    binding = {'connection_id': 'conn_dky3', 'instance_id': 'inst_dky3'}
    store.observe(
        'enterprise', binding, _anhui_content(), _anhui_receipt('sha256:aaa111'),
        call_trace={'tool_name': 'query_measurement_series', 'arguments': {'object_id': '0101340000'}},
        catalog_revision='rev_1',
    )
    listed = store.list_items('enterprise', binding, current_catalog_revision='rev_1')
    recalled = recall_prior(
        [{'id': 'ot_1', 'kind': 'object_type', 'identity': ['inst', 'pwrgrid'], 'label': '电网', 'source_table': 'SG_CON_PWRGRID_B'}],
        [], [], '计算安徽电网新能源渗透率', recipes=listed['recipes'], quirks=listed['quirks'],
    )
    assert '【本空间已验证经验】' in recalled['prior_text']
    assert '【国调 Atlas 目录底座】' in recalled['prior_text']
    assert 'SG_CON_PWRGRID_B' in recalled['prior_text']
    assert '已验证配方' in recalled['prior_text']
    assert '0101340000' in recalled['prior_text']
    assert '51032001' in recalled['prior_text']
    assert len(recalled['snapshot']['recipes']) == 1
    assert len(recalled['snapshot']['quirks']) >= 2

    proposal = build_slice_view_proposal('enterprise', binding, listed['recipes'][0], listed['quirks'])
    assert proposal['schema'] == PROPOSAL_SCHEMA
    assert proposal['recipe']['tool'] == 'query_measurement_series'
    assert len(proposal['related_quirks']) >= 1


def test_standard_mode_gets_gateway_knowledge_without_checkpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv('CAPSTONE_PRESENTATION_API_ORIGIN', raising=False)
    monkeypatch.delenv('CAPSTONE_OPERATOR_TOKEN', raising=False)
    receipts = tmp_path / 'receipts'
    receipts.mkdir(parents=True)
    binding = {'connection_id': 'conn_dky3', 'instance_id': 'inst_dky3', 'catalog_revision': 'rev_1'}
    SqliteGatewayDossierStore(receipts / 'gateway-dossier.sqlite3').observe(
        'enterprise', binding, _anhui_content(), _anhui_receipt('sha256:aaa111'),
        call_trace={'tool_name': 'query_measurement_series', 'arguments': {'object_id': '0101340000'}},
        catalog_revision='rev_1',
    )
    request = SimpleNamespace(
        managed_workspace='enterprise',
        instruction='查安徽电网风电出力',
        native_context={'work_mode': 'standard'},
        parent_attempt_id='att_1',
    )
    sdk_config = {
        'applicationPolicy': {'allowed_tools': ['query_measurement_series']},
        'input': {'text': '查安徽电网风电出力'},
        'contextFiles': [],
    }
    _configure_gateway_knowledge(tmp_path, request, sdk_config, binding)
    _configure_alignment(request, sdk_config)

    # Standard mode receives advisory gatewayKnowledge + agent_workspace_memory, NOT agent_align_checkpoint
    assert 'gatewayKnowledge' in sdk_config
    assert '0101340000' in sdk_config['gatewayKnowledge']['prior']
    assert 'agent_workspace_memory' in sdk_config['applicationPolicy']['allowed_tools']
    assert 'agent_align_checkpoint' not in sdk_config['applicationPolicy']['allowed_tools']
    assert 'alignment' not in sdk_config
    assert any(f['path'] == 'gateway-instance-knowledge' for f in sdk_config['contextFiles'])


def test_thread_descriptor_projects_gateway_summary() -> None:
    snap = SimpleNamespace(
        thread_id='thr_abc',
        active_model_context=None,
        last_event_seq=0,
        session_title=None,
        session_type=None,
        minimum_protocol_version=2,
    )
    desc = thread_descriptor(
        snap,
        created_at='2026-12-20T00:00:00Z',
        archived=False,
        gateway_binding={
            'connection_id': 'conn_1',
            'instance_id': 'inst_1',
            'locked': True,
            'identity': {'instance_name': '三区试用网关'},
        },
    )
    assert desc['gateway_summary'] == {
        'connection_id': 'conn_1',
        'instance_id': 'inst_1',
        'instance_name': '三区试用网关',
        'locked': True,
    }
    assert gateway_summary(None) is None


def test_automatic_gateway_handshake_refreshes_by_revision_without_copying_workspaces(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent import grid_source_http as routes

    clock = [100.]
    monkeypatch.setattr(routes, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    profile = dict(schema='gateway-instance-profile/1', instance_id='i', source_instance='s', catalog_revision='a')
    facts = dict(schema='gateway-directory-facts/1', source_instance='s', catalog_revision='a',
                 object_types=[dict(object_type='01', label='电网')])
    reads, writes = [], []

    def read(binding, op, _):
        assert binding == {'connection_id': 'c', 'instance_id': 'i'}
        reads.append(op)
        return dict(profile if op == 'instance_profile' else facts)

    entries = [dict(id='bad', status='disconnected'), dict(id='c', status='connected', identity=dict(instance_id='i'))]
    executor = SimpleNamespace(gateway_connections=lambda: dict(entries=entries), session_grid_source=read)
    store = SimpleNamespace(all_items=lambda *a, **kw: ([dict(kind='object_type', identity=['s', 'old'])], []),
                            observe=lambda ws, b, c, r: writes.append((ws, r['output_sha256'])))
    app = FastAPI()
    warm, seed = routes.register_grid_source_routes(app, executor_provider=lambda: executor,
        authorize=lambda request: setattr(request.state, 'workspace_name', 'one'), gateway_map_store=store)
    assert warm() == 1 and not writes
    binding = dict(connection_id='c', instance_id='i')
    seed('two', binding, 's')
    seed('other', binding, 'wrong')
    seed('changed', binding, 's', data_catalog_revision='new')
    seed('wrong-schema', binding, 's', schema_fingerprint='unexpected')
    client = TestClient(app)
    def dossier():
        return client.get('/api/v1/gateway-knowledge/dossier?connection_id=c&instance_id=i').json()
    initial = dossier()
    assert initial['initialization']['status'] == 'ready'
    assert dossier()['initialization'] == initial['initialization']
    assert reads == ['instance_profile', 'directory_facts']
    assert [w[0] for w in writes] == ['two', 'one']
    clock[0] += 65
    profile['catalog_revision'] = 'b'
    assert warm() == 0
    assert dossier()['initialization']['status'] == 'unavailable' and len(writes) == 2
    facts['catalog_revision'] = 'b'
    clock[0] += 65
    assert warm() == 1
    assert dossier()['initialization']['digest'] != initial['initialization']['digest']
    assert len(writes) == 3
    clock[0] += 65
    profile['instance_id'] = 'wrong'
    assert warm() == 0 and dossier()['initialization']['status'] == 'unavailable'
    assert len(writes) == 3


def test_dossier_separates_current_directory_from_workspace_discoveries():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent.grid_source_http import register_grid_source_routes

    profile = dict(schema='gateway-instance-profile/1', source_instance='live', catalog_revision='r2')
    directory = dict(schema='gateway-directory-facts/1', source_instance='live', catalog_revision='r2',
                     object_types=[dict(object_type='01', label='电网'), dict(object_type='02', label='电厂')])
    nodes = [
        dict(id='one', kind='object_type', identity=['live', '01'], label='旧名称'),
        dict(id='extra', kind='object_type', identity=['live', '03'], label='额外发现'),
        dict(id='obj', kind='object', identity=['live', '01', 'a'], label='甲'),
        dict(id='offline', kind='object_type', identity=['offline', '04'], label='离线'),
    ]

    def read(facts, rows):
        app = FastAPI()
        executor = SimpleNamespace(session_grid_source=lambda b, op, args:
                                   profile if op == 'instance_profile' else facts)
        register_grid_source_routes(
            app, executor_provider=lambda: executor,
            authorize=lambda request: setattr(request.state, 'workspace_name', 'ws'),
            gateway_map_store=SimpleNamespace(all_items=lambda *a, **kw: (rows, [])))
        return TestClient(app).get('/api/v1/gateway-knowledge/dossier?connection_id=c&instance_id=i').json()['atlas']

    atlas = read(directory, nodes)
    assert atlas['total_object_types'] == 2
    assert atlas['explored_object_types'] == 1
    assert {d['object_type']: d['label'] for d in atlas['object_types']} == {'01': '电网', '02': '电厂'}
    assert atlas['workspace_only_count'] == 1
    assert [d['object_type'] for d in atlas['workspace_only_types']] == ['03']
    assert read(directory, nodes[-1:])['total_object_types'] == 2
    for bad in ({}, {**directory, 'source_instance': 'offline'}, {**directory, 'catalog_revision': 'r1'}):
        fallback = read(bad, nodes)
        assert fallback['directory_available'] is False
        assert fallback['total_object_types'] == 0
        assert fallback['workspace_only_count'] == 2


def test_gateway_knowledge_dossier_http_routes(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent.alignment_memory import SqliteAlignmentCardStore
    from capstone_agent.gateway_discovery_map import GatewayMapStore
    from capstone_agent.grid_source_http import register_grid_source_routes

    app = FastAPI()
    map_store = GatewayMapStore(tmp_path / 'map.sqlite3')
    card_store = SqliteAlignmentCardStore(tmp_path / 'cards.sqlite3')
    dossier_store = SqliteGatewayDossierStore(tmp_path / 'dossier.sqlite3')

    binding = {'connection_id': 'conn_dky3', 'instance_id': 'inst_dky3'}
    dossier_store.observe(
        'enterprise', binding, _anhui_content(), _anhui_receipt('sha256:aaa111'),
        call_trace={'tool_name': 'query_measurement_series', 'arguments': {'object_id': '0101340000'}},
        catalog_revision='rev_20261219_01',
    )

    def _auth(request):
        request.state.workspace_name = 'enterprise'

    register_grid_source_routes(
        app,
        executor_provider=lambda: SimpleNamespace(),
        authorize=_auth,
        authorize_knowledge=_auth,
        gateway_map_store=map_store,
        alignment_card_store=card_store,
        gateway_dossier_store=dossier_store,
    )
    client = TestClient(app)
    qs = 'connection_id=conn_dky3&instance_id=inst_dky3&catalog_revision=rev_20261219_01'

    res_sum = client.get(f'/api/v1/gateway-knowledge/summary?{qs}')
    assert res_sum.status_code == 200
    assert res_sum.json()['counts']['recipes'] == 1
    assert res_sum.json()['counts']['quirks'] >= 2

    res_dos = client.get(f'/api/v1/gateway-knowledge/dossier?{qs}')
    assert res_dos.status_code == 200
    body = res_dos.json()
    assert body['schema'] == 'capstone-gateway-dossier/1'
    recipe_id = body['recipes'][0]['id']

    res_patch = client.patch(
        f'/api/v1/gateway-knowledge/dossier/recipe/{recipe_id}?{qs}',
        json={'pinned': True, 'user_note': '国调常用渗透率模板'},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()['item']['pinned'] is True
    assert res_patch.json()['item']['user_note'] == '国调常用渗透率模板'

    res_prop = client.post(f'/api/v1/gateway-knowledge/dossier/recipe/{recipe_id}/proposal?{qs}')
    assert res_prop.status_code == 200
    assert res_prop.json()['schema'] == PROPOSAL_SCHEMA

    res_del = client.delete(f'/api/v1/gateway-knowledge/dossier/recipe/{recipe_id}?{qs}')
    assert res_del.status_code == 200
    assert res_del.json() == {'deleted': recipe_id}


def test_discovery_list_tools_are_not_saved_as_recipes() -> None:
    extracted = extract_dossier_observations(
        {'status': 'ok', 'data': {'objects': [{'object_ref': {'object_type': 'pwrgrid', 'object_id': '1'}}]}},
        {'tool': 'list_objects', 'observed_at': '2026-12-20T00:00:00Z'},
        call_trace={'tool_name': 'list_objects', 'arguments': {}},
    )
    assert extracted['recipes'] == []


def test_recall_prior_deduplicates_atlas_nodes_and_projects_structured_prior_hits() -> None:
    from capstone_agent.alignment_memory import recall_prior
    from capstone_agent.reader_update import ReaderProjection, ReaderUpdates, checked_update

    # Duplicate nodes from two source_instances (catalog vs sg_datacenter)
    nodes = [
        {'id': 'n1', 'kind': 'object', 'label': '安徽电网', 'type_label': '电网',
         'identity': ['object', 'pwrgrid', '0101340000']},
        {'id': 'n2', 'kind': 'object', 'label': '安徽电网', 'type_label': '电网',
         'identity': ['object', 'pwrgrid', '0101340000']},
        {'id': 'm1', 'kind': 'metric', 'label': '调度口径风电有功功率', 'source_table': 'SG_CON_PWRGRID_B',
         'identity': ['metric', 'pwrgrid', '16012001']},
        {'id': 'm2', 'kind': 'metric', 'label': '调度口径风电有功功率', 'unit': 'MW',
         'source_table': 'SG_DATACENTER.SG_SYS_MEAS_B',
         'identity': ['metric', 'pwrgrid', '16012001']},
    ]
    recipes = [{
        'id': 'rec_anhui_1',
        'title': '安徽电网新能源出力查询',
        'tool': 'query_object_measure_series',
        'entity_anchors': [{'label': '安徽电网', 'object_id': '0101340000', 'object_type': 'pwrgrid'}],
        'metric_bindings': [{'measurement_id': '16012001', 'label': '调度口径风电有功功率'}],
        'parameter_template': {'sample_grain': '1m'},
        'hit_count': 3,
        'status': 'active',
        'pinned': False,
    }]
    quirks = [{
        'id': 'qrk_unit_1',
        'quirk_type': 'unit_unknown',
        'target': '16012001',
        'title': '单位未显式返回',
        'summary': '16012001 源端未显式返回 unit，行业常规为 MW',
        'tool': 'query_object_measure_series',
        'status': 'active',
    }]

    res = recall_prior(nodes, [], [], '查询安徽电网调度口径风电有功功率', recipes=recipes, quirks=quirks)
    assert res['prior_text'].count('对象：安徽电网（电网 · id=0101340000）') == 1
    assert res['prior_text'].count('指标：调度口径风电有功功率') == 1
    hits = res['prior_hits']
    assert hits['counts'] == {'recipes': 1, 'cards': 0, 'quirks': 1, 'atlas': 2}
    assert len(hits['experience']) == 2
    assert hits['experience'][0]['kind'] == 'recipe'
    assert hits['experience'][0]['hit_count'] == 3
    assert len(hits['atlas']) == 2
    assert hits['atlas'][0]['kind'] == 'object'
    assert hits['atlas'][1]['kind'] == 'metric'
    assert 'MW' in hits['atlas'][1]['detail'] and 'SG_CON_PWRGRID_B' in hits['atlas'][1]['detail']

    query = '查询安徽电网调度口径风电有功功率'
    notes = ReaderUpdates('task_1', 'att_1', query, 1)
    notes.prior_loaded(hits, gateway_label='本机联调', through=1)
    drained = notes.drain()
    assert len(drained) == 1
    raw_update = drained[0]['reader_update']
    assert raw_update['kind'] == 'prior'
    assert checked_update(raw_update, task='task_1', attempt='att_1', revision=1,
                          instruction_id='task_1', source=query) == raw_update

    proj = ReaderProjection('thr_1', 'att_1', 'task_1', query)
    projected = proj.project(raw_update)
    assert projected is not None
    assert projected['kind'] == 'prior'
    assert projected['author'] == 'host'
    assert '载入实例先验（本机联调）' in projected['text']
    assert '1 条配方' in projected['text']
    assert '2 项 Atlas 锚点' in projected['text']
    assert projected['prior']['gateway'] == '本机联调'
    assert len(projected['prior']['experience']) == 2
    assert len(projected['prior']['atlas']) == 2

    # Malformed XSS payload is rejected strictly by checked_update
    bad = {**raw_update, 'prior': {**raw_update['prior'], 'gateway': '<script>x</script>'}}
    assert checked_update(bad, task='task_1', attempt='att_1', revision=1,
                          instruction_id='task_1', source=query) is None


def test_instance_profile_normalization_and_grid_industry_default_units() -> None:
    from capstone_agent.gateway_instance_dossier import INSTANCE_PROFILE_SCHEMA, normalize_instance_profile

    profile = normalize_instance_profile({
        'schema': INSTANCE_PROFILE_SCHEMA,
        'instance_id': 'sg-dky3-trial',
        'instance_name': '三区试用网关',
        'active_source': 'epri-national-dispatch-bus',
        'catalog_revision': 'rev_20261220_01',
        'data_source_summary': '国调历史库只读接入（SG-D5000）',
        'time_coverage': {
            'earliest': '2025-01-01T00:00:00+08:00',
            'latest': '2026-12-20T00:00:00+08:00',
            'default_timezone': 'Asia/Shanghai',
            'window_semantics': 'left_closed_right_open',
            'common_sample_seconds': [60, 900, 3600],
        },
        'unit_conventions': [
            {'domain': 'active_power', 'default_unit': 'MW', 'note': '国调有功功率业内缺省'},
            {'domain': 'voltage', 'default_unit': 'kV'},
        ],
        'verified_view_summary': {
            'total_views': 3,
            'coverage_by_entity': [{'entity_type': 'substation', 'count': 2, 'capabilities': ['双口径归属']}],
        },
    })
    assert profile is not None
    assert profile['active_source'] == 'epri-national-dispatch-bus'
    assert profile['time_coverage']['common_sample_seconds'] == [60, 900, 3600]
    assert len(profile['unit_conventions']) == 2
    assert profile['verified_view_summary']['total_views'] == 3
    assert normalize_instance_profile({'schema': 'wrong/1'}) is None

    # When provenance.semantic_notes supplies grid_industry_default, no noisy unit_unknown quirk is emitted
    extracted = extract_dossier_observations(
        {
            'status': 'ok',
            'data': {
                'object_ref': {'object_type': 'pwrgrid', 'object_id': '0101340000', 'label': '安徽电网'},
                'series': [
                    {'measurement_id': '16012001', 'label': '调度口径风电有功功率', 'unit': 'unknown', 'points': [[1, 100.0]]},
                ],
            },
            'provenance': {
                'catalog_revision': 'rev_20261220_01',
                'semantic_notes': {
                    'unit_convention': {'declared': None, 'domain_default': 'MW', 'basis': 'grid_industry_default'},
                },
            },
        },
        {'tool': 'query_object_measure_series', 'observed_at': '2026-12-20T04:00:00Z'},
        call_trace={'tool_name': 'query_object_measure_series', 'arguments': {}},
    )
    unit_quirks = [q for q in extracted['quirks'] if q['quirk_type'] == 'unit_convention']
    assert len(unit_quirks) == 1
    assert '国调业内缺省' in unit_quirks[0]['summary']
    assert 'unknown' not in unit_quirks[0]['summary']

    from capstone_agent.alignment_memory import recall_prior
    from capstone_agent.gateway_instance_dossier import format_instance_profile_prior

    l0 = format_instance_profile_prior(profile)
    assert 'epri-national-dispatch-bus' in l0
    assert '2025-01-01~2026-12-20' in l0
    assert 'active_power=MW' in l0

    # Single-source isolation filters out legacy SQLite/catalog ghosts when active source_instance has nodes
    mixed_nodes = [
        {'id': 'legacy_1', 'kind': 'metric', 'label': '含低压分布式口径光伏有功功率', 'unit': 'MW',
         'source_table': 'SG_DATACENTER.SG_SYS_MEAS_B', 'identity': ['sg_datacenter', 'pwrgrid', '51112001']},
        {'id': 'r32_1', 'kind': 'metric', 'label': '含低压分布式口径光伏有功功率', 'unit': 'MW',
         'source_table': 'SG_CON_PWRGRID_B', 'identity': ['src_r32_hash', 'pwrgrid', '51112001']},
    ]
    scoped = recall_prior(mixed_nodes, [], [], '光伏有功功率', recipes=[], quirks=[], source_instance='src_r32_hash')
    assert 'SG_CON_PWRGRID_B' in scoped['prior_text']
    assert 'SG_SYS_MEAS_B' not in scoped['prior_text']
    assert len(scoped['prior_hits']['atlas']) == 1


def test_metadata_resource_requires_one_bounded_response_for_the_bound_instance():
    import asyncio
    from contextlib import asynccontextmanager
    import json
    from capstone_agent.gateway_instance_dossier import INSTANCE_PROFILE_RESOURCE, MAX_PROFILE_BYTES
    from capstone_agent.gateway_metadata import read_metadata

    profile = dict(schema="gateway-instance-profile/1", instance_id="i", source_instance="s")
    live = {"instance_id": "i"}
    results = [SimpleNamespace(uri=INSTANCE_PROFILE_RESOURCE, text=json.dumps(profile))]
    calls = []

    async def read(uri):
        calls.append(str(uri))
        return SimpleNamespace(contents=results)

    @asynccontextmanager
    async def connect():
        yield SimpleNamespace(instance_identity=live, session=SimpleNamespace(read_resource=read))

    access = SimpleNamespace(client=SimpleNamespace(connect=connect))
    assert asyncio.run(read_metadata(access, "i")) == profile
    assert asyncio.run(read_metadata(access, "other")) == {}
    assert calls == [INSTANCE_PROFILE_RESOURCE]
    assert asyncio.run(read_metadata(access, "i", directory=True)) == {}
    results.append(results[0])
    assert asyncio.run(read_metadata(access, "i")) == {}
    results.pop()
    results[0].uri = "gateway://unrelated/v1"
    assert asyncio.run(read_metadata(access, "i")) == {}
    results[0].uri = INSTANCE_PROFILE_RESOURCE
    for invalid in (dict(profile, instance_id="another"), dict(profile, instance_id=" i"),
                    dict(profile, source_instance=" s"), dict(profile, schema_fingerprint=None),
                    dict(profile, catalog_revision=17), dict(profile, provider_id="a\nb"),
                    dict(profile, description="x" * MAX_PROFILE_BYTES)):
        results[0].text = json.dumps(invalid)
        assert asyncio.run(read_metadata(access, "i")) == {}
    results[0].text = '{"instance_id":"other",' + json.dumps(profile)[1:]
    assert asyncio.run(read_metadata(access, "i")) == {}
    assert asyncio.run(read_metadata(SimpleNamespace(), "i")) is None


def test_automatic_recall_excludes_other_sources_stale_or_unverified_experience_even_if_pinned(tmp_path):
    from capstone_agent.gateway_instance_dossier import experience_scope

    binding = {"connection_id": "conn", "instance_id": "same"}
    store = SqliteGatewayDossierStore(tmp_path / "dossier.sqlite3")
    scope = dict(source_instance="alpha", catalog_revision="data-v1", schema_fingerprint="schema-a")

    def observe(origin):
        content = _anhui_content()
        content["provenance"].update(origin)
        store.observe("ws", binding, content, _anhui_receipt("sha256:" + origin["source_instance"]),
                      call_trace={"tool_name": "query_measurement_series", "arguments": {"object_id": "0101340000"}},
                      catalog_revision="tool-v1")

    observe(scope)
    observe(dict(scope, source_instance="beta"))
    listed = store.list_items("ws", binding, current_catalog_revision="tool-v1")
    assert len(listed["recipes"]) == 2 and all(r["hit_count"] == 1 for r in listed["recipes"])
    assert {r["source_instance"] for r in listed["recipes"]} == {"alpha", "beta"}
    assert all(r["catalog_revision"] == "tool-v1" and r["data_catalog_revision"] == "data-v1"
               for r in listed["recipes"])
    for items in (listed["recipes"], listed["quirks"]):
        for item in items:
            item["pinned"] = True

    def recall(info):
        return recall_prior([], [], [], "安徽电网", recipes=listed["recipes"], quirks=listed["quirks"],
                            **experience_scope(info))

    current = recall(scope)
    assert len(current["snapshot"]["recipes"]) == 1
    assert current["snapshot"]["quirks"]
    for bad in (None, dict(scope, catalog_revision="tool-v1"), dict(scope, source_instance="gamma"),
                dict(scope, schema_fingerprint="changed")):
        recalled = recall(bad)
        assert not recalled["snapshot"].get("recipes") and not recalled["snapshot"].get("quirks")
        assert not recalled["prior_hits"]["experience"]
    listed = store.list_items("ws", binding, current_catalog_revision="tool-v2")
    stale = recall(scope)
    assert not stale["snapshot"].get("recipes") and not stale["snapshot"].get("quirks")
    assert not stale["prior_hits"]["experience"]
    assert store.list_items("ws", binding, current_catalog_revision="tool-v1")["recipes"][0]["status"] == "active"


def test_merge_dossier_item_clears_stale_scope_when_incoming_omits_optional_keys():
    from capstone_agent.gateway_instance_dossier import experience_current, experience_scope, merge_dossier_item

    existing = {
        "kind": "recipe",
        "source_instance": "src-1",
        "data_catalog_revision": "rev-1",
        "schema_fingerprint": "fp-1",
        "pinned": True,
    }
    incoming = {"kind": "recipe", "source_instance": "src-1"}
    merged = merge_dossier_item(existing, incoming)
    assert "data_catalog_revision" not in merged
    assert "schema_fingerprint" not in merged
    assert merged["pinned"] is True
    assert experience_current(merged, **experience_scope({"source_instance": "src-1"})) is True
