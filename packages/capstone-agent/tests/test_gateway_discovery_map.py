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
