"""Luồng F2 — lập kế hoạch thi + ràng buộc nghiệp vụ tại CSDL (Phần IV.3, VI.4, VI.5)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from tests.integration.conftest import FACE_IMAGE, login, ok
from tests.integration.helpers import build_exam


async def test_full_planning_flow(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=14)
    room = ex.report["rooms"][0]
    assert ex.report["assigned"] == 14
    assert room["variant_conflicts"] == 0
    assert max(room["variant_balance"].values()) - min(room["variant_balance"].values()) <= 1
    seats = ex.plan["rooms"][0]["seats"]
    assert len({s["seat_id"] for s in seats}) == 14
    assert all(s["variant"] for s in seats)
    # Tên thí sinh được mã hóa trường trong CSDL nhưng hiển thị đúng qua API
    assert any(s["candidate_name"].startswith("Thí Sinh Mô Phỏng") for s in seats)
    # Tra cứu CCCD bằng blind index (không giải mã toàn bảng)
    found = ok(
        await client.get(
            "/api/v1/candidates", headers=ex.coord, params={"national_id": "079203000003"}
        )
    )
    assert [x["code"] for x in found] == ["TS003"]
    # Khảo thí không có quyền vận hành ca thi (tách quyền lập kế hoạch / vận hành)
    r = await client.post(
        f"/api/v1/sessions/{ex.session['id']}/transitions",
        headers=ex.coord,
        json={"action": "start"},
    )
    assert r.status_code == 403
    # Máy trạng thái: ca còn DRAFT mà "end" ⇒ 409
    chief = await login(client, org.code, "chief")
    r = await client.post(
        f"/api/v1/sessions/{ex.session['id']}/transitions", headers=chief, json={"action": "end"}
    )
    assert r.status_code == 409
    ok(
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions",
            headers=ex.coord,
            json={"action": "schedule"},
        )
    )
    gt = await login(client, org.code, "gt1")
    started = ok(
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions", headers=gt, json={"action": "start"}
        )
    )
    assert started["status"] == "IN_PROGRESS"
    gt3 = await login(client, org.code, "gt3")  # không được phân công ca này
    assert (
        await client.post(
            f"/api/v1/sessions/{ex.session['id']}/transitions",
            headers=gt3,
            json={"action": "pause"},
        )
    ).status_code == 403


async def test_exclusion_constraints_block_double_booking(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    ex = await build_exam(client, org, candidates=4)
    now = datetime.now(UTC).replace(microsecond=0)
    other = ok(
        await client.post(
            f"/api/v1/exams/{ex.exam['id']}/sessions",
            headers=ex.coord,
            json={
                "code": "CA2",
                "starts_at": (now + timedelta(minutes=30)).isoformat(),
                "ends_at": (now + timedelta(minutes=120)).isoformat(),
            },
        )
    )
    # Cùng một phòng cho hai ca chồng giờ ⇒ CSDL từ chối (EXCLUDE USING gist)
    r = await client.post(
        f"/api/v1/sessions/{other['id']}/rooms",
        headers=ex.coord,
        json={"room_ids": [ex.room["id"]]},
    )
    assert r.status_code == 409
    admin = ex.admin
    room2 = ok(
        await client.post(
            "/api/v1/rooms",
            headers=admin,
            json={"site_id": ex.site["id"], "code": "B201", "name": "B201"},
        )
    )
    ok(
        await client.put(
            f"/api/v1/rooms/{room2['id']}/layout", headers=admin, json={"rows": 2, "cols": 2}
        )
    )
    ok(
        await client.post(
            f"/api/v1/sessions/{other['id']}/rooms",
            headers=ex.coord,
            json={"room_ids": [room2["id"]]},
        )
    )
    # Cùng một giám thị coi hai ca chồng giờ ⇒ CSDL từ chối
    r = await client.post(
        f"/api/v1/sessions/{other['id']}/proctors",
        headers=ex.coord,
        json={"room_id": room2["id"], "user_id": str(org.users["gt1"].id)},
    )
    assert r.status_code == 409
    assert "trùng khung giờ" in r.json()["detail"]
    # Cùng một thí sinh ngồi hai ca chồng giờ ⇒ CSDL từ chối
    r = await client.post(
        f"/api/v1/sessions/{other['id']}/allocate-seats",
        headers=ex.coord,
        json={"candidate_ids": [ex.candidates[0]["id"]], "seed": 1},
    )
    assert r.status_code == 409


async def test_proctor_optimizer_endpoint(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=4)
    ids = [str(org.users[u].id) for u in ("gt1", "gt2", "gt3")]
    res = ok(
        await client.post(
            f"/api/v1/exams/{ex.exam['id']}/assign-proctors",
            headers=ex.coord,
            json={"session_ids": [ex.session["id"]], "proctor_user_ids": ids, "seed": 2},
        )
    )
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    duties = [d["duty"] for v in res["assignments"].values() for d in v]
    assert sorted(duties) == ["GT1", "GT2"]
    infeasible = ok(
        await client.post(
            f"/api/v1/exams/{ex.exam['id']}/assign-proctors",
            headers=ex.coord,
            json={
                "session_ids": [ex.session["id"]],
                "proctor_user_ids": ids[:1],
                "seed": 2,
                "apply": False,
            },
        )
    )
    assert infeasible["status"] == "INFEASIBLE"
    assert infeasible["reasons"]


async def test_candidate_import_report(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    coord = await login(client, org.code, "coord")
    csv_text = "ma_thi_sinh,ho_ten,ngay_sinh,cccd,lop\nSV001,Nguyễn Văn Mẫu,01/02/2006,079206001234,CD25\nSV002,,02/03/2006,,CD25\nSV001,Trùng Mã,03/04/2006,,CD25\nSV003,Lê Thị Thử,31/02/2006,,CD25\n"
    files = {"file": ("ds.csv", csv_text.encode("utf-8"), "text/csv")}
    dry = ok(
        await client.post(
            "/api/v1/candidates/import", headers=coord, files=files, params={"dry_run": "true"}
        )
    )
    assert dry["created"] == 1
    assert len(dry["errors"]) == 3
    real = ok(
        await client.post(
            "/api/v1/candidates/import", headers=coord, files=files, params={"dry_run": "false"}
        )
    )
    assert real["created"] == 1
    listed = ok(await client.get("/api/v1/candidates", headers=coord, params={"q": "nguyễn"}))
    assert [x["code"] for x in listed] == ["SV001"]


@pytest.mark.skipif(
    not FACE_IMAGE.exists(), reason="Cần ảnh khuôn mặt cục bộ để kiểm thử sinh trắc"
)
async def test_biometric_enrollment_requires_consent(
    client: httpx.AsyncClient, org: SimpleNamespace
) -> None:
    coord = await login(client, org.code, "coord")
    cand = ok(
        await client.post(
            "/api/v1/candidates",
            headers=coord,
            json={"code": "BIO1", "full_name": "Thí Sinh Sinh Trắc"},
        )
    )
    img = {"image": ("face.jpg", FACE_IMAGE.read_bytes(), "image/jpeg")}
    assert (
        await client.post(f"/api/v1/candidates/{cand['id']}/enrollment", headers=coord, files=img)
    ).status_code == 403
    ok(
        await client.post(
            f"/api/v1/candidates/{cand['id']}/consents",
            headers=coord,
            json={"purpose": "BIOMETRIC_VERIFICATION", "granted": True},
        ),
        204,
    )
    enr = ok(
        await client.post(f"/api/v1/candidates/{cand['id']}/enrollment", headers=coord, files=img),
        201,
    )
    assert enr["quality"] >= 0.5
    thumb = await client.get(f"/api/v1/candidates/{cand['id']}/thumbnail", headers=coord)
    assert thumb.status_code == 200
    assert thumb.content[:3] == b"\xff\xd8\xff"
    # Rút đồng ý ⇒ mẫu khuôn mặt bị xóa ngay
    ok(
        await client.post(
            f"/api/v1/candidates/{cand['id']}/consents",
            headers=coord,
            json={"purpose": "BIOMETRIC_VERIFICATION", "granted": False},
        ),
        204,
    )
    detail = ok(await client.get(f"/api/v1/candidates/{cand['id']}", headers=coord))
    assert detail["has_template"] is False


async def test_dori_coverage_tool(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=2, rows=6, cols=6)
    cov = ok(
        await client.post(
            f"/api/v1/rooms/{ex.room['id']}/coverage",
            headers=ex.coord,
            json={
                "cameras": [
                    {"x_m": 4.0, "y_m": 0.0, "yaw_deg": 90, "hfov_deg": 90, "resolution_px": 2560}
                ]
            },
        )
    )
    assert sum(cov["summary"].values()) == 36
    assert cov["summary"]["IDENTIFY"] < 36
