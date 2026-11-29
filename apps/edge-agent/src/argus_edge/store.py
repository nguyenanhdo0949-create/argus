"""Hàng đợi lưu-và-chuyển tiếp trên SQLite (WAL) — không mất sự kiện khi mất mạng.

- Sự kiện ghi xuống đĩa TRƯỚC khi gửi; gửi lại an toàn vì Core khử trùng theo event_id.
- `seq` tăng đơn điệu, bền qua khởi động lại (Core dùng để phát hiện mất gói).
- Thử lại theo lũy thừa có nhiễu (exponential backoff + jitter), trần 5 phút; lỗi 4xx (dữ liệu sai)
  chuyển sang thư chết (dead letter) để điều tra thay vì thử lại mãi.
"""

from __future__ import annotations

import json
import random
import sqlite3
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,              -- event | signals
    ref TEXT,                        -- event_id
    payload TEXT NOT NULL,
    created_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_try REAL NOT NULL,
    sent_at REAL,
    dead INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS ix_outbox_due ON outbox (kind, sent_at, dead, next_try);
CREATE UNIQUE INDEX IF NOT EXISTS ux_outbox_ref ON outbox (ref) WHERE ref IS NOT NULL;
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    kind TEXT NOT NULL,
    content_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    camera_id TEXT,
    captured_from TEXT NOT NULL,
    captured_to TEXT NOT NULL,
    grp TEXT NOT NULL,               -- nhóm bằng chứng của một giai đoạn (clip + ảnh)
    followup TEXT NOT NULL,          -- mẫu sự kiện UPDATED sẽ mang EvidenceRef của cả nhóm
    status TEXT NOT NULL DEFAULT 'PENDING',
    evidence_id TEXT,
    storage_key TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_try REAL NOT NULL,
    last_error TEXT,
    subject_box TEXT                 -- JSON [x1,y1,x2,y2] chuẩn hóa 0–1 (làm mờ người không liên quan khi xuất)
);
"""


@dataclass(slots=True)
class NewEvidence:
    """Bằng chứng mới ghi xong tại Edge, chờ tải lên."""

    grp: str
    path: Path
    kind: str
    content_type: str
    sha256: str
    size: int
    session_id: str
    camera_id: str | None
    captured_from: str
    captured_to: str
    followup: dict[str, Any]
    subject_box: list[float] | None = None


@dataclass(slots=True)
class OutboxItem:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int


@dataclass(slots=True)
class EvidenceItem:
    id: int
    grp: str
    path: str
    kind: str
    content_type: str
    sha256: str
    size: int
    session_id: str
    camera_id: str | None
    captured_from: str
    captured_to: str
    followup: dict[str, Any]
    status: str
    evidence_id: str | None
    storage_key: str | None
    attempts: int
    subject_box: list[float] | None = None


def _item(r: tuple[Any, ...]) -> EvidenceItem:
    vals = list(r[:17])
    vals[11] = json.loads(vals[11])
    vals[16] = json.loads(vals[16]) if vals[16] else None
    return EvidenceItem(**dict(zip(_ITEM_FIELDS, vals, strict=True)))


_ITEM_FIELDS = [f.name for f in fields(EvidenceItem)]


def backoff_s(attempts: int) -> float:
    return min(300.0, 2.0 ** min(attempts, 9)) * (0.75 + 0.5 * random.random())  # noqa: S311 — jitter, không phải mật mã


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        cols = {r[1] for r in self._db.execute("PRAGMA table_info(evidence)")}
        if "subject_box" not in cols:  # cơ sở dữ liệu Edge tạo trước P6.5
            self._db.execute("ALTER TABLE evidence ADD COLUMN subject_box TEXT")
        self._lock = threading.Lock()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ── số thứ tự ─────────────────────────────────────────────────
    def next_seq(self) -> int:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute("SELECT value FROM meta WHERE key='seq'").fetchone()
            seq = int(row[0]) + 1 if row else 1
            self._db.execute(
                "INSERT INTO meta(key, value) VALUES('seq', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(seq),),
            )
            self._db.execute("COMMIT")
            return seq

    # ── hộp thư đi ────────────────────────────────────────────────
    def put(self, kind: str, payload: dict[str, Any], ref: str | None = None) -> bool:
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO outbox(kind, ref, payload, created_at, next_try) VALUES(?,?,?,?,?)",
                (
                    kind,
                    ref,
                    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    time.time(),
                    0.0,
                ),
            )
            return cur.rowcount == 1

    def due(self, kind: str, limit: int, now: float | None = None) -> list[OutboxItem]:
        now = time.time() if now is None else now
        with self._lock:
            rows = self._db.execute(
                "SELECT id, kind, payload, attempts FROM outbox WHERE kind=? AND sent_at IS NULL AND dead=0 AND next_try<=? ORDER BY id LIMIT ?",
                (kind, now, limit),
            ).fetchall()
        return [OutboxItem(r[0], r[1], json.loads(r[2]), r[3]) for r in rows]

    def mark_sent(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            self._db.executemany(
                "UPDATE outbox SET sent_at=? WHERE id=?", [(time.time(), i) for i in ids]
            )

    def retry_later(self, ids: list[int], error: str) -> None:
        with self._lock:
            for i in ids:
                row = self._db.execute("SELECT attempts FROM outbox WHERE id=?", (i,)).fetchone()
                attempts = (row[0] if row else 0) + 1
                self._db.execute(
                    "UPDATE outbox SET attempts=?, next_try=?, last_error=? WHERE id=?",
                    (attempts, time.time() + backoff_s(attempts), error[:500], i),
                )

    def reset_backoff(self) -> int:
        """Kết nối Core vừa trở lại: mọi mục đang chờ gửi lại (sự kiện, bằng chứng) đến hạn NGAY thay vì đợi hết
        backoff mũ (tới 300 s) — chaos test P6.4: thời gian gửi bù sau sự cố 19 s → vài giây."""
        now = time.time()
        with self._lock:
            a = self._db.execute(
                "UPDATE outbox SET next_try=0 WHERE sent_at IS NULL AND dead=0 AND next_try>?",
                (now,),
            ).rowcount
            b = self._db.execute(
                "UPDATE evidence SET next_try=0 WHERE status IN ('PENDING','UPLOADED') AND next_try>?",
                (now,),
            ).rowcount
        return int(a or 0) + int(b or 0)

    def dead_letter(self, ids: list[int], error: str) -> None:
        with self._lock:
            self._db.executemany(
                "UPDATE outbox SET dead=1, last_error=? WHERE id=?", [(error[:500], i) for i in ids]
            )

    def pending(self, kind: str | None = None) -> int:
        with self._lock:
            if kind:
                return int(
                    self._db.execute(
                        "SELECT COUNT(*) FROM outbox WHERE sent_at IS NULL AND dead=0 AND kind=?",
                        (kind,),
                    ).fetchone()[0]
                )
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM outbox WHERE sent_at IS NULL AND dead=0"
                ).fetchone()[0]
            )

    def dead_count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM outbox WHERE dead=1").fetchone()[0])

    def prune(self, keep_days: int) -> int:
        with self._lock:
            cur = self._db.execute(
                "DELETE FROM outbox WHERE sent_at IS NOT NULL AND sent_at < ?",
                (time.time() - keep_days * 86400,),
            )
            return cur.rowcount

    # ── bằng chứng ────────────────────────────────────────────────
    def add_evidence(
        self,
        *,
        grp: str,
        path: Path,
        kind: str,
        content_type: str,
        sha256: str,
        size: int,
        session_id: str,
        camera_id: str | None,
        captured_from: str,
        captured_to: str,
        followup: dict[str, Any],
        subject_box: list[float] | None = None,
    ) -> int:
        return self.add_evidence_group(
            [
                NewEvidence(
                    grp,
                    path,
                    kind,
                    content_type,
                    sha256,
                    size,
                    session_id,
                    camera_id,
                    captured_from,
                    captured_to,
                    followup,
                    subject_box,
                )
            ]
        )[0]

    def add_evidence_group(self, items: Sequence[NewEvidence]) -> list[int]:
        """Thêm mọi bằng chứng của một nhóm trong MỘT giao dịch: luồng tải lên không thể thấy nhóm "đã xong" khi
        mới có một phần (sự kiện kèm theo phải mang đủ clip của mọi góc quay)."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                ids = [
                    int(
                        self._db.execute(
                            "INSERT INTO evidence(grp, path, kind, content_type, sha256, size, session_id, camera_id, captured_from, captured_to, followup, next_try, subject_box) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                it.grp,
                                str(it.path),
                                it.kind,
                                it.content_type,
                                it.sha256,
                                it.size,
                                it.session_id,
                                it.camera_id,
                                it.captured_from,
                                it.captured_to,
                                json.dumps(it.followup, ensure_ascii=False),
                                0.0,
                                json.dumps(it.subject_box) if it.subject_box else None,
                            ),
                        ).lastrowid
                        or 0
                    )
                    for it in items
                ]
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return ids

    def group_done(self, grp: str) -> list[EvidenceItem] | None:
        """Nếu mọi bằng chứng trong nhóm đã xong (VERIFIED/FAILED) và chưa phát sự kiện kèm theo:
        đánh dấu đã phát và trả các mục VERIFIED; ngược lại trả None."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                busy = self._db.execute(
                    "SELECT COUNT(*) FROM evidence WHERE grp=? AND status IN ('PENDING','UPLOADED')",
                    (grp,),
                ).fetchone()[0]
                flag = self._db.execute(
                    "SELECT 1 FROM meta WHERE key=?", (f"followup:{grp}",)
                ).fetchone()
                if busy or flag:
                    self._db.execute("COMMIT")
                    return None
                self._db.execute(
                    "INSERT INTO meta(key, value) VALUES(?, '1')", (f"followup:{grp}",)
                )
                rows = self._db.execute(
                    "SELECT id, grp, path, kind, content_type, sha256, size, session_id, camera_id, captured_from, captured_to, followup, status, evidence_id, storage_key, attempts, subject_box "
                    "FROM evidence WHERE grp=? AND status='VERIFIED' ORDER BY id",
                    (grp,),
                ).fetchall()
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return [_item(r) for r in rows]

    def due_evidence(self, limit: int = 4) -> list[EvidenceItem]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, grp, path, kind, content_type, sha256, size, session_id, camera_id, captured_from, captured_to, followup, status, evidence_id, storage_key, attempts, subject_box "
                "FROM evidence WHERE status IN ('PENDING','UPLOADED') AND next_try<=? ORDER BY id LIMIT ?",
                (time.time(), limit),
            ).fetchall()
        return [_item(r) for r in rows]

    #: Cột được phép cập nhật — tên cột không bao giờ lấy từ dữ liệu ngoài (chống chèn SQL qua tên cột)
    _EVIDENCE_COLS = frozenset(
        {"status", "evidence_id", "storage_key", "attempts", "next_try", "last_error", "followup"}
    )

    def update_evidence(self, item_id: int, **fields: Any) -> None:
        bad = set(fields) - self._EVIDENCE_COLS
        if bad:
            raise ValueError(f"Cột không được phép: {sorted(bad)}")
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._db.execute(f"UPDATE evidence SET {cols} WHERE id=?", (*fields.values(), item_id))  # noqa: S608 — tên cột từ danh sách cố định _EVIDENCE_COLS  # nosec B608

    def evidence_backoff(
        self, item_id: int, attempts: int, error: str, fail_after: int = 12
    ) -> None:
        status = "FAILED" if attempts >= fail_after else None
        with self._lock:
            if status:
                self._db.execute(
                    "UPDATE evidence SET status=?, attempts=?, last_error=? WHERE id=?",
                    (status, attempts, error[:500], item_id),
                )
            else:
                self._db.execute(
                    "UPDATE evidence SET attempts=?, next_try=?, last_error=? WHERE id=?",
                    (attempts, time.time() + backoff_s(attempts), error[:500], item_id),
                )

    def evidence_pending(self) -> int:
        with self._lock:
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM evidence WHERE status IN ('PENDING','UPLOADED')"
                ).fetchone()[0]
            )
