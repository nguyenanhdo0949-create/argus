"""Sổ đăng ký bản in: mã bản in 32 bit (ngẫu nhiên, không suy ra được thí sinh) ↔ thí sinh/ca/mã đề.

Mã ngẫu nhiên thay vì mã tuần tự ⇒ người có hai bản đề không đoán được mã của người khác để đổ lỗi.
Sổ là dữ liệu cá nhân (nhóm C3): lưu cùng hồ sơ ca thi, chỉ hội đồng thi tra cứu khi có vụ lộ đề.
Bản prototype lưu JSON Lines; khi tích hợp Core, bảng tương ứng nằm trong CSDL có RLS + audit.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class CopyRecord:
    copy_id: int
    exam: str
    session: str
    variant: str | None
    candidate_code: str
    seat: str | None
    page_size: tuple[int, int]
    issued_at: str


class Registry:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._by_id: dict[int, CopyRecord] = {}
        if path.exists():
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    d = json.loads(line)
                    d["page_size"] = tuple(d["page_size"])
                    rec = CopyRecord(**d)
                    self._by_id[rec.copy_id] = rec

    def issue(
        self,
        *,
        exam: str,
        session: str,
        variant: str | None,
        candidate_code: str,
        seat: str | None,
        page_size: tuple[int, int],
    ) -> CopyRecord:
        while True:
            cid = secrets.randbits(32)
            if cid not in self._by_id:
                break
        rec = CopyRecord(
            cid,
            exam,
            session,
            variant,
            candidate_code,
            seat,
            page_size,
            datetime.now(UTC).isoformat(timespec="seconds"),
        )
        self._by_id[cid] = rec
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
        return rec

    def lookup(self, copy_id: int) -> CopyRecord | None:
        return self._by_id.get(copy_id)

    def page_sizes(self) -> list[tuple[int, int]]:
        return sorted({r.page_size for r in self._by_id.values()})

    def __len__(self) -> int:
        return len(self._by_id)
