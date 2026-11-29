"""ARGUS vision-core — các khối nhận thức của Edge Agent (Phần V.2 của kế hoạch).

Thiết kế độc lập mô hình (ADR-005/012): mọi mô hình chạy qua ONNX Runtime; đổi mô hình bằng cấu
hình, không đổi code. Mọi ngưỡng thời gian tính bằng GIÂY (không phụ thuộc FPS).
"""

from argus_vision.types import Box, Detection, Person

__all__ = ["Box", "Detection", "Person"]
