"""HMAC session token minting, zero-egress HTML/MD sanitization, .oa.zip packing, and internal bridge."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import time
from typing import Any, Callable
import uuid
import urllib.parse
import urllib.request
import zipfile

from .internal_http import urlopen


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _unb64url(text: str) -> bytes:
    pad = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


_EXTERNAL_SCHEME_RE = re.compile(r'^\s*(?:https?:|//|javascript:|vbscript:|file:)', re.IGNORECASE)
_MD_IMAGE_RE = re.compile(r'!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
_HTML_ATTR_URL_RE = re.compile(r'(\b(?:src|href)\s*=\s*["\'])([^"\']+)(["\'])', re.IGNORECASE)
_HTML_CSS_URL_RE = re.compile(r'(url\(\s*["\']?)([^)"\']+)(["\']?\s*\))', re.IGNORECASE)
_ZIP_FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def is_external_url(url: str) -> bool:
    return bool(_EXTERNAL_SCHEME_RE.match(url or ''))


def pack_artifact_bundle(files: dict[str, bytes]) -> tuple[bytes, str]:
    """Build deterministic .oa.zip archive bytes and return (zip_bytes, sha256_hex)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            clean_name = name.lstrip('/').replace('..', '')
            if not clean_name:
                continue
            info = zipfile.ZipInfo(filename=clean_name, date_time=_ZIP_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[name])
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()


def inline_local_markdown_images(
    markdown: str,
    resolver: Callable[[str], tuple[bytes, str] | None],
) -> tuple[str, list[str]]:
    """Inline authenticated local images as data URIs and block any external URL image reference."""
    blocked: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        alt, target = match.group(1), match.group(2).strip()
        if is_external_url(target):
            blocked.append(target)
            label = alt or target
            return f'[已拦截外部图片: {label}]'
        if target.lower().startswith('data:image/'):
            return match.group(0)
        resolved = resolver(target)
        if resolved is None:
            label = alt or target
            return f'[本地图片未解析: {label}]'
        raw_bytes, mime = resolved
        clean_mime = mime.split(';')[0].strip().lower()
        if not clean_mime.startswith('image/'):
            blocked.append(target)
            return f'[已拦截非图片资源: {alt or target}]'
        encoded = base64.b64encode(raw_bytes).decode('ascii')
        return f'![{alt}](data:{clean_mime};base64,{encoded})'

    rewritten = _MD_IMAGE_RE.sub(_replace, markdown or '')
    return rewritten, blocked


def inspect_html_self_contained(html: str) -> dict[str, Any]:
    """Inspect single-file HTML for external resource URLs violating zero-egress policy."""
    blocked: list[str] = []
    for regex in (_HTML_ATTR_URL_RE, _HTML_CSS_URL_RE):
        for match in regex.finditer(html or ''):
            candidate = match.group(2).strip()
            if not candidate or candidate.startswith(('#', 'data:', 'blob:')):
                continue
            if is_external_url(candidate) and candidate not in blocked:
                blocked.append(candidate)
    return {'self_contained': len(blocked) == 0, 'blocked_external_refs': blocked}


def sanitize_html_external_refs(html: str) -> tuple[str, list[str]]:
    """Strip external URLs from HTML src/href/css url() references for zero-egress intranet rendering."""
    blocked: list[str] = []

    def _sub_url(match: re.Match[str]) -> str:
        prefix, candidate, suffix = match.group(1), match.group(2).strip(), match.group(3)
        if not candidate or candidate.startswith(('#', 'data:', 'blob:')):
            return match.group(0)
        if is_external_url(candidate):
            if candidate not in blocked:
                blocked.append(candidate)
            return f'{prefix}about:blank{suffix}'
        return match.group(0)

    cleaned = _HTML_ATTR_URL_RE.sub(_sub_url, html or '')
    cleaned = _HTML_CSS_URL_RE.sub(_sub_url, cleaned)
    return cleaned, blocked


def build_published_product_ref(
    *,
    workspace_id: str,
    thread_id: str,
    artifact: dict[str, Any],
    revision: int,
    export_format: str,
    export_digest: str,
    bundle_digest: str,
) -> dict[str, Any]:
    """Build a Capstone product reference payload for an immutable published artifact snapshot."""
    return {
        'schema': 'capstone-product-ref/1',
        'origin': 'capstone_artifact',
        'workspace_id': workspace_id,
        'thread_id': thread_id,
        'artifact_id': artifact['artifact_id'],
        'artifact_type': artifact['artifact_type'],
        'title': artifact['title'],
        'revision': revision,
        'export_format': export_format,
        'digest': export_digest,
        'bundle_digest': bundle_digest,
        'source_refs': artifact.get('source_refs_json') or [],
    }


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

    def verify_control_token(self, provided: str | None) -> bool:
        if not self.control_token or not provided:
            return False
        return hmac.compare_digest(provided.encode('utf-8'), self.control_token.encode('utf-8'))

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

    def embed_url(
        self,
        *,
        artifact_id: str,
        token: str,
        artifact_type: str | None = None,
        title: str | None = None,
    ) -> str:
        params: dict[str, str] = {
            'embed': 'capstone',
            'ask': '0',
            'toolbar': '0',
            'cap_token': token,
        }
        if artifact_type:
            params['type'] = artifact_type
        if title:
            params['title'] = title
        return f'/artifacts-ui/a/{artifact_id}?{urllib.parse.urlencode(params)}'

    def ensure_remote_artifact(
        self,
        *,
        artifact_id: str,
        artifact_type: str,
        title: str,
        owner_user: str,
        file_name: str | None = None,
        content: str | None = None,
        content_bytes: bytes | None = None,
        overwrite_if_empty: bool = False,
    ) -> bool:
        """Best-effort sync of newly created artifact metadata/content into Open Artifacts host catalog."""
        if not self.artifacts_origin or not self.control_token:
            return False
        body: dict[str, Any] = {
            'artifact_id': artifact_id,
            'artifact_type': artifact_type,
            'title': title,
            'owner_user': owner_user,
        }
        if file_name:
            body['file_name'] = file_name
        if overwrite_if_empty:
            body['overwrite_if_empty'] = True
        if content_bytes is not None and 0 < len(content_bytes) <= 32 * 1024 * 1024:
            body['content_base64'] = base64.b64encode(content_bytes).decode('ascii')
        elif content:
            body['content'] = content
        payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(
            f'{self.artifacts_origin}/__capstone/artifacts/ensure',
            data=payload,
            method='POST',
            headers={
                'Content-Type': 'application/json',
                'X-Capstone-Artifacts-Control-Token': self.control_token,
            },
        )
        try:
            with urlopen(req, timeout=30.0) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False
