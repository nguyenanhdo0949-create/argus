"""Chạy các phép đo trên dữ liệu công khai và sinh báo cáo.

    python -m argus_ml.eval_public face       # LFW (YuNet + SFace)
    python -m argus_ml.eval_public detector   # coco128 (YOLO11 PyTorch vs ONNX, 640 vs 320)
    python -m argus_ml.eval_public report     # gom mọi kết quả → docs/evaluation/report.md
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from argus_ml import report
from argus_ml.detector_eval import evaluate as det_eval
from argus_ml.face_eval import evaluate_lfw

ROOT = Path(__file__).resolve().parents[3]
RUNS = ROOT / "ml" / "runs"
DOCS = ROOT / "docs" / "evaluation"


def main(cmd: str) -> int:
    if cmd == "face":
        print(evaluate_lfw(ROOT / "ml" / "data" / "raw" / "lfw", RUNS / "public"))
    elif cmd == "detector":
        for r in det_eval(RUNS / "public"):
            print(r)
    elif cmd == "report":
        DOCS.mkdir(parents=True, exist_ok=True)
        (DOCS / "img").mkdir(exist_ok=True)
        roc = RUNS / "public" / "face_lfw_roc.png"
        if roc.exists():
            shutil.copyfile(roc, DOCS / "img" / "face_lfw_roc.png")
        report.write(
            DOCS / "report.md",
            report.load(RUNS / "synth" / "report.json"),
            report.load(RUNS / "public" / "face_lfw.json"),
            report.load(RUNS / "public" / "detector_coco128.json"),
            report.load(RUNS / "perf.json"),
        )
        print(f"Đã ghi {DOCS / 'report.md'}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
