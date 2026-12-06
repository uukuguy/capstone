"""Tests for user account store, scrypt hashing, sessions, and PostgreSQL parity."""

from __future__ import annotations

import os
import uuid

import pytest

from capstone_agent.user_auth_store import (
    AccountAlreadyExists,
    AuthStoreError,
    BootstrapAlreadyCompleted,
    InMemoryUserAuthStore,
    PostgresUserAuthStore,
    hash_password,
    hash_session_token,
    verify_password,
)


def _pg_dsn() -> str:
    dsn = os.environ.get("CAPSTONE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("PostgreSQL user auth tests require CAPSTONE_TEST_DATABASE_URL")
    return dsn


def _exercise_store(store) -> None:
    assert store.has_any_accounts() is False
    admin = store.create_bootstrap_admin(
        username="admin",
        display_name="系统管理员",
        password="AdminPassword123!",
    )
    assert admin["role"] == "admin"
    assert "password_hash" not in admin
    assert store.has_any_accounts() is True

    with pytest.raises(BootstrapAlreadyCompleted):
        store.create_bootstrap_admin(
            username="admin2",
            display_name="重复管理员",
            password="AdminPassword123!",
        )

    alice = store.create_account(
        username="alice.grid",
        display_name="Alice",
        password="AlicePassword99!",
        role="member",
    )
    assert alice["role"] == "member"

    with pytest.raises(AccountAlreadyExists):
        store.create_account(
            username="ALICE.GRID",
            display_name="Alice Dup",
            password="AlicePassword99!",
        )

    assert store.authenticate_local("alice.grid", "wrong-pass") is None
    authed = store.authenticate_local("alice.grid", "AlicePassword99!")
    assert authed is not None and authed["user_id"] == alice["user_id"]

    tok1, _ = store.create_session(alice["user_id"], user_agent="pytest")
    tok2, _ = store.create_session(alice["user_id"], user_agent="pytest-2")
    assert hash_session_token(tok1) != tok1
    resolved = store.resolve_session(tok1)
    assert resolved is not None and resolved["username"] == "alice.grid"

    # Changing own password revokes other sessions while preserving current session.
    store.change_own_password(
        alice["user_id"],
        current_password="AlicePassword99!",
        new_password="AliceNewPassword99!",
        keep_token=tok1,
    )
    assert store.resolve_session(tok1) is not None
    assert store.resolve_session(tok2) is None

    # Disabling account revokes remaining sessions and blocks login.
    store.update_account(alice["user_id"], disabled=True)
    assert store.resolve_session(tok1) is None
    assert store.authenticate_local("alice.grid", "AliceNewPassword99!") is None

    # Cannot disable or demote the sole remaining active admin.
    with pytest.raises(AuthStoreError) as err:
        store.update_account(admin["user_id"], disabled=True)
    assert err.value.code == "last_admin_required"
    with pytest.raises(AuthStoreError) as err2:
        store.update_account(admin["user_id"], role="member")
    assert err2.value.code == "last_admin_required"


def test_scrypt_hashing_and_verification() -> None:
    digest = hash_password("StrongPass123!")
    assert digest.startswith("scrypt$")
    assert verify_password("StrongPass123!", digest) is True
    assert verify_password("WrongPass123!", digest) is False
    assert verify_password("StrongPass123!", "invalid") is False


def test_in_memory_user_auth_store() -> None:
    _exercise_store(InMemoryUserAuthStore())


def test_postgres_user_auth_store() -> None:
    dsn = _pg_dsn()
    store = PostgresUserAuthStore(dsn)
    store.initialize()
    store.initialize()
    # Isolated reset when running against dedicated test DB
    suffix = uuid.uuid4().hex[:6]
    if not store.has_any_accounts():
        _exercise_store(store)
    else:
        acct = store.create_account(
            username=f"pguser_{suffix}",
            display_name="PG 测试用户",
            password="PgPassword123!",
        )
        tok, _ = store.create_session(acct["user_id"])
        assert store.resolve_session(tok) is not None
        store.revoke_session(tok)
        assert store.resolve_session(tok) is None
