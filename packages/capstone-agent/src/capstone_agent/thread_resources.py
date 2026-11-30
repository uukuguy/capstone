"""Resumable private resources; file size is independent of model context size."""
from hashlib import sha256
from pathlib import PurePosixPath
import re
import secrets
import time
import base64
import json

from .thread_materials import _mutate, _write_event
from .application_capacity import CapacityExceeded, current_capacity, limits

EVENTS = ['resource_upload_started', 'resource_part_reserved', 'resource_part_stored', 'resource_upload_cancelled', 'resource_published', 'command_accepted']
MEMORY_EVENTS = {*EVENTS, 'resource_verification_requested'}


class ResourceUploads:
    def __init__(self, service, objects, *, chunk_bytes=None,
                 max_file_bytes=None, ttl_seconds=None, max_session_bytes=None):
        chunk_bytes = limits.upload_chunk_bytes if chunk_bytes is None else chunk_bytes
        max_file_bytes = limits.upload_file_bytes if max_file_bytes is None else max_file_bytes
        ttl_seconds = limits.retention_seconds if ttl_seconds is None else ttl_seconds
        max_session_bytes = limits.upload_session_bytes if max_session_bytes is None else max_session_bytes
        if not 1 <= chunk_bytes <= limits.upload_chunk_max_bytes or min(max_file_bytes, ttl_seconds, max_session_bytes) < 1:
            raise ValueError('invalid resource limits')
        self.service, self.objects = service, objects
        self.chunk_bytes, self.max_file_bytes, self.ttl_seconds = chunk_bytes, max_file_bytes, ttl_seconds
        self.max_session_bytes = max_session_bytes

    def _events(self, thread, connection=None):
        if connection is not None:
            rows = connection.execute('SELECT * FROM capstone_thread_events WHERE thread_id=%s AND event_type=ANY(%s) ORDER BY event_seq', (thread, EVENTS)).fetchall()
            return [self.service._event_from_row(row) for row in rows]
        if hasattr(self.service, '_lock'):
            self.service._check_thread(thread)
            return [e for e in self.service._events if e.thread_id == thread and e.event_type in MEMORY_EVENTS]
        with self.service._connect() as opened:
            return self._events(thread, opened)

    def _state(self, thread, uid, connection=None, *, events=None, part_index=None, include_parts=True):
        if not hasattr(self.service, '_lock') and events is None:
            from .resource_projection import state
            if connection is not None:
                return state(connection, thread, uid, part_index=part_index, include_parts=include_parts)
            with self.service._connect() as opened:
                return state(opened, thread, uid, part_index=part_index, include_parts=include_parts)
        state = None
        for event in self._events(thread, connection) if events is None else events:
            p = event.payload
            if state is not None and event.event_type == 'command_accepted':
                resource = state.get('resource', {})
                ref = resource.get('resource_id')
                if ref in p.get('attachment_refs', []) and resource['version'] == p.get('attachment_versions', {}).get(ref, 1):
                    state['draft'] = False
            if p.get('upload_id') != uid:
                continue
            if event.event_type == 'resource_upload_started':
                state = {**p, 'state': 'uploading', 'parts': {}, 'reserved': {}}
            elif state is not None and event.event_type == 'resource_part_reserved':
                state['reserved'][p['index']] = p
            elif state is not None and event.event_type == 'resource_part_stored':
                state['parts'][p['index']] = p
            elif state is not None and event.event_type == 'resource_verification_requested':
                state['verification'] = p['operation']
            elif state is not None and event.event_type == 'resource_upload_cancelled':
                state['state'] = p['state']
            elif state is not None and event.event_type == 'resource_published':
                state.update(state='complete', resource=p['resource'])
        if state is None:
            raise ValueError('upload not found in this session')
        return state

    @staticmethod
    def _public(state):
        return {k: state[k] for k in ('upload_id', 'file_name', 'size_bytes', 'chunk_bytes', 'expires_at', 'state')} | {
            'schema': 'capstone-resource-upload/1', 'received_parts': sorted(state['parts']),
            'part_sha256': {str(i): p['sha256'] for i, p in state['parts'].items()},
            'received_bytes': sum(p['size_bytes'] for p in state['parts'].values()),
            'resource': state.get('resource')}

    @staticmethod
    def _key(thread, uid, part):
        return f"thread-resources/{sha256(thread.encode()).hexdigest()}/{uid}/{part['index']}/{part['sha256']}"

    @staticmethod
    def _editable(state):
        if state['state'] != 'uploading' or state['expires_at'] <= time.time():
            raise ValueError('upload is closed or expired')

    def begin(self, thread, name, size, request_id, draft=False, resource_id=None, expected_version=None):
        if type(size) is int and size > self.max_file_bytes:
            raise CapacityExceeded('upload_file_bytes', size, self.max_file_bytes, 'resource.upload.begin', mode=current_capacity().mode)
        if (not isinstance(name, str) or not name or len(name.encode()) > 255
                or name in {'.', '..'} or PurePosixPath(name).name != name or '\\' in name
                or any(ord(c) < 32 or ord(c) == 127 for c in name)
                or type(draft) is not bool or type(size) is not int or not 0 < size <= self.max_file_bytes
                or not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', request_id)):
            raise ValueError('invalid upload metadata or configured capacity exceeded')
        if resource_id is not None or expected_version is not None:
            if (draft or not isinstance(resource_id, str) or not re.fullmatch(r'resource_[a-f0-9]{32}', resource_id)
                    or type(expected_version) is not int or expected_version < 1):
                raise ValueError('invalid replacement resource version')
        replacement = {} if resource_id is None else {'replacement_id': resource_id, 'expected_version': expected_version}

        def check_retry(item, initial_draft):
            if (item['file_name'] != name or item['size_bytes'] != size or initial_draft != draft
                    or item.get('replacement_id') != resource_id or item.get('expected_version') != expected_version):
                raise ValueError('upload request conflict')

        def apply(snapshot, connection):
            reservations = {}
            if connection is not None:
                from .resource_projection import states
                for item in states(connection, thread, published_only=False):
                    if item['request_id'] == request_id:
                        check_retry(item, item.get('initial_draft', False))
                        return self._public(self._state(thread, item['upload_id'], connection))
                    if item['state'] not in ('cancelled', 'expired'):
                        reservations[item['upload_id']] = item['size_bytes']
            for event in self._events(thread, connection) if connection is None else ():
                p = event.payload
                if event.event_type == 'resource_upload_started':
                    reservations[p['upload_id']] = p['size_bytes']
                elif event.event_type == 'resource_upload_cancelled':
                    reservations.pop(p['upload_id'], None)
                if event.event_type == 'resource_upload_started' and p['request_id'] == request_id:
                    check_retry(p, p.get('draft', False))
                    return self._public(self._state(thread, p['upload_id'], connection))
            if sum(reservations.values()) + size > self.max_session_bytes:
                if current_capacity().mode != 'debug':
                    raise ValueError('session storage quota exceeded; cancel unused uploads')
                raise CapacityExceeded('upload_session_bytes', sum(reservations.values())+size, self.max_session_bytes, 'resource.upload.begin', mode=current_capacity().mode)
            if replacement:
                self._check_replacement(thread, resource_id, expected_version, connection)
            payload = {**replacement, 'upload_id': 'upload_' + secrets.token_hex(16), 'request_id': request_id,
                'file_name': name, 'size_bytes': size, 'chunk_bytes': self.chunk_bytes,
                'expires_at': time.time() + self.ttl_seconds, 'draft': draft}
            _write_event(self.service, snapshot, 'resource_upload_started', payload, connection)
            return self._public({**payload, 'state': 'uploading', 'parts': {}})
        return _mutate(self.service, thread, apply)

    def status(self, thread, uid):
        self.service.snapshot(thread)
        state = self._state(thread, uid)
        if state['state'] in ('cancelled', 'expired') or (state['state'] == 'uploading' and state['expires_at'] <= time.time()):
            self.cancel(thread, uid, expired=True)
            state = self._state(thread, uid)
        return self._public(state)

    def resources(self, thread, draft=False, connection=None):
        self.service.snapshot(thread)
        latest = {state['resource']['resource_id']: state['resource']
                  for state in self.resource_states(thread, connection)
                  if state['state'] == 'complete' and state.get('draft', False) == draft}
        return list(latest.values())

    def resource_page(self, thread, draft=False, limit=100, cursor=None):
        if type(limit) is not int or not 1 <= limit <= 100 or type(draft) is not bool:
            raise ValueError('invalid resource page limit')
        after, expected = 0, None
        if cursor is not None:
            try:
                if not isinstance(cursor, str) or len(cursor) > 1024:
                    raise ValueError()
                value = json.loads(base64.b64decode(cursor, altchars=b'-_', validate=True))
                if (set(value) != {'thread', 'draft', 'after', 'revision'} or value['thread'] != thread
                        or type(value['draft']) is not bool or value['draft'] != draft
                        or type(value['after']) is not int or type(value['revision']) is not int
                        or not 0 < value['after'] <= value['revision']):
                    raise ValueError()
                after, expected = value['after'], value['revision']
            except (ValueError, TypeError, KeyError, UnicodeError):
                raise ValueError('invalid resource page cursor') from None
        self.service.snapshot(thread)
        if hasattr(self.service, '_lock'):
            with self.service._lock:
                events = self._events(thread)
                revision = max((e.event_seq for e in events), default=0)
                rows = []
                latest = {event.payload['resource']['resource_id']: event.event_seq
                          for event in events if event.event_type == 'resource_published'}
                for event in events:
                    if (event.event_type == 'resource_published' and event.event_seq > after
                            and latest[event.payload['resource']['resource_id']] == event.event_seq):
                        state = self._state(thread, event.payload['upload_id'], events=events)
                        if state['state'] == 'complete' and state.get('draft', False) == draft:
                            rows.append((event.event_seq, state['resource']))
                            if len(rows) > limit:
                                break
        else:
            from .resource_projection import page
            with self.service._connect() as connection:
                revision, rows = page(connection, thread, draft, after, limit)
        if expected is not None and expected != revision:
            raise ValueError('resource directory changed; restart pagination')
        next_cursor = None
        if len(rows) > limit:
            value = {'thread': thread, 'draft': draft, 'after': rows[limit-1][0], 'revision': revision}
            next_cursor = base64.urlsafe_b64encode(json.dumps(value, separators=(',', ':')).encode()).decode()
        return {'schema': 'capstone-resources/1', 'resources': [r for _, r in rows[:limit]],
                'revision': revision, 'next_cursor': next_cursor}

    def resource_states(self, thread, connection=None):
        if not hasattr(self.service, '_lock'):
            from .resource_projection import states
            if connection is not None:
                return states(connection, thread)
            with self.service._connect() as opened:
                return states(opened, thread)
        events = self._events(thread, connection)
        return [self._state(thread, e.payload['upload_id'], connection, events=events)
                for e in events if e.event_type == 'resource_published']

    def part(self, thread, uid, index, data):
        if type(index) is not int or index < 0:
            raise ValueError('invalid part index')
        def reserve(snapshot, connection):
            state = self._state(thread, uid, connection, part_index=index)
            self._editable(state)
            if type(index) is not int or index < 0 or index * state['chunk_bytes'] >= state['size_bytes']:
                raise ValueError('invalid part index')
            expected = min(state['chunk_bytes'], state['size_bytes'] - index * state['chunk_bytes'])
            if not isinstance(data, bytes) or len(data) != expected:
                raise ValueError('invalid part size')
            part = {'upload_id': uid, 'index': index, 'size_bytes': len(data), 'sha256': sha256(data).hexdigest()}
            previous = state['parts'].get(index) or state['reserved'].get(index)
            if previous and previous != part:
                raise ValueError('part conflict')
            if not previous:
                _write_event(self.service, snapshot, 'resource_part_reserved', part, connection)
            return part, index in state['parts'], previous is not None
        # A committed reservation makes a write-before-ack crash reclaimable.
        part, stored, retry = _mutate(self.service, thread, reserve)
        if stored:
            return part
        key = self._key(thread, uid, part)
        def apply(snapshot, connection):
            state = self._state(thread, uid, connection, part_index=index)
            if state['state'] == 'complete' and state['parts'].get(index) == part:
                return part
            self._editable(state)
            if index not in state['parts']:
                _write_event(self.service, snapshot, 'resource_part_stored', part, connection)
            return part
        try:
            recovered = False
            if retry:
                try:
                    self._bytes(thread, uid, part)
                    recovered = True
                except ValueError:
                    raise
                except Exception:
                    # Missing/unavailable bytes do not establish a stored part.
                    # A write still uses the exact reserved content identity.
                    pass
            if not recovered:
                self.objects.put(key, data, 'application/octet-stream')
            return _mutate(self.service, thread, apply)
        except Exception:
            # Cancellation may delete the reservation before a slow write ends.
            # Only a durable terminal cancellation permits deletion here; an
            # unknown acknowledgement must retain its reclaimable reservation.
            state = self._state(thread, uid, include_parts=False)
            if state['state'] in ('cancelled', 'expired'):
                self.objects.delete(key)
            raise

    def _bytes(self, thread, uid, part):
        data = self.objects.get(self._key(thread, uid, part), part['size_bytes'])
        if len(data) != part['size_bytes'] or sha256(data).hexdigest() != part['sha256']:
            raise ValueError('resource part integrity failed')
        return data

    @staticmethod
    def _verification_manifest(state):
        count = (state['size_bytes'] + state['chunk_bytes'] - 1) // state['chunk_bytes']
        parts = state['parts']
        if len(parts) != count or any(index not in parts for index in range(count)):
            raise ValueError('upload is incomplete')
        manifest = {
            'parts': [parts[index] for index in range(count)],
            'replacement_id': state.get('replacement_id'),
            'expected_version': state.get('expected_version', 0),
            'size_bytes': state['size_bytes'],
        }
        return sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def request_completion(self, thread, uid):
        """Admit a durable verification operation without accessing object bytes."""
        def admit(snapshot, connection):
            state = self._state(thread, uid, connection)
            if state['state'] == 'complete':
                return state['resource']
            self._editable(state)
            operation = {'schema': 'capstone-resource-verification/1', 'upload_id': uid,
                         'state': 'queued', 'manifest_sha256': self._verification_manifest(state)}
            if connection is not None:
                from .resource_projection import admit_verification
                return admit_verification(connection, thread, uid, operation)
            if 'verification' in state:
                return state['verification']
            _write_event(self.service, snapshot, 'resource_verification_requested',
                         {'upload_id': uid, 'operation': operation})
            return operation
        return _mutate(self.service, thread, admit)

    def complete(self, thread, uid):
        return self._complete(thread, uid)

    def completion_status(self, thread, uid):
        from .resource_projection import verification_status

        with self.service._connect() as connection:
            state = self._state(thread, uid, connection, include_parts=False)
            if state['state'] == 'complete':
                return state['resource']
            operation = verification_status(connection, thread, uid)
            if operation is not None and operation['state'] == 'complete':
                state = self._state(thread, uid, connection, include_parts=False)
                if state['state'] == 'complete':
                    return state['resource']
        if operation is None:
            raise ValueError('resource verification has not been requested')
        if state['state'] in ('cancelled', 'expired'):
            return {**operation, 'state': state['state']}
        if state['expires_at'] <= time.time() and operation['state'] in ('queued', 'running'):
            return {**operation, 'state': 'expired'}
        return operation

    def verify_claim(self, claim, *, check):
        from .resource_projection import settle_verification

        thread, uid = claim['thread_id'], claim['upload_id']
        try:
            return self._complete(thread, uid, claim=claim, check=check)
        except ValueError:
            with self.service._connect() as connection:
                settle_verification(connection, claim, 'failed')
            raise

    def _complete(self, thread, uid, *, claim=None, check=lambda: None):
        self.service.snapshot(thread)
        state = self._state(thread, uid)
        if state['state'] == 'complete':
            if claim is not None:
                from .resource_projection import settle_verification
                with self.service._connect() as connection:
                    if not settle_verification(connection, claim, 'complete'):
                        raise InterruptedError('resource verification lease lost')
            return state['resource']
        self._editable(state)
        if claim is not None and self._verification_manifest(state) != claim['operation']['manifest_sha256']:
            raise ValueError('upload changed since verification was requested')
        count = (state['size_bytes'] + state['chunk_bytes'] - 1) // state['chunk_bytes']
        if len(state['parts']) != count:
            raise ValueError('upload is incomplete')
        # Whole-file verification is outside the Thread transaction and uses one bounded part.
        digest = sha256()
        for i in range(count):
            check()
            digest.update(self._bytes(thread, uid, state['parts'][i]))
        resource = {'schema': 'capstone-resource/1',
            'resource_id': state.get('replacement_id', 'resource_' + uid.removeprefix('upload_')),
            'version': state.get('expected_version', 0) + 1, 'thread_id': thread, 'file_name': state['file_name'],
            'size_bytes': state['size_bytes'], 'sha256': digest.hexdigest(),
            'media_type': 'application/octet-stream', 'processing_state': 'unprocessed'}
        check()
        def publish(snapshot, connection):
            if claim is not None:
                from .resource_projection import settle_verification
                if not settle_verification(connection, claim, 'complete'):
                    raise InterruptedError('resource verification lease lost')
            latest = self._state(thread, uid, connection)
            if latest['state'] == 'complete':
                return latest['resource']
            self._editable(latest)
            if latest['parts'] != state['parts']:
                raise ValueError('upload changed during verification')
            if 'replacement_id' in latest:
                self._check_replacement(thread, resource['resource_id'], latest['expected_version'], connection)
            _write_event(self.service, snapshot, 'resource_published', {'upload_id': uid, 'resource': resource}, connection)
            return resource
        return _mutate(self.service, thread, publish)

    def cancel(self, thread, uid, *, expired=False):
        def apply(snapshot, connection):
            state = self._state(thread, uid, connection)
            if state['state'] == 'complete' and not state.get('draft', False):
                raise ValueError('published resources cannot be cancelled')
            if state['state'] == 'complete':
                from .instruction_queue import queued_attachment_pinned
                if queued_attachment_pinned(self.service, snapshot, state['resource'], connection):
                    raise ValueError('queued attachments cannot be cancelled before withdrawing the instruction')
            if state['state'] in ('uploading', 'complete'):
                terminal = 'expired' if expired else 'cancelled'
                _write_event(self.service, snapshot, 'resource_upload_cancelled',
                    {'upload_id': uid, 'state': terminal}, connection)
                if connection is not None:
                    from .resource_projection import cancel_verification
                    cancel_verification(connection, thread, uid, terminal)
            return state
        state = _mutate(self.service, thread, apply)
        for part in (state['reserved'] | state['parts']).values():
            self.objects.delete(self._key(thread, uid, part))

    def _version_upload(self, thread, resource_id, version, connection=None):
        if version == 1:
            return 'upload_' + resource_id.removeprefix('resource_')
        if not hasattr(self.service, '_lock'):
            from .resource_projection import version_upload
            if connection is not None:
                return version_upload(connection, thread, resource_id, version)
            with self.service._connect() as opened:
                return version_upload(opened, thread, resource_id, version)
        for event in self._events(thread):
            if event.event_type == 'resource_published':
                resource = event.payload['resource']
                if resource['resource_id'] == resource_id and resource['version'] == version:
                    return event.payload['upload_id']
        return None

    def _check_replacement(self, thread, resource_id, version, connection):
        uid = self._version_upload(thread, resource_id, version, connection)
        if (uid is None or self._version_upload(thread, resource_id, version + 1, connection) is not None):
            raise ValueError('resource version conflict')
        state = self._state(thread, uid, connection, include_parts=False)
        if state['state'] != 'complete' or state.get('draft', False):
            raise ValueError('resource version is not published')

    def _published_state(self, thread, resource_id, version, *, include_parts):
        self.service.snapshot(thread)
        if (not re.fullmatch(r'resource_[a-f0-9]{32}', resource_id)
                or type(version) is not int or version < 1):
            raise ValueError('invalid resource identity or version')
        uid = self._version_upload(thread, resource_id, version)
        if uid is None:
            raise ValueError('resource version is not published')
        state = self._state(thread, uid, include_parts=include_parts)
        if state['state'] != 'complete' or 'resource' not in state:
            raise ValueError('resource is not published')
        return state

    def published(self, thread, resource_id, *, version=1):
        return self._published_state(thread, resource_id, version, include_parts=False)['resource']

    def part_limits(self, thread, uid):
        self.service.snapshot(thread)
        state = self._state(thread, uid, include_parts=False)
        self._editable(state)
        return {'chunk_bytes': state['chunk_bytes']}

    def read(self, thread, resource_id, *, start=0, length=None, version=1):
        state = self._published_state(thread, resource_id, version, include_parts=True)
        uid = state['upload_id']
        length = state['size_bytes'] - start if length is None else length
        if type(start) is not int or type(length) is not int or min(start, length) < 0 or start + length > state['size_bytes']:
            raise ValueError('invalid resource range')
        end = start + length
        for i in range(start // state['chunk_bytes'], (end + state['chunk_bytes'] - 1) // state['chunk_bytes']):
            data = self._bytes(thread, uid, state['parts'][i])
            offset = i * state['chunk_bytes']
            yield data[max(0, start-offset):min(len(data), end-offset)]
