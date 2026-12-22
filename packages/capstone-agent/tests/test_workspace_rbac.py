"""Tests for private/shared workspace isolation and owner/editor/viewer RBAC."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from capstone_agent.host_api import create_host_app
from capstone_agent.thread_service import InMemoryThreadService, ThreadCreator, ThreadNotFound
from capstone_agent.user_auth_store import InMemoryUserAuthStore
from capstone_agent.workspace_registry import InMemoryWorkspaceStore
from test_thread_http_api import WorkerRegistry, _Ledger


def _snapshot(thread_id: str):
    class _Store:
        def create_thread(self, snapshot):
            return snapshot

    snap = ThreadCreator(_Store(), None).create(model_free=True)
    return replace(snap, thread_id=thread_id)


class _MultiThreadService(InMemoryThreadService):
    def __init__(self, initial_snapshot):
        super().__init__(initial_snapshot)
        self._threads = {initial_snapshot.thread_id: initial_snapshot}
        self._workspaces = {initial_snapshot.thread_id: "enterprise"}

    def create_thread(self, snapshot, *, workspace_name: str = "enterprise"):
        self._threads[snapshot.thread_id] = snapshot
        self._workspaces[snapshot.thread_id] = workspace_name
        return snapshot

    def require_workspace(self, thread_id: str, workspace_name: str) -> None:
        if thread_id not in self._threads or self._workspaces.get(thread_id) != workspace_name:
            raise ThreadNotFound(thread_id)

    def snapshot(self, thread_id: str):
        if thread_id not in self._threads:
            raise ThreadNotFound(thread_id)
        return self._threads[thread_id]


class _StubCatalog:
    default_model_id = "ieee39"

    def resolve(self, model_id: str | None = None):
        raise AssertionError("model_free creation should not resolve a model")


def test_private_workspace_isolation_and_shared_rbac_matrix() -> None:
    thread_service = _MultiThreadService(_snapshot("thr_rbac_seed"))
    workspace_store = InMemoryWorkspaceStore()
    auth_store = InMemoryUserAuthStore()
    app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token="op-secret-token",
        allowed_hosts={"testserver", "127.0.0.1"},
        allowed_origins={"http://127.0.0.1:5174"},
        thread_service=thread_service,
        thread_creator=ThreadCreator(thread_service, _StubCatalog()),
        workspace_store=workspace_store,
        auth_mode="account",
        user_auth_store=auth_store,
    )

    admin_client = TestClient(app, base_url="http://127.0.0.1")
    assert admin_client.post(
        "/api/v1/auth/bootstrap",
        json={"username": "alice", "display_name": "Alice", "password": "AlicePassword123!"},
    ).status_code == 201

    bob_created = admin_client.post(
        "/api/v1/admin/users",
        headers={"X-Capstone-CSRF": "1"},
        json={"username": "bob", "display_name": "Bob", "password": "BobPassword123!", "role": "member"},
    )
    assert bob_created.status_code == 201
    bob_id = bob_created.json()["user"]["user_id"]

    # Create a thread in Alice's personal private workspace.
    thread_service.create_thread(_snapshot("thr_alice_priv"), workspace_name="personal-alice")

    # Alice creates a shared team workspace and invites Bob as viewer first.
    team_res = admin_client.post(
        "/api/v1/workspaces",
        headers={"X-Capstone-CSRF": "1", "Capstone-Thread-Version": "2"},
        json={"name": "team-grid", "display_name": "电网协同", "visibility": "shared"},
    )
    assert team_res.status_code == 201
    assert team_res.json()["workspace"]["my_role"] == "owner"

    thread_service.create_thread(_snapshot("thr_team_1"), workspace_name="team-grid")

    add_viewer = admin_client.put(
        "/api/v1/workspaces/team-grid/members/" + bob_id,
        headers={"X-Capstone-CSRF": "1"},
        json={"role": "viewer"},
    )
    assert add_viewer.status_code == 200
    assert add_viewer.json()["member"]["role"] == "viewer"

    # Candidate search returns Bob cleanly without password hashes.
    candidates = admin_client.get("/api/v1/workspaces/team-grid/member-candidates?q=bob")
    assert candidates.status_code == 200
    assert [c["username"] for c in candidates.json()["candidates"]] == ["bob"]

    # Bob signs in with a separate client.
    bob_client = TestClient(app, base_url="http://127.0.0.1")
    assert bob_client.post(
        "/api/v1/auth/login",
        json={"username": "bob", "password": "BobPassword123!"},
    ).status_code == 200

    # Bob sees own personal-bob, legacy enterprise, and team-grid (viewer), NOT personal-alice.
    bob_ws = {item["name"]: item for item in bob_client.get("/api/v1/workspaces").json()["workspaces"]}
    assert "personal-bob" in bob_ws and bob_ws["personal-bob"]["my_role"] == "owner"
    assert "enterprise" in bob_ws and bob_ws["enterprise"]["my_role"] == "editor"
    assert "team-grid" in bob_ws and bob_ws["team-grid"]["my_role"] == "viewer"
    assert "personal-alice" not in bob_ws

    # Alice is an authenticated administrator. Visiting Bob's space must not add a membership.
    admin_id = admin_client.get("/api/v1/auth/me").json()["user"]["user_id"]
    workspace_store.create_workspace(name="bob-lab", visibility="private", owner_user_id=bob_id)
    before_members = workspace_store.list_members("personal-bob")
    listed = admin_client.get("/api/v1/workspaces").json()
    roles = {item["name"]: item["my_role"] for item in listed["workspaces"]}
    assert roles["personal-alice"] == "owner"
    assert roles["personal-bob"] == "editor"
    assert "bob-lab" not in roles
    assert listed["default_workspace"] == "personal-alice"
    assert workspace_store.resolve_user_role("personal-bob", admin_id) is None
    assert workspace_store.resolve_user_role("personal-bob", admin_id, is_admin=True) == "editor"
    headers = {"Capstone-Workspace": "personal-bob", "Capstone-Thread-Version": "2"}
    thread_service.create_thread(_snapshot("thr_bob_private"), workspace_name="personal-bob")
    assert admin_client.get("/api/v1/threads/thr_bob_private", headers=headers).status_code == 200
    assert admin_client.get("/api/v1/threads/thr_alice_priv", headers=headers).status_code == 404
    created = admin_client.post("/api/v1/threads", headers=headers, json={})
    assert created.status_code == 201
    assert admin_client.post(
        "/api/v1/threads/thr_bob_private/archive", headers=headers, json={"archived": True},
    ).status_code == 403
    assert admin_client.delete("/api/v1/threads/thr_bob_private", headers=headers).status_code == 403
    assert admin_client.get("/api/v1/threads/thr_bob_private", headers=headers).status_code == 200
    assert admin_client.patch("/api/v1/workspaces/personal-bob", json={"display_name": "Renamed"}).status_code == 403
    assert admin_client.put(
        f"/api/v1/workspaces/personal-bob/members/{admin_id}", json={"role": "owner"},
    ).status_code == 403
    assert workspace_store.list_members("personal-bob") == before_members
    assert workspace_store.get_workspace("personal-bob")["owner_user_id"] == bob_id
    assert admin_client.get("/api/v1/auth/me").json()["user"]["user_id"] == admin_id
    assert bob_client.get("/api/v1/threads/thr_bob_private", headers=headers).status_code == 200
    assert admin_client.get("/api/v1/threads/thr_bob_private").status_code == 404
    assert admin_client.post("/api/v1/threads", headers={"Capstone-Workspace": "personal-bob"}).status_code == 403

    # Bob cannot read Alice's private workspace or probe threads inside it (both valid and missing thread IDs return 403).
    for tid in ("thr_alice_priv", "thr_does_not_exist"):
        forbidden = bob_client.get(
            f"/api/v1/threads/{tid}",
            headers={"Capstone-Workspace": "personal-alice", "Capstone-Thread-Version": "2"},
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["error"] == "workspace_forbidden"

    # As viewer on team-grid, Bob can read threads but cannot mutate/create threads or edit workspace.
    read_team = bob_client.get(
        "/api/v1/threads/thr_team_1",
        headers={"Capstone-Workspace": "team-grid", "Capstone-Thread-Version": "2"},
    )
    assert read_team.status_code == 200

    blocked_write = bob_client.post(
        "/api/v1/threads",
        headers={
            "Capstone-Workspace": "team-grid",
            "Capstone-Thread-Version": "2",
            "X-Capstone-CSRF": "1",
        },
        json={},
    )
    assert blocked_write.status_code == 403
    assert blocked_write.json()["error"] == "workspace_read_only"

    assert bob_client.patch(
        "/api/v1/workspaces/team-grid",
        headers={"X-Capstone-CSRF": "1"},
        json={"display_name": "Unauthorized Rename"},
    ).status_code == 403

    # Promote Bob to editor -> write succeeds.
    assert admin_client.put(
        "/api/v1/workspaces/team-grid/members/" + bob_id,
        headers={"X-Capstone-CSRF": "1"},
        json={"role": "editor"},
    ).status_code == 200
    allowed_write = bob_client.post(
        "/api/v1/threads",
        headers={
            "Capstone-Workspace": "team-grid",
            "Capstone-Thread-Version": "2",
            "X-Capstone-CSRF": "1",
        },
        json={},
    )
    assert allowed_write.status_code == 201

    # Alice (sole owner) cannot be removed or demoted.
    alice_id = admin_client.get("/api/v1/auth/me").json()["user"]["user_id"]
    assert admin_client.delete(
        f"/api/v1/workspaces/team-grid/members/{alice_id}",
        headers={"X-Capstone-CSRF": "1"},
    ).status_code == 409

    # Personal private workspace cannot be archived or shared.
    assert admin_client.patch(
        "/api/v1/workspaces/personal-alice",
        headers={"X-Capstone-CSRF": "1"},
        json={"archived": True},
    ).status_code == 409
    assert admin_client.patch(
        "/api/v1/workspaces/personal-alice",
        headers={"X-Capstone-CSRF": "1"},
        json={"visibility": "shared"},
    ).status_code == 409
