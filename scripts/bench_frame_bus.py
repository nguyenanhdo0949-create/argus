"""Đo chi phí trao khung hình giữa luồng đọc camera và luồng suy luận (ADR-0022).

    uv run python scripts/bench_frame_bus.py

So sánh: (a) khe "khung mới nhất" trong cùng tiến trình (Edge hiện tại — trao tham chiếu mảng numpy, không sao chép);
(b) bộ nhớ dùng chung giữa hai tiến trình (`multiprocessing.shared_memory`) — bên ghi chép khung vào vùng chung, bên
đọc chép ra để không bị ghi đè giữa chừng. Khung 1920×1080 BGR (6,2 MB) như camera IP 2 MP.
"""

from __future__ import annotations

import statistics
import threading
import time
from multiprocessing import shared_memory

import numpy as np

SHAPE = (1080, 1920, 3)
N = 300


class LatestFrame:
    """Khe giữ khung mới nhất — đúng cơ chế của `argus_edge.camera.LiveSource`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._seq = 0

    def put(self, f: np.ndarray) -> None:
        with self._lock:
            self._frame, self._seq = f, self._seq + 1

    def get(self) -> tuple[int, np.ndarray | None]:
        with self._lock:
            return self._seq, self._frame


def _p50_p99(xs: list[float]) -> str:
    q = statistics.quantiles(xs, n=100)
    return f"p50 {statistics.median(xs) * 1e3:.3f} ms · p99 {q[98] * 1e3:.3f} ms"


def main() -> None:
    rng = np.random.default_rng(0)
    frames = [rng.integers(0, 255, SHAPE, dtype=np.uint8) for _ in range(4)]

    slot, inproc = LatestFrame(), []
    for i in range(N):
        t0 = time.perf_counter()
        slot.put(frames[i % 4])
        _, f = slot.get()
        inproc.append(time.perf_counter() - t0)
        assert f is not None

    shm = shared_memory.SharedMemory(create=True, size=frames[0].nbytes)
    try:
        view = np.ndarray(SHAPE, dtype=np.uint8, buffer=shm.buf)
        shared = []
        for i in range(N):
            t0 = time.perf_counter()
            np.copyto(view, frames[i % 4])  # bên ghi
            out = view.copy()  # bên đọc: chép ra trước khi khung sau ghi đè
            shared.append(time.perf_counter() - t0)
            assert out.shape == SHAPE
        del view
    finally:
        shm.close()
        shm.unlink()

    print(f"Khung {SHAPE[1]}×{SHAPE[0]} BGR ({frames[0].nbytes / 1e6:.1f} MB), {N} lần")
    print(f"  (a) khe khung mới nhất, cùng tiến trình : {_p50_p99(inproc)}")
    print(
        f"  (b) bộ nhớ dùng chung, hai tiến trình  : {_p50_p99(shared)} (chưa tính đồng bộ giữa tiến trình)"
    )


if __name__ == "__main__":
    main()
