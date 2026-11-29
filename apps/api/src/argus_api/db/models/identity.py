from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from argus_contracts import Role
from sqlalchemy import Boolean, ForeignKey, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from argus_api.db.base import Base, CreatedAt, OrgScoped, Timestamped, UUIDPk
from argus_api.db.models._types import enum_check, values_check


class Organization(UUIDPk, Timestamped, Base):
    __tablename__ = "organization"

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Ho_Chi_Minh")
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict)


class AppUser(UUIDPk, Timestamped, OrgScoped, Base):
    __tablename__ = "app_user"
    __table_args__ = (UniqueConstraint("org_id", "username"),)

    username: Mapped[str] = mapped_column(String(64))
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    password_changed_at: Mapped[datetime | None]
    #: Thuộc tính phục vụ phân công coi thi: môn giảng dạy, lớp chủ nhiệm, tòa nhà, tải tối đa…
    attributes: Mapped[dict[str, Any]] = mapped_column(default=dict)


class RoleGrant(UUIDPk, CreatedAt, OrgScoped, Base):
    """Vai trò theo phạm vi (org/site). Quyền xem trực tiếp của giám thị KHÔNG cấp ở đây mà
    suy ra từ phân công coi thi theo khung giờ (ABAC — Phần VII.2)."""

    __tablename__ = "role_grant"
    __table_args__ = (
        UniqueConstraint("user_id", "role", "scope_type", "scope_id"),
        enum_check("role", Role),
        values_check("scope_type", ["org", "site"]),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(32))
    scope_type: Mapped[str] = mapped_column(String(8), default="org")
    scope_id: Mapped[uuid.UUID | None]
    granted_by: Mapped[uuid.UUID | None]


class RefreshToken(UUIDPk, OrgScoped, Base):
    """Refresh token xoay vòng; lưu băm SHA-256, không lưu token gốc.
    Dùng lại một token đã bị thay thế ⇒ thu hồi toàn bộ "họ" (phát hiện đánh cắp)."""

    __tablename__ = "refresh_token"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    issued_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    replaced_by_id: Mapped[uuid.UUID | None]
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))
