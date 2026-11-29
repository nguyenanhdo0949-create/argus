"""Làn tín hiệu theo phút (P3.3): Edge gửi mức tổng hợp mỗi phút; xem qua vụ việc với đúng quyền của vụ việc."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
from argus_contracts import EventState

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam
from tests.integration.test_edge_flow import EDGE, batch, event


async def test_signal_lanes_follow_incident_access(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=4)
    room_id, sid = ex.room["id"], ex.session["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [room_id]},
        )
    )
    act = ok(
        await client.post(
            "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
        )
    )
    E = {"X-Edge-Key": act["api_key"]}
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
    seats = [s for s in ex.plan["rooms"][0]["seats"] if s.get("candidate_id")]
    target, other = seats[0], seats[1]

    # Tín hiệu 3 phút cho thí sinh mục tiêu (gửi đảo thứ tự) + 1 phút cho thí sinh khác
    m0 = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=3)
    rows = [
        {
            "session_id": sid,
            "candidate_id": target["candidate_id"],
            "minute": (m0 + timedelta(minutes=k)).isoformat(),
            "present_ratio": 1.0,
            "attention_off_ratio": round(0.1 * (k + 1), 2),
            "max_p": round(0.2 * (k + 1), 2),
            "events": k,
        }
        for k in (2, 0, 1)
    ] + [
        {
            "session_id": sid,
            "candidate_id": other["candidate_id"],
            "minute": m0.isoformat(),
            "present_ratio": 0.5,
            "attention_off_ratio": 0.0,
            "max_p": 0.0,
            "events": 0,
        }
    ]
    assert (await client.post("/api/v1/edge/signals", headers=E, json=rows)).status_code == 204
    # Gửi lại một phút với giá trị mới ⇒ ghi đè, không nhân đôi (idempotent theo phút)
    again = {**rows[0], "max_p": 0.9}
    assert (await client.post("/api/v1/edge/signals", headers=E, json=[again])).status_code == 204

    r = ok(
        await client.post(
            "/api/v1/edge/events",
            headers=E,
            json=batch(event(ex.session, room_id, target, 1, EventState.ACTIVE)),
        )
    )
    assert r["incidents_created"] == 1
    inc = next(
        i
        for i in ok(
            await client.get("/api/v1/incidents", headers=chief, params={"session_id": sid})
        )
        if i["candidate_id"] == target["candidate_id"]
    )

    lanes = ok(await client.get(f"/api/v1/incidents/{inc['id']}/signals", headers=chief))
    assert lanes["candidate_id"] == target["candidate_id"]
    minutes = [p["minute"] for p in lanes["points"]]
    assert len(minutes) == 3 and minutes == sorted(minutes)  # chỉ thí sinh của vụ việc, đúng thứ tự
    assert [p["attention_off_ratio"] for p in lanes["points"]] == [0.1, 0.2, 0.3]
    assert lanes["points"][2]["max_p"] == 0.9  # bản ghi sau ghi đè

    # Giám thị không phân công phòng này ⇒ không xem được vụ việc ⇒ không xem được tín hiệu
    gt3 = await login(client, org.code, "gt3")
    assert (
        await client.get(f"/api/v1/incidents/{inc['id']}/signals", headers=gt3)
    ).status_code in (403, 404)
    # Edge không có quyền đọc tín hiệu qua API người dùng
    assert (
        await client.get(f"/api/v1/incidents/{inc['id']}/signals", headers=E)
    ).status_code == 401
