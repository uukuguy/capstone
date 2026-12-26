"""FastAPI HTTP routes for capstone-artifacts management, RBAC, session tokens, publish/export, and control tool."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from .artifacts_bridge import (
    build_published_product_ref,
    inline_local_markdown_images,
    inspect_html_self_contained,
    pack_artifact_bundle,
    sanitize_html_external_refs,
)
from .artifacts_sources import (
    SourceImmutabilityError,
    SourceValidationError,
    build_verified_grid_source,
    build_verified_retrieval_source,
    evaluate_sources_freshness,
)
from .artifacts_store import ArtifactLifecycleError, FolderDepthExceeded, VALID_TYPES

MAX_BODY_BYTES = 16384
MAX_CONTENT_BODY_BYTES = 2 * 1024 * 1024

_EXTENSION_TYPE_MAP: dict[str, str] = {
    '.html': 'page',
    '.htm': 'page',
    '.md': 'docs',
    '.markdown': 'docs',
    '.txt': 'docs',
    '.docx': 'docs',
    '.pdf': 'docs',
    '.csv': 'sheets',
    '.tsv': 'sheets',
    '.xlsx': 'sheets',
    '.json': 'data',
    '.pptx': 'slides',
}


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {'code': code, 'message': message})


async def _read_json(request: Request, *, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > max_bytes:
            raise _err(413, 'artifacts_payload_too_large', '请求体积超出限制。')
        buf.extend(chunk)
    try:
        parsed = json.loads(buf)
    except (ValueError, UnicodeError) as exc:
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 无效。') from exc
    if not isinstance(parsed, dict):
        raise _err(400, 'artifacts_invalid_json', '请求 JSON 必须为对象。')
    return parsed


def _parse_json_mapping(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise _err(400, 'artifact_sources_invalid_query', '来源校验映射参数 JSON 无效。') from exc
    if not isinstance(parsed, dict):
        raise _err(400, 'artifact_sources_invalid_query', '来源校验映射参数必须为对象。')
    return parsed


def _build_verified_source_record(body: dict[str, Any]) -> dict[str, Any]:
    kind = str(body.get('kind') or 'reviewed_retrieval').strip()
    source_payload = body.get('source')
    if not isinstance(source_payload, dict):
        source_payload = body
    try:
        if kind == 'grid_authority':
            return build_verified_grid_source(source_payload)
        return build_verified_retrieval_source({**source_payload, 'kind': kind})
    except SourceValidationError as exc:
        raise _err(400, 'artifact_source_invalid', str(exc)) from exc


def _map_product_artifact_type(file_name: str | None, requested_type: str | None) -> str:
    if requested_type:
        if requested_type not in VALID_TYPES:
            raise ValueError(f'Unsupported artifact type: {requested_type}')
        return requested_type
    ext = Path(file_name or '').suffix.lower()
    return _EXTENSION_TYPE_MAP.get(ext, 'docs')


def register_artifacts_routes(
    app,
    *,
    artifact_store,
    bridge,
    workspace_store,
    authorize: Callable[[Request], Any],
    enabled_fn: Callable[[], bool],
    local_image_resolver: Callable[[str, str, str], tuple[bytes, str] | None] | None = None,
    product_resolver: Callable[[str, dict[str, Any]], bytes | None] | None = None,
) -> None:
    def _ensure_enabled() -> None:
        if not enabled_fn():
            raise _err(404, 'artifacts_disabled', '制品工坊功能尚未启用。')

    def _workspace_id(request: Request, explicit: str | None = None) -> str:
        return (
            explicit
            or getattr(request.state, 'workspace_name', None)
            or request.headers.get('capstone-workspace')
            or request.headers.get('x-capstone-workspace')
            or 'enterprise'
        ).strip()

    def _require_role(request: Request, workspace_id: str, allowed: set[str]) -> tuple[str, str]:
        principal = getattr(request.state, 'principal', None)
        if principal is None:
            return ('operator', 'owner')
        if workspace_store is None:
            return (principal.user_id, 'owner')
        role = workspace_store.resolve_user_role(
            workspace_id,
            principal.user_id,
            is_admin=getattr(principal, 'role', '') == 'admin',
        )
        if role is None:
            raise _err(403, 'workspace_forbidden', '您无权访问此工作空间制品。')
        if role not in allowed:
            raise _err(403, 'artifact_write_forbidden', '只读成员不可创建、修改或发布制品。')
        return (principal.user_id, role)

    def _build_export_payload(
        ws: str,
        found: dict[str, Any],
        export_format: str,
        raw_content: str | None = None,
    ) -> tuple[bytes, str, str, list[str], str]:
        blocked_refs: list[str] = []
        title = found['title']
        art_id = found['artifact_id']

        def _resolve_img(src: str) -> tuple[bytes, str] | None:
            if local_image_resolver is None:
                return None
            return local_image_resolver(ws, found['thread_id'], src)

        if export_format == 'md':
            md_text = raw_content if raw_content is not None else f"# {title}\n"
            inlined, blocked = inline_local_markdown_images(md_text, _resolve_img)
            blocked_refs.extend(blocked)
            data = inlined.encode('utf-8')
            return data, 'text/markdown; charset=utf-8', f'{art_id}.md', blocked_refs, hashlib.sha256(data).hexdigest()

        if export_format == 'html':
            html_text = raw_content if raw_content is not None else f'<!doctype html><html><head><meta charset="utf-8"><title>{title}</title></head><body><h1>{title}</h1></body></html>'
            cleaned, blocked = sanitize_html_external_refs(html_text)
            blocked_refs.extend(blocked)
            data = cleaned.encode('utf-8')
            return data, 'text/html; charset=utf-8', f'{art_id}.html', blocked_refs, hashlib.sha256(data).hexdigest()

        # Default: deterministic .oa.zip editable archive
        manifest = {
            'schema': 'capstone-oa-bundle/1',
            'artifact_id': art_id,
            'workspace_id': ws,
            'thread_id': found['thread_id'],
            'artifact_type': found['artifact_type'],
            'title': title,
            'working_revision': found['working_revision'],
            'source_refs': found.get('source_refs_json') or [],
        }
        files: dict[str, bytes] = {'manifest.json': json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8')}
        if raw_content is not None:
            if found['artifact_type'] == 'page' or (found.get('source_file_name') or '').endswith(('.html', '.htm')):
                cleaned, blocked = sanitize_html_external_refs(raw_content)
                blocked_refs.extend(blocked)
                files['index.html'] = cleaned.encode('utf-8')
            else:
                inlined, blocked = inline_local_markdown_images(raw_content, _resolve_img)
                blocked_refs.extend(blocked)
                files['content.md'] = inlined.encode('utf-8')
        zip_bytes, sha = pack_artifact_bundle(files)
        return zip_bytes, 'application/zip', f'{art_id}.oa.zip', blocked_refs, sha

    @app.get('/api/v1/threads/{thread_id}/artifacts')
    async def list_thread_artifacts(
        thread_id: str,
        request: Request,
        include_trashed: bool = False,
        artifact_type: str | None = None,
        origin_channel: str | None = None,
        lifecycle_state: str | None = None,
        query: str | None = None,
    ):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(
            artifact_store.list_artifacts,
            ws,
            thread_id=thread_id,
            include_trashed=include_trashed,
            artifact_type=artifact_type,
            origin_channel=origin_channel,
            lifecycle_state=lifecycle_state,
            query=query,
        )
        return {'schema': 'capstone-artifacts/1', 'workspace_id': ws, 'thread_id': thread_id, 'artifacts': items}

    @app.post('/api/v1/threads/{thread_id}/artifacts')
    async def create_thread_artifact(thread_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        try:
            created = await run_in_threadpool(
                artifact_store.create_or_revise_artifact,
                workspace_id=ws,
                thread_id=thread_id,
                artifact_type=str(body.get('artifact_type', 'docs')),
                title=body.get('title'),
                source_file_name=body.get('source_file_name'),
                origin_channel=str(body.get('origin_channel', 'human')),
                created_by=user_id,
                explicit_artifact_id=body.get('explicit_artifact_id'),
                content=body.get('content'),
                folder_id=body.get('folder_id'),
                origin_attempt_id=body.get('origin_attempt_id'),
                origin_copilot_thread_id=body.get('origin_copilot_thread_id'),
                source_refs=body.get('source_refs'),
            )
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '目标制品不存在。') from exc
        except (ValueError, ArtifactLifecycleError) as exc:
            raise _err(400, 'artifact_invalid', str(exc)) from exc
        raw_content = body.get('content')
        if isinstance(raw_content, str) and raw_content.strip():
            await run_in_threadpool(
                bridge.ensure_remote_artifact,
                artifact_id=created['artifact_id'],
                artifact_type=created['artifact_type'],
                title=created['title'],
                owner_user=user_id,
                content=raw_content,
            )
        status = 200 if created.get('revised') else 201
        return JSONResponse({'schema': 'capstone-artifact/1', 'artifact': created}, status_code=status)

    @app.patch('/api/v1/threads/{thread_id}/artifacts/{artifact_id}')
    async def update_thread_artifact(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            if body.get('restore') is True:
                updated = await run_in_threadpool(artifact_store.restore_trashed, ws, artifact_id)
            elif 'lifecycle_state' in body:
                updated = await run_in_threadpool(
                    artifact_store.transition_lifecycle, ws, artifact_id, str(body['lifecycle_state']), user_id
                )
            else:
                kwargs: dict[str, Any] = {}
                if 'title' in body:
                    kwargs['title'] = str(body['title'])
                if 'folder_id' in body:
                    kwargs['folder_id'] = body['folder_id']
                if 'pinned' in body:
                    kwargs['pinned'] = bool(body['pinned'])
                updated = await run_in_threadpool(artifact_store.update_metadata, ws, artifact_id, **kwargs)
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '制品不存在。') from exc
        except (ValueError, ArtifactLifecycleError) as exc:
            raise _err(400, 'artifact_update_invalid', str(exc)) from exc
        return {'schema': 'capstone-artifact/1', 'artifact': updated}

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/session-token')
    async def issue_artifact_session_token(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, role = _require_role(request, ws, {'owner', 'editor', 'viewer'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        token = bridge.mint_token(user_id=user_id, workspace_id=ws, thread_id=thread_id, artifact_id=artifact_id, role=role)
        return {
            'schema': 'capstone-artifact-session-token/1',
            'artifact_id': artifact_id,
            'role': role,
            'token': token,
            'embed_url': bridge.embed_url(
                artifact_id=artifact_id,
                token=token,
                artifact_type=found.get('artifact_type'),
                title=found.get('title'),
            ),
            'expires_in_seconds': 600,
        }

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/publish')
    async def publish_thread_artifact(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        export_format = str(body.get('export_format') or ('html' if found['artifact_type'] == 'page' else 'oa.zip'))
        if export_format not in ('oa.zip', 'html', 'md'):
            raise _err(400, 'artifact_invalid_export_format', '不支持的导出格式。')
        raw_content = body.get('content')
        bundle_bytes, _bmime, _bname, blocked_bundle, bundle_digest = _build_export_payload(ws, found, 'oa.zip', raw_content)
        export_bytes, _emime, _ename, blocked_export, export_digest = (
            (bundle_bytes, 'application/zip', f'{artifact_id}.oa.zip', blocked_bundle, bundle_digest)
            if export_format == 'oa.zip'
            else _build_export_payload(ws, found, export_format, raw_content)
        )
        next_rev = int(found['latest_published_rev']) + 1
        bundle_s3_key = f'artifacts-releases/{ws}/{artifact_id}/v{next_rev}/bundle.oa.zip'
        export_s3_key = f'artifacts-releases/{ws}/{artifact_id}/v{next_rev}/deliverable.{export_format}'
        product_ref = build_published_product_ref(
            workspace_id=ws,
            thread_id=thread_id,
            artifact=found,
            revision=next_rev,
            export_format=export_format,
            export_digest=export_digest,
            bundle_digest=bundle_digest,
        )
        try:
            rev = await run_in_threadpool(
                artifact_store.publish_revision,
                workspace_id=ws,
                artifact_id=artifact_id,
                note=str(body.get('note', '')),
                bundle_s3_key=bundle_s3_key,
                bundle_digest=bundle_digest,
                export_format=export_format,
                export_s3_key=export_s3_key,
                export_digest=export_digest,
                product_ref=product_ref,
                published_by=user_id,
            )
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '制品不存在。') from exc
        except ArtifactLifecycleError as exc:
            raise _err(400, 'artifact_publish_invalid', str(exc)) from exc
        return JSONResponse(
            {
                'schema': 'capstone-artifact-publish/1',
                'revision': rev,
                'product_ref': product_ref,
                'blocked_external_refs': blocked_export,
                'bundle_bytes_len': len(bundle_bytes),
                'export_bytes_len': len(export_bytes),
            },
            status_code=201,
        )

    @app.get('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/revisions')
    async def list_artifact_revisions(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        revisions = await run_in_threadpool(artifact_store.list_revisions, ws, artifact_id)
        return {'schema': 'capstone-artifact-revisions/1', 'artifact_id': artifact_id, 'revisions': revisions}

    @app.get('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/export')
    async def export_thread_artifact(thread_id: str, artifact_id: str, request: Request, format: str = 'oa.zip'):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        if format not in ('oa.zip', 'html', 'md'):
            raise _err(400, 'artifact_invalid_export_format', '不支持的导出格式。')
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        payload, mime, file_name, _blocked, digest = _build_export_payload(ws, found, format)
        return Response(
            content=payload,
            media_type=mime,
            headers={
                'Content-Disposition': f'attachment; filename="{file_name}"',
                'X-Content-Type-Options': 'nosniff',
                'X-Capstone-Digest': digest,
            },
        )

    @app.post('/api/v1/threads/{thread_id}/artifacts/from-product')
    async def create_artifact_from_product(thread_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        user_id, _role = _require_role(request, ws, {'owner', 'editor'})
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        file_name = body.get('source_file_name') or body.get('file_name')
        try:
            artifact_type = _map_product_artifact_type(file_name, body.get('artifact_type'))
        except ValueError as exc:
            raise _err(400, 'artifact_invalid', str(exc)) from exc

        product_ref = body.get('product_ref')
        raw_content = body.get('content')
        raw_bytes: bytes | None = None
        if isinstance(product_ref, dict) and product_resolver is not None:
            try:
                resolved = await run_in_threadpool(product_resolver, thread_id, product_ref)
                if isinstance(resolved, (bytes, bytearray)) and len(resolved) > 0:
                    raw_bytes = bytes(resolved)
            except (ValueError, KeyError):
                raw_bytes = None

        if raw_content is None and raw_bytes is not None and artifact_type == 'page':
            raw_content = raw_bytes.decode('utf-8', errors='replace')

        html_check = inspect_html_self_contained(raw_content) if raw_content and artifact_type == 'page' else None

        existing: dict[str, Any] | None = None
        if isinstance(product_ref, dict):
            pid = str(product_ref.get('product_id') or '').strip()
            pdigest = str(product_ref.get('digest') or '').strip() or None
            if pid:
                existing = await run_in_threadpool(
                    artifact_store.find_artifact_by_product_ref,
                    ws,
                    thread_id,
                    product_id=pid,
                    digest=pdigest,
                    artifact_type=artifact_type,
                )

        if existing is not None:
            target_artifact = existing
            reused = True
        else:
            source_refs = list(body.get('source_refs') or [])
            if product_ref is not None:
                source_refs.append({'kind': 'product_ref', 'trust': 'verified', 'ref': product_ref})
            target_artifact = await run_in_threadpool(
                artifact_store.create_or_revise_artifact,
                workspace_id=ws,
                thread_id=thread_id,
                artifact_type=artifact_type,
                title=body.get('title'),
                source_file_name=file_name,
                origin_channel='human',
                created_by=user_id,
                content=raw_content,
                source_refs=source_refs,
            )
            reused = False

        if (isinstance(raw_content, str) and raw_content.strip()) or (raw_bytes is not None and len(raw_bytes) > 0):
            await run_in_threadpool(
                bridge.ensure_remote_artifact,
                artifact_id=target_artifact['artifact_id'],
                artifact_type=target_artifact['artifact_type'],
                title=target_artifact['title'],
                owner_user=user_id,
                file_name=str(file_name) if file_name else None,
                content=raw_content if isinstance(raw_content, str) else None,
                content_bytes=raw_bytes,
                overwrite_if_empty=reused,
            )
        return JSONResponse(
            {
                'schema': 'capstone-artifact/1',
                'artifact': target_artifact,
                'reused': reused,
                'self_contained_check': html_check,
            },
            status_code=200 if reused else 201,
        )

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/dispatch-comments')
    async def dispatch_artifact_comments(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        body = await _read_json(request)
        target = str(body.get('target', 'copilot'))
        if target not in ('copilot', 'main_thread'):
            raise _err(400, 'artifact_dispatch_invalid_target', '批注回流目标必须为 copilot 或 main_thread。')
        anchors = [str(item) for item in (body.get('anchors') or [])[:20]]
        instruction = str(body.get('instruction', '')).strip()[:2000]
        updated = await run_in_threadpool(artifact_store.set_pending_comment_count, ws, artifact_id, len(anchors))
        anchor_text = f"（焦点：{', '.join(anchors)}）" if anchors else ''
        draft_prompt = f"基于制品《{found['title']}》[{found['artifact_type']} · art={artifact_id} · rev={updated['working_revision']}]{anchor_text}：{instruction}"
        return {
            'schema': 'capstone-artifact-comment-dispatch/1',
            'target': target,
            'artifact_id': artifact_id,
            'working_revision': updated['working_revision'],
            'anchors': anchors,
            'draft_prompt': draft_prompt,
        }

    @app.get('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/sources')
    async def get_artifact_sources(
        thread_id: str,
        artifact_id: str,
        request: Request,
        model_revisions: str | None = None,
        resource_versions: str | None = None,
        product_digests: str | None = None,
    ):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor', 'viewer'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        model_map = _parse_json_mapping(model_revisions or request.headers.get('x-capstone-model-revisions'))
        resource_map = _parse_json_mapping(resource_versions or request.headers.get('x-capstone-resource-versions'))
        digest_map = _parse_json_mapping(product_digests or request.headers.get('x-capstone-product-digests'))
        report = evaluate_sources_freshness(
            found.get('source_refs_json') or [],
            current_model_revisions={str(k): str(v) for k, v in model_map.items()},
            current_resource_versions=resource_map,
            current_product_digests={str(k): str(v) for k, v in digest_map.items()},
        )
        return {
            'schema': 'capstone-artifact-sources/1',
            'artifact_id': artifact_id,
            'edit_layer_trust': 'human_or_copilot_edited',
            **report,
        }

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/sources/inject')
    async def inject_artifact_source(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        source_record = _build_verified_source_record(body)
        try:
            updated = await run_in_threadpool(artifact_store.bind_verified_source, ws, artifact_id, source_record)
        except KeyError as exc:
            raise _err(404, 'artifact_not_found', '制品不存在。') from exc
        except ArtifactLifecycleError as exc:
            raise _err(400, 'artifact_source_bind_invalid', str(exc)) from exc
        return JSONResponse(
            {'schema': 'capstone-artifact-source-injected/1', 'artifact': updated, 'source': source_record},
            status_code=201,
        )

    @app.post('/api/v1/threads/{thread_id}/artifacts/{artifact_id}/sources/rebind')
    async def rebind_artifact_source(thread_id: str, artifact_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        ws = _workspace_id(request)
        _require_role(request, ws, {'owner', 'editor'})
        found = await run_in_threadpool(artifact_store.get_artifact, ws, artifact_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        prev_id = str(body.get('previous_source_id') or '').strip()
        if not prev_id:
            raise _err(400, 'artifact_source_missing_previous', '重绑必须指定 previous_source_id。')
        source_record = _build_verified_source_record(body)
        try:
            updated = await run_in_threadpool(
                artifact_store.rebind_verified_source,
                ws,
                artifact_id,
                previous_source_id=prev_id,
                new_source_record=source_record,
            )
        except KeyError as exc:
            raise _err(404, 'artifact_source_not_found', '待重绑来源不存在。') from exc
        except ArtifactLifecycleError as exc:
            raise _err(400, 'artifact_source_rebind_invalid', str(exc)) from exc
        rebound_src = next(
            (s for s in (updated.get('source_refs_json') or []) if isinstance(s, dict) and s.get('source_id') == source_record['source_id']),
            source_record,
        )
        return {'schema': 'capstone-artifact-source-rebound/1', 'artifact': updated, 'source': rebound_src}

    @app.get('/api/v1/workspaces/{workspace_id}/artifacts')
    async def list_workspace_artifacts(
        workspace_id: str,
        request: Request,
        artifact_type: str | None = None,
        origin_channel: str | None = None,
        lifecycle_state: str | None = None,
        folder_id: str | None = None,
        query: str | None = None,
    ):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        items = await run_in_threadpool(
            artifact_store.list_artifacts,
            workspace_id,
            artifact_type=artifact_type,
            origin_channel=origin_channel,
            lifecycle_state=lifecycle_state,
            folder_id=folder_id,
            query=query,
        )
        return {'schema': 'capstone-artifacts/1', 'workspace_id': workspace_id, 'artifacts': items}

    @app.get('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def list_workspace_folders(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor', 'viewer'})
        folders = await run_in_threadpool(artifact_store.list_folders, workspace_id)
        return {'schema': 'capstone-artifact-folders/1', 'workspace_id': workspace_id, 'folders': folders}

    @app.post('/api/v1/workspaces/{workspace_id}/artifact-folders')
    async def create_workspace_folder(workspace_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        user_id, _role = _require_role(request, workspace_id, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            folder = await run_in_threadpool(
                artifact_store.create_folder,
                workspace_id,
                str(body.get('name', '')),
                user_id,
                parent_folder_id=body.get('parent_folder_id'),
                pinned=bool(body.get('pinned', False)),
            )
        except (ValueError, FolderDepthExceeded) as exc:
            raise _err(400, 'artifact_folder_invalid', str(exc)) from exc
        return JSONResponse({'schema': 'capstone-artifact-folder/1', 'folder': folder}, status_code=201)

    @app.patch('/api/v1/workspaces/{workspace_id}/artifact-folders/{folder_id}')
    async def update_workspace_folder(workspace_id: str, folder_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor'})
        body = await _read_json(request)
        try:
            kwargs: dict[str, Any] = {}
            if 'name' in body:
                kwargs['name'] = str(body['name'])
            if 'parent_folder_id' in body:
                kwargs['parent_folder_id'] = body['parent_folder_id']
            if 'pinned' in body:
                kwargs['pinned'] = bool(body['pinned'])
            folder = await run_in_threadpool(artifact_store.update_folder, workspace_id, folder_id, **kwargs)
        except KeyError as exc:
            raise _err(404, 'artifact_folder_not_found', '文件夹不存在。') from exc
        except (ValueError, FolderDepthExceeded) as exc:
            raise _err(400, 'artifact_folder_invalid', str(exc)) from exc
        return {'schema': 'capstone-artifact-folder/1', 'folder': folder}

    @app.delete('/api/v1/workspaces/{workspace_id}/artifact-folders/{folder_id}')
    async def delete_workspace_folder(workspace_id: str, folder_id: str, request: Request):
        _ensure_enabled()
        authorize(request)
        _require_role(request, workspace_id, {'owner', 'editor'})
        await run_in_threadpool(artifact_store.delete_folder, workspace_id, folder_id)
        return {'schema': 'capstone-artifact-folder-deleted/1', 'folder_id': folder_id}

    @app.post('/api/internal/artifacts/tool')
    async def internal_artifacts_tool(request: Request):
        _ensure_enabled()
        if not bridge.verify_control_token(request.headers.get('x-capstone-artifacts-control-token')):
            raise _err(401, 'artifacts_control_auth_required', '控制面凭据无效。')
        body = await _read_json(request, max_bytes=MAX_CONTENT_BODY_BYTES)
        action = str(body.get('action', '')).strip()
        ws = str(body.get('workspace_id', '')).strip()
        thread_id = str(body.get('thread_id', '')).strip()
        attempt_id = str(body.get('attempt_id', '')).strip()
        if not ws or not thread_id or not attempt_id:
            raise _err(400, 'artifacts_tool_missing_context', '必须携带 workspace_id、thread_id 与 attempt_id。')
        if action == 'list':
            items = await run_in_threadpool(artifact_store.list_artifacts, ws, thread_id=thread_id)
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifacts': items}
        if action == 'create':
            try:
                created = await run_in_threadpool(
                    artifact_store.create_or_revise_artifact,
                    workspace_id=ws,
                    thread_id=thread_id,
                    artifact_type=str(body.get('artifact_type', 'docs')),
                    title=body.get('title'),
                    source_file_name=body.get('source_file_name'),
                    origin_channel=str(body.get('origin_channel', 'main_thread')),
                    created_by=str(body.get('actor_id', 'general-pi')),
                    explicit_artifact_id=body.get('artifact_id'),
                    content=body.get('content'),
                    origin_attempt_id=attempt_id,
                    origin_copilot_thread_id=body.get('origin_copilot_thread_id'),
                    source_refs=body.get('source_refs'),
                )
            except KeyError as exc:
                raise _err(404, 'artifact_not_found', '目标制品不存在。') from exc
            except (ValueError, ArtifactLifecycleError, SourceImmutabilityError) as exc:
                raise _err(400, 'artifact_invalid', str(exc)) from exc
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact': created}

        target_id = str(body.get('artifact_id', '')).strip()
        if not target_id:
            raise _err(400, 'artifact_id_required', '变更/读取/发布操作必须显式指定 artifact_id，禁止按文件名隐式覆盖。')
        found = await run_in_threadpool(artifact_store.get_artifact, ws, target_id)
        if found is None or found['thread_id'] != thread_id:
            raise _err(404, 'artifact_not_found', '制品不存在。')
        if action == 'read':
            revisions = await run_in_threadpool(artifact_store.list_revisions, ws, target_id)
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact': found, 'revisions': revisions}
        if action == 'data_op':
            try:
                updated = await run_in_threadpool(artifact_store.bump_working_revision, ws, target_id)
            except ArtifactLifecycleError as exc:
                raise _err(400, 'artifact_update_invalid', str(exc)) from exc
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact': updated}
        if action == 'comments':
            anchors = [str(item) for item in (body.get('anchors') or [])[:20]]
            updated = await run_in_threadpool(artifact_store.set_pending_comment_count, ws, target_id, len(anchors))
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact': updated, 'anchors': anchors}
        if action == 'export':
            fmt = str(body.get('format', 'oa.zip'))
            if fmt not in ('oa.zip', 'html', 'md'):
                raise _err(400, 'artifact_invalid_export_format', '不支持的导出格式。')
            payload, mime, fname, blocked, digest = _build_export_payload(ws, found, fmt, body.get('content'))
            return {
                'schema': 'capstone-artifact-tool-result/1',
                'action': action,
                'artifact_id': target_id,
                'format': fmt,
                'file_name': fname,
                'media_type': mime,
                'digest': digest,
                'byte_size': len(payload),
                'blocked_external_refs': blocked,
            }
        if action == 'publish':
            fmt = str(body.get('format') or ('html' if found['artifact_type'] == 'page' else 'oa.zip'))
            _, _, _, _, bundle_digest = _build_export_payload(ws, found, 'oa.zip', body.get('content'))
            _, _, _, blocked, export_digest = _build_export_payload(ws, found, fmt, body.get('content'))
            next_rev = int(found['latest_published_rev']) + 1
            product_ref = build_published_product_ref(
                workspace_id=ws,
                thread_id=thread_id,
                artifact=found,
                revision=next_rev,
                export_format=fmt,
                export_digest=export_digest,
                bundle_digest=bundle_digest,
            )
            try:
                rev = await run_in_threadpool(
                    artifact_store.publish_revision,
                    workspace_id=ws,
                    artifact_id=target_id,
                    note=str(body.get('note', '')),
                    bundle_s3_key=f'artifacts-releases/{ws}/{target_id}/v{next_rev}/bundle.oa.zip',
                    bundle_digest=bundle_digest,
                    export_format=fmt,
                    export_s3_key=f'artifacts-releases/{ws}/{target_id}/v{next_rev}/deliverable.{fmt}',
                    export_digest=export_digest,
                    product_ref=product_ref,
                    published_by=str(body.get('actor_id', 'general-pi')),
                )
            except ArtifactLifecycleError as exc:
                raise _err(400, 'artifact_publish_invalid', str(exc)) from exc
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'revision': rev, 'product_ref': product_ref, 'blocked_external_refs': blocked}
        if action == 'sources':
            report = evaluate_sources_freshness(
                found.get('source_refs_json') or [],
                current_model_revisions={str(k): str(v) for k, v in (body.get('model_revisions') or {}).items()},
                current_resource_versions=body.get('resource_versions') or {},
                current_product_digests={str(k): str(v) for k, v in (body.get('product_digests') or {}).items()},
            )
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact_id': target_id, **report}
        if action == 'inject_source':
            source_record = _build_verified_source_record(body)
            try:
                updated = await run_in_threadpool(artifact_store.bind_verified_source, ws, target_id, source_record)
            except ArtifactLifecycleError as exc:
                raise _err(400, 'artifact_source_bind_invalid', str(exc)) from exc
            return {'schema': 'capstone-artifact-tool-result/1', 'action': action, 'artifact': updated, 'source': source_record}
        raise _err(400, 'artifacts_tool_unknown_action', f'不支持的制品工具操作: {action}')
