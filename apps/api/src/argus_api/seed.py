"""Dữ liệu demo — đi qua CHÍNH API thật (in-process) nên đồng thời là phép thử toàn luồng.

Tên thí sinh là tổ hợp ngẫu nhiên từ họ/đệm/tên phổ biến — KHÔNG phải người thật.
Mật khẩu demo chỉ dùng cho môi trường phát triển.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from argus_contracts import Role
from sqlalchemy import select

from argus_api.bootstrap import create_org, create_user
from argus_api.container import Container
from argus_api.db.models import Exam
from argus_api.settings import Settings

DEMO_PASSWORD = "Argus-Demo-2026!"
SURNAMES = [
    "Nguyễn",
    "Trần",
    "Lê",
    "Phạm",
    "Hoàng",
    "Huỳnh",
    "Phan",
    "Vũ",
    "Võ",
    "Đặng",
    "Bùi",
    "Đỗ",
    "Hồ",
    "Ngô",
    "Dương",
    "Lý",
]
MIDDLE = ["Văn", "Thị", "Hữu", "Minh", "Ngọc", "Thanh", "Gia", "Đức", "Quốc", "Bảo", "Khánh", "Anh"]
GIVEN = [
    "An",
    "Bình",
    "Châu",
    "Dũng",
    "Giang",
    "Hà",
    "Hải",
    "Hạnh",
    "Hiếu",
    "Hoa",
    "Huy",
    "Khang",
    "Khánh",
    "Lan",
    "Linh",
    "Long",
    "Mai",
    "Nam",
    "Ngân",
    "Nhi",
    "Phúc",
    "Phương",
    "Quân",
    "Quang",
    "Sơn",
    "Tâm",
    "Thảo",
    "Thắng",
    "Trang",
    "Trí",
    "Trung",
    "Tú",
    "Uyên",
    "Việt",
    "Vy",
    "Yến",
]
STAFF = [
    ("khaothi", "Phòng Khảo thí", [Role.EXAM_COORDINATOR], {}),
    ("truongdiem", "Trưởng điểm thi", [Role.CHIEF_PROCTOR], {}),
    ("gt01", "Giám thị 01", [Role.PROCTOR], {"subjects": ["Lập trình Python"]}),
    ("gt02", "Giám thị 02", [Role.PROCTOR], {"homeroom_groups": ["CD25CT1"]}),
    ("gt03", "Giám thị 03", [Role.PROCTOR], {}),
    ("gt04", "Giám thị 04", [Role.PROCTOR], {}),
    ("gt05", "Giám thị 05", [Role.PROCTOR], {}),
    ("hoidong", "Hội đồng xét", [Role.REVIEWER], {}),
    ("hoidong2", "Hội đồng phúc khảo", [Role.REVIEWER], {}),
    ("thanhtra", "Thanh tra", [Role.AUDITOR], {}),
]


async def _login(client: httpx.AsyncClient, username: str) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/login",
        json={"org_code": "DEMO", "username": username, "password": DEMO_PASSWORD},
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _ok(r: httpx.Response) -> Any:
    if r.status_code >= 400:
        raise RuntimeError(
            f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text[:500]}"
        )
    return r.json() if r.content else None


async def seed_demo(settings: Settings, *, quiet: bool = False) -> dict[str, Any]:
    from argus_api.main import create_app

    c = Container.build(settings)
    app = create_app(settings, container=c)
    await c.start()
    out: dict[str, Any] = {}
    try:
        org = await create_org(c, "DEMO", "Trường Cao đẳng Công nghệ ARGUS (dữ liệu mô phỏng)")
        async with c.db.session(org.id) as s:
            if await s.scalar(select(Exam).where(Exam.code == "PY-CK")):
                if not quiet:
                    print("Dữ liệu demo đã tồn tại — bỏ qua. (Xóa volume CSDL để seed lại.)")
                return {"skipped": True}
        await create_user(
            c,
            org.id,
            "admin",
            "Quản trị hệ thống",
            [Role.ORG_ADMIN],
            DEMO_PASSWORD,
            must_change=False,
        )
        for username, name, roles, attrs in STAFF:
            await create_user(
                c, org.id, username, name, roles, DEMO_PASSWORD, attributes=attrs, must_change=False
            )

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://seed", timeout=120
        ) as client:
            admin = await _login(client, "admin")
            site = _ok(
                await client.post(
                    "/api/v1/sites",
                    headers=admin,
                    json={"code": "CS1", "name": "Cơ sở 1", "address": "Mô phỏng"},
                )
            )
            rooms = []
            for code in ("A101", "A102"):
                room = _ok(
                    await client.post(
                        "/api/v1/rooms",
                        headers=admin,
                        json={
                            "site_id": site["id"],
                            "code": code,
                            "name": f"Phòng {code}",
                            "mode": "HALL",
                        },
                    )
                )
                _ok(
                    await client.put(
                        f"/api/v1/rooms/{room['id']}/layout",
                        headers=admin,
                        json={
                            "rows": 6,
                            "cols": 6,
                            "aisles_after_cols": [2],
                            "accessible_seats": ["A1"],
                        },
                    )
                )
                for cam, role in (("cam-front", "room_front"), ("cam-back", "room_back")):
                    _ok(
                        await client.post(
                            "/api/v1/devices",
                            headers=admin,
                            json={
                                "site_id": site["id"],
                                "room_id": room["id"],
                                "kind": "camera",
                                "name": cam,
                                "role": role,
                                "config": {"hfov_deg": 90, "resolution_px": 2560},
                            },
                        )
                    )
                rooms.append(room)
            edge = _ok(
                await client.post(
                    "/api/v1/edge-nodes",
                    headers=admin,
                    json={
                        "site_id": site["id"],
                        "name": "edge-cs1",
                        "room_ids": [r["id"] for r in rooms],
                    },
                )
            )

            kt = await _login(client, "khaothi")
            rng = random.Random(2026)
            groups = ["CD25CT1", "CD25CT2", "CD25CT3"]
            for i in range(60):
                name = f"{rng.choice(SURNAMES)} {rng.choice(MIDDLE)} {rng.choice(GIVEN)}"
                _ok(
                    await client.post(
                        "/api/v1/candidates",
                        headers=kt,
                        json={
                            "code": f"TS{i + 1:04d}",
                            "full_name": name,
                            "class_group": groups[i % 3],
                            # Số CCCD tổng hợp: mã tỉnh 000 không tồn tại ⇒ không trùng số của người thật
                            "national_id": f"000203{i + 1:06d}",
                        },
                    )
                )
            key = "".join(rng.choice("ABCD") for _ in range(40))
            exam = _ok(
                await client.post(
                    "/api/v1/exams",
                    headers=kt,
                    json={
                        "code": "PY-CK",
                        "name": "Lập trình Python — Thi cuối kỳ",
                        "subject": "Lập trình Python",
                        "mode": "HALL",
                        "question_count": 40,
                        "option_count": 4,
                        "answer_key": key,
                    },
                )
            )
            _ok(
                await client.post(
                    f"/api/v1/exams/{exam['id']}/variants/generate",
                    headers=kt,
                    json={"count": 4, "seed": 7},
                )
            )
            now = datetime.now(UTC).replace(second=0, microsecond=0)
            sess = _ok(
                await client.post(
                    f"/api/v1/exams/{exam['id']}/sessions",
                    headers=kt,
                    json={
                        "code": "CA1",
                        "starts_at": (now - timedelta(minutes=5)).isoformat(),
                        "ends_at": (now + timedelta(minutes=90)).isoformat(),
                    },
                )
            )
            _ok(
                await client.post(
                    f"/api/v1/sessions/{sess['id']}/rooms",
                    headers=kt,
                    json={"room_ids": [r["id"] for r in rooms]},
                )
            )
            seats = _ok(
                await client.post(
                    f"/api/v1/sessions/{sess['id']}/allocate-seats",
                    headers=kt,
                    json={"class_groups": groups, "seed": 11, "time_limit_s": 15},
                )
            )
            users = _ok(await client.get("/api/v1/admin/users", headers=kt))
            proctor_ids = [
                u["id"] for u in users if any(g["role"] == "PROCTOR" for g in u["grants"])
            ]
            proctors = _ok(
                await client.post(
                    f"/api/v1/exams/{exam['id']}/assign-proctors",
                    headers=kt,
                    json={"session_ids": [sess["id"]], "proctor_user_ids": proctor_ids, "seed": 3},
                )
            )
            _ok(
                await client.post(
                    f"/api/v1/sessions/{sess['id']}/transitions",
                    headers=kt,
                    json={"action": "schedule"},
                )
            )
            out = {
                "org": "DEMO",
                "password": DEMO_PASSWORD,
                "session_id": sess["id"],
                "exam_id": exam["id"],
                "rooms": {r["code"]: r["id"] for r in rooms},
                "edge_activation_code": edge["activation_code"],
                "seat_report": seats,
                "proctors": proctors,
            }
        if not quiet:
            print("✓ Đã tạo dữ liệu demo (mô phỏng)")
            print("  Tổ chức: DEMO · Mật khẩu chung (chỉ dev):", DEMO_PASSWORD)
            print("  Tài khoản: admin, khaothi, truongdiem, gt01…gt05, hoidong, hoidong2, thanhtra")
            print("  Ca thi CA1:", out["session_id"], "· 60 thí sinh · 2 phòng · 4 mã đề")
            print("  Mã kích hoạt Edge 'edge-cs1' (24 giờ):", out["edge_activation_code"])
            for r in out["seat_report"]["rooms"]:
                print(
                    f"  Phòng {r['room_id'][:8]}…: {r['candidates']} TS, xung đột mã đề={r['variant_conflicts']}, cân bằng={r['variant_balance']}, {r['status']} ({r['solve_time_s']}s)"
                )
        return out
    finally:
        await c.stop()
