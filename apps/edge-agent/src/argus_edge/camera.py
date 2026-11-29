"""Nguồn khung hình: RTSP/HTTP (camera IP), USB, file video.

`LiveSource` đọc liên tục ở luồng riêng và chỉ giữ KHUNG MỚI NHẤT (bỏ khung cũ) ⇒ độ trễ thấp
kể cả khi suy luận chậm hơn tốc độ camera; tự kết nối lại theo lũy thừa khi mất luồng.
`FileSource` phát lại tuần tự MỌI khung với dấu thời gian theo FPS của file ⇒ kết quả tái lập
được (dùng cho replay/đánh giá P4).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

log = logging.getLogger(__name__)
Frame = npt.NDArray[np.uint8]


def open_capture(source: str) -> cv2.VideoCapture:
    if source.startswith("usb:"):
        return cv2.VideoCapture(int(source[4:]))
    if source.startswith("file:"):
        return cv2.VideoCapture(source[5:])
    cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


class LiveSource:
    def __init__(self, source: str, name: str = "", max_fps: float | None = None) -> None:
        """max_fps: tốc độ tối đa cần lấy ảnh ra (chuyển màu + cấp phát). Luồng vẫn được đọc đủ mọi khung để không
        trễ/nghẽn bộ đệm; khung thừa bỏ trước bước chuyển YUV→BGR (giải mã chiếm ~43% CPU khi 6 camera — P6.3)."""
        self.source, self.name, self.max_fps = source, name or source, max_fps
        self._frame: Frame | None = None
        self._ts = 0.0
        self._seq = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"cam-{self.name}", daemon=True)
        self.connected = False
        self.fps = 0.0
        self.last_error: str | None = None

    def start(self) -> LiveSource:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        delay = 1.0
        while not self._stop.is_set():
            cap = open_capture(self.source)
            if not cap.isOpened():
                self.connected = False
                self.last_error = "không mở được nguồn"
                self._stop.wait(delay)
                delay = min(30.0, delay * 2)
                continue
            self.connected, delay = True, 1.0
            n, t0, last_out = 0, time.monotonic(), 0.0
            gap = 1.0 / self.max_fps if self.max_fps else 0.0
            while not self._stop.is_set():
                if not cap.grab():
                    self.last_error = "mất luồng"
                    break
                n += 1  # fps của camera = số khung nhận được (kể cả khung bỏ qua)
                now = time.monotonic()
                el = now - t0
                if el >= 2.0:
                    self.fps, n, t0 = n / el, 0, now
                if now - last_out >= gap:
                    ok, frame = cap.retrieve()
                    if not ok or frame is None:
                        self.last_error = "mất luồng"
                        break
                    last_out = now
                    with self._lock:
                        self._frame, self._ts, self._seq = (
                            np.asarray(frame, dtype=np.uint8),
                            time.time(),
                            self._seq + 1,
                        )
                if self.source.startswith("file:"):
                    time.sleep(1 / 25)  # file thử nghiệm: phát theo thời gian thực
            cap.release()
            self.connected = False
            if self.source.startswith("file:"):
                continue  # lặp lại video thử nghiệm
            self._stop.wait(delay)

    def latest(self, after_seq: int = 0) -> tuple[Frame, float, int] | None:
        with self._lock:
            if self._frame is None or self._seq <= after_seq:
                return None
            return self._frame, self._ts, self._seq


class FileSource:
    """Phát lại tuần tự một file video; ts = t0 + chỉ_số_khung / fps (tái lập)."""

    def __init__(self, path: Path, t0: float, every_n: int = 1) -> None:
        self.path, self.t0, self.every_n = path, t0, max(1, every_n)
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            raise FileNotFoundError(f"Không mở được video {path}")
        self.fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        self.frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()

    def __iter__(self) -> Iterator[tuple[Frame, float]]:
        cap = cv2.VideoCapture(str(self.path))
        i = 0
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if i % self.every_n == 0:
                    yield np.asarray(frame, dtype=np.uint8), self.t0 + i / self.fps
                i += 1
        finally:
            cap.release()
