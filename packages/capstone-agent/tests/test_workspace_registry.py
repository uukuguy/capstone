"""Tests for managed workspace registry, PostgreSQL backfill, and HTTP API."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import hmac
import os
import uuid

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
import pytest

from capstone_agent.host_api import create_host_app
from capstone_agent.thread_service import InMemoryThreadService, PostgresThreadService, ThreadCreator
from capstone_agent.workspace_registry import (
    InMemoryWorkspaceStore,
    PostgresWorkspaceStore,
    WorkspaceAlreadyExists,
    WorkspaceNotFound,
    WorkspacePolicyError,
)
from test_thread_http_api import WorkerRegistry, _Ledger


def _pg_dsn() -> str:
    dsn = os.environ.get('CAPSTONE_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('PostgreSQL workspace integration tests require CAPSTONE_TEST_DATABASE_URL')
    return dsn


def _snapshot(thread_id: str):
    class _Store:
        def create_thread(self, snapshot):
            return snapshot

    snap = ThreadCreator(_Store(), None).create(model_free=True)
    return replace(snap, thread_id=thread_id)


def _seed_lifecycle_assertions(store) -> None:
    listed = store.list_workspaces()
    assert len(listed) >= 1 and listed[0]['name'] == 'enterprise' and listed[0]['is_default'] is True

    created = store.create_workspace(name='north-grid', display_name='华北电网', description='华北日常运行分析')
    assert created['name'] == 'north-grid'
    assert created['display_name'] == '华北电网'
    assert created['is_default'] is False
    assert created['archived'] is False

    with pytest.raises(WorkspaceAlreadyExists):
        store.create_workspace(name='north-grid')
    with pytest.raises(WorkspacePolicyError):
        store.create_workspace(name='bad/name')

    renamed = store.update_workspace('north-grid', display_name='华北主网分析')
    assert renamed['display_name'] == '华北主网分析'
    assert store.default_workspace_name() == 'enterprise'

    # Default workspace cannot be archived directly.
    with pytest.raises(WorkspacePolicyError) as exc_info:
        store.update_workspace('enterprise', archived=True)
    assert exc_info.value.code == 'workspace_default_cannot_archive'

    # Promoting north-grid allows enterprise to be archived, and unarchived again.
    promoted = store.set_default('north-grid')
    assert promoted['is_default'] is True and store.default_workspace_name() == 'north-grid'
    archived = store.update_workspace('enterprise', archived=True)
    assert archived['archived'] is True

    with pytest.raises(WorkspacePolicyError) as archived_def_err:
        store.set_default('enterprise')
    assert archived_def_err.value.code == 'workspace_archived_cannot_be_default'

    active_names = {item['name'] for item in store.list_workspaces()}
    assert 'north-grid' in active_names and 'enterprise' not in active_names
    all_names = {item['name'] for item in store.list_workspaces(include_archived=True)}
    assert {'north-grid', 'enterprise'} <= all_names

    restored = store.update_workspace('enterprise', archived=False)
    assert restored['archived'] is False
    store.set_default('enterprise')


def test_in_memory_workspace_store_lifecycle() -> None:
    _seed_lifecycle_assertions(InMemoryWorkspaceStore())


@pytest.fixture
def workspace_database():
    # Exercise the actual backfill on an empty schema. Never drop shared tables
    # (workspace membership has a foreign key to the live registry).
    dsn = _pg_dsn()
    schema = 'workspace_test_' + uuid.uuid4().hex
    with psycopg.connect(dsn) as connection:
        connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    scoped = psycopg.conninfo.make_conninfo(dsn, options='-c search_path=' + schema)
    threads = PostgresThreadService(scoped, execution_lane='stable')
    workspaces = PostgresWorkspaceStore(scoped)
    try:
        yield threads, workspaces
    finally:
        threads._pool.close()
        workspaces._pool.close()
        with psycopg.connect(dsn) as connection:
            connection.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def test_postgres_workspace_store_backfills_threads_and_persists_lifecycle(workspace_database) -> None:
    thread_service, store = workspace_database
    thread_service.initialize()
    legacy_ws = f'空间-{uuid.uuid4().hex[:8]}'
    chinese_ws = '调度三区联调'
    tid_legacy = f'thr_ws_{uuid.uuid4().hex[:10]}'
    tid_chinese = f'thr_ws_{uuid.uuid4().hex[:10]}'
    with thread_service._connect() as conn:
        assert conn.execute("SELECT to_regclass('capstone_workspaces') AS reg").fetchone()['reg'] is None
    thread_service.create_thread(_snapshot(tid_legacy), workspace_name=legacy_ws)
    thread_service.create_thread(_snapshot(tid_chinese), workspace_name=chinese_ws)

    store.initialize()
    # Second initialize must be strictly idempotent.
    store.initialize()

    items = {item['name']: item for item in store.list_workspaces()}
    assert 'enterprise' in items and items['enterprise']['is_default'] is True
    assert items[legacy_ws]['thread_count'] >= 1
    assert items[chinese_ws]['thread_count'] >= 1 and items[chinese_ws]['display_name'] == chinese_ws

    _seed_lifecycle_assertions(store)


def test_workspace_http_routes_access_thread_creation_and_default_promotion() -> None:
    snapshot = _snapshot('thr_ws_init')
    service = InMemoryThreadService(snapshot)
    class _StubCatalog:
        default_model_id = 'ieee39'
        def resolve(self, model_id: str | None = None):
            raise AssertionError('model_free creation should not resolve a model')

    class _CreatorStore:
        def create_thread(self, snap, *, workspace_name='enterprise'):
            return snap

    app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token='op-secret-token',
        public_demo=True,
        allowed_hosts={'localhost', 'testserver'},
        allowed_origins={'http://localhost:5173'},
        thread_open_access=False,
        thread_service=service,
        thread_creator=ThreadCreator(_CreatorStore(), _StubCatalog()),
    )

    op = {'Authorization': 'Bearer op-secret-token', 'Capstone-Thread-Version': '2'}
    demo_token = hmac.new(b'op-secret-token', b'capstone-public-demo-v1', hashlib.sha256).hexdigest()
    demo = {'Authorization': f'Bearer {demo_token}'}

    with TestClient(app) as client:
        # Unauthenticated or demo callers cannot access workspace management.
        assert client.get('/api/v1/workspaces').status_code == 401
        assert client.get('/api/v1/workspaces', headers=demo).status_code == 404

        access = client.get('/api/v1/thread-access', headers=op)
        assert access.status_code == 200 and access.json()['default_workspace'] == 'enterprise'

        listing = client.get('/api/v1/workspaces', headers=op)
        assert listing.status_code == 200
        assert listing.json()['default_workspace'] == 'enterprise'
        assert listing.json()['workspaces'][0]['name'] == 'enterprise'

        created = client.post(
            '/api/v1/workspaces',
            headers=op,
            json={'name': 'canary-lab', 'display_name': '灰度实验室', 'description': '验证新功能'},
        )
        assert created.status_code == 201
        assert created.json()['workspace']['display_name'] == '灰度实验室'

        dup = client.post('/api/v1/workspaces', headers=op, json={'name': 'canary-lab'})
        assert dup.status_code == 409 and dup.json()['detail']['code'] == 'workspace_already_exists'

        promoted = client.post('/api/v1/workspaces/canary-lab/set-default', headers=op, json={})
        assert promoted.status_code == 200
        assert promoted.json()['default_workspace'] == 'canary-lab'
        assert client.get('/api/v1/thread-access', headers=op).json()['default_workspace'] == 'canary-lab'

        # Archiving default must fail; archiving non-default succeeds.
        cant_archive = client.patch('/api/v1/workspaces/canary-lab', headers=op, json={'archived': True})
        assert cant_archive.status_code == 409 and cant_archive.json()['detail']['code'] == 'workspace_default_cannot_archive'

        archived_old = client.patch('/api/v1/workspaces/enterprise', headers=op, json={'archived': True, 'display_name': '旧空间'})
        assert archived_old.status_code == 200 and archived_old.json()['workspace']['archived'] is True

        # Ad-hoc URL workspace used to create a thread is automatically registered.
        service._workspace_name = 'ad-hoc-url'
        made = client.post(
            '/api/v1/threads',
            headers={**op, 'Capstone-Workspace': 'ad-hoc-url'},
            json={},
        )
        assert made.status_code in {200, 201}
        names = {item['name'] for item in client.get('/api/v1/workspaces', headers=op).json()['workspaces']}
        assert 'ad-hoc-url' in names and 'enterprise' not in names
        all_names = {item['name'] for item in client.get('/api/v1/workspaces?include_archived=true', headers=op).json()['workspaces']}
        assert 'enterprise' in all_names

        # Cross-origin versioned workspace/catalog/connection routes must echo
        # Capstone-Thread-Version and expose it via CORS along with PATCH.
        cors_headers = {**op, 'Origin': 'http://localhost:5173'}
        ws_cors = client.get('/api/v1/workspaces', headers=cors_headers)
        assert ws_cors.status_code == 200
        assert ws_cors.headers.get('Capstone-Thread-Version') == '2'
        assert 'Capstone-Thread-Version' in ws_cors.headers.get('Vary', '')
        assert 'Capstone-Thread-Version' in ws_cors.headers.get('Access-Control-Expose-Headers', '')
        assert 'PATCH' in ws_cors.headers.get('Access-Control-Allow-Methods', '')

        catalog_cors = client.get('/api/v1/thread-catalog', headers=cors_headers)
        assert catalog_cors.status_code == 200
        assert catalog_cors.headers.get('Capstone-Thread-Version') == '2'
        assert 'Capstone-Thread-Version' in catalog_cors.headers.get('Access-Control-Expose-Headers', '')

        conn_cors = client.get('/api/v1/workspace/connections', headers=cors_headers)
        assert conn_cors.status_code == 200
        assert conn_cors.headers.get('Capstone-Thread-Version') == '2'
        assert 'Capstone-Thread-Version' in conn_cors.headers.get('Access-Control-Expose-Headers', '')
