"""HTTP tests for CAPSTONE_AUTH_MODE=account, cookies, CSRF, admin users, and SSO proxy boundary."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from capstone_agent.host_api import create_host_app
from capstone_agent.thread_service import InMemoryThreadService, ThreadCreator
from capstone_agent.user_auth_store import InMemoryUserAuthStore
from capstone_agent.workspace_registry import InMemoryWorkspaceStore
from test_thread_http_api import WorkerRegistry, _Ledger


def _snapshot(thread_id: str):
    class _Store:
        def create_thread(self, snapshot):
            return snapshot

    snap = ThreadCreator(_Store(), None).create(model_free=True)
    return replace(snap, thread_id=thread_id)


class _StubCatalog:
    default_model_id = "ieee39"

    def resolve(self, model_id: str | None = None):
        raise AssertionError("model_free creation should not resolve a model")


def _make_account_app(
    *,
    bootstrap_secret: str | None = None,
    sso_trusted_proxy: bool = False,
    sso_proxy_secret: str | None = None,
):
    thread_service = InMemoryThreadService(_snapshot("thr_auth_seed"))
    workspace_store = InMemoryWorkspaceStore()
    auth_store = InMemoryUserAuthStore()
    app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token="op-secret-token",
        allowed_hosts={"testserver", "localhost", "127.0.0.1"},
        allowed_origins={"http://127.0.0.1:5174"},
        thread_service=thread_service,
        thread_creator=ThreadCreator(thread_service, _StubCatalog()),
        workspace_store=workspace_store,
        auth_mode="account",
        user_auth_store=auth_store,
        auth_bootstrap_secret=bootstrap_secret,
        sso_trusted_proxy=sso_trusted_proxy,
        sso_proxy_secret=sso_proxy_secret,
    )
    return app, thread_service, workspace_store, auth_store


def test_account_mode_bootstrap_login_cookie_csrf_and_admin_flow() -> None:
    app, _threads, _ws, _auth = _make_account_app(bootstrap_secret="init-secret-99")
    client = TestClient(app)

    access = client.get("/api/v1/thread-access")
    assert access.status_code == 200
    body = access.json()
    assert body["mode"] == "account"
    assert body["authenticated"] is False
    assert body["bootstrap_required"] is True

    # Unauthenticated thread requests fail with 401.
    assert client.get("/api/v1/threads", headers={"Capstone-Thread-Version": "2"}).status_code == 401

    # Wrong bootstrap secret is rejected.
    bad_boot = client.post(
        "/api/v1/auth/bootstrap",
        json={"username": "admin", "display_name": "管理员", "password": "AdminPass123!", "bootstrap_secret": "wrong"},
    )
    assert bad_boot.status_code == 403

    # Valid bootstrap sets HttpOnly SameSite=Lax cookie and creates personal workspace.
    ok_boot = client.post(
        "/api/v1/auth/bootstrap",
        json={
            "username": "admin",
            "display_name": "系统管理员",
            "password": "AdminPass123!",
            "bootstrap_secret": "init-secret-99",
        },
    )
    assert ok_boot.status_code == 201
    set_cookie = ok_boot.headers.get("set-cookie", "")
    assert "capstone_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()
    boot_data = ok_boot.json()
    assert boot_data["user"]["role"] == "admin"
    assert boot_data["user"]["personal_workspace"] == "personal-admin"

    # CORS credential headers emitted for allowlisted origin.
    cors_res = client.get(
        "/api/v1/auth/me",
        headers={"Origin": "http://127.0.0.1:5174"},
    )
    assert cors_res.status_code == 200
    assert cors_res.headers.get("access-control-allow-credentials") == "true"
    assert cors_res.json()["authenticated"] is True

    # Cookie-authenticated mutating request without X-Capstone-CSRF / JSON content-type / version header fails CSRF check.
    csrf_fail = client.post("/api/v1/workspaces", content="plain")
    assert csrf_fail.status_code == 403
    assert csrf_fail.json()["error"] == "csrf_check_failed"

    # Admin creates a second member user; password_hash never leaks.
    create_user = client.post(
        "/api/v1/admin/users",
        headers={"X-Capstone-CSRF": "1"},
        json={"username": "bob", "display_name": "Bob", "password": "BobPassword123!", "role": "member"},
    )
    assert create_user.status_code == 201
    bob = create_user.json()["user"]
    assert "password_hash" not in bob
    assert bob["default_workspace"] == "personal-bob"

    # Logout revokes session cookie.
    assert client.post("/api/v1/auth/logout", headers={"X-Capstone-CSRF": "1"}).status_code == 200
    assert client.get("/api/v1/auth/me").json()["authenticated"] is False

    # Login as Bob succeeds and non-admin cannot call /api/v1/admin/users.
    login_bob = client.post("/api/v1/auth/login", json={"username": "bob", "password": "BobPassword123!"})
    assert login_bob.status_code == 200
    assert login_bob.json()["user"]["personal_workspace"] == "personal-bob"
    assert client.get("/api/v1/admin/users").status_code == 403

    # Bob changes password; session remains valid for current cookie.
    pw_res = client.post(
        "/api/v1/auth/password",
        headers={"X-Capstone-CSRF": "1"},
        json={"current_password": "BobPassword123!", "new_password": "BobNewPassword456!"},
    )
    assert pw_res.status_code == 200
    assert client.get("/api/v1/auth/me").json()["authenticated"] is True

    # Open mode remains completely unaffected when CAPSTONE_AUTH_MODE is omitted / open.
    open_app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token="op-secret-token",
        allowed_hosts={"testserver"},
        allowed_origins={"http://127.0.0.1:5174"},
        thread_open_access=True,
        thread_service=InMemoryThreadService(_snapshot("thr_open_seed")),
        workspace_store=InMemoryWorkspaceStore(),
    )
    open_client = TestClient(open_app)
    assert open_client.get("/api/v1/thread-access").json()["mode"] == "open"
    assert open_client.get("/api/v1/threads", headers={"Capstone-Thread-Version": "2"}).status_code == 200


def test_proxy_header_sso_provider_boundary() -> None:
    app, _threads, _ws, _auth = _make_account_app(
        sso_trusted_proxy=True,
        sso_proxy_secret="proxy-shared-secret",
    )
    client = TestClient(app)

    # Without trusted proxy secret, forwarded user headers are ignored.
    untrusted = client.get(
        "/api/v1/auth/me",
        headers={"X-Forwarded-User": "sso_user"},
    )
    assert untrusted.status_code == 200
    assert untrusted.json()["authenticated"] is False

    # With matching proxy secret, user is authenticated and auto-provisioned.
    trusted = client.get(
        "/api/v1/auth/me",
        headers={
            "X-Forwarded-User": "sso_user",
            "X-Forwarded-Display-Name": "Intranet Dispatcher",
            "X-Capstone-Proxy-Secret": "proxy-shared-secret",
        },
    )
    assert trusted.status_code == 200
    data = trusted.json()
    assert data["authenticated"] is True
    assert data["user"]["username"] == "sso_user"
    assert data["user"]["auth_provider"] == "proxy_header"
    assert data["user"]["personal_workspace"] == "personal-sso_user"
