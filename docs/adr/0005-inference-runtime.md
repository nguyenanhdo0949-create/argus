# ADR-0005 — ONNX Runtime là runtime suy luận duy nhất

**Trạng thái:** Đã chấp nhận (P2); TensorRT/Jetson hoãn

## Bối cảnh

v1 chạy song song TensorFlow, PyTorch và DeepFace — tốn RAM, khó đóng gói. Edge cần chạy trên CPU, GPU NVIDIA và GPU tích hợp Windows.

## Quyết định

Mọi mô hình xuất ONNX và chạy bằng ONNX Runtime với provider CUDA, DirectML (Windows) hoặc CPU; độ chính xác FP32/FP16/INT8 chọn theo phần cứng, có kiểm định sai lệch khi xuất.

## Phương án đã cân nhắc

- Giữ TF + PyTorch + DeepFace: nhiều runtime chồng chéo.
- TensorRT trên Jetson: chưa có thiết bị để kiểm định — để ngỏ, không chặn bản 2.0.

## Hệ quả

- (+) Một mã suy luận cho mọi phần cứng; đổi mô hình không đổi mã (pose CUDA FP16 6,9 ms/khung, DirectML 12,4 ms).
- (−) Một số tối ưu riêng của TensorRT chưa khai thác.

## Kiểm chứng trong mã

- `packages/vision-core/src/argus_vision/runtime.py`
- `scripts/export_yolo.py`
- `docs/evaluation/performance.md`
