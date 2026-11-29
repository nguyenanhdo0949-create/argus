"""Quản trị tổ chức: thông tin đơn vị, người dùng, vai trò, khóa/mở khóa, chính sách lưu giữ (P1.3, IV.7)."""

from __future__ import annotations

import secrets
import string
import uuid
from typing import Any, Literal

from argus_contracts import Role
from argus_contracts.base import ApiModel
from fastapi import APIRouter, Depends
from pydantic import EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from argus_api.container import Container
from argus_api.db.models import AppUser, Organization, RefreshToken, RetentionPolicy, RoleGrant
from argus_api.deps import get_container, require
from argus_api.errors import Conflict, Forbidden, Unprocessable
from argus_api.modules.common import Out, audit, found, utcnow
from argus_api.security.authz import Perm, Principal

router = APIRouter(prefix="/api/v1/admin", tags=["Quản trị"])

DEFAULT_RETENTION = {
    "continuous_video": 30,
    "dismissed_evidence": 30,
    "confirmed_evidence": 1825,
    "biometric_template": 365,
    "audit_log": 1825,
}


def temp_password(n: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits + "-_!@#"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(n))
        if (
            any(ch.isdigit() for ch in pw)
            and any(ch.isupper() for ch in pw)
            and any(ch.islower() for ch in pw)
        ):
            return pw


class OrgOut(Out):
    id: uuid.UUID
    code: str
    name: str
    timezone: str
    settings: dict[str, Any]


class OrgPatch(ApiModel):
    name: str | None = Field(default=None, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)


@router.get("/org", response_model=OrgOut)
async def get_org(
    p: Principal = Depends(require(Perm.EXAM_READ)), c: Container = Depends(get_container)
) -> Any:
    async with c.db.session(p.org_id) as s:
        return found(await s.get(Organization, p.org_id), "Tổ chức")


@router.patch("/org", response_model=OrgOut)
async def patch_org(
    body: OrgPatch,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        org = found(await s.get(Organization, p.org_id), "Tổ chức")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(org, k, v)
        await audit(
            c, s, p, "org.updated", "organization", org.id, body.model_dump(exclude_none=True)
        )
        return org


class GrantIn(ApiModel):
    role: Role
    scope_type: Literal["org", "site"] = "org"
    scope_id: uuid.UUID | None = None


class UserIn(ApiModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=10, max_length=256)
    grants: list[GrantIn] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)


class UserOut(Out):
    id: uuid.UUID
    username: str
    full_name: str
    email: str | None
    is_active: bool
    mfa_enabled: bool
    must_change_password: bool
    locked_until: Any
    last_login_at: Any
    attributes: dict[str, Any]
    grants: list[dict[str, Any]] = Field(default_factory=list)


class UserCreated(UserOut):
    temporary_password: str | None = None


class UserPatch(ApiModel):
    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    is_active: bool | None = None
    attributes: dict[str, Any] | None = None


async def _user_out(s: Any, u: AppUser) -> UserOut:
    out = UserOut.model_validate(u)
    out.grants = [
        {
            "id": str(g.id),
            "role": g.role,
            "scope_type": g.scope_type,
            "scope_id": str(g.scope_id) if g.scope_id else None,
        }
        for g in (await s.scalars(select(RoleGrant).where(RoleGrant.user_id == u.id))).all()
    ]
    return out


@router.get("/users", response_model=list[UserOut])
async def list_users(
    p: Principal = Depends(require(Perm.EXAM_READ)), c: Container = Depends(get_container)
) -> Any:
    """Danh sách người dùng (khảo thí cần để phân công giám thị)."""
    async with c.db.session(p.org_id) as s:
        return [
            await _user_out(s, u)
            for u in (await s.scalars(select(AppUser).order_by(AppUser.username))).all()
        ]


@router.post("/users", response_model=UserCreated, status_code=201)
async def create_user(
    body: UserIn,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    pw = body.password or temp_password()
    errors = c.passwords.policy_errors(pw, body.username)
    if errors:
        raise Unprocessable("; ".join(errors))
    async with c.db.session(p.org_id) as s:
        u = AppUser(
            org_id=p.org_id,
            username=body.username,
            full_name=body.full_name,
            email=str(body.email) if body.email else None,
            password_hash=c.passwords.hash(pw),
            must_change_password=body.password is None,
            attributes=body.attributes,
        )
        s.add(u)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Tên đăng nhập đã tồn tại") from exc
        for g in body.grants:
            s.add(
                RoleGrant(
                    org_id=p.org_id,
                    user_id=u.id,
                    role=g.role.value,
                    scope_type=g.scope_type,
                    scope_id=g.scope_id,
                    granted_by=p.user_id,
                )
            )
        await s.flush()
        await audit(
            c,
            s,
            p,
            "user.created",
            "app_user",
            u.id,
            {"username": u.username, "roles": [g.role.value for g in body.grants]},
        )
        out = UserCreated(**(await _user_out(s, u)).model_dump())
        out.temporary_password = pw if body.password is None else None
        return out


@router.patch("/users/{user_id}", response_model=UserOut)
async def patch_user(
    user_id: uuid.UUID,
    body: UserPatch,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        if body.is_active is False and user_id == p.user_id:
            raise Forbidden("Không thể tự vô hiệu hóa tài khoản của mình")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(u, k, str(v) if k == "email" else v)
        if body.is_active is False:
            await s.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == u.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=utcnow())
            )
        await audit(
            c,
            s,
            p,
            "user.updated",
            "app_user",
            u.id,
            {"fields": list(body.model_dump(exclude_none=True))},
        )
        return await _user_out(s, u)


@router.post("/users/{user_id}/grants", response_model=UserOut)
async def add_grant(
    user_id: uuid.UUID,
    body: GrantIn,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        await s.execute(
            pg_insert(RoleGrant)
            .values(
                id=uuid.uuid4(),
                org_id=p.org_id,
                user_id=u.id,
                role=body.role.value,
                scope_type=body.scope_type,
                scope_id=body.scope_id,
                granted_by=p.user_id,
            )
            .on_conflict_do_nothing()
        )
        await audit(c, s, p, "user.grant_added", "app_user", u.id, body.model_dump(mode="json"))
        return await _user_out(s, u)


@router.delete("/users/{user_id}/grants/{grant_id}", response_model=UserOut)
async def remove_grant(
    user_id: uuid.UUID,
    grant_id: uuid.UUID,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        g = found(await s.get(RoleGrant, grant_id), "Vai trò")
        if user_id == p.user_id and g.role == Role.ORG_ADMIN.value:
            raise Forbidden("Không thể tự gỡ quyền quản trị của mình")
        await s.execute(
            delete(RoleGrant).where(RoleGrant.id == grant_id, RoleGrant.user_id == user_id)
        )
        await audit(c, s, p, "user.grant_removed", "app_user", u.id, {"role": g.role})
        return await _user_out(s, u)


@router.post("/users/{user_id}/unlock", response_model=UserOut)
async def unlock_user(
    user_id: uuid.UUID,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        u.failed_logins, u.locked_until = 0, None
        await audit(c, s, p, "user.unlocked", "app_user", u.id)
        return await _user_out(s, u)


@router.post("/users/{user_id}/reset-password", response_model=UserCreated)
async def reset_password(
    user_id: uuid.UUID,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    pw = temp_password()
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        u.password_hash, u.must_change_password = c.passwords.hash(pw), True
        await s.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == u.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        await audit(c, s, p, "user.password_reset", "app_user", u.id)
        out = UserCreated(**(await _user_out(s, u)).model_dump())
        out.temporary_password = pw
        return out


@router.post("/users/{user_id}/reset-mfa", response_model=UserOut)
async def reset_mfa(
    user_id: uuid.UUID,
    p: Principal = Depends(require(Perm.USER_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        u = found(await s.get(AppUser, user_id), "Người dùng")
        u.mfa_enabled, u.mfa_secret_enc = False, None
        await audit(c, s, p, "user.mfa_reset", "app_user", u.id)
        return await _user_out(s, u)


class RetentionIn(ApiModel):
    policies: dict[str, int] = Field(description="Số ngày lưu cho từng lớp dữ liệu")


@router.get("/retention")
async def get_retention(
    p: Principal = Depends(require(Perm.RETENTION_MANAGE)), c: Container = Depends(get_container)
) -> dict[str, int]:
    async with c.db.session(p.org_id) as s:
        rows = {r.data_class: r.days for r in (await s.scalars(select(RetentionPolicy))).all()}
        return {**DEFAULT_RETENTION, **rows}


@router.put("/retention")
async def set_retention(
    body: RetentionIn,
    p: Principal = Depends(require(Perm.RETENTION_MANAGE)),
    c: Container = Depends(get_container),
) -> dict[str, int]:
    unknown = set(body.policies) - set(DEFAULT_RETENTION)
    if unknown:
        raise Unprocessable(f"Lớp dữ liệu không hợp lệ: {', '.join(sorted(unknown))}")
    if body.policies.get("audit_log", 1825) < 365:
        raise Unprocessable("Nhật ký kiểm toán phải lưu tối thiểu 365 ngày")
    async with c.db.session(p.org_id) as s:
        for cls, days in body.policies.items():
            if days < 1:
                raise Unprocessable("Số ngày phải ≥ 1")
            await s.execute(
                pg_insert(RetentionPolicy)
                .values(id=uuid.uuid4(), org_id=p.org_id, data_class=cls, days=days)
                .on_conflict_do_update(index_elements=["org_id", "data_class"], set_={"days": days})
            )
        await audit(c, s, p, "retention.updated", "organization", p.org_id, body.policies)
        rows = {r.data_class: r.days for r in (await s.scalars(select(RetentionPolicy))).all()}
        return {**DEFAULT_RETENTION, **rows}
