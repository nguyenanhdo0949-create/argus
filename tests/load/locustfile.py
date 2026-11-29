"""Load test Core API (P6.3) — mô phỏng một ngày thi: Edge gửi sự kiện + heartbeat, nhân viên theo dõi Console.

    py -3.12 -m uv run python tests/load/setup_load.py --rooms 50
    py -3.12 -m uv tool run --from locust==2.32.4 locust -f tests/load/locustfile.py --headless -u 60 -r 10 -t 3m --csv var/load/run

Tỷ lệ người dùng: 5 EdgeUser : 1 ConsoleUser (một phòng ~ một Edge; mỗi điểm thi vài cán bộ theo dõi).
- EdgeUser: lô sự kiện mỗi ~2 s (1–4 sự kiện, đủ vòng đời ACTIVE → UPDATED → ENDED), heartbeat mỗi ~15 s, cấu hình mỗi ~60 s.
- ConsoleUser (trưởng điểm thi): danh sách ca, chi tiết ca, vụ việc của ca, sơ đồ chỗ ngồi — mỗi 1–3 s.
Đăng nhập Console MỘT lần cho cả bài test (chia sẻ token) để không chạm giới hạn chống dò mật khẩu.
"""

from __future__ import annotations

import itertools
import json
import os
import random
import re
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from locust import HttpUser, between, constant_pacing, events, task

FIXTURE = Path(__file__).resolve().parents[2] / "var" / "load" / "fixture.json"
FX = json.loads(FIXTURE.read_text("utf-8"))
API = os.environ.get(
    "ARGUS_LOAD_API", FX["api"]
)  # đích đo: Core dev (8020) hoặc image phát hành (8030)
_edge_iter = itertools.cycle(FX["edges"])
_edge_lock = threading.Lock()
_token: dict[str, str] = {}
BEHAVIORS = ["V02_ABSENCE", "V03_EXTRA_PERSON", "V04_PHONE_USE", "V16_CAMERA_TAMPER"]


def _now() -> datetime:
    return datetime.now(UTC)


def _demo_password() -> str:
    """Mật khẩu chung của dữ liệu seed DEV — đọc từ mã seed (không lặp lại hằng số, không in ra)."""
    src = (FIXTURE.parents[2] / "apps" / "api" / "src" / "argus_api" / "seed.py").read_text("utf-8")
    m = re.search(r'^DEMO_PASSWORD\s*=\s*"([^"]+)"', src, re.M)
    if not m:
        raise RuntimeError("Không đọc được mật khẩu demo từ seed.py")
    return m.group(1)


_login_lock = threading.Lock()


def _login(stale: str | None = None) -> None:
    """Đăng nhập (dùng chung token cho mọi ConsoleUser). Token truy cập hết hạn sau 15 phút ⇒ đăng nhập lại khi 401
    — bản đầu không làm việc này nên soak 30 phút có ~9.000 lỗi 401 giả từ phút 15."""
    import requests

    with _login_lock:
        if stale is not None and _token.get("Authorization") != stale:
            return  # luồng khác đã đăng nhập lại
        r = requests.post(
            f"{API}/api/v1/auth/login",
            json={"org_code": "DEMO", "username": "truongdiem", "password": _demo_password()},
            timeout=30,
        )
        r.raise_for_status()
        _token["Authorization"] = f"Bearer {r.json()['access_token']}"


@events.test_start.add_listener
def _on_start(environment, **_kw) -> None:
    _login()


class EdgeUser(HttpUser):
    weight = 5
    wait_time = constant_pacing(2)
    host = API

    def on_start(self) -> None:
        with _edge_lock:
            self.edge = next(_edge_iter)
        self.h = {"X-Edge-Key": self.edge["api_key"]}
        self.seq = random.randint(0, 10_000) * 1000
        self.open: dict[str, tuple[str, datetime]] = {}  # episode → (hành vi, bắt đầu)

    def _event(self, behavior: str, state: str, start: datetime) -> dict:
        self.seq += 1
        conf = round(random.uniform(0.55, 0.97), 3)
        return {
            "schema": "argus.detection_event.v1",
            "event_id": str(uuid.uuid4()),
            "edge_node": self.edge["name"],
            "seq": self.seq,
            "session_id": FX["session_id"],
            "room_id": self.edge["room_id"],
            "behavior": behavior,
            "state": state,
            "ts_start": start.isoformat(),
            "ts_end": _now().isoformat() if state == "ENDED" else None,
            "confidence": conf,
            "log_lr": round(random.uniform(0.5, 4.0), 3),
            "features": {"load_test": True},
            "model_versions": {"pose": "load-test"},
        }

    @task(10)
    def events_batch(self) -> None:
        evs = []
        for _ in range(random.randint(1, 4)):
            if self.open and random.random() < 0.6:
                ep = random.choice(list(self.open))
                beh, start = self.open[ep]
                state = "ENDED" if random.random() < 0.3 else "UPDATED"
                if state == "ENDED":
                    self.open.pop(ep)
                evs.append(self._event(beh, state, start))
            else:
                beh, start = (
                    random.choice(BEHAVIORS),
                    _now() - timedelta(seconds=random.randint(1, 20)),
                )
                self.open[str(uuid.uuid4())] = (beh, start)
                evs.append(self._event(beh, "ACTIVE", start))
        self.client.post(
            "/api/v1/edge/events",
            json={"edge_node": self.edge["name"], "sent_at": _now().isoformat(), "events": evs},
            headers=self.h,
            name="edge: lô sự kiện",
        )

    @task(1)
    def heartbeat(self) -> None:
        cams = [
            {"camera_id": f"cam-{i}", "fps": 7.5, "status": "OK", "latency_ms": 60.0}
            for i in range(2)
        ]
        self.client.post(
            "/api/v1/edge/heartbeat",
            json={
                "edge_node": self.edge["name"],
                "version": "load",
                "at": _now().isoformat(),
                "mode": "NORMAL",
                "execution_provider": "DmlExecutionProvider",
                "queue_depth": 0,
                "cameras": cams,
            },
            headers=self.h,
            name="edge: heartbeat",
        )

    @task(1)
    def config(self) -> None:
        if random.random() < 0.3:
            self.client.get("/api/v1/edge/config", headers=self.h, name="edge: cấu hình")


class ConsoleUser(HttpUser):
    weight = 1
    wait_time = between(1, 3)
    host = API

    def _get(self, path: str, name: str) -> None:
        with self.client.get(path, headers=dict(_token), name=name, catch_response=True) as r:
            if r.status_code == 401:  # token hết hạn ⇒ đăng nhập lại một lần rồi thử lại
                r.success()
                _login(stale=r.request.headers.get("Authorization"))
                self.client.get(path, headers=dict(_token), name=name)

    @task(3)
    def incidents(self) -> None:
        self._get(f"/api/v1/incidents?session_id={FX['session_id']}", "console: vụ việc của ca")

    @task(2)
    def session(self) -> None:
        self._get(f"/api/v1/sessions/{FX['session_id']}", "console: chi tiết ca")

    @task(1)
    def sessions(self) -> None:
        self._get("/api/v1/sessions", "console: danh sách ca")

    @task(1)
    def seat_plan(self) -> None:
        self._get(f"/api/v1/sessions/{FX['session_id']}/seat-plan", "console: sơ đồ chỗ ngồi")
