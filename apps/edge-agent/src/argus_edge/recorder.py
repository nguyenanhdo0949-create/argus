"""Ghi bằng chứng: bộ đệm vòng JPEG (pre-roll) + cắt clip MP4 H.264 + ảnh khoảnh khắc.

- Bộ đệm vòng giữ `retain_s` giây khung hình đã thu nhỏ & nén JPEG (≈ 60–90 KB/khung ở 960 px)
  ⇒ 8 khung/s × 30 s ≈ 20 MB/camera — chạy được trên máy Edge phổ thông.
- Clip = [khởi phát − pre, khởi phát + post], mã hóa H.264 yuv420p + faststart (phát được trên
  mọi trình duyệt) bằng ffmpeg đóng gói sẵn (imageio-ffmpeg) — không cần cài ffmpeg hệ thống.
- Mỗi khung trong clip được in dấu thời gian UTC, mã camera, nhãn ghế, mã hành vi và khung bao —
  người duyệt thấy ngay "cái gì, ở đâu, lúc nào". SHA-256 tính trên file cuối cùng; Core TỰ tính lại.
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
import numpy.typing as npt

Frame = npt.NDArray[np.uint8]


def _decode(data: bytes) -> Frame | None:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return None if img is None else np.asarray(img, dtype=np.uint8)


@dataclass(slots=True)
class Clip:
    path: Path
    sha256: str
    size: int
    mime: str
    ts_from: float
    ts_to: float
    frames: int
    #: Vùng chủ thể (x1, y1, x2, y2) chuẩn hóa 0–1 theo khung của tệp — Core dùng khi xuất bản làm mờ (chỉ giữ mặt trong vùng)
    subject_box: tuple[float, float, float, float] | None = None


def norm_box(
    box: tuple[float, float, float, float] | None, scale: float, w: int, h: int
) -> tuple[float, float, float, float] | None:
    if box is None or w <= 0 or h <= 0:
        return None
    x1, y1, x2, y2 = (
        min(1.0, max(0.0, v))
        for v in (box[0] * scale / w, box[1] * scale / h, box[2] * scale / w, box[3] * scale / h)
    )
    return (round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)) if x2 > x1 and y2 > y1 else None


def sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


class RingBuffer:
    def __init__(
        self, width: int = 960, fps: float = 8.0, retain_s: float = 30.0, quality: int = 80
    ) -> None:
        self.width, self.min_dt, self.retain_s, self.quality = width, 1.0 / fps, retain_s, quality
        self._buf: deque[tuple[float, bytes]] = deque()
        self._lock = threading.Lock()
        self.scale = 1.0

    def push(self, frame: Frame, ts: float) -> None:
        with self._lock:
            if self._buf and ts - self._buf[-1][0] < self.min_dt * 0.9:
                return
        h, w = frame.shape[:2]
        self.scale = min(1.0, self.width / w)
        small = (
            cv2.resize(
                frame, (round(w * self.scale), round(h * self.scale)), interpolation=cv2.INTER_AREA
            )
            if self.scale < 1
            else frame
        )
        ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        if not ok:
            return
        with self._lock:
            self._buf.append((ts, buf.tobytes()))
            while self._buf and ts - self._buf[0][0] > self.retain_s:
                self._buf.popleft()

    def window(self, ts_from: float, ts_to: float) -> list[tuple[float, bytes]]:
        with self._lock:
            return [(t, b) for t, b in self._buf if ts_from <= t <= ts_to]

    @property
    def span(self) -> tuple[float, float] | None:
        with self._lock:
            return (self._buf[0][0], self._buf[-1][0]) if self._buf else None


def _annotate(
    img: Frame, ts: float, caption: str, box: tuple[float, float, float, float] | None, scale: float
) -> Frame:
    out = img.copy()
    stamp = datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + "Z"
    for i, text in enumerate((stamp, caption)):
        y = 22 + 22 * i
        cv2.putText(out, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(
            out, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 255, 255), 1, cv2.LINE_AA
        )
    if box is not None:
        x1, y1, x2, y2 = (int(v * scale) for v in box)
        cv2.rectangle(out, (x1, y1), (x2, y2), (40, 40, 255), 2)
    return out


def write_clip(
    frames: list[tuple[float, bytes]],
    out_dir: Path,
    caption: str,
    box: tuple[float, float, float, float] | None,
    scale: float,
    fps: float,
) -> Clip | None:
    if len(frames) < 2:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{uuid.uuid4().hex}.mp4"
    first = _decode(frames[0][1])
    if first is None:
        return None
    h, w = first.shape[:2]
    w2, h2 = w - w % 2, h - h % 2  # H.264 yuv420p cần kích thước chẵn
    writer = imageio_ffmpeg.write_frames(
        str(path),
        (w2, h2),
        fps=fps,
        codec="libx264",
        pix_fmt_in="rgb24",
        pix_fmt_out="yuv420p",
        macro_block_size=1,
        output_params=["-movflags", "+faststart", "-preset", "veryfast", "-crf", "26"],
        ffmpeg_log_level="error",
    )
    writer.send(None)
    try:
        for ts, data in frames:
            img = _decode(data)
            if img is None:
                continue
            img = _annotate(img[:h2, :w2], ts, caption, box, scale)
            writer.send(np.ascontiguousarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)))
    finally:
        writer.close()
    digest, size = sha256_file(path)
    return Clip(
        path,
        digest,
        size,
        "video/mp4",
        frames[0][0],
        frames[-1][0],
        len(frames),
        norm_box(box, scale, w2, h2),
    )


def write_still(
    frame: tuple[float, bytes],
    out_dir: Path,
    caption: str,
    box: tuple[float, float, float, float] | None,
    scale: float,
) -> Clip | None:
    img = _decode(frame[1])
    if img is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{uuid.uuid4().hex}.jpg"
    ok, buf = cv2.imencode(
        ".jpg", _annotate(img, frame[0], caption, box, scale), [cv2.IMWRITE_JPEG_QUALITY, 90]
    )
    if not ok:
        return None
    path.write_bytes(buf.tobytes())
    digest, size = sha256_file(path)
    return Clip(
        path,
        digest,
        size,
        "image/jpeg",
        frame[0],
        frame[0],
        1,
        norm_box(box, scale, img.shape[1], img.shape[0]),
    )
