"""Xác thực: đăng nhập, 2FA (TOTP), refresh xoay vòng, đăng xuất, đổi mật khẩu (Phần VII.2)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Literal

from argus_contracts import Role
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from argus_api.container import Container
from argus_api.db.models import AppUser, Organization, RefreshToken, RoleGrant
from argus_api.deps import client_ip, current_user, get_container
from argus_api.errors import AppError, Forbidden, TooManyRequests, Unauthorized, Unprocessable
from argus_api.modules.common import utcnow
from argus_api.security import totp
from argus_api.security.authz import Grant, Principal
from argus_api.security.crypto import DataClass, aad_for
from argus_api.security.tokens import hash_token, new_refresh_token

router = APIRouter(prefix="/api/v1/auth", tags=["Xác thực"])
COOKIE = "argus_rt"
COOKIE_PATH = "/api/v1/auth"
LOGIN_WINDOW_S = 900


class LoginIn(ApiModel):
    org_code: str = Field(min_length=2, max_length=32)
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class GrantOut(ApiModel):
    role: Role
    scope_type: str
    scope_id: uuid.UUID | None


class MeOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_code: str
    org_name: str
    username: str
    full_name: str
    email: str | None
    grants: list[GrantOut]
    mfa_enabled: bool
    must_change_password: bool
    #: Vai trò thuộc chính sách bắt buộc MFA nhưng tài khoản chưa bật ⇒ phiên bị hạn chế
    mfa_setup_required: bool = False
    permissions: list[str]


class TokenOut(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 — tên loại token, không phải mật khẩu
    expires_in: int
    user: MeOut


class MfaRequiredOut(ApiModel):
    mfa_required: Literal[True] = True
    mfa_token: str


class MfaVerifyIn(ApiModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class MfaSetupOut(ApiModel):
    secret: str
    otpauth_uri: str


class CodeIn(ApiModel):
    code: str = Field(min_length=6, max_length=8)


class PasswordChangeIn(ApiModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


async def _grants(s: AsyncSession, user_id: uuid.UUID) -> list[Grant]:
    rows = (await s.scalars(select(RoleGrant).where(RoleGrant.user_id == user_id))).all()
    return [
        Grant(Role(g.role), "site" if g.scope_type == "site" else "org", g.scope_id) for g in rows
    ]


def mfa_setup_required(required_roles: list[str], user: AppUser, grants: list[Grant]) -> bool:
    """Vai trò của người dùng thuộc chính sách bắt buộc MFA mà tài khoản chưa bật."""
    return not user.mfa_enabled and any(g.role.value in required_roles for g in grants)


def session_restrictions(
    required_roles: list[str], user: AppUser, grants: list[Grant]
) -> list[str]:
    out = []
    if user.must_change_password:
        out.append("pwd")
    if mfa_setup_required(required_roles, user, grants):
        out.append("mfa")
    return out


def _me(
    user: AppUser, org: Organization, grants: list[Grant], settings_roles: list[str] | None = None
) -> MeOut:
    from argus_api.security.authz import ROLE_PERMS

    settings_roles = settings_roles or []
    perms = sorted({p.value for g in grants for p in ROLE_PERMS[g.role]})
    return MeOut(
        id=user.id,
        org_id=org.id,
        org_code=org.code,
        org_name=org.name,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        grants=[
            GrantOut(role=g.role, scope_type=g.scope_type, scope_id=g.scope_id) for g in grants
        ],
        mfa_enabled=user.mfa_enabled,
        must_change_password=user.must_change_password,
        mfa_setup_required=mfa_setup_required(settings_roles, user, grants),
        permissions=perms,
    )


def _set_cookie(c: Container, response: Response, raw: str) -> None:
    response.set_cookie(
        COOKIE,
        raw,
        max_age=c.settings.refresh_token_ttl_s,
        httponly=True,
        secure=c.settings.cookie_secure,
        samesite="strict",
        path=COOKIE_PATH,
    )


async def _issue_session(
    c: Container,
    s: AsyncSession,
    user: AppUser,
    org: Organization,
    grants: list[Grant],
    request: Request,
    response: Response,
    *,
    mfa: bool,
    family_id: uuid.UUID | None = None,
    replaces: RefreshToken | None = None,
) -> TokenOut:
    raw, digest = new_refresh_token()
    now = utcnow()
    family = family_id or uuid.uuid4()
    new_row = RefreshToken(
        id=uuid7(),
        org_id=org.id,
        user_id=user.id,
        family_id=family,
        token_hash=digest,
        issued_at=now,
        expires_at=now + timedelta(seconds=c.settings.refresh_token_ttl_s),
        user_agent=(request.headers.get("user-agent") or "")[:300],
        ip=client_ip(request),
    )
    s.add(new_row)
    if replaces is not None:
        replaces.revoked_at = now
        replaces.replaced_by_id = new_row.id
    user.last_login_at = now
    _set_cookie(c, response, raw)
    access = c.tokens.issue_access(
        user_id=user.id,
        org_id=org.id,
        username=user.username,
        grants=[g.to_claim() for g in grants],
        family_id=family,
        mfa=mfa,
        restrictions=session_restrictions(c.settings.mfa_required_roles, user, grants),
    )
    return TokenOut(
        access_token=access,
        expires_in=c.settings.access_token_ttl_s,
        user=_me(user, org, grants, c.settings.mfa_required_roles),
    )


async def _audit_sys(
    c: Container,
    s: AsyncSession,
    org_id: uuid.UUID,
    actor: str,
    action: str,
    ip: str | None,
    **data: object,
) -> None:
    await c.audit.append(
        s, org_id=org_id, actor_type="user", actor_id=actor, action=action, data=dict(data), ip=ip
    )


@router.post("/login", response_model=TokenOut | MfaRequiredOut)
async def login(
    body: LoginIn, request: Request, response: Response, c: Container = Depends(get_container)
) -> TokenOut | MfaRequiredOut:
    ip = client_ip(request) or "unknown"
    org_code, username = body.org_code.strip().upper(), body.username.strip().lower()
    allowed, _ = await c.limiter.hit(
        "login",
        f"{ip}|{org_code}|{username}",
        limit=c.settings.login_rate_limit,
        window_s=LOGIN_WINDOW_S,
    )
    if not allowed:
        raise TooManyRequests("Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau 15 phút.")
    # Quan trọng: lỗi được "hoãn" tới SAU khi giao dịch commit — nếu raise bên trong khối
    # session thì giao dịch rollback và bộ đếm khóa lũy tiến/nhật ký sẽ mất (lỗ hổng chống dò mật khẩu).
    error: AppError | None = None
    result: TokenOut | MfaRequiredOut | None = None
    async with c.db.session(owner=True) as s:  # tra cứu trước khi biết tổ chức → tài khoản owner
        org = await s.scalar(select(Organization).where(Organization.code == org_code))
        user = (
            await s.scalar(
                select(AppUser).where(AppUser.org_id == org.id, AppUser.username == username)
            )
            if org
            else None
        )
        now = utcnow()
        if user is not None and user.locked_until and user.locked_until > now:
            await _audit_sys(c, s, user.org_id, str(user.id), "auth.login_blocked", ip)
            error = Unauthorized(
                "Tài khoản đang tạm khóa do đăng nhập sai nhiều lần. Vui lòng thử lại sau."
            )
        elif not (
            c.passwords.verify(user.password_hash if user else None, body.password)
            and user is not None
            and org is not None
            and user.is_active
        ):
            if user is not None and org is not None:
                user.failed_logins += 1
                over = user.failed_logins - c.settings.lockout_threshold
                if over >= 0:  # khóa lũy tiến: 1, 2, 4, 8… phút (tối đa 24 giờ)
                    user.locked_until = now + timedelta(minutes=min(2**over, 1440))
                await _audit_sys(
                    c, s, org.id, str(user.id), "auth.login_failed", ip, attempts=user.failed_logins
                )
            error = Unauthorized("Sai mã tổ chức, tên đăng nhập hoặc mật khẩu")
        elif (
            user is None or org is None
        ):  # không thể xảy ra (đã loại ở trên) — kiểm tra tường minh, không dùng assert
            error = Unauthorized("Sai mã tổ chức, tên đăng nhập hoặc mật khẩu")
        else:
            user.failed_logins = 0
            user.locked_until = None
            if c.passwords.needs_rehash(user.password_hash):
                user.password_hash = c.passwords.hash(body.password)
            grants = await _grants(s, user.id)
            if user.mfa_enabled:
                await _audit_sys(c, s, org.id, str(user.id), "auth.password_ok_mfa_pending", ip)
                result = MfaRequiredOut(
                    mfa_token=c.tokens.issue_mfa(user_id=user.id, org_id=org.id)
                )
            else:
                result = await _issue_session(c, s, user, org, grants, request, response, mfa=False)
                await _audit_sys(c, s, org.id, str(user.id), "auth.login", ip, mfa=False)
    if error is not None:
        raise error
    if result is None:
        raise Unauthorized("Không thể đăng nhập")
    return result


@router.post("/mfa/verify", response_model=TokenOut)
async def mfa_verify(
    body: MfaVerifyIn, request: Request, response: Response, c: Container = Depends(get_container)
) -> TokenOut:
    claims = c.tokens.decode(body.mfa_token, "mfa")
    user_id, org_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["org"])
    allowed, _ = await c.limiter.hit("mfa", str(user_id), limit=6, window_s=300)
    if not allowed:
        raise TooManyRequests("Nhập sai mã quá nhiều lần")
    failed = False
    async with c.db.session(owner=True) as s:
        user = await s.get(AppUser, user_id)
        org = await s.get(Organization, org_id)
        if user is None or org is None or not user.is_active or not user.mfa_secret_enc:
            raise Unauthorized("Phiên xác thực không hợp lệ")
        secret = await c.keyring.decrypt_str(
            s,
            org.id,
            DataClass.MFA,
            user.mfa_secret_enc,
            aad_for("app_user", "mfa_secret", user.id),
        )
        if not totp.verify(secret, body.code):
            await _audit_sys(c, s, org.id, str(user.id), "auth.mfa_failed", client_ip(request))
            failed = True  # báo lỗi SAU commit để nhật ký thất bại được lưu
        else:
            grants = await _grants(s, user.id)
            out = await _issue_session(c, s, user, org, grants, request, response, mfa=True)
            await _audit_sys(c, s, org.id, str(user.id), "auth.login", client_ip(request), mfa=True)
    if failed:
        raise Unauthorized("Mã xác thực không đúng")
    return out


@router.post("/refresh", response_model=TokenOut)
async def refresh(
    request: Request, response: Response, c: Container = Depends(get_container)
) -> TokenOut:
    raw = request.cookies.get(COOKIE)
    if not raw:
        raise Unauthorized("Không có phiên đăng nhập")
    reused = False
    rescue_from: uuid.UUID | None = None
    ua = (request.headers.get("user-agent") or "")[:300]
    async with c.db.session(owner=True) as s:
        row = await s.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)).with_for_update()
        )
        now = utcnow()
        if row is None:
            raise Unauthorized("Phiên đăng nhập không hợp lệ")
        if row.revoked_at is not None:
            successor = (
                await s.get(RefreshToken, row.replaced_by_id, with_for_update=True)
                if row.replaced_by_id
                else None
            )
            benign_race = (
                successor is not None
                and successor.revoked_at is None
                and now - row.revoked_at <= timedelta(seconds=c.settings.refresh_reuse_grace_s)
                and (row.user_agent or "") == ua
            )
            if benign_race and successor is not None:
                # Phản hồi lần xoay trước bị mất (tải lại trang giữa chừng): cùng trình duyệt, token kế
                # nhiệm chưa từng được dùng ⇒ tiếp tục chuỗi từ token kế nhiệm thay vì thu hồi cả họ.
                rescue_from = successor.id
                await _audit_sys(
                    c,
                    s,
                    row.org_id,
                    str(row.user_id),
                    "auth.refresh_race_recovered",
                    client_ip(request),
                )
            else:
                # Token đã bị thay thế mà vẫn được dùng lại ⇒ nghi bị đánh cắp ⇒ thu hồi cả họ token.
                # Lưu thay đổi TRƯỚC rồi mới báo lỗi (raise trong khối session sẽ rollback việc thu hồi).
                await s.execute(
                    update(RefreshToken)
                    .where(
                        RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None)
                    )
                    .values(revoked_at=now)
                )
                await _audit_sys(
                    c,
                    s,
                    row.org_id,
                    str(row.user_id),
                    "auth.refresh_reuse_detected",
                    client_ip(request),
                )
                reused = True
    if reused:
        raise Unauthorized("Phiên đăng nhập đã bị thu hồi vì lý do bảo mật")
    async with c.db.session(owner=True) as s:
        where = (
            RefreshToken.id == rescue_from
            if rescue_from is not None
            else RefreshToken.token_hash == hash_token(raw)
        )
        row = await s.scalar(select(RefreshToken).where(where).with_for_update())
        now = utcnow()
        if row is None or row.revoked_at is not None:
            raise Unauthorized("Phiên đăng nhập không hợp lệ")
        if row.expires_at <= now:
            raise Unauthorized("Phiên đăng nhập đã hết hạn")
        user = await s.get(AppUser, row.user_id)
        org = await s.get(Organization, row.org_id)
        if user is None or org is None or not user.is_active:
            raise Unauthorized("Tài khoản không còn hiệu lực")
        grants = await _grants(s, user.id)
        return await _issue_session(
            c,
            s,
            user,
            org,
            grants,
            request,
            response,
            mfa=user.mfa_enabled,
            family_id=row.family_id,
            replaces=row,
        )


@router.post("/logout", status_code=204)
async def logout(
    request: Request, response: Response, c: Container = Depends(get_container)
) -> Response:
    raw = request.cookies.get(COOKIE)
    if raw:
        async with c.db.session(owner=True) as s:
            row = await s.scalar(
                select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw))
            )
            if row is not None:
                await s.execute(
                    update(RefreshToken)
                    .where(
                        RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None)
                    )
                    .values(revoked_at=utcnow())
                )
                await _audit_sys(
                    c, s, row.org_id, str(row.user_id), "auth.logout", client_ip(request)
                )
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
async def me(p: Principal = Depends(current_user), c: Container = Depends(get_container)) -> MeOut:
    async with c.db.session(p.org_id) as s:
        user = await s.get(AppUser, p.user_id)
        org = await s.get(Organization, p.org_id)
        if user is None or org is None:
            raise Unauthorized("Tài khoản không tồn tại")
        return _me(user, org, await _grants(s, user.id), c.settings.mfa_required_roles)


@router.post("/mfa/setup", response_model=MfaSetupOut)
async def mfa_setup(
    p: Principal = Depends(current_user), c: Container = Depends(get_container)
) -> MfaSetupOut:
    async with c.db.session(p.org_id) as s:
        user = await s.get(AppUser, p.user_id)
        org = await s.get(Organization, p.org_id)
        if user is None or org is None:
            raise Unauthorized("Tài khoản không tồn tại")
        if user.mfa_enabled:
            raise Forbidden("Xác thực 2 lớp đã được bật; liên hệ quản trị để đặt lại")
        secret = totp.new_secret()
        user.mfa_secret_enc = await c.keyring.encrypt_str(
            s, org.id, DataClass.MFA, secret, aad_for("app_user", "mfa_secret", user.id)
        )
        return MfaSetupOut(
            secret=secret, otpauth_uri=totp.provisioning_uri(secret, f"{user.username}@{org.code}")
        )


@router.post("/mfa/enable", status_code=204)
async def mfa_enable(
    body: CodeIn, p: Principal = Depends(current_user), c: Container = Depends(get_container)
) -> None:
    async with c.db.session(p.org_id) as s:
        user = await s.get(AppUser, p.user_id)
        if user is None or not user.mfa_secret_enc:
            raise Unprocessable("Chưa khởi tạo xác thực 2 lớp")
        secret = await c.keyring.decrypt_str(
            s,
            p.org_id,
            DataClass.MFA,
            user.mfa_secret_enc,
            aad_for("app_user", "mfa_secret", user.id),
        )
        if not totp.verify(secret, body.code):
            raise Unprocessable("Mã xác thực không đúng")
        user.mfa_enabled = True
        await c.audit.append(
            s,
            org_id=p.org_id,
            actor_type="user",
            actor_id=p.actor_id,
            action="auth.mfa_enabled",
            ip=p.ip,
        )


@router.post("/password", status_code=204)
async def change_password(
    body: PasswordChangeIn,
    p: Principal = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    async with c.db.session(p.org_id) as s:
        user = await s.get(AppUser, p.user_id)
        if user is None or not c.passwords.verify(user.password_hash, body.current_password):
            raise Unauthorized("Mật khẩu hiện tại không đúng")
        errors = c.passwords.policy_errors(body.new_password, user.username)
        if errors:
            raise Unprocessable("; ".join(errors))
        user.password_hash = c.passwords.hash(body.new_password)
        user.password_changed_at = utcnow()
        user.must_change_password = False
        # Thu hồi mọi phiên khác — chỉ giữ phiên hiện tại
        await s.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.family_id != (p.family_id or uuid.uuid4()),
            )
            .values(revoked_at=utcnow())
        )
        await c.audit.append(
            s,
            org_id=p.org_id,
            actor_type="user",
            actor_id=p.actor_id,
            action="auth.password_changed",
            ip=p.ip,
        )
