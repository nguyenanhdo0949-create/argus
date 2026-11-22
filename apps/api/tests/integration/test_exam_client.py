"""Ứng dụng thi (CBT/Remote): token phiên thi → telemetry → vụ việc mà KHÔNG cần Edge; sơ đồ ghế PDF."""

from __future__ import annotations

import base64
import json
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam, seat_of


def ctx_claims(token: str) -> dict[str, int]:
    """Đọc phần thân JWT (không kiểm chữ ký) để kiểm tra thời hạn."""
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


async def _start(
    client: httpx.AsyncClient, org: SimpleNamespace, ex: SimpleNamespace
) -> dict[str, str]:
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
    return chief


async def test_exam_client_telemetry_opens_incidents_without_edge(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(
        client, org, candidates=3
    )  # phòng KHÔNG gắn Edge (thi trên máy/thi từ xa)
    sid = ex.session["id"]
    chief = await _start(client, org, ex)
    gt1 = await login(client, org.code, "gt1")
    cand = ex.candidates[0]
    seat = seat_of(ex.plan, cand["id"])
    body = {"seat_assignment_id": seat["seat_assignment_id"]}

    r = await client.post(f"/api/v1/sessions/{sid}/candidate-token", headers=gt1, json=body)
    assert r.status_code == 422  # chưa check-in ⇒ không cấp token phiên thi
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/check-in/manual",
            headers=gt1,
            json={"candidate_code": cand["code"], "notes": "Đối chiếu CCCD bản gốc"},
        )
    )
    T = {
        "Authorization": f"Bearer {ok(await client.post(f'/api/v1/sessions/{sid}/candidate-token', headers=gt1, json=body))['token']}"
    }
    now = datetime.now(UTC)

    def ev(kind: str, dt_s: float = 0, **kw: object) -> dict[str, object]:
        return {"kind": kind, "at": (now + timedelta(seconds=dt_s)).isoformat(), **kw}

    r = ok(
        await client.post(
            "/api/v1/telemetry",
            headers=T,
            json={
                "events": [
                    ev("heartbeat"),
                    ev("visibility_hidden", duration_ms=4200),
                    ev("no_face", duration_ms=3000),  # < 8 s ⇒ chỉ lưu, không phải vi phạm
                    ev("keystroke_profile", data={"anomaly": 0.3}),  # nhịp gõ bình thường
                ]
            },
        )
    )
    assert r == {"received": 4, "violations": 1, "accepted": 1}
    incs = ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    assert len(incs) == 1
    assert incs[0]["family"] == "DIGITAL" and incs[0]["candidate_id"] == cand["id"]
    assert incs[0]["room_id"] == ex.room["id"]

    # Trong khoảng gộp ⇒ cùng vụ việc; nhịp gõ bất thường (V14) cùng họ DIGITAL cũng gộp vào
    r = ok(
        await client.post(
            "/api/v1/telemetry",
            headers=T,
            json={
                "events": [
                    ev("paste_large", 6, data={"chars": 1800}),
                    ev("keystroke_profile", 9, data={"anomaly": 0.93, "source": "exam_client"}),
                ]
            },
        )
    )
    assert (r["violations"], r["accepted"]) == (2, 2)
    incs = ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    assert len(incs) == 1
    assert incs[0]["event_count"] == 3
    assert set(incs[0]["behaviors"]) == {"V13_DIGITAL_VIOLATION", "V14_KEYSTROKE_ANOMALY"}

    # Vắng mặt trước webcam đủ lâu ⇒ vụ việc PRESENCE riêng
    r = ok(
        await client.post(
            "/api/v1/telemetry", headers=T, json={"events": [ev("no_face", 12, duration_ms=9500)]}
        )
    )
    assert r["accepted"] == 1
    fams = sorted(
        i["family"]
        for i in ok(await client.get(f"/api/v1/incidents?session_id={sid}", headers=chief))
    )
    assert fams == ["DIGITAL", "PRESENCE"]

    # Chỉ nhận siêu dữ liệu nhỏ, phẳng — không nhận nội dung bài làm/ảnh
    for bad in ({"text": "x" * 5000}, {"nested": {"a": 1}}, {f"k{i}": i for i in range(40)}):
        r = await client.post(
            "/api/v1/telemetry", headers=T, json={"events": [ev("copy", data=bad)]}
        )
        assert r.status_code == 422, bad
    # Token người dùng (giám thị) không dùng được thay token phiên thi
    r = await client.post("/api/v1/telemetry", headers=gt1, json={"events": [ev("heartbeat")]})
    assert r.status_code == 401


async def test_seat_plan_pdf(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=10, rows=4, cols=4)
    r = await client.get(f"/api/v1/sessions/{ex.session['id']}/seat-plan.pdf", headers=ex.coord)
    assert r.status_code == 200, r.text[:300]
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store"
    assert r.content.startswith(b"%PDF")
    # 1 phòng ⇒ 2 trang: sơ đồ (16 ghế, 10 có thí sinh) + danh sách ký tên
    assert len(re.findall(rb"/Type /Page\b(?!s)", r.content)) == 2
    auditor = await login(client, org.code, "auditor")
    logs = ok(await client.get("/api/v1/audit?action=session.seat_plan_exported", headers=auditor))
    assert len(logs) == 1 and len(logs[0]["data"]["sha256"]) == 64


async def test_exam_client_answer_sheet_lifecycle(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=2)
    sid = ex.session["id"]
    await _start(client, org, ex)
    gt1 = await login(client, org.code, "gt1")
    cand = ex.candidates[1]
    seat = seat_of(ex.plan, cand["id"])
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/check-in/manual",
            headers=gt1,
            json={"candidate_code": cand["code"], "notes": "Đối chiếu CCCD bản gốc"},
        )
    )
    tok = ok(
        await client.post(
            f"/api/v1/sessions/{sid}/candidate-token",
            headers=gt1,
            json={"seat_assignment_id": seat["seat_assignment_id"]},
        )
    )["token"]
    T = {"Authorization": f"Bearer {tok}"}
    claims = ctx_claims(tok)
    # Hiệu lực token = đến hết ca + 30 phút (ca kiểm thử dài 90 phút, đã bắt đầu 5 phút)
    assert 100 * 60 <= claims["exp"] - claims["iat"] <= 120 * 60
    me = ok(await client.get("/api/v1/exam-client/me", headers=T))
    assert me["candidate_code"] == cand["code"] and me["seat_label"] == seat["label"]
    assert (
        me["question_count"] == 20 and me["option_count"] == 4 and me["variant"] == seat["variant"]
    )
    assert me["answers"] == [-1] * 20 and me["submitted_at"] is None
    assert "answer_key" not in me and "score" not in me  # không lộ đáp án/điểm cho thí sinh

    bad = await client.put("/api/v1/exam-client/answers", headers=T, json={"answers": [0] * 19})
    assert bad.status_code == 422
    bad = await client.put("/api/v1/exam-client/answers", headers=T, json={"answers": [4] * 20})
    assert bad.status_code == 422
    answers = [i % 4 for i in range(20)]
    answers[3] = -1
    saved = ok(
        await client.put("/api/v1/exam-client/answers", headers=T, json={"answers": answers})
    )
    assert saved["answered"] == 19 and saved["submitted_at"] is None
    assert ok(await client.get("/api/v1/exam-client/me", headers=T))["answers"] == answers

    done = ok(await client.post("/api/v1/exam-client/submit", headers=T, json={"answers": answers}))
    assert done["submitted_at"] is not None
    again = await client.put("/api/v1/exam-client/answers", headers=T, json={"answers": answers})
    assert again.status_code == 409  # đã nộp ⇒ khóa
    assert (
        await client.get("/api/v1/exam-client/me", headers=gt1)
    ).status_code == 401  # token người dùng không dùng được

    auditor = await login(client, org.code, "auditor")
    logs = ok(await client.get("/api/v1/audit?action=exam_client.submitted", headers=auditor))
    assert (
        len(logs) == 1
        and logs[0]["actor_type"] == "candidate"
        and logs[0]["data"]["answered"] == 19
    )
