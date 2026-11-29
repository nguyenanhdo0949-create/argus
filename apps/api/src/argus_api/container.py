"""Bộ chứa dịch vụ (composition root) — khởi tạo một lần khi ứng dụng chạy."""

from __future__ import annotations

from dataclasses import dataclass

import structlog
from redis.asyncio import Redis

from argus_api.audit import AuditLog
from argus_api.db import Database
from argus_api.security.crypto import KeyRing
from argus_api.security.edge_ca import EdgeCA
from argus_api.security.passwords import PasswordService
from argus_api.security.rate_limit import RateLimiter
from argus_api.security.signing import Signer
from argus_api.security.tokens import TokenService
from argus_api.services.bus import Bus
from argus_api.services.face import FaceEngine
from argus_api.services.storage import Storage
from argus_api.settings import Settings

log = structlog.get_logger(__name__)


@dataclass
class Container:
    settings: Settings
    db: Database
    keyring: KeyRing
    passwords: PasswordService
    tokens: TokenService
    signer: Signer
    audit: AuditLog
    limiter: RateLimiter
    storage: Storage
    bus: Bus
    face: FaceEngine
    redis: Redis | None
    _edge_ca: EdgeCA | None = None

    @property
    def edge_ca(self) -> EdgeCA:
        """CA cấp chứng chỉ Edge — nạp lười; prod không tự tạo (phải `argus keys edge-ca-init`)."""
        if self._edge_ca is None:
            s = self.settings
            self._edge_ca = EdgeCA.load_or_create(s.pki_dir, s.kek(), allow_create=s.env != "prod")
        return self._edge_ca

    @classmethod
    def build(cls, settings: Settings) -> Container:
        redis: Redis | None
        try:
            redis = Redis.from_url(settings.valkey_url, socket_connect_timeout=2, socket_timeout=2)
        except Exception as exc:  # cấu hình URL sai
            log.warning("valkey_config_invalid", error=str(exc))
            redis = None
        return cls(
            settings=settings,
            db=Database(settings),
            keyring=KeyRing(settings.kek()),
            passwords=PasswordService(settings.argon2_time_cost, settings.argon2_memory_kib),
            tokens=TokenService(
                settings.jwt_secret.get_secret_value(),
                access_ttl_s=settings.access_token_ttl_s,
                mfa_ttl_s=settings.mfa_token_ttl_s,
                media_ttl_s=settings.media_token_ttl_s,
            ),
            signer=Signer(settings.signing_seed()),
            audit=AuditLog(),
            limiter=RateLimiter(redis, fail_open=settings.rate_limit_fail_open),
            storage=Storage(settings),
            bus=Bus(settings.nats_url, enabled=settings.nats_enabled),
            face=FaceEngine(settings.models_dir),
            redis=redis,
        )

    async def start(self) -> None:
        await self.bus.connect()
        await self.storage.ensure_bucket()

    async def stop(self) -> None:
        await self.bus.close()
        if self.redis is not None:
            await self.redis.aclose()
        await self.db.dispose()
