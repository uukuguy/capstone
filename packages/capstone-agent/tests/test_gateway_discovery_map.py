from capstone_agent.gateway_discovery_map import GatewayMapStore, directory_facts


def obj(identifier, label):
    return {'object_ref': {'source_instance': 'source', 'object_type': 'plant', 'object_id': identifier},
            'name': label}


def test_only_explicit_unique_relations_create_edges():
    one, two = obj('1', '同名'), obj('2', '同名')
    content = {'status': 'partial', 'data': {'objects': [one, two], 'object': one,
        'relations': [{'relation': 'site', 'status': 'ambiguous', 'targets': [two]}]}}
    facts = directory_facts(content)
    assert len(facts['nodes']) == 2
    assert facts['edges'] == []
    content['data']['relations'][0].update(status='resolved', source_evidence={'field': 'SITE_ID'})
    edge, = directory_facts(content)['edges']
    assert edge['field'] == 'SITE_ID'
    assert edge['source'] != edge['target']
    content['status'] = 'failed'
    assert directory_facts(content) is None


def test_persistent_pages_replay_and_isolation(tmp_path):
    path = tmp_path / 'map.sqlite'
    store = GatewayMapStore(path)
    binding = {'connection_id': 'a', 'instance_id': 'b'}
    content = {'status': 'ok', 'data': {'objects': [obj('1', 'A'), obj('2', 'B')]}}
    receipt = {'tool': 'find', 'tool_call_id': 'call-B', 'output_sha256': 'b'*64, 'observed_at': '2026-12-03'}
    store.observe('ws', binding, content, receipt)
    store.observe('ws', binding, content, dict(receipt, tool_call_id='older', observed_at='2026-12-01'))
    reader = GatewayMapStore(path)
    first = reader.page('ws', binding, limit=1)
    second = reader.page('ws', binding, after=first['next_after'], limit=1)
    assert second['next_after'] is None
    assert [first['nodes'][0]['label'], second['nodes'][0]['label']] == ['A', 'B']
    assert first['nodes'][0]['source_receipt'] == receipt
    assert reader.page('other', binding)['nodes'] == []
    assert reader.page('ws', dict(binding, connection_id='other'))['nodes'] == []
    assert reader.page('ws', dict(binding, instance_id='other'))['nodes'] == []


def test_catalog_attributes_and_sparse_merge(tmp_path):
    content = {'status': 'ok', 'data': {'source_instance': 'src', 'object_types': [
        {'object_type': 'a', 'label': 'A', 'source_table': 'T', 'relations': [
            {'relation': 'parent', 'source_field': 'P', 'target_object_types': ['b']}]},
        {'object_type': 'b', 'label': 'B'}], 'object': {
            'object_ref': {'source_instance': 'src', 'object_type': 'a', 'object_id': '1'},
            'name': 'One', 'object_type_label': 'A',
            'attributes': {'value': 42, 'nested': {}, 'invalid': 'x\x00y'}}}}
    facts = directory_facts(content)
    assert len([n for n in facts['nodes'] if n['kind'] == 'object_type']) == 2
    assert facts['edges'][0]['field'] == 'P'
    assert next(n for n in facts['nodes'] if n['kind'] == 'object')['attributes'] == {'value': 42}
    store = GatewayMapStore(tmp_path / 'map.sqlite')
    binding = {'connection_id': 'c', 'instance_id': 'i'}
    receipt = {'tool': 't', 'tool_call_id': '1', 'observed_at': '2026-01-01', 'output_sha256': 'a'}
    store.observe('ws', binding, content, receipt)
    sparse = {'status': 'ok', 'data': {'objects': [{'object_ref': content['data']['object']['object_ref'], 'name': 'One'}]}}
    receipt2 = {**receipt, 'observed_at': '2026-01-02'}
    store.observe('ws', binding, sparse, receipt2)
    node = next(n for n in store.page('ws', binding)['nodes'] if n['kind'] == 'object')
    assert node['attributes'] == {'value': 42}
    assert node['type_label'] == 'A'
    assert node['source_receipt'] == receipt2


def test_repeated_rows_keep_metadata_and_bound_attributes():
    ref = {'source_instance': 'src', 'object_type': 'a', 'object_id': '1'}
    attrs = {f'k{i}': i for i in range(20)}
    attrs['huge'] = 10 ** 400
    rich = {'object_ref': ref, 'name': 'One', 'object_type_label': 'Type', 'attributes': attrs}
    sparse = {'object_ref': ref, 'name': 'One'}
    facts = directory_facts({'status': 'ok', 'data': {'objects': [rich, sparse]}})
    node = facts['nodes'][0]
    assert node['type_label'] == 'Type'
    assert len(node['attributes']) == 12
    huge = directory_facts({'status': 'ok', 'data': {'object': {**rich, 'attributes': {'huge': 10 ** 400}}}})
    assert huge['nodes'][0]['attributes']['huge'] == 10 ** 400


def test_metric_attributes_are_bounded_and_cleaned():
    content = {'status': 'ok', 'data': {
        'object': {'object_ref': {'source_instance': 's', 'object_type': 'a', 'object_id': '1'}, 'name': 'One'},
        'metrics': [{'measurement_object_type': 'a', 'measurement_id': 'm', 'name': 'Metric', 'unit': 'MW',
                     'attributes': {'precision': 2, 'bad': 'x\x7fy', 'nested': {}, 'invalid': float('inf')}}]}}
    facts = directory_facts(content)
    metric = next(n for n in facts['nodes'] if n['kind'] == 'metric')
    assert metric['attributes'] == {'precision': 2}


def test_real_object_catalog_exploration_table_and_direct_relations():
    content = {'status': 'ok', 'data': {'object_types': [
        {
            'object_type': 'substation',
            'label': '变电站',
            'summary': '各级电压变电站台账',
            'direct_relations': [
                {'relation': 'declared_grid', 'source_field': 'PG_ID', 'target_object_types': ['grid']},
            ],
            'exploration': {'tool': 'describe_data_table', 'table': 'SG_DATACENTER.SG_CON_SUBSTATION_B'},
        },
        {
            'object_type': 'grid',
            'label': '电网',
            'direct_relations': [
                {'relation': 'parent_grid', 'source_field': 'PARENT_ID', 'target_object_types': ['grid']},
            ],
            'exploration': {'tool': 'describe_data_table', 'table': 'SG_DATACENTER.SG_CON_PWRGRID_B'},
        },
    ]}}
    facts = directory_facts(content)
    assert facts is not None
    sub_type = next(n for n in facts['nodes'] if n['kind'] == 'object_type' and n['identity'][1] == 'substation')
    assert sub_type['source_table'] == 'SG_DATACENTER.SG_CON_SUBSTATION_B'
    assert sub_type['description'] == '各级电压变电站台账'
    edges = {(e['relation'], e.get('kind'), e.get('field')) for e in facts['edges']}
    assert ('declared_grid', 'type_relation', 'PG_ID') in edges
    assert ('parent_grid', 'type_relation', 'PARENT_ID') in edges


def test_routing_keys_excluded_from_attributes_and_metric_inherits_origin_type_label(tmp_path):
    ref = {'source_instance': 'local-business-copy', 'object_type': 'plant', 'object_id': '011101'}
    content = {'status': 'ok', 'data': {
        'object': {
            'object_ref': ref,
            'name': '张河湾',
            'object_type_label': '电厂',
            'detail_tool': 'get_business_object',
            'find_tool': 'find_business_objects',
            'exploration': {'tool': 'describe_data_table', 'table': 'SG_CON_PLANT_B'},
            'queryable': True,
            'attributes': {'capacity_mw': 1000, 'detail_tool': 'leak', 'custom_tool': 'leak2'},
        },
        'metrics': [{
            'measurement_object_type': '0111',
            'measurement_id': '00001001',
            'name': '储能电站频率',
            'unit': 'Hz',
        }],
    }}
    facts = directory_facts(content)
    assert facts is not None
    plant = next(n for n in facts['nodes'] if n['kind'] == 'object')
    assert plant['attributes'] == {'capacity_mw': 1000}
    metric = next(n for n in facts['nodes'] if n['kind'] == 'metric')
    assert metric['type_label'] == '电厂'

    # Legacy stored detail_tool in SQLite is stripped on merge update
    store = GatewayMapStore(tmp_path / 'legacy.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}
    r1 = {'tool': 't1', 'tool_call_id': 'c1', 'output_sha256': 'a' * 64, 'observed_at': '2026-12-01'}
    r2 = {'tool': 't2', 'tool_call_id': 'c2', 'output_sha256': 'b' * 64, 'observed_at': '2026-12-02'}
    store.observe('ws', binding, {'status': 'ok', 'data': {'objects': [
        {'object_ref': ref, 'name': '张河湾', 'object_type_label': '电厂', 'detail_tool': 'get_business_object'},
    ]}}, r1)
    # Manually inject legacy polluted attribute to simulate pre-fix SQLite row
    import json as _json, sqlite3 as _sqlite3
    with _sqlite3.connect(tmp_path / 'legacy.sqlite') as db:
        row = db.execute('SELECT seq, document FROM map_item').fetchone()
        doc = _json.loads(row[1])
        doc['attributes'] = {'detail_tool': 'get_business_object', 'voltage_kv': 500}
        db.execute('UPDATE map_item SET document=? WHERE seq=?', (_json.dumps(doc), row[0]))
    store.observe('ws', binding, {'status': 'ok', 'data': {'objects': [
        {'object_ref': ref, 'name': '张河湾'},
    ]}}, r2)
    node = store.page('ws', binding)['nodes'][0]
    assert node['attributes'] == {'voltage_kv': 500}


def test_bulk_or_paginated_candidate_lists_skipped_and_confirmed_upgrades_candidate(tmp_path):
    bulk = {'status': 'ok', 'data': {'objects': [obj(str(i), f'站点{i}') for i in range(30)]}}
    assert directory_facts(bulk) is None

    paginated = {'status': 'ok', 'data': {'offset': 20, 'objects': [obj(str(i), f'站点{i}') for i in range(5)]}}
    assert directory_facts(paginated) is None

    bounded = {'status': 'ok', 'data': {'objects': [obj('1', '候选一'), obj('2', '候选二')]}}
    facts = directory_facts(bounded)
    assert facts is not None
    assert all(n.get('candidate') is True for n in facts['nodes'])

    store = GatewayMapStore(tmp_path / 'cand.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}
    r1 = {'tool': 'find', 'tool_call_id': 'c1', 'output_sha256': 'a' * 64, 'observed_at': '2026-12-01'}
    r2 = {'tool': 'get', 'tool_call_id': 'c2', 'output_sha256': 'b' * 64, 'observed_at': '2026-12-02'}
    r3 = {'tool': 'find', 'tool_call_id': 'c3', 'output_sha256': 'c' * 64, 'observed_at': '2026-12-03'}
    store.observe('ws', binding, bounded, r1)
    nodes1 = {n['label']: n for n in store.page('ws', binding)['nodes']}
    assert nodes1['候选一'].get('candidate') is True
    assert nodes1['候选二'].get('candidate') is True

    # Confirm 候选一 via data.object and 候选二 via resolved relation target
    confirmed = {'status': 'ok', 'data': {
        'object': obj('1', '候选一'),
        'relations': [{'relation': 'peer', 'status': 'resolved', 'targets': [obj('2', '候选二')],
                       'source_evidence': {'field': 'PEER_ID'}}],
    }}
    store.observe('ws', binding, confirmed, r2)
    nodes2 = {n['label']: n for n in store.page('ws', binding)['nodes']}
    assert not nodes2['候选一'].get('candidate')
    assert not nodes2['候选二'].get('candidate')

    # Subsequent bounded search must never demote confirmed nodes back to candidate
    store.observe('ws', binding, bounded, r3)
    nodes3 = {n['label']: n for n in store.page('ws', binding)['nodes']}
    assert not nodes3['候选一'].get('candidate')
    assert not nodes3['候选二'].get('candidate')


def test_standalone_metrics_database_series_and_dictionary_rows(tmp_path):
    standalone = {'status': 'ok', 'data': {
        'metrics': [
            {
                'measurement_id': '00001001',
                'name': '频率',
                'definition': '系统频率(F)',
                'unit': 'Hz',
                'obsolete': False,
                'query_options': [{
                    'metric_ref': {
                        'object_ref': {'source_instance': 'local-copy', 'object_type': 'grid', 'object_id': '0101'},
                        'measurement_object_type': '0101',
                    },
                }],
                'source_evidence': {'table': 'SG_DATACENTER.SG_SYS_MEAS_B'},
            },
            {
                'measurement_id': '00009999',
                'name': '作废指标',
                'measurement_object_type': '0101',
                'obsolete': True,
            },
        ],
    }}
    facts = directory_facts(standalone)
    assert facts is not None
    assert len(facts['nodes']) == 1
    metric = facts['nodes'][0]
    assert metric['kind'] == 'metric'
    assert metric['identity'] == ['local-copy', '0101', '00001001']
    assert metric['description'] == '系统频率(F)'
    assert metric['source_table'] == 'SG_DATACENTER.SG_SYS_MEAS_B'
    assert 'attributes' not in metric

    inventory = {'status': 'ok', 'data': {
        'database_series': [
            {
                'id': 'grid.minute',
                'object_type': '0101',
                'object_table': 'SG_DATACENTER.SG_CON_PWRGRID_B',
                'table_pattern': 'SG_DATACENTER.SG_CON_PWRGRID_H1_MEA_{year}',
                'sample_seconds': 60,
            },
        ],
    }}
    inv_facts = directory_facts(inventory)
    assert inv_facts is not None
    mtype = inv_facts['nodes'][0]
    assert mtype['kind'] == 'metric_type'
    assert mtype['identity'] == ['catalog', '0101']
    assert mtype['source_table'] == 'SG_DATACENTER.SG_CON_PWRGRID_B'
    assert mtype['description'] == 'SG_DATACENTER.SG_CON_PWRGRID_H1_MEA_{year}'

    dict_rows = {'status': 'ok', 'data': {
        'rows': [
            {
                'OBJ_ID': '1311',
                'MEAS_ID': '11032001',
                'NAME_CHN': '有功功率',
                'UNIT': 'MW',
                'DESCR': '主变有功',
                'TABLE_NAME_CHN': '变压器基本信息',
                'TABLE_NAME_ENG': 'SG_DEV_PWRTRANSFM_B',
            },
        ],
    }}
    row_facts = directory_facts(dict_rows)
    assert row_facts is not None
    rmetric = row_facts['nodes'][0]
    assert rmetric['kind'] == 'metric'
    assert rmetric['identity'] == ['catalog', '1311', '11032001']
    assert rmetric['label'] == '有功功率'
    assert rmetric['type_label'] == '变压器基本信息'
    assert rmetric['source_table'] == 'SG_DEV_PWRTRANSFM_B'

    # page() sanitizes legacy stored attributes on read even without a new write
    import json as _json, sqlite3 as _sqlite3
    store = GatewayMapStore(tmp_path / 'page-clean.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}
    r1 = {'tool': 't1', 'tool_call_id': 'c1', 'output_sha256': 'a' * 64, 'observed_at': '2026-12-01'}
    store.observe('ws', binding, {'status': 'ok', 'data': {'objects': [obj('1', '甲')]}}, r1)
    with _sqlite3.connect(tmp_path / 'page-clean.sqlite') as db:
        seq, raw_doc = db.execute('SELECT seq, document FROM map_item').fetchone()
        doc = _json.loads(raw_doc)
        doc['attributes'] = {'detail_tool': 'get_business_object'}
        db.execute('UPDATE map_item SET document=? WHERE seq=?', (_json.dumps(doc), seq))
    loaded = store.page('ws', binding)['nodes'][0]
    assert 'attributes' not in loaded


def test_multiple_receipts_and_session_attribution_accumulate(tmp_path):
    store = GatewayMapStore(tmp_path / 'multi.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}
    payload = {'status': 'ok', 'data': {'object': {**obj('1', '张河湾'), 'attributes': {'cap': 100}}}}

    r1 = {'tool': 'data_gateway_find_business_objects', 'tool_call_id': 'call-1',
          'output_sha256': '1' * 64, 'observed_at': '2026-12-03T10:00:00Z'}
    store.observe('ws', binding, payload, r1, thread_id='thr-alpha', attempt_id='att-1')

    r2 = {'tool': 'data_gateway_get_business_object', 'tool_call_id': 'call-2',
          'output_sha256': '2' * 64, 'observed_at': '2026-12-04T10:00:00Z'}
    store.observe('ws', binding, {'status': 'ok', 'data': {'object': {**obj('1', '张河湾'), 'attributes': {'kv': 500}}}},
                  r2, thread_id='thr-beta', attempt_id='att-2')

    # Older out-of-order observation from another session appends to source_receipts without regressing latest fields
    r_old = {'tool': 'data_gateway_get_power_resource', 'tool_call_id': 'call-0',
             'output_sha256': '0' * 64, 'observed_at': '2026-12-02T10:00:00Z',
             'thread_id': 'thr-early', 'parent_attempt_id': 'att-0'}
    store.observe('ws', binding, {'status': 'ok', 'data': {'object': obj('1', '旧名称')}}, r_old)

    # Duplicate call-2 updates attribution without creating duplicate entry
    store.observe('ws', binding, payload, {**r2, 'observed_at': '2026-12-04T10:00:00Z'},
                  thread_id='thr-beta', attempt_id='att-2')

    node = store.page('ws', binding)['nodes'][0]
    assert node['label'] == '张河湾'
    assert node['attributes'] == {'cap': 100, 'kv': 500}
    assert node['source_receipt']['tool_call_id'] == 'call-2'
    assert node['source_receipt']['thread_id'] == 'thr-beta'
    assert node['source_receipt']['attempt_id'] == 'att-2'
    assert [r['tool_call_id'] for r in node['source_receipts']] == ['call-2', 'call-1', 'call-0']
    assert [r['thread_id'] for r in node['source_receipts']] == ['thr-beta', 'thr-alpha', 'thr-early']
    assert node['source_receipts'][2]['attempt_id'] == 'att-0'

    # Bounded at MAX_SOURCE_RECEIPTS (20)
    for idx in range(25):
        store.observe('ws', binding, payload, {
            'tool': 'find', 'tool_call_id': f'bulk-{idx:02d}',
            'output_sha256': 'x' * 64, 'observed_at': f'2026-12-05T00:{idx:02d}:00Z',
        }, thread_id=f'thr-{idx}')
    capped = store.page('ws', binding)['nodes'][0]
    assert len(capped['source_receipts']) == 20
    assert capped['source_receipt']['tool_call_id'] == 'bulk-24'
    assert capped['source_receipts'][-1]['tool_call_id'] == 'bulk-05'


def test_single_exact_match_confirmed_and_slice_view_source_refs_ingest(tmp_path):
    store = GatewayMapStore(tmp_path / 'slice.sqlite')
    binding = {'connection_id': 'c1', 'instance_id': 'i1'}

    # 1. Seed catalog object_types and type_relations (schema-driven, no business hardcoding)
    catalog_payload = {
        'status': 'ok',
        'data': {
            'object_types': [
                {
                    'object_type': 'substation',
                    'label': '变电站',
                    'source_table': 'SG_DATACENTER.SG_CON_SUBSTATION_B',
                    'direct_relations': [
                        {'relation': 'grid', 'source_field': 'PG_ID', 'target_object_types': ['grid']},
                    ],
                },
                {
                    'object_type': 'grid',
                    'label': '电网',
                    'source_table': 'SG_DATACENTER.SG_CON_PWRGRID_B',
                    'direct_relations': [
                        {'relation': 'parent_grid', 'source_field': 'PARENT_ID', 'target_object_types': ['grid']},
                    ],
                },
            ],
        },
    }
    store.observe('ws', binding, catalog_payload, {
        'tool': 'data_gateway_discover_object_catalog',
        'tool_call_id': 'cat-1',
        'observed_at': '2026-12-04T00:00:00Z',
        'output_sha256': '0' * 64,
    })

    # 2. Ambiguous slice view must not emit any object nodes
    ambiguous = {'status': 'ok', 'data': {'status': 'ambiguous', 'ambiguous_candidates': [{'ID': '1'}], 'source_refs': [
        {'table': 'SG_DATACENTER.SG_CON_SUBSTATION_B', 'primary_key': {'ID': '1'}},
    ]}}
    store.observe('ws', binding, ambiguous, {
        'tool': 'data_gateway_run_slice_view',
        'tool_call_id': 'slice-amb',
        'observed_at': '2026-12-04T01:00:00Z',
        'output_sha256': 'a' * 64,
    }, thread_id='thr-q')
    assert [n for n in store.page('ws', binding)['nodes'] if n['kind'] == 'object'] == []

    # 3. Single exact find_business_objects match is confirmed (candidate omitted) and seeds source_instance
    exact_find = {
        'status': 'ok',
        'data': {
            'name_match': 'exact',
            'next_offset': None,
            'objects': [
                {
                    'object_ref': {'source_instance': 'local-business-copy', 'object_type': 'substation', 'object_id': '011299'},
                    'name': '青山500kV变电站',
                    'object_type_label': '变电站',
                },
            ],
        },
    }
    store.observe('ws', binding, exact_find, {
        'tool': 'data_gateway_find_business_objects',
        'tool_call_id': 'find-exact',
        'observed_at': '2026-12-04T02:00:00Z',
        'output_sha256': '1' * 64,
    }, thread_id='thr-q')
    sub_before = next(n for n in store.page('ws', binding)['nodes'] if n['kind'] == 'object')
    assert sub_before['label'] == '青山500kV变电站'
    assert not sub_before.get('candidate')
    assert sub_before['identity'] == ['local-business-copy', 'substation', '011299']

    # 4. Slice view receipt extracts substation + grid_chain + instance edges, skips unregistered dictionary table
    slice_ok = {
        'status': 'ok',
        'data': {
            'status': 'ok',
            'matched_by': 'exact',
            'substation': {'ID': '011299', 'NAME': '青山500kV变电站', 'PG_ID': '010199', 'REGION': 150400},
            'grid_chain': [
                {'ID': '010199', 'NAME': '蒙东电网', 'PARENT_ID': '010104', 'LEVEL': 1003},
                {'ID': '010104', 'NAME': '东北电网', 'PARENT_ID': None, 'LEVEL': 1002},
            ],
            'region_chain': [{'CODE': 150400, 'NAME': '赤峰市'}],
            'source_refs': [
                {'table': 'SG_DATACENTER.SG_CON_SUBSTATION_B', 'primary_key': {'ID': '011299'}},
                {'table': 'SG_DATACENTER.SG_DIC_REGION', 'primary_key': {'CODE': 150400}},
                {'table': 'SG_DATACENTER.SG_CON_PWRGRID_B', 'primary_key': {'ID': '010199'}},
                {'table': 'SG_DATACENTER.SG_CON_PWRGRID_B', 'primary_key': {'ID': '010104'}},
            ],
        },
    }
    store.observe('ws', binding, slice_ok, {
        'tool': 'data_gateway_run_slice_view',
        'tool_call_id': 'slice-1',
        'observed_at': '2026-12-04T02:01:00Z',
        'output_sha256': '2' * 64,
    }, thread_id='thr-q', attempt_id='att-q')

    page_data = store.page('ws', binding)
    obj_nodes = {n['label']: n for n in page_data['nodes'] if n['kind'] == 'object'}
    assert set(obj_nodes) == {'青山500kV变电站', '蒙东电网', '东北电网'}
    # Inherits source_instance & shares exact identity with exact_find (no duplicate substation node)
    assert obj_nodes['蒙东电网']['identity'] == ['local-business-copy', 'grid', '010199']
    assert obj_nodes['青山500kV变电站']['id'] == sub_before['id']
    assert [r['tool_call_id'] for r in obj_nodes['青山500kV变电站']['source_receipts']] == ['slice-1', 'find-exact']
    assert 'REGION' in (obj_nodes['青山500kV变电站'].get('attributes') or {})

    instance_edges = {(e['source'], e['relation'], e['target'], e.get('field')) for e in page_data['edges'] if not e.get('kind')}
    assert (obj_nodes['青山500kV变电站']['id'], 'grid', obj_nodes['蒙东电网']['id'], 'PG_ID') in instance_edges
    assert (obj_nodes['蒙东电网']['id'], 'parent_grid', obj_nodes['东北电网']['id'], 'PARENT_ID') in instance_edges

    # 5. Even older confirmed slice-view upgrades a newer candidate row cleanly
    store.observe('ws', binding, {'status': 'ok', 'data': {'objects': [
        {'object_ref': {'source_instance': 'local-business-copy', 'object_type': 'substation', 'object_id': '999'}, 'name': '新站'}
    ]}}, {
        'tool': 'find', 'tool_call_id': 'find-cand-new', 'observed_at': '2026-12-04T05:00:00Z', 'output_sha256': 'c' * 64
    })
    assert next(n for n in store.page('ws', binding)['nodes'] if n['label'] == '新站').get('candidate') is True
    store.observe('ws', binding, {'status': 'ok', 'data': {
        'substation': {'ID': '999', 'NAME': '新站', 'PG_ID': '010199'},
        'source_refs': [{'table': 'SG_DATACENTER.SG_CON_SUBSTATION_B', 'primary_key': {'ID': '999'}}],
    }}, {
        'tool': 'data_gateway_run_slice_view', 'tool_call_id': 'slice-older', 'observed_at': '2026-12-04T04:00:00Z', 'output_sha256': 'd' * 64
    }, thread_id='thr-old')
    upgraded = next(n for n in store.page('ws', binding)['nodes'] if n['label'] == '新站')
    assert not upgraded.get('candidate')
    assert [r['tool_call_id'] for r in upgraded['source_receipts']] == ['find-cand-new', 'slice-older']


def test_gateway_map_consumes_standard_directory_facts_contract_and_rejects_raw_dialect(tmp_path):
    store = GatewayMapStore(tmp_path / 'national-map.sqlite3')
    binding = {'connection_id': 'dky3-trial', 'instance_id': 'inst-national'}

    # Raw provider dialect rows without provenance.directory_facts must NOT be guessed by Capstone
    store.observe('ws', binding, {
        'status': 'ok',
        'data': {
            'table': 'SG_CON_PWRGRID_B',
            'rows': [{'ID': 'raw-id-1', 'NAME': '未声明方言电网'}],
            'object_models': {'电网': {'table': 'SG_CON_PWRGRID_B'}},
        },
    }, {'tool': 'raw_dialect_call', 'tool_call_id': 'raw-1', 'observed_at': '2026-12-05T09:59:00Z', 'output_sha256': '0' * 64})
    assert store.page('ws', binding, limit=100)['nodes'] == []

    # Unsupported directory_facts schema versions are also ignored
    store.observe('ws', binding, {
        'status': 'ok',
        'data': {'ok': True},
        'provenance': {
            'directory_facts': {
                'schema': 'gateway-directory-facts/999',
                'object_types': [{'object_type': '0101', 'label': '电网'}],
            },
        },
    }, {'tool': 'future_call', 'tool_call_id': 'fut-1', 'observed_at': '2026-12-05T09:59:30Z', 'output_sha256': 'f' * 64})
    assert store.page('ws', binding, limit=100)['nodes'] == []

    # 1. Provider emits canonical object_types + type_relation edges via gateway-directory-facts/1
    store.observe('ws', binding, {
        'status': 'ok',
        'data': {'provider_id': 'epri-national-dispatch-bus'},
        'provenance': {
            'directory_facts': {
                'schema': 'gateway-directory-facts/1',
                'source_instance': 'nat-bus-fp',
                'object_types': [
                    {
                        'object_type': '0101',
                        'label': '电网',
                        'source_table': 'SG_CON_PWRGRID_B',
                        'description': '电网基本信息',
                        'relations': [{'relation': 'parent_grid', 'source_field': 'PARENT_ID', 'target_object_types': ['0101']}],
                    },
                    {
                        'object_type': '0111',
                        'label': '电厂',
                        'source_table': 'SG_CON_PLANT_B',
                        'description': '发电厂基本信息',
                        'relations': [{'relation': 'grid', 'source_field': 'CONNECTIVE_PG_ID', 'target_object_types': ['0101']}],
                    },
                    {
                        'object_type': '1101',
                        'label': '发电机',
                        'source_table': 'SG_DEV_GENERATOR_B',
                        'description': '发电机基本信息',
                        'relations': [{'relation': 'station', 'source_field': 'ST_ID', 'target_object_types': ['0111']}],
                    },
                ],
            },
        },
    }, {'tool': 'discover_national_bus', 'tool_call_id': 'nat-disc', 'observed_at': '2026-12-05T10:00:00Z', 'output_sha256': '1' * 64})

    # 2. Candidate and confirmed objects + cross-call instance relation edges + metrics
    store.observe('ws', binding, {
        'status': 'ok',
        'data': {'rows': [{'ID': '010100', 'NAME': '国家电网'}]},
        'provenance': {
            'directory_facts': {
                'schema': 'gateway-directory-facts/1',
                'source_instance': 'nat-bus-fp',
                'objects': [
                    {
                        'object_ref': {'source_instance': 'nat-bus-fp', 'object_type': '0101', 'object_id': '010100'},
                        'name': '国家电网',
                        'object_type_label': '电网',
                        'source_table': 'SG_CON_PWRGRID_B',
                        'candidate': False,
                    },
                ],
            },
        },
    }, {'tool': 'query_national_model_records', 'tool_call_id': 'nat-root', 'observed_at': '2026-12-05T10:00:10Z', 'output_sha256': '2' * 64})

    store.observe('ws', binding, {
        'status': 'ok',
        'data': {'rows': []},
        'provenance': {
            'directory_facts': {
                'schema': 'gateway-directory-facts/1',
                'source_instance': 'nat-bus-fp',
                'objects': [
                    {
                        'object_ref': {'source_instance': 'nat-bus-fp', 'object_type': '0101', 'object_id': '010111'},
                        'name': '华北电网',
                        'object_type_label': '电网',
                        'source_table': 'SG_CON_PWRGRID_B',
                        'candidate': False,
                        'attributes': {'KV_MAX': 1000},
                        'relations': [
                            {
                                'relation': 'parent_grid',
                                'field': 'PARENT_ID',
                                'target_object_types': ['0101'],
                                'target_object_id': '010100',
                                'table': 'SG_CON_PWRGRID_B',
                            },
                        ],
                    },
                    {
                        'object_ref': {'source_instance': 'nat-bus-fp', 'object_type': '0111', 'object_id': 'p-cand'},
                        'name': '测试电厂候选',
                        'object_type_label': '电厂',
                        'source_table': 'SG_CON_PLANT_B',
                        'candidate': True,
                    },
                ],
                'metrics': [
                    {
                        'measurement_id': '20102',
                        'measurement_object_type': '0101',
                        'measurement_object_type_label': '电网',
                        'name': '电网发受有功',
                        'description': '调度口径',
                        'source_table': 'SG_CON_PWRGRID_B',
                    },
                ],
            },
        },
    }, {'tool': 'query_national_model_records', 'tool_call_id': 'nat-hb', 'observed_at': '2026-12-05T10:00:20Z', 'output_sha256': '3' * 64})

    # 3. run_slice_view source_refs is unlocked using contract-projected object_types
    store.observe('ws', binding, {
        'status': 'ok',
        'data': {
            'status': 'ok',
            'items': [{'ID': '011199', 'NAME': '京能电厂', 'CONNECTIVE_PG_ID': '010111'}],
            'source_refs': [{'table': 'SG_CON_PLANT_B', 'primary_key': {'ID': '011199'}}],
        },
        'provenance': {'source_instance': 'nat-bus-fp'},
    }, {'tool': 'run_slice_view', 'tool_call_id': 'nat-slice', 'observed_at': '2026-12-05T10:00:30Z', 'output_sha256': '4' * 64})

    page = store.page('ws', binding, limit=100)
    nodes = page['nodes']
    type_nodes = {n['identity'][1]: n for n in nodes if n['kind'] == 'object_type'}
    assert set(type_nodes) == {'0101', '0111', '1101'}
    assert type_nodes['0101']['label'] == '电网'
    assert type_nodes['1101']['source_table'] == 'SG_DEV_GENERATOR_B'

    type_edges = {(e['source'], e['relation'], e['target'], e.get('field')) for e in page['edges'] if e.get('kind') == 'type_relation'}
    assert (type_nodes['0101']['id'], 'parent_grid', type_nodes['0101']['id'], 'PARENT_ID') in type_edges
    assert (type_nodes['0111']['id'], 'grid', type_nodes['0101']['id'], 'CONNECTIVE_PG_ID') in type_edges
    assert (type_nodes['1101']['id'], 'station', type_nodes['0111']['id'], 'ST_ID') in type_edges

    obj_nodes = {n['label']: n for n in nodes if n['kind'] == 'object'}
    assert set(obj_nodes) == {'国家电网', '华北电网', '测试电厂候选', '京能电厂'}
    assert obj_nodes['华北电网']['identity'] == ['nat-bus-fp', '0101', '010111']
    assert not obj_nodes['华北电网'].get('candidate')
    assert obj_nodes['华北电网']['attributes'] == {'KV_MAX': 1000}
    assert obj_nodes['测试电厂候选'].get('candidate') is True
    assert obj_nodes['京能电厂']['identity'] == ['nat-bus-fp', '0111', '011199']

    inst_edges = {(e['source'], e['relation'], e['target'], e.get('field')) for e in page['edges'] if not e.get('kind')}
    assert (obj_nodes['华北电网']['id'], 'parent_grid', obj_nodes['国家电网']['id'], 'PARENT_ID') in inst_edges
    assert (obj_nodes['京能电厂']['id'], 'grid', obj_nodes['华北电网']['id'], 'CONNECTIVE_PG_ID') in inst_edges

    metric_nodes = [n for n in nodes if n['kind'] == 'metric']
    assert len(metric_nodes) == 1
    assert metric_nodes[0]['identity'] == ['nat-bus-fp', '0101', '20102']
    assert metric_nodes[0]['label'] == '电网发受有功'


def test_bootstrap_directory_observation_and_on_open_gateway_map_route(tmp_path):
    from fastapi.testclient import TestClient
    from capstone_agent.gateway_discovery_map import GatewayMapStore, bootstrap_directory_observation
    from capstone_agent.host_api import create_host_app
    from capstone_agent.session import WorkerRegistry
    from test_thread_gateway import empty_service
    from test_thread_http_api import _Ledger

    assert bootstrap_directory_observation(None) is None
    assert bootstrap_directory_observation({'schema': 'wrong/1', 'object_types': [{'object_type': '0101'}]}) is None
    assert bootstrap_directory_observation({'schema': 'gateway-directory-facts/1', 'object_types': []}) is None

    store = GatewayMapStore(tmp_path / 'map.sqlite3')
    binding = {'connection_id': 'dky3-trial', 'instance_id': 'inst-nat'}
    # Seed legacy metric-only row (0 object_types) to mirror existing workspaces
    store.observe('enterprise', binding, {
        'status': 'ok',
        'data': {
            'metrics': [{'measurement_id': '20102', 'measurement_object_type': '0101', 'name': '电网发受有功'}],
        },
    }, {'tool': 'search', 'tool_call_id': 'm1', 'observed_at': '2026-12-05T08:00:00Z', 'output_sha256': 'a' * 64})

    service, thread = empty_service()
    calls = []
    sample_facts = {
        'schema': 'gateway-directory-facts/1',
        'source_instance': 'nat-bus-fp',
        'object_types': [
            {
                'object_type': '0101',
                'label': '电网',
                'source_table': 'SG_CON_PWRGRID_B',
                'relations': [{'relation': 'parent_grid', 'source_field': 'PARENT_ID', 'target_object_types': ['0101']}],
            },
            {
                'object_type': '0111',
                'label': '电厂',
                'source_table': 'SG_CON_PLANT_B',
                'relations': [{'relation': 'grid', 'source_field': 'CONNECTIVE_PG_ID', 'target_object_types': ['0101']}],
            },
        ],
    }

    from threading import Event
    warmed = Event()
    sample_facts['catalog_revision'] = 'rev1'

    class Executor:
        def gateway_connections(self):
            return {'entries': [{'id': 'dky3-trial', 'status': 'connected', 'identity': {'instance_id': 'inst-nat'}}]}

        def thread_gateway_publication(self, saved):
            return {'connection_id': 'dky3-trial', 'identity': {'instance_id': 'inst-nat'}}

        def session_grid_source(self, req_binding, operation, document):
            calls.append((req_binding['connection_id'], operation, document))
            if operation == 'instance_profile':
                return dict(schema='gateway-instance-profile/1', instance_id='inst-nat',
                            source_instance='nat-bus-fp', catalog_revision='rev1')
            warmed.set()
            return sample_facts

    class ScopedMapStore(GatewayMapStore):
        def page(self, workspace, b, after=0, limit=100):
            return super().page('enterprise', binding, after, limit)

        def observe(self, workspace, b, content, receipt, **kw):
            return super().observe('enterprise', binding, content, receipt, **kw)

    app = create_host_app(
        _Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'},
        thread_open_access=True, thread_service=service,
        native_artifact_executor=Executor(),
        gateway_map_store=ScopedMapStore(tmp_path / 'map.sqlite3'),
    )
    with TestClient(app, base_url='http://localhost', headers={'Capstone-Thread-Version': '2'}) as client:
        assert warmed.wait(3)
        r1 = client.get(f'/api/v1/threads/{thread}/gateway-map?after=0&limit=100')
        assert r1.status_code == 200
        body1 = r1.json()
        kinds = {n['kind'] for n in body1['nodes']}
        assert {'metric', 'object_type'} <= kinds
        assert len([n for n in body1['nodes'] if n['kind'] == 'object_type']) == 2
        assert any(e.get('kind') == 'type_relation' for e in body1['edges'])
        assert calls == [('dky3-trial', 'instance_profile', None), ('dky3-trial', 'directory_facts', None)]

        # Second open uses persisted types + TTL cache without re-querying gateway
        r2 = client.get(f'/api/v1/threads/{thread}/gateway-map?after=0&limit=100')
        assert r2.status_code == 200
        assert calls == [('dky3-trial', 'instance_profile', None), ('dky3-trial', 'directory_facts', None)]






