"""PostgreSQL-backed shared gateway registry and global default selection."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Mapping, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .database_connect import DatabaseConnectionPool
from .gateway_connections import validate_registry_document

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_gateway_registry (
    singleton_key text PRIMARY KEY CHECK (singleton_key = 'default'),
    schema_version text NOT NULL,
    revision integer NOT NULL DEFAULT 0,
    selected_id text NULL,
    entries jsonb NOT NULL DEFAULT '[]'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);
"""


def _row_to_document(row: Mapping[str, Any]) -> dict[str, Any]:
    document: dict[str, Any] = {
        'schema': row['schema_version'],
        'revision': int(row['revision']),
        'entries': list(row['entries'] or ()),
    }
    if row.get('selected_id') is not None:
        document['selected_id'] = row['selected_id']
    return document


class PostgresGatewayRegistryStore:
    """Authoritative shared gateway registry across execution lanes."""

    def __init__(self, dsn: str) -> None:
        if not dsn:
            raise ValueError('database URL is required')
        self.dsn = dsn
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-gateway-registry-schema/1'))")
            connection.execute(SCHEMA)

    @staticmethod
    def _validate_document(document: Mapping[str, Any]) -> dict[str, Any]:
        return validate_registry_document(dict(document) if isinstance(document, Mapping) else document)

    def read_document(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT schema_version, revision, selected_id, entries
                   FROM capstone_gateway_registry
                   WHERE singleton_key = 'default'"""
            ).fetchone()
        return None if row is None else _row_to_document(row)

    def seed_if_empty(self, document: Mapping[str, Any]) -> dict[str, Any]:
        validated = self._validate_document(document)
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO capstone_gateway_registry (singleton_key, schema_version, revision, selected_id, entries)
                   VALUES ('default', %s, %s, %s, %s)
                   ON CONFLICT (singleton_key) DO NOTHING""",
                (
                    validated['schema'],
                    validated['revision'],
                    validated.get('selected_id'),
                    Jsonb(validated['entries']),
                ),
            )
            row = connection.execute(
                """SELECT schema_version, revision, selected_id, entries
                   FROM capstone_gateway_registry
                   WHERE singleton_key = 'default'"""
            ).fetchone()
        assert row is not None
        return _row_to_document(row)

    def save_document(self, document: Mapping[str, Any]) -> dict[str, Any]:
        validated = self._validate_document(document)
        with self._connect() as connection:
            existing = connection.execute(
                """SELECT revision
                   FROM capstone_gateway_registry
                   WHERE singleton_key = 'default'
                   FOR UPDATE"""
            ).fetchone()
            if existing is None:
                next_revision = max(1, int(validated['revision']))
                connection.execute(
                    """INSERT INTO capstone_gateway_registry (singleton_key, schema_version, revision, selected_id, entries, updated_at)
                       VALUES ('default', %s, %s, %s, %s, now())""",
                    (
                        validated['schema'],
                        next_revision,
                        validated.get('selected_id'),
                        Jsonb(validated['entries']),
                    ),
                )
            else:
                next_revision = max(int(existing['revision']) + 1, int(validated['revision']))
                connection.execute(
                    """UPDATE capstone_gateway_registry
                       SET schema_version = %s,
                           revision = %s,
                           selected_id = %s,
                           entries = %s,
                           updated_at = now()
                       WHERE singleton_key = 'default'""",
                    (
                        validated['schema'],
                        next_revision,
                        validated.get('selected_id'),
                        Jsonb(validated['entries']),
                    ),
                )
            row = connection.execute(
                """SELECT schema_version, revision, selected_id, entries
                   FROM capstone_gateway_registry
                   WHERE singleton_key = 'default'"""
            ).fetchone()
        assert row is not None
        return _row_to_document(row)
