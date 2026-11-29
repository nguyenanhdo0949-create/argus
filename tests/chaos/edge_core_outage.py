"""Chaos test Edge ↔ Core (P6.4): mất mạng, Core ngừng hẳn — sự kiện có tới đủ và đúng một lần không, sau bao lâu?

Dùng ĐÚNG thành phần của Edge (Store SQLite + Uplink + CoreClient) gửi tới Core thật qua một proxy TCP có thể cắt:
  0–20 s bình thường → 20–50 s MẤT MẠNG (proxy từ chối kết nối) → 50–80 s khôi phục
  → 80–105 s CORE NGỪNG (docker stop) → khởi động lại → chờ hàng đợi rỗng.
Kiểm chứng trực tiếp trong PostgreSQL: số sự kiện của lượt chạy == số đã sinh, không trùng.

    py -3.12 -m uv run python tests/load/setup_load.py --api http://127.0.0.1:8030 --rooms 5   # nếu chưa có ca thử
    apps/edge-agent/.venv/Scripts/python tests/chaos/edge_core_outage.py --container argus-api-load --api-port 8030
"""

from __future__ import annotations

import argparse
import contextlib
import json
import select
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from argus_contracts import Behavior, DetectionEvent, EventState
from argus_contracts.ids import uuid7
from argus_edge.client import CoreClient
from argus_edge.store import Store
from argus_edge.uplink import Uplink

ROOT = Path(__file__).resolve().parents[2]


class Proxy:
    """Proxy TCP một chiều đơn giản; cut() đóng cổng nghe + mọi kết nối (máy khách nhận "connection refused")."""

    def __init__(self, listen: int, upstream: int) -> None:
        self.listen, self.upstream = listen, upstream
        self._srv: socket.socket | None = None
        self._conns: list[socket.socket] = []
        self._lock = threading.Lock()
        self.restore()

    def restore(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.listen))
        srv.listen(64)
        self._srv = srv
        threading.Thread(target=self._accept, args=(srv,), daemon=True).start()

    def cut(self) -> None:
        with self._lock:
            if self._srv:
                self._srv.close()
                self._srv = None
            for c in self._conns:
                with contextlib.suppress(OSError):
                    c.close()
            self._conns.clear()

    def _accept(self, srv: socket.socket) -> None:
        while True:
            try:
                cli, _ = srv.accept()
            except OSError:
                return
            try:
                up = socket.create_connection(("127.0.0.1", self.upstream), timeout=3)
            except OSError:
                cli.close()  # Core ngừng: kết nối bị đóng ngay
                continue
            with self._lock:
                self._conns += [cli, up]
            threading.Thread(target=self._pipe, args=(cli, up), daemon=True).start()

    def _pipe(self, a: socket.socket, b: socket.socket) -> None:
        try:
            while True:
                r, _, _ = select.select([a, b], [], [], 1.0)
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        return
                    (b if s is a else a).sendall(data)
        except OSError:
            return
        finally:
            for s in (a, b):
                with contextlib.suppress(OSError):
                    s.close()


def psql(sql: str) -> str:
    cmd = [
        "docker",
        "exec",
        "argus-dev-postgres-1",
        "sh",
        "-c",
        f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "{sql}"',
    ]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--container", default="argus-api-load")
    ap.add_argument("--api-port", type=int, default=8030)
    ap.add_argument("--proxy-port", type=int, default=18030)
    ap.add_argument("--rate", type=float, default=5.0, help="sự kiện/giây")
    a = ap.parse_args()

    fx = json.loads((ROOT / "var" / "load" / "fixture.json").read_text("utf-8"))
    edge = fx["edges"][0]
    run = uuid.uuid4().hex[:12]
    proxy = Proxy(a.proxy_port, a.api_port)
    store = Store(Path(tempfile.mkdtemp(prefix="argus-chaos-")) / "edge.db")
    up = Uplink(
        CoreClient(f"http://127.0.0.1:{a.proxy_port}", edge["api_key"], timeout_s=3),
        store,
        edge["name"],
        batch_max=200,
    )
    produced, stop, timeline = 0, threading.Event(), []
    t0 = time.monotonic()

    def producer() -> None:
        nonlocal produced
        while not stop.is_set():
            ev = DetectionEvent(
                event_id=uuid7(),
                edge_node=edge["name"],
                seq=store.next_seq(),
                session_id=fx["session_id"],
                room_id=edge["room_id"],
                behavior=Behavior.V16_CAMERA_TAMPER,
                state=EventState.UPDATED,
                ts_start=datetime.now(UTC) - timedelta(seconds=1),
                confidence=0.9,
                log_lr=2.0,
                features={"chaos_run": run},
                model_versions={"chaos": "1"},
            )
            store.put("event", ev.model_dump(mode="json", by_alias=True), ref=str(ev.event_id))
            produced += 1
            stop.wait(1.0 / a.rate)

    def uplink() -> None:
        while not stop.is_set():
            up.run_once()
            stop.wait(0.5)

    def mark(label: str) -> None:
        timeline.append(
            {"t": round(time.monotonic() - t0, 1), "event": label, "queue": store.pending("event")}
        )
        print(f"[{timeline[-1]['t']:6.1f}s] {label:<28} hàng đợi={timeline[-1]['queue']}")

    def wait_drain(label: str, limit: float = 600.0) -> float:
        start = time.monotonic()
        while store.pending("event") > 0 and time.monotonic() - start < limit:
            time.sleep(0.5)
        took = round(time.monotonic() - start, 1)
        mark(f"{label} (xả hàng đợi {took}s)")
        return took

    threads = [
        threading.Thread(target=producer, daemon=True),
        threading.Thread(target=uplink, daemon=True),
    ]
    for th in threads:
        th.start()
    mark("bắt đầu")
    time.sleep(20)
    mark("MẤT MẠNG")
    proxy.cut()
    time.sleep(30)
    peak_net = store.pending("event")
    proxy.restore()
    mark("mạng có lại")
    drain_net = wait_drain("đã gửi bù sau mất mạng")
    time.sleep(max(0.0, 80 - (time.monotonic() - t0)))
    mark("CORE NGỪNG (docker stop)")
    subprocess.run(["docker", "stop", "-t", "5", a.container], capture_output=True, check=True)
    time.sleep(25)
    peak_core = store.pending("event")
    subprocess.run(["docker", "start", a.container], capture_output=True, check=True)
    while not healthy(a.api_port):
        time.sleep(1)
    mark("Core chạy lại")
    stop.set()  # ngừng sinh để đếm chính xác; uplink tiếp tục trong wait_drain
    for th in threads:
        th.join(timeout=5)
    drain_core_start = time.monotonic()
    while store.pending("event") > 0 and time.monotonic() - drain_core_start < 900:
        up.run_once()
        time.sleep(0.5)
    drain_core = round(time.monotonic() - drain_core_start, 1)
    mark(f"đã gửi bù sau Core ngừng (xả hàng đợi {drain_core}s)")
    proxy.cut()

    got = (
        psql(
            f"SELECT set_config('app.is_platform','on',false) IS NOT NULL, count(*), count(DISTINCT event_id) "
            f"FROM detection_event WHERE features->>'chaos_run' = '{run}'"
        )
        .splitlines()[-1]
        .split("|")
    )
    total, distinct = int(got[1]), int(got[2])
    result = {
        "run": run,
        "produced": produced,
        "core_rows": total,
        "core_distinct": distinct,
        "dead_letters": store.dead_count(),
        "uplink": up.stats,
        "queue_peak_network_loss": peak_net,
        "drain_s_after_network": drain_net,
        "queue_peak_core_down": peak_core,
        "drain_s_after_core": drain_core,
        "timeline": timeline,
    }
    out = ROOT / "var" / "chaos" / f"edge-core-outage-{run}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    ok = total == produced == distinct and result["dead_letters"] == 0
    print(
        f"\n{'ĐẠT' if ok else 'KHÔNG ĐẠT'}: sinh {produced} · Core có {total} (khác nhau {distinct}) · thư chết {result['dead_letters']} → {out.relative_to(ROOT)}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
