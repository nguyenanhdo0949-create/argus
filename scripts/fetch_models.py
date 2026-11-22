"""Tải mô hình & font cần thiết từ nguồn chính thức, kiểm tra SHA-256 nếu đã ghim.

Cách dùng:
    uv run python scripts/fetch_models.py            # Core: khuôn mặt + font
    uv run python scripts/fetch_models.py --edge     # thêm mô hình cho Edge (MediaPipe, VAD)

Mô hình KHÔNG được commit vào git (xem .gitignore); font (giấy phép SIL OFL) được commit.
YOLO được xuất ra ONNX bằng scripts/export_yolo.py (cần ultralytics).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
FONTS = ROOT / "apps" / "api" / "src" / "argus_api" / "assets" / "fonts"
LOCK = ROOT / "scripts" / "models.lock.json"

CORE = {
    MODELS / "face_detection_yunet_2023mar.onnx": [
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
    ],
    MODELS / "face_recognition_sface_2021dec.onnx": [
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
    ],
    FONTS / "BeVietnamPro-Regular.ttf": [
        "https://github.com/google/fonts/raw/main/ofl/bevietnampro/BeVietnamPro-Regular.ttf",
    ],
    FONTS / "BeVietnamPro-Bold.ttf": [
        "https://github.com/google/fonts/raw/main/ofl/bevietnampro/BeVietnamPro-Bold.ttf",
    ],
    FONTS / "OFL.txt": [
        "https://github.com/google/fonts/raw/main/ofl/bevietnampro/OFL.txt",
    ],
}

EDGE = {
    MODELS / "face_landmarker.task": [
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
    ],
    MODELS / "silero_vad.onnx": [
        "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
    ],
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(urls: list[str], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "argus-fetch/1.0"})  # noqa: S310
            with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 — URL cố định, nguồn chính thức
                data = r.read()
            if data.startswith(b"version https://git-lfs"):
                raise RuntimeError("nhận được con trỏ Git LFS thay vì file thật")
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return
        except Exception as exc:  # thử nguồn dự phòng
            last = exc
            print(f"  ! {url} → {exc}")
    raise SystemExit(f"Không tải được {dest.name}: {last}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--edge", action="store_true", help="Tải thêm mô hình cho Edge Agent")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    lock: dict[str, str] = json.loads(LOCK.read_text("utf-8")) if LOCK.exists() else {}
    targets = dict(CORE)
    if args.edge:
        targets.update(EDGE)
    changed = False
    for dest, urls in targets.items():
        rel = dest.relative_to(ROOT).as_posix()
        if dest.exists() and not args.force:
            print(f"✓ đã có {rel}")
        else:
            print(f"↓ tải {rel}")
            _download(urls, dest)
        digest = _sha256(dest)
        if rel in lock and lock[rel] != digest:
            print(f"✗ SHA-256 không khớp với models.lock.json cho {rel}", file=sys.stderr)
            return 2
        if rel not in lock:
            lock[rel] = digest
            changed = True
    if changed:
        LOCK.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", "utf-8")
        print(f"Đã ghim SHA-256 mới vào {LOCK.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
