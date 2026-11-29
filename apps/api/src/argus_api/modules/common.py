"""Tiện ích dùng chung cho các module API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, TypeVar

from argus_contracts.base import ApiModel
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.container import Container
from argus_api.db.models import Candidate
from argus_api.errors import NotFound
from argus_api.security.authz import Principal
from argus_api.security.crypto import CryptoError, DataClass, aad_for

T = TypeVar("T")


def utcnow() -> datetime:
    return datetime.now(UTC)


def found[T](obj: T | None, what: str = "Đối tượng") -> T:
    if obj is None:
        raise NotFound(f"{what} không tồn tại")
    return obj


class Out(ApiModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int | None = None
    next_cursor: str | None = None


async def candidate_name(c: Container, s: AsyncSession, cand: Candidate) -> str:
    try:
        return await c.keyring.decrypt_str(
            s,
            cand.org_id,
            DataClass.PII,
            cand.full_name_enc,
            aad_for("candidate", "full_name", cand.id),
        )
    except CryptoError:
        return "(dữ liệu đã bị hủy)"


async def audit(
    c: Container,
    s: AsyncSession,
    p: Principal,
    action: str,
    target_type: str | None = None,
    target_id: Any = None,
    data: dict[str, Any] | None = None,
) -> None:
    await c.audit.append(
        s,
        org_id=p.org_id,
        actor_type=p.kind,
        actor_id=p.actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        data=data,
        ip=p.ip,
    )


def as_uuid(value: str | uuid.UUID) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
