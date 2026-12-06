"""Explicit, portable hosted-service bindings without provider-specific loops."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

from capstone_agent.artifacts import ArtifactService, GCSObjectStore, S3ObjectStore
from capstone_agent.ledger import Ledger


_HOST = re.compile(r"^[A-Za-z0-9.-]+$")
_EXECUTION_LANE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_EXECUTOR_NODE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@dataclass(frozen=True, slots=True)
class HostSettings:
    database_url: str = field(repr=False)
    operator_token: str = field(repr=False)
    allowed_hosts: frozenset[str]
    allowed_origins: frozenset[str]
    artifact_backend: str
    artifact_bucket: str
    s3_endpoint: str | None
    port: int
    bind_host: str
    runs_root: Path
    public_demo: bool
    session_idle_seconds: int
    worker_max_sessions: int
    worker_wake_url: str | None
    thread_family: str | None
    public_provider: str | None
    public_model: str | None
    thread_open_access: bool = False
    execution_lane: str = "default"
    executor_node_id: str | None = None
    companion_lanes: tuple[dict[str, str], ...] = ()
    auth_mode: str | None = None
    auth_bootstrap_secret: str | None = None
    auth_cookie_secure: bool = False
    auth_session_ttl_seconds: int = 7 * 24 * 3600
    auth_session_cookie_name: str = "capstone_session"
    sso_trusted_proxy: bool = False
    sso_user_header: str = "X-Forwarded-User"
    sso_display_name_header: str = "X-Forwarded-Display-Name"
    sso_proxy_secret: str | None = None
    auth_seamless_workspace_users: tuple[tuple[str, str], ...] = ()


def _origin(value: str) -> bool:
    parsed = urlsplit(value)
    return (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
            and parsed.netloc == parsed.netloc.lower()
            and parsed.path == "" and not parsed.query and not parsed.fragment
            and parsed.username is None and parsed.password is None)


def load_host_settings(environment: Mapping[str, str]) -> HostSettings:
    from .application_capacity import initialize_capacity
    initialize_capacity(environment=environment)
    database_url = environment.get("DATABASE_URL", "")
    token = environment.get("CAPSTONE_OPERATOR_TOKEN", "")
    token_file = environment.get("CAPSTONE_OPERATOR_TOKEN_FILE", "")
    if token and token_file:
        raise ValueError("operator token source is ambiguous")
    if token_file:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    hosts = frozenset(item.strip().lower() for item in
                      environment.get("CAPSTONE_ALLOWED_HOSTS", "").split(",") if item.strip())
    origins = frozenset(item.strip() for item in
                        environment.get("CAPSTONE_ALLOWED_ORIGINS", "").split(",") if item.strip())
    backend = environment.get("CAPSTONE_ARTIFACT_BACKEND", "")
    bucket = environment.get("CAPSTONE_ARTIFACT_BUCKET", "")
    endpoint = environment.get("CAPSTONE_S3_ENDPOINT") or None
    worker_wake_url = environment.get("CAPSTONE_WORKER_WAKE_URL") or None
    thread_family = environment.get("CAPSTONE_THREAD_FAMILY") or None
    public_provider = environment.get("CAPSTONE_PUBLIC_PROVIDER") or None
    public_model = environment.get("CAPSTONE_PUBLIC_MODEL") or None
    try:
        port = int(environment.get("PORT", "8766"))
    except ValueError:
        raise ValueError("PORT is invalid") from None
    bind_host = environment.get("CAPSTONE_BIND_HOST", "0.0.0.0")
    demo_setting = environment.get("CAPSTONE_PUBLIC_DEMO", "false").lower()
    if demo_setting not in {"true", "false"}:
        raise ValueError("CAPSTONE_PUBLIC_DEMO is invalid")
    thread_access_setting = environment.get("CAPSTONE_THREAD_OPEN_ACCESS", "false").lower()
    if thread_access_setting not in {"true", "false"}:
        raise ValueError("CAPSTONE_THREAD_OPEN_ACCESS is invalid")
    try:
        session_idle_seconds = int(environment.get("CAPSTONE_SESSION_IDLE_SECONDS", "600"))
    except ValueError:
        raise ValueError("CAPSTONE_SESSION_IDLE_SECONDS is invalid") from None
    if not 60 <= session_idle_seconds <= 86400:
        raise ValueError("CAPSTONE_SESSION_IDLE_SECONDS is invalid")
    try:
        worker_max_sessions = int(environment.get("CAPSTONE_WORKER_MAX_SESSIONS", "8"))
    except ValueError:
        raise ValueError("CAPSTONE_WORKER_MAX_SESSIONS is invalid") from None
    if not 1 <= worker_max_sessions <= 64:
        raise ValueError("CAPSTONE_WORKER_MAX_SESSIONS is invalid")
    if not database_url.startswith(("postgresql://", "postgres://")):
        raise ValueError("DATABASE_URL is invalid")
    if len(token) < 8:
        raise ValueError("operator token is invalid")
    if not hosts or any(not _HOST.fullmatch(host) for host in hosts):
        raise ValueError("allowed hosts are invalid")
    if not origins or any(not _origin(origin) for origin in origins):
        raise ValueError("allowed origins are invalid")
    if backend not in {"s3", "gcs"} or not bucket:
        raise ValueError("artifact storage is invalid")
    if endpoint is not None and (backend != "s3" or not _origin(endpoint)):
        raise ValueError("S3 endpoint is invalid")
    if worker_wake_url is not None:
        parsed_wake = urlsplit(worker_wake_url)
        if (not _origin(worker_wake_url) or parsed_wake.scheme != "http"
                or parsed_wake.port is None
                or not _HOST.fullmatch(parsed_wake.hostname or "")):
            raise ValueError("CAPSTONE_WORKER_WAKE_URL is invalid")
    if thread_family is not None and (
        not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", thread_family)
    ):
        raise ValueError("CAPSTONE_THREAD_FAMILY is invalid")
    execution_lane = environment.get("CAPSTONE_EXECUTION_LANE") or "default"
    if not _EXECUTION_LANE.fullmatch(execution_lane):
        raise ValueError("CAPSTONE_EXECUTION_LANE is invalid")
    executor_node_id = environment.get("CAPSTONE_EXECUTOR_NODE_ID") or None
    if executor_node_id is not None and not _EXECUTOR_NODE.fullmatch(executor_node_id):
        raise ValueError("CAPSTONE_EXECUTOR_NODE_ID is invalid")
    companion_lanes: tuple[dict[str, str], ...] = ()
    raw_companions = environment.get("CAPSTONE_COMPANION_LANES_JSON") or ""
    if raw_companions:
        if len(raw_companions) > 4096:
            raise ValueError("CAPSTONE_COMPANION_LANES_JSON is invalid")
        try:
            parsed_companions = json.loads(raw_companions)
        except ValueError:
            raise ValueError("CAPSTONE_COMPANION_LANES_JSON is invalid") from None
        if not isinstance(parsed_companions, list) or len(parsed_companions) > 8:
            raise ValueError("CAPSTONE_COMPANION_LANES_JSON is invalid")
        validated_companions: list[dict[str, str]] = []
        seen_lanes: set[str] = set()
        for entry in parsed_companions:
            if not isinstance(entry, dict) or set(entry) != {"lane", "label", "origin"}:
                raise ValueError("CAPSTONE_COMPANION_LANES_JSON is invalid")
            lane_value = entry["lane"]
            label_value = entry["label"]
            origin_value = entry["origin"]
            if (not isinstance(lane_value, str) or not _EXECUTION_LANE.fullmatch(lane_value)
                    or lane_value in seen_lanes
                    or not isinstance(label_value, str) or not 1 <= len(label_value.strip()) <= 40
                    or any(ord(c) < 32 or ord(c) == 127 for c in label_value)
                    or not isinstance(origin_value, str) or not _origin(origin_value)):
                raise ValueError("CAPSTONE_COMPANION_LANES_JSON is invalid")
            seen_lanes.add(lane_value)
            validated_companions.append({
                "lane": lane_value,
                "label": label_value.strip(),
                "origin": origin_value,
            })
        companion_lanes = tuple(validated_companions)
    if port < 1 or port > 65535 or bind_host not in {"0.0.0.0", "127.0.0.1", "::"}:
        raise ValueError("server bind is invalid")
    auth_mode_raw = (environment.get("CAPSTONE_AUTH_MODE") or "").strip().lower()
    auth_mode = auth_mode_raw or None
    if auth_mode is not None and auth_mode not in {"open", "operator", "account"}:
        raise ValueError("CAPSTONE_AUTH_MODE is invalid")
    auth_bootstrap_secret = environment.get("CAPSTONE_AUTH_BOOTSTRAP_SECRET") or None
    auth_cookie_secure_raw = environment.get("CAPSTONE_AUTH_COOKIE_SECURE", "false").lower()
    if auth_cookie_secure_raw not in {"true", "false"}:
        raise ValueError("CAPSTONE_AUTH_COOKIE_SECURE is invalid")
    try:
        auth_session_ttl_seconds = int(environment.get("CAPSTONE_AUTH_SESSION_TTL_SECONDS", str(7 * 24 * 3600)))
    except ValueError:
        raise ValueError("CAPSTONE_AUTH_SESSION_TTL_SECONDS is invalid") from None
    if not 300 <= auth_session_ttl_seconds <= 30 * 86400:
        raise ValueError("CAPSTONE_AUTH_SESSION_TTL_SECONDS is invalid")
    auth_session_cookie_name = (environment.get("CAPSTONE_AUTH_SESSION_COOKIE_NAME") or "capstone_session").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", auth_session_cookie_name):
        raise ValueError("CAPSTONE_AUTH_SESSION_COOKIE_NAME is invalid")
    sso_trusted_raw = environment.get("CAPSTONE_SSO_TRUSTED_PROXY", "false").lower()
    if sso_trusted_raw not in {"true", "false"}:
        raise ValueError("CAPSTONE_SSO_TRUSTED_PROXY is invalid")
    sso_user_header = (environment.get("CAPSTONE_SSO_USER_HEADER") or "X-Forwarded-User").strip()
    sso_display_name_header = (environment.get("CAPSTONE_SSO_DISPLAY_NAME_HEADER") or "X-Forwarded-Display-Name").strip()
    sso_proxy_secret = environment.get("CAPSTONE_SSO_PROXY_SECRET") or None
    raw_seamless = (environment.get("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON") or "").strip()
    seamless_pairs: list[tuple[str, str]] = []
    if raw_seamless:
        if len(raw_seamless) > 4096:
            raise ValueError("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON is invalid")
        try:
            parsed_seamless = json.loads(raw_seamless)
        except ValueError:
            raise ValueError("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON is invalid") from None
        if not isinstance(parsed_seamless, dict) or len(parsed_seamless) > 16:
            raise ValueError("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON is invalid")
        for ws_key, user_val in parsed_seamless.items():
            if (
                not isinstance(ws_key, str)
                or not isinstance(user_val, str)
                or any(ord(c) < 32 or ord(c) == 127 for c in ws_key)
                or any(ord(c) < 32 or ord(c) == 127 for c in user_val)
            ):
                raise ValueError("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON is invalid")
            ws_clean = ws_key.strip()
            user_clean = user_val.strip().lower()
            if not 1 <= len(ws_clean) <= 128 or not 1 <= len(user_clean) <= 64 or any(c.isspace() for c in user_clean):
                raise ValueError("CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON is invalid")
            seamless_pairs.append((ws_clean, user_clean))
    default_runs = Path(__file__).resolve().parents[4] / "runs" / "capstone-agent"
    runs_root = Path(environment.get("CAPSTONE_RUNS_ROOT", str(default_runs)))
    return HostSettings(database_url, token, hosts, origins, backend, bucket,
                        endpoint, port, bind_host, runs_root, demo_setting == "true",
                        session_idle_seconds, worker_max_sessions, worker_wake_url,
                        thread_family, public_provider, public_model,
                        thread_access_setting == "true",
                        execution_lane, executor_node_id, companion_lanes,
                        auth_mode, auth_bootstrap_secret,
                        auth_cookie_secure_raw == "true", auth_session_ttl_seconds,
                        auth_session_cookie_name,
                        sso_trusted_raw == "true", sso_user_header,
                        sso_display_name_header, sso_proxy_secret,
                        tuple(seamless_pairs))


def build_artifacts(settings: HostSettings, ledger: Ledger) -> ArtifactService:
    if settings.artifact_backend == "s3":
        store = S3ObjectStore(settings.artifact_bucket, endpoint_url=settings.s3_endpoint)
    else:
        store = GCSObjectStore(settings.artifact_bucket)
    return ArtifactService(ledger, store, settings.runs_root)
