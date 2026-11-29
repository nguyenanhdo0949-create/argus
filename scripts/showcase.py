"""Dữ liệu trình diễn (P7.2): ca thi ĐANG diễn ra cho ảnh chụp Console, video demo, landing page. CHỈ máy phát triển.

    py -3.12 -m uv run python scripts/showcase.py            # dựng lại CSDL argus_show + kịch bản (xóa bản cũ)
    py -3.12 -m uv run python scripts/showcase.py --serve    # chạy Core cổng 8000 trên CSDL argus_show (Console :3000 dùng)
    uv run python scripts/showcase.py --rebuild --serve --db argus_e2e --port 8030   # kiểm thử e2e (apps/web/e2e)

Kịch bản: tổ chức DEMO (seed.py — tên thí sinh tổng hợp ngẫu nhiên), 2 phòng × 2 camera, 60 thí sinh, ca CA1 bắt đầu 5
phút trước; Edge trực tuyến (CUDA); 57/60 thí sinh đã điểm danh; sự kiện do kịch bản sinh (KHÔNG có video/ảnh người
thật) mở các vụ việc ở đủ trạng thái: mới (điện thoại, nhìn bài), đã tiếp nhận (tài liệu), đã xác nhận (rời chỗ), đã
bỏ qua (giám thị đi ngang che camera); một sự kiện "thì thầm" dưới ngưỡng không mở vụ việc. Vụ điện thoại kèm hai
clip TỔNG HỢP (hình mẫu thử của ffmpeg, không có người) từ camera đầu phòng và cuối phòng cùng khoảng thời gian — phát
đồng bộ nhiều góc quay. Tài khoản: như seed demo.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import random
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DB = "argus_show"
OWNER = APP = ""
ENV: dict[str, str] = {}


def configure(db: str) -> None:
    """Chọn CSDL (và bucket S3 cùng tên) — trình diễn: argus_show; kiểm thử e2e: argus_e2e. Không bao giờ là `argus`."""
    global DB, OWNER, APP, ENV
    if db in ("argus", "argus_test") or not db.replace("_", "").isalnum():
        raise SystemExit(f"Không dùng CSDL {db!r} cho dữ liệu trình diễn")
    DB = db
    OWNER = f"postgresql+asyncpg://argus_owner:argus_owner_dev@127.0.0.1:5432/{DB}"
    APP = f"postgresql+asyncpg://argus_app:argus_app_dev@127.0.0.1:5432/{DB}"
    ENV = {
        "ARGUS_ENV": "dev",
        "ARGUS_DATABASE_URL": OWNER,
        "ARGUS_DATABASE_APP_URL": APP,
        "ARGUS_S3_BUCKET": DB.replace("_", "-"),
        "ARGUS_VALKEY_URL": "redis://:argus_valkey_dev@127.0.0.1:6379/2",
        "ARGUS_MODELS_DIR": str(ROOT / "models"),
    }


async def recreate_db() -> None:
    import asyncpg

    conn = await asyncpg.connect("postgresql://argus_owner:argus_owner_dev@127.0.0.1:5432/argus")
    try:
        await conn.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
        await conn.execute(f"CREATE DATABASE {DB} OWNER argus_owner")
        await conn.execute(f"GRANT CONNECT ON DATABASE {DB} TO argus_app")
    finally:
        await conn.close()


def synthetic_clip(pattern: str, seconds: int = 10) -> bytes:
    """Clip H.264 tổng hợp từ nguồn mẫu thử của ffmpeg (không có hình người) — thay video camera trong trình diễn."""
    import imageio_ffmpeg

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "clip.mp4"
        subprocess.run(  # noqa: S603 — ffmpeg đóng gói sẵn, tham số cố định
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"{pattern}=size=640x360:rate=10",
                "-t",
                str(seconds),
                "-c:v",
                "libx264",
                "-g",
                "10",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out),
            ],
            check=True,
        )
        return out.read_bytes()


def ok(r: Any) -> Any:
    if r.status_code >= 400:
        raise RuntimeError(
            f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text[:400]}"
        )
    return r.json() if r.content else None


async def scenario() -> None:
    import httpx
    from argus_api.container import Container
    from argus_api.main import create_app
    from argus_api.seed import DEMO_PASSWORD, seed_demo
    from argus_api.settings import Settings

    # Đọc .env như `argus serve` (biến môi trường ở ENV vẫn ưu tiên) ⇒ cùng KEK với máy chủ trình diễn — khác KEK thì
    # trường đã mã hóa (họ tên thí sinh…) không giải mã được và Console hiện "(dữ liệu đã bị hủy)"
    settings = Settings()
    out = await seed_demo(settings, quiet=True)
    c = Container.build(settings)
    app = create_app(settings, container=c)
    await c.start()
    now = datetime.now(UTC)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://show", timeout=120
        ) as cl:

            async def login(user: str) -> dict[str, str]:
                r = ok(
                    await cl.post(
                        "/api/v1/auth/login",
                        json={"org_code": "DEMO", "username": user, "password": DEMO_PASSWORD},
                    )
                )
                return {"Authorization": f"Bearer {r['access_token']}"}

            admin, chief = await login("admin"), await login("truongdiem")
            sid = out["session_id"]
            # Seed demo cố ý để phân công giám thị VÔ NGHIỆM (gt01 dạy đúng môn thi, gt02 chủ nhiệm lớp dự thi ⇒ chỉ
            # còn 3 người cho 4 suất — minh họa phần giải thích). Kịch bản trình diễn thêm một giám thị rồi phân công lại.
            from argus_api.bootstrap import create_user
            from argus_contracts import Role

            org_id = (await cl.get("/api/v1/auth/me", headers=admin)).json()["org_id"]
            await create_user(
                c,
                uuid.UUID(org_id),
                "gt06",
                "Giám thị 06",
                [Role.PROCTOR],
                DEMO_PASSWORD,
                must_change=False,
            )
            kt = await login("khaothi")
            users = ok(await cl.get("/api/v1/admin/users", headers=kt))
            proctor_ids = [
                u["id"] for u in users if any(g["role"] == "PROCTOR" for g in u["grants"])
            ]
            res = ok(
                await cl.post(
                    f"/api/v1/exams/{out['exam_id']}/assign-proctors",
                    headers=kt,
                    json={"session_ids": [sid], "proctor_user_ids": proctor_ids, "seed": 3},
                )
            )
            if res.get("status") not in ("OPTIMAL", "FEASIBLE"):
                raise RuntimeError(f"Phân công giám thị: {res.get('status')} {res.get('reasons')}")
            act = ok(
                await cl.post(
                    "/api/v1/edge/activate",
                    json={"activation_code": out["edge_activation_code"], "version": "2.0.0"},
                )
            )
            edge = {"X-Edge-Key": act["api_key"]}
            name = act["name"]
            devices = ok(await cl.get("/api/v1/devices", headers=admin))
            cams = [
                {"camera_id": d["id"], "fps": 7.8, "status": "OK", "latency_ms": 72.0}
                for d in devices
                if d["kind"] == "camera"
            ]
            ok(
                await cl.post(
                    "/api/v1/edge/heartbeat",
                    headers=edge,
                    json={
                        "edge_node": name,
                        "version": "2.0.0",
                        "at": now.isoformat(),
                        "mode": "NORMAL",
                        "execution_provider": "CUDAExecutionProvider",
                        "queue_depth": 0,
                        "cameras": cams,
                        "gpu_util": 0.41,
                    },
                )
            )

            # Điểm danh 57/60 rồi bắt đầu ca
            plan = ok(await cl.get(f"/api/v1/sessions/{sid}/seat-plan", headers=chief))
            seats = {(r["code"], s["label"]): s for r in plan["rooms"] for s in r["seats"]}
            room_id = {r["code"]: r["room_id"] for r in plan["rooms"]}
            ok(
                await cl.post(
                    f"/api/v1/sessions/{sid}/transitions",
                    headers=chief,
                    json={"action": "open_checkin"},
                )
            )
            absent = {("A101", "F6"), ("A102", "F5"), ("A102", "E6")}
            for key, s in seats.items():
                if key in absent:
                    continue
                ok(
                    await cl.post(
                        f"/api/v1/sessions/{sid}/check-in/manual",
                        headers=chief,
                        json={
                            "candidate_code": s["candidate_code"],
                            "notes": "Đối chiếu thẻ sinh viên (dữ liệu mô phỏng)",
                        },
                    )
                )
            ok(
                await cl.post(
                    f"/api/v1/sessions/{sid}/transitions", headers=chief, json={"action": "start"}
                )
            )

            seq = iter(range(1, 10_000))

            def ev(
                room: str,
                seat: str | None,
                behavior: str,
                state: str,
                ago_s: float,
                conf: float,
                log_lr: float,
                features: dict[str, Any],
                *,
                p: float | None = None,
                dur: float | None = None,
                event_id: str | None = None,
            ) -> dict[str, Any]:
                s = seats.get((room, seat)) if seat else None
                start = now - timedelta(seconds=ago_s)
                return {
                    "schema": "argus.detection_event.v1",
                    "event_id": event_id or str(uuid.uuid4()),
                    "edge_node": name,
                    "seq": next(seq),
                    "session_id": sid,
                    "room_id": room_id[room],
                    "seat_id": s["seat_id"] if s else None,
                    "seat_label": seat,
                    "candidate_id": s["candidate_id"] if s else None,
                    "behavior": behavior,
                    "state": state,
                    "ts_start": start.isoformat(),
                    "ts_end": (start + timedelta(seconds=dur)).isoformat()
                    if state == "ENDED" and dur
                    else None,
                    "confidence": conf,
                    "log_lr": log_lr,
                    "p_candidate": p,
                    "features": features,
                    "model_versions": {
                        "pose": "yolo11n-pose+fp16@b41ffa81e41a",
                        "roi_detector": "yolo11s-roi320+fp16@1d6b106ec26c",
                    },
                }

            back_cam = next(
                d["id"]
                for d in devices
                if d["kind"] == "camera"
                and d["role"] == "room_back"
                and d["room_id"] == room_id["A102"]
            )
            v16 = str(uuid.uuid4())
            v02 = str(uuid.uuid4())
            events = [
                ev(
                    "A102",
                    None,
                    "V16_CAMERA_TAMPER",
                    "ACTIVE",
                    205,
                    0.93,
                    3.1,
                    {"kind": "occluded", "camera_id": back_cam},
                    event_id=v16,
                ),
                ev(
                    "A102",
                    None,
                    "V16_CAMERA_TAMPER",
                    "ENDED",
                    205,
                    0.93,
                    3.1,
                    {"kind": "occluded", "camera_id": back_cam, "duration_s": 3.4},
                    dur=3.4,
                    event_id=v16,
                ),
                ev(
                    "A101",
                    "E1",
                    "V02_ABSENCE",
                    "ACTIVE",
                    170,
                    0.88,
                    2.4,
                    {"reason": "seat_empty"},
                    event_id=v02,
                ),
                ev(
                    "A101",
                    "E1",
                    "V02_ABSENCE",
                    "ENDED",
                    170,
                    0.88,
                    2.4,
                    {"reason": "seat_empty", "duration_s": 41.0},
                    dur=41.0,
                    event_id=v02,
                ),
                ev(
                    "A102",
                    "D5",
                    "V07_NOTES",
                    "ACTIVE",
                    96,
                    0.78,
                    2.2,
                    {
                        "object": "book",
                        "det_score": 0.74,
                        "hands_hidden": True,
                        "head_down_deg": 38,
                    },
                ),
                ev(
                    "A102",
                    "B2",
                    "V09_TALKING",
                    "ACTIVE",
                    64,
                    0.52,
                    0.8,
                    {"with": "B3", "mouth": 0.31, "mutual_facing": False},
                    p=0.31,
                ),
                ev(
                    "A101",
                    "B2",
                    "V08_LOOKING_AT_NEIGHBOR",
                    "ACTIVE",
                    48,
                    0.71,
                    1.6,
                    {"toward": "B3", "yaw_dev_deg": 47, "duration_s": 6.2},
                    p=0.63,
                ),
                ev(
                    "A101",
                    "C4",
                    "V04_PHONE_USE",
                    "ACTIVE",
                    21,
                    0.91,
                    3.2,
                    {
                        "object": "phone",
                        "det_score": 0.88,
                        "in_hand": True,
                        "head_down_deg": 32,
                        "duration_s": 4.6,
                    },
                ),
            ]
            ok(
                await cl.post(
                    "/api/v1/edge/events",
                    headers=edge,
                    json={"edge_node": name, "sent_at": now.isoformat(), "events": events},
                )
            )

            # Bằng chứng nhiều góc quay cho vụ điện thoại C4 (P3.4): mỗi camera của A101 một clip tổng hợp 10 giây,
            # cùng khoảng thời gian; đi đúng luồng Edge: URL ký → tải thẳng lên kho → Core tự băm lại → sự kiện kèm theo
            phone_at = now - timedelta(seconds=21)
            a101_cams = {
                d["role"]: d["id"]
                for d in devices
                if d["kind"] == "camera" and d["room_id"] == room_id["A101"]
            }
            refs = []
            t_from, t_to = phone_at - timedelta(seconds=4), phone_at + timedelta(seconds=6)
            for role, pattern in (("room_front", "testsrc2"), ("room_back", "mandelbrot")):
                data = synthetic_clip(pattern)
                digest = hashlib.sha256(data).hexdigest()
                pre = ok(
                    await cl.post(
                        "/api/v1/edge/evidence/presign",
                        headers=edge,
                        json={
                            "session_id": sid,
                            "kind": "clip",
                            "content_type": "video/mp4",
                            "size": len(data),
                            "sha256": digest,
                            "captured_from": t_from.isoformat(),
                            "captured_to": t_to.isoformat(),
                            "camera_id": a101_cams[role],
                        },
                    )
                )
                async with httpx.AsyncClient(timeout=60) as raw:
                    (
                        await raw.put(pre["upload_url"], content=data, headers=pre["headers"])
                    ).raise_for_status()
                done = ok(
                    await cl.post(
                        f"/api/v1/edge/evidence/{pre['evidence_id']}/complete", headers=edge
                    )
                )
                if done.get("status") != "VERIFIED":
                    raise RuntimeError(f"Bằng chứng trình diễn không xác minh được: {done}")
                refs.append(
                    {
                        "type": "clip",
                        "storage_key": pre["storage_key"],
                        "sha256": digest,
                        "size": len(data),
                        "mime": "video/mp4",
                        "captured_from": t_from.isoformat(),
                        "captured_to": t_to.isoformat(),
                        "camera_id": a101_cams[role],
                    }
                )
            follow = ev(
                "A101",
                "C4",
                "V04_PHONE_USE",
                "UPDATED",
                21,
                0.91,
                3.2,
                {"object": "phone", "det_score": 0.88, "in_hand": True},
            )
            follow["evidence"] = refs
            ok(
                await cl.post(
                    "/api/v1/edge/events",
                    headers=edge,
                    json={"edge_node": name, "sent_at": now.isoformat(), "events": [follow]},
                )
            )

            # Tín hiệu tổng hợp theo phút (P3.3) — Edge gửi mức tổng hợp này cho mọi thí sinh có mặt. Thí sinh
            # bình thường: chú ý lệch thấp; C4 (điện thoại) và B2 (nhìn bài) tăng dần tới phút mở vụ việc.
            rng = random.Random(7)  # noqa: S311 — dữ liệu trình diễn tái lập được, không phải mật mã
            first = (now - timedelta(minutes=5)).replace(second=0, microsecond=0)
            minutes = [first + timedelta(minutes=k) for k in range(6)]
            special = {
                ("A101", "C4"): [
                    (0.05, 0.10),
                    (0.06, 0.12),
                    (0.18, 0.35),
                    (0.42, 0.68),
                    (0.55, 0.91),
                    (0.38, 0.91),
                ],
                ("A101", "B2"): [
                    (0.04, 0.08),
                    (0.08, 0.15),
                    (0.21, 0.40),
                    (0.33, 0.63),
                    (0.25, 0.63),
                    (0.12, 0.63),
                ],
            }
            signals = []
            for key, s in seats.items():
                if key in absent or not s.get("candidate_id"):
                    continue
                for k, minute in enumerate(minutes):
                    off, top = (
                        special.get(key, [])[k]
                        if key in special
                        else (rng.uniform(0.01, 0.07), rng.uniform(0.02, 0.12))
                    )
                    signals.append(
                        {
                            "session_id": sid,
                            "candidate_id": s["candidate_id"],
                            "minute": minute.isoformat(),
                            "present_ratio": 1.0 if k < 5 else round(rng.uniform(0.92, 1.0), 2),
                            "attention_off_ratio": round(off, 3),
                            "max_p": round(top, 3),
                            "events": 1 if key in special and k >= 3 else 0,
                        }
                    )
            await cl.post("/api/v1/edge/signals", headers=edge, json=signals)

            incs = ok(await cl.get("/api/v1/incidents", headers=chief, params={"session_id": sid}))
            items = incs["items"] if isinstance(incs, dict) else incs

            def find(behavior: str) -> str:
                return next(i["id"] for i in items if behavior in i["behaviors"])

            async def action(inc: str, body: dict[str, Any]) -> None:
                ok(await cl.post(f"/api/v1/incidents/{inc}/actions", headers=chief, json=body))

            tamper = find("V16_CAMERA_TAMPER")
            await action(tamper, {"action": "acknowledge"})
            await action(
                tamper,
                {
                    "action": "dismiss",
                    "reason_code": "allowed_behavior",
                    "notes": "Giám thị đi ngang che camera sau khoảng 3 giây, camera hoạt động bình thường",
                },
            )
            absence = find("V02_ABSENCE")
            await action(absence, {"action": "acknowledge"})
            await action(
                absence,
                {
                    "action": "confirm",
                    "reason_code": "witnessed",
                    "witnessed": True,
                    "notes": "Thí sinh rời phòng không xin phép 41 giây, đã ghi nhận",
                },
            )
            await action(
                find("V07_NOTES"), {"action": "acknowledge", "notes": "Giám thị 2 đang tới ghế D5"}
            )
            print(f"✓ Dữ liệu trình diễn sẵn sàng trên CSDL {DB} — ca {sid}")
            print(
                "  Chạy Core: py -3.12 -m uv run python scripts/showcase.py --serve   ·   Console: http://localhost:3000"
            )
    finally:
        await c.stop()


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--serve", action="store_true", help="Chạy Core trên CSDL trình diễn")
    ap.add_argument(
        "--rebuild", action="store_true", help="Cùng --serve: dựng lại dữ liệu rồi mới chạy"
    )
    ap.add_argument("--db", default="argus_show", help="Tên CSDL (mặc định argus_show)")
    ap.add_argument("--port", type=int, default=8000, help="Cổng Core khi --serve (mặc định 8000)")
    a = ap.parse_args()
    configure(a.db)
    os.environ.update(ENV)
    if not a.serve or a.rebuild:
        from argus_api.db.migrate import upgrade

        asyncio.run(recreate_db())
        upgrade(OWNER)
        asyncio.run(scenario())
    if a.serve:
        from argus_api.cli import app

        sys.argv = ["argus", "serve", "--port", str(a.port)]
        app()


if __name__ == "__main__":
    main()
