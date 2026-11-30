import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from capstone_control.service import ControlService
from capstone_control.store import PostgresStore
from test_contracts import request
from test_service import NOW, command


@pytest.fixture
def stored():
    dsn = os.environ.get('CAPSTONE_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('disposable PostgreSQL database required')
    store = PostgresStore(dsn)
    store.initialize()
    workspace = 'test_' + uuid4().hex
    try:
        yield store, workspace
    finally:
        with store.connect() as connection:
            connection.execute('DELETE FROM capstone_control_goals WHERE workspace=%s', (workspace,))


def test_restart_and_concurrent_dispatch_are_durable(stored):
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    goal = service.create(workspace, request())
    dispatch = command(goal, 'delegate_next', 'dispatch-1')

    def submit(_):
        restarted = ControlService(PostgresStore(store.dsn), now=lambda: NOW)
        return restarted.command(workspace, dispatch)

    with ThreadPoolExecutor(max_workers=8) as pool:
        receipts = list(pool.map(submit, range(8)))
    assert all(r == receipts[0] for r in receipts)
    restarted = ControlService(PostgresStore(store.dsn), now=lambda: NOW)
    assert restarted.create(workspace, request()) == goal
    assert restarted.read(workspace, goal['goal_id'])['delegations_admitted'] == 1
    assert len(restarted.pending(workspace)) == 1
    assert restarted.pending('other_workspace') == []
    page = restarted.read_events(workspace, goal['goal_id'], limit=1)
    assert page['through_sequence'] == 2
    assert page['has_more']
    assert page['history_complete']
    second = restarted.read_events(workspace, goal['goal_id'], after=page['next_sequence'], through=2)
    assert [e['kind'] for e in second['events']] == ['command.delegate_next']
    assert not second['has_more']
    with pytest.raises(KeyError):
        restarted.read_events('other_workspace', goal['goal_id'])


def test_failed_transition_rolls_back_without_operation_receipt(stored):
    from capstone_control.service import InvalidTransition
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    goal = service.create(workspace, request())
    with pytest.raises(InvalidTransition):
        service.command(workspace, command(goal, 'accept', 'too-early', products=[]))
    assert service.read(workspace, goal['goal_id']) == goal
    # The rejected operation has not consumed its key or modified the revision.
    paused = service.command(workspace, command(goal, 'pause', 'too-early'))['goal']
    assert paused['state'] == 'paused'
    assert [e['kind'] for e in service.read_events(workspace, goal['goal_id'])['events']] == [
        'goal.created', 'command.pause']


def test_event_insert_failure_rolls_back_aggregate_and_receipt(stored):
    from psycopg import errors
    from psycopg.types.json import Jsonb
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    goal = service.create(workspace, request())
    # A conflicting stored row forces the event INSERT to fail in the real transaction.
    with store.connect() as connection:
        connection.execute('''INSERT INTO capstone_control_events
            (workspace, goal_id, sequence, document) VALUES (%s,%s,2,%s)''',
            (workspace, goal['goal_id'], Jsonb({'sentinel': True})))
    cmd = command(goal, 'pause', 'pause-after-failure')
    with pytest.raises(errors.UniqueViolation):
        service.command(workspace, cmd)
    assert service.read(workspace, goal['goal_id']) == goal
    with store.connect() as connection:
        connection.execute('DELETE FROM capstone_control_events WHERE workspace=%s AND sequence=2', (workspace,))
    assert service.command(workspace, cmd)['goal']['state'] == 'paused'
    assert service.read_events(workspace, goal['goal_id'])['through_sequence'] == 2


def test_event_page_before_first_recorded_event(stored):
    from psycopg.types.json import Jsonb
    store, workspace = stored
    with store.connect() as connection:
        connection.execute('INSERT INTO capstone_control_goals VALUES (%s, %s, %s)',
                           (workspace, 'legacy', Jsonb({'revision': 1})))
    page = store.read_events(workspace, 'legacy')
    assert page['through_sequence'] == 0
    assert page['events'] == []
    with pytest.raises(ValueError, match='page boundary'):
        store.read_events(workspace, 'legacy', through=1)


def test_active_list_index_and_filters(stored):
    from psycopg.types.json import Jsonb

    store, workspace = stored
    with store.connect() as connection:
        for goal_id, document in (
            ('a', {'state': 'accepted'}),
            ('b', {'state': 'ready'}),
            ('c', {'state': 'waiting_review', '_mission': {}}),
            ('d', {'state': 'paused'}),
        ):
            connection.execute('INSERT INTO capstone_control_goals VALUES (%s,%s,%s)',
                               (workspace, goal_id, Jsonb(document)))
        assert connection.execute(
            "SELECT to_regclass('capstone_control_active_goal_idx') AS name"
        ).fetchone()['name'] == 'capstone_control_active_goal_idx'

    assert [item['state'] for item in store.list(workspace, active_only=True)] == ['ready', 'waiting_review']
    assert [item['state'] for item in store.list(workspace, 1, active_only=True)] == ['ready']
    assert [item['state'] for item in store.list(workspace, active_only=True, after='b')] == ['waiting_review']
    assert [item['state'] for item in store.list(workspace, active_only=True, include_missions=False)] == ['ready']
    assert [item['state'] for item in store.list(workspace, active_only=True, missions_only=True)] == ['waiting_review']
    assert [item['state'] for item in store.list(workspace)] == ['accepted', 'ready', 'waiting_review', 'paused']
    assert store.list(workspace + '_other', active_only=True) == []


def test_command_retry_preserves_aggregate_row_version(stored):
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    goal = service.create(workspace, request())
    pause = command(goal, 'pause', 'pause-idempotently')
    receipt = service.command(workspace, pause)

    def row_version():
        with store.connect() as connection:
            return connection.execute('''SELECT xmin::text AS version FROM capstone_control_goals
                WHERE workspace=%s AND goal_id=%s''', (workspace, goal['goal_id'])).fetchone()['version']

    original = row_version()
    assert service.command(workspace, pause) == receipt
    assert service.create(workspace, request()) == goal
    assert row_version() == original


def test_thread_lookup_skips_terminal_missions_before_limiting(stored):
    from psycopg.types.json import Jsonb
    store, workspace = stored
    with store.connect() as connection:
        for index, (state, reason) in enumerate([
                ('accepted', None), ('cancelled', None), ('delivered', 'partial_delivery'),
                ('paused', None), ('delivered', None), ('running', None)]):
            document = {'state': state, 'reason': reason, '_mission': {'origin': {'thread_id': 'thread'}}}
            connection.execute('INSERT INTO capstone_control_goals VALUES (%s,%s,%s)',
                               (workspace, str(index), Jsonb(document)))
    assert store.active_missions_for_thread(workspace, 'thread') == ['3', '4']
    assert store.active_missions_for_thread(workspace, 'other') == []


def test_legacy_operations_migrate_and_replay_original_receipts(stored):
    from psycopg.types.json import Jsonb
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    goal = service.create(workspace, request())
    params = (workspace, goal['goal_id'])
    pause = command(goal, 'pause', 'pause-history')
    receipt = service.command(workspace, pause)
    # Recreate the pre-migration representation, with two distinct revisions.
    with store.connect() as connection:
        operations = {row['operation_id']: row['document'] for row in connection.execute(
            'SELECT operation_id,document FROM capstone_control_operations WHERE workspace=%s AND goal_id=%s', params)}
        assert len(operations) == 2
        connection.execute('DELETE FROM capstone_control_operations WHERE workspace=%s AND goal_id=%s', params)
        connection.execute("""UPDATE capstone_control_goals SET document=jsonb_set(document,'{_operations}',%s)
            WHERE workspace=%s AND goal_id=%s""", (Jsonb(operations), *params))
    restarted = ControlService(PostgresStore(store.dsn), now=lambda: NOW)
    aggregate = restarted.store.read(workspace, goal['goal_id'])
    assert '_operations' not in aggregate
    assert restarted.store.list(workspace) == [aggregate]
    with store.connect() as connection:
        row = connection.execute("""SELECT document->'_operations' AS embedded
            FROM capstone_control_goals WHERE workspace=%s AND goal_id=%s""", params).fetchone()
        assert row['embedded'] == operations
    assert restarted.create(workspace, request()) == goal
    assert restarted.command(workspace, pause) == receipt
    assert restarted.read(workspace, goal['goal_id'])['state'] == 'paused'
    with store.connect() as connection:
        row = connection.execute("""SELECT document ? '_operations' AS embedded
            FROM capstone_control_goals WHERE workspace=%s AND goal_id=%s""", params).fetchone()
        assert not row['embedded']
        assert connection.execute('SELECT count(*) AS n FROM capstone_control_operations WHERE workspace=%s AND goal_id=%s',
                                  params).fetchone()['n'] == 2


def test_mission_create_replays_planning_receipt_after_task_added(stored):
    from test_missions import task
    store, workspace = stored
    service = ControlService(store, now=lambda: NOW)
    create = dict(schema='capstone-control-mission-create/1', operation_id='create',
                  objective='Check measurements', origin={'thread_id': 'thread'})
    mission = service.create_mission(workspace, create)
    prepare = dict(schema='capstone-control-mission-command/1', operation_id='prepare',
                   mission_id=mission['mission_id'], expected_revision=mission['revision'],
                   kind='prepare_task', payload={'task': task()})
    receipt = service.command_mission(workspace, prepare)
    restarted = ControlService(PostgresStore(store.dsn), now=lambda: NOW)
    assert restarted.create_mission(workspace, create) == mission
    assert restarted.command_mission(workspace, prepare) == receipt
    assert restarted.read_mission(workspace, mission['mission_id'])['tasks'] == receipt['mission']['tasks']
