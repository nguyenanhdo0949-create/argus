"""Huấn luyện detector chuyên biệt ARGUS (điện thoại, đồng hồ thông minh, tai nghe, phao…) — tái lập.

Mỗi lần chạy ghi `ml/runs/train/<tên>/run.json`: tham số, hạt giống, SHA-256 tệp cấu hình dữ liệu,
commit git, chỉ số cuối, đường dẫn ONNX đã xuất + SHA-256 ⇒ một mô hình triển khai luôn truy được về
đúng dữ liệu và mã đã tạo ra nó (yêu cầu kiểm toán của hệ thống AI rủi ro cao — EU AI Act).

Lớp nghiệp vụ (dataset YAML phải dùng đúng thứ tự này để Edge ánh xạ hành vi):
    0 phone · 1 smartwatch · 2 earphone · 3 cheat_sheet · 4 book · 5 calculator_programmable · 6 smart_glasses
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
ARGUS_CLASSES = [
    "phone",
    "smartwatch",
    "earphone",
    "cheat_sheet",
    "book",
    "calculator_programmable",
    "smart_glasses",
]


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _git() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def train(
    data: str,
    name: str,
    base: str = "yolo11s.pt",
    epochs: int = 100,
    imgsz: int = 640,
    batch: int = 16,
    seed: int = 0,
    device: str = "0",
    export_name: str | None = None,
) -> dict[str, Any]:
    from ultralytics import YOLO

    run_dir = ROOT / "ml" / "runs" / "train"
    weights = ROOT / "models" / "_weights" / base
    model = YOLO(str(weights if weights.exists() else base))
    r = model.train(
        data=data,
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        seed=seed,
        deterministic=True,
        device=device,
        project=str(run_dir),
        name=name,
        exist_ok=True,
        plots=False,
        verbose=False,
    )
    best = Path(r.save_dir) / "weights" / "best.pt"
    record: dict[str, Any] = {
        "name": name,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": _git(),
        "base_weights": base,
        "data": data,
        "data_yaml_sha256": _sha(Path(data))
        if Path(data).exists()
        else f"(bộ dữ liệu tích hợp: {data})",
        "params": {
            "epochs": epochs,
            "imgsz": imgsz,
            "batch": batch,
            "seed": seed,
            "device": device,
        },
        "metrics": {k: round(float(v), 4) for k, v in (r.results_dict or {}).items()},
        "best_weights": str(best.relative_to(ROOT)) if best.exists() else None,
    }
    if export_name and best.exists():
        onnx = Path(
            YOLO(str(best)).export(
                format="onnx", imgsz=imgsz, opset=17, simplify=True, dynamic=False
            )
        )
        dest = ROOT / "models" / f"{export_name}.onnx"
        shutil.copyfile(onnx, dest)
        record["onnx"] = {"file": dest.name, "sha256": _sha(dest)}
    (Path(r.save_dir) / "run.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1), "utf-8"
    )
    return record
