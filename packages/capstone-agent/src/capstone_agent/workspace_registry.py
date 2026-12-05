"""PostgreSQL and in-memory registry for managed workspaces."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, timezone
import threading
from typing import Any, Mapping, cast
import unicodedata

import psycopg
from psycopg.rows import dict_row

from .database_connect import DatabaseConnectionPool
from .workspace_scope import DEFAULT_WORKSPACE, workspace_name

DEFAULT_DISPLAY_NAME = '默认工作空间'

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_workspaces (
    name text PRIMARY KEY,
    display_name text NOT NULL,
    description text NOT NULL DEFAULT '',
    is_default boolean NOT NULL DEFAULT false,
    archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS capstone_workspaces_single_default_idx
    ON capstone_workspaces (is_default) WHERE is_default = true;
"""


class WorkspaceAlreadyExists(ValueError):
    """Raised when creating a workspace whose normalized name already exists."""


class WorkspaceNotFound(KeyError):
    """Raised when referencing a workspace that does not exist."""


class WorkspacePolicyError(ValueError):
    """Raised when a workspace lifecycle rule forbids an operation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _default_label(name: str) -> str:
    return DEFAULT_DISPLAY_NAME if name == DEFAULT_WORKSPACE else name


def _validate_new_workspace_name(value: Any) -> str:
    if not isinstance(value, str):
        raise WorkspacePolicyError('workspace_name_invalid', '工作空间名称无效。')
    try:
        normalized = workspace_name(value)
    except ValueError as error:
        raise WorkspacePolicyError('workspace_name_invalid', '工作空间名称需为 1—128 个有效字符。') from error
    if '/' in normalized:
        raise WorkspacePolicyError('workspace_name_invalid', '工作空间名称不能包含斜杠 “/”。')
    return normalized


def _validate_display_name(value: Any) -> str:
    if not isinstance(value, str) or any(unicodedata.category(c) in {'Cc', 'Cf', 'Cs'} for c in value):
        raise ValueError('显示名称包含无效字符。')
    normalized = unicodedata.normalize('NFC', value.strip())
    if not normalized or len(normalized) > 128 or len(normalized.encode('utf-8')) > 512:
        raise ValueError('显示名称需为 1—128 个字符。')
    return normalized


def _validate_description(value: Any) -> str:
    if not isinstance(value, str) or any(unicodedata.category(c) in {'Cc', 'Cf', 'Cs'} for c in value):
        raise ValueError('说明包含无效字符。')
    normalized = unicodedata.normalize('NFC', value.strip())
    if len(normalized) > 500 or len(normalized.encode('utf-8')) > 2000:
        raise ValueError('说明长度不能超过 500 个字符。')
    return normalized


def _iso_timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    if isinstance(value, str):
        return value
    return datetime.now(timezone.utc).isoformat()


def _project_workspace_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        'name': str(row['name']),
        'display_name': str(row['display_name']),
        'description': str(row.get('description') or ''),
        'is_default': bool(row['is_default']),
        'archived': bool(row['archived']),
        'thread_count': int(row.get('thread_count') or 0),
        'created_at': _iso_timestamp(row.get('created_at')),
        'updated_at': _iso_timestamp(row.get('updated_at')),
    }


def _threads_table_exists(connection: psycopg.Connection[dict[str, Any]]) -> bool:
    row = connection.execute("SELECT to_regclass('capstone_threads') AS reg").fetchone()
    return bool(row and row['reg'] is not None)


def _query_workspaces(
    connection: psycopg.Connection[dict[str, Any]],
    *,
    name: str | None = None,
    include_archived: bool = True,
) -> list[dict[str, Any]]:
    has_threads = _threads_table_exists(connection)
    params = (name, name, include_archived)
    if has_threads:
        rows = connection.execute(
            """
            SELECT w.name, w.display_name, w.description, w.is_default, w.archived,
                   w.created_at, w.updated_at, COALESCE(tc.cnt, 0) AS thread_count
            FROM capstone_workspaces w
            LEFT JOIN (
                SELECT workspace_name, COUNT(*)::int AS cnt
                FROM capstone_threads
                WHERE archived = false
                GROUP BY workspace_name
            ) tc ON tc.workspace_name = w.name
            WHERE (%s::text IS NULL OR w.name = %s)
              AND (%s OR NOT w.archived)
            ORDER BY w.is_default DESC, w.archived ASC, w.created_at ASC, w.name ASC
            """,
            params,
        ).fetchall()
    else:
        rows = connection.execute(
            """
            SELECT w.name, w.display_name, w.description, w.is_default, w.archived,
                   w.created_at, w.updated_at, 0 AS thread_count
            FROM capstone_workspaces w
            WHERE (%s::text IS NULL OR w.name = %s)
              AND (%s OR NOT w.archived)
            ORDER BY w.is_default DESC, w.archived ASC, w.created_at ASC, w.name ASC
            """,
            params,
        ).fetchall()
    return [_project_workspace_row(item) for item in rows]


class PostgresWorkspaceStore:
    """PostgreSQL-backed workspace metadata store shared across execution lanes."""

    def __init__(self, dsn: str) -> None:
        if not dsn:
            raise ValueError('database URL is required')
        self.dsn = dsn
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-workspaces-schema/1'))")
            connection.execute(SCHEMA)
            connection.execute(
                """INSERT INTO capstone_workspaces (name, display_name, description, is_default, archived)
                   VALUES (%s, %s, '', false, false)
                   ON CONFLICT (name) DO NOTHING""",
                (DEFAULT_WORKSPACE, DEFAULT_DISPLAY_NAME),
            )
            if _threads_table_exists(connection):
                connection.execute(
                    """INSERT INTO capstone_workspaces (name, display_name, description, is_default, archived)
                       SELECT DISTINCT t.workspace_name,
                              CASE WHEN t.workspace_name = %s THEN %s ELSE t.workspace_name END,
                              '',
                              false,
                              false
                       FROM capstone_threads t
                       WHERE t.workspace_name IS NOT NULL AND t.workspace_name <> ''
                       ON CONFLICT (name) DO NOTHING""",
                    (DEFAULT_WORKSPACE, DEFAULT_DISPLAY_NAME),
                )
            current_default = connection.execute(
                'SELECT name FROM capstone_workspaces WHERE is_default = true LIMIT 1'
            ).fetchone()
            if current_default is None:
                fallback = connection.execute(
                    """SELECT name FROM capstone_workspaces
                       WHERE NOT archived
                       ORDER BY (name = %s) DESC, created_at ASC, name ASC
                       LIMIT 1 FOR UPDATE""",
                    (DEFAULT_WORKSPACE,),
                ).fetchone()
                if fallback is not None:
                    connection.execute(
                        'UPDATE capstone_workspaces SET is_default = true, updated_at = now() WHERE name = %s',
                        (fallback['name'],),
                    )

    def default_workspace_name(self) -> str:
        with self._connect() as connection:
            row = connection.execute(
                'SELECT name FROM capstone_workspaces WHERE is_default = true AND NOT archived LIMIT 1'
            ).fetchone()
        return str(row['name']) if row is not None else DEFAULT_WORKSPACE

    def ensure_workspace(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO capstone_workspaces (name, display_name, description, is_default, archived)
                   VALUES (%s, %s, '', false, false)
                   ON CONFLICT (name) DO NOTHING""",
                (normalized, _default_label(normalized)),
            )
            items = _query_workspaces(connection, name=normalized)
        assert items
        return items[0]

    def list_workspaces(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._connect() as connection:
            return _query_workspaces(connection, include_archived=include_archived)

    def get_workspace(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._connect() as connection:
            items = _query_workspaces(connection, name=normalized)
        if not items:
            raise WorkspaceNotFound(normalized)
        return items[0]

    def create_workspace(
        self,
        *,
        name: str,
        display_name: str | None = None,
        description: str = '',
    ) -> dict[str, Any]:
        normalized = _validate_new_workspace_name(name)
        label = _validate_display_name(display_name) if display_name is not None else _default_label(normalized)
        notes = _validate_description(description)
        with self._connect() as connection:
            try:
                connection.execute(
                    """INSERT INTO capstone_workspaces (name, display_name, description, is_default, archived)
                       VALUES (%s, %s, %s, false, false)""",
                    (normalized, label, notes),
                )
            except psycopg.errors.UniqueViolation as error:
                raise WorkspaceAlreadyExists(normalized) from error
            items = _query_workspaces(connection, name=normalized)
        assert items
        return items[0]

    def update_workspace(
        self,
        name: str,
        *,
        display_name: str | None = None,
        description: str | None = None,
        archived: bool | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        if archived is not None and type(archived) is not bool:
            raise ValueError('归档标志无效。')
        next_label = _validate_display_name(display_name) if display_name is not None else None
        next_desc = _validate_description(description) if description is not None else None
        with self._connect() as connection:
            row = connection.execute(
                'SELECT name, is_default, archived FROM capstone_workspaces WHERE name = %s FOR UPDATE',
                (normalized,),
            ).fetchone()
            if row is None:
                raise WorkspaceNotFound(normalized)
            if archived is True and bool(row['is_default']):
                raise WorkspacePolicyError(
                    'workspace_default_cannot_archive',
                    '默认工作空间不可归档，请先切换其他工作空间为默认。',
                )
            connection.execute(
                """UPDATE capstone_workspaces
                   SET display_name = COALESCE(%s, display_name),
                       description = COALESCE(%s, description),
                       archived = COALESCE(%s, archived),
                       updated_at = now()
                   WHERE name = %s""",
                (next_label, next_desc, archived, normalized),
            )
            items = _query_workspaces(connection, name=normalized)
        assert items
        return items[0]

    def set_default(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._connect() as connection:
            locked = connection.execute(
                """SELECT name, archived, is_default
                   FROM capstone_workspaces
                   WHERE is_default = true OR name = %s
                   FOR UPDATE""",
                (normalized,),
            ).fetchall()
            target = next((item for item in locked if item['name'] == normalized), None)
            if target is None:
                raise WorkspaceNotFound(normalized)
            if bool(target['archived']):
                raise WorkspacePolicyError(
                    'workspace_archived_cannot_be_default',
                    '已归档的工作空间不能设为默认。',
                )
            connection.execute(
                'UPDATE capstone_workspaces SET is_default = false, updated_at = now() WHERE is_default = true AND name <> %s',
                (normalized,),
            )
            connection.execute(
                'UPDATE capstone_workspaces SET is_default = true, updated_at = now() WHERE name = %s',
                (normalized,),
            )
            items = _query_workspaces(connection, name=normalized)
        assert items
        return items[0]


class InMemoryWorkspaceStore:
    """In-memory workspace store with parity semantics for unit tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        now = datetime.now(timezone.utc).isoformat()
        self._items: dict[str, dict[str, Any]] = {
            DEFAULT_WORKSPACE: {
                'name': DEFAULT_WORKSPACE,
                'display_name': DEFAULT_DISPLAY_NAME,
                'description': '',
                'is_default': True,
                'archived': False,
                'thread_count': 0,
                'created_at': now,
                'updated_at': now,
            }
        }

    def initialize(self) -> None:
        return None

    def default_workspace_name(self) -> str:
        with self._lock:
            for item in self._items.values():
                if item['is_default'] and not item['archived']:
                    return str(item['name'])
            return DEFAULT_WORKSPACE

    def ensure_workspace(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._lock:
            existing = self._items.get(normalized)
            if existing is None:
                now = datetime.now(timezone.utc).isoformat()
                existing = {
                    'name': normalized,
                    'display_name': _default_label(normalized),
                    'description': '',
                    'is_default': False,
                    'archived': False,
                    'thread_count': 0,
                    'created_at': now,
                    'updated_at': now,
                }
                self._items[normalized] = existing
            return dict(existing)

    def list_workspaces(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                dict(item) for item in self._items.values()
                if include_archived or not item['archived']
            ]
            items.sort(key=lambda item: (
                not item['is_default'],
                bool(item['archived']),
                item['created_at'],
                item['name'],
            ))
            return items

    def get_workspace(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            return dict(item)

    def create_workspace(
        self,
        *,
        name: str,
        display_name: str | None = None,
        description: str = '',
    ) -> dict[str, Any]:
        normalized = _validate_new_workspace_name(name)
        label = _validate_display_name(display_name) if display_name is not None else _default_label(normalized)
        notes = _validate_description(description)
        with self._lock:
            if normalized in self._items:
                raise WorkspaceAlreadyExists(normalized)
            now = datetime.now(timezone.utc).isoformat()
            item = {
                'name': normalized,
                'display_name': label,
                'description': notes,
                'is_default': False,
                'archived': False,
                'thread_count': 0,
                'created_at': now,
                'updated_at': now,
            }
            self._items[normalized] = item
            return dict(item)

    def update_workspace(
        self,
        name: str,
        *,
        display_name: str | None = None,
        description: str | None = None,
        archived: bool | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        if archived is not None and type(archived) is not bool:
            raise ValueError('归档标志无效。')
        next_label = _validate_display_name(display_name) if display_name is not None else None
        next_desc = _validate_description(description) if description is not None else None
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            if archived is True and item['is_default']:
                raise WorkspacePolicyError(
                    'workspace_default_cannot_archive',
                    '默认工作空间不可归档，请先切换其他工作空间为默认。',
                )
            if next_label is not None:
                item['display_name'] = next_label
            if next_desc is not None:
                item['description'] = next_desc
            if archived is not None:
                item['archived'] = archived
            item['updated_at'] = datetime.now(timezone.utc).isoformat()
            return dict(item)

    def set_default(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._lock:
            target = self._items.get(normalized)
            if target is None:
                raise WorkspaceNotFound(normalized)
            if target['archived']:
                raise WorkspacePolicyError(
                    'workspace_archived_cannot_be_default',
                    '已归档的工作空间不能设为默认。',
                )
            now = datetime.now(timezone.utc).isoformat()
            for item in self._items.values():
                if item['is_default'] and item['name'] != normalized:
                    item['is_default'] = False
                    item['updated_at'] = now
            target['is_default'] = True
            target['updated_at'] = now
            return dict(target)
