"""Object storage abstraction (local filesystem for development, S3-compatible in production).

Objects are content-addressed per tenant and written once. S3 deployments should enable
bucket versioning, SSE-KMS encryption and Object Lock (compliance mode) for retention.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from app.core.config import get_settings


class StorageBackend:
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...


class LocalStorage(StorageBackend):
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root)):
            raise ValueError("Invalid storage key")
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            raise FileExistsError("Objects are write-once")
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()


class S3Storage(StorageBackend):  # pragma: no cover - requires an S3 endpoint
    def __init__(self):
        import boto3

        s = get_settings()
        self.bucket = s.s3_bucket
        self.client = boto3.client("s3", endpoint_url=s.s3_endpoint_url, region_name=s.s3_region)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, ServerSideEncryption="aws:kms")

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()


_backend: StorageBackend | None = None


def storage() -> StorageBackend:
    global _backend
    if _backend is None:
        s = get_settings()
        _backend = S3Storage() if s.storage_backend == "s3" else LocalStorage(s.storage_path)
    return _backend


def store_bytes(tenant_id: uuid.UUID, data: bytes, content_type: str) -> tuple[str, str]:
    sha = hashlib.sha256(data).hexdigest()
    key = f"{tenant_id}/{sha[:2]}/{sha}-{uuid.uuid4().hex[:8]}"
    storage().put(key, data, content_type)
    return key, sha
