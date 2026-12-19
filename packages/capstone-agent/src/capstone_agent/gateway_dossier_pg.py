"""PostgreSQL-backed gateway instance dossier (verified recipes & data quirks)."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Mapping, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .database_connect import DatabaseConnectionPool
from .gateway_instance_dossier import (
    MAX_QUIRKS_PER_SCOPE,
    MAX_RECIPES_PER_SCOPE,
    _checked_scope,
    _clean_text,
    _now,
    extract_dossier_observations,
    merge_dossier_item,
    reconcile_item_revision,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_gateway_dossier_items (
    seq bigserial PRIMARY KEY,
    workspace text NOT NULL,
    connection text NOT NULL,
    instance text NOT NULL,
    kind text NOT NULL,
    item_id text NOT NULL,
    document jsonb NOT NULL,
    updated_at text NOT NULL,
    UNIQUE (workspace, connection, instance, kind, item_id)
);
CREATE INDEX IF NOT EXISTS capstone_gateway_dossier_scope_idx
    ON capstone_gateway_dossier_items (workspace, connection, instance, kind, updated_at DESC, seq DESC);
"""


class PostgresGatewayDossierStore:
    """Shared PostgreSQL dossier ledger across API and worker lanes."""

    def __init__(self, dsn: str) -> None:
        if not dsn:
            raise ValueError('database URL is required')
        self.dsn = dsn
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-gateway-dossier-schema/1'))")
            connection.execute(SCHEMA)

    def observe(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        content: Mapping[str, Any],
        receipt: Mapping[str, Any],
        *,
        call_trace: Mapping[str, Any] | None = None,
        catalog_revision: str | None = None,
        thread_id: str | None = None,
    ) -> int:
        scope = _checked_scope(workspace, binding)
        extracted = extract_dossier_observations(
            content, receipt, call_trace=call_trace, catalog_revision=catalog_revision, thread_id=thread_id
        )
        recipes = extracted['recipes']
        quirks = extracted['quirks']
        invalidate_tools = set(extracted['invalidate_tools'])
        if not recipes and not quirks and not invalidate_tools:
            return 0
        written = 0
        stamp = _now()
        with self._connect() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f'gwdossier:{scope[0]}:{scope[1]}:{scope[2]}',),
            )
            for tool in invalidate_tools:
                rows = connection.execute(
                    """SELECT item_id, document FROM capstone_gateway_dossier_items
                       WHERE workspace = %s AND connection = %s AND instance = %s AND kind = 'recipe'""",
                    scope,
                ).fetchall()
                for row in rows:
                    doc = dict(row['document'])
                    if doc.get('tool') == tool and doc.get('status') != 'needs_revalidation':
                        doc['status'] = 'needs_revalidation'
                        connection.execute(
                            """UPDATE capstone_gateway_dossier_items SET document = %s, updated_at = %s
                               WHERE workspace = %s AND connection = %s AND instance = %s
                               AND kind = 'recipe' AND item_id = %s""",
                            (Jsonb(doc), stamp, *scope, row['item_id']),
                        )
                        written += 1

            for kind, items, cap in (('recipe', recipes, MAX_RECIPES_PER_SCOPE), ('quirk', quirks, MAX_QUIRKS_PER_SCOPE)):
                for item in items:
                    row = connection.execute(
                        """SELECT document FROM capstone_gateway_dossier_items
                           WHERE workspace = %s AND connection = %s AND instance = %s
                           AND kind = %s AND item_id = %s""",
                        (*scope, kind, item['id']),
                    ).fetchone()
                    existing = dict(row['document']) if row else None
                    merged = merge_dossier_item(existing, item)
                    connection.execute(
                        """INSERT INTO capstone_gateway_dossier_items
                           (workspace, connection, instance, kind, item_id, document, updated_at)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (workspace, connection, instance, kind, item_id)
                           DO UPDATE SET document = EXCLUDED.document, updated_at = EXCLUDED.updated_at""",
                        (*scope, kind, item['id'], Jsonb(merged), stamp),
                    )
                    written += 1
                if items:
                    connection.execute(
                        """DELETE FROM capstone_gateway_dossier_items
                           WHERE workspace = %s AND connection = %s AND instance = %s AND kind = %s
                           AND item_id NOT IN (
                               SELECT item_id FROM capstone_gateway_dossier_items
                               WHERE workspace = %s AND connection = %s AND instance = %s AND kind = %s
                               ORDER BY updated_at DESC, seq DESC LIMIT %s
                           )""",
                        (*scope, kind, *scope, kind, cap),
                    )
        return written

    def list_items(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        *,
        kind: str | None = None,
        current_catalog_revision: str | None = None,
        limit: int = 100,
    ) -> dict[str, list[dict[str, Any]]]:
        scope = _checked_scope(workspace, binding)
        limit = max(1, min(int(limit), 200))
        with self._connect() as connection:
            if kind in ('recipe', 'quirk'):
                rows = connection.execute(
                    """SELECT kind, document FROM capstone_gateway_dossier_items
                       WHERE workspace = %s AND connection = %s AND instance = %s AND kind = %s
                       ORDER BY updated_at DESC, seq DESC LIMIT %s""",
                    (*scope, kind, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """SELECT kind, document FROM capstone_gateway_dossier_items
                       WHERE workspace = %s AND connection = %s AND instance = %s
                       ORDER BY updated_at DESC, seq DESC LIMIT %s""",
                    (*scope, limit * 2),
                ).fetchall()
        recipes: list[dict[str, Any]] = []
        quirks: list[dict[str, Any]] = []
        for row in rows:
            doc = reconcile_item_revision(dict(row['document']), current_catalog_revision)
            if row['kind'] == 'recipe':
                recipes.append(doc)
            elif row['kind'] == 'quirk':
                quirks.append(doc)
        recipes.sort(key=lambda d: (not bool(d.get('pinned')), d.get('status') == 'needs_revalidation', -int(d.get('hit_count') or 0)))
        quirks.sort(key=lambda d: (not bool(d.get('pinned')), d.get('status') == 'needs_revalidation', -int(d.get('observed_count') or 0)))
        return {'recipes': recipes[:limit], 'quirks': quirks[:limit]}

    def update_item(
        self,
        workspace: str,
        binding: Mapping[str, Any],
        kind: str,
        item_id: str,
        patch: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        if kind not in ('recipe', 'quirk'):
            raise ValueError('invalid dossier item kind')
        scope = _checked_scope(workspace, binding)
        stamp = _now()
        with self._connect() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f'gwdossier:{scope[0]}:{scope[1]}:{scope[2]}',),
            )
            row = connection.execute(
                """SELECT document FROM capstone_gateway_dossier_items
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   AND kind = %s AND item_id = %s""",
                (*scope, kind, item_id),
            ).fetchone()
            if not row:
                return None
            doc = dict(row['document'])
            if 'pinned' in patch:
                doc['pinned'] = bool(patch['pinned'])
            if 'user_note' in patch:
                note = _clean_text(patch['user_note'], 300) if patch['user_note'] else None
                if note:
                    doc['user_note'] = note
                else:
                    doc.pop('user_note', None)
            if 'status' in patch and patch['status'] in ('active', 'needs_revalidation'):
                doc['status'] = patch['status']
            connection.execute(
                """UPDATE capstone_gateway_dossier_items SET document = %s, updated_at = %s
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   AND kind = %s AND item_id = %s""",
                (Jsonb(doc), stamp, *scope, kind, item_id),
            )
            return doc

    def delete_item(self, workspace: str, binding: Mapping[str, Any], kind: str, item_id: str) -> bool:
        if kind not in ('recipe', 'quirk'):
            raise ValueError('invalid dossier item kind')
        scope = _checked_scope(workspace, binding)
        with self._connect() as connection:
            cursor = connection.execute(
                """DELETE FROM capstone_gateway_dossier_items
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   AND kind = %s AND item_id = %s""",
                (*scope, kind, item_id),
            )
        return cursor.rowcount > 0

    def counts(self, workspace: str, binding: Mapping[str, Any]) -> dict[str, int]:
        scope = _checked_scope(workspace, binding)
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT kind, COUNT(*) AS n FROM capstone_gateway_dossier_items
                   WHERE workspace = %s AND connection = %s AND instance = %s GROUP BY kind""",
                scope,
            ).fetchall()
        out = {'recipes': 0, 'quirks': 0}
        for row in rows:
            if row['kind'] == 'recipe':
                out['recipes'] = int(row['n'])
            elif row['kind'] == 'quirk':
                out['quirks'] = int(row['n'])
        return out
