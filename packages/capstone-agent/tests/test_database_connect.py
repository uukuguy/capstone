import psycopg
import pytest


def test_cold_database_connection_retries_before_any_transaction(monkeypatch):
    from capstone_agent.database_connect import connect_database
    calls, waits = [], []
    ready = object()
    def connect(dsn, **kwargs):
        calls.append(kwargs)
        if len(calls) < 3:
            raise psycopg.OperationalError('connection refused')
        return ready
    monkeypatch.setattr('capstone_agent.database_connect.psycopg.connect', connect)
    assert connect_database('postgresql://fixture', sleep=waits.append) is ready
    assert len(calls) == 3 and len(waits) == 2
    assert all(call['connect_timeout'] == 3 for call in calls)


def test_database_connection_retries_are_bounded(monkeypatch):
    from capstone_agent.database_connect import connect_database
    calls = []
    def connect(*_args, **_kwargs):
        calls.append(1)
        raise psycopg.OperationalError('unavailable')
    monkeypatch.setattr('capstone_agent.database_connect.psycopg.connect', connect)
    with pytest.raises(psycopg.OperationalError):
        connect_database('postgresql://fixture', sleep=lambda _: None)
    assert len(calls) == 5


def test_database_connection_pool_reuses_commits_rolls_back_and_evicts_broken(monkeypatch):
    from capstone_agent.database_connect import (
        DatabaseConnectionPool,
    )

    created = []

    class FakeConn:
        def __init__(self):
            self.closed = False
            self.broken = False
            self.commits = 0
            self.rollbacks = 0

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            self.closed = True

    def connect(dsn, **_kwargs):
        conn = FakeConn()
        created.append((dsn, conn))
        return conn

    monkeypatch.setattr('capstone_agent.database_connect.psycopg.connect', connect)
    pool = DatabaseConnectionPool('postgresql://pool-test', max_size=2)

    with pool.connection() as c1:
        assert c1 is created[0][1]
    assert c1.commits == 1 and c1.rollbacks == 0 and not c1.closed

    with pytest.raises(RuntimeError):
        with pool.connection() as c2:
            assert c2 is c1
            raise RuntimeError('boom')
    assert c1.commits == 1 and c1.rollbacks == 1 and not c1.closed

    with pool.connection() as c3:
        assert c3 is c1
        c3.broken = True
    assert c3.closed is True

    with pool.connection() as c4:
        assert c4 is created[1][1] and c4 is not c1
    assert len(created) == 2

    pool.close()
    assert c4.closed is True

    with pytest.raises(psycopg.OperationalError, match='closed'):
        with pool.connection():
            pytest.fail('closed pool admitted another lease')


def test_pool_bounds_active_leases_and_discards_unclean_transactions():
    from unittest.mock import Mock
    from capstone_control.postgres_pool import PostgresConnectionPool

    first, second = [Mock(closed=False, broken=False) for _ in range(2)]
    connect = Mock(side_effect=[first, second])
    pool = PostgresConnectionPool(connect, max_size=1, wait_seconds=0)
    first.commit.side_effect = RuntimeError('commit failed')
    with pytest.raises(RuntimeError, match='commit failed'):
        with pool.connection() as lease:
            assert lease is first
            with pytest.raises(psycopg.OperationalError, match='busy'):
                with pool.connection():
                    pytest.fail('pool exceeded its limit')
    first.close.assert_called_once()
    second.rollback.side_effect = RuntimeError('rollback failed')
    with pytest.raises(ValueError, match='original failure'):
        with pool.connection() as lease:
            assert lease is second
            raise ValueError('original failure')
    second.close.assert_called_once()
