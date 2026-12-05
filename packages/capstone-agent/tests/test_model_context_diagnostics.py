import json

from capstone_agent.model_context_diagnostics import checked_snapshot, estimate_tokens, read_snapshot, save_snapshot


class _FakeObjects:
    def __init__(self):
        self.store = {}

    def put(self, key, body, content_type):
        self.store[key] = body

    def get(self, key, limit):
        return self.store[key]


def test_estimate_tokens_handles_empty_ascii_cjk_and_mixed():
    assert estimate_tokens('') == 0
    assert estimate_tokens('abcd') == 1
    assert estimate_tokens('hello world!') == 3
    assert estimate_tokens('华北电网') == 4
    assert estimate_tokens('500kV断面') == (5 + 3) // 4 + 2


def test_checked_snapshot_computes_estimated_tokens_after_redaction_and_preserves_legacy_reads():
    secret = 'sk-secret-token-value-1234567890'
    event = {
        'request_id': 'ctx-1',
        'dispatch_id': 'request-1',
        'kind': 'main',
        'model_id': 'deepseek-chat',
        'total_entries': 2,
        'entries': [
            {'index': 1, 'carrier': 'system', 'role': 'system', 'text': f'Bearer {secret}', 'truncated': False},
            {'index': 2, 'carrier': 'messages', 'role': 'user', 'text': '分析青山500kV断面', 'truncated': False},
        ],
    }
    snap = checked_snapshot(event)
    assert snap is not None
    assert snap['entries'][0]['redacted'] is True
    assert snap['entries'][0]['text'] == '[REDACTED]'
    assert snap['entries'][0]['estimated_tokens'] == estimate_tokens('[REDACTED]')
    assert snap['entries'][1]['estimated_tokens'] == estimate_tokens('分析青山500kV断面')

    objects = _FakeObjects()
    ref = save_snapshot(objects, 'thr_1', 'att_1', snap)
    index_doc = read_snapshot(objects, 'thr_1', 'att_1', ref, None)
    assert 'text' not in index_doc['entries'][0]
    assert index_doc['entries'][0]['estimated_tokens'] == estimate_tokens('[REDACTED]')
    assert index_doc['entries'][1]['estimated_tokens'] == estimate_tokens('分析青山500kV断面')
    assert index_doc['entries'][1]['projected_bytes'] > 0

    # Legacy snapshots saved before estimated_tokens existed remain readable cleanly
    legacy_key = 'diagnostics/model-context/thr_1/att_1/ctxdoc_' + ('0' * 32) + '.json'
    legacy_snap = {
        'schema': 'capstone-model-context-snapshot/1',
        'request_id': 'ctx-1',
        'dispatch_id': None,
        'kind': 'main',
        'model_id': 'm1',
        'total_entries': 1,
        'entries': [
            {'index': 1, 'carrier': 'system', 'role': 'system', 'text': 'legacy', 'truncated': False, 'redacted': False, 'digest': 'a' * 64, 'projected_bytes': 6},
        ],
    }
    objects.put(legacy_key, json.dumps(legacy_snap).encode(), 'application/json')
    legacy_index = read_snapshot(objects, 'thr_1', 'att_1', 'ctxdoc_' + ('0' * 32), None)
    assert legacy_index['entries'][0]['projected_bytes'] == 6
    assert 'estimated_tokens' not in legacy_index['entries'][0]
