"""Object storage chuẩn S3 cho bằng chứng (ADR-008). Edge tải lên trực tiếp qua URL ký có hạn."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

import boto3
import structlog
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from argus_api.settings import Settings

log = structlog.get_logger(__name__)


class Storage:
    def __init__(self, settings: Settings) -> None:
        cfg = Config(
            signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 3}
        )
        common: dict[str, Any] = {
            "aws_access_key_id": settings.s3_access_key.get_secret_value(),
            "aws_secret_access_key": settings.s3_secret_key.get_secret_value(),
            "region_name": settings.s3_region,
            "config": cfg,
        }
        self._client = boto3.client("s3", endpoint_url=settings.s3_endpoint, **common)
        # URL ký phải dùng tên miền mà trình duyệt/Edge truy cập được
        self._presigner = boto3.client(
            "s3", endpoint_url=settings.s3_public_endpoint or settings.s3_endpoint, **common
        )
        self.bucket = settings.s3_bucket
        self.ttl = settings.s3_url_ttl_s
        self.available = False

    async def ensure_bucket(self) -> bool:
        def _ensure() -> None:
            try:
                self._client.head_bucket(Bucket=self.bucket)
            except ClientError:
                self._client.create_bucket(Bucket=self.bucket)

        try:
            await asyncio.to_thread(_ensure)
            self.available = True
        except (BotoCoreError, ClientError) as exc:
            log.warning("storage_unavailable", error=str(exc))
            self.available = False
        return self.available

    def presign_put(self, key: str, content_type: str, ttl_s: int | None = None) -> str:
        return str(
            self._presigner.generate_presigned_url(
                "put_object",
                Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
                ExpiresIn=ttl_s or self.ttl,
            )
        )

    def presign_get(self, key: str, ttl_s: int | None = None, filename: str | None = None) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'inline; filename="{filename}"'
        return str(
            self._presigner.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=ttl_s or self.ttl
            )
        )

    async def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        digest = hashlib.sha256(data).hexdigest()
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            Metadata={"sha256": digest},
        )
        return digest

    async def get_bytes(self, key: str) -> bytes:
        def _get() -> bytes:
            obj = self._client.get_object(Bucket=self.bucket, Key=key)
            return bytes(obj["Body"].read())

        return await asyncio.to_thread(_get)

    async def sha256_of(self, key: str) -> tuple[str, int]:
        """Tính lại SHA-256 từ nội dung thật trong kho (không tin metadata) — dùng để xác minh."""

        def _hash() -> tuple[str, int]:
            obj = self._client.get_object(Bucket=self.bucket, Key=key)
            h = hashlib.sha256()
            size = 0
            for chunk in obj["Body"].iter_chunks(chunk_size=1 << 20):
                h.update(chunk)
                size += len(chunk)
            return h.hexdigest(), size

        return await asyncio.to_thread(_hash)

    async def exists(self, key: str) -> bool:
        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self.bucket, Key=key)
