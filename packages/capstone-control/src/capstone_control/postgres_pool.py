"""Bounded leases for the local PostgreSQL stores."""
from contextlib import contextmanager
import os
from threading import BoundedSemaphore, Lock

import psycopg


class PostgresConnectionPool:
    def __init__(self, connect, *, max_size=None, wait_seconds=10):
        if max_size is None:
            try:
                max_size = int(os.environ.get('CAPSTONE_DB_POOL_MAX_SIZE', '16'))
            except ValueError:
                max_size = 16
        self._slots = BoundedSemaphore(max(1, max_size))
        self._connect = connect
        self._wait_seconds = wait_seconds
        self._idle = []
        self._closed = False
        self._lock = Lock()

    @contextmanager
    def connection(self):
        if not self._slots.acquire(timeout=self._wait_seconds):
            raise psycopg.OperationalError('PostgreSQL connection pool is busy')
        conn = None
        reusable = False
        try:
            with self._lock:
                if self._closed:
                    raise psycopg.OperationalError('PostgreSQL connection pool is closed')
                while self._idle:
                    candidate = self._idle.pop()
                    if not candidate.closed and not candidate.broken:
                        conn = candidate
                        break
                    candidate.close()
            if conn is None:
                conn = self._connect()
            try:
                yield conn
            except BaseException:
                try:
                    conn.rollback()
                    reusable = True
                except Exception:
                    pass  # Preserve the transaction error and discard this connection.
                raise
            else:
                conn.commit()
                reusable = True
        finally:
            try:
                if conn is not None:
                    with self._lock:
                        if reusable and not self._closed and not conn.closed and not conn.broken:
                            self._idle.append(conn)
                        else:
                            conn.close()
            finally:
                self._slots.release()

    def close(self):
        with self._lock:
            self._closed = True
            idle, self._idle = self._idle, []
        for connection in idle:
            connection.close()
