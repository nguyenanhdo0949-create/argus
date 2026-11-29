"""Làm mờ khuôn mặt người không liên quan trong bằng chứng khi xuất ra ngoài (P6.5, docs/compliance/dsr-process.md).

- Bản làm mờ là BẢN PHÁI SINH: bản gốc giữ nguyên trong kho, băm gốc vẫn nằm trong niêm phong Merkle.
- `keep` (x1, y1, x2, y2 chuẩn hóa 0–1) là vùng chủ thể do Edge gửi kèm bằng chứng: khuôn mặt có tâm trong vùng này được
  giữ; mọi khuôn mặt khác bị pixel hóa + làm mờ (không khôi phục được). Không có `keep` ⇒ làm mờ TẤT CẢ khuôn mặt.
- Video: vùng làm mờ của khung trước được áp tiếp vào khung sau — bộ phát hiện bỏ sót một khung thì mặt vẫn không lộ.
- Thiếu mô hình phát hiện ⇒ `RedactionUnavailable`: KHÔNG BAO GIỜ âm thầm xuất bản chưa làm mờ.
Giới hạn: khuôn mặt quá nhỏ/bị che có thể không được phát hiện ⇒ quy trình yêu cầu người xem lại trước khi gửi ra ngoài.
"""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from argus_api.services.face import YUNET_FILE

Frame = npt.NDArray[np.uint8]
Box = tuple[int, int, int, int]  # x0, y0, x1, y1 (pixel)
Keep = tuple[float, float, float, float] | None


class RedactionUnavailable(RuntimeError):
    pass


def _expand(
    x: float, y: float, w: float, h: float, width: int, height: int, k: float = 0.25
) -> Box:
    return (
        max(0, int(x - k * w)),
        max(0, int(y - k * h)),
        min(width, int(x + (1 + k) * w)),
        min(height, int(y + (1 + k) * h)),
    )


def obscure(img: Frame, box: Box) -> None:
    """Pixel hóa thô (≤ 8 ô mỗi chiều) rồi làm mờ — tại chỗ."""
    x0, y0, x1, y1 = box
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return
    h, w = roi.shape[:2]
    small = cv2.resize(
        roi, (max(1, min(8, w // 4)), max(1, min(8, h // 4))), interpolation=cv2.INTER_AREA
    )
    block = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
    img[y0:y1, x0:x1] = cv2.GaussianBlur(block, (0, 0), sigmaX=max(2.0, max(w, h) / 6))


class FaceRedactor:
    def __init__(self, models_dir: Path, score: float = 0.6) -> None:
        path = models_dir / YUNET_FILE
        if not path.exists():
            raise RedactionUnavailable(
                f"Thiếu mô hình phát hiện khuôn mặt {YUNET_FILE} — không thể xuất bản làm mờ"
            )
        self._det = cv2.FaceDetectorYN.create(str(path), "", (320, 320), score, 0.3, 5000)
        self._lock = threading.Lock()

    def faces(self, img: Frame) -> list[tuple[float, float, float, float]]:
        """Hộp khuôn mặt (x, y, w, h) theo pixel."""
        h, w = img.shape[:2]
        with self._lock:
            self._det.setInputSize((w, h))
            _, found = self._det.detect(img)
        return (
            []
            if found is None
            else [(float(f[0]), float(f[1]), float(f[2]), float(f[3])) for f in found]
        )

    def boxes_to_hide(self, img: Frame, keep: Keep) -> list[Box]:
        h, w = img.shape[:2]
        out = []
        for x, y, fw, fh in self.faces(img):
            cx, cy = (x + fw / 2) / w, (y + fh / 2) / h
            if keep is not None and keep[0] <= cx <= keep[2] and keep[1] <= cy <= keep[3]:
                continue
            out.append(_expand(x, y, fw, fh, w, h))
        return out

    def image(self, data: bytes, keep: Keep = None) -> tuple[bytes, int]:
        decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if decoded is None:
            raise ValueError("Ảnh bằng chứng không giải mã được")
        img: Frame = np.ascontiguousarray(decoded, dtype=np.uint8)
        boxes = self.boxes_to_hide(img, keep)
        for b in boxes:
            obscure(img, b)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise ValueError("Không mã hóa được ảnh làm mờ")
        return buf.tobytes(), len(boxes)

    def video(self, data: bytes, keep: Keep = None) -> tuple[bytes, dict[str, int]]:
        """→ (MP4 làm mờ — MPEG-4 Part 2 vì OpenCV không kèm bộ mã H.264; phát được bằng VLC/trình phát máy tính, thống kê)."""
        with tempfile.TemporaryDirectory(prefix="argus-redact-") as tmp:
            src, dst = Path(tmp) / "in.mp4", Path(tmp) / "out.mp4"
            src.write_bytes(data)
            cap = cv2.VideoCapture(str(src))
            if not cap.isOpened():
                raise ValueError("Video bằng chứng không mở được")
            fps = cap.get(cv2.CAP_PROP_FPS) or 8.0
            writer: cv2.VideoWriter | None = None
            frames = hidden = 0
            prev: list[Box] = []
            try:
                while True:
                    ok, raw = cap.read()
                    if not ok or raw is None:
                        break
                    frame: Frame = np.ascontiguousarray(raw, dtype=np.uint8)
                    if writer is None:
                        h, w = frame.shape[:2]
                        writer = cv2.VideoWriter(
                            str(dst), cv2.VideoWriter.fourcc(*"mp4v"), fps, (w, h)
                        )
                    cur = self.boxes_to_hide(frame, keep)
                    for b in (
                        cur + prev
                    ):  # phủ tiếp vùng của khung trước: một khung phát hiện sót không làm lộ mặt
                        obscure(frame, b)
                    writer.write(frame)
                    frames, hidden, prev = frames + 1, hidden + len(cur), cur
            finally:
                cap.release()
                if writer is not None:
                    writer.release()
            if frames == 0:
                raise ValueError("Video bằng chứng không có khung hình")
            return dst.read_bytes(), {"frames": frames, "faces_obscured": hidden}
