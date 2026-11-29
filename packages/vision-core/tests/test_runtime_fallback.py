"""GPU lỗi khi đang chạy ⇒ tự chuyển sang CPU một lần (chaos test P6.4), không lặp lỗi ở mọi khung."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import pytest
from argus_vision import yolo


class FakeSession:
    def __init__(self, provider: str, fail: bool = False) -> None:
        self.provider, self.fail, self.calls = provider, fail, 0

    def get_providers(self) -> list[str]:
        return [self.provider]

    def run(self, _names: object, _feeds: object) -> list[np.ndarray]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("DmlCommandRecorder: 887A0005 device removed")
        return [np.full((1, 5, 3), 7.0, np.float32)]


def _detector(session: FakeSession) -> yolo.YoloDetector:
    d = yolo.YoloDetector.__new__(yolo.YoloDetector)
    d.model_path, d.session, d.input, d.size = Path("yolo11n.onnx"), session, "images", 640
    d._lock, d._swap, d.fell_back = threading.Lock(), threading.Lock(), False
    return d


def test_gpu_failure_switches_to_cpu_once(monkeypatch: pytest.MonkeyPatch) -> None:
    cpu = FakeSession("CPUExecutionProvider")
    created: list[str] = []

    def fake_create(path: Path, prefer: str = "auto") -> FakeSession:
        created.append(prefer)
        return cpu

    monkeypatch.setattr(yolo, "create_session", fake_create)
    gpu = FakeSession("DmlExecutionProvider", fail=True)
    d = _detector(gpu)
    blob = np.zeros((1, 3, 640, 640), np.float32)
    out = d._infer(blob)
    assert out.shape == (5, 3) and d.fell_back and d.session is cpu and created == ["cpu"]
    d._infer(blob)
    assert (
        gpu.calls == 1 and cpu.calls == 2 and created == ["cpu"]
    )  # không thử lại GPU, không tạo lại session


def test_cpu_failure_is_raised_not_looped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        yolo,
        "create_session",
        lambda *a, **k: pytest.fail("không được tạo lại session khi đã ở CPU"),
    )
    d = _detector(FakeSession("CPUExecutionProvider", fail=True))
    with pytest.raises(RuntimeError):
        d._infer(np.zeros((1, 3, 640, 640), np.float32))
    assert not d.fell_back
