"""Cấu hình Core — đọc từ biến môi trường tiền tố ARGUS_ (và file .env).

Bí mật dùng SecretStr để không bao giờ lộ ra log/repr. Ở môi trường prod, thiếu khóa là lỗi
khởi động (fail fast) thay vì âm thầm dùng giá trị mặc định (khắc phục S6 của v1).
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Literal

import structlog
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = structlog.get_logger(__name__)

_DEV_KEK_SEED = b"argus-dev-only-kek--never-use-in-production"
#: Vai trò có quyền quyết định/quản trị — production bắt buộc MFA nếu không cấu hình khác
PRIVILEGED_ROLES = ("ORG_ADMIN", "EXAM_COORDINATOR", "CHIEF_PROCTOR", "REVIEWER", "AUDITOR")
_DEV_SIGNING_SEED = b"argus-dev-only-signing--never-use-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARGUS_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: Literal["dev", "test", "prod"] = "dev"
    app_name: str = "ARGUS Exam Integrity Platform"
    version: str = "2.0.0-dev"

    # ── CSDL: owner (migration, tra cứu hệ thống) và app (RLS áp dụng) ──
    database_url: str = "postgresql+asyncpg://argus_owner:argus_owner_dev@127.0.0.1:5432/argus"
    database_app_url: str = "postgresql+asyncpg://argus_app:argus_app_dev@127.0.0.1:5432/argus"
    db_pool_size: int = 10
    #: Số worker uvicorn (đặt tự động bởi `argus serve --workers`) — để kiểm tra tổng pool so với max_connections
    workers: int = 1
    db_echo: bool = False

    valkey_url: str = "redis://:argus_valkey_dev@127.0.0.1:6379/0"
    nats_url: str = "nats://core:argus_nats_dev@127.0.0.1:4222"
    nats_enabled: bool = True

    # ── Object storage ──
    s3_endpoint: str = "http://127.0.0.1:8333"
    s3_public_endpoint: str | None = None
    s3_access_key: SecretStr = SecretStr("argus_dev_access")
    s3_secret_key: SecretStr = SecretStr("argus_dev_secret_change_me")
    s3_bucket: str = "argus-evidence"
    s3_region: str = "us-east-1"
    s3_url_ttl_s: int = 300

    # ── Khóa ──
    jwt_secret: SecretStr = SecretStr("dev-insecure-jwt-secret-change-me-0123456789abcdef")
    kek_b64: SecretStr | None = None
    signing_key_b64: SecretStr | None = None

    # ── Phiên đăng nhập ──
    access_token_ttl_s: int = 900
    refresh_token_ttl_s: int = 7 * 24 * 3600
    #: Ân hạn cho tranh chấp làm mới (phản hồi bị mất khi tải lại trang): cùng trình duyệt, kế nhiệm chưa dùng
    refresh_reuse_grace_s: int = 20
    mfa_token_ttl_s: int = 300
    cookie_secure: bool = False
    lockout_threshold: int = 5
    #: Vai trò BẮT BUỘC bật xác thực hai lớp (ASVS L2). Chưa bật ⇒ phiên bị hạn chế chỉ được cài MFA.
    #: Dev/test mặc định rỗng cho dễ trình diễn; production mặc định các vai trò đặc quyền (xem validator).
    mfa_required_roles: list[str] = []
    login_rate_limit: int = 10  # số lần thử / 15 phút / (IP + tài khoản)
    edge_activation_rate_limit: int = 10  # số lần thử kích hoạt Edge / 15 phút / IP

    # ── mTLS Edge↔Core (P6.2) ──
    #: off: chỉ khóa API · optional: có chứng chỉ thì phải khớp · required: bắt buộc chứng chỉ (prod mặc định)
    edge_mtls: Literal["off", "optional", "required"] = "off"
    pki_dir: Path = Path("var/pki")
    edge_cert_days: int = 365
    #: Reverse proxy tin cậy (IP/CIDR của KẾT NỐI TRỰC TIẾP tới Core): chỉ từ đây mới tin X-Forwarded-For/Proto
    #: và header dấu vân tay mTLS. Production: chỉ IP của Caddy — KHÔNG thêm dải mạng của Edge/người dùng.
    trusted_proxies: list[str] = ["127.0.0.1/32", "::1/128"]
    mtls_fingerprint_header: str = "x-client-cert-sha256"
    rate_limit_fail_open: bool = True
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536

    # ── Web / media ──
    cors_origins: list[str] = ["http://localhost:3000"]
    public_base_url: str = "http://localhost:3000"
    media_whep_base: str = "http://127.0.0.1:8889"
    media_rtsp_base: str = "rtsp://127.0.0.1:8554"
    media_token_ttl_s: int = 120
    #: Bí mật chung với MediaMTX: hook xác thực chỉ nhận lời gọi có ?k=<bí mật> (authHTTPAddress của
    #: MediaMTX). Bỏ trống ⇒ không kiểm (chỉ cho môi trường dev); production bắt buộc (xem kiểm tra cấu hình).
    media_hook_secret: SecretStr | None = None
    live_access_before_min: int = 30
    live_access_after_min: int = 15

    models_dir: Path = Path("models")

    @model_validator(mode="before")
    @classmethod
    def _empty_as_none(cls, data: object) -> object:
        """Biến môi trường để trống (vd `ARGUS_KEK_B64=`) được hiểu là chưa đặt."""
        if isinstance(data, dict):
            for k in ("kek_b64", "signing_key_b64"):
                if data.get(k) in ("", None):
                    data.pop(k, None)
        return data

    @model_validator(mode="after")
    def _prod_requires_keys(self) -> Settings:
        if self.env == "prod":
            missing = [
                n
                for n, v in (
                    ("ARGUS_KEK_B64", self.kek_b64),
                    ("ARGUS_SIGNING_KEY_B64", self.signing_key_b64),
                )
                if v is None
            ]
            if missing or "dev-insecure" in self.jwt_secret.get_secret_value():
                raise ValueError(
                    f"Thiếu khóa bắt buộc cho production: {missing or ['ARGUS_JWT_SECRET']}"
                )
            if not self.cookie_secure:
                raise ValueError("Production bắt buộc ARGUS_COOKIE_SECURE=true")
            if "mfa_required_roles" not in self.model_fields_set:
                self.mfa_required_roles = list(PRIVILEGED_ROLES)
            if "edge_mtls" not in self.model_fields_set:
                self.edge_mtls = "required"
            if (
                self.media_hook_secret is None
                or len(self.media_hook_secret.get_secret_value()) < 24
            ):
                raise ValueError(
                    "Production bắt buộc ARGUS_MEDIA_HOOK_SECRET (≥ 24 ký tự) cho hook MediaMTX"
                )
            # Mật khẩu mặc định của môi trường dev không bao giờ được chạy trên production
            dev_defaults = (
                "argus_owner_dev",
                "argus_app_dev",
                "argus_valkey_dev",
                "argus_nats_dev",
            )
            urls = (self.database_url, self.database_app_url, self.valkey_url, self.nats_url)
            s3 = (self.s3_access_key.get_secret_value(), self.s3_secret_key.get_secret_value())
            if any(d in u for d in dev_defaults for u in urls) or "argus_dev_" in "".join(s3):
                raise ValueError(
                    "Production đang dùng mật khẩu mặc định của môi trường dev (CSDL/Valkey/NATS/S3)"
                )
        return self

    # ── Truy xuất khóa nhị phân ──
    def kek(self) -> bytes:
        if self.kek_b64 is not None:
            key = base64.b64decode(self.kek_b64.get_secret_value())
            if len(key) != 32:
                raise ValueError("ARGUS_KEK_B64 phải là 32 byte (AES-256)")
            return key
        log.warning(
            "dev_kek_in_use", detail="Đang dùng KEK phát triển — KHÔNG dùng cho dữ liệu thật"
        )
        return hashlib.sha256(_DEV_KEK_SEED).digest()

    def signing_seed(self) -> bytes:
        if self.signing_key_b64 is not None:
            seed = base64.b64decode(self.signing_key_b64.get_secret_value())
            if len(seed) != 32:
                raise ValueError("ARGUS_SIGNING_KEY_B64 phải là 32 byte (Ed25519 seed)")
            return seed
        return hashlib.sha256(_DEV_SIGNING_SEED).digest()


@lru_cache
def get_settings() -> Settings:
    return Settings()
