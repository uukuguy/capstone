"""Only a complete, bounded set of catalog requests opens one workspace."""
import json

import pytest

from capstone_agent.conversation_entry import _Completion


def call(index, query, **extra):
    return {'index': index, 'id': f'lookup_{index}', 'type': 'function', 'function': {
        'name': 'agent_open_tools', 'arguments': json.dumps({'query': query, **extra})}}


def send(frame, *calls, last=False, kind='delta'):
    frame.feed({'choices': [{kind: {'tool_calls': list(calls)},
                             'finish_reason': 'tool_calls' if last else None}]})


@pytest.mark.parametrize('stream', ['one', 'split', 'interleaved', 'message'])
def test_valid_parallel_directory_is_one_entry(stream):
    frame = _Completion(lambda _: None)
    a, b, c = call(0, '负荷'), call(1, '电量', independent_tasks=True), call(2, '负荷')
    if stream == 'one':
        send(frame, b, a, c, last=True)
    if stream == 'split':
        send(frame, a)
        send(frame, b)
        send(frame, c, last=True)
    if stream == 'interleaved':
        endings = []
        for part in (b, a, c):
            fn = part['function']
            endings.append({'index': part['index'], 'function': {
                'name': fn['name'][6:], 'arguments': fn['arguments'][4:]}})
            fn.update(name=fn['name'][:6], arguments=fn['arguments'][:4])
            send(frame, part)
        send(frame, *reversed(endings), last=True)
    if stream == 'message':
        for item in (a, b, c):
            del item['index']
        send(frame, a, b, c, last=True, kind='message')
    result = frame.finish(None)
    assert result.search == ('负荷', '电量')
    assert result.independent_tasks and result.answer is None
    assert result.summary()['total_model_responses'] == 1


@pytest.mark.parametrize('invalid', ['duplicate_id', 'duplicate_index', 'hole', 'bool_index', 'overflow',
                                      'truncated', 'foreign', 'no_id', 'invalid_flag', 'empty', 'extra',
                                      'arguments', 'unindexed', 'duplicate_json'])
def test_invalid_member_rejects_the_whole_batch(invalid):
    frame = _Completion(lambda _: None)
    a, b = call(0, 'first'), call(1, 'second')
    if invalid == 'duplicate_id':
        b['id'] = a['id']
    if invalid == 'duplicate_index':
        b['index'] = 0
    if invalid == 'hole':
        b['index'] = 2
    if invalid == 'bool_index':
        b['index'] = True
    if invalid == 'overflow':
        b['index'] = 4
    if invalid == 'foreign':
        b['function']['name'] = 'read'
    if invalid == 'no_id':
        del b['id']
    if invalid == 'invalid_flag':
        b = call(1, 'second', independent_tasks='yes')
    if invalid == 'extra':
        b = call(1, 'second', execute=True)
    if invalid == 'empty':
        b = call(1, ' ')
    if invalid == 'arguments':
        b['function']['arguments'] = ' ' * 4100
    if invalid == 'unindexed':
        del b['index']
    if invalid == 'duplicate_json':
        b['function']['arguments'] = '{"query":"x","query":"y"}'
    with pytest.raises(ValueError):
        send(frame, a, b, last=invalid != 'truncated')
        frame.finish(None)


def test_parallel_indices_cannot_switch_to_an_implicit_single_stream():
    frame = _Completion(lambda _: None)
    send(frame, call(1, 'second'))
    ambiguous = call(0, 'first')
    del ambiguous['index']
    with pytest.raises(ValueError, match='explicit indices'):
        send(frame, ambiguous, last=True)
    with pytest.raises(ValueError, match='choice'):
        _Completion(lambda _: None).feed({'choices': [{'delta': {}, 'message': {}}]})


@pytest.mark.parametrize(('error', 'reason'), [
    (ValueError('untrusted fragment'), 'model_output_invalid'),
    (RecursionError(), 'model_output_invalid'),
    (TimeoutError(), 'model_request_timeout'),
    (OSError('worker unavailable'), 'worker unavailable'),
])
def test_entry_failures_keep_timeout_format_and_execution_distinct(monkeypatch, error, reason):
    from types import SimpleNamespace
    from capstone_agent import conversation_entry as entry

    events = []

    async def exchange(endpoint, grant, body, completion):
        raise error

    monkeypatch.setattr(entry, '_exchange', exchange)
    request = SimpleNamespace(instruction='test', messages=[], timeout_seconds=4, answer_format=None,
                              to_document=lambda: {'native_context': {}})
    with pytest.raises((RuntimeError, OSError), match=reason):
        entry.respond(request, endpoint='unused', grant='test', model='fake', policy=None,
                      cancelled=lambda: False, emit=events.append)
    assert [e['status'] for e in events if e['type'] == 'model_request_pool'] == ['queued', 'running', 'failed']
    assert 'untrusted fragment' not in json.dumps(events)


def test_openai_compatible_null_optional_fields_in_streaming_chunks_are_accepted():
    frame = _Completion(lambda _: None)
    frame.feed({
        'error': None,
        'choices': [{
            'index': 0,
            'delta': {
                'role': None,
                'tool_calls': [{'index': 0, 'id': 'call-0', 'type': None,
                                'function': {'name': 'agent_open_tools', 'arguments': '{"query":"load"}'}}],
            },
            'finish_reason': 'tool_calls',
        }],
    })
    decision = frame.finish(None)
    assert decision.search == 'load' and decision.answer is None
