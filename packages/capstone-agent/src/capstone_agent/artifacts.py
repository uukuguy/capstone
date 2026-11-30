"""Bounded private artifacts for current-run reports and evidence projections."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO, Protocol

from capstone_agent.ledger import ArtifactRecord, Ledger


MAX_ARTIFACT_BYTES = 2_000_000
from .application_capacity import limits


def _range_end(offset: int, length: int) -> int:
    if type(offset) is not int or offset < 0 or type(length) is not int or length < 1:
        raise ValueError('invalid object byte range')
    return offset + length - 1


def _exact_range(data: bytes, length: int) -> bytes:
    if len(data) != length:
        raise OSError('object byte range length mismatch')
    return data


def verified_text_prefix(content: bytes) -> dict | None:
    prefix = content[:limits.product_excerpt_bytes]
    if not prefix:
        return None
    try:
        content.decode('utf-8')
    except UnicodeDecodeError:
        return None
    return {'size_bytes': len(prefix), 'sha256': hashlib.sha256(prefix).hexdigest()}


class ObjectStore(Protocol):
    def delete(self, key: str) -> None: ...
    def put(self, key: str, content: bytes, mime: str) -> None: ...

    def put_file(self, key: str, source: BinaryIO, mime: str) -> None: ...

    def get(self, key: str, limit: int) -> bytes: ...

    def get_range(self, key: str, *, offset: int, length: int) -> bytes: ...

    def iter_bytes(self, key: str, *, chunk_size: int) -> Iterator[bytes]: ...


class MemoryObjectStore:
    """Small deterministic test adapter; production uses S3 or GCS."""

    def __init__(self) -> None:
        self.contents: dict[str, bytes] = {}

    def put_file(self, key: str, source: BinaryIO, mime: str) -> None:
        self.put(key, source.read(), mime)

    def put(self, key: str, content: bytes, mime: str) -> None:
        self.contents[key] = content

    def get(self, key: str, limit: int) -> bytes:
        return self.contents[key][:limit + 1]

    def delete(self, key: str) -> None:
        self.contents.pop(key, None)

    def get_range(self, key: str, *, offset: int, length: int) -> bytes:
        end = _range_end(offset, length)
        return _exact_range(self.contents[key][offset:end + 1], length)

    def iter_bytes(self, key: str, *, chunk_size: int) -> Iterator[bytes]:
        if type(chunk_size) is not int or chunk_size < 1:
            raise ValueError('invalid object chunk size')
        content = self.contents[key]
        for offset in range(0, len(content), chunk_size):
            yield content[offset:offset + chunk_size]


class S3ObjectStore:
    """Private S3-compatible adapter for local and Railway buckets."""

    def __init__(self, bucket: str, *, endpoint_url: str | None = None,
                 region_name: str | None = None) -> None:
        if not bucket:
            raise ValueError("artifact bucket is required")
        import boto3

        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint_url,
                                   region_name=region_name)

    def put_file(self, key: str, source: BinaryIO, mime: str) -> None:
        self.client.upload_fileobj(source, self.bucket, key, ExtraArgs={"ContentType": mime})

    def put(self, key: str, content: bytes, mime: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content,
                               ContentType=mime)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def get(self, key: str, limit: int) -> bytes:
        body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        try:
            return body.read(limit + 1)
        finally:
            body.close()

    def get_range(self, key: str, *, offset: int, length: int) -> bytes:
        end = _range_end(offset, length)
        response = self.client.get_object(Bucket=self.bucket, Key=key, Range=f'bytes={offset}-{end}')
        body = response['Body']
        try:
            if not re.fullmatch(rf'bytes {offset}-{end}/[0-9]+', response.get('ContentRange', '')):
                raise OSError('object byte range response mismatch')
            return _exact_range(body.read(length + 1), length)
        finally:
            body.close()

    def iter_bytes(self, key: str, *, chunk_size: int) -> Iterator[bytes]:
        if type(chunk_size) is not int or chunk_size < 1:
            raise ValueError('invalid object chunk size')
        from botocore.exceptions import ClientError
        try:
            body = self.client.get_object(Bucket=self.bucket, Key=key)['Body']
        except ClientError as error:
            if error.response.get('Error', {}).get('Code') in {'NoSuchKey', '404', 'NotFound'}:
                raise FileNotFoundError('retained object unavailable') from None
            raise OSError('retained object storage unavailable') from None
        try:
            while chunk := body.read(chunk_size):
                yield chunk
        finally:
            body.close()


class GCSObjectStore:
    """Private Google Cloud Storage adapter for Cloud Run."""

    def __init__(self, bucket: str) -> None:
        if not bucket:
            raise ValueError("artifact bucket is required")
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket)

    def put_file(self, key: str, source: BinaryIO, mime: str) -> None:
        self.bucket.blob(key).upload_from_file(source, content_type=mime, if_generation_match=0)

    def put(self, key: str, content: bytes, mime: str) -> None:
        self.bucket.blob(key).upload_from_string(
            content, content_type=mime, if_generation_match=0,
        )

    def get(self, key: str, limit: int) -> bytes:
        return self.bucket.blob(key).download_as_bytes(start=0, end=limit)

    def get_range(self, key: str, *, offset: int, length: int) -> bytes:
        end = _range_end(offset, length)
        return _exact_range(self.bucket.blob(key).download_as_bytes(start=offset, end=end, raw_download=True), length)

    def iter_bytes(self, key: str, *, chunk_size: int) -> Iterator[bytes]:
        if type(chunk_size) is not int or chunk_size < 1:
            raise ValueError('invalid object chunk size')
        from google.api_core.exceptions import NotFound, GoogleAPIError
        blob = self.bucket.blob(key)
        try:
            blob.reload()
            # Pin a generation across all ranged reads to prevent mixed revisions.
            with blob.open('rb', chunk_size=chunk_size) as stream:
                while chunk := stream.read(chunk_size):
                    if not isinstance(chunk, bytes):
                        raise OSError('retained object storage returned non-binary data')
                    yield chunk
        except NotFound:
            raise FileNotFoundError('retained object unavailable') from None
        except GoogleAPIError:
            raise OSError('retained object storage unavailable') from None

    def delete(self, key: str) -> None:
        from google.api_core.exceptions import NotFound
        try:
            self.bucket.blob(key).delete()
        except NotFound:
            pass


class ArtifactService:
    def __init__(self, ledger: Ledger, store: ObjectStore, runs_root: Path) -> None:
        self.ledger = ledger
        self.store = store
        self.runs_root = runs_root.resolve()

    def _save(self, session_id: str, kind: str, ref: str | None,
              content: bytes, mime: str) -> None:
        if len(content) > limits.delivery_file_bytes:
            raise ValueError("artifact exceeds size limit")
        session = self.ledger.get_session(session_id)
        if session is None or session.run_id is None:
            raise ValueError("current run is unavailable")
        key = "objects/" + secrets.token_hex(24)
        digest = hashlib.sha256(content).hexdigest()
        self.store.put(key, content, mime)
        self.ledger.save_artifact(ArtifactRecord(
            session_id, session.run_id, kind, ref, key, digest, mime, len(content),
        ))

    def _read(self, session_id: str, kind: str, ref: str | None) -> bytes | None:
        record = self.ledger.get_artifact(session_id, kind, ref)
        if record is None:
            return None
        content = self.store.get(record.object_key, limits.delivery_file_bytes)
        if (len(content) != record.byte_count
                or hashlib.sha256(content).hexdigest() != record.sha256):
            raise ValueError("artifact integrity check failed")
        return content

    def save_evidence(self, session_id: str, ref: str, projection: object) -> None:
        if not ref or len(ref) > 2048:
            raise ValueError("evidence reference is invalid")
        content = json.dumps(projection, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
        self._save(session_id, "evidence", ref, content, "application/json")

    def read_evidence(self, session_id: str, ref: str) -> object | None:
        content = self._read(session_id, "evidence", ref)
        return json.loads(content) if content is not None else None

    def save_report(self, session_id: str, path: Path) -> None:
        session = self.ledger.get_session(session_id)
        if session is None or session.run_id is None:
            raise ValueError("current run is unavailable")
        resolved = path.resolve()
        application_root = (self.runs_root / "pypsa"
                            if session.application_id == "pypsa-business-cases"
                            else self.runs_root)
        run_dir = (application_root / session.run_id).resolve()
        if not resolved.is_relative_to(run_dir) or not resolved.is_file():
            raise ValueError("report is outside current run")
        maximum = limits.delivery_file_bytes
        digest = hashlib.sha256()
        mime = "text/markdown; charset=utf-8"
        key = "objects/" + secrets.token_hex(24)
        with resolved.open("rb") as stream, TemporaryFile("w+b") as projected:
            remaining = maximum
            while line := stream.readline(remaining + 1):
                remaining -= len(line)
                if remaining < 0:
                    raise ValueError("artifact exceeds size limit")
                text = re.sub(r"\[([^\]\n]+)\]\([^)\n]+\)", r"\1", line.decode("utf-8"))
                data = text.encode("utf-8")
                projected.write(data)
                digest.update(data)
            size = projected.tell()
            projected.seek(0)
            self.store.put_file(key, projected, mime)
        self.ledger.save_artifact(ArtifactRecord(
            session_id, session.run_id, "report", None, key, digest.hexdigest(), mime, size,
        ))

    def read_report(self, session_id: str) -> str | None:
        content = self._read(session_id, "report", None)
        return content.decode("utf-8") if content is not None else None
