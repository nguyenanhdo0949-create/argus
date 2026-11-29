"""Ingest đồng thời cho cùng một phòng (P6.3): không deadlock, không tạo vụ việc trùng.

Load test 4 worker phát hiện `deadlock detected`: mỗi lô khóa (FOR UPDATE) vụ việc theo thứ tự sự kiện của nó; hai lô
cùng phòng với thứ tự họ hành vi đảo ngược ⇒ vòng chờ. Cùng gốc: hai lô cùng thấy "chưa có vụ việc mở" ⇒ tạo trùng.
Thực tế xảy ra khi Edge gửi lại sau khi hết thời gian chờ, hoặc nhiều Edge phủ một phòng lớn.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
from argus_contracts import Behavior, EventState

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam
from tests.integration.test_edge_flow import EDGE, batch, event


async def test_concurrent_batches_same_room_no_deadlock_no_duplicates(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    room_id, sid = ex.room["id"], ex.session["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [room_id]},
        )
    )
    key = {
        "X-Edge-Key": ok(
            await client.post(
                "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
            )
        )["api_key"]
    }
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=ex.coord, json={"action": "schedule"}
        )
    )
    chief = await login(client, org.code, "chief")
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=chief, json={"action": "start"}
        )
    )
    seat = next(s for s in ex.plan["rooms"][0]["seats"] if s.get("candidate_id"))

    t0, seq = datetime.now(UTC) - timedelta(seconds=30), 0
    requests = []
    for i in range(12):  # 12 cặp lô, mỗi cặp khóa hai họ hành vi theo thứ tự ngược nhau
        base = t0 + timedelta(seconds=i)
        a = [
            event(
                ex.session,
                room_id,
                seat,
                (seq := seq + 1),
                EventState.ACTIVE,
                behavior=Behavior.V04_PHONE_USE,
                ts=base,
            ),
            event(
                ex.session,
                room_id,
                seat,
                (seq := seq + 1),
                EventState.ACTIVE,
                behavior=Behavior.V02_ABSENCE,
                ts=base + timedelta(milliseconds=500),
            ),
        ]
        b = [
            event(
                ex.session,
                room_id,
                seat,
                (seq := seq + 1),
                EventState.ACTIVE,
                behavior=Behavior.V02_ABSENCE,
                ts=base,
            ),
            event(
                ex.session,
                room_id,
                seat,
                (seq := seq + 1),
                EventState.ACTIVE,
                behavior=Behavior.V04_PHONE_USE,
                ts=base + timedelta(milliseconds=500),
            ),
        ]
        requests += [
            client.post("/api/v1/edge/events", headers=key, json=batch(*a)),
            client.post("/api/v1/edge/events", headers=key, json=batch(*b)),
        ]
    responses = await asyncio.gather(*requests)
    assert [r.status_code for r in responses] == [200] * len(responses), [
        r.text[:200] for r in responses if r.status_code != 200
    ]
    assert sum(r.json()["accepted"] for r in responses) == 4 * 12

    incidents = ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    items = incidents if isinstance(incidents, list) else incidents["items"]
    mine = [x for x in items if x.get("candidate_id") == seat["candidate_id"]]
    families = sorted(x["family"] for x in mine)
    # Mọi sự kiện cùng họ cách nhau < khoảng gộp ⇒ đúng MỘT vụ việc mỗi họ (không trùng do chạy đua)
    assert families == ["DEVICE", "PRESENCE"], families
