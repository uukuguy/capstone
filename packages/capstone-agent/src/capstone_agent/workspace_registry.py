"""PostgreSQL and in-memory registry for managed workspaces, visibility, and RBAC."""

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
VALID_VISIBILITIES = frozenset({'private', 'shared'})
VALID_MEMBER_ROLES = frozenset({'owner', 'editor', 'viewer'})

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_workspaces (
    name text PRIMARY KEY,
    display_name text NOT NULL,
    description text NOT NULL DEFAULT '',
    is_default boolean NOT NULL DEFAULT false,
    archived boolean NOT NULL DEFAULT false,
    visibility text DEFAULT 'shared',
    owner_user_id text,
    is_personal boolean DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS visibility text DEFAULT 'shared';
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS owner_user_id text;
ALTER TABLE capstone_workspaces ADD COLUMN IF NOT EXISTS is_personal boolean DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS capstone_workspaces_single_default_idx
    ON capstone_workspaces (is_default) WHERE is_default = true;

CREATE TABLE IF NOT EXISTS capstone_workspace_members (
    workspace_name text NOT NULL REFERENCES capstone_workspaces(name) ON DELETE CASCADE,
    user_id text NOT NULL,
    role text NOT NULL DEFAULT 'viewer',
    added_by text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workspace_name, user_id)
);
CREATE INDEX IF NOT EXISTS capstone_workspace_members_user_idx
    ON capstone_workspace_members (user_id, workspace_name);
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


def _validate_visibility(value: Any) -> str:
    if not isinstance(value, str) or value not in VALID_VISIBILITIES:
        raise WorkspacePolicyError('workspace_visibility_invalid', '可见性必须为 private 或 shared。')
    return value


def _validate_member_role(value: Any) -> str:
    if not isinstance(value, str) or value not in VALID_MEMBER_ROLES:
        raise WorkspacePolicyError('workspace_member_role_invalid', '成员角色必须为 owner、editor 或 viewer。')
    return value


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
        'visibility': str(row.get('visibility') or 'shared'),
        'owner_user_id': row.get('owner_user_id'),
        'is_personal': bool(row.get('is_personal')),
        'member_count': int(row.get('member_count') or 0),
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
    thread_join = (
        """
        LEFT JOIN (
            SELECT workspace_name, COUNT(*)::int AS cnt
            FROM capstone_threads
            WHERE archived = false
            GROUP BY workspace_name
        ) tc ON tc.workspace_name = w.name
        """
        if has_threads
        else ''
    )
    thread_col = 'COALESCE(tc.cnt, 0)' if has_threads else '0'
    rows = connection.execute(
        f"""
        SELECT w.name, w.display_name, w.description, w.is_default, w.archived,
               COALESCE(w.visibility, 'shared') AS visibility,
               w.owner_user_id,
               COALESCE(w.is_personal, false) AS is_personal,
               COALESCE(mc.cnt, 0) AS member_count,
               w.created_at, w.updated_at, {thread_col} AS thread_count
        FROM capstone_workspaces w
        LEFT JOIN (
            SELECT workspace_name, COUNT(*)::int AS cnt
            FROM capstone_workspace_members
            GROUP BY workspace_name
        ) mc ON mc.workspace_name = w.name
        {thread_join}
        WHERE (%s::text IS NULL OR w.name = %s)
          AND (%s OR NOT w.archived)
        ORDER BY w.is_default DESC, w.archived ASC, w.created_at ASC, w.name ASC
        """,
        params,
    ).fetchall()
    return [_project_workspace_row(item) for item in rows]


def _personal_label(display_name: str, username: str) -> str:
    base = (display_name or username).strip()
    suffix = ' 的空间'
    max_prefix = 128 - len(suffix)
    return f'{base[:max_prefix]}{suffix}'


def _resolve_role_from_state(
    *,
    visibility: str,
    is_personal: bool,
    owner_user_id: str | None,
    member_role: str | None,
    member_count: int,
    user_id: str,
    is_admin: bool,
) -> str | None:
    if is_personal or visibility == 'private':
        if member_role is not None:
            return member_role
        if owner_user_id == user_id:
            return 'owner'
        # A visit uses the authenticated administrator's own identity. Do not
        # persist membership or grant settings access to another user's space.
        if is_personal and owner_user_id and is_admin:
            return 'editor'
        return None
    # Shared workspace
    if is_admin:
        return 'owner'
    if member_role is not None:
        return member_role
    if owner_user_id == user_id:
        return 'owner'
    # Legacy unowned shared workspaces remain open to authenticated members until claimed.
    if owner_user_id is None and member_count == 0:
        return 'editor'
    return None


class PostgresWorkspaceStore:
    """PostgreSQL-backed workspace metadata and RBAC store shared across execution lanes."""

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
                       WHERE NOT archived AND NOT COALESCE(is_personal, false)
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

    def ensure_personal_workspace(self, user_id: str, username: str, display_name: str) -> dict[str, Any]:
        label = _personal_label(display_name, username)
        base_name = f'personal-{username}'
        fallback_name = f'personal-{username}-{user_id[-6:]}'
        with self._connect() as connection:
            existing = connection.execute(
                """SELECT name FROM capstone_workspaces
                   WHERE COALESCE(is_personal, false) = true AND owner_user_id = %s
                   ORDER BY created_at ASC LIMIT 1""",
                (user_id,),
            ).fetchone()
            if existing is not None:
                ws_name = str(existing['name'])
            else:
                collision = connection.execute(
                    'SELECT name, owner_user_id, is_personal FROM capstone_workspaces WHERE name = %s',
                    (base_name,),
                ).fetchone()
                ws_name = fallback_name if collision is not None else base_name
                connection.execute(
                    """INSERT INTO capstone_workspaces (
                           name, display_name, description, is_default, archived,
                           visibility, owner_user_id, is_personal
                       ) VALUES (%s, %s, '个人专属私有工作空间', false, false, 'private', %s, true)
                       ON CONFLICT (name) DO NOTHING""",
                    (ws_name, label, user_id),
                )
            connection.execute(
                """INSERT INTO capstone_workspace_members (workspace_name, user_id, role, added_by)
                   VALUES (%s, %s, 'owner', %s)
                   ON CONFLICT (workspace_name, user_id) DO UPDATE SET role = 'owner', updated_at = now()""",
                (ws_name, user_id, user_id),
            )
            items = _query_workspaces(connection, name=ws_name)
        assert items
        return items[0]

    def list_workspaces(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._connect() as connection:
            return _query_workspaces(connection, include_archived=include_archived)

    def resolve_user_role(self, name: str, user_id: str, *, is_admin: bool = False) -> str | None:
        normalized = workspace_name(name)
        with self._connect() as connection:
            ws = connection.execute(
                """SELECT COALESCE(visibility, 'shared') AS visibility,
                          owner_user_id,
                          COALESCE(is_personal, false) AS is_personal
                   FROM capstone_workspaces WHERE name = %s""",
                (normalized,),
            ).fetchone()
            if ws is None:
                return None
            member = connection.execute(
                'SELECT role FROM capstone_workspace_members WHERE workspace_name = %s AND user_id = %s',
                (normalized, user_id),
            ).fetchone()
            cnt_row = connection.execute(
                'SELECT COUNT(*)::int AS cnt FROM capstone_workspace_members WHERE workspace_name = %s',
                (normalized,),
            ).fetchone()
        return _resolve_role_from_state(
            visibility=str(ws['visibility']),
            is_personal=bool(ws['is_personal']),
            owner_user_id=ws.get('owner_user_id'),
            member_role=str(member['role']) if member is not None else None,
            member_count=int(cnt_row['cnt']) if cnt_row is not None else 0,
            user_id=user_id,
            is_admin=is_admin,
        )

    def list_workspaces_for_user(
        self,
        user_id: str,
        *,
        is_admin: bool = False,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as connection:
            items = _query_workspaces(connection, include_archived=include_archived)
            member_rows = connection.execute(
                'SELECT workspace_name, role FROM capstone_workspace_members WHERE user_id = %s',
                (user_id,),
            ).fetchall()
        roles_by_ws = {str(r['workspace_name']): str(r['role']) for r in member_rows}
        visible: list[dict[str, Any]] = []
        for item in items:
            role = _resolve_role_from_state(
                visibility=item['visibility'],
                is_personal=item['is_personal'],
                owner_user_id=item['owner_user_id'],
                member_role=roles_by_ws.get(item['name']),
                member_count=item['member_count'],
                user_id=user_id,
                is_admin=is_admin,
            )
            if role is None:
                continue
            visible.append({**item, 'my_role': role})
        visible.sort(
            key=lambda item: (
                not (item['is_personal'] and item['owner_user_id'] == user_id),
                not item['is_default'],
                bool(item['archived']),
                item['created_at'],
                item['name'],
            )
        )
        return visible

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
        visibility: str = 'shared',
        owner_user_id: str | None = None,
    ) -> dict[str, Any]:
        normalized = _validate_new_workspace_name(name)
        label = _validate_display_name(display_name) if display_name is not None else _default_label(normalized)
        notes = _validate_description(description)
        vis = _validate_visibility(visibility)
        with self._connect() as connection:
            try:
                connection.execute(
                    """INSERT INTO capstone_workspaces (
                           name, display_name, description, is_default, archived,
                           visibility, owner_user_id, is_personal
                       ) VALUES (%s, %s, %s, false, false, %s, %s, false)""",
                    (normalized, label, notes, vis, owner_user_id),
                )
            except psycopg.errors.UniqueViolation as error:
                raise WorkspaceAlreadyExists(normalized) from error
            if owner_user_id:
                connection.execute(
                    """INSERT INTO capstone_workspace_members (workspace_name, user_id, role, added_by)
                       VALUES (%s, %s, 'owner', %s)
                       ON CONFLICT (workspace_name, user_id) DO UPDATE SET role = 'owner', updated_at = now()""",
                    (normalized, owner_user_id, owner_user_id),
                )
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
        visibility: str | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        if archived is not None and type(archived) is not bool:
            raise ValueError('归档标志无效。')
        next_label = _validate_display_name(display_name) if display_name is not None else None
        next_desc = _validate_description(description) if description is not None else None
        next_vis = _validate_visibility(visibility) if visibility is not None else None
        with self._connect() as connection:
            row = connection.execute(
                """SELECT name, is_default, archived, COALESCE(is_personal, false) AS is_personal
                   FROM capstone_workspaces WHERE name = %s FOR UPDATE""",
                (normalized,),
            ).fetchone()
            if row is None:
                raise WorkspaceNotFound(normalized)
            if archived is True and bool(row['is_personal']):
                raise WorkspacePolicyError(
                    'workspace_personal_cannot_archive',
                    '个人私有空间不可归档。',
                )
            if next_vis == 'shared' and bool(row['is_personal']):
                raise WorkspacePolicyError(
                    'workspace_personal_must_be_private',
                    '个人私有空间不可改为共享空间。',
                )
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
                       visibility = COALESCE(%s, visibility),
                       updated_at = now()
                   WHERE name = %s""",
                (next_label, next_desc, archived, next_vis, normalized),
            )
            items = _query_workspaces(connection, name=normalized)
        assert items
        return items[0]

    def set_default(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._connect() as connection:
            locked = connection.execute(
                """SELECT name, archived, is_default, COALESCE(is_personal, false) AS is_personal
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
            if bool(target['is_personal']):
                raise WorkspacePolicyError(
                    'workspace_personal_cannot_be_global_default',
                    '个人私有空间不能设为全局默认空间。',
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

    def list_members(self, name: str) -> list[dict[str, Any]]:
        normalized = workspace_name(name)
        with self._connect() as connection:
            ws = connection.execute('SELECT name FROM capstone_workspaces WHERE name = %s', (normalized,)).fetchone()
            if ws is None:
                raise WorkspaceNotFound(normalized)
            has_accounts = connection.execute("SELECT to_regclass('capstone_accounts') AS reg").fetchone()
            if has_accounts and has_accounts['reg'] is not None:
                rows = connection.execute(
                    """SELECT m.workspace_name, m.user_id, m.role, m.added_by, m.created_at, m.updated_at,
                              a.username, a.display_name
                       FROM capstone_workspace_members m
                       LEFT JOIN capstone_accounts a ON a.user_id = m.user_id
                       WHERE m.workspace_name = %s
                       ORDER BY (m.role = 'owner') DESC, (m.role = 'editor') DESC, m.created_at ASC""",
                    (normalized,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """SELECT workspace_name, user_id, role, added_by, created_at, updated_at,
                              NULL::text AS username, NULL::text AS display_name
                       FROM capstone_workspace_members
                       WHERE workspace_name = %s
                       ORDER BY (role = 'owner') DESC, (role = 'editor') DESC, created_at ASC""",
                    (normalized,),
                ).fetchall()
        return [
            {
                'workspace_name': str(row['workspace_name']),
                'user_id': str(row['user_id']),
                'username': row.get('username'),
                'display_name': row.get('display_name'),
                'role': str(row['role']),
                'added_by': row.get('added_by'),
                'created_at': _iso_timestamp(row.get('created_at')),
                'updated_at': _iso_timestamp(row.get('updated_at')),
            }
            for row in rows
        ]

    def upsert_member(
        self,
        name: str,
        user_id: str,
        role: str,
        *,
        added_by: str | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        clean_role = _validate_member_role(role)
        with self._connect() as connection:
            ws = connection.execute(
                """SELECT name, owner_user_id, COALESCE(is_personal, false) AS is_personal
                   FROM capstone_workspaces WHERE name = %s FOR UPDATE""",
                (normalized,),
            ).fetchone()
            if ws is None:
                raise WorkspaceNotFound(normalized)
            if bool(ws['is_personal']) and user_id != ws.get('owner_user_id'):
                raise WorkspacePolicyError(
                    'workspace_personal_single_owner',
                    '个人私有空间不支持添加其他成员。',
                )
            existing = connection.execute(
                'SELECT role FROM capstone_workspace_members WHERE workspace_name = %s AND user_id = %s FOR UPDATE',
                (normalized, user_id),
            ).fetchone()
            if existing is not None and existing['role'] == 'owner' and clean_role != 'owner':
                other_owner = connection.execute(
                    """SELECT 1 FROM capstone_workspace_members
                       WHERE workspace_name = %s AND role = 'owner' AND user_id <> %s LIMIT 1""",
                    (normalized, user_id),
                ).fetchone()
                if other_owner is None:
                    raise WorkspacePolicyError(
                        'workspace_last_owner_required',
                        '工作空间至少需要保留一位所有者。',
                    )
            connection.execute(
                """INSERT INTO capstone_workspace_members (workspace_name, user_id, role, added_by)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (workspace_name, user_id)
                   DO UPDATE SET role = EXCLUDED.role, added_by = COALESCE(EXCLUDED.added_by, capstone_workspace_members.added_by), updated_at = now()""",
                (normalized, user_id, clean_role, added_by),
            )
            if clean_role == 'owner' and ws.get('owner_user_id') is None:
                connection.execute(
                    'UPDATE capstone_workspaces SET owner_user_id = %s, updated_at = now() WHERE name = %s',
                    (user_id, normalized),
                )
        members = self.list_members(normalized)
        found = next(item for item in members if item['user_id'] == user_id)
        return found

    def remove_member(self, name: str, user_id: str) -> None:
        normalized = workspace_name(name)
        with self._connect() as connection:
            ws = connection.execute(
                """SELECT name, owner_user_id, COALESCE(is_personal, false) AS is_personal
                   FROM capstone_workspaces WHERE name = %s FOR UPDATE""",
                (normalized,),
            ).fetchone()
            if ws is None:
                raise WorkspaceNotFound(normalized)
            if bool(ws['is_personal']):
                raise WorkspacePolicyError(
                    'workspace_personal_single_owner',
                    '个人私有空间不能移除所有者。',
                )
            existing = connection.execute(
                'SELECT role FROM capstone_workspace_members WHERE workspace_name = %s AND user_id = %s FOR UPDATE',
                (normalized, user_id),
            ).fetchone()
            if existing is None:
                return
            if existing['role'] == 'owner':
                other_owner = connection.execute(
                    """SELECT 1 FROM capstone_workspace_members
                       WHERE workspace_name = %s AND role = 'owner' AND user_id <> %s LIMIT 1""",
                    (normalized, user_id),
                ).fetchone()
                if other_owner is None:
                    raise WorkspacePolicyError(
                        'workspace_last_owner_required',
                        '工作空间至少需要保留一位所有者。',
                    )
            connection.execute(
                'DELETE FROM capstone_workspace_members WHERE workspace_name = %s AND user_id = %s',
                (normalized, user_id),
            )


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
                'visibility': 'shared',
                'owner_user_id': None,
                'is_personal': False,
                'member_count': 0,
                'thread_count': 0,
                'created_at': now,
                'updated_at': now,
            }
        }
        self._members: dict[str, dict[str, dict[str, Any]]] = {}

    def initialize(self) -> None:
        return None

    def default_workspace_name(self) -> str:
        with self._lock:
            for item in self._items.values():
                if item['is_default'] and not item['archived']:
                    return str(item['name'])
            return DEFAULT_WORKSPACE

    def _with_counts(self, item: dict[str, Any]) -> dict[str, Any]:
        return {**item, 'member_count': len(self._members.get(item['name'], {}))}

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
                    'visibility': 'shared',
                    'owner_user_id': None,
                    'is_personal': False,
                    'member_count': 0,
                    'thread_count': 0,
                    'created_at': now,
                    'updated_at': now,
                }
                self._items[normalized] = existing
            return self._with_counts(existing)

    def ensure_personal_workspace(self, user_id: str, username: str, display_name: str) -> dict[str, Any]:
        label = _personal_label(display_name, username)
        base_name = f'personal-{username}'
        fallback_name = f'personal-{username}-{user_id[-6:]}'
        with self._lock:
            for item in self._items.values():
                if item.get('is_personal') and item.get('owner_user_id') == user_id:
                    return self._with_counts(item)
            ws_name = fallback_name if base_name in self._items else base_name
            now = datetime.now(timezone.utc).isoformat()
            item = {
                'name': ws_name,
                'display_name': label,
                'description': '个人专属私有工作空间',
                'is_default': False,
                'archived': False,
                'visibility': 'private',
                'owner_user_id': user_id,
                'is_personal': True,
                'member_count': 1,
                'thread_count': 0,
                'created_at': now,
                'updated_at': now,
            }
            self._items[ws_name] = item
            self._members.setdefault(ws_name, {})[user_id] = {
                'workspace_name': ws_name,
                'user_id': user_id,
                'username': username,
                'display_name': display_name,
                'role': 'owner',
                'added_by': user_id,
                'created_at': now,
                'updated_at': now,
            }
            return self._with_counts(item)

    def list_workspaces(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                self._with_counts(item) for item in self._items.values()
                if include_archived or not item['archived']
            ]
            items.sort(key=lambda item: (
                not item['is_default'],
                bool(item['archived']),
                item['created_at'],
                item['name'],
            ))
            return items

    def resolve_user_role(self, name: str, user_id: str, *, is_admin: bool = False) -> str | None:
        normalized = workspace_name(name)
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                return None
            members = self._members.get(normalized, {})
            member = members.get(user_id)
            return _resolve_role_from_state(
                visibility=str(item.get('visibility') or 'shared'),
                is_personal=bool(item.get('is_personal')),
                owner_user_id=item.get('owner_user_id'),
                member_role=str(member['role']) if member is not None else None,
                member_count=len(members),
                user_id=user_id,
                is_admin=is_admin,
            )

    def list_workspaces_for_user(
        self,
        user_id: str,
        *,
        is_admin: bool = False,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        with self._lock:
            visible: list[dict[str, Any]] = []
            for item in self._items.values():
                if not include_archived and item['archived']:
                    continue
                members = self._members.get(item['name'], {})
                member = members.get(user_id)
                role = _resolve_role_from_state(
                    visibility=str(item.get('visibility') or 'shared'),
                    is_personal=bool(item.get('is_personal')),
                    owner_user_id=item.get('owner_user_id'),
                    member_role=str(member['role']) if member is not None else None,
                    member_count=len(members),
                    user_id=user_id,
                    is_admin=is_admin,
                )
                if role is None:
                    continue
                visible.append({**self._with_counts(item), 'my_role': role})
            visible.sort(
                key=lambda item: (
                    not (item['is_personal'] and item['owner_user_id'] == user_id),
                    not item['is_default'],
                    bool(item['archived']),
                    item['created_at'],
                    item['name'],
                )
            )
            return visible

    def get_workspace(self, name: str) -> dict[str, Any]:
        normalized = workspace_name(name)
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            return self._with_counts(item)

    def create_workspace(
        self,
        *,
        name: str,
        display_name: str | None = None,
        description: str = '',
        visibility: str = 'shared',
        owner_user_id: str | None = None,
    ) -> dict[str, Any]:
        normalized = _validate_new_workspace_name(name)
        label = _validate_display_name(display_name) if display_name is not None else _default_label(normalized)
        notes = _validate_description(description)
        vis = _validate_visibility(visibility)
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
                'visibility': vis,
                'owner_user_id': owner_user_id,
                'is_personal': False,
                'member_count': 1 if owner_user_id else 0,
                'thread_count': 0,
                'created_at': now,
                'updated_at': now,
            }
            self._items[normalized] = item
            if owner_user_id:
                self._members.setdefault(normalized, {})[owner_user_id] = {
                    'workspace_name': normalized,
                    'user_id': owner_user_id,
                    'username': None,
                    'display_name': None,
                    'role': 'owner',
                    'added_by': owner_user_id,
                    'created_at': now,
                    'updated_at': now,
                }
            return self._with_counts(item)

    def update_workspace(
        self,
        name: str,
        *,
        display_name: str | None = None,
        description: str | None = None,
        archived: bool | None = None,
        visibility: str | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        if archived is not None and type(archived) is not bool:
            raise ValueError('归档标志无效。')
        next_label = _validate_display_name(display_name) if display_name is not None else None
        next_desc = _validate_description(description) if description is not None else None
        next_vis = _validate_visibility(visibility) if visibility is not None else None
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            if archived is True and item.get('is_personal'):
                raise WorkspacePolicyError(
                    'workspace_personal_cannot_archive',
                    '个人私有空间不可归档。',
                )
            if next_vis == 'shared' and item.get('is_personal'):
                raise WorkspacePolicyError(
                    'workspace_personal_must_be_private',
                    '个人私有空间不可改为共享空间。',
                )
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
            if next_vis is not None:
                item['visibility'] = next_vis
            item['updated_at'] = datetime.now(timezone.utc).isoformat()
            return self._with_counts(item)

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
            if target.get('is_personal'):
                raise WorkspacePolicyError(
                    'workspace_personal_cannot_be_global_default',
                    '个人私有空间不能设为全局默认空间。',
                )
            now = datetime.now(timezone.utc).isoformat()
            for item in self._items.values():
                if item['is_default'] and item['name'] != normalized:
                    item['is_default'] = False
                    item['updated_at'] = now
            target['is_default'] = True
            target['updated_at'] = now
            return self._with_counts(target)

    def list_members(self, name: str) -> list[dict[str, Any]]:
        normalized = workspace_name(name)
        with self._lock:
            if normalized not in self._items:
                raise WorkspaceNotFound(normalized)
            members = [dict(item) for item in self._members.get(normalized, {}).values()]
            order = {'owner': 0, 'editor': 1, 'viewer': 2}
            members.sort(key=lambda m: (order.get(m['role'], 9), m['created_at']))
            return members

    def upsert_member(
        self,
        name: str,
        user_id: str,
        role: str,
        *,
        added_by: str | None = None,
    ) -> dict[str, Any]:
        normalized = workspace_name(name)
        clean_role = _validate_member_role(role)
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            if item.get('is_personal') and user_id != item.get('owner_user_id'):
                raise WorkspacePolicyError(
                    'workspace_personal_single_owner',
                    '个人私有空间不支持添加其他成员。',
                )
            members = self._members.setdefault(normalized, {})
            existing = members.get(user_id)
            if existing is not None and existing['role'] == 'owner' and clean_role != 'owner':
                other_owner = any(m['role'] == 'owner' and uid != user_id for uid, m in members.items())
                if not other_owner:
                    raise WorkspacePolicyError(
                        'workspace_last_owner_required',
                        '工作空间至少需要保留一位所有者。',
                    )
            now = datetime.now(timezone.utc).isoformat()
            record = {
                'workspace_name': normalized,
                'user_id': user_id,
                'username': existing.get('username') if existing else None,
                'display_name': existing.get('display_name') if existing else None,
                'role': clean_role,
                'added_by': added_by or (existing.get('added_by') if existing else None),
                'created_at': existing['created_at'] if existing else now,
                'updated_at': now,
            }
            members[user_id] = record
            if clean_role == 'owner' and item.get('owner_user_id') is None:
                item['owner_user_id'] = user_id
                item['updated_at'] = now
            return dict(record)

    def remove_member(self, name: str, user_id: str) -> None:
        normalized = workspace_name(name)
        with self._lock:
            item = self._items.get(normalized)
            if item is None:
                raise WorkspaceNotFound(normalized)
            if item.get('is_personal'):
                raise WorkspacePolicyError(
                    'workspace_personal_single_owner',
                    '个人私有空间不能移除所有者。',
                )
            members = self._members.get(normalized, {})
            existing = members.get(user_id)
            if existing is None:
                return
            if existing['role'] == 'owner':
                other_owner = any(m['role'] == 'owner' and uid != user_id for uid, m in members.items())
                if not other_owner:
                    raise WorkspacePolicyError(
                        'workspace_last_owner_required',
                        '工作空间至少需要保留一位所有者。',
                    )
            members.pop(user_id, None)
