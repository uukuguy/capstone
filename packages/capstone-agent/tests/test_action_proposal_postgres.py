"""Exercise proposal persistence and conflict handling with a private PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import tempfile

import pytest

from capstone_agent.action_proposals import list_thread_proposals, resolve_thread_proposal
from capstone_agent.thread_protocol import EventEnvelope
from capstone_agent.thread_service import PostgresThreadService
from test_thread_http_api import _service


@pytest.fixture
def postgres():
    initdb = shutil.which('initdb')
    pg_ctl = shutil.which('pg_ctl')
    if not initdb or not pg_ctl:
        pytest.skip('PostgreSQL binaries unavailable')
    with tempfile.TemporaryDirectory(prefix='capstone-proposal-', dir='/tmp') as directory:
        data = str(Path(directory) / 'data')
        subprocess.run([initdb, '-D', data, '--no-locale', '-E', 'UTF8', '-A', 'trust'],
                       check=True, capture_output=True)
        base = [pg_ctl, '-D', data, '-w']
        subprocess.run([*base, '-l', str(Path(directory) / 'log'), '-o',
                        f"-k {directory} -c listen_addresses=''", 'start'], check=True, capture_output=True)
        try:
            yield f"host={directory} dbname=postgres options='-c lock_timeout=2000ms'"
        finally:
            subprocess.run([*base, 'stop', '-m', 'fast'], check=True, capture_output=True)


def test_proposal_projection_compaction_and_concurrent_decisions(postgres):
    service = PostgresThreadService(postgres)
    service.initialize()
    snapshot = _service().snapshot('thr_demo_39')
    service.create_thread(snapshot)
    proposal = {'proposal_id': 'prop_scope_1', 'action_type': 'update_scope',
                'title': 'Scope', 'payload': {'value': 1}}
    event = EventEnvelope('evt_review_001', 1, 'runtime_event', 1, snapshot.thread_id,
                          snapshot.run.run_id, None, None, None, None,
                          '2026-12-11T00:00:00Z', 'public', {'action_proposal': proposal})
    with service._connect() as connection:
        service._insert_event(connection, event)
        connection.execute('UPDATE capstone_threads SET last_event_seq=1 WHERE thread_id=%s',
                           (snapshot.thread_id,))
    service.compact_before(snapshot.thread_id, 1)
    assert list_thread_proposals(service, snapshot.thread_id)['items'][0]['status'] == 'pending'

    def decide(status):
        try:
            return resolve_thread_proposal(service, snapshot.thread_id, 'prop_scope_1', status=status)['status']
        except RuntimeError:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(decide, ['applying', 'dismissed']))
    assert results.count('conflict') == 1
    winner = next(item for item in results if item != 'conflict')
    if winner == 'applying':
        assert decide('applying') == 'applying'
        assert decide('applied') == 'applied'
        winner = 'applied'
    restarted = PostgresThreadService(postgres)
    assert list_thread_proposals(restarted, snapshot.thread_id)['items'][0]['status'] == winner


@pytest.mark.parametrize('backend', ['memory', 'postgres'])
def test_stable_sequence_cursor_and_compaction(postgres, backend):
    memory = _service()
    snapshot = memory.snapshot('thr_demo_39')
    service = memory if backend == 'memory' else PostgresThreadService(postgres)
    if backend == 'postgres':
        service.initialize()
        service.create_thread(snapshot)
    events = []
    for seq in (1, 5, 9):
        prop = {'proposal_id': f'prop_scope_{seq}', 'action_type': 'update_scope',
                'title': 'Scope', 'payload': {'value': seq}}
        events.append(EventEnvelope(f'evt_review_{seq:03}', seq, 'runtime_event', 1, snapshot.thread_id,
                                    snapshot.run.run_id, None, None, None, None,
                                    '2026-12-11T00:00:00Z', 'public', {'action_proposal': prop}))
    if backend == 'memory':
        service._events.extend(events)
        service._snapshot = replace(service._snapshot, last_event_seq=9)
        service.compact_before(5)
    else:
        with service._connect() as connection:
            for event in events:
                service._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET last_event_seq=9 WHERE thread_id=%s', (snapshot.thread_id,))
        service.compact_before(snapshot.thread_id, 5)
    first = list_thread_proposals(service, snapshot.thread_id, status='pending', limit=1)
    assert first['next_cursor'] == 1
    resolve_thread_proposal(service, snapshot.thread_id, 'prop_scope_1', status='dismissed')
    second = list_thread_proposals(service, snapshot.thread_id, status='pending', limit=1,
                                   after=first['next_cursor'])
    assert second['items'][0]['proposal_id'] == 'prop_scope_5'
    assert second['next_cursor'] == 5
    third = list_thread_proposals(service, snapshot.thread_id, status='pending', limit=1,
                                  after=second['next_cursor'])
    assert third['items'][0]['proposal_id'] == 'prop_scope_9'
    assert third['has_more'] is False
    if backend == 'memory':
        service.compact_before(9)
    else:
        service.compact_before(snapshot.thread_id, 9)
    assert len(list_thread_proposals(service, snapshot.thread_id)['items']) == 3


def test_postgres_backfill_and_pagination_over_multiple_batches(postgres):
    service = PostgresThreadService(postgres)
    service.initialize()
    snapshot = _service().snapshot('thr_demo_39')
    service.create_thread(snapshot)
    with service._connect() as connection:
        for seq in range(1, 271):
            prop = {'proposal_id': f'prop_item_{seq}', 'action_type': 'update_scope',
                    'title': 'Scope', 'payload': {}}
            event = EventEnvelope(f'evt_bulk_{seq}', seq, 'runtime_event', 1, snapshot.thread_id,
                                  snapshot.run.run_id, None, None, None, None,
                                  '2026-12-11T00:00:00Z', 'public', {'action_proposal': prop})
            service._insert_event(connection, event)
        connection.execute('UPDATE capstone_threads SET last_event_seq=270 WHERE thread_id=%s',
                           (snapshot.thread_id,))
    cursor = 0
    found = []
    while True:
        page = list_thread_proposals(service, snapshot.thread_id, limit=37, after=cursor)
        found.extend(item['proposal_id'] for item in page['items'])
        if not page['has_more']:
            break
        cursor = page['next_cursor']
    assert found == [f'prop_item_{seq}' for seq in range(1, 271)]
    assert resolve_thread_proposal(service, snapshot.thread_id, 'prop_item_270', status='dismissed')['status'] == 'dismissed'
