"""Đánh giá detector trên coco128 (Ultralytics, ảnh COCO CC-BY) cho các lớp ARGUS quan tâm.

So sánh: (1) trọng số gốc PyTorch vs bản ONNX đã xuất (kiểm chứng xuất mô hình không làm giảm chất
lượng); (2) cùng mô hình ở 640 vs 320 px — lượng hóa vì sao vật nhỏ (điện thoại) cần soi vùng ROI.
coco128 chỉ có 128 ảnh ⇒ số liệu mang tính kiểm tra tính đúng, không thay cho đánh giá trên dữ liệu
phòng thi thật (docs/data/protocol.md).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
CLASSES = {0: "person", 67: "cell phone", 73: "book"}


def _val(model_path: Path, imgsz: int, device: str, workdir: Path) -> dict[str, Any]:
    from ultralytics import YOLO

    m = YOLO(str(model_path), task="detect")
    r = m.val(
        data="coco128.yaml",
        imgsz=imgsz,
        batch=1,
        device=device,
        classes=list(CLASSES),
        plots=False,
        verbose=False,
        project=str(workdir),
        name=f"{model_path.stem}-{imgsz}",
        exist_ok=True,
    )
    per = {}
    for ci, name in CLASSES.items():
        if ci in list(r.box.ap_class_index):
            k = list(r.box.ap_class_index).index(ci)
            per[name] = {
                "map50": round(float(r.box.ap50[k]), 4),
                "map50_95": round(float(r.box.ap[k]), 4),
            }
    return {
        "model": model_path.name,
        "imgsz": imgsz,
        "map50": round(float(r.box.map50), 4),
        "map50_95": round(float(r.box.map), 4),
        "per_class": per,
        "speed_ms": {k: round(v, 2) for k, v in r.speed.items()},
    }


def evaluate(out_dir: Path, device: str = "0") -> list[dict[str, Any]]:
    w, m = ROOT / "models" / "_weights", ROOT / "models"
    runs = [
        (w / "yolo11n.pt", 640, device),
        (m / "yolo11n.onnx", 640, "cpu"),
        (w / "yolo11s.pt", 640, device),
        (w / "yolo11s.pt", 320, device),
        (m / "yolo11s-roi320.onnx", 320, "cpu"),
    ]
    out = [_val(p, s, d, out_dir / "ultralytics") for p, s, d in runs if p.exists()]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "detector_coco128.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), "utf-8"
    )
    return out


def coco128_instances() -> dict[str, int]:
    """Số đối tượng thật trong coco128 theo lớp — cần để đọc đúng độ tin cậy của AP (ít mẫu ⇒ nhiễu lớn)."""
    try:
        from ultralytics.utils import SETTINGS

        labels = Path(SETTINGS["datasets_dir"]) / "coco128" / "labels" / "train2017"
        counts = dict.fromkeys(CLASSES.values(), 0)
        for f in labels.glob("*.txt"):
            for line in f.read_text().splitlines():
                c = int(line.split()[0]) if line.strip() else -1
                if c in CLASSES:
                    counts[CLASSES[c]] += 1
        return counts
    except (ImportError, OSError, KeyError, ValueError):
        return {}
