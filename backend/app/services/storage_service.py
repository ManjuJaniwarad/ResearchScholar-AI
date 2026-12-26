"""File storage abstraction supporting local confined filesystem and optional S3-compatible storage."""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Protocol

from backend.app.core.config import get_settings


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "document.pdf").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9._\-]", "_", base)
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:180] or "document.pdf"


class StorageBackend(Protocol):
    backend_name: str

    def save_bytes(self, user_id: str, project_id: str, filename: str, data: bytes) -> str:
        ...

    def read_bytes(self, storage_key: str) -> bytes:
        ...

    def delete(self, storage_key: str) -> None:
        ...


class LocalStorageBackend:
    backend_name = "local"

    def __init__(self, root_dir: Path) -> None:
        self.root = root_dir.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, rel_key: str) -> Path:
        target = (self.root / rel_key).resolve()
        if self.root not in target.parents and target != self.root:
            raise ValueError("Unsafe storage path traversal rejected.")
        return target

    def save_bytes(self, user_id: str, project_id: str, filename: str, data: bytes) -> str:
        safe_user = re.sub(r"[^a-zA-Z0-9_\-]", "", user_id)
        safe_proj = re.sub(r"[^a-zA-Z0-9_\-]", "", project_id)
        safe_name = sanitize_filename(filename)
        unique_prefix = uuid.uuid4().hex[:12]
        rel_key = f"{safe_user}/{safe_proj}/{unique_prefix}_{safe_name}"
        target = self._safe_resolve(rel_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel_key

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._safe_resolve(storage_key)
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found: {storage_key}")
        return target.read_bytes()

    def delete(self, storage_key: str) -> None:
        target = self._safe_resolve(storage_key)
        if target.exists() and target.is_file():
            target.unlink()


class S3StorageBackend:
    backend_name = "s3"

    def __init__(self, bucket: str, region: str, endpoint_url: str, access_key: str, secret_key: str) -> None:
        if not bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 requires S3_BUCKET to be configured.")
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError("STORAGE_BACKEND=s3 requires boto3 to be installed.") from exc

        kwargs = {"region_name": region}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        if access_key and secret_key:
            kwargs["aws_access_key_id"] = access_key
            kwargs["aws_secret_access_key"] = secret_key
        self._bucket = bucket
        self._client = boto3.client("s3", **kwargs)

    def save_bytes(self, user_id: str, project_id: str, filename: str, data: bytes) -> str:
        safe_name = sanitize_filename(filename)
        key = f"uploads/{user_id}/{project_id}/{uuid.uuid4().hex[:12]}_{safe_name}"
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType="application/pdf")
        return key

    def read_bytes(self, storage_key: str) -> bytes:
        resp = self._client.get_object(Bucket=self._bucket, Key=storage_key)
        return resp["Body"].read()

    def delete(self, storage_key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=storage_key)


def get_storage_backend() -> StorageBackend:
    settings = get_settings()
    if settings.STORAGE_BACKEND.lower() == "s3":
        return S3StorageBackend(
            bucket=settings.S3_BUCKET,
            region=settings.S3_REGION,
            endpoint_url=settings.S3_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY_ID,
            secret_key=settings.S3_SECRET_ACCESS_KEY,
        )
    return LocalStorageBackend(settings.upload_path)
