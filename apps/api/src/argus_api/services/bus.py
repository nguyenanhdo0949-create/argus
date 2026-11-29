"""Event bus nội bộ Core trên NATS (ADR-007).

- `argus.rt.<org>.…`      : thông điệp realtime (không bền) → WebSocket gateway đẩy cho trình duyệt.
- `argus.domain.<org>.…`  : sự kiện miền bền vững (JetStream, đi qua outbox) → worker xử lý.

Nếu NATS tạm thời không có, API vẫn chạy: realtime rơi về phát trong-tiến-trình, sự kiện miền
nằm chờ trong bảng outbox và được relay khi NATS trở lại (không mất dữ liệu). Khởi động KHÔNG chờ
NATS quá `connect_wait_s`: việc kết nối tiếp tục chạy nền và tự nối khi NATS sẵn sàng.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

import nats
import orjson
import structlog
from nats.aio.client import Client as NatsClient
from nats.aio.msg import Msg
from nats.js.api import RetentionPolicy, StreamConfig

log = structlog.get_logger(__name__)
Handler = Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]
DOMAIN_STREAM = "ARGUS_DOMAIN"


class Bus:
    def __init__(self, url: str, enabled: bool = True, connect_wait_s: float = 5.0) -> None:
        self._url = url
        self._enabled = enabled
        self._connect_wait_s = connect_wait_s
        self._connecting: asyncio.Task[None] | None = None
        self._nc: NatsClient | None = None
        self._local: dict[str, list[Handler]] = defaultdict(list)
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def connected(self) -> bool:
        return self._nc is not None and self._nc.is_connected

    async def connect(self) -> None:
        """Nối NATS nhưng không giữ khởi động quá `connect_wait_s`.

        nats-py với `max_reconnect_attempts=-1` thử lại MÃI ngay từ lần nối đầu ⇒ trước đây Core treo
        vô hạn khi NATS chưa chạy (CI e2e phát hiện). Giờ việc nối chạy nền; hết thời gian chờ thì API
        vẫn phục vụ (realtime trong tiến trình) và tự chuyển sang NATS khi kết nối được."""
        if not self._enabled:
            return
        self._connecting = asyncio.create_task(self._connect(), name="nats-connect")
        done, _ = await asyncio.wait({self._connecting}, timeout=self._connect_wait_s)
        if not done:
            log.warning(
                "nats_unavailable",
                error=f"chưa nối được sau {self._connect_wait_s:g} s",
                detail="API vẫn chạy; realtime trong tiến trình, tự nối NATS khi sẵn sàng",
            )

    async def _connect(self) -> None:
        try:
            nc = await nats.connect(
                self._url,
                name="argus-core",
                max_reconnect_attempts=-1,
                reconnect_time_wait=2,
                connect_timeout=3,
                error_cb=self._on_error,
            )
            js = nc.jetstream()
            try:
                await js.add_stream(
                    StreamConfig(
                        name=DOMAIN_STREAM,
                        subjects=["argus.domain.>"],
                        retention=RetentionPolicy.LIMITS,
                        max_age=7 * 24 * 3600,
                        duplicate_window=120,
                    )
                )
            except Exception as exc:  # stream đã tồn tại với cấu hình tương thích
                log.debug("stream_exists", detail=str(exc))
            self._nc = nc
            log.info("nats_connected", url=self._url.split("@")[-1])
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("nats_unavailable", error=str(exc))
            self._nc = None

    async def _on_error(self, exc: Exception) -> None:
        log.warning("nats_error", error=str(exc))

    async def publish_rt(self, subject: str, payload: dict[str, Any]) -> None:
        """Realtime: gửi best-effort, không bao giờ làm hỏng giao dịch nghiệp vụ."""
        data = orjson.dumps(payload, default=str)
        if self.connected and self._nc is not None:
            try:
                await self._nc.publish(subject, data)
            except Exception as exc:
                log.warning("publish_rt_failed", subject=subject, error=str(exc))
        # Người đăng ký lúc NATS chưa có (trong tiến trình) vẫn nhận — kể cả sau khi NATS nối lại.
        # Không trùng: mỗi người đăng ký chỉ ở MỘT nơi (NATS hoặc danh sách trong tiến trình).
        await self._dispatch_local(subject, payload)

    async def publish_domain(self, subject: str, payload: dict[str, Any], msg_id: str) -> bool:
        if not (self.connected and self._nc is not None):
            return False
        js = self._nc.jetstream()
        await js.publish(
            subject, orjson.dumps(payload, default=str), headers={"Nats-Msg-Id": msg_id}
        )
        return True

    async def subscribe(self, subject: str, handler: Handler) -> Callable[[], Awaitable[None]]:
        """Đăng ký nhận thông điệp; trả về hàm hủy đăng ký."""
        if self.connected and self._nc is not None:

            async def _cb(msg: Msg) -> None:
                try:
                    await handler(msg.subject, orjson.loads(msg.data))
                except Exception as exc:
                    log.warning("handler_failed", subject=msg.subject, error=str(exc))

            sub = await self._nc.subscribe(subject, cb=_cb)

            async def _unsub() -> None:
                with contextlib.suppress(Exception):
                    await sub.unsubscribe()

            return _unsub

        self._local[subject].append(handler)

        async def _unsub_local() -> None:
            if handler in self._local[subject]:
                self._local[subject].remove(handler)

        return _unsub_local

    async def _dispatch_local(self, subject: str, payload: dict[str, Any]) -> None:
        for pattern, handlers in list(self._local.items()):
            if _match(pattern, subject):
                for h in list(handlers):
                    # Giữ tham chiếu tới task để không bị bộ thu gom rác hủy giữa chừng
                    task = asyncio.create_task(h(subject, payload))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        if self._connecting is not None and not self._connecting.done():
            self._connecting.cancel()  # đang thử nối NATS (chưa có) ⇒ dừng vòng thử lại
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._connecting
        self._connecting = None
        if self._nc is not None:
            with contextlib.suppress(Exception):
                await self._nc.drain()
            self._nc = None


def _match(pattern: str, subject: str) -> bool:
    """So khớp wildcard kiểu NATS: `*` một token, `>` phần còn lại."""
    p, s = pattern.split("."), subject.split(".")
    for i, tok in enumerate(p):
        if tok == ">":
            return len(s) > i
        if i >= len(s) or (tok != "*" and tok != s[i]):
            return False
    return len(p) == len(s)


def rt_subject(org_id: object, kind: str, ident: object | None = None) -> str:
    return f"argus.rt.{org_id}.{kind}" + (f".{ident}" if ident is not None else "")
