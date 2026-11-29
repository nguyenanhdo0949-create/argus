"""Chạy thử ĐẦU–CUỐI: Core thật (API + PostgreSQL + S3) ↔ Edge Agent thật (mô hình ONNX trên GPU).

Kịch bản (video mô phỏng 70 s, phát lặp):
  0–25 s   hai thí sinh ngồi ở ghế A1, A2 (đủ thời gian lập đường cơ sở, "vũ trang" V02)
  25–45 s  thí sinh A2 rời chỗ (không xin phép)     ⇒ kỳ vọng V02 + vụ việc gắn thí sinh A2
  45–55 s  A2 quay lại                               ⇒ V02 kết thúc
  55–70 s  ống kính bị che                           ⇒ kỳ vọng V16 + vụ việc CẤP PHÒNG
Sau đó kiểm tra trên Core: vụ việc, bằng chứng (clip + ảnh) đã VERIFIED (Core tự băm lại), heartbeat.

Chạy (API phải đang chạy: uv run argus serve):
    apps/edge-agent/.venv/Scripts/python scripts/e2e_edge.py
"""

from __future__ import annotations

import json
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8000"
PASSWORD = "Argus-Demo-2026!"  # noqa: S105 — mật khẩu demo của dữ liệu seed (chỉ môi trường dev)
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"
WORK = ROOT / "var" / "e2e"
FPS = 25


def ok(r: httpx.Response, code: int | None = None) -> dict:
    if (code and r.status_code != code) or r.status_code >= 400:
        raise SystemExit(
            f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text[:400]}"
        )
    return r.json() if r.content else {}


def login(c: httpx.Client, user: str) -> dict[str, str]:
    tok = ok(
        c.post(
            "/api/v1/auth/login", json={"org_code": "DEMO", "username": user, "password": PASSWORD}
        )
    )
    return {"Authorization": f"Bearer {tok['access_token']}"}


def make_video(path: Path) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """Cắt ảnh mẫu còn 2 người; trả khung gốc và điểm neo thân của 2 người (để hiệu chuẩn)."""
    from argus_vision.seats import body_anchor
    from argus_vision.yolo import YoloPose

    base = cv2.imread(str(SAMPLE))[:, :500].copy()
    people = sorted(
        [p for p in YoloPose(ROOT / "models" / "yolo11n-pose.onnx")(base) if p.score > 0.6],
        key=lambda p: p.box.x1,
    )
    assert len(people) == 2, f"cần đúng 2 người, thấy {len(people)}"
    anchors = [body_anchor(p) for p in people]
    hide = people[1].box
    rng = np.random.default_rng(11)
    h, w = base.shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (w, h))
    for i in range(70 * FPS):
        t = i / FPS
        if t >= 55:
            f = rng.integers(0, 6, base.shape).astype(np.uint8)  # che ống kính
        else:
            f = base.copy()
            if 25 <= t < 45:  # A2 rời chỗ: thay bằng nền (màu cột bên phải + nhiễu)
                x1, y1, x2, y2 = (int(v) for v in hide.as_tuple())
                fill = f[y1:y2, min(w - 1, x2 + 5) : min(w, x2 + 25)].mean(axis=(0, 1))
                f[y1:y2, x1:x2] = np.clip(
                    fill + rng.normal(0, 6, (y2 - y1, x2 - x1, 3)), 0, 255
                ).astype(np.uint8)
            f = np.clip(f.astype(np.int16) + rng.integers(-3, 4, f.shape), 0, 255).astype(np.uint8)
        vw.write(f)
    vw.release()
    return base, anchors


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    video = WORK / "scene.avi"
    base, anchors = make_video(video)
    tag = secrets.token_hex(2).upper()
    c = httpx.Client(base_url=API, timeout=60)
    admin, coord = login(c, "admin"), login(c, "khaothi")

    site = ok(
        c.post(
            "/api/v1/sites",
            headers=admin,
            json={"code": f"E2E{tag}", "name": f"Điểm thi E2E {tag}"},
        )
    )
    room = ok(
        c.post(
            "/api/v1/rooms",
            headers=admin,
            json={"site_id": site["id"], "code": f"E{tag}", "name": f"Phòng E2E {tag}"},
        )
    )
    seats = ok(
        c.put(f"/api/v1/rooms/{room['id']}/layout", headers=admin, json={"rows": 2, "cols": 2})
    )
    by_label = {s["label"]: s for s in (seats if isinstance(seats, list) else seats["seats"])}
    a1, a2, b1, b2 = (by_label[k] for k in ("A1", "A2", "B1", "B2"))
    cam = ok(
        c.post(
            "/api/v1/devices",
            headers=admin,
            json={
                "site_id": site["id"],
                "room_id": room["id"],
                "kind": "camera",
                "name": f"cam-{tag}",
                "stream_path": f"e2e/{tag}",
            },
        )
    )
    h, w = base.shape[:2]
    pts = [
        {"px": list(anchors[0]), "room_m": [a1["x_m"], a1["y_m"]]},
        {"px": list(anchors[1]), "room_m": [a2["x_m"], a2["y_m"]]},
        {"px": [anchors[0][0], anchors[0][1] + 200], "room_m": [b1["x_m"], b1["y_m"]]},
        {"px": [anchors[1][0], anchors[1][1] + 200], "room_m": [b2["x_m"], b2["y_m"]]},
    ]
    cal = ok(
        c.post(
            f"/api/v1/devices/{cam['id']}/calibrations",
            headers=admin,
            json={"image_width": w, "image_height": h, "points": pts},
        ),
        201,
    )
    print(f"• Hiệu chuẩn camera: sai số chiếu lại {cal['reprojection_error_m']} m")

    cands = [
        ok(
            c.post(
                "/api/v1/candidates",
                headers=coord,
                json={
                    "code": f"E{tag}{i}",
                    "full_name": f"Thí Sinh E2E {i}",
                    "class_group": "E2E",
                    "national_id": f"07920{secrets.randbelow(10**7):07d}",
                },
            )
        )
        for i in range(4)
    ]
    exam = ok(
        c.post(
            "/api/v1/exams",
            headers=coord,
            json={
                "code": f"E{tag}",
                "name": "E2E",
                "subject": "E2E",
                "question_count": 10,
                "option_count": 4,
                "answer_key": "ABCDABCDAB",
            },
        )
    )
    ok(
        c.post(
            f"/api/v1/exams/{exam['id']}/variants/generate",
            headers=coord,
            json={"count": 4, "seed": 1},
        )
    )
    now = datetime.now(UTC).replace(microsecond=0)
    sess = ok(
        c.post(
            f"/api/v1/exams/{exam['id']}/sessions",
            headers=coord,
            json={
                "code": "CA1",
                "starts_at": (now - timedelta(minutes=5)).isoformat(),
                "ends_at": (now + timedelta(minutes=85)).isoformat(),
            },
        )
    )
    ok(
        c.post(
            f"/api/v1/sessions/{sess['id']}/rooms", headers=coord, json={"room_ids": [room["id"]]}
        )
    )
    ok(
        c.post(
            f"/api/v1/sessions/{sess['id']}/allocate-seats",
            headers=coord,
            json={"candidate_ids": [x["id"] for x in cands], "seed": 5, "time_limit_s": 10},
        )
    )
    users = ok(c.get("/api/v1/admin/users", headers=admin))
    gt = next(
        u for u in (users if isinstance(users, list) else users["items"]) if u["username"] == "gt01"
    )
    ok(
        c.post(
            f"/api/v1/sessions/{sess['id']}/proctors",
            headers=coord,
            json={"room_id": room["id"], "user_id": gt["id"], "duty": "GT1"},
        ),
        201,
    )
    ok(
        c.post(
            f"/api/v1/sessions/{sess['id']}/transitions", headers=coord, json={"action": "schedule"}
        )
    )
    chief = login(c, "truongdiem")
    ok(
        c.post(
            f"/api/v1/sessions/{sess['id']}/transitions", headers=chief, json={"action": "start"}
        )
    )
    plan = ok(c.get(f"/api/v1/sessions/{sess['id']}/seat-plan", headers=coord))
    seat_of = {s["label"]: s for s in plan["rooms"][0]["seats"]}
    print(
        f"• Ca thi {sess['id']} IN_PROGRESS · A2 = {seat_of['A2'].get('candidate_code') or seat_of['A2']['candidate_id']}"
    )

    edge = ok(
        c.post(
            "/api/v1/edge-nodes",
            headers=admin,
            json={"site_id": site["id"], "name": f"edge-{tag.lower()}", "room_ids": [room["id"]]},
        )
    )

    sys.path.insert(0, str(ROOT / "apps" / "edge-agent" / "src"))
    from argus_edge.agent import EdgeAgent
    from argus_edge.client import CoreClient
    from argus_edge.models import load_models
    from argus_edge.settings import EdgeSettings
    from argus_edge.store import Store

    settings = EdgeSettings(
        core_url=API,
        name=edge["name"],
        data_dir=WORK / f"edge-{tag}",
        models_dir=ROOT / "models",
        source_overrides={cam["id"]: f"file:{video}"},
        heartbeat_s=5,
        state_refresh_s=3,
    )
    key = CoreClient(API, None).activate(edge["activation_code"])["api_key"]
    settings.save_key(key)
    models = load_models(settings.models_dir, settings.provider, facemesh=True, identity=True)
    agent = EdgeAgent(settings, CoreClient(API, key), Store(settings.data_dir / "edge.db"), models)
    print(f"• Edge '{settings.name}' chạy trên {agent.provider}; mô hình: {models.versions}")
    t0 = time.time()
    agent.run(max_seconds=88)
    # Gửi nốt bằng chứng còn lại (clip của sự kiện cuối có post-roll 6 s)
    for _ in range(20):
        agent.uplink.run_once()
        if agent.store.evidence_pending() == 0 and agent.store.pending() == 0:
            break
        time.sleep(1)
    print(
        f"• Edge dừng sau {time.time() - t0:.0f} s · thống kê gửi: {agent.uplink.stats} · thư chết: {agent.store.dead_count()}"
    )

    incs = ok(c.get(f"/api/v1/incidents?session_id={sess['id']}", headers=chief))
    summary = []
    for inc in incs:
        det = ok(c.get(f"/api/v1/incidents/{inc['id']}", headers=chief))
        ev_list = det.get("evidence") or []
        summary.append(
            {
                "family": inc["family"],
                "behaviors": inc["behaviors"],
                "seat": inc["seat_label"],
                "candidate": inc.get("candidate_code"),
                "severity": inc["severity"],
                "p": round(inc["p_cheat"], 3),
                "events": inc["event_count"],
                "evidence": [(e.get("kind"), e.get("status")) for e in ev_list],
            }
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    fam = {s["family"]: s for s in summary}
    checks = {
        "V02 vắng mặt gắn đúng ghế A2": "PRESENCE" in fam and fam["PRESENCE"]["seat"] == "A2",
        "V16 che camera là vụ việc cấp phòng": "TAMPER" in fam and fam["TAMPER"]["seat"] is None,
        "bằng chứng VERIFIED đã gắn vào vụ việc": any(
            st == "VERIFIED" for s in summary for _, st in s["evidence"]
        ),
        "không vụ việc ngoài kịch bản": set(fam) <= {"PRESENCE", "TAMPER"},
    }
    for name, passed in checks.items():
        print(("✓ " if passed else "✗ ") + name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
