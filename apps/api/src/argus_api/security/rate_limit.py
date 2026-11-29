"""Giới hạn tần suất (fixed window) dùng Valkey — chống dò mật khẩu và lạm dụng API."""

from __future__ import annotations

import contextlib
import time

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

log = structlog.get_logger(__name__)


class RateLimiter:
    def __init__(self, client: Redis | None, *, fail_open: bool = True) -> None:
        self._r = client
        self._fail_open = fail_open
        self._local: dict[str, tuple[int, float]] = {}  # dự phòng khi Valkey không sẵn sàng

    async def hit(self, bucket: str, key: str, *, limit: int, window_s: int) -> tuple[bool, int]:
        """Ghi nhận một lần gọi; trả về (được phép?, số lần còn lại)."""
        window = int(time.time() // window_s)
        rkey = f"rl:{bucket}:{key}:{window}"
        if self._r is not None:
            try:
                async with self._r.pipeline(transaction=True) as pipe:
                    pipe.incr(rkey)
                    pipe.expire(rkey, window_s + 5)
                    count, _ = await pipe.execute()
                count = int(count)
                return count <= limit, max(0, limit - count)
            except RedisError as exc:
                log.warning("rate_limit_backend_down", error=str(exc))
                if not self._fail_open:
                    return False, 0
        # Dự phòng trong bộ nhớ tiến trình
        count, expires = self._local.get(rkey, (0, time.monotonic() + window_s))
        if time.monotonic() > expires:
            count, expires = 0, time.monotonic() + window_s
        count += 1
        self._local[rkey] = (count, expires)
        return count <= limit, max(0, limit - count)

    async def reset(self, bucket: str, key: str, window_s: int) -> None:
        window = int(time.time() // window_s)
        rkey = f"rl:{bucket}:{key}:{window}"
        self._local.pop(rkey, None)
        if self._r is not None:
            with contextlib.suppress(RedisError):
                await self._r.delete(rkey)
