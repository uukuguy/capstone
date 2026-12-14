"""HMAC session token minting and internal bridge to services/capstone-artifacts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any
import uuid


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _unb64url(text: str) -> bytes:
    pad = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def mint_artifact_session_token(
    *,
    user_id: str,
    workspace_id: str,
    thread_id: str,
    artifact_id: str,
    role: str,
    lane: str,
    secret: str,
    ttl_seconds: int = 600,
) -> str:
    if role not in ('owner', 'editor', 'viewer'):
        raise ValueError(f'Invalid role: {role}')
    if len(secret) < 16:
        raise ValueError('Token secret must be at least 16 characters')
    header = _b64url(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode('utf-8'))
    payload = _b64url(
        json.dumps(
            {
                'sub': user_id,
                'workspace_id': workspace_id,
                'thread_id': thread_id,
                'artifact_id': artifact_id,
                'role': role,
                'lane': lane,
                'exp': int(time.time()) + ttl_seconds,
                'jti': uuid.uuid4().hex,
            },
            separators=(',', ':'),
        ).encode('utf-8')
    )
    signing_input = f'{header}.{payload}'.encode('ascii')
    sig = _b64url(hmac.new(secret.encode('utf-8'), signing_input, hashlib.sha256).digest())
    return f'{header}.{payload}.{sig}'


def verify_artifact_session_token(token: str, secret: str, *, now_sec: int | None = None) -> dict[str, Any] | None:
    if not token or len(secret) < 16:
        return None
    parts = token.split('.')
    if len(parts) != 3:
        return None
    header_b64, payload_b64, sig_b64 = parts
    expected = hmac.new(secret.encode('utf-8'), f'{header_b64}.{payload_b64}'.encode('ascii'), hashlib.sha256).digest()
    try:
        actual = _unb64url(sig_b64)
        if not hmac.compare_digest(actual, expected):
            return None
        claims = json.loads(_unb64url(payload_b64).decode('utf-8'))
    except Exception:
        return None
    now = int(time.time()) if now_sec is None else now_sec
    if not isinstance(claims, dict) or not isinstance(claims.get('exp'), int) or claims['exp'] < now:
        return None
    return claims


class ArtifactsBridge:
    def __init__(self, *, artifacts_origin: str, control_token: str, token_secret: str, lane: str = 'default') -> None:
        self.artifacts_origin = artifacts_origin.rstrip('/')
        self.control_token = control_token
        self.token_secret = token_secret
        self.lane = lane

    def mint_token(self, *, user_id: str, workspace_id: str, thread_id: str, artifact_id: str, role: str) -> str:
        return mint_artifact_session_token(
            user_id=user_id,
            workspace_id=workspace_id,
            thread_id=thread_id,
            artifact_id=artifact_id,
            role=role,
            lane=self.lane,
            secret=self.token_secret,
        )

    def embed_url(self, *, artifact_id: str, token: str) -> str:
        return f'/artifacts-ui/a/{artifact_id}?embed=capstone&ask=0&cap_token={token}'
