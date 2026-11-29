"""Chọn độ chính xác mô hình (P6.3): auto ⇒ GPU dùng FP16, CPU dùng FP32; thiếu biến thể ⇒ quay về FP32."""

from __future__ import annotations

from pathlib import Path

import pytest
from argus_edge import models
from argus_edge.models import POSE, resolve_precision


def _variant(root: Path, name: str) -> None:
    (root / name).mkdir(parents=True)
    (root / name / POSE).write_bytes(b"onnx")


def test_auto_picks_fp16_on_gpu_and_fp32_on_cpu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _variant(tmp_path, "fp16")
    monkeypatch.setattr(
        models, "choose_providers", lambda prefer: ["DmlExecutionProvider", "CPUExecutionProvider"]
    )
    assert resolve_precision(tmp_path, "auto", precision="auto") == "fp16"
    monkeypatch.setattr(models, "choose_providers", lambda prefer: ["CPUExecutionProvider"])
    assert (
        resolve_precision(tmp_path, "auto", precision="auto") == "fp32"
    )  # INT8 không tự bật: đánh đổi độ chính xác phải chọn rõ


def test_missing_variant_falls_back_to_fp32(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        models, "choose_providers", lambda prefer: ["CUDAExecutionProvider", "CPUExecutionProvider"]
    )
    assert resolve_precision(tmp_path, "auto", precision="auto") == "fp32"
    assert resolve_precision(tmp_path, "auto", precision="int8") == "fp32"
    _variant(tmp_path, "int8")
    assert resolve_precision(tmp_path, "auto", precision="int8") == "int8"
    with pytest.raises(ValueError):
        resolve_precision(tmp_path, "auto", precision="fp8")
