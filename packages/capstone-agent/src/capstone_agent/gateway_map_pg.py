"""PostgreSQL-backed gateway discovery map and session call storage."""

from __future__ import annotations

from contextlib import AbstractContextManager, closing
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .database_connect import DatabaseConnectionPool
from .gateway_discovery_map import (
    _merge_document,
    _merge_receipts,
    _text,
    build_catalog_schema,
    build_provenance,
    directory_facts,
    merge_observed_document,
    project_map_page,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_gateway_map_items (
    seq bigserial PRIMARY KEY,
    workspace text NOT NULL,
    connection text NOT NULL,
    instance text NOT NULL,
    category text NOT NULL,
    identity text NOT NULL,
    document jsonb NOT NULL,
    observed_at text NOT NULL,
    UNIQUE (workspace, connection, instance, category, identity)
);
CREATE INDEX IF NOT EXISTS capstone_gateway_map_scope_seq_idx
    ON capstone_gateway_map_items (workspace, connection, instance, seq);

CREATE TABLE IF NOT EXISTS capstone_gateway_session_calls (
    seq bigserial PRIMARY KEY,
    workspace text NOT NULL,
    thread_id text NOT NULL,
    attempt_id text NOT NULL,
    operation text NOT NULL,
    binding jsonb NOT NULL,
    digest text NOT NULL,
    client_call_id text NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace, thread_id, attempt_id, operation)
);
CREATE INDEX IF NOT EXISTS capstone_gateway_session_calls_thread_idx
    ON capstone_gateway_session_calls (workspace, thread_id, attempt_id, seq DESC);
"""


def _checked_scope(workspace: str, binding: Mapping[str, Any]) -> tuple[str, str, str]:
    ws = _text(workspace, 512)
    conn_id = _text(binding.get('connection_id'), 128)
    inst_id = _text(binding.get('instance_id'), 128)
    if not ws or not conn_id or not inst_id:
        raise ValueError('invalid gateway map scope')
    return ws, conn_id, inst_id


def _merge_receipt_lists(existing_doc: Mapping[str, Any], incoming_doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    merged = dict(existing_doc)
    raw = incoming_doc.get('source_receipts')
    receipts: list[dict[str, Any]] = []
    if isinstance(raw, list):
        receipts.extend(item for item in raw if isinstance(item, dict))
    single = incoming_doc.get('source_receipt')
    if isinstance(single, dict):
        receipts.append(single)
    result: list[dict[str, Any]] = [
        dict(item) for item in (existing_doc.get('source_receipts') or ()) if isinstance(item, Mapping)
    ]
    for item in receipts:
        result = list(_merge_receipts(merged, item))
        merged['source_receipts'] = result
    return result


class PostgresGatewayMapStore:
    """Shared PostgreSQL discovery map & session-call ledger across execution lanes."""

    def __init__(self, dsn: str) -> None:
        if not dsn:
            raise ValueError('database URL is required')
        self.dsn = dsn
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-gateway-map-schema/1'))")
            connection.execute(SCHEMA)

    def observe(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        content: Mapping[str, Any],
        receipt: Mapping[str, Any],
        *,
        thread_id: str | None = None,
        attempt_id: str | None = None,
    ) -> int:
        scope = _checked_scope(workspace, binding)
        observed_at = _text(receipt.get('observed_at'), 64)
        if not observed_at:
            raise ValueError('invalid gateway receipt observed_at')
        provenance = build_provenance(receipt, thread_id=thread_id, attempt_id=attempt_id)

        written = 0
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"gwmap:{scope[0]}:{scope[1]}:{scope[2]}",))
            existing_rows = connection.execute(
                """SELECT category, identity, document, observed_at
                   FROM capstone_gateway_map_items
                   WHERE workspace = %s AND connection = %s AND instance = %s""",
                scope,
            ).fetchall()
            catalog_schema = build_catalog_schema(
                (row['category'], row['document']) for row in existing_rows
            )
            facts = directory_facts(content, catalog_schema=catalog_schema)
            if not facts:
                return 0
            existing_by_key = {
                (row['category'], row['identity']): (row['document'], row['observed_at'])
                for row in existing_rows
            }
            for category, items in facts.items():
                for item in items:
                    existing = existing_by_key.get((category, item['id']))
                    existing_doc = existing[0] if existing else None
                    existing_obs = existing[1] if existing else ''
                    merged = merge_observed_document(
                        existing_doc, existing_obs, item, provenance, observed_at
                    )
                    if merged is None:
                        continue
                    next_doc, next_obs = merged
                    connection.execute(
                        """INSERT INTO capstone_gateway_map_items
                           (workspace, connection, instance, category, identity, document, observed_at)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (workspace, connection, instance, category, identity)
                           DO UPDATE SET document = EXCLUDED.document, observed_at = EXCLUDED.observed_at""",
                        (*scope, category, item['id'], Jsonb(next_doc), next_obs),
                    )
                    existing_by_key[(category, item['id'])] = (next_doc, next_obs)
                    written += 1
        return written

    def page(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        after: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid map page')
        scope = _checked_scope(workspace, binding)
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT seq, category, document
                   FROM capstone_gateway_map_items
                   WHERE workspace = %s AND connection = %s AND instance = %s AND seq > %s
                   ORDER BY seq LIMIT %s""",
                (*scope, after, limit + 1),
            ).fetchall()
        return project_map_page(
            [(int(row['seq']), str(row['category']), dict(row['document'])) for row in rows],
            limit=limit,
        )

    def all_items(self, workspace: str, binding: Mapping[str, Any], limit: int = 2000) -> tuple[list, list]:
        """Read-only: the most recent bounded items, for advisory prior recall."""
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError('invalid map limit')
        scope = _checked_scope(workspace, binding)
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT seq, category, document
                   FROM capstone_gateway_map_items
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   ORDER BY seq DESC LIMIT %s""",
                (*scope, limit),
            ).fetchall()
        rows.reverse()
        page = project_map_page(
            [(int(row['seq']), str(row['category']), dict(row['document'])) for row in rows],
            limit=max(1, len(rows)),
        )
        return page['nodes'], page['edges']

    def record_session_call(
        self,
        *,
        workspace: str,
        thread_id: str,
        attempt_id: str,
        operation: str,
        binding: Mapping[str, Any],
        digest: str,
        client_call_id: str,
    ) -> bool:
        with self._connect() as connection:
            inserted = connection.execute(
                """INSERT INTO capstone_gateway_session_calls
                   (workspace, thread_id, attempt_id, operation, binding, digest, client_call_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (workspace, thread_id, attempt_id, operation) DO NOTHING
                   RETURNING seq""",
                (workspace, thread_id, attempt_id, operation, Jsonb(dict(binding)), digest, client_call_id),
            ).fetchone()
        return inserted is not None

    def session_calls(
        self,
        workspace: str,
        thread_id: str,
        attempt_ids: list[str] | tuple[str, ...],
        *,
        limit: int = 17,
    ) -> list[dict[str, Any]]:
        if not attempt_ids or not 1 <= limit <= 64:
            return []
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT attempt_id, binding, client_call_id, operation
                   FROM capstone_gateway_session_calls
                   WHERE workspace = %s AND thread_id = %s AND attempt_id = ANY(%s)
                   ORDER BY seq DESC LIMIT %s""",
                (workspace, thread_id, list(attempt_ids), limit),
            ).fetchall()
        return [
            {
                'attempt_id': row['attempt_id'],
                'binding': row['binding'],
                'client_call_id': row['client_call_id'],
                'operation': row['operation'],
            }
            for row in rows
        ]

    def import_sqlite_map(self, sqlite_path: Path) -> dict[str, int]:
        path = Path(sqlite_path)
        if not path.is_file():
            raise FileNotFoundError(f'SQLite gateway map not found: {path}')
        with closing(sqlite3.connect(path, timeout=10)) as db:
            tables = {
                row[0]
                for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if 'map_item' not in tables:
                return {'imported': 0, 'updated': 0, 'skipped': 0, 'total_pg_rows': 0}
            sqlite_rows = db.execute(
                """SELECT workspace, connection, instance, category, identity, document, observed_at
                   FROM map_item ORDER BY seq ASC"""
            ).fetchall()

        imported = 0
        updated = 0
        skipped = 0
        with self._connect() as connection:
            locked_scopes: set[tuple[str, str, str]] = set()
            for workspace, conn_id, inst_id, category, identity, doc_raw, observed_at in sqlite_rows:
                scope = (str(workspace), str(conn_id), str(inst_id))
                if scope not in locked_scopes:
                    connection.execute(
                        "SELECT pg_advisory_xact_lock(hashtext(%s))",
                        (f"gwmap:{scope[0]}:{scope[1]}:{scope[2]}",),
                    )
                    locked_scopes.add(scope)
                incoming_doc = json.loads(doc_raw)
                existing = connection.execute(
                    """SELECT document, observed_at FROM capstone_gateway_map_items
                       WHERE workspace = %s AND connection = %s AND instance = %s
                         AND category = %s AND identity = %s""",
                    (*scope, category, identity),
                ).fetchone()
                if existing is None:
                    connection.execute(
                        """INSERT INTO capstone_gateway_map_items
                           (workspace, connection, instance, category, identity, document, observed_at)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                        (*scope, category, identity, Jsonb(incoming_doc), observed_at),
                    )
                    imported += 1
                    continue

                existing_doc = dict(existing['document'])
                existing_obs = str(existing['observed_at'])
                merged_receipts = _merge_receipt_lists(existing_doc, incoming_doc)
                upgrade_confirmed = bool(existing_doc.get('candidate')) and not incoming_doc.get('candidate')
                if str(observed_at) > existing_obs:
                    candidate_doc = _merge_document(existing_doc, incoming_doc)
                    if merged_receipts:
                        candidate_doc['source_receipt'] = merged_receipts[0]
                        candidate_doc['source_receipts'] = merged_receipts
                    next_obs = str(observed_at)
                elif upgrade_confirmed:
                    candidate_doc = _merge_document(existing_doc, incoming_doc)
                    if merged_receipts:
                        candidate_doc['source_receipt'] = merged_receipts[0]
                        candidate_doc['source_receipts'] = merged_receipts
                    next_obs = existing_obs
                elif merged_receipts and existing_doc.get('source_receipts') != merged_receipts:
                    candidate_doc = dict(existing_doc)
                    candidate_doc['source_receipts'] = merged_receipts
                    next_obs = existing_obs
                else:
                    skipped += 1
                    continue

                if candidate_doc == existing_doc and next_obs == existing_obs:
                    skipped += 1
                    continue
                connection.execute(
                    """UPDATE capstone_gateway_map_items
                       SET document = %s, observed_at = %s
                       WHERE workspace = %s AND connection = %s AND instance = %s
                         AND category = %s AND identity = %s""",
                    (Jsonb(candidate_doc), next_obs, *scope, category, identity),
                )
                updated += 1

            total_row = connection.execute("SELECT count(*) AS total FROM capstone_gateway_map_items").fetchone()
            total_pg_rows = int(total_row['total']) if total_row is not None else 0
        return {'imported': imported, 'updated': updated, 'skipped': skipped, 'total_pg_rows': total_pg_rows}

    def import_sqlite_session_calls(self, sqlite_path: Path) -> dict[str, int]:
        path = Path(sqlite_path)
        if not path.is_file():
            raise FileNotFoundError(f'SQLite session calls not found: {path}')
        with closing(sqlite3.connect(path, timeout=10)) as db:
            tables = {
                row[0]
                for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if 'session_calls' not in tables:
                return {'imported': 0, 'skipped': 0, 'total_pg_rows': 0}
            sqlite_rows = db.execute(
                """SELECT workspace, thread_id, attempt_id, operation, binding, digest, client_call_id
                   FROM session_calls ORDER BY rowid ASC"""
            ).fetchall()

        imported = 0
        skipped = 0
        for workspace, thread_id, attempt_id, operation, binding_raw, digest, client_call_id in sqlite_rows:
            inserted = self.record_session_call(
                workspace=str(workspace),
                thread_id=str(thread_id),
                attempt_id=str(attempt_id),
                operation=str(operation),
                binding=json.loads(binding_raw),
                digest=str(digest),
                client_call_id=str(client_call_id),
            )
            if inserted:
                imported += 1
            else:
                skipped += 1
        with self._connect() as connection:
            total_row = connection.execute("SELECT count(*) AS total FROM capstone_gateway_session_calls").fetchone()
            total_pg_rows = int(total_row['total']) if total_row is not None else 0
        return {'imported': imported, 'skipped': skipped, 'total_pg_rows': total_pg_rows}
