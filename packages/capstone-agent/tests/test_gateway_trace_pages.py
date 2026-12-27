"""Frozen gateway history can be read in parts, but gaps cannot be approved."""
from types import SimpleNamespace as NS

import pytest

from capstone_agent.thread_gateway_calls import (
    HOST_VERIFIED_GATEWAY_EVENT, ThreadResyncRequired, extract_thread_gateway_calls,
)


def trace(index):
    return dict(tool_call_id=str(index), tool_name='read', registered_tool_name='gw_read',
                status='ok', catalog_revision='cat1', tool_contract_revision='rev',
                arguments={'offset': index}, read_only_verified=True,
                connection_id='demo', instance_id='one', arguments_sha256='a'*64,
                output_sha256='b'*64, observed_at='2026-12-11T12:00:00Z')


class Events:
    def __init__(self):
        self.events = []
        self.base = 0

    def append(self, kind='runtime_event', attempt='latest', **payload):
        self.events.append(NS(event_seq=len(self.events)+1, attempt_id=attempt, event_type=kind,
                              payload={'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT, **payload}))

    def snapshot(self, _):
        return NS(run=NS(run_id='run'), base_event_seq=self.base, last_event_seq=len(self.events))

    def read_events(self, _, after):
        return NS(events=self.events[after:after+3])

    def export(self, **kwargs):
        return extract_thread_gateway_calls(self, 'demo', attempt_id='latest', **kwargs)


def test_frozen_pages_including_multi_call_event_and_sparse_history():
    data = Events()
    for i in range(201):
        data.append(attempt='older', gateway_call_trace=trace(i))
    data.append('attempt_started')
    for i in range(0, 201, 3):
        data.append(gateway_call_traces=[trace(i+j) for j in range(3)])
    data.append('attempt_completed')
    watermark = len(data.events)
    page = data.export(limit=2)
    data.append(gateway_call_trace=trace(999))
    assert page['has_more'] and not page['items']
    calls = []
    for _ in range(140):
        assert page['through_event_seq'] == watermark
        calls.extend(page['items'])
        if not page['has_more']:
            break
        assert not page['complete']
        page = data.export(limit=2, cursor=page['next_cursor'])
    assert page['complete'] and not page['limitations'] and not page['next_cursor']
    assert [x['tool_call_id'] for x in calls] == [str(i) for i in range(201)]
    assert [x['trace_index'] for x in calls[:3]] == [0, 1, 2]


def test_incomplete_trace_and_compaction_cannot_be_hidden_by_pagination():
    data = Events()
    data.append('attempt_started')
    data.append(gateway_call_trace={**trace(1), 'arguments_truncated': True}, gateway_trace_incomplete=True)
    data.append(gateway_call_traces=[{}, trace(2)])
    data.append('attempt_completed')
    cursor = data.export(limit=1)['next_cursor']
    page = data.export(limit=1, cursor=cursor)
    assert not page['complete']
    assert set(page['limitations']) == {'source_incomplete', 'invalid_trace', 'arguments_missing'}
    with pytest.raises(ValueError):
        data.export(status='all', cursor=cursor)
    with pytest.raises(ValueError):
        data.export(cursor='[]')
    data.base = 3
    with pytest.raises(ThreadResyncRequired):
        data.export(cursor=cursor)
    assert 'history_compacted' in data.export()['limitations']


def test_unfinished_and_cross_attempt_views_are_browse_only():
    data = Events()
    data.append('attempt_started')
    data.append(gateway_call_trace=trace(1))
    assert 'attempt_not_completed' in data.export()['limitations']
    assert 'attempt_not_selected' in extract_thread_gateway_calls(data, 'demo')['limitations']


def test_terminal_gateway_reads_are_a_bounded_attempt_index_not_authority_evidence():
    from capstone_agent.thread_service import _bind_gateway_reads

    claim = NS(attempt=NS(attempt_id='now'), submission={'_native_execution': {
        'capability': {'data_gateway': {'connection_id': 'demo', 'identity': {'instance_id': 'one'}}}}})
    end = {'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT, 'task_id': 'task',
           'native_type': 'tool_execution_end', 'tool_name': 'gw_read', 'is_error': False}

    def read_trace(i, status='ok'):
        return {**trace(i), 'response_schema_summary': {'status': status}}

    def event(i, **changes):
        return {'event_seq': i, 'attempt_id': 'now', 'event_type': 'runtime_event', 'visibility': 'public',
                'payload': {**end, 'tool_call_id': str(i), 'gateway_call_trace': read_trace(i), **changes}}

    events = [
        event(23, gateway_call_trace=trace(23)), event(22, gateway_call_trace=read_trace(22, 'unavailable')),
        dict(event(21), visibility='diagnostic'), dict(event(20), attempt_id='other'),
        dict(event(19), event_type='assistant_delta'),
        event(18, gateway_event_provenance='unverified'), event(17, tool_name='another'),
        event(16, tool_call_id='another'), event(15, is_error=True),
        event(14, gateway_call_trace={**read_trace(14), 'read_only_verified': False}),
        event(13, gateway_call_trace={**read_trace(13), 'status': 'error'}),
        event(12, gateway_call_trace={**read_trace(12), 'instance_id': 'two'}),
        event(11, gateway_call_trace={**read_trace(11), 'connection_id': 'other'}),
        event(10, gateway_call_trace={}),
        {**event(9), 'payload': {**end, 'tool_name': 'agent_tools_execute',
                                 'gateway_call_traces': [read_trace(8), {**read_trace(9, 'partial'), 'reused': True}]}},
        *[event(i) for i in range(8, 0, -1)],
    ]
    payload = {'gateway_observations': {'forged': True}, 'evidence_refs': [], 'result_refs': []}
    _bind_gateway_reads(payload, claim, 'completed', lambda: events)
    observed = payload['gateway_observations']
    assert observed['attempt_id'] == 'now' and observed['instance_id'] == 'one'
    assert [r['tool_call_id'] for r in observed['reads']] == list(map(str, range(2, 10)))
    assert observed['reads'][-1]['trace_index'] == 1 and observed['reads'][-1]['reused']
    assert observed['reads'][-1]['source_status'] == 'partial'
    assert 'arguments' not in str(observed) and not payload['evidence_refs'] and not payload['result_refs']
    _bind_gateway_reads(payload, claim, 'completed', lambda: [])
    assert 'gateway_observations' not in payload
    _bind_gateway_reads(payload, claim, 'cancelled', lambda: pytest.fail('cancelled'))
    assert 'gateway_observations' not in payload
