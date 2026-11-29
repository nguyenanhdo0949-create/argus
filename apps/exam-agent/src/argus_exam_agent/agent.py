"""Vòng kiểm tra của tác tử: chụp trạng thái → so với lần trước → sự kiện telemetry → gửi Core.

Báo theo CẠNH (lúc bắt đầu xuất hiện) để không lặp vô ích, nhắc lại mỗi `reminder_s` nếu vẫn còn
(Core gộp vào cùng vụ việc). Gửi bằng token phiên thi của chính thí sinh (như ứng dụng thi trên web).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from argus_exam_agent import __version__
from argus_exam_agent.probes import Snapshot, SystemProbe
from argus_exam_agent.rules import DEFAULT_RULES

log = logging.getLogger(__name__)
Event = dict[str, Any]


class Probe(Protocol):
    def snapshot(self) -> Snapshot: ...

    def vm_marker(self) -> str | None: ...


class Sender(Protocol):
    def send(self, events: list[Event]) -> None: ...


def _event(kind: str, data: dict[str, Any] | None = None, *, at: float | None = None) -> Event:
    return {
        "kind": kind,
        "at": datetime.fromtimestamp(at if at is not None else time.time(), UTC).isoformat(),
        "data": {"source": "exam_agent", "client_version": f"agent-{__version__}", **(data or {})},
    }


class IntegrityAgent:
    def __init__(
        self,
        sender: Sender,
        probe: Probe | None = None,
        *,
        rules: dict[str, tuple[str, frozenset[str]]] | None = None,
        reminder_s: float = 600.0,
        heartbeat_s: float = 30.0,
        clipboard_report_s: float = 60.0,
    ) -> None:
        self.sender, self.probe = sender, probe or SystemProbe()
        self.rules = rules or DEFAULT_RULES
        self.reminder_s, self.heartbeat_s, self.clipboard_report_s = (
            reminder_s,
            heartbeat_s,
            clipboard_report_s,
        )
        self._active: dict[str, float] = {}  # tên tiến trình khớp → lần báo gần nhất
        self._monitors: int | None = None
        self._remote: bool | None = None
        self._clip_seq: int | None = None
        self._clip_changes = 0
        self._clip_last_report = float("-inf")  # lần thay đổi đầu tiên được báo ngay
        self._last_heartbeat = 0.0
        self._started = False

    def check(self, now: float | None = None) -> list[Event]:
        now = time.time() if now is None else now
        out: list[Event] = []
        snap = self.probe.snapshot()
        if not self._started:
            self._started = True
            vm = self.probe.vm_marker()
            if vm:
                out.append(_event("vm_detected", {"marker": vm}, at=now))
        # Tiến trình cấm: báo khi mới xuất hiện, nhắc lại định kỳ khi vẫn còn
        matched: dict[str, tuple[str, str]] = {}
        for category, (kind, names) in self.rules.items():
            for p in snap.processes & names:
                matched[p] = (kind, category)
        for p, (kind, category) in sorted(matched.items()):
            last = self._active.get(p)
            if last is None or now - last >= self.reminder_s:
                out.append(
                    _event(
                        kind,
                        {"process": p, "category": category, "repeat": last is not None},
                        at=now,
                    )
                )
                self._active[p] = now
        for p in [p for p in self._active if p not in matched]:
            del self._active[p]  # đã tắt ⇒ lần sau xuất hiện lại sẽ báo ngay
        # Phiên điều khiển từ xa (chính máy thi đang bị điều khiển qua RDP)
        if snap.remote_session and not self._remote:
            out.append(_event("remote_desktop", {"category": "remote_session"}, at=now))
        self._remote = snap.remote_session
        # Đa màn hình: báo khi số màn hình tăng lên > 1
        if (
            snap.monitors is not None
            and snap.monitors > 1
            and (self._monitors is None or snap.monitors > self._monitors)
        ):
            out.append(_event("multi_screen", {"monitors": snap.monitors}, at=now))
        self._monitors = snap.monitors
        # Clipboard: chỉ ĐẾM số lần thay đổi, gửi tổng hợp tối đa mỗi phút
        if snap.clipboard_seq is not None:
            if self._clip_seq is not None and snap.clipboard_seq != self._clip_seq:
                self._clip_changes += max(1, snap.clipboard_seq - self._clip_seq)
            self._clip_seq = snap.clipboard_seq
            if self._clip_changes and now - self._clip_last_report >= self.clipboard_report_s:
                out.append(_event("copy", {"clipboard_changes": self._clip_changes}, at=now))
                self._clip_changes, self._clip_last_report = 0, now
        if now - self._last_heartbeat >= self.heartbeat_s:
            out.append(
                _event(
                    "heartbeat",
                    {
                        "monitors": snap.monitors if snap.monitors is not None else -1,
                        "watched": len(matched),
                    },
                    at=now,
                )
            )
            self._last_heartbeat = now
        return out

    def run(self, stop: threading.Event, interval_s: float = 5.0) -> None:
        while not stop.is_set():
            try:
                events = self.check()
                if events:
                    self.sender.send(events)
            except PermissionError:
                raise  # token hết hạn ⇒ dừng và báo thí sinh
            except Exception:  # một vòng lỗi khác không được làm dừng tác tử
                log.exception("Lỗi vòng kiểm tra")
            stop.wait(interval_s)


class TelemetrySender:
    """Gửi lô sự kiện về Core; mất mạng ⇒ giữ tối đa 500 sự kiện và gửi lại ở vòng sau."""

    def __init__(
        self, core_url: str, token: str, *, timeout_s: float = 10.0, verify: bool = True
    ) -> None:
        self._client = httpx.Client(
            base_url=core_url.rstrip("/"),
            timeout=timeout_s,
            verify=verify,
            headers={"Authorization": f"Bearer {token}"},
        )
        self._pending: deque[Event] = deque(maxlen=500)

    def send(self, events: list[Event]) -> None:
        self._pending.extend(events)
        batch = list(self._pending)[:200]
        try:
            r = self._client.post("/api/v1/telemetry", json={"events": batch})
        except httpx.HTTPError as exc:
            log.warning("Chưa gửi được telemetry (%s) — sẽ thử lại", exc)
            return
        if r.status_code == 401:
            raise PermissionError(
                "Token phiên thi hết hạn hoặc không hợp lệ — xin giám thị cấp lại đường dẫn"
            )
        if r.status_code < 500:  # 2xx đã nhận; 4xx khác = lô hỏng ⇒ bỏ để không kẹt hàng đợi
            for _ in batch:
                self._pending.popleft()
            if r.status_code >= 400:
                log.error("Core từ chối lô telemetry: %s %s", r.status_code, r.text[:200])

    def close(self) -> None:
        self._client.close()


class PrintSender:
    """Chế độ thử (--dry-run): in sự kiện, không gửi đi đâu."""

    def __init__(self) -> None:
        self.sent: list[Event] = []

    def send(self, events: list[Event]) -> None:
        self.sent.extend(events)
        for e in events:
            print(f"{e['at']}  {e['kind']:<20} {e['data']}")
