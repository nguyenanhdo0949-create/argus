"""Ghi liên tục theo đoạn ~2 giây KHÔNG mã hóa lại + cắt clip bằng chứng bằng ghép đoạn (P2.7).

- Mỗi camera một tiến trình ffmpeg (đóng gói sẵn trong imageio-ffmpeg): `-c copy` luồng H.264 của camera thành các
  đoạn MPEG-TS cắt ở khung khóa gần mốc 2 giây. Không giải mã, không nén lại ⇒ giữ đúng chất lượng gốc của camera,
  gần như không tốn CPU (khác bộ đệm vòng JPEG của recorder.py, vốn phải mã hóa lại để in chú thích).
- Danh sách đoạn (CSV của ffmpeg) cho mốc bắt đầu/kết thúc tương đối; cộng với giờ khởi chạy ⇒ giờ UTC tuyệt đối.
- Vòng lưu trên đĩa của Edge: xóa đoạn cũ hơn `retain_s` (chính sách "Video ghi liên tục (tại Edge)") hoặc khi
  vượt hạn mức dung lượng — video thô không rời phòng thi.
- Cắt clip [t0, t1]: chọn các đoạn phủ khoảng, ghép bằng concat demuxer `-c copy` → MP4 faststart. Ranh giới clip
  rơi vào khung khóa nên clip có thể dài hơn khoảng yêu cầu vài giây (không bao giờ ngắn hơn phần đã ghi).
"""

from __future__ import annotations

import csv
import hashlib
import logging
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg

from argus_edge.recorder import Clip

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Segment:
    path: Path
    start: float  # giây UTC
    end: float


class SegmentRecorder:
    """Ghi đoạn stream-copy cho một camera; an toàn đa luồng cho `segments()` / `extract()` / `prune()`."""

    def __init__(
        self,
        camera_id: str,
        source: str,
        out_dir: Path,
        *,
        segment_s: float = 2.0,
        retain_s: float = 30 * 24 * 3600,
        quota_mb: float = 50_000,
        realtime_input: bool = False,
    ) -> None:
        self.camera_id, self.source, self.dir = camera_id, source, out_dir
        self.segment_s, self.retain_s, self.quota_mb = segment_s, retain_s, quota_mb
        self.realtime_input = (
            realtime_input  # tệp video (thử nghiệm) ⇒ đọc theo nhịp thời gian thực
        )
        self._proc: subprocess.Popen[bytes] | None = None
        self._run: tuple[str, float] | None = None  # (tiền tố lượt ghi, giờ UTC bắt đầu)
        self._lock = threading.Lock()

    # ── ghi ──────────────────────────────────────────────────────────────
    def start(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        prefix = f"{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error"]
        if self.source.startswith("rtsp://"):
            cmd += ["-rtsp_transport", "tcp"]
        if self.realtime_input:
            cmd += ["-re"]
        cmd += [
            "-i",
            self.source,
            "-map",
            "0:v:0",
            "-c",
            "copy",
            "-f",
            "segment",
            "-segment_time",
            str(self.segment_s),
            "-segment_format",
            "mpegts",
            "-segment_list",
            str(self.dir / f"{prefix}.csv"),
            "-segment_list_type",
            "csv",
            "-segment_list_flags",
            "live",
            str(self.dir / f"{prefix}_%06d.ts"),
        ]
        with self._lock:
            self._run = (prefix, time.time())
            self._proc = subprocess.Popen(  # noqa: S603 — đường dẫn ffmpeg đóng gói sẵn, tham số không từ người dùng
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        log.info("Ghi liên tục %s → %s (đoạn %.0f s)", self.camera_id, self.dir, self.segment_s)

    def stop(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is None:
            return
        try:  # dừng êm: ffmpeg ghi xong đoạn cuối và dòng cuối của danh sách
            if proc.stdin is not None:
                proc.stdin.write(b"q")
                proc.stdin.close()
            proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait(timeout=10)

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # ── tra cứu ──────────────────────────────────────────────────────────
    def segments(self) -> list[Segment]:
        """Mọi đoạn đã ghi xong (từ mọi lượt ghi còn trên đĩa), theo thời gian."""
        out: list[Segment] = []
        for listing in sorted(self.dir.glob("*.csv")):
            try:
                base = int(listing.stem.split("_")[0]) / 1000
            except ValueError:
                continue
            with self._lock:
                if self._run and listing.stem == self._run[0]:
                    base = self._run[1]
            try:
                rows = list(csv.reader(listing.read_text("utf-8").splitlines()))
            except OSError:
                continue
            for row in rows:
                if len(row) < 3:
                    continue
                path = self.dir / row[0]
                if path.exists():
                    out.append(Segment(path, base + float(row[1]), base + float(row[2])))
        return sorted(out, key=lambda s: s.start)

    def covering(self, t0: float, t1: float) -> list[Segment]:
        segs = [s for s in self.segments() if s.end > t0 and s.start < t1]
        if not segs or segs[0].start > t0 + self.segment_s or segs[-1].end < t1 - self.segment_s:
            return []  # chưa phủ đủ khoảng (đang ghi dở hoặc đã bị xóa) ⇒ để recorder.py làm thay
        return segs

    # ── cắt clip ─────────────────────────────────────────────────────────
    def extract(self, t0: float, t1: float, out_dir: Path) -> Clip | None:
        segs = self.covering(t0, t1)
        if not segs:
            return None
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{uuid.uuid4().hex}.mp4"
        listing = out_dir / f"{path.stem}.txt"
        listing.write_text(
            "".join(f"file '{s.path.resolve().as_posix()}'\n" for s in segs),
            "utf-8",
            newline="\n",
        )
        try:
            subprocess.run(  # noqa: S603 — như trên
                [
                    imageio_ffmpeg.get_ffmpeg_exe(),
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(listing),
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(path),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            log.warning("Ghép đoạn thất bại (%s): %s", self.camera_id, exc)
            path.unlink(missing_ok=True)
            return None
        finally:
            listing.unlink(missing_ok=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return Clip(
            path,
            digest,
            path.stat().st_size,
            "video/mp4",
            segs[0].start,
            segs[-1].end,
            0,  # stream copy: không đếm khung (không giải mã)
            None,
        )

    # ── vòng lưu ─────────────────────────────────────────────────────────
    def prune(self, now: float | None = None) -> int:
        """Xóa đoạn quá hạn lưu giữ hoặc cũ nhất khi vượt hạn mức dung lượng; trả về số đoạn đã xóa."""
        now = now or time.time()
        segs = self.segments()
        removed = 0
        quota = int(self.quota_mb * 1_000_000)
        total = sum(s.path.stat().st_size for s in segs if s.path.exists())
        for s in segs:
            if s.end >= now - self.retain_s and total <= quota:
                break
            try:
                size = s.path.stat().st_size
                s.path.unlink()
                total -= size
                removed += 1
            except OSError:
                continue
        with self._lock:
            current = self._run[0] if self._run and self.running else None
        listed = {s.path.name for s in self.segments()}
        for ts in self.dir.glob("*.ts"):
            # Đoạn mồ côi (lượt ghi bị ngắt đột ngột, không có trong danh sách) của lượt đã dừng ⇒ xóa
            if (current is None or not ts.name.startswith(current)) and ts.name not in listed:
                ts.unlink(missing_ok=True)
        for listing in self.dir.glob("*.csv"):  # danh sách của lượt cũ không còn đoạn nào ⇒ xóa
            if listing.stem != current and not any(self.dir.glob(f"{listing.stem}_*.ts")):
                listing.unlink(missing_ok=True)
        return removed
