"""Luồng F4 + F5 đầu–cuối: Edge → sự kiện → vụ việc → bốn mắt → hội đồng → khiếu nại → niêm phong."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
from argus_api.modules.evidence import verify_package_bytes
from argus_contracts import Behavior, DetectionEvent, EventBatch, EventState, EvidenceRef
from argus_contracts.ids import uuid7

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam

EDGE = "edge-t"


def event(
    sess: dict[str, Any],
    room_id: str,
    seat: dict[str, Any],
    seq: int,
    state: EventState,
    *,
    behavior: Behavior = Behavior.V04_PHONE_USE,
    ts: datetime | None = None,
    end: datetime | None = None,
    evidence: list[EvidenceRef] | None = None,
    event_id: uuid.UUID | None = None,
) -> DetectionEvent:
    ts = ts or datetime.now(UTC)
    return DetectionEvent(
        event_id=event_id or uuid7(),
        edge_node=EDGE,
        seq=seq,
        session_id=sess["id"],
        room_id=room_id,
        seat_id=seat["seat_id"],
        seat_label=seat["label"],
        candidate_id=seat["candidate_id"],
        behavior=behavior,
        state=state,
        ts_start=ts,
        ts_end=end if state is EventState.ENDED else None,
        confidence=0.91,
        log_lr=4.2,
        p_candidate=0.88,
        features={"object": "phone", "in_hand": True},
        evidence=evidence or [],
        model_versions={"detector": "test"},
    )


def batch(*events: DetectionEvent) -> dict[str, Any]:
    return EventBatch(edge_node=EDGE, sent_at=datetime.now(UTC), events=list(events)).model_dump(
        mode="json", by_alias=True
    )


async def test_edge_to_incident_to_seal(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=6)
    room_id = ex.room["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [room_id]},
        )
    )
    act = ok(
        await client.post(
            "/api/v1/edge/activate",
            json={"activation_code": edge["activation_code"], "version": "test"},
        )
    )
    E = {"X-Edge-Key": act["api_key"]}
    assert (
        await client.post(
            "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
        )
    ).status_code == 401  # mã dùng một lần

    ok(
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions",
            headers=ex.coord,
            json={"action": "schedule"},
        )
    )
    chief = await login(client, org.code, "chief")
    ok(
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions",
            headers=chief,
            json={"action": "start"},
        )
    )
    cfg = ok(await client.get("/api/v1/edge/config", headers=E))
    assert len(cfg) == 1
    assert cfg[0]["policy"]["behaviors"]["V04_PHONE_USE"]["enabled"] is True
    seat = next(s for s in ex.plan["rooms"][0]["seats"])

    ev1 = event(ex.session, room_id, seat, 1, EventState.ACTIVE)
    r1 = ok(await client.post("/api/v1/edge/events", headers=E, json=batch(ev1)))
    assert r1["accepted"] == 1
    assert r1["incidents_created"] == 1
    r_dup = ok(
        await client.post("/api/v1/edge/events", headers=E, json=batch(ev1))
    )  # Edge gửi lại (store-and-forward)
    assert r_dup["duplicates"] == 1
    assert r_dup["accepted"] == 0
    stranger = event(ex.session, str(uuid.uuid4()), seat, 2, EventState.ACTIVE)
    assert ok(await client.post("/api/v1/edge/events", headers=E, json=batch(stranger)))[
        "reasons"
    ] == {"room_not_served_by_edge": 1}

    # Bằng chứng: URL ký → tải thẳng lên kho → Core tự tính lại SHA-256
    clip = b"\x00\x00\x00\x18ftypmp42" + uuid.uuid4().bytes * 2048
    digest = hashlib.sha256(clip).hexdigest()
    t0 = datetime.now(UTC) - timedelta(seconds=8)
    pre = ok(
        await client.post(
            "/api/v1/edge/evidence/presign",
            headers=E,
            json={
                "session_id": ex.session["id"],
                "kind": "clip",
                "content_type": "video/mp4",
                "size": len(clip),
                "sha256": digest,
                "captured_from": t0.isoformat(),
                "captured_to": datetime.now(UTC).isoformat(),
                "camera_id": ex.camera["id"],
            },
        )
    )
    async with httpx.AsyncClient() as raw:
        put = await raw.put(pre["upload_url"], content=clip, headers=pre["headers"])
        assert put.status_code == 200, put.text
    assert (
        ok(await client.post(f"/api/v1/edge/evidence/{pre['evidence_id']}/complete", headers=E))[
            "status"
        ]
        == "VERIFIED"
    )
    ref = EvidenceRef(
        type="clip",
        storage_key=pre["storage_key"],
        sha256=digest,
        size=len(clip),
        mime="video/mp4",
        captured_from=t0,
        captured_to=datetime.now(UTC),
    )
    ev3 = event(
        ex.session,
        room_id,
        seat,
        3,
        EventState.ENDED,
        ts=ev1.ts_start + timedelta(seconds=1),
        end=ev1.ts_start + timedelta(seconds=6),  # tất định, không phụ thuộc tốc độ chạy test
        evidence=[ref],
    )
    assert (
        ok(await client.post("/api/v1/edge/events", headers=E, json=batch(ev3)))[
            "incidents_updated"
        ]
        == 1
    )

    # ABAC: giám thị được phân công thấy vụ việc; giám thị khác thì không
    gt1, gt3 = await login(client, org.code, "gt1"), await login(client, org.code, "gt3")
    assert ok(await client.get("/api/v1/incidents", headers=gt3)) == []
    queue = ok(await client.get("/api/v1/incidents/queue", headers=gt1))
    assert len(queue) == 1
    assert queue[0]["severity"] == "CRITICAL"
    assert queue[0]["candidate_code"] == seat["candidate_code"]
    inc_id = queue[0]["id"]
    detail = ok(await client.get(f"/api/v1/incidents/{inc_id}", headers=gt1))
    assert detail["event_count"] == 2
    assert len(detail["evidence"]) == 1
    # Tên + vị trí camera cho phát lại đồng bộ nhiều góc quay (P3.4)
    assert (detail["evidence"][0]["camera_name"], detail["evidence"][0]["camera_role"]) == (
        "cam-front",
        "room_front",
    )
    assert detail["explanation"]["contributions"]
    url = ok(await client.get(f"/api/v1/evidence/{pre['evidence_id']}/url", headers=gt1))
    async with httpx.AsyncClient() as raw:
        assert (await raw.get(url["url"])).content == clip
    assert (
        ok(await client.post(f"/api/v1/evidence/{pre['evidence_id']}/verify", headers=chief))[
            "intact"
        ]
        is True
    )

    # Bốn mắt: giám thị xác nhận vụ CRITICAL ⇒ chờ đồng ký; trưởng điểm đồng ký ⇒ CONFIRMED
    ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/actions", headers=gt1, json={"action": "acknowledge"}
        )
    )
    s1 = ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/actions",
            headers=gt1,
            json={"action": "confirm", "notes": "Thí sinh cầm điện thoại dưới bàn"},
        )
    )
    assert s1["status"] == "ESCALATED"
    s2 = ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/actions",
            headers=chief,
            json={"action": "confirm", "notes": "Đã kiểm tra clip, đồng ý"},
        )
    )
    assert s2["status"] == "CONFIRMED"
    rev1, rev2 = await login(client, org.code, "rev1"), await login(client, org.code, "rev2")
    d = ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/decision",
            headers=rev1,
            json={"sanction": "Đình chỉ thi môn Python"},
        )
    )
    assert d["status"] == "DECIDED"
    pdf = await client.get(f"/api/v1/incidents/{inc_id}/minutes.pdf", headers=rev1)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    appeal = ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/appeals",
            headers=ex.coord,
            json={"text": "Thí sinh cho rằng đó là máy tính bỏ túi"},
        ),
        201,
    )
    same = await client.post(
        f"/api/v1/incidents/{inc_id}/appeals/{appeal['appeal_id']}/decision",
        headers=rev1,
        json={"decision": "OVERTURN", "notes": "Xem lại"},
    )
    assert same.status_code == 403  # người đã kết luận không được xử lý khiếu nại
    up = ok(
        await client.post(
            f"/api/v1/incidents/{inc_id}/appeals/{appeal['appeal_id']}/decision",
            headers=rev2,
            json={"decision": "UPHOLD", "notes": "Clip cho thấy rõ màn hình điện thoại"},
        )
    )
    assert up["status"] == "UPHELD"

    # Xem trực tiếp: chỉ giám thị được phân công nhận token WebRTC
    live = ok(await client.get(f"/api/v1/live/{room_id}/token", headers=gt1))
    assert live["streams"]
    assert live["streams"][0]["whep_url"].endswith("/whep")
    assert (await client.get(f"/api/v1/live/{room_id}/token", headers=gt3)).status_code == 403
    assert (
        await client.get(f"/api/v1/live/{room_id}/token", headers=ex.admin)
    ).status_code == 403  # tách quyền

    # Kết thúc ca → sự kiện gửi trễ (Edge mất mạng) vẫn được nhận → niêm phong → từ chối sự kiện mới
    ok(
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions",
            headers=chief,
            json={"action": "end"},
        )
    )
    late = event(
        ex.session,
        room_id,
        seat,
        4,
        EventState.ACTIVE,
        behavior=Behavior.V08_LOOKING_AT_NEIGHBOR,
        ts=datetime.now(UTC) - timedelta(minutes=1),
    )
    assert (
        ok(await client.post("/api/v1/edge/events", headers=E, json=batch(late)))["accepted"] == 1
    )
    seal = ok(await client.post(f"/api/v1/sessions/{ex.session['id']}/seal", headers=chief))
    assert seal["leaf_count"] == 1
    assert seal["valid"] is True
    assert (
        ok(await client.get(f"/api/v1/sessions/{ex.session['id']}/seal", headers=chief))["valid"]
        is True
    )
    pkg = await client.get(f"/api/v1/sessions/{ex.session['id']}/evidence-package", headers=chief)
    assert pkg.status_code == 200
    assert verify_package_bytes(pkg.content)
    after = event(
        ex.session,
        room_id,
        seat,
        5,
        EventState.ACTIVE,
        ts=datetime.now(UTC) - timedelta(seconds=30),
    )
    assert ok(await client.post("/api/v1/edge/events", headers=E, json=batch(after)))[
        "reasons"
    ] == {"session_sealed": 1}
    blocked = await client.post(
        "/api/v1/edge/evidence/presign",
        headers=E,
        json={
            **{
                "session_id": ex.session["id"],
                "kind": "clip",
                "content_type": "video/mp4",
                "size": 10,
                "sha256": "0" * 64,
                "captured_from": t0.isoformat(),
                "captured_to": t0.isoformat(),
            }
        },
    )
    assert blocked.status_code == 422

    auditor = await login(client, org.code, "auditor")
    assert ok(await client.get("/api/v1/audit/verify", headers=auditor))["ok"] is True
    actions = {
        x["action"]
        for x in ok(await client.get("/api/v1/audit", headers=auditor, params={"limit": 500}))
    }
    assert {
        "incident.confirm_pending_cosign",
        "incident.confirm",
        "incident.decided",
        "session.sealed",
        "live.viewed",
    } <= actions


async def test_permitted_absence_and_edge_state(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=3)
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [ex.room["id"]]},
        )
    )
    key = ok(
        await client.post(
            "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
        )
    )["api_key"]
    gt1 = await login(client, org.code, "gt1")
    sa = ex.plan["rooms"][0]["seats"][0]["seat_assignment_id"]
    ok(
        await client.post(
            f"/api/v1/seat-assignments/{sa}/absence/start",
            headers=gt1,
            json={"notes": "Đi vệ sinh"},
        ),
        201,
    )
    state = ok(
        await client.get(
            f"/api/v1/edge/sessions/{ex.session['id']}/state", headers={"X-Edge-Key": key}
        )
    )
    assert state["permitted_absences"] == [sa]
    res = ok(await client.post(f"/api/v1/seat-assignments/{sa}/absence/end", headers=gt1))
    assert res["reverify_required"] is True
    state = ok(
        await client.get(
            f"/api/v1/edge/sessions/{ex.session['id']}/state", headers={"X-Edge-Key": key}
        )
    )
    assert state["permitted_absences"] == []
    assert state["reverify_seat_assignments"] == [sa]


async def test_revoked_edge_key_is_rejected(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=1)
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [ex.room["id"]]},
        )
    )
    key = ok(
        await client.post(
            "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
        )
    )["api_key"]
    assert (await client.get("/api/v1/edge/whoami", headers={"X-Edge-Key": key})).status_code == 200
    ok(await client.post(f"/api/v1/edge-nodes/{edge['id']}/revoke", headers=ex.admin))
    assert (await client.get("/api/v1/edge/whoami", headers={"X-Edge-Key": key})).status_code == 401


async def test_room_level_and_gated_events(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    """V16 cấp phòng mở vụ việc theo phòng; hành vi mềm (V08) chỉ mở vụ việc khi P_c ≥ ngưỡng."""
    ex = await build_exam(client, org, candidates=3)
    room_id = ex.room["id"]
    edge = ok(
        await client.post(
            "/api/v1/edge-nodes",
            headers=ex.admin,
            json={"site_id": ex.site["id"], "name": EDGE, "room_ids": [room_id]},
        )
    )
    E = {
        "X-Edge-Key": ok(
            await client.post(
                "/api/v1/edge/activate", json={"activation_code": edge["activation_code"]}
            )
        )["api_key"]
    }
    sid = ex.session["id"]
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
    now = datetime.now(UTC)

    tamper = DetectionEvent(
        event_id=uuid7(),
        edge_node=EDGE,
        seq=1,
        session_id=sid,
        room_id=room_id,
        behavior=Behavior.V16_CAMERA_TAMPER,
        state=EventState.ACTIVE,
        ts_start=now,
        confidence=0.8,
        log_lr=3.0,
        features={"camera_id": "cam-1", "kind": "occluded"},
    )
    r = ok(await client.post("/api/v1/edge/events", headers=E, json=batch(tamper)))
    assert (r["accepted"], r["incidents_created"]) == (1, 1)
    ended = tamper.model_copy(
        update={
            "event_id": uuid7(),
            "seq": 2,
            "state": EventState.ENDED,
            "ts_end": now + timedelta(seconds=5),
        }
    )
    r = ok(await client.post("/api/v1/edge/events", headers=E, json=batch(ended)))
    assert (r["incidents_created"], r["incidents_updated"]) == (0, 1)
    incs = ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    assert len(incs) == 1
    assert incs[0]["seat_id"] is None and incs[0]["candidate_id"] is None
    assert incs[0]["family"] == "TAMPER" and incs[0]["event_count"] == 2

    seat = ex.plan["rooms"][0]["seats"][0]
    weak = event(
        ex.session, room_id, seat, 3, EventState.ACTIVE, behavior=Behavior.V08_LOOKING_AT_NEIGHBOR
    )
    weak = weak.model_copy(update={"p_candidate": 0.12, "confidence": 0.7})
    r = ok(await client.post("/api/v1/edge/events", headers=E, json=batch(weak)))
    assert (r["accepted"], r["incidents_created"], r["suppressed"]) == (1, 0, 1)

    strong = weak.model_copy(update={"event_id": uuid7(), "seq": 4, "p_candidate": 0.74})
    r = ok(await client.post("/api/v1/edge/events", headers=E, json=batch(strong)))
    assert (r["incidents_created"], r["suppressed"]) == (1, 0)
    incs = ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    att = [i for i in incs if i["family"] == "ATTENTION"]
    assert len(att) == 1 and att[0]["p_cheat"] == 0.74
