"""Strictly additive PostgreSQL/SQLite persistence for capstone-artifacts metadata, folders, and revisions."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import html as html_lib
import json
from pathlib import Path
import re
import sqlite3
from types import EllipsisType
from typing import Any, Literal, LiteralString
import uuid

from .artifacts_sources import SourceImmutabilityError, verify_verified_sources_preserved

MAX_FOLDER_DEPTH = 8
MAX_FOLDER_NAME_LEN = 200
VALID_TYPES = ('slides', 'design', 'design-system', 'whiteboard', 'sheets', 'data', 'docs', 'motion', 'page')
VALID_CHANNELS = ('main_thread', 'copilot', 'human')
VALID_STATES = ('draft', 'published', 'locked', 'archived', 'trashed')

ADDITIVE_PG_DDL = """
CREATE TABLE IF NOT EXISTS capstone_artifact_folders (
    folder_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    parent_folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    pinned boolean NOT NULL DEFAULT false,
    sort_order integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS capstone_artifact_folders_ws_idx
    ON capstone_artifact_folders (workspace_id, parent_folder_id, pinned DESC, sort_order ASC);

CREATE TABLE IF NOT EXISTS capstone_interactive_artifacts (
    artifact_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    thread_id text NOT NULL,
    folder_id text REFERENCES capstone_artifact_folders(folder_id) ON DELETE SET NULL,
    artifact_type text NOT NULL CHECK (
        artifact_type IN ('slides', 'design', 'design-system', 'whiteboard', 'sheets', 'data', 'docs', 'motion', 'page')
    ),
    title text NOT NULL,
    source_file_name text,
    origin_channel text NOT NULL CHECK (origin_channel IN ('main_thread', 'copilot', 'human')),
    origin_attempt_id text,
    origin_copilot_thread_id text,
    lifecycle_state text NOT NULL DEFAULT 'draft' CHECK (
        lifecycle_state IN ('draft', 'published', 'locked', 'archived', 'trashed')
    ),
    pinned boolean NOT NULL DEFAULT false,
    working_revision bigint NOT NULL DEFAULT 1,
    draft_s3_prefix text NOT NULL,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    latest_published_rev integer NOT NULL DEFAULT 0,
    latest_published_product_ref_json jsonb,
    pending_comment_count integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    trashed_at timestamptz
);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_thread_idx
    ON capstone_interactive_artifacts (workspace_id, thread_id, lifecycle_state, updated_at DESC);
CREATE INDEX IF NOT EXISTS capstone_interactive_artifacts_folder_idx
    ON capstone_interactive_artifacts (workspace_id, folder_id, pinned DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS capstone_artifact_revisions (
    artifact_id text NOT NULL REFERENCES capstone_interactive_artifacts(artifact_id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    note text NOT NULL DEFAULT '',
    bundle_s3_key text NOT NULL,
    bundle_digest text NOT NULL,
    export_format text,
    export_s3_key text,
    export_digest text,
    product_ref_json jsonb,
    source_refs_json jsonb NOT NULL DEFAULT '[]'::jsonb,
    published_by text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (artifact_id, revision)
);
"""

SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS capstone_artifact_folders (
    folder_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    parent_folder_id text,
    name text NOT NULL,
    pinned integer NOT NULL DEFAULT 0,
    sort_order integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at text NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS capstone_interactive_artifacts (
    artifact_id text PRIMARY KEY,
    workspace_id text NOT NULL,
    thread_id text NOT NULL,
    folder_id text,
    artifact_type text NOT NULL,
    title text NOT NULL,
    source_file_name text,
    origin_channel text NOT NULL,
    origin_attempt_id text,
    origin_copilot_thread_id text,
    lifecycle_state text NOT NULL DEFAULT 'draft',
    pinned integer NOT NULL DEFAULT 0,
    working_revision integer NOT NULL DEFAULT 1,
    draft_s3_prefix text NOT NULL,
    source_refs_json text NOT NULL DEFAULT '[]',
    latest_published_rev integer NOT NULL DEFAULT 0,
    latest_published_product_ref_json text,
    pending_comment_count integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    trashed_at text
);
CREATE TABLE IF NOT EXISTS capstone_artifact_revisions (
    artifact_id text NOT NULL,
    revision integer NOT NULL,
    note text NOT NULL DEFAULT '',
    bundle_s3_key text NOT NULL,
    bundle_digest text NOT NULL,
    export_format text,
    export_s3_key text,
    export_digest text,
    product_ref_json text,
    source_refs_json text NOT NULL DEFAULT '[]',
    published_by text NOT NULL,
    published_at text NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (artifact_id, revision)
);
"""

_HTML_TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.IGNORECASE | re.DOTALL)
_HTML_H1_RE = re.compile(r'<h1[^>]*>(.*?)</h1>', re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r'<[^>]+>')
_MD_H1_RE = re.compile(r'^#\s+(.+?)\s*#*\s*$')


def _clean_title(text: str | None) -> str:
    if not text:
        return ''
    return ' '.join(text.split()).strip()[:200]


def extract_semantic_title(
    content: str | None,
    source_file_name: str | None,
    fallback_title: str | None,
) -> str:
    """Deterministically extract a readable artifact title from HTML, Markdown, fallback, or filename."""
    if content:
        for pattern in (_HTML_TITLE_RE, _HTML_H1_RE):
            match = pattern.search(content)
            if match:
                stripped = _HTML_TAG_RE.sub(' ', html_lib.unescape(match.group(1)))
                cleaned = _clean_title(stripped)
                if cleaned:
                    return cleaned

        in_fence = False
        for line in content.splitlines():
            stripped_line = line.strip()
            if stripped_line.startswith('```') or stripped_line.startswith('~~~'):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            md_match = _MD_H1_RE.match(stripped_line)
            if md_match:
                cleaned = _clean_title(md_match.group(1))
                if cleaned:
                    return cleaned

    cleaned_fallback = _clean_title(fallback_title)
    if cleaned_fallback:
        return cleaned_fallback

    if source_file_name:
        stem = _clean_title(Path(source_file_name).stem)
        if stem:
            return stem
        cleaned_name = _clean_title(source_file_name)
        if cleaned_name:
            return cleaned_name

    return '未命名制品'


class FolderDepthExceeded(ValueError):
    pass


class ArtifactLifecycleError(ValueError):
    pass


def _written_row(row: sqlite3.Row | dict[str, Any] | None) -> dict[str, Any]:
    """An acknowledged write must be readable in the same transaction."""
    if row is None:
        raise ArtifactLifecycleError("artifact_write_not_visible")
    return dict(row)


class ArtifactStore:
    def __init__(self, dsn: str | None = None, sqlite_path: str | None = None) -> None:
        if not dsn and not sqlite_path:
            raise ValueError('Either dsn or sqlite_path must be set')
        self.dsn = dsn
        self.sqlite_path = sqlite_path
        self._ph: Literal['%s', '?'] = '%s' if dsn else '?'

    @contextmanager
    def _connect(self):
        if self.dsn:
            import psycopg
            from psycopg.rows import DictRow, dict_row
            with psycopg.Connection[DictRow].connect(self.dsn, row_factory=dict_row) as conn:
                yield conn
                conn.commit()
        else:
            if self.sqlite_path is None:
                raise ValueError("Missing artifact database path")
            conn = sqlite3.connect(self.sqlite_path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def initialize(self) -> None:
        with self._connect() as conn:
            if isinstance(conn, sqlite3.Connection):
                conn.executescript(SQLITE_DDL)
            else:
                conn.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-artifacts-schema/1'))")
                conn.execute(ADDITIVE_PG_DDL)

    def _folder_depth(
        self,
        conn,
        workspace_id: str,
        parent_folder_id: str | None,
        *,
        forbid_ancestor_id: str | None = None,
    ) -> int:
        depth = 0
        current = parent_folder_id
        seen: set[str] = set()
        while current is not None:
            if current == forbid_ancestor_id or current in seen:
                raise FolderDepthExceeded('Cycle detected in folder hierarchy')
            seen.add(current)
            row = conn.execute(
                f'SELECT parent_folder_id FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, current),
            ).fetchone()
            if row is None:
                raise ValueError('Parent folder not found')
            depth += 1
            current = row['parent_folder_id']
        return depth

    def _subtree_height(self, conn, workspace_id: str, folder_id: str) -> int:
        children = conn.execute(
            f'SELECT folder_id FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND parent_folder_id = {self._ph}',
            (workspace_id, folder_id),
        ).fetchall()
        if not children:
            return 1
        return 1 + max(self._subtree_height(conn, workspace_id, row['folder_id']) for row in children)

    def create_folder(
        self,
        workspace_id: str,
        name: str,
        created_by: str,
        *,
        parent_folder_id: str | None = None,
        pinned: bool = False,
    ) -> dict[str, Any]:
        cleaned = _clean_title(name)
        if not cleaned or len(cleaned) > MAX_FOLDER_NAME_LEN:
            raise ValueError('Folder name must be 1..200 characters')
        folder_id = f'fld_{uuid.uuid4().hex[:20]}'
        with self._connect() as conn:
            depth = self._folder_depth(conn, workspace_id, parent_folder_id)
            if depth + 1 > MAX_FOLDER_DEPTH:
                raise FolderDepthExceeded(f'Folder depth exceeds {MAX_FOLDER_DEPTH}')
            conn.execute(
                f"""INSERT INTO capstone_artifact_folders
                    (folder_id, workspace_id, parent_folder_id, name, pinned, created_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (folder_id, workspace_id, parent_folder_id, cleaned, bool(pinned) if self.dsn else int(bool(pinned)), created_by),
            )
            row = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE folder_id = {self._ph}',
                (folder_id,),
            ).fetchone()
            return self._normalize_folder(_written_row(row))

    def update_folder(
        self,
        workspace_id: str,
        folder_id: str,
        *,
        name: str | None = None,
        parent_folder_id: str | None | EllipsisType = ...,
        pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            current = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            ).fetchone()
            if current is None:
                raise KeyError('Folder not found')
            updates: list[LiteralString] = []
            params: list[Any] = []
            if name is not None:
                cleaned = _clean_title(name)
                if not cleaned or len(cleaned) > MAX_FOLDER_NAME_LEN:
                    raise ValueError('Folder name must be 1..200 characters')
                updates.append(f'name = {self._ph}')
                params.append(cleaned)
            if parent_folder_id is not ...:
                parent_depth = self._folder_depth(
                    conn,
                    workspace_id,
                    parent_folder_id,
                    forbid_ancestor_id=folder_id,
                )
                height = self._subtree_height(conn, workspace_id, folder_id)
                if parent_depth + height > MAX_FOLDER_DEPTH:
                    raise FolderDepthExceeded(f'Folder depth exceeds {MAX_FOLDER_DEPTH}')
                updates.append(f'parent_folder_id = {self._ph}')
                params.append(parent_folder_id)
            if pinned is not None:
                updates.append(f'pinned = {self._ph}')
                params.append(bool(pinned) if self.dsn else int(bool(pinned)))
            if not updates:
                return self._normalize_folder(dict(current))
            updates.append('updated_at = CURRENT_TIMESTAMP')
            params.extend([workspace_id, folder_id])
            conn.execute(
                f"UPDATE capstone_artifact_folders SET {', '.join(updates)} WHERE workspace_id = {self._ph} AND folder_id = {self._ph}",
                tuple(params),
            )
            row = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            ).fetchone()
            return self._normalize_folder(_written_row(row))

    def list_folders(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM capstone_artifact_folders WHERE workspace_id = {self._ph} ORDER BY pinned DESC, sort_order ASC, name ASC',
                (workspace_id,),
            ).fetchall()
            return [self._normalize_folder(dict(r)) for r in rows]

    def delete_folder(self, workspace_id: str, folder_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT parent_folder_id FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            ).fetchone()
            if row is None:
                return
            parent_id = row['parent_folder_id']
            conn.execute(
                f'UPDATE capstone_artifact_folders SET parent_folder_id = {self._ph} WHERE workspace_id = {self._ph} AND parent_folder_id = {self._ph}',
                (parent_id, workspace_id, folder_id),
            )
            conn.execute(
                f'UPDATE capstone_interactive_artifacts SET folder_id = {self._ph} WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (parent_id, workspace_id, folder_id),
            )
            conn.execute(
                f'DELETE FROM capstone_artifact_folders WHERE workspace_id = {self._ph} AND folder_id = {self._ph}',
                (workspace_id, folder_id),
            )

    def _disambiguate_title(self, conn, workspace_id: str, thread_id: str, base_title: str) -> str:
        rows = conn.execute(
            f'SELECT title FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND thread_id = {self._ph}',
            (workspace_id, thread_id),
        ).fetchall()
        existing = {r['title'] for r in rows}
        if base_title not in existing:
            return base_title
        round_idx = 2
        while f'{base_title} · 第{round_idx}轮' in existing:
            round_idx += 1
        return f'{base_title} · 第{round_idx}轮'

    def create_artifact(
        self,
        *,
        workspace_id: str,
        thread_id: str,
        artifact_type: str,
        title: str,
        source_file_name: str | None,
        origin_channel: str,
        created_by: str,
        folder_id: str | None = None,
        origin_attempt_id: str | None = None,
        origin_copilot_thread_id: str | None = None,
        source_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if artifact_type not in VALID_TYPES:
            raise ValueError(f'Unsupported artifact type: {artifact_type}')
        if origin_channel not in VALID_CHANNELS:
            raise ValueError(f'Unsupported origin_channel: {origin_channel}')
        artifact_id = f'art_{uuid.uuid4().hex[:20]}'
        draft_s3_prefix = f'artifacts-drafts/{workspace_id}/{artifact_id}/'
        base_title = _clean_title(title) or '未命名制品'
        refs_json = json.dumps(source_refs or [], ensure_ascii=False)
        with self._connect() as conn:
            final_title = self._disambiguate_title(conn, workspace_id, thread_id, base_title)
            conn.execute(
                f"""INSERT INTO capstone_interactive_artifacts
                    (artifact_id, workspace_id, thread_id, folder_id, artifact_type, title, source_file_name,
                     origin_channel, origin_attempt_id, origin_copilot_thread_id, draft_s3_prefix, source_refs_json, created_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph},
                            {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (
                    artifact_id, workspace_id, thread_id, folder_id, artifact_type, final_title, source_file_name,
                    origin_channel, origin_attempt_id, origin_copilot_thread_id, draft_s3_prefix, refs_json, created_by,
                ),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def create_or_revise_artifact(
        self,
        *,
        workspace_id: str,
        thread_id: str,
        artifact_type: str,
        origin_channel: str,
        created_by: str,
        title: str | None = None,
        source_file_name: str | None = None,
        explicit_artifact_id: str | None = None,
        content: str | None = None,
        folder_id: str | None = None,
        origin_attempt_id: str | None = None,
        origin_copilot_thread_id: str | None = None,
        source_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Revise an existing artifact only when explicit_artifact_id is provided; otherwise always create a new artifact."""
        if explicit_artifact_id:
            with self._connect() as conn:
                row = conn.execute(
                    f"""SELECT lifecycle_state, working_revision, thread_id, source_refs_json
                        FROM capstone_interactive_artifacts
                        WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                    (workspace_id, explicit_artifact_id),
                ).fetchone()
                if row is None or row['thread_id'] != thread_id:
                    raise KeyError('Artifact not found')
                if row['lifecycle_state'] in ('locked', 'trashed'):
                    raise ArtifactLifecycleError(f"Cannot edit artifact in state {row['lifecycle_state']}")
                existing_refs = (
                    json.loads(row['source_refs_json'])
                    if isinstance(row['source_refs_json'], str)
                    else list(row['source_refs_json'] or [])
                )
                if source_refs is not None:
                    verify_verified_sources_preserved(existing_refs, source_refs)
                next_rev = int(row['working_revision']) + 1
                updates: list[LiteralString] = [
                    f'working_revision = {self._ph}',
                    "lifecycle_state = 'draft'",
                    'updated_at = CURRENT_TIMESTAMP',
                ]
                params: list[Any] = [next_rev]
                if source_refs is not None:
                    updates.append(f'source_refs_json = {self._ph}')
                    params.append(json.dumps(source_refs, ensure_ascii=False))
                params.extend([workspace_id, explicit_artifact_id])
                conn.execute(
                    f"""UPDATE capstone_interactive_artifacts
                        SET {', '.join(updates)}
                        WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                    tuple(params),
                )
                updated = self._normalize(_written_row(conn.execute(
                    f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                    (explicit_artifact_id,),
                ).fetchone()))
                updated['revised'] = True
                return updated

        cleaned_explicit = _clean_title(title)
        if not cleaned_explicit or cleaned_explicit in ('未命名制品', _clean_title(source_file_name)):
            effective_title = extract_semantic_title(content, source_file_name, cleaned_explicit or None)
        else:
            effective_title = cleaned_explicit
        created = self.create_artifact(
            workspace_id=workspace_id,
            thread_id=thread_id,
            artifact_type=artifact_type,
            title=effective_title,
            source_file_name=source_file_name,
            origin_channel=origin_channel,
            created_by=created_by,
            folder_id=folder_id,
            origin_attempt_id=origin_attempt_id,
            origin_copilot_thread_id=origin_copilot_thread_id,
            source_refs=source_refs,
        )
        created['revised'] = False
        return created

    def get_artifact(self, workspace_id: str, artifact_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            return self._normalize(dict(row)) if row else None

    def list_artifacts(
        self,
        workspace_id: str,
        *,
        thread_id: str | None = None,
        include_trashed: bool = False,
        artifact_type: str | None = None,
        origin_channel: str | None = None,
        lifecycle_state: str | None = None,
        folder_id: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[LiteralString] = [f'workspace_id = {self._ph}']
        params: list[Any] = [workspace_id]
        if thread_id is not None:
            clauses.append(f'thread_id = {self._ph}')
            params.append(thread_id)
        if lifecycle_state:
            clauses.append(f'lifecycle_state = {self._ph}')
            params.append(lifecycle_state)
        elif not include_trashed:
            clauses.append("lifecycle_state != 'trashed'")
        if artifact_type:
            clauses.append(f'artifact_type = {self._ph}')
            params.append(artifact_type)
        if origin_channel:
            clauses.append(f'origin_channel = {self._ph}')
            params.append(origin_channel)
        search_q = (query or '').strip().lower()
        if folder_id is not None and not search_q:
            clauses.append(f'folder_id = {self._ph}')
            params.append(folder_id)
        where_sql = ' AND '.join(clauses)
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE {where_sql} ORDER BY pinned DESC, updated_at DESC',
                tuple(params),
            ).fetchall()
            items = [self._normalize(dict(r)) for r in rows]
        if search_q:
            items = [
                item for item in items
                if search_q in item['title'].lower() or search_q in (item.get('source_file_name') or '').lower()
            ]
        return items

    def find_artifact_by_product_ref(
        self,
        workspace_id: str,
        thread_id: str,
        *,
        product_id: str,
        digest: str | None = None,
        artifact_type: str | None = None,
    ) -> dict[str, Any] | None:
        target_product = (product_id or '').strip()
        if not target_product:
            return None
        target_digest = (digest or '').strip() or None
        items = self.list_artifacts(
            workspace_id,
            thread_id=thread_id,
            artifact_type=artifact_type,
        )
        for item in items:
            refs = item.get('source_refs_json') or []
            if not isinstance(refs, list):
                continue
            for entry in refs:
                if not isinstance(entry, dict) or entry.get('kind') != 'product_ref':
                    continue
                ref = entry.get('ref')
                if not isinstance(ref, dict):
                    continue
                if str(ref.get('product_id') or '').strip() != target_product:
                    continue
                if target_digest and str(ref.get('digest') or '').strip() != target_digest:
                    continue
                return item
        return None

    def list_revisions(self, workspace_id: str, artifact_id: str) -> list[dict[str, Any]]:
        art = self.get_artifact(workspace_id, artifact_id)
        if art is None:
            raise KeyError('Artifact not found')
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM capstone_artifact_revisions WHERE artifact_id = {self._ph} ORDER BY revision DESC',
                (artifact_id,),
            ).fetchall()
            return [self._normalize_revision(dict(r)) for r in rows]

    def bump_working_revision(self, workspace_id: str, artifact_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT lifecycle_state, working_revision FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            if row['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot edit artifact in state {row['lifecycle_state']}")
            next_rev = int(row['working_revision']) + 1
            conn.execute(
                f"UPDATE capstone_interactive_artifacts SET working_revision = {self._ph}, lifecycle_state = 'draft', updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}",
                (next_rev, workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def bind_verified_source(self, workspace_id: str, artifact_id: str, source_record: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                f"""SELECT lifecycle_state, working_revision, source_refs_json
                    FROM capstone_interactive_artifacts
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            if row['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot bind source in state {row['lifecycle_state']}")
            existing_refs = (
                json.loads(row['source_refs_json'])
                if isinstance(row['source_refs_json'], str)
                else list(row['source_refs_json'] or [])
            )
            updated_refs = [*existing_refs, source_record]
            next_rev = int(row['working_revision']) + 1
            conn.execute(
                f"""UPDATE capstone_interactive_artifacts
                    SET source_refs_json = {self._ph}, working_revision = {self._ph},
                        lifecycle_state = 'draft', updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (json.dumps(updated_refs, ensure_ascii=False), next_rev, workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def rebind_verified_source(
        self,
        workspace_id: str,
        artifact_id: str,
        *,
        previous_source_id: str,
        new_source_record: dict[str, Any],
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                f"""SELECT lifecycle_state, working_revision, source_refs_json
                    FROM capstone_interactive_artifacts
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            if row['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot rebind source in state {row['lifecycle_state']}")
            existing_refs = (
                json.loads(row['source_refs_json'])
                if isinstance(row['source_refs_json'], str)
                else list(row['source_refs_json'] or [])
            )
            replaced = False
            updated_refs: list[dict[str, Any]] = []
            for item in existing_refs:
                if isinstance(item, dict) and item.get('source_id') == previous_source_id:
                    rebound = dict(new_source_record)
                    rebound['supersedes_source_id'] = previous_source_id
                    if item.get('immutable_fingerprint'):
                        rebound['previous_fingerprint'] = item['immutable_fingerprint']
                    updated_refs.append(rebound)
                    replaced = True
                else:
                    updated_refs.append(item)
            if not replaced:
                raise KeyError(f'Source not found: {previous_source_id}')
            next_rev = int(row['working_revision']) + 1
            conn.execute(
                f"""UPDATE capstone_interactive_artifacts
                    SET source_refs_json = {self._ph}, working_revision = {self._ph},
                        lifecycle_state = 'draft', updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (json.dumps(updated_refs, ensure_ascii=False), next_rev, workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def transition_lifecycle(self, workspace_id: str, artifact_id: str, next_state: str, actor_id: str) -> dict[str, Any]:
        if next_state not in VALID_STATES:
            raise ArtifactLifecycleError(f'Invalid lifecycle state: {next_state}')
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT lifecycle_state FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            trashed_sql = 'CURRENT_TIMESTAMP' if next_state == 'trashed' else 'NULL'
            conn.execute(
                f'UPDATE capstone_interactive_artifacts SET lifecycle_state = {self._ph}, trashed_at = {trashed_sql}, updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (next_state, workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def restore_trashed(self, workspace_id: str, artifact_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT lifecycle_state FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            if row['lifecycle_state'] != 'trashed':
                raise ArtifactLifecycleError('Only trashed artifacts can be restored')
            conn.execute(
                f"UPDATE capstone_interactive_artifacts SET lifecycle_state = 'draft', trashed_at = NULL, updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}",
                (workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def set_pending_comment_count(self, workspace_id: str, artifact_id: str, count: int) -> dict[str, Any]:
        safe_count = max(0, int(count))
        with self._connect() as conn:
            row = conn.execute(
                f'SELECT artifact_id FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            conn.execute(
                f'UPDATE capstone_interactive_artifacts SET pending_comment_count = {self._ph}, updated_at = CURRENT_TIMESTAMP WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (safe_count, workspace_id, artifact_id),
            )
            return self._normalize(_written_row(conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE artifact_id = {self._ph}',
                (artifact_id,),
            ).fetchone()))

    def update_metadata(
        self,
        workspace_id: str,
        artifact_id: str,
        *,
        title: str | None = None,
        folder_id: str | None | EllipsisType = ...,
        pinned: bool | None = None,
    ) -> dict[str, Any]:
        updates: list[LiteralString] = []
        params: list[Any] = []
        if title is not None:
            cleaned = _clean_title(title)
            if not cleaned:
                raise ValueError('Title cannot be empty')
            updates.append(f'title = {self._ph}')
            params.append(cleaned)
        if folder_id is not ...:
            updates.append(f'folder_id = {self._ph}')
            params.append(folder_id)
        if pinned is not None:
            updates.append(f'pinned = {self._ph}')
            params.append(bool(pinned) if self.dsn else int(bool(pinned)))
        if not updates:
            found = self.get_artifact(workspace_id, artifact_id)
            if not found:
                raise KeyError('Artifact not found')
            return found
        updates.append('updated_at = CURRENT_TIMESTAMP')
        params.extend([workspace_id, artifact_id])
        with self._connect() as conn:
            conn.execute(
                f"UPDATE capstone_interactive_artifacts SET {', '.join(updates)} WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}",
                tuple(params),
            )
            row = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if row is None:
                raise KeyError('Artifact not found')
            return self._normalize(dict(row))

    def publish_revision(
        self,
        *,
        workspace_id: str,
        artifact_id: str,
        note: str,
        bundle_s3_key: str,
        bundle_digest: str,
        export_format: str | None,
        export_s3_key: str | None,
        export_digest: str | None,
        product_ref: dict[str, Any] | None,
        published_by: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            art = conn.execute(
                f'SELECT * FROM capstone_interactive_artifacts WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}',
                (workspace_id, artifact_id),
            ).fetchone()
            if art is None:
                raise KeyError('Artifact not found')
            if art['lifecycle_state'] in ('locked', 'trashed'):
                raise ArtifactLifecycleError(f"Cannot publish artifact in state {art['lifecycle_state']}")
            next_rev = int(art['latest_published_rev']) + 1
            product_ref_json = json.dumps(product_ref, ensure_ascii=False) if product_ref is not None else None
            conn.execute(
                f"""INSERT INTO capstone_artifact_revisions
                    (artifact_id, revision, note, bundle_s3_key, bundle_digest, export_format, export_s3_key, export_digest, product_ref_json, source_refs_json, published_by)
                    VALUES ({self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph}, {self._ph})""",
                (
                    artifact_id, next_rev, note, bundle_s3_key, bundle_digest,
                    export_format, export_s3_key, export_digest, product_ref_json,
                    art['source_refs_json'] if isinstance(art['source_refs_json'], str) else json.dumps(art['source_refs_json']),
                    published_by,
                ),
            )
            conn.execute(
                f"""UPDATE capstone_interactive_artifacts
                    SET latest_published_rev = {self._ph}, latest_published_product_ref_json = {self._ph}, lifecycle_state = 'published', updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_id = {self._ph} AND artifact_id = {self._ph}""",
                (next_rev, product_ref_json, workspace_id, artifact_id),
            )
            rev_row = conn.execute(
                f'SELECT * FROM capstone_artifact_revisions WHERE artifact_id = {self._ph} AND revision = {self._ph}',
                (artifact_id, next_rev),
            ).fetchone()
            return self._normalize_revision(_written_row(rev_row))

    @staticmethod
    def _stringify_datetimes(row: dict[str, Any]) -> dict[str, Any]:
        for key in ('created_at', 'updated_at', 'trashed_at', 'published_at'):
            val = row.get(key)
            if isinstance(val, datetime):
                row[key] = val.isoformat()
        return row

    @staticmethod
    def _normalize_folder(row: dict[str, Any]) -> dict[str, Any]:
        ArtifactStore._stringify_datetimes(row)
        row['pinned'] = bool(row.get('pinned'))
        return row

    @staticmethod
    def _normalize_revision(row: dict[str, Any]) -> dict[str, Any]:
        ArtifactStore._stringify_datetimes(row)
        if isinstance(row.get('source_refs_json'), str):
            row['source_refs_json'] = json.loads(row['source_refs_json'])
        if isinstance(row.get('product_ref_json'), str):
            row['product_ref_json'] = json.loads(row['product_ref_json'])
        return row

    @staticmethod
    def _normalize(row: dict[str, Any]) -> dict[str, Any]:
        ArtifactStore._stringify_datetimes(row)
        row['pinned'] = bool(row.get('pinned'))
        if isinstance(row.get('source_refs_json'), str):
            row['source_refs_json'] = json.loads(row['source_refs_json'])
        if isinstance(row.get('latest_published_product_ref_json'), str):
            row['latest_published_product_ref_json'] = json.loads(row['latest_published_product_ref_json'])
        return row
