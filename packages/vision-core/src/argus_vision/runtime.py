"""ONNX Runtime — runtime suy luận duy nhất (ADR-005). Tự chọn GPU khả dụng: CUDA → DirectML → CPU."""

from __future__ import annotations

import logging
from pathlib import Path

import onnxruntime as ort

log = logging.getLogger(__name__)

_PREFERENCE = ["TensorrtExecutionProvider", "CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"]


def available_providers() -> list[str]:
    return list(ort.get_available_providers())


def choose_providers(prefer: str = "auto") -> list[str]:
    avail = available_providers()
    if prefer == "cpu":
        return ["CPUExecutionProvider"]
    if prefer != "auto":
        wanted = {"cuda": "CUDAExecutionProvider", "dml": "DmlExecutionProvider", "tensorrt": "TensorrtExecutionProvider"}.get(prefer, prefer)
        return [wanted, "CPUExecutionProvider"] if wanted in avail else ["CPUExecutionProvider"]
    # TensorRT chỉ dùng khi được chọn rõ (cần build engine lâu ở lần đầu)
    return [p for p in _PREFERENCE[1:] if p in avail] or ["CPUExecutionProvider"]


def create_session(path: Path | str, prefer: str = "auto", intra_threads: int | None = None) -> ort.InferenceSession:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Không thấy mô hình {path} — chạy scripts/export_yolo.py hoặc scripts/fetch_models.py --edge")
    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    if intra_threads:
        opts.intra_op_num_threads = intra_threads
    providers = choose_providers(prefer)
    if "DmlExecutionProvider" in providers:
        opts.enable_mem_pattern = False  # DirectML yêu cầu tắt mem pattern
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    try:
        session = ort.InferenceSession(str(path), sess_options=opts, providers=providers)
    except Exception as exc:  # GPU lỗi → rơi về CPU (chế độ suy giảm)
        log.warning("Không khởi tạo được %s trên %s (%s) — chuyển CPU", path.name, providers, exc)
        session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
    return session


def active_provider(session: ort.InferenceSession) -> str:
    return str(session.get_providers()[0])
