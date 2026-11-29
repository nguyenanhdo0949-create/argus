"""Luồng gửi lên Core: sự kiện (theo lô), tổng hợp phút, bằng chứng (presign → PUT → complete)."""

from __future__ import annotations

import contextlib
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from argus_contracts import EventBatch, EvidenceRef
from argus_contracts.ids import uuid7

from argus_edge.client import CoreClient, CoreRejected, CoreUnavailable
from argus_edge.store import EvidenceItem, Store

log = logging.getLogger(__name__)
PROBE_EVERY_S = 5.0  # chu kỳ thăm dò Core khi đang mất kết nối


class Uplink:
    def __init__(
        self, client: CoreClient, store: Store, edge_name: str, batch_max: int = 200
    ) -> None:
        self.client, self.store, self.edge_name, self.batch_max = (
            client,
            store,
            edge_name,
            batch_max,
        )
        self.online = True
        self.last_error: str | None = None
        self.stats = {
            "events_sent": 0,
            "events_dead": 0,
            "signals_sent": 0,
            "evidence_verified": 0,
            "evidence_failed": 0,
            "incidents_created": 0,
            "suppressed": 0,
        }
        self._last_probe = 0.0

    def run_once(self) -> None:
        if not self.online and time.monotonic() - self._last_probe >= PROBE_EVERY_S:
            self._probe()
        was_online, seen = self.online, getattr(self.client, "responses", 0)
        try:
            self._events()
            self._signals()
            self._evidence()
            self.online = True
        except CoreUnavailable as exc:
            self.online, self.last_error = False, str(exc)
            return
        if (
            not was_online
            and getattr(self.client, "responses", 0) > seen
            and self.store.reset_backoff()
        ):
            # Lô MỚI vừa gửi được ⇒ Core đã liên lạc lại: các mục cũ đang chờ backoff được gửi bù ngay trong chu kỳ này
            log.info("Kết nối Core trở lại — gửi bù ngay hàng đợi")
            try:
                self._events()
                self._signals()
                self._evidence()
            except CoreUnavailable as exc:
                self.online, self.last_error = False, str(exc)

    def _probe(self) -> None:
        """Đang mất kết nối: thăm dò nhẹ mỗi PROBE_EVERY_S. Core trả lời ⇒ đặt lại backoff để gửi bù NGAY; không trả lời
        ⇒ giữ backoff (không dội Core vừa hồi phục bằng cả hàng đợi mỗi chu kỳ)."""
        self._last_probe = time.monotonic()
        try:
            self.client.whoami()
        except CoreUnavailable as exc:
            self.last_error = str(exc)
            return
        except CoreRejected:
            pass  # Core đã trả lời (vd 401 khi Edge bị thu hồi) ⇒ đường mạng đã thông
        n = self.store.reset_backoff()
        self.online = True
        log.info("Kết nối Core trở lại — gửi bù ngay %d mục đang chờ", n)

    # ── sự kiện ──────────────────────────────────────────────────
    def _events(self) -> None:
        while True:
            items = self.store.due("event", self.batch_max)
            if not items:
                return
            batch = {
                "edge_node": self.edge_name,
                "sent_at": datetime.now(UTC).isoformat(),
                "events": [i.payload for i in items],
            }
            try:
                res = self.client.post_events(batch)
            except CoreUnavailable:
                self.store.retry_later([i.id for i in items], "core unavailable")
                raise
            except CoreRejected as exc:
                if len(items) == 1:
                    log.error(
                        "Core từ chối sự kiện %s: %s", items[0].payload.get("event_id"), exc.detail
                    )
                    self.store.dead_letter([items[0].id], exc.detail)
                    self.stats["events_dead"] += 1
                    continue
                self._one_by_one(items)
                continue
            self.store.mark_sent([i.id for i in items])
            self.stats["events_sent"] += len(items)
            self.stats["incidents_created"] += int(res.get("incidents_created", 0))
            self.stats["suppressed"] += int(res.get("suppressed", 0))
            if len(items) < self.batch_max:
                return

    def _one_by_one(self, items: list[Any]) -> None:
        """Lô bị từ chối: gửi lẻ để cô lập đúng sự kiện hỏng, không bỏ oan cả lô."""
        for it in items:
            batch = {
                "edge_node": self.edge_name,
                "sent_at": datetime.now(UTC).isoformat(),
                "events": [it.payload],
            }
            try:
                self.client.post_events(batch)
                self.store.mark_sent([it.id])
                self.stats["events_sent"] += 1
            except CoreRejected as exc:
                self.store.dead_letter([it.id], exc.detail)
                self.stats["events_dead"] += 1

    def _signals(self) -> None:
        for it in self.store.due("signals", 20):
            try:
                self.client.post_signals(it.payload["rows"])
                self.store.mark_sent([it.id])
                self.stats["signals_sent"] += len(it.payload["rows"])
            except CoreUnavailable:
                self.store.retry_later([it.id], "core unavailable")
                raise
            except CoreRejected as exc:
                self.store.dead_letter([it.id], exc.detail)

    # ── bằng chứng ───────────────────────────────────────────────
    def _evidence(self) -> None:
        for it in self.store.due_evidence(4):
            try:
                self._advance(it)
            except CoreUnavailable as exc:
                self.store.evidence_backoff(it.id, it.attempts + 1, str(exc))
                raise
            except (CoreRejected, OSError) as exc:
                log.warning("Bằng chứng %s lỗi: %s", it.path, exc)
                self.store.evidence_backoff(it.id, it.attempts + 1, str(exc), fail_after=3)
                if it.attempts + 1 >= 3:
                    self.stats["evidence_failed"] += 1
                    self._maybe_followup(it.grp)

    def _advance(self, it: EvidenceItem) -> None:
        if it.status == "PENDING":
            body = {
                "session_id": it.session_id,
                "kind": it.kind,
                "content_type": it.content_type,
                "size": it.size,
                "sha256": it.sha256,
                "captured_from": it.captured_from,
                "captured_to": it.captured_to,
                "camera_id": it.camera_id,
            }
            if it.subject_box:
                body["subject_box"] = it.subject_box
            pre = self.client.presign(body)
            self.client.upload(pre["upload_url"], pre["headers"], Path(it.path))
            self.store.update_evidence(
                it.id,
                status="UPLOADED",
                evidence_id=pre["evidence_id"],
                storage_key=pre["storage_key"],
            )
            it.status, it.evidence_id, it.storage_key = (
                "UPLOADED",
                pre["evidence_id"],
                pre["storage_key"],
            )
        if it.status == "UPLOADED" and it.evidence_id:
            res = self.client.complete(it.evidence_id)
            if res.get("status") == "VERIFIED":
                self.store.update_evidence(it.id, status="VERIFIED")
                # Core đã tự băm lại bản trên kho và khớp ⇒ bản cục bộ hết vai trò; giữ lại thì đĩa Edge đầy dần
                # qua các ca thi (chaos test P6.4)
                with contextlib.suppress(OSError):
                    Path(it.path).unlink(missing_ok=True)
                self.stats["evidence_verified"] += 1
            else:
                self.store.update_evidence(
                    it.id, status="FAILED", last_error=f"core status {res.get('status')}"
                )
                self.stats["evidence_failed"] += 1
            self._maybe_followup(it.grp)

    def _maybe_followup(self, grp: str) -> None:
        done = self.store.group_done(grp)
        if not done:
            return
        tpl = dict(done[0].followup)
        tpl["event_id"] = str(uuid7())
        tpl["seq"] = self.store.next_seq()
        tpl["evidence"] = [
            EvidenceRef(
                type="clip" if d.kind == "clip" else "frame",
                storage_key=d.storage_key or "",
                sha256=d.sha256,
                size=d.size,
                mime=d.content_type,
                captured_from=datetime.fromisoformat(d.captured_from),
                captured_to=datetime.fromisoformat(d.captured_to),
                camera_id=d.camera_id,
            ).model_dump(mode="json")
            for d in done
        ]
        # Xác thực lại theo hợp đồng trước khi xếp hàng
        EventBatch.model_validate(
            {"edge_node": self.edge_name, "sent_at": datetime.now(UTC), "events": [tpl]}
        )
        self.store.put("event", tpl, ref=tpl["event_id"])
