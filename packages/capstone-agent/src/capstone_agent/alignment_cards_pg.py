"""PostgreSQL-backed alignment cards, shared by the API and every worker."""

from __future__ import annotations

from contextlib import AbstractContextManager
import json
from typing import Any, Mapping, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .alignment_memory import MAX_CARDS_PER_SCOPE, _now, _scope, card_identity, checked_card_candidate
from .database_connect import DatabaseConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_alignment_cards (
    seq bigserial PRIMARY KEY,
    workspace text NOT NULL,
    connection text NOT NULL,
    instance text NOT NULL,
    card_id text NOT NULL,
    document jsonb NOT NULL,
    hit_count integer NOT NULL DEFAULT 0,
    updated_at text NOT NULL,
    UNIQUE (workspace, connection, instance, card_id)
);
CREATE INDEX IF NOT EXISTS capstone_alignment_cards_scope_idx
    ON capstone_alignment_cards (workspace, connection, instance, updated_at DESC, seq DESC);
"""


class PostgresAlignmentCardStore:
    """Workspace alignment cards, isolated by workspace, connection and instance."""

    def __init__(self, dsn: str, *, max_cards: int = MAX_CARDS_PER_SCOPE) -> None:
        if not dsn:
            raise ValueError('database URL is required')
        self.dsn = dsn
        self.max_cards = max_cards
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-alignment-cards-schema/1'))")
            connection.execute(SCHEMA)

    def save(self, workspace: str, binding: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
        scope = _scope(workspace, binding)
        checked = checked_card_candidate(candidate)
        card_id = card_identity(scope, checked)
        stamp = _now()
        document = {**checked, 'card_id': card_id, 'updated_at': stamp}
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f'alignment:{scope[0]}:{scope[1]}:{scope[2]}',))
            connection.execute(
                """INSERT INTO capstone_alignment_cards (workspace, connection, instance, card_id, document, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (workspace, connection, instance, card_id)
                   DO UPDATE SET document = EXCLUDED.document, updated_at = EXCLUDED.updated_at""",
                (*scope, card_id, Jsonb(document), stamp),
            )
            connection.execute(
                """DELETE FROM capstone_alignment_cards
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   AND card_id NOT IN (SELECT card_id FROM capstone_alignment_cards
                       WHERE workspace = %s AND connection = %s AND instance = %s
                       ORDER BY updated_at DESC, seq DESC LIMIT %s)""",
                (*scope, *scope, self.max_cards),
            )
            row = connection.execute(
                """SELECT hit_count FROM capstone_alignment_cards
                   WHERE workspace = %s AND connection = %s AND instance = %s AND card_id = %s""",
                (*scope, card_id),
            ).fetchone()
        return {**document, 'hit_count': int(row['hit_count']) if row else 0}

    def list(self, workspace: str, binding: Mapping[str, Any], limit: int = 50) -> list[dict[str, Any]]:
        scope = _scope(workspace, binding)
        if type(limit) is not int or limit < 1:
            raise ValueError('invalid card limit')
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT document, hit_count FROM capstone_alignment_cards
                   WHERE workspace = %s AND connection = %s AND instance = %s
                   ORDER BY updated_at DESC, seq DESC LIMIT %s""",
                (*scope, min(limit, MAX_CARDS_PER_SCOPE)),
            ).fetchall()
        return [{**dict(row['document']), 'hit_count': int(row['hit_count'])} for row in rows]

    def delete(self, workspace: str, binding: Mapping[str, Any], card_id: str) -> bool:
        scope = _scope(workspace, binding)
        with self._connect() as connection:
            cursor = connection.execute(
                """DELETE FROM capstone_alignment_cards
                   WHERE workspace = %s AND connection = %s AND instance = %s AND card_id = %s""",
                (*scope, str(card_id)),
            )
        return cursor.rowcount > 0

    def touch(self, workspace: str, binding: Mapping[str, Any], card_ids) -> None:
        scope = _scope(workspace, binding)
        with self._connect() as connection:
            for card_id in list(dict.fromkeys(card_ids))[:50]:
                connection.execute(
                    """UPDATE capstone_alignment_cards SET hit_count = hit_count + 1
                       WHERE workspace = %s AND connection = %s AND instance = %s AND card_id = %s""",
                    (*scope, str(card_id)),
                )
