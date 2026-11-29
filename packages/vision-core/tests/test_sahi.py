from pathlib import Path

import cv2
import pytest
from argus_vision.sahi import sliced_detect, tiles
from argus_vision.yolo import YoloDetector

ROOT = Path(__file__).resolve().parents[3]
MODELS = ROOT / "models"
SAMPLE = ROOT / "ml" / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"


def test_tiles_cover_whole_image_with_overlap() -> None:
    ts = tiles(1920, 1080, 640, 0.2)
    for x1, y1, x2, y2 in ts:
        assert x2 - x1 <= 640 and y2 - y1 <= 640
    for x in range(0, 1920, 37):
        for y in range(0, 1080, 37):
            assert any(x1 <= x < x2 and y1 <= y < y2 for x1, y1, x2, y2 in ts), (x, y)
    assert tiles(320, 240, 640, 0.2) == [(0, 0, 320, 240)]


@pytest.mark.skipif(
    not (MODELS / "yolo11n.onnx").exists() or not SAMPLE.exists(), reason="thiếu mô hình/ảnh mẫu"
)
def test_sliced_detection_keeps_full_frame_results_without_duplicates() -> None:
    det = YoloDetector(MODELS / "yolo11n.onnx")
    img = cv2.imread(str(SAMPLE))
    full = [d for d in det(img) if d.label == "person"]
    sliced = [d for d in sliced_detect(det, img, tile=480, overlap=0.25) if d.label == "person"]
    assert len(sliced) >= len(full) >= 3
    # NMS gộp: không có hai hộp "person" trùng nhau quá IoU 0.5
    for i, a in enumerate(sliced):
        for b in sliced[i + 1 :]:
            assert a.box.iou(b.box) <= 0.5
