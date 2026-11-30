"""Admitted materials and same-Work files reuse the read-only resource transport."""
from contextlib import closing
from hashlib import sha256
import json
import re

from .resource_manifest import checked_resource


class ContinuationResourceUnavailable(ValueError):
    """A frozen historical file cannot be resolved; the task may continue."""


def resource_id(thread_id, attempt_id, artifact_id):
    identity = json.dumps([thread_id, attempt_id, artifact_id], separators=(',', ':'))
    return 'resource_' + sha256(identity.encode()).hexdigest()[:32]


def artifact_resource(source):
    return checked_resource({'schema': 'capstone-resource/1', 'version': 1,
        'resource_id': resource_id(source['thread_id'], source['attempt_id'], source['artifact_id']),
        **{key: source[key] for key in ('thread_id', 'file_name', 'size_bytes', 'sha256')}})


def material_resource(source):
    return checked_resource({'schema': 'capstone-resource/1', 'version': 1,
        'resource_id': resource_id(source['thread_id'], 'material', source['material_id']),
        **{key: source[key] for key in ('thread_id', 'file_name', 'size_bytes', 'sha256')}})


def artifact_origin(source):
    return {'resource_id': artifact_resource(source)['resource_id'],
        **{key: source[key] for key in ('attempt_id', 'artifact_id', 'work_id', 'source_status')}}


# A finished instruction may hand off only these file statuses. `incomplete`
# is the host close of a capture that was still running when the instruction ended.
TERMINAL_ARTIFACT_STATUSES = frozenset({
    'completed', 'failed', 'cancelled', 'needs_clarification', 'capability_unavailable', 'incomplete',
})


def checked_origin(value, thread_id):
    fields = {'resource_id', 'attempt_id', 'artifact_id', 'work_id', 'source_status'}
    if (not isinstance(value, dict) or set(value) != fields
            or not isinstance(value['source_status'], str)
            or value['source_status'] not in TERMINAL_ARTIFACT_STATUSES
            or any(not isinstance(value[key], str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value[key])
                   for key in fields - {'source_status'})
            or value['resource_id'] != resource_id(thread_id, value['attempt_id'], value['artifact_id'])):
        raise ValueError('invalid continuation resource origin')
    return dict(value)


def resource_reader_for(service, claim):
    """Read only frozen uploads or exact same-Work artifact versions."""
    submission = claim.submission or {}
    allowed = {item['resource_id']: checked_resource(dict(item))
               for item in submission.get('_resource_manifests', ())}
    historical = {artifact_resource(source)['resource_id']: source
                  for source in submission.get('_continuation_artifacts', ())}
    materials = {material_resource(source)['resource_id']: source
                 for source in submission.get('_material_sources', ())}

    def upload_source(canonical):
        grants = [grant for grant in submission.get('_mission_upload_grants', ())
                  if grant['resource'] == canonical]
        if not grants:
            return canonical
        if (len(grants) != 1 or claim.task_context is None
                or grants[0]['work_id'] != claim.task_context.binding.work_id
                or grants[0]['workspace'] != claim.workspace_name):
            raise ValueError('Mission upload grant ownership mismatch')
        source = grants[0]['source']
        from .mission_equipment import resolve_resource
        published = resolve_resource(service, claim.workspace_name, {'thread_id': source['thread_id']},
                                     {'id': source['resource_id'], 'revision': str(source['version'])})
        if published != source or {**source, 'thread_id': claim.thread_id} != canonical:
            raise ValueError('Mission upload source version changed')
        return source

    def read_resource(manifest):
        canonical = checked_resource(dict(manifest))
        if canonical != allowed.get(canonical['resource_id']) or canonical['thread_id'] != claim.thread_id:
            raise ValueError('resource not admitted for this attempt')
        material = materials.get(canonical['resource_id'])
        if material is not None:
            from .thread_materials import _key
            if material_resource(material) != canonical or service._material_objects is None:
                raise ContinuationResourceUnavailable('material reference is unavailable')
            count, digest = 0, sha256()
            try:
                with closing(service._material_objects.iter_bytes(
                    _key(claim.thread_id, material), chunk_size=64 * 1024,
                )) as chunks:
                    for chunk in chunks:
                        count += len(chunk)
                        if count > canonical['size_bytes']:
                            raise ValueError('material content identity changed')
                        digest.update(chunk)
                        yield chunk
            except (KeyError, OSError) as error:
                raise ContinuationResourceUnavailable('material reference is unavailable') from error
            if count != canonical['size_bytes'] or digest.hexdigest() != canonical['sha256']:
                raise ValueError('material content identity changed')
            return
        if any(g['resource'] == canonical for g in submission.get('_delegation_resources', ())):
            from .delegation_resources import read_granted_resource
            yield from read_granted_resource(service, claim, canonical)
            return
        source = historical.get(canonical['resource_id'])
        if source is None:
            from .thread_resources import ResourceUploads
            origin = upload_source(canonical)
            yield from ResourceUploads(service, service._material_objects).read(
                origin['thread_id'], origin['resource_id'], version=origin['version'])
            return
        if (claim.task_context is None or source['thread_id'] != claim.thread_id
                or source['work_id'] != claim.task_context.binding.work_id):
            raise ValueError('continuation artifact is outside this Work')
        from .native_artifact_projection import read_native_artifact, _matches_frozen_descriptor, NativeArtifactNotFound
        try:
            descriptor, data = read_native_artifact(service, getattr(service, '_native_executor', None),
                claim.thread_id, source['attempt_id'], source['artifact_id'], expected_descriptor=source)
        except NativeArtifactNotFound as error:
            raise ContinuationResourceUnavailable('historical resource reference is unavailable') from error
        except OSError:
            from .thread_materials import _adopted_file_bytes
            data = _adopted_file_bytes(service, service.snapshot(claim.thread_id), source, None)
            descriptor = source
        if (not _matches_frozen_descriptor(descriptor, source) or artifact_resource(descriptor) != canonical or len(data) != canonical['size_bytes']
                or sha256(data).hexdigest() != canonical['sha256']):
            raise ValueError('continuation artifact content identity changed')
        from .native_resource_staging import CHUNK_BYTES
        for start in range(0, len(data), CHUNK_BYTES):
            yield data[start:start + CHUNK_BYTES]

    def read_range(manifest, request, control):
        canonical = checked_resource(dict(manifest))
        if (canonical != allowed.get(canonical['resource_id']) or canonical['resource_id'] in historical
                or canonical['resource_id'] in materials
                or any(g['resource'] == canonical for g in submission.get('_delegation_resources', ()))):
            raise ValueError('resource range source is not an admitted upload')
        from .resource_range_reads import ResourceRangeReads
        return ResourceRangeReads(service, service._material_objects).read(
            claim.thread_id, claim.attempt.attempt_id, control.task_id, canonical, request,
            checkpoint=control.checkpoint, source=upload_source(canonical))

    def record_delivery(task_id, manifest):
        from .delegation_resources import delivery_receipt as delegated_receipt, DELIVERY_EVENT
        delegated = delegated_receipt(claim, task_id, manifest)
        if delegated is not None:
            service.append_runtime_event(claim, event_type=DELIVERY_EVENT, payload=delegated, visibility='public')
            return
        from .historical_input_receipts import delivery_receipt, EVENT
        receipt = delivery_receipt(claim, task_id, manifest)
        if receipt is not None:
            service.append_runtime_event(claim, event_type=EVENT, payload=receipt, visibility='public')
    setattr(read_resource, 'read_range', read_range)
    setattr(read_resource, 'record_delivery', record_delivery)
    return read_resource
