"""Mã hóa phong bì (envelope encryption) — Phần IV.4 của kế hoạch.

KEK (nằm ngoài CSDL, từ biến môi trường/Vault)
 └─ DEK theo (tổ chức, lớp dữ liệu, phiên bản) — lưu dạng đã bọc trong bảng data_key
     └─ bản mã = "A1" ‖ phiên_bản(4B) ‖ nonce(12B) ‖ AES-256-GCM(DEK, plaintext, AAD)

- AAD gắn bản mã với đúng bảng/cột/hàng → chép bản mã sang hàng khác sẽ giải mã thất bại.
- Blind index: HMAC-SHA256 với khóa dẫn xuất HKDF theo tổ chức → tra cứu CCCD không cần giải mã.
- Crypto-shredding: xóa mọi DEK của một lớp dữ liệu ⇒ mọi bản sao (kể cả backup) vô dụng.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
import time
import unicodedata
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.db.models import DataKey

MAGIC = b"A1"
_HEADER = len(MAGIC) + 4 + 12
_CACHE_TTL_S = 300.0


class DataClass(StrEnum):
    PII = "pii"
    BIOMETRIC = "biometric"
    DEVICE = "device"
    MFA = "mfa"
    TELEMETRY = "telemetry"


class CryptoError(Exception):
    """Giải mã thất bại: sai khóa, sai AAD, dữ liệu bị sửa, hoặc khóa đã bị hủy (shredded)."""


def aad_for(table: str, column: str, row_id: uuid.UUID | str) -> bytes:
    return f"{table}:{column}:{row_id}".encode()


def normalize_identifier(value: str) -> str:
    """Chuẩn hóa trước khi tính blind index: NFKC, bỏ khoảng trắng, chữ thường."""
    return "".join(unicodedata.normalize("NFKC", value).split()).lower()


class KeyRing:
    def __init__(self, kek: bytes) -> None:
        if len(kek) != 32:
            raise ValueError("KEK phải dài 32 byte")
        self._kek_raw = kek
        self._kek = AESGCM(kek)
        self.kek_id = hashlib.sha256(kek).hexdigest()[:16]
        self._keys: dict[tuple[uuid.UUID, str, int], tuple[AESGCM, float]] = {}
        self._current: dict[tuple[uuid.UUID, str], tuple[int, float]] = {}
        self._bidx_keys: dict[uuid.UUID, bytes] = {}

    # ── Bọc/mở DEK bằng KEK ──
    @staticmethod
    def _wrap_aad(org_id: uuid.UUID, data_class: str, version: int) -> bytes:
        return f"dek:{org_id}:{data_class}:{version}".encode()

    def _wrap(self, org_id: uuid.UUID, data_class: str, version: int, dek: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._kek.encrypt(nonce, dek, self._wrap_aad(org_id, data_class, version))

    def _unwrap(self, org_id: uuid.UUID, data_class: str, version: int, wrapped: bytes) -> bytes:
        try:
            return self._kek.decrypt(
                wrapped[:12], wrapped[12:], self._wrap_aad(org_id, data_class, version)
            )
        except InvalidTag as exc:
            raise CryptoError("Không mở được DEK — sai KEK hoặc dữ liệu khóa bị sửa") from exc

    # ── Quản lý DEK ──
    async def _load_version(
        self, session: AsyncSession, org_id: uuid.UUID, data_class: str, version: int
    ) -> AESGCM:
        cache_key = (org_id, data_class, version)
        cached = self._keys.get(cache_key)
        if cached and time.monotonic() - cached[1] < _CACHE_TTL_S:
            return cached[0]
        row = await session.scalar(
            select(DataKey).where(
                DataKey.org_id == org_id,
                DataKey.data_class == data_class,
                DataKey.version == version,
            )
        )
        if row is None:
            self._keys.pop(cache_key, None)
            raise CryptoError(f"Khóa {data_class} v{version} không tồn tại (có thể đã bị hủy)")
        aes = AESGCM(self._unwrap(org_id, data_class, version, row.wrapped))
        self._keys[cache_key] = (aes, time.monotonic())
        return aes

    async def _current_version(
        self, session: AsyncSession, org_id: uuid.UUID, data_class: str
    ) -> int:
        cached = self._current.get((org_id, data_class))
        if cached and time.monotonic() - cached[1] < _CACHE_TTL_S:
            return cached[0]
        version = await session.scalar(
            select(func.max(DataKey.version)).where(
                DataKey.org_id == org_id,
                DataKey.data_class == data_class,
                DataKey.retired_at.is_(None),
            )
        )
        if version is None:
            version = await self._create_key(session, org_id, data_class)
        self._current[(org_id, data_class)] = (version, time.monotonic())
        return int(version)

    async def _create_key(self, session: AsyncSession, org_id: uuid.UUID, data_class: str) -> int:
        latest = await session.scalar(
            select(func.max(DataKey.version)).where(
                DataKey.org_id == org_id, DataKey.data_class == data_class
            )
        )
        version = (latest or 0) + 1
        dek = os.urandom(32)
        stmt = (
            pg_insert(DataKey)
            .values(
                org_id=org_id,
                data_class=data_class,
                version=version,
                wrapped=self._wrap(org_id, data_class, version, dek),
                kek_id=self.kek_id,
            )
            .on_conflict_do_nothing(index_elements=["org_id", "data_class", "version"])
        )
        await session.execute(stmt)
        return version

    # ── API công khai ──
    async def encrypt(
        self,
        session: AsyncSession,
        org_id: uuid.UUID,
        data_class: DataClass,
        plaintext: bytes,
        aad: bytes,
    ) -> bytes:
        version = await self._current_version(session, org_id, data_class.value)
        key = await self._load_version(session, org_id, data_class.value, version)
        nonce = os.urandom(12)
        return MAGIC + struct.pack(">I", version) + nonce + key.encrypt(nonce, plaintext, aad)

    async def decrypt(
        self,
        session: AsyncSession,
        org_id: uuid.UUID,
        data_class: DataClass,
        blob: bytes,
        aad: bytes,
    ) -> bytes:
        if len(blob) < _HEADER + 16 or not blob.startswith(MAGIC):
            raise CryptoError("Định dạng bản mã không hợp lệ")
        (version,) = struct.unpack(">I", blob[2:6])
        nonce = blob[6:18]
        key = await self._load_version(session, org_id, data_class.value, version)
        try:
            return key.decrypt(nonce, blob[_HEADER:], aad)
        except InvalidTag as exc:
            raise CryptoError("Giải mã thất bại — dữ liệu bị sửa hoặc sai ngữ cảnh (AAD)") from exc

    async def encrypt_str(
        self,
        session: AsyncSession,
        org_id: uuid.UUID,
        data_class: DataClass,
        value: str,
        aad: bytes,
    ) -> bytes:
        return await self.encrypt(session, org_id, data_class, value.encode("utf-8"), aad)

    async def decrypt_str(
        self,
        session: AsyncSession,
        org_id: uuid.UUID,
        data_class: DataClass,
        blob: bytes,
        aad: bytes,
    ) -> str:
        return (await self.decrypt(session, org_id, data_class, blob, aad)).decode("utf-8")

    def blind_index(self, org_id: uuid.UUID, value: str) -> bytes:
        key = self._bidx_keys.get(org_id)
        if key is None:
            key = HKDF(
                algorithm=hashes.SHA256(), length=32, salt=None, info=b"argus-bidx:" + org_id.bytes
            ).derive(self._kek_raw)
            self._bidx_keys[org_id] = key
        return hmac.new(key, normalize_identifier(value).encode("utf-8"), hashlib.sha256).digest()

    async def rotate(self, session: AsyncSession, org_id: uuid.UUID, data_class: DataClass) -> int:
        """Ngừng dùng DEK hiện tại cho dữ liệu MỚI (dữ liệu cũ vẫn giải mã được bằng phiên bản cũ)."""
        await session.execute(
            update(DataKey)
            .where(
                DataKey.org_id == org_id,
                DataKey.data_class == data_class.value,
                DataKey.retired_at.is_(None),
            )
            .values(retired_at=datetime.now(UTC))
        )
        self._current.pop((org_id, data_class.value), None)
        return await self._create_key(session, org_id, data_class.value)

    async def shred(self, session: AsyncSession, org_id: uuid.UUID, data_class: DataClass) -> int:
        """Crypto-shredding: hủy vĩnh viễn mọi DEK của lớp dữ liệu → không thể giải mã lại."""
        result = await session.execute(
            delete(DataKey).where(DataKey.org_id == org_id, DataKey.data_class == data_class.value)
        )
        self._current.pop((org_id, data_class.value), None)
        for k in [k for k in self._keys if k[0] == org_id and k[1] == data_class.value]:
            self._keys.pop(k, None)
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
