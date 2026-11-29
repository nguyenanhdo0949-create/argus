"""Bus NATS: Core không treo khởi động khi NATS vắng (CI e2e phát hiện), realtime vẫn chạy trong tiến trình, tắt êm."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from argus_api.services.bus import Bus

DOWN = "nats://127.0.0.1:1"  # cổng 1: không có máy chủ NATS


async def test_connect_does_not_block_when_nats_is_down() -> None:
    bus = Bus(DOWN, connect_wait_s=0.5)
    t0 = time.monotonic()
    await bus.connect()
    assert time.monotonic() - t0 < 3  # trước đây: chờ vô hạn
    assert not bus.connected

    got: list[tuple[str, dict[str, Any]]] = []

    async def handler(subject: str, payload: dict[str, Any]) -> None:
        got.append((subject, payload))

    unsub = await bus.subscribe("argus.rt.org1.*", handler)
    await bus.publish_rt("argus.rt.org1.room", {"x": 1})
    await bus.publish_rt("argus.rt.org2.room", {"x": 2})  # tổ chức khác: không nhận
    await asyncio.sleep(0.05)
    assert got == [("argus.rt.org1.room", {"x": 1})]
    await unsub()

    t0 = time.monotonic()
    await bus.close()  # hủy vòng thử nối lại đang chạy nền
    assert time.monotonic() - t0 < 3
    assert not bus.connected


async def test_disabled_bus_never_tries() -> None:
    bus = Bus(DOWN, enabled=False, connect_wait_s=0.5)
    t0 = time.monotonic()
    await bus.connect()
    assert time.monotonic() - t0 < 0.1
    assert not bus.connected
    await bus.close()
