"""Dựng nhanh một kịch bản thi đầy đủ qua API (dùng chung cho nhiều test tích hợp)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx

from tests.integration.conftest import login, ok


async def build_exam(
    client: httpx.AsyncClient,
    org: SimpleNamespace,
    *,
    candidates: int = 12,
    rows: int = 4,
    cols: int = 4,
    start_offset_min: int = -5,
) -> SimpleNamespace:
    admin = await login(client, org.code, "admin")
    coord = await login(client, org.code, "coord")
    site = ok(
        await client.post("/api/v1/sites", headers=admin, json={"code": "CS1", "name": "Cơ sở 1"})
    )
    room = ok(
        await client.post(
            "/api/v1/rooms",
            headers=admin,
            json={"site_id": site["id"], "code": "A101", "name": "Phòng A101"},
        )
    )
    seats = ok(
        await client.put(
            f"/api/v1/rooms/{room['id']}/layout",
            headers=admin,
            json={"rows": rows, "cols": cols, "accessible_seats": ["A1"]},
        )
    )
    cam = ok(
        await client.post(
            "/api/v1/devices",
            headers=admin,
            json={
                "site_id": site["id"],
                "room_id": room["id"],
                "kind": "camera",
                "name": "cam-front",
            },
        )
    )
    cands = []
    for i in range(candidates):
        cands.append(
            ok(
                await client.post(
                    "/api/v1/candidates",
                    headers=coord,
                    json={
                        "code": f"TS{i:03d}",
                        "full_name": f"Thí Sinh Mô Phỏng {i:03d}",
                        "class_group": f"L{i % 2}",
                        "national_id": f"0792030{i:05d}",
                    },
                )
            )
        )
    exam = ok(
        await client.post(
            "/api/v1/exams",
            headers=coord,
            json={
                "code": "PY",
                "name": "Python",
                "subject": "Python",
                "question_count": 20,
                "option_count": 4,
                "answer_key": "ABCDABCDABCDABCDABCD",
            },
        )
    )
    ok(
        await client.post(
            f"/api/v1/exams/{exam['id']}/variants/generate",
            headers=coord,
            json={"count": 4, "seed": 1},
        )
    )
    now = datetime.now(UTC).replace(microsecond=0)
    sess = ok(
        await client.post(
            f"/api/v1/exams/{exam['id']}/sessions",
            headers=coord,
            json={
                "code": "CA1",
                "starts_at": (now + timedelta(minutes=start_offset_min)).isoformat(),
                "ends_at": (now + timedelta(minutes=start_offset_min + 90)).isoformat(),
            },
        )
    )
    ok(
        await client.post(
            f"/api/v1/sessions/{sess['id']}/rooms", headers=coord, json={"room_ids": [room["id"]]}
        )
    )
    report = ok(
        await client.post(
            f"/api/v1/sessions/{sess['id']}/allocate-seats",
            headers=coord,
            json={"candidate_ids": [x["id"] for x in cands], "seed": 5, "time_limit_s": 10},
        )
    )
    ok(
        await client.post(
            f"/api/v1/sessions/{sess['id']}/proctors",
            headers=coord,
            json={"room_id": room["id"], "user_id": str(org.users["gt1"].id), "duty": "GT1"},
        ),
        201,
    )
    ok(
        await client.post(
            f"/api/v1/sessions/{sess['id']}/proctors",
            headers=coord,
            json={"room_id": room["id"], "user_id": str(org.users["gt2"].id), "duty": "GT2"},
        ),
        201,
    )
    plan = ok(await client.get(f"/api/v1/sessions/{sess['id']}/seat-plan", headers=coord))
    return SimpleNamespace(
        admin=admin,
        coord=coord,
        site=site,
        room=room,
        seats=seats,
        camera=cam,
        candidates=cands,
        exam=exam,
        session=sess,
        report=report,
        plan=plan,
    )


def seat_of(plan: dict[str, Any], candidate_id: str) -> dict[str, Any]:
    for room in plan["rooms"]:
        for s in room["seats"]:
            if s["candidate_id"] == candidate_id:
                return s
    raise KeyError(candidate_id)
