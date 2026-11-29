"""Tối ưu mô hình cho Edge (P6.3): FP16 cho GPU, INT8 tĩnh (QDQ) cho CPU — kèm kiểm chứng độ chính xác.

    argus-ml optimize                    # sinh models/fp16, models/int8 (+ manifest) và đánh giá coco128
    python ml/src/argus_ml/optimize.py pose-agreement --variant fp16   # chạy bằng Python của Edge (argus_vision)

Nguyên tắc giữ độ chính xác: các lớp Conv (≈ toàn bộ chi phí tính) được hạ độ chính xác; riêng phần GIẢI MÃ của
đầu YOLO (`/model.23/` trừ Conv: DFL, sigmoid, cộng/trừ/nhân tọa độ, ghép tensor) giữ FP32 — nếu lượng tử chung
một thang cho tọa độ pixel (0–640) và xác suất (0–1) thì điểm tin cậy bị phá hỏng.
Kiểm chứng: detector — mAP trên coco128 có nhãn (Ultralytics val); pose — độ khớp với bản FP32 (OKS, recall).
Tệp này không import argus_ml ở mức mô-đun để chạy được bằng Python của Edge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
MODELS = ROOT / "models"
COCO128 = ROOT / "datasets" / "coco128" / "images" / "train2017"
# tên trong manifest → (tệp, kích thước đầu vào)
TARGETS = {
    "yolo11n-pose": ("yolo11n-pose.onnx", 640),
    "yolo11n": ("yolo11n.onnx", 640),
    "yolo11s-roi320": ("yolo11s-roi320.onnx", 320),
}
HEAD = "/model.23/"
# Sigma chuẩn COCO cho 17 điểm khớp (tính OKS)
KPT_SIGMAS = (
    np.array(
        [
            0.26,
            0.25,
            0.25,
            0.35,
            0.35,
            0.79,
            0.79,
            0.72,
            0.72,
            0.62,
            0.62,
            1.07,
            1.07,
            0.87,
            0.87,
            0.89,
            0.89,
        ]
    )
    / 10.0
)


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _head_decode_nodes(model: Any) -> list[str]:
    return [n.name for n in model.graph.node if n.name.startswith(HEAD) and n.op_type != "Conv"]


def to_fp16(src: Path, dst: Path) -> None:
    import onnx
    from onnxruntime.transformers.float16 import convert_float_to_float16

    m = onnx.load(str(src))
    m16 = convert_float_to_float16(m, keep_io_types=True, node_block_list=_head_decode_nodes(m))
    dst.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(m16, str(dst))


def _letterbox(img: np.ndarray, size: int) -> np.ndarray:
    import cv2

    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nw, nh = round(w * r), round(h * r)
    canvas = np.full((size, size, 3), 114, np.uint8)
    top, left = (size - nh) // 2, (size - nw) // 2
    canvas[top : top + nh, left : left + nw] = cv2.resize(
        img, (nw, nh), interpolation=cv2.INTER_LINEAR
    )
    return (
        cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    ).copy()


def calibration_images(n: int = 32) -> list[Path]:
    imgs = sorted(COCO128.glob("*.jpg"))
    if not imgs:
        raise FileNotFoundError(
            f"Không thấy ảnh coco128 tại {COCO128} — chạy đánh giá detector P4 trước (Ultralytics tự tải)"
        )
    return imgs[:n]


def to_int8(src: Path, dst: Path, size: int, images: list[Path]) -> None:
    import cv2
    import onnx
    from onnxruntime.quantization import (
        CalibrationDataReader,
        CalibrationMethod,
        QuantFormat,
        QuantType,
        quantize_static,
    )
    from onnxruntime.quantization.shape_inference import quant_pre_process

    class Reader(CalibrationDataReader):
        def __init__(self, name: str) -> None:
            self.name, self.it = name, iter(images)

        def get_next(self) -> dict[str, np.ndarray] | None:
            p = next(self.it, None)
            return None if p is None else {self.name: _letterbox(cv2.imread(str(p)), size)}

    dst.parent.mkdir(parents=True, exist_ok=True)
    pre = dst.with_name(dst.stem + ".pre.onnx")
    quant_pre_process(str(src), str(pre), skip_symbolic_shape=True)
    m = onnx.load(str(pre))
    try:
        quantize_static(
            str(pre),
            str(dst),
            Reader(m.graph.input[0].name),
            quant_format=QuantFormat.QDQ,
            per_channel=True,
            activation_type=QuantType.QUInt8,
            weight_type=QuantType.QInt8,
            # MinMax, KHÔNG chia lô. Bộ hiệu chuẩn histogram (Percentile/Entropy) của ORT giữ tensor trung gian của
            # mọi ảnh trong RAM (hết bộ nhớ với YOLO 640); còn `CalibMaxIntermediateOutputs` của ORT 1.32 xóa dữ
            # liệu mà không gộp dải giá trị (lỗi thư viện ⇒ âm thầm chỉ dùng lô cuối) — nên không dùng.
            calibrate_method=CalibrationMethod.MinMax,
            nodes_to_exclude=_head_decode_nodes(m),
            extra_options={"WeightSymmetric": True, "ActivationSymmetric": False},
        )
    finally:
        pre.unlink(missing_ok=True)


def build(variants: tuple[str, ...] = ("fp16", "int8")) -> dict[str, Any]:
    """Sinh models/<biến thể>/ + manifest (sha256, base_sha256, cách tối ưu) — thư mục models/ không commit."""
    base = json.loads((MODELS / "manifest.json").read_text("utf-8"))
    out: dict[str, Any] = {}
    images = calibration_images() if "int8" in variants else []
    for v in variants:
        manifest: dict[str, Any] = {}
        for name, (file, size) in TARGETS.items():
            src, dst = MODELS / file, MODELS / v / file
            t = time.perf_counter()
            to_fp16(src, dst) if v == "fp16" else to_int8(src, dst, size, images)
            manifest[name] = {
                **base[name],
                "file": file,
                "sha256": _sha256(dst),
                "precision": v,
                "base_sha256": base[name]["sha256"],
                "optimized_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "optimizer": "onnxruntime float16 (keep_io_types, đầu giải mã FP32)"
                if v == "fp16"
                else "onnxruntime quantize_static QDQ per-channel, MinMax, 32 ảnh coco128, đầu giải mã FP32",
            }
            out[f"{name}/{v}"] = {
                "mb": round(dst.stat().st_size / 2**20, 2),
                "s": round(time.perf_counter() - t, 1),
            }
        (MODELS / v / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
        )
    return out


def eval_detectors(out_dir: Path) -> list[dict[str, Any]]:
    """mAP trên coco128 (80 lớp, kèm AP từng lớp ARGUS quan tâm) cho FP32/FP16/INT8 — chạy CPU để so công bằng."""
    from ultralytics import YOLO

    interest = {0: "person", 67: "cell phone", 73: "book"}
    rows = []
    for name in ("yolo11n", "yolo11s-roi320"):
        file, size = TARGETS[name]
        for v, path in (
            ("fp32", MODELS / file),
            ("fp16", MODELS / "fp16" / file),
            ("int8", MODELS / "int8" / file),
        ):
            if not path.exists():
                continue
            r = YOLO(str(path), task="detect").val(
                data="coco128.yaml",
                imgsz=size,
                batch=1,
                device="cpu",
                plots=False,
                verbose=False,
                project=str(out_dir / "ultralytics"),
                name=f"{name}-{v}",
                exist_ok=True,
            )
            idx = list(r.box.ap_class_index)
            per = {
                lbl: round(float(r.box.ap[idx.index(ci)]), 4)
                for ci, lbl in interest.items()
                if ci in idx
            }
            rows.append(
                {
                    "model": name,
                    "precision": v,
                    "imgsz": size,
                    "map50": round(float(r.box.map50), 4),
                    "map50_95": round(float(r.box.map), 4),
                    "ap50_95": per,
                }
            )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "detectors.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n"
    )
    return rows


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _oks(k_ref: np.ndarray, k: np.ndarray, area: float) -> float:
    vis = k_ref[:, 2] > 0.5
    if not vis.any() or area <= 0:
        return float("nan")
    d2 = ((k_ref[:, :2] - k[:, :2]) ** 2).sum(1)
    e = d2 / (2 * area * KPT_SIGMAS**2 * 2 + np.finfo(float).eps)  # công thức OKS (s² = diện tích)
    return float(np.exp(-e)[vis].mean())


def pose_agreement(variant: str, provider: str = "cpu", n: int = 128) -> dict[str, Any]:
    """Độ khớp pose của bản tối ưu với FP32 trên ảnh coco128 — dùng ĐÚNG mã suy luận của Edge (argus_vision)."""
    import cv2
    from argus_vision.yolo import YoloPose

    ref, opt = (
        YoloPose(MODELS / "yolo11n-pose.onnx", prefer=provider),
        YoloPose(MODELS / variant / "yolo11n-pose.onnx", prefer=provider),
    )
    matched = total_ref = total_opt = 0
    oks: list[float] = []
    for p in sorted(COCO128.glob("*.jpg"))[:n]:
        img = cv2.imread(str(p))
        a, b = ref(img), opt(img)
        total_ref, total_opt = total_ref + len(a), total_opt + len(b)
        used: set[int] = set()
        for pa in a:
            ba = np.array([pa.box.x1, pa.box.y1, pa.box.x2, pa.box.y2])
            best, j_best = 0.0, -1
            for j, pb in enumerate(b):
                if j in used:
                    continue
                iou = _iou(ba, np.array([pb.box.x1, pb.box.y1, pb.box.x2, pb.box.y2]))
                if iou > best:
                    best, j_best = iou, j
            if best >= 0.5:
                used.add(j_best)
                matched += 1
                area = float((ba[2] - ba[0]) * (ba[3] - ba[1]))
                v = _oks(np.asarray(pa.keypoints), np.asarray(b[j_best].keypoints), area)
                if not np.isnan(v):
                    oks.append(v)
    return {
        "variant": variant,
        "provider": provider,
        "images": n,
        "persons_fp32": total_ref,
        "persons_variant": total_opt,
        "recall_vs_fp32": round(matched / total_ref, 4) if total_ref else None,
        "precision_vs_fp32": round(matched / total_opt, 4) if total_opt else None,
        "mean_oks_vs_fp32": round(float(np.mean(oks)), 4) if oks else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    bd = sub.add_parser("build")
    bd.add_argument("--variants", nargs="+", default=["fp16", "int8"], choices=["fp16", "int8"])
    ev = sub.add_parser("eval")
    ev.add_argument("--out", type=Path, default=ROOT / "ml" / "runs" / "optimize")
    pa = sub.add_parser("pose-agreement")
    pa.add_argument("--variant", choices=["fp16", "int8"], required=True)
    pa.add_argument("--provider", default="cpu")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        print(json.dumps(build(tuple(args.variants)), ensure_ascii=False, indent=1))
    elif args.cmd == "eval":
        print(json.dumps(eval_detectors(args.out), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(pose_agreement(args.variant, args.provider), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
