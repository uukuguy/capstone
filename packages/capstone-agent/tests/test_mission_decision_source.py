from hashlib import sha256
from threading import Lock
from types import SimpleNamespace

import pytest

from capstone_agent.mission_decision_source import decision_source, origin_instructions


def test_only_original_user_input_from_the_bound_mission_supplies_decision_text():
    text = '  保留缺失。\n不填零。  '
    origin = {'thread_id': 'thread'}
    identity = dict(mission_id='mission', origin=origin, work_id='work', attempt_id='attempt', event_id='event')
    submission = {'_mission': {'schema': 'capstone-native-mission/1', 'mission_id': 'mission', 'origin': origin},
                  'input': {'kind': 'text', 'text': text}}
    event = SimpleNamespace(thread_id='thread', attempt_id='attempt', event_id='event',
        visibility='public', event_type='command_accepted',
        payload={'work_id': 'work', 'kind': 'send_auto', 'command_id': 'command', 'payload': {'text': text}})
    result = decision_source(event, submission, **identity)
    assert result['text'] == text and result['sha256_utf8'] == sha256(text.encode()).hexdigest()
    for key in ('mission_id', 'work_id', 'attempt_id', 'event_id'):
        with pytest.raises(ValueError):
            decision_source(event, submission, **{**identity, key: 'unrelated'})
    for changed in ({'_mission_review': {}}, {'input': {'text': text.strip()}}):
        with pytest.raises(ValueError):
            decision_source(event, {**submission, **changed}, **identity)

    legacy = SimpleNamespace(**{**vars(event), 'event_id': 'legacy', 'attempt_id': 'old'})
    ledger = SimpleNamespace(_lock=Lock(), _events=[event, legacy],
        _attempts={'attempt': {'submission': submission},
                   'old': {'submission': {**submission, 'input': {}}}},
        require_workspace=lambda *_: None)
    scope = (ledger, 'workspace', 'mission', origin, 'work')
    assert origin_instructions(*scope) == [result]
    with pytest.raises(ValueError):
        origin_instructions(*scope, event_ids=['legacy'])
