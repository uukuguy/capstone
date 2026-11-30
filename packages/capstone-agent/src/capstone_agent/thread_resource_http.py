"""Authenticated bounded-chunk transport for enterprise resources."""
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .thread_resources import ResourceUploads
from .thread_service import PostgresThreadService, ThreadNotFound
from .application_capacity import CapacityExceeded, current_capacity, require_capacity, limits as capacity_limits


def register_resource_routes(app, *, service, objects, authorize, uploads=None):
    import os
    uploads = uploads or ResourceUploads(service, objects,
        max_file_bytes=int(os.getenv('CAPSTONE_RESOURCE_MAX_FILE_BYTES', str(capacity_limits.upload_file_bytes))),
        max_session_bytes=int(os.getenv('CAPSTONE_RESOURCE_MAX_SESSION_BYTES', str(capacity_limits.upload_session_bytes))),
        ttl_seconds=int(os.getenv('CAPSTONE_RESOURCE_UPLOAD_TTL_SECONDS', str(capacity_limits.retention_seconds))))

    def check(request):
        authorize(request)
        if objects is None:
            raise HTTPException(503, 'resource storage is unavailable')

    from .resource_range_reads import ResourceRangeReads
    reads = ResourceRangeReads(service, objects)

    @app.get('/api/v1/threads/{thread_id}/resource-reads')
    async def resource_reads(thread_id: str, request: Request, attempt_id: str, limit: int = 100, cursor: str | None = None):
        check(request)
        return await invoke(reads.page, thread_id, attempt_id, limit, cursor)

    @app.get('/api/v1/threads/{thread_id}/resource-reads/{read_id}')
    async def resource_read(thread_id: str, read_id: str, request: Request):
        check(request)
        return await invoke(reads.detail, thread_id, read_id)

    async def invoke(fn, *args, **kwargs):
        try:
            return await run_in_threadpool(fn, *args, **kwargs)
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except CapacityExceeded:
            raise
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.get('/api/v1/threads/{thread_id}/resource-uploads')
    async def limits(thread_id: str, request: Request):
        check(request)
        await invoke(service.snapshot, thread_id)
        return {'schema': 'capstone-resource-upload-limits/1', 'chunk_bytes': uploads.chunk_bytes,
            'max_file_bytes': uploads.max_file_bytes, 'max_session_bytes': uploads.max_session_bytes,
            'ttl_seconds': uploads.ttl_seconds}

    @app.get('/api/v1/threads/{thread_id}/resources')
    async def resources(thread_id: str, request: Request, draft: bool = False, limit: int | None = None, cursor: str | None = None):
        check(request)
        if limit is not None or cursor is not None:
            return await invoke(uploads.resource_page, thread_id, draft, 100 if limit is None else limit, cursor)
        return {'schema': 'capstone-resources/1', 'resources': await invoke(uploads.resources, thread_id, draft)}

    @app.get('/api/v1/threads/{thread_id}/resources/{resource_id}/content')
    async def content(thread_id: str, resource_id: str, request: Request, version: int = 1):
        check(request)
        resource = await invoke(uploads.published, thread_id, resource_id, version=version)
        iterator = iter(uploads.read(thread_id, resource_id, version=version))

        def take():
            try:
                return next(iterator)
            except StopIteration:
                return None

        async def body():
            while True:
                chunk = await run_in_threadpool(take)
                if chunk is None:
                    return
                yield chunk

        return StreamingResponse(body(), media_type=resource.get('media_type') or 'application/octet-stream', headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(resource['file_name'], safe=''),
            'Content-Length': str(resource['size_bytes']),
            'X-Content-Type-Options': 'nosniff',
            'Cache-Control': 'private, no-store',
            'Content-Security-Policy': "default-src 'none'; sandbox",
        })

    @app.post('/api/v1/threads/{thread_id}/resource-uploads', status_code=201)
    async def begin(thread_id: str, request: Request):
        check(request)
        data = bytearray()
        async for chunk in request.stream():
            require_capacity('control_document_bytes', len(data)+len(chunk), phase='resource.upload.metadata')
            data.extend(chunk)
        import json
        try:
            body = json.loads(data)
            required = {'file_name', 'size_bytes', 'request_id'}
            optional = {'draft', 'resource_id', 'expected_version'}
            if not isinstance(body, dict) or not required <= set(body) or set(body) - required - optional:
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(422, 'invalid upload metadata') from None
        return await invoke(uploads.begin, thread_id, body['file_name'], body['size_bytes'],
                            body['request_id'], body.get('draft', False),
                            resource_id=body.get('resource_id'), expected_version=body.get('expected_version'))

    @app.get('/api/v1/threads/{thread_id}/resource-uploads/{upload_id}')
    async def status(thread_id: str, upload_id: str, request: Request):
        check(request)
        return await invoke(uploads.status, thread_id, upload_id)

    @app.put('/api/v1/threads/{thread_id}/resource-uploads/{upload_id}/parts/{index}')
    async def part(thread_id: str, upload_id: str, index: int, request: Request):
        check(request)
        state = await invoke(uploads.part_limits, thread_id, upload_id)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > state['chunk_bytes']:
                error = CapacityExceeded('upload_chunk_bytes', len(data)+len(chunk), state['chunk_bytes'], 'resource.upload.part', mode=current_capacity().mode)
                if error.mode == 'debug':
                    raise error
                raise HTTPException(413, error.to_document())
            data.extend(chunk)
        return await invoke(uploads.part, thread_id, upload_id, index, bytes(data))

    @app.post('/api/v1/threads/{thread_id}/resource-uploads/{upload_id}/complete')
    async def complete(thread_id: str, upload_id: str, request: Request, deferred: bool = False):
        check(request)
        if deferred and isinstance(service, PostgresThreadService):
            result = await invoke(uploads.request_completion, thread_id, upload_id)
            if result['schema'] == 'capstone-resource-verification/1':
                return JSONResponse(result, status_code=202)
            return result
        return await invoke(uploads.complete, thread_id, upload_id)

    @app.get('/api/v1/threads/{thread_id}/resource-uploads/{upload_id}/verification')
    async def verification(thread_id: str, upload_id: str, request: Request):
        check(request)
        if not isinstance(service, PostgresThreadService):
            raise HTTPException(404, 'resource verification is unavailable')
        return await invoke(uploads.completion_status, thread_id, upload_id)

    @app.delete('/api/v1/threads/{thread_id}/resource-uploads/{upload_id}')
    async def cancel(thread_id: str, upload_id: str, request: Request):
        check(request)
        await invoke(uploads.cancel, thread_id, upload_id)
        return await invoke(uploads.status, thread_id, upload_id)
