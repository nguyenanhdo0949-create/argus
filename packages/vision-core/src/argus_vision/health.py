"""Sức khỏe camera & phát hiện phá hoại (V16) — Phần V.2.h của kế hoạch.

Tính trên ảnh xám thu nhỏ (rộng 320 px), chi phí < 1 ms/khung:
- che ống kính: tỷ lệ ô lưới phẳng (độ lệch chuẩn thấp) hoặc tối;
- tắt đèn / tối bất thường: độ sáng sụt so với ảnh tham chiếu;
- mất nét / bôi bẩn: phương sai Laplacian < 45% tham chiếu;
- bị xoay/dịch: tương quan pha (phase correlation) với ảnh tham chiếu — bất biến độ sáng, không bị
  ảnh hưởng bởi người di chuyển (nền tĩnh chiếm ưu thế); đáp ứng đỉnh thấp ⇒ cảnh đã đổi hẳn;
- đóng băng (luồng phát lại/ảnh tĩnh giả): chênh lệch khung liên tiếp < nhiễu cảm biến tối thiểu.
Ảnh tham chiếu lập sau `ref_after_s` giây khỏe mạnh và chỉ được làm mới chậm khi KHÔNG có dấu hiệu
phá hoại — kẻ gian không thể "dạy" hệ thống chấp nhận góc quay mới bằng cách xoay từ từ trong lúc
đang bị cảnh báo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
import numpy.typing as npt

GRID = (8, 6)


@dataclass(slots=True)
class HealthReading:
    status: str  # OK | DEGRADED | TAMPERED
    tamper: float
    kind: str | None
    metrics: dict[str, float] = field(default_factory=dict)


class CameraHealthMonitor:
    def __init__(
        self,
        width: int = 320,
        ref_after_s: float = 8.0,
        frozen_s: float = 3.0,
        refresh_s: float = 120.0,
    ) -> None:
        self.width = width
        self.ref_after_s, self.frozen_s, self.refresh_s = ref_after_s, frozen_s, refresh_s
        self._prev: npt.NDArray[np.float32] | None = None
        self._ref: npt.NDArray[np.float32] | None = None
        self._ref_sharp = 0.0
        self._ref_bright = 0.0
        self._healthy_since: float | None = None
        self._frozen_since: float | None = None
        self._window: npt.NDArray[np.float32] | None = None
        self._acc: list[npt.NDArray[np.float32]] = []

    @property
    def has_reference(self) -> bool:
        return self._ref is not None

    def _gray(self, frame: npt.NDArray[np.uint8]) -> npt.NDArray[np.float32]:
        h, w = frame.shape[:2]
        size = (self.width, max(8, round(h * self.width / w)))
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        return cv2.resize(g, size, interpolation=cv2.INTER_AREA).astype(np.float32)

    def update(self, frame: npt.NDArray[np.uint8], ts: float) -> HealthReading:
        g = self._gray(frame)
        bright, contrast = float(g.mean()), float(g.std())
        sharp = float(cv2.Laplacian(g, cv2.CV_32F).var())
        gh, gw = g.shape
        cells = g[: gh - gh % GRID[1], : gw - gw % GRID[0]].reshape(
            GRID[1], gh // GRID[1], GRID[0], gw // GRID[0]
        )
        cell_std = cells.std(axis=(1, 3))
        cell_mean = cells.mean(axis=(1, 3))
        flat = float(((cell_std < 4.0) | (cell_mean < 18.0)).mean())

        mad = (
            float(np.abs(g - self._prev).mean())
            if self._prev is not None and self._prev.shape == g.shape
            else 99.0
        )
        self._prev = g
        if mad < 0.12:
            self._frozen_since = self._frozen_since if self._frozen_since is not None else ts
        else:
            self._frozen_since = None

        scores: dict[str, float] = {
            "occluded": float(np.clip((flat - 0.35) / 0.4, 0, 1)),
            "frozen": 1.0
            if self._frozen_since is not None and ts - self._frozen_since >= self.frozen_s
            else 0.0,
        }
        shift = response = 0.0
        if self._ref is not None:
            if self._window is None or self._window.shape != g.shape:
                self._window = np.asarray(
                    cv2.createHanningWindow((g.shape[1], g.shape[0]), cv2.CV_32F), dtype=np.float32
                )
            (dx, dy), response = cv2.phaseCorrelate(self._ref, g, self._window)
            shift = float(np.hypot(dx, dy)) / g.shape[1]
            disp = float(np.clip((shift - 0.02) / 0.04, 0, 1))
            if response < 0.05 and scores["occluded"] < 0.5:
                disp = max(disp, 0.8)  # cảnh thay đổi hoàn toàn (camera bị quay đi)
            scores["displaced"] = disp
            if self._ref_sharp > 20.0:
                scores["defocus"] = float(np.clip((0.45 - sharp / self._ref_sharp) / 0.25, 0, 1))
            if self._ref_bright > 45.0:
                scores["dark"] = float(np.clip((0.4 - bright / self._ref_bright) / 0.25, 0, 1))
        elif bright < 12.0:
            scores["dark"] = 1.0

        kind, tamper = max(scores.items(), key=lambda kv: kv[1])
        healthy = tamper < 0.1
        if healthy:
            self._healthy_since = self._healthy_since if self._healthy_since is not None else ts
            self._maybe_reference(g, ts, sharp, bright)
        else:
            self._healthy_since = None
            self._acc.clear()
        status = "TAMPERED" if tamper >= 0.6 else ("DEGRADED" if tamper >= 0.3 else "OK")
        return HealthReading(
            status=status,
            tamper=round(tamper, 3),
            kind=kind if tamper >= 0.3 else None,
            metrics={
                "brightness": round(bright, 1),
                "contrast": round(contrast, 1),
                "sharpness": round(sharp, 1),
                "flat_ratio": round(flat, 3),
                "shift": round(shift, 4),
                "response": round(float(response), 3),
                "frame_diff": round(mad, 3) if mad < 99 else -1.0,
            },
        )

    def _maybe_reference(
        self, g: npt.NDArray[np.float32], ts: float, sharp: float, bright: float
    ) -> None:
        assert self._healthy_since is not None
        healthy_for = ts - self._healthy_since
        if self._ref is None:
            if healthy_for >= self.ref_after_s * 0.5:
                self._acc.append(g)
            if healthy_for >= self.ref_after_s and self._acc:
                self._set_ref(
                    np.median(np.stack(self._acc[-15:]), axis=0).astype(np.float32), sharp, bright
                )
        elif healthy_for >= self.refresh_s:
            # Làm mới chậm theo ánh sáng tự nhiên (chỉ khi khỏe liên tục đủ lâu)
            self._set_ref(
                (0.9 * self._ref + 0.1 * g).astype(np.float32),
                0.9 * self._ref_sharp + 0.1 * sharp,
                0.9 * self._ref_bright + 0.1 * bright,
            )
            self._healthy_since = ts

    def _set_ref(self, g: npt.NDArray[np.float32], sharp: float, bright: float) -> None:
        self._ref, self._ref_sharp, self._ref_bright = g, sharp, bright
        self._acc.clear()
