"""Xuất các mô hình YOLO (Ultralytics, AGPL-3.0) sang ONNX cho Edge Agent và ghi manifest.

Chạy bằng môi trường ML (có PyTorch + ultralytics):
    uv run --project ml python scripts/export_yolo.py
    uv run --project ml python scripts/export_yolo.py --only yolo11n-pose

Đầu ra (không commit — models/ nằm trong .gitignore):
    models/yolo11n-pose.onnx   — người + 17 keypoint, 640, dùng cho toàn khung hình
    models/yolo11n.onnx        — vật thể COCO, 640, dùng cho desk-cam/webcam (toàn khung)
    models/yolo11s-roi320.onnx — vật thể COCO, 320, dùng cho vùng bàn/tay đã cắt (camera phòng)
    models/manifest.json       — SHA-256, nguồn, giấy phép, tham số xuất (để tái lập & kiểm toán)

Trọng số gốc (.pt) do ultralytics tải từ GitHub release chính thức về models/_weights/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
WEIGHTS = MODELS / "_weights"

#: tên xuất → (trọng số, imgsz, nhiệm vụ)
TARGETS: dict[str, tuple[str, int, str]] = {
    "yolo11n-pose": ("yolo11n-pose.pt", 640, "pose"),
    "yolo11n": ("yolo11n.pt", 640, "detect"),
    "yolo11s-roi320": ("yolo11s.pt", 320, "detect"),
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", choices=sorted(TARGETS), help="Chỉ xuất các mô hình này")
    ap.add_argument("--opset", type=int, default=17)
    args = ap.parse_args()

    import ultralytics
    from ultralytics import YOLO

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    manifest_path = MODELS / "manifest.json"
    manifest: dict[str, dict[str, object]] = (
        json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    )
    cwd = Path.cwd()
    os.chdir(WEIGHTS)  # ultralytics tải trọng số về thư mục hiện hành
    try:
        for name in args.only or list(TARGETS):
            weights, imgsz, task = TARGETS[name]
            print(f"→ {name}: {weights} @ {imgsz} ({task})")
            model = YOLO(weights)
            exported = Path(
                model.export(
                    format="onnx",
                    imgsz=imgsz,
                    opset=args.opset,
                    simplify=True,
                    dynamic=False,
                    half=False,
                    batch=1,
                    nms=False,
                )
            )
            dest = MODELS / f"{name}.onnx"
            shutil.move(str(exported), dest)
            manifest[name] = {
                "file": dest.name,
                "sha256": _sha256(dest),
                "source_weights": weights,
                "source_sha256": _sha256(WEIGHTS / weights),
                "task": task,
                "imgsz": imgsz,
                "opset": args.opset,
                "classes": len(model.names),
                "license": "AGPL-3.0 (Ultralytics)",
                "exporter": f"ultralytics {ultralytics.__version__}",
                "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            print(f"  ✓ {dest.relative_to(ROOT)}  sha256={manifest[name]['sha256'][:16]}…")
    finally:
        os.chdir(cwd)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"Đã ghi {manifest_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
