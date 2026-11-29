"""JWT ngắn hạn (access 15', MFA 5', media 2') + refresh token ngẫu nhiên lưu dạng băm."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt

from argus_api.errors import Unauthorized

TokenType = Literal["access", "mfa", "media", "candidate"]
ISSUER = "argus-core"


class TokenService:
    def __init__(self, secret: str, *, access_ttl_s: int, mfa_ttl_s: int, media_ttl_s: int) -> None:
        if len(secret) < 32:
            raise ValueError("JWT secret phải dài ≥ 32 ký tự")
        self._secret = secret
        self._ttl = {
            "access": access_ttl_s,
            "mfa": mfa_ttl_s,
            "media": media_ttl_s,
            "candidate": 3600,
        }

    def _issue(self, typ: TokenType, claims: dict[str, Any], ttl_s: int | None = None) -> str:
        now = datetime.now(UTC)
        payload = {
            **claims,
            "typ": typ,
            "iss": ISSUER,
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()) - 5,
            "exp": int((now + timedelta(seconds=ttl_s or self._ttl[typ])).timestamp()),
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(payload, self._secret, algorithm="HS256")

    def issue_access(
        self,
        *,
        user_id: uuid.UUID,
        org_id: uuid.UUID,
        username: str,
        grants: list[dict[str, Any]],
        family_id: uuid.UUID,
        mfa: bool,
        restrictions: list[str] | None = None,
    ) -> str:
        claims: dict[str, Any] = {
            "sub": str(user_id),
            "org": str(org_id),
            "usr": username,
            "grants": grants,
            "fam": str(family_id),
            "amr": ["pwd", "otp"] if mfa else ["pwd"],
        }
        if restrictions:  # "pwd": phải đổi mật khẩu tạm; "mfa": vai trò bắt buộc MFA nhưng chưa bật
            claims["rst"] = restrictions
        return self._issue("access", claims)

    def issue_mfa(self, *, user_id: uuid.UUID, org_id: uuid.UUID) -> str:
        return self._issue("mfa", {"sub": str(user_id), "org": str(org_id)})

    def issue_media(
        self, *, user_id: uuid.UUID, org_id: uuid.UUID, paths: list[str], action: str = "read"
    ) -> str:
        return self._issue(
            "media", {"sub": str(user_id), "org": str(org_id), "paths": paths, "act": action}
        )

    def decode(self, token: str, expected: TokenType) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "typ"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise Unauthorized("Phiên đăng nhập đã hết hạn") from exc
        except jwt.PyJWTError as exc:
            raise Unauthorized("Token không hợp lệ") from exc
        if claims.get("typ") != expected:
            raise Unauthorized("Sai loại token")
        return claims


def new_refresh_token() -> tuple[str, bytes]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> bytes:
    return hashlib.sha256(raw.encode("utf-8")).digest()


def new_api_key(prefix: str = "ak") -> tuple[str, str, bytes]:
    """Khóa API cho thiết bị biên: trả về (khóa đầy đủ, tiền tố hiển thị, băm để lưu)."""
    secret = secrets.token_urlsafe(32)
    key = f"{prefix}_{secret}"
    return key, key[:10], hash_token(key)


def new_activation_code() -> tuple[str, bytes]:
    """Mã kích hoạt Edge dạng XXXX-XXXX-XXXX (dễ đọc qua điện thoại), dùng một lần."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
    return raw, hash_token(raw)
