"""Làm mờ khuôn mặt người không liên quan (P6.5): vùng chủ thể được giữ, mặt khác bị che, video che tiếp khung bỏ sót."""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest
from argus_api.services.redact import FaceRedactor, RedactionUnavailable, obscure

ROOT = Path(__file__).resolve().parents[4]
YUNET = ROOT / "models" / "face_detection_yunet_2023mar.onnx"
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"


def _noise(h: int = 240, w: int = 320, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 255, (h, w, 3), dtype=np.uint8)


def _stub(faces_per_call: list[list[tuple[float, float, float, float]]]) -> FaceRedactor:
    """Bộ làm mờ với bộ phát hiện giả (không cần mô hình): mỗi lần gọi trả danh sách mặt kế tiếp."""
    r = FaceRedactor.__new__(FaceRedactor)
    r._lock = threading.Lock()
    calls = iter(faces_per_call)
    r.faces = lambda img: next(calls, [])  # type: ignore[method-assign]
    return r


def test_obscure_changes_only_the_box() -> None:
    img = _noise()
    before = img.copy()
    obscure(img, (40, 40, 120, 120))
    assert not np.array_equal(img[40:120, 40:120], before[40:120, 40:120])
    assert np.array_equal(img[130:, :], before[130:, :]) and np.array_equal(
        img[:, 130:], before[:, 130:]
    )


def test_keep_subject_hide_others_in_image() -> None:
    img = _noise()
    _, buf = cv2.imencode(".png", img)
    # Hai "khuôn mặt": một trong vùng chủ thể (nửa trái), một ngoài vùng
    r = _stub([[(20.0, 20.0, 40.0, 40.0), (240.0, 20.0, 40.0, 40.0)]])
    out, n = r.image(buf.tobytes(), keep=(0.0, 0.0, 0.5, 1.0))
    assert n == 1
    red = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)
    subject, other = (slice(25, 55), slice(25, 55)), (slice(25, 55), slice(245, 275))
    # Vùng bị che trở nên gần như phẳng; vùng chủ thể giữ kết cấu (chỉ sai số nén JPEG)
    assert red[other].std() < 0.3 * img[other].std()
    assert red[subject].std() > 0.7 * img[subject].std()
    # Không có vùng chủ thể ⇒ che mọi khuôn mặt
    assert (
        _stub([[(20.0, 20.0, 40.0, 40.0), (240.0, 20.0, 40.0, 40.0)]]).image(
            buf.tobytes(), keep=None
        )[1]
        == 2
    )


def test_video_carries_previous_boxes_over_missed_frame() -> None:
    frames = [_noise(seed=i) for i in range(6)]
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.mp4"
        w = cv2.VideoWriter(str(src), cv2.VideoWriter.fourcc(*"mp4v"), 8.0, (320, 240))
        for f in frames:
            w.write(f)
        w.release()
        face = (100.0, 80.0, 50.0, 50.0)
        # Khung 3 bộ phát hiện bỏ sót (trả rỗng) — vẫn phải bị che nhờ vùng của khung 2
        r = _stub([[face], [face], [], [face], [face], [face]])
        out, stats = r.video(src.read_bytes(), keep=None)
        assert stats == {"frames": 6, "faces_obscured": 5}
        dst = Path(tmp) / "out.mp4"
        dst.write_bytes(out)
        cap = cv2.VideoCapture(str(dst))
        got = []
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            got.append(fr)
        cap.release()
    assert len(got) == 6
    region = (slice(95, 125), slice(115, 145))
    # Ảnh nhiễu sau khi che gần như phẳng: độ lệch chuẩn vùng mặt giảm mạnh ở MỌI khung, kể cả khung bỏ sót
    assert all(got[i][region].std() < 0.5 * frames[i][region].std() for i in range(6))


def test_missing_model_refuses() -> None:
    with tempfile.TemporaryDirectory() as tmp, pytest.raises(RedactionUnavailable):
        FaceRedactor(Path(tmp))


@pytest.mark.skipif(
    not (YUNET.exists() and SAMPLE.exists()), reason="cần mô hình YuNet và ảnh mẫu công khai"
)
def test_real_detector_on_public_sample() -> None:
    data = SAMPLE.read_bytes()
    r = FaceRedactor(YUNET.parent)
    out, n = r.image(data, keep=None)
    assert n >= 1 and out != data
    assert r.image(data, keep=(0.0, 0.0, 1.0, 1.0))[1] == 0  # cả khung là vùng chủ thể ⇒ không che
