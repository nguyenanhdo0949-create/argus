"""Quyền của chủ thể dữ liệu (P6.5): xuất dữ liệu, giữ pháp lý khi còn vụ việc, xóa/ẩn danh có chứng nhận."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
from argus_contracts import Behavior, EventState

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam
from tests.integration.test_edge_flow import EDGE, batch, event
from tests.integration.test_security import _second_org


async def _exam_with_incident(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> tuple[SimpleNamespace, dict]:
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
    ev = event(
        ex.session,
        room_id,
        seat,
        1,
        EventState.ACTIVE,
        behavior=Behavior.V04_PHONE_USE,
        ts=datetime.now(UTC) - timedelta(seconds=20),
    )
    ok(await client.post("/api/v1/edge/events", headers=key, json=batch(ev)))
    return ex, seat


async def test_export_legal_hold_and_erase(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex, seat = await _exam_with_incident(client, org)
    cid, admin = seat["candidate_id"], ex.admin
    url = f"/api/v1/candidates/{cid}"

    # Tra cứu chủ thể theo mã: chỉ id/mã/trạng thái, không có dữ liệu định danh
    code = ok(await client.get(f"{url}", headers=ex.coord))["code"]
    found = ok(await client.get(f"/api/v1/privacy/subjects?code={code}", headers=admin))
    assert [f["id"] for f in found] == [cid] and found[0]["open_incidents"] == 1
    assert not {"full_name", "national_id", "dob", "email"} & set(found[0])
    assert (
        await client.get(f"/api/v1/privacy/subjects?code={code}", headers=ex.coord)
    ).status_code == 403

    # Xuất dữ liệu: chỉ quản trị (quyền privacy.dsr); có đủ các mục, không lưu đệm
    assert (await client.get(f"{url}/data-export", headers=ex.coord)).status_code == 403
    r = await client.get(f"{url}/data-export", headers=admin)
    assert (
        r.status_code == 200
        and r.headers["cache-control"] == "no-store"
        and "attachment" in r.headers["content-disposition"]
    )
    d = r.json()
    assert d["schema"] == "argus.dsr_export.v1" and d["candidate_id"] == cid
    assert d["profile"]["national_id"] and d["profile"]["full_name"].startswith("Thí Sinh")
    assert len(d["incidents"]) == 1 and d["detection_events"] and d["exam_sessions"]
    assert all("embedding" not in t for t in d["biometric_templates"])

    # Còn vụ việc chưa kết thúc ⇒ tạm hoãn xóa (bảo vệ quyền khiếu nại)
    body = {"request_ref": "DSR-2026-001", "reason": "Thí sinh yêu cầu xóa dữ liệu"}
    r = await client.post(f"{url}/erase", headers=admin, json=body)
    assert r.status_code == 409 and "tạm hoãn" in r.text
    chief = await login(client, org.code, "chief")
    ok(
        await client.post(
            f"/api/v1/incidents/{d['incidents'][0]['id']}/actions",
            headers=chief,
            json={"action": "dismiss", "notes": "Không đủ căn cứ vi phạm"},
        )
    )

    out = ok(await client.post(f"{url}/erase", headers=admin, json=body))
    assert out["certificate_id"] and out["erased"]["profile_fields"] == 5 and out["retained"]

    # Hồ sơ đã ẩn danh; hồ sơ thi giữ lại nhưng không còn định danh
    det = ok(await client.get(url, headers=ex.coord))  # hồ sơ thí sinh do khảo thí quản lý
    assert (
        det["code"].startswith("DEL-")
        and det["national_id_masked"] is None
        and not det["is_active"]
    )
    d2 = ok(await client.get(f"{url}/data-export", headers=admin))
    assert (
        d2["profile"]["full_name"] == "(dữ liệu đã bị hủy)" and d2["profile"]["national_id"] is None
    )
    assert len(d2["incidents"]) == 1 and all(c["withdrawn_at"] for c in d2["consents"])

    auditor = await login(client, org.code, "auditor")
    logs = ok(await client.get("/api/v1/audit?action=dsr.erased", headers=auditor))
    assert len(logs) == 1 and logs[0]["data"]["request_ref"] == "DSR-2026-001"


async def test_export_and_erase_are_tenant_isolated(
    client: httpx.AsyncClient, org: SimpleNamespace, ctx: SimpleNamespace
) -> None:
    _, seat = await _exam_with_incident(client, org)
    other = await _second_org(ctx)
    other_admin = await login(client, other.code, "admin")
    r = await client.get(
        f"/api/v1/candidates/{seat['candidate_id']}/data-export", headers=other_admin
    )
    assert r.status_code == 404
    r = await client.post(
        f"/api/v1/candidates/{seat['candidate_id']}/erase",
        headers=other_admin,
        json={"request_ref": "X-1", "reason": "thử chéo tổ chức"},
    )
    assert r.status_code == 404
