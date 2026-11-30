"""Protected executor staging. Only trusted control transport calls this store."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import os
import shutil
import time
from threading import Lock, RLock
from weakref import WeakValueDictionary

from .resource_manifest import checked_resource
from .application_capacity import limits

CHUNK_BYTES = 4 * 1024**2

class ResourceUnavailable(ValueError):
    pass


class NativeResourceStaging:
    def __init__(self, root: Path, *, max_file_bytes=None,
                 max_storage_bytes=None, retention_seconds=None):
        max_file_bytes = limits.upload_file_bytes if max_file_bytes is None else max_file_bytes
        max_storage_bytes = limits.input_staging_bytes if max_storage_bytes is None else max_storage_bytes
        retention_seconds = limits.retention_seconds if retention_seconds is None else retention_seconds
        if min(max_file_bytes, max_storage_bytes, retention_seconds) <= 0:
            raise ValueError('invalid staging limits')
        self.root, self.max_file_bytes = root, max_file_bytes
        self.max_storage_bytes, self.retention_seconds = max_storage_bytes, retention_seconds
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        root.chmod(0o700)
        self._locks_guard = Lock()
        self._task_locks = WeakValueDictionary()
        self._capacity_lock = Lock()

    def _task_lock(self, task_id):
        with self._locks_guard:
            lock = self._task_locks.get(task_id)
            if lock is None:
                lock = RLock()
                self._task_locks[task_id] = lock
            return lock

    def _task(self, task_id):
        if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', task_id):
            raise ValueError('invalid task identity')
        return self.root / task_id

    def _directory(self, task_id, resource):
        if resource['size_bytes'] > self.max_file_bytes:
            raise ValueError('resource exceeds staging capacity')
        return self._task(task_id) / resource['resource_id']

    def remove(self, task_id):
        with self._task_lock(task_id), self._capacity_lock:
            shutil.rmtree(self._task(task_id), ignore_errors=True)

    def sweep(self, active):
        for task in self.root.iterdir():
            if task.name in active:
                continue
            lock = self._task_lock(task.name)
            if not lock.acquire(blocking=False):
                continue
            try:
                if task.is_dir() and time.time() - task.stat().st_mtime > self.retention_seconds:
                    self.remove(task.name)
            finally:
                lock.release()

    def control(self, value):
        if not isinstance(value, dict) or set(value) - {'task_id', 'resource', 'operation', 'index', 'content_base64'}:
            raise ValueError('invalid staging request')
        resource = checked_resource(value['resource'])
        directory = self._directory(value['task_id'], resource)
        with self._task_lock(value['task_id']):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            manifest = directory / 'manifest.json'
            if manifest.exists():
                if json.loads(manifest.read_text()) != resource:
                    raise ValueError('resource identity changed')
            else:
                with self._capacity_lock:
                    # Reserve staging, assembly and the immutable execution copy.
                    reserved = sum(json.loads(path.read_text())['size_bytes'] * 3
                                   for path in self.root.glob('*/*/manifest.json'))
                    required = resource['size_bytes'] * 3
                    if reserved + required > self.max_storage_bytes or required > shutil.disk_usage(self.root).free:
                        raise ValueError('resource staging capacity reached')
                    temporary = directory / 'manifest.tmp'
                    temporary.write_text(json.dumps(resource, sort_keys=True))
                    temporary.replace(manifest)
            os.utime(directory.parent, None)
            chunk_file = directory / 'chunk-bytes'
            if chunk_file.exists():
                chunk_bytes = int(chunk_file.read_text())
            else:
                chunk_bytes = limits.upload_chunk_bytes
                # A legacy receipt did not store its chunk size. Part zero
                # starts at a known offset. With multiple parts the lowest
                # index is also a full part, since a later part exists.
                parts = sorted(directory.glob('*.part'), key=lambda path: int(path.stem))
                if parts and (parts[0].stem == '0' or len(parts) > 1):
                    chunk_bytes = parts[0].stat().st_size
                elif parts:
                    # A lone nonzero part could be a short final part.
                    # Keep its bytes until the authoritative replay completes.
                    parts[0].replace(parts[0].with_suffix('.legacy'))
                temporary = directory / 'chunk-bytes.tmp'
                temporary.write_text(str(chunk_bytes))
                temporary.replace(chunk_file)
            count = (resource['size_bytes'] + chunk_bytes - 1) // chunk_bytes
            ready = directory / 'ready'
            operation = value['operation']
            if operation == 'unavailable':
                (directory/'unavailable').write_text('resource_unavailable')
                return {'resource_id':resource['resource_id'],'available':False}
            if operation == 'status':
                received = list(range(count)) if ready.exists() else sorted(int(p.stem) for p in directory.glob('*.part'))
                return {'resource_id': resource['resource_id'], 'chunk_bytes': chunk_bytes, 'received_parts': received}
            if operation == 'part':
                index = value['index']
                if type(index) is not int or not 0 <= index < count:
                    raise ValueError('invalid staging part')
                data = base64.b64decode(value['content_base64'], validate=True)
                if len(data) != min(chunk_bytes, resource['size_bytes'] - index * chunk_bytes):
                    raise ValueError('invalid staging byte count')
                target = directory / f'{index}.part'
                if ready.exists():
                    with (directory / 'content').open('rb') as source:
                        source.seek(index * chunk_bytes)
                        existing = source.read(len(data))
                    if existing != data:
                        raise ValueError('staging part changed')
                elif target.exists():
                    if target.read_bytes() != data:
                        raise ValueError('staging part changed')
                else:
                    temporary = directory / f'{index}.tmp'
                    temporary.write_bytes(data)
                    temporary.replace(target)
                return {'index': index, 'sha256': sha256(data).hexdigest(), 'size_bytes': len(data)}
            if operation != 'complete':
                raise ValueError('invalid staging operation')
            if not ready.exists():
                received = sorted(int(p.stem) for p in directory.glob('*.part'))
                if received != list(range(count)):
                    raise ValueError('resource staging is incomplete')
                digest = sha256()
                temporary = directory / 'content.tmp'
                content = directory / 'content'
                if content.exists():
                    # A previous assembly finished before its ready marker was published.
                    # Reuse that file while rebuilding from the retained parts.
                    content.replace(temporary)
                with temporary.open('wb') as target:
                    for index in range(count):
                        data = (directory / f'{index}.part').read_bytes()
                        digest.update(data)
                        target.write(data)
                if digest.hexdigest() != resource['sha256']:
                    temporary.unlink()
                    raise ValueError('resource digest mismatch')
                temporary.replace(content)
                pending_ready = directory / 'ready.tmp'
                pending_ready.write_text(resource['sha256'])
                pending_ready.replace(ready)
            # Completion can be retried after publishing ready but before cleanup.
            for pattern in ('*.part', '*.legacy'):
                for part in directory.glob(pattern):
                    part.unlink()
            return {'resource_id': resource['resource_id'], 'sha256': resource['sha256'], 'size_bytes': resource['size_bytes']}

    def source(self, task_id, value):
        resource = checked_resource(value)
        directory = self._directory(task_id, resource)
        with self._task_lock(task_id):
            if (directory/'unavailable').is_file():
                raise ResourceUnavailable('resource is unavailable')
            if (not (directory / 'ready').is_file()
                    or json.loads((directory / 'manifest.json').read_text()) != resource
                    or (directory / 'content').stat().st_size != resource['size_bytes']):
                raise ValueError('resource staging is unavailable')
            return directory / 'content'
