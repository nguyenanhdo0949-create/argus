"""Lệch giờ Edge–Core (P2.1): Core tính từ mỗi nhịp tim, Console hiển thị cảnh báo khi vượt ±2 s."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx

from tests.integration.conftest import ok
from tests.integration.helpers import build_exam


async def test_heartbeat_reports_clock_skew(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": "edge-clk", "room_ids": [ex.room["id"]]},
        )
    )
    act = ok(
        await client.post(
            "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
        )
    )
    E = {"X-Edge-Key": act["api_key"]}

    def hb(at: datetime) -> dict:
        return {
            "edge_node": act["name"],
            "version": "test",
            "at": at.isoformat(),
            "mode": "NORMAL",
            "execution_provider": "CPUExecutionProvider",
            "queue_depth": 0,
        }

    async def skew() -> float:
        nodes = ok(await client.get("/api/v1/edge-nodes", headers=ex.admin))
        return next(n for n in nodes if n["id"] == edge["id"])["heartbeat"]["clock_skew_s"]

    # Máy Edge chậm 30 giây (chưa đồng bộ NTP)
    ok(
        await client.post(
            "/api/v1/edge/heartbeat", headers=E, json=hb(datetime.now(UTC) - timedelta(seconds=30))
        ),
        204,
    )
    assert 29.5 <= await skew() <= 31.0
    # Đồng bộ lại
    ok(await client.post("/api/v1/edge/heartbeat", headers=E, json=hb(datetime.now(UTC))), 204)
    assert abs(await skew()) <= 1.0
