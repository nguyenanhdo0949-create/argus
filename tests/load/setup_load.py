"""Dựng dữ liệu cho load test Core (P6.3): một ca thi ĐANG DIỄN RA, N phòng, mỗi phòng một Edge đã kích hoạt.

    py -3.12 -m uv run python tests/load/setup_load.py --rooms 50
    py -3.12 -m uv run python tests/load/setup_load.py --teardown      # kết thúc ca, thu hồi Edge thử

Ghi `var/load/fixture.json` (khóa API Edge thử — thư mục var/ không commit). Chỉ dùng với dữ liệu seed DEMO ở dev.
"""

from __future__ import annotations

import argparse
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from argus_api.seed import DEMO_PASSWORD

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "var" / "load" / "fixture.json"


def ok(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        raise SystemExit(
            f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text[:300]}"
        )
    return r.json() if r.content else {}


def login(c: httpx.Client, user: str) -> dict[str, str]:
    tok = ok(
        c.post(
            "/api/v1/auth/login",
            json={"org_code": "DEMO", "username": user, "password": DEMO_PASSWORD},
        )
    )
    return {"Authorization": f"Bearer {tok['access_token']}"}


def setup(api: str, rooms: int) -> None:
    tag = secrets.token_hex(2).upper()
    with httpx.Client(base_url=api, timeout=120) as c:
        admin, coord, chief = login(c, "admin"), login(c, "khaothi"), login(c, "truongdiem")
        site = ok(
            c.post(
                "/api/v1/sites",
                headers=admin,
                json={"code": f"LT{tag}", "name": f"Điểm thi tải {tag}"},
            )
        )
        room_ids = [
            ok(
                c.post(
                    "/api/v1/rooms",
                    headers=admin,
                    json={
                        "site_id": site["id"],
                        "code": f"L{tag}{i:03d}",
                        "name": f"Phòng tải {i}",
                    },
                )
            )["id"]
            for i in range(rooms)
        ]
        exam = ok(
            c.post(
                "/api/v1/exams",
                headers=coord,
                json={
                    "code": f"LT{tag}",
                    "name": "Load test",
                    "subject": "LT",
                    "question_count": 10,
                    "option_count": 4,
                    "answer_key": "ABCDABCDAB",
                },
            )
        )
        now = datetime.now(UTC)
        sess = ok(
            c.post(
                f"/api/v1/exams/{exam['id']}/sessions",
                headers=coord,
                json={
                    "code": "CA1",
                    "starts_at": (now - timedelta(minutes=5)).isoformat(),
                    "ends_at": (now + timedelta(hours=6)).isoformat(),
                },
            )
        )
        ok(
            c.post(
                f"/api/v1/sessions/{sess['id']}/rooms", headers=coord, json={"room_ids": room_ids}
            )
        )
        ok(
            c.post(
                f"/api/v1/sessions/{sess['id']}/transitions",
                headers=coord,
                json={"action": "schedule"},
            )
        )
        ok(
            c.post(
                f"/api/v1/sessions/{sess['id']}/transitions",
                headers=chief,
                json={"action": "start"},
            )
        )
        edges = []
        for i, rid in enumerate(room_ids):
            e = ok(
                c.post(
                    "/api/v1/edge-nodes",
                    headers=admin,
                    json={
                        "site_id": site["id"],
                        "name": f"lt-{tag.lower()}-{i:03d}",
                        "room_ids": [rid],
                    },
                )
            )
            act = ok(
                c.post(
                    "/api/v1/edge/activate",
                    json={"activation_code": e["activation_code"], "version": "load"},
                )
            )
            edges.append(
                {"id": e["id"], "name": e["name"], "room_id": rid, "api_key": act["api_key"]}
            )
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(
        json.dumps(
            {"api": api, "session_id": sess["id"], "site_id": site["id"], "edges": edges}, indent=1
        ),
        "utf-8",
    )
    print(
        f"✓ Ca {sess['id']} đang diễn ra · {rooms} phòng · {len(edges)} Edge → {FIXTURE.relative_to(ROOT)}"
    )


def teardown() -> None:
    fx = json.loads(FIXTURE.read_text("utf-8"))
    with httpx.Client(base_url=fx["api"], timeout=120) as c:
        admin, chief = login(c, "admin"), login(c, "truongdiem")
        r = c.post(
            f"/api/v1/sessions/{fx['session_id']}/transitions",
            headers=chief,
            json={"action": "end"},
        )
        print("kết thúc ca:", r.status_code)
        revoked = sum(
            c.post(f"/api/v1/edge-nodes/{e['id']}/revoke", headers=admin).status_code == 200
            for e in fx["edges"]
        )
    print(f"thu hồi {revoked}/{len(fx['edges'])} Edge thử")
    FIXTURE.unlink()


def cleanup_orphans(api: str) -> None:
    """Dọn dữ liệu thử còn sót (lần dựng bị ngắt): thu hồi Edge `lt-*`, kết thúc ca của đề `LT*` đang diễn ra."""
    with httpx.Client(base_url=api, timeout=120) as c:
        admin, chief = login(c, "admin"), login(c, "truongdiem")
        edges = ok(c.get("/api/v1/edge-nodes", headers=admin))
        edges = edges if isinstance(edges, list) else edges.get("items", [])
        n = sum(
            c.post(f"/api/v1/edge-nodes/{e['id']}/revoke", headers=admin).status_code == 200
            for e in edges
            if e["name"].startswith("lt-") and e["status"] != "REVOKED"
        )
        sess = ok(c.get("/api/v1/sessions", headers=chief))
        sess = sess if isinstance(sess, list) else sess.get("items", [])
        m = sum(
            c.post(
                f"/api/v1/sessions/{x['id']}/transitions", headers=chief, json={"action": "end"}
            ).status_code
            == 200
            for x in sess
            if str(x.get("exam_code", "")).startswith("LT") and x["status"] == "IN_PROGRESS"
        )
    print(f"thu hồi {n} Edge thử, kết thúc {m} ca thử")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--rooms", type=int, default=50)
    ap.add_argument("--teardown", action="store_true")
    ap.add_argument("--cleanup-orphans", action="store_true")
    a = ap.parse_args()
    if a.cleanup_orphans:
        cleanup_orphans(a.api)
    elif a.teardown:
        teardown()
    else:
        setup(a.api, a.rooms)
