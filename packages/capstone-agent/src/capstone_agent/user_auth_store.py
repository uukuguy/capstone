"""PostgreSQL and in-memory stores for Capstone user accounts and cookie sessions."""

from __future__ import annotations

import base64
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
import threading
from typing import Any, Mapping, cast
import unicodedata

import psycopg
from psycopg.rows import dict_row

from .database_connect import DatabaseConnectionPool

_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,62}$")
_VALID_ROLES = frozenset({"admin", "member"})
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
DEFAULT_SESSION_TTL_SECONDS = 7 * 24 * 3600
_LAST_SEEN_REFRESH_SECONDS = 300

SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_accounts (
    user_id text PRIMARY KEY,
    username text NOT NULL UNIQUE,
    display_name text NOT NULL,
    role text NOT NULL DEFAULT 'member',
    password_hash text NOT NULL DEFAULT '',
    auth_provider text NOT NULL DEFAULT 'local',
    external_subject text,
    disabled boolean NOT NULL DEFAULT false,
    default_workspace text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS capstone_accounts_provider_subject_idx
    ON capstone_accounts (auth_provider, external_subject)
    WHERE external_subject IS NOT NULL;

CREATE TABLE IF NOT EXISTS capstone_account_sessions (
    token_hash text PRIMARY KEY,
    user_id text NOT NULL REFERENCES capstone_accounts(user_id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    revoked boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    user_agent text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS capstone_account_sessions_user_idx
    ON capstone_account_sessions (user_id, revoked, expires_at);
"""


class AuthStoreError(ValueError):
    """Base domain error raised by user account and session stores."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class AccountAlreadyExists(AuthStoreError):
    """Raised when creating an account with a duplicate username."""

    def __init__(self, username: str) -> None:
        super().__init__("account_already_exists", f"账号 {username} 已存在。")


class AccountNotFound(KeyError):
    """Raised when an account ID or username does not exist."""


class BootstrapAlreadyCompleted(AuthStoreError):
    """Raised when attempting initial admin bootstrap after accounts already exist."""

    def __init__(self) -> None:
        super().__init__("bootstrap_already_completed", "系统已完成初始化，请直接登录。")


def normalize_username(value: Any) -> str:
    if not isinstance(value, str):
        raise AuthStoreError("username_invalid", "用户名无效。")
    normalized = unicodedata.normalize("NFC", value.strip()).lower()
    if not _USERNAME_RE.fullmatch(normalized):
        raise AuthStoreError(
            "username_invalid",
            "用户名需为 2—63 个小写字母、数字、点、下划线或连字符，且以字母或数字开头。",
        )
    return normalized


def validate_display_name(value: Any) -> str:
    if not isinstance(value, str) or any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value):
        raise AuthStoreError("display_name_invalid", "显示名称包含无效字符。")
    normalized = unicodedata.normalize("NFC", value.strip())
    if not normalized or len(normalized) > 64:
        raise AuthStoreError("display_name_invalid", "显示名称需为 1—64 个字符。")
    return normalized


def validate_password(value: Any) -> str:
    if not isinstance(value, str) or "\x00" in value:
        raise AuthStoreError("password_invalid", "密码格式无效。")
    if len(value) < 8 or len(value) > 256:
        raise AuthStoreError("password_invalid", "密码长度需为 8—256 个字符。")
    return value


def validate_role(value: Any) -> str:
    if not isinstance(value, str) or value not in _VALID_ROLES:
        raise AuthStoreError("role_invalid", "角色必须为 admin 或 member。")
    return value


def hash_password(password: str) -> str:
    checked = validate_password(password)
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        checked.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not isinstance(password, str) or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
    except Exception:
        return False
    if n <= 1 or r <= 0 or p <= 0 or not expected:
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _iso_timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    if isinstance(value, str):
        return value
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value)).astimezone(timezone.utc)


def _project_account(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "display_name": str(row["display_name"]),
        "role": str(row["role"]),
        "auth_provider": str(row.get("auth_provider") or "local"),
        "disabled": bool(row.get("disabled")),
        "default_workspace": row.get("default_workspace"),
        "created_at": _iso_timestamp(row.get("created_at")),
        "updated_at": _iso_timestamp(row.get("updated_at")),
    }


def _project_candidate(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "display_name": str(row["display_name"]),
        "role": str(row["role"]),
    }


class PostgresUserAuthStore:
    """PostgreSQL-backed account and session store shared across API replicas."""

    def __init__(self, dsn: str, *, session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS) -> None:
        if not dsn:
            raise ValueError("database URL is required")
        self.dsn = dsn
        self.session_ttl_seconds = max(300, int(session_ttl_seconds))
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-accounts-schema/1'))")
            connection.execute(SCHEMA)

    def has_any_accounts(self) -> bool:
        with self._connect() as connection:
            row = connection.execute("SELECT 1 AS ok FROM capstone_accounts LIMIT 1").fetchone()
        return row is not None

    def create_bootstrap_admin(
        self,
        *,
        username: str,
        display_name: str,
        password: str,
        default_workspace: str | None = None,
    ) -> dict[str, Any]:
        clean_user = normalize_username(username)
        clean_name = validate_display_name(display_name)
        pw_hash = hash_password(password)
        user_id = f"acct_{secrets.token_hex(12)}"
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-accounts-bootstrap/1'))")
            existing = connection.execute("SELECT 1 AS ok FROM capstone_accounts LIMIT 1").fetchone()
            if existing is not None:
                raise BootstrapAlreadyCompleted()
            row = connection.execute(
                """INSERT INTO capstone_accounts (
                       user_id, username, display_name, role, password_hash,
                       auth_provider, disabled, default_workspace
                   ) VALUES (%s, %s, %s, 'admin', %s, 'local', false, %s)
                   RETURNING *""",
                (user_id, clean_user, clean_name, pw_hash, default_workspace),
            ).fetchone()
        assert row is not None
        return _project_account(row)

    def create_account(
        self,
        *,
        username: str,
        display_name: str,
        password: str | None,
        role: str = "member",
        auth_provider: str = "local",
        external_subject: str | None = None,
        default_workspace: str | None = None,
    ) -> dict[str, Any]:
        clean_user = normalize_username(username)
        clean_name = validate_display_name(display_name)
        clean_role = validate_role(role)
        pw_hash = hash_password(password) if password is not None else ""
        if auth_provider == "local" and not pw_hash:
            raise AuthStoreError("password_invalid", "本地账号必须设置密码。")
        user_id = f"acct_{secrets.token_hex(12)}"
        with self._connect() as connection:
            try:
                row = connection.execute(
                    """INSERT INTO capstone_accounts (
                           user_id, username, display_name, role, password_hash,
                           auth_provider, external_subject, disabled, default_workspace
                       ) VALUES (%s, %s, %s, %s, %s, %s, %s, false, %s)
                       RETURNING *""",
                    (
                        user_id,
                        clean_user,
                        clean_name,
                        clean_role,
                        pw_hash,
                        auth_provider,
                        external_subject,
                        default_workspace,
                    ),
                ).fetchone()
            except psycopg.errors.UniqueViolation as error:
                raise AccountAlreadyExists(clean_user) from error
        assert row is not None
        return _project_account(row)

    def get_account(self, user_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_accounts WHERE user_id = %s",
                (user_id,),
            ).fetchone()
        if row is None:
            raise AccountNotFound(user_id)
        return _project_account(row)

    def get_account_by_username(self, username: str) -> dict[str, Any] | None:
        try:
            clean_user = normalize_username(username)
        except AuthStoreError:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_accounts WHERE username = %s",
                (clean_user,),
            ).fetchone()
        return _project_account(row) if row is not None else None

    def get_by_external_subject(self, auth_provider: str, subject: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM capstone_accounts
                   WHERE auth_provider = %s AND external_subject = %s""",
                (auth_provider, subject),
            ).fetchone()
        return _project_account(row) if row is not None else None

    def authenticate_local(self, username: str, password: str) -> dict[str, Any] | None:
        try:
            clean_user = normalize_username(username)
        except AuthStoreError:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_accounts WHERE username = %s",
                (clean_user,),
            ).fetchone()
        if row is None or bool(row.get("disabled")) or row.get("auth_provider") != "local":
            return None
        if not verify_password(password, str(row.get("password_hash") or "")):
            return None
        return _project_account(row)

    def list_accounts(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM capstone_accounts ORDER BY (role = 'admin') DESC, created_at ASC, username ASC"
            ).fetchall()
        return [_project_account(row) for row in rows]

    def search_candidates(self, query: str = "", *, limit: int = 20) -> list[dict[str, Any]]:
        bounded = max(1, min(20, int(limit)))
        cleaned = unicodedata.normalize("NFC", query.strip()).lower()
        with self._connect() as connection:
            if not cleaned:
                rows = connection.execute(
                    """SELECT user_id, username, display_name, role
                       FROM capstone_accounts
                       WHERE NOT disabled
                       ORDER BY username ASC
                       LIMIT %s""",
                    (bounded,),
                ).fetchall()
            else:
                needle = f"%{cleaned}%"
                rows = connection.execute(
                    """SELECT user_id, username, display_name, role
                       FROM capstone_accounts
                       WHERE NOT disabled
                         AND (lower(username) LIKE %s OR lower(display_name) LIKE %s)
                       ORDER BY username ASC
                       LIMIT %s""",
                    (needle, needle, bounded),
                ).fetchall()
        return [_project_candidate(row) for row in rows]

    def update_account(
        self,
        user_id: str,
        *,
        display_name: str | None = None,
        role: str | None = None,
        disabled: bool | None = None,
        password: str | None = None,
        default_workspace: str | None = None,
        clear_default_workspace: bool = False,
    ) -> dict[str, Any]:
        next_name = validate_display_name(display_name) if display_name is not None else None
        next_role = validate_role(role) if role is not None else None
        if disabled is not None and type(disabled) is not bool:
            raise AuthStoreError("disabled_invalid", "停用标志无效。")
        next_pw = hash_password(password) if password is not None else None
        with self._connect() as connection:
            current = connection.execute(
                "SELECT * FROM capstone_accounts WHERE user_id = %s FOR UPDATE",
                (user_id,),
            ).fetchone()
            if current is None:
                raise AccountNotFound(user_id)
            if (current["role"] == "admin" and not current["disabled"]) and (
                next_role == "member" or disabled is True
            ):
                other_admin = connection.execute(
                    """SELECT 1 FROM capstone_accounts
                       WHERE role = 'admin' AND NOT disabled AND user_id <> %s LIMIT 1""",
                    (user_id,),
                ).fetchone()
                if other_admin is None:
                    raise AuthStoreError("last_admin_required", "至少需要保留一名启用中的管理员。")
            row = connection.execute(
                """UPDATE capstone_accounts
                   SET display_name = COALESCE(%s, display_name),
                       role = COALESCE(%s, role),
                       disabled = COALESCE(%s, disabled),
                       password_hash = COALESCE(%s, password_hash),
                       default_workspace = CASE
                           WHEN %s::boolean THEN NULL
                           WHEN %s::text IS NOT NULL THEN %s::text
                           ELSE default_workspace
                       END,
                       updated_at = now()
                   WHERE user_id = %s
                   RETURNING *""",
                (
                    next_name,
                    next_role,
                    disabled,
                    next_pw,
                    clear_default_workspace,
                    default_workspace,
                    default_workspace,
                    user_id,
                ),
            ).fetchone()
            if disabled is True or next_pw is not None:
                connection.execute(
                    "UPDATE capstone_account_sessions SET revoked = true WHERE user_id = %s",
                    (user_id,),
                )
        assert row is not None
        return _project_account(row)

    def change_own_password(
        self,
        user_id: str,
        *,
        current_password: str,
        new_password: str,
        keep_token: str | None = None,
    ) -> None:
        next_hash = hash_password(new_password)
        keep_hash = hash_session_token(keep_token) if keep_token else None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_accounts WHERE user_id = %s FOR UPDATE",
                (user_id,),
            ).fetchone()
            if row is None:
                raise AccountNotFound(user_id)
            if row.get("auth_provider") != "local":
                raise AuthStoreError("password_change_unsupported", "外部认证账号不支持本地修改密码。")
            if not verify_password(current_password, str(row.get("password_hash") or "")):
                raise AuthStoreError("invalid_current_password", "原密码不正确。")
            connection.execute(
                "UPDATE capstone_accounts SET password_hash = %s, updated_at = now() WHERE user_id = %s",
                (next_hash, user_id),
            )
            if keep_hash:
                connection.execute(
                    """UPDATE capstone_account_sessions
                       SET revoked = true
                       WHERE user_id = %s AND token_hash <> %s""",
                    (user_id, keep_hash),
                )
            else:
                connection.execute(
                    "UPDATE capstone_account_sessions SET revoked = true WHERE user_id = %s",
                    (user_id,),
                )

    def create_session(self, user_id: str, *, user_agent: str = "") -> tuple[str, dict[str, Any]]:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_session_token(raw_token)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=self.session_ttl_seconds)
        ua = str(user_agent or "")[:240]
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO capstone_account_sessions (
                       token_hash, user_id, expires_at, revoked, created_at, last_seen_at, user_agent
                   ) VALUES (%s, %s, %s, false, %s, %s, %s)""",
                (token_hash, user_id, expires_at, now, now, ua),
            )
        return raw_token, {
            "user_id": user_id,
            "expires_at": expires_at.isoformat(),
        }

    def resolve_session(self, raw_token: str) -> dict[str, Any] | None:
        if not raw_token or len(raw_token) > 256:
            return None
        token_hash = hash_session_token(raw_token)
        now = datetime.now(timezone.utc)
        with self._connect() as connection:
            row = connection.execute(
                """SELECT s.token_hash, s.expires_at, s.revoked, s.last_seen_at,
                          a.user_id, a.username, a.display_name, a.role,
                          a.auth_provider, a.disabled, a.default_workspace,
                          a.created_at, a.updated_at
                   FROM capstone_account_sessions s
                   JOIN capstone_accounts a ON a.user_id = s.user_id
                   WHERE s.token_hash = %s""",
                (token_hash,),
            ).fetchone()
            if row is None or bool(row["revoked"]) or bool(row["disabled"]):
                return None
            expires_at = _parse_dt(row["expires_at"])
            if expires_at <= now:
                return None
            last_seen = _parse_dt(row["last_seen_at"])
            if (now - last_seen).total_seconds() >= _LAST_SEEN_REFRESH_SECONDS:
                new_expiry = now + timedelta(seconds=self.session_ttl_seconds)
                connection.execute(
                    """UPDATE capstone_account_sessions
                       SET last_seen_at = %s, expires_at = %s
                       WHERE token_hash = %s""",
                    (now, new_expiry, token_hash),
                )
        return _project_account(row)

    def revoke_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = hash_session_token(raw_token)
        with self._connect() as connection:
            connection.execute(
                "UPDATE capstone_account_sessions SET revoked = true WHERE token_hash = %s",
                (token_hash,),
            )


class InMemoryUserAuthStore:
    """In-memory parity store for unit and HTTP contract tests."""

    def __init__(self, *, session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS) -> None:
        self._lock = threading.RLock()
        self.session_ttl_seconds = max(300, int(session_ttl_seconds))
        self._accounts: dict[str, dict[str, Any]] = {}
        self._sessions: dict[str, dict[str, Any]] = {}

    def initialize(self) -> None:
        return None

    def has_any_accounts(self) -> bool:
        with self._lock:
            return bool(self._accounts)

    def create_bootstrap_admin(
        self,
        *,
        username: str,
        display_name: str,
        password: str,
        default_workspace: str | None = None,
    ) -> dict[str, Any]:
        clean_user = normalize_username(username)
        clean_name = validate_display_name(display_name)
        pw_hash = hash_password(password)
        with self._lock:
            if self._accounts:
                raise BootstrapAlreadyCompleted()
            now = datetime.now(timezone.utc).isoformat()
            user_id = f"acct_{secrets.token_hex(12)}"
            record = {
                "user_id": user_id,
                "username": clean_user,
                "display_name": clean_name,
                "role": "admin",
                "password_hash": pw_hash,
                "auth_provider": "local",
                "external_subject": None,
                "disabled": False,
                "default_workspace": default_workspace,
                "created_at": now,
                "updated_at": now,
            }
            self._accounts[user_id] = record
            return _project_account(record)

    def create_account(
        self,
        *,
        username: str,
        display_name: str,
        password: str | None,
        role: str = "member",
        auth_provider: str = "local",
        external_subject: str | None = None,
        default_workspace: str | None = None,
    ) -> dict[str, Any]:
        clean_user = normalize_username(username)
        clean_name = validate_display_name(display_name)
        clean_role = validate_role(role)
        pw_hash = hash_password(password) if password is not None else ""
        if auth_provider == "local" and not pw_hash:
            raise AuthStoreError("password_invalid", "本地账号必须设置密码。")
        with self._lock:
            if any(item["username"] == clean_user for item in self._accounts.values()):
                raise AccountAlreadyExists(clean_user)
            if external_subject is not None and any(
                item["auth_provider"] == auth_provider and item["external_subject"] == external_subject
                for item in self._accounts.values()
            ):
                raise AccountAlreadyExists(clean_user)
            now = datetime.now(timezone.utc).isoformat()
            user_id = f"acct_{secrets.token_hex(12)}"
            record = {
                "user_id": user_id,
                "username": clean_user,
                "display_name": clean_name,
                "role": clean_role,
                "password_hash": pw_hash,
                "auth_provider": auth_provider,
                "external_subject": external_subject,
                "disabled": False,
                "default_workspace": default_workspace,
                "created_at": now,
                "updated_at": now,
            }
            self._accounts[user_id] = record
            return _project_account(record)

    def get_account(self, user_id: str) -> dict[str, Any]:
        with self._lock:
            record = self._accounts.get(user_id)
            if record is None:
                raise AccountNotFound(user_id)
            return _project_account(record)

    def get_account_by_username(self, username: str) -> dict[str, Any] | None:
        try:
            clean_user = normalize_username(username)
        except AuthStoreError:
            return None
        with self._lock:
            record = next((item for item in self._accounts.values() if item["username"] == clean_user), None)
            return _project_account(record) if record is not None else None

    def get_by_external_subject(self, auth_provider: str, subject: str) -> dict[str, Any] | None:
        with self._lock:
            for item in self._accounts.values():
                if item["auth_provider"] == auth_provider and item["external_subject"] == subject:
                    return _project_account(item)
            return None

    def authenticate_local(self, username: str, password: str) -> dict[str, Any] | None:
        try:
            clean_user = normalize_username(username)
        except AuthStoreError:
            return None
        with self._lock:
            record = next((item for item in self._accounts.values() if item["username"] == clean_user), None)
            if record is None or record["disabled"] or record["auth_provider"] != "local":
                return None
            if not verify_password(password, record["password_hash"]):
                return None
            return _project_account(record)

    def list_accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [_project_account(item) for item in self._accounts.values()]
            items.sort(key=lambda item: (item["role"] != "admin", item["created_at"], item["username"]))
            return items

    def search_candidates(self, query: str = "", *, limit: int = 20) -> list[dict[str, Any]]:
        bounded = max(1, min(20, int(limit)))
        needle = unicodedata.normalize("NFC", query.strip()).lower()
        with self._lock:
            matches = [
                _project_candidate(item)
                for item in self._accounts.values()
                if not item["disabled"]
                and (
                    not needle
                    or needle in item["username"].lower()
                    or needle in item["display_name"].lower()
                )
            ]
            matches.sort(key=lambda item: item["username"])
            return matches[:bounded]

    def update_account(
        self,
        user_id: str,
        *,
        display_name: str | None = None,
        role: str | None = None,
        disabled: bool | None = None,
        password: str | None = None,
        default_workspace: str | None = None,
        clear_default_workspace: bool = False,
    ) -> dict[str, Any]:
        next_name = validate_display_name(display_name) if display_name is not None else None
        next_role = validate_role(role) if role is not None else None
        if disabled is not None and type(disabled) is not bool:
            raise AuthStoreError("disabled_invalid", "停用标志无效。")
        next_pw = hash_password(password) if password is not None else None
        with self._lock:
            record = self._accounts.get(user_id)
            if record is None:
                raise AccountNotFound(user_id)
            if (record["role"] == "admin" and not record["disabled"]) and (
                next_role == "member" or disabled is True
            ):
                other_admin = any(
                    item["role"] == "admin" and not item["disabled"] and item["user_id"] != user_id
                    for item in self._accounts.values()
                )
                if not other_admin:
                    raise AuthStoreError("last_admin_required", "至少需要保留一名启用中的管理员。")
            if next_name is not None:
                record["display_name"] = next_name
            if next_role is not None:
                record["role"] = next_role
            if disabled is not None:
                record["disabled"] = disabled
            if next_pw is not None:
                record["password_hash"] = next_pw
            if clear_default_workspace:
                record["default_workspace"] = None
            elif default_workspace is not None:
                record["default_workspace"] = default_workspace
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            if disabled is True or next_pw is not None:
                for sess in self._sessions.values():
                    if sess["user_id"] == user_id:
                        sess["revoked"] = True
            return _project_account(record)

    def change_own_password(
        self,
        user_id: str,
        *,
        current_password: str,
        new_password: str,
        keep_token: str | None = None,
    ) -> None:
        next_hash = hash_password(new_password)
        keep_hash = hash_session_token(keep_token) if keep_token else None
        with self._lock:
            record = self._accounts.get(user_id)
            if record is None:
                raise AccountNotFound(user_id)
            if record["auth_provider"] != "local":
                raise AuthStoreError("password_change_unsupported", "外部认证账号不支持本地修改密码。")
            if not verify_password(current_password, record["password_hash"]):
                raise AuthStoreError("invalid_current_password", "原密码不正确。")
            record["password_hash"] = next_hash
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            for tok_hash, sess in self._sessions.items():
                if sess["user_id"] == user_id and tok_hash != keep_hash:
                    sess["revoked"] = True

    def create_session(self, user_id: str, *, user_agent: str = "") -> tuple[str, dict[str, Any]]:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_session_token(raw_token)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=self.session_ttl_seconds)
        with self._lock:
            self._sessions[token_hash] = {
                "token_hash": token_hash,
                "user_id": user_id,
                "expires_at": expires_at,
                "revoked": False,
                "created_at": now,
                "last_seen_at": now,
                "user_agent": str(user_agent or "")[:240],
            }
        return raw_token, {
            "user_id": user_id,
            "expires_at": expires_at.isoformat(),
        }

    def resolve_session(self, raw_token: str) -> dict[str, Any] | None:
        if not raw_token or len(raw_token) > 256:
            return None
        token_hash = hash_session_token(raw_token)
        now = datetime.now(timezone.utc)
        with self._lock:
            sess = self._sessions.get(token_hash)
            if sess is None or sess["revoked"]:
                return None
            if sess["expires_at"] <= now:
                return None
            account = self._accounts.get(sess["user_id"])
            if account is None or account["disabled"]:
                return None
            if (now - sess["last_seen_at"]).total_seconds() >= _LAST_SEEN_REFRESH_SECONDS:
                sess["last_seen_at"] = now
                sess["expires_at"] = now + timedelta(seconds=self.session_ttl_seconds)
            return _project_account(account)

    def revoke_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = hash_session_token(raw_token)
        with self._lock:
            sess = self._sessions.get(token_hash)
            if sess is not None:
                sess["revoked"] = True
