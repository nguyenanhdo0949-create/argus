# Thành phần bên thứ ba

ARGUS phát hành theo **GNU AGPL-3.0** (`LICENSE`). Bảng dưới liệt kê các thành phần mà người triển khai cần biết
giấy phép; danh sách đầy đủ từng gói (Python, npm, hệ điều hành trong image) nằm trong SBOM CycloneDX/SPDX sinh bởi
`scripts/supply-chain.sh` ([Chuỗi cung ứng](docs/security/supply-chain.md)). Đây là thông tin tham khảo, không phải
tư vấn pháp lý — cần pháp chế rà soát trước khi phân phối thương mại.

## Mô hình (không commit vào repo — tải/xuất bằng `scripts/fetch_models.py`, `scripts/export_yolo.py`)

| Thành phần | Dùng cho | Giấy phép | Lưu ý |
|---|---|---|---|
| Ultralytics YOLO11 (n, n-pose, s) — trọng số và bản xuất ONNX | phát hiện người, tư thế, vật thể | AGPL-3.0 | Phân phối kèm ARGUS (AGPL) hợp lệ. Bản thương mại đóng mã: mua Ultralytics Enterprise License hoặc thay detector Apache-2.0 cùng định dạng đầu ra |
| OpenCV Zoo — YuNet (`face_detection_yunet_2023mar`) | phát hiện khuôn mặt | MIT | |
| OpenCV Zoo — SFace (`face_recognition_sface_2021dec`) | so khớp khuôn mặt 1:1 | Apache-2.0 | |
| MediaPipe Face Landmarker | điểm mốc khuôn mặt, hướng nhìn | Apache-2.0 | |
| Silero VAD | phát hiện tiếng nói (âm thanh, mặc định tắt) | MIT | |

## Phông chữ

| Thành phần | Giấy phép |
|---|---|
| Be Vietnam Pro (Console, báo cáo PDF, trang giới thiệu) | SIL Open Font License 1.1 (`apps/landing/fonts/OFL.txt`) |

## Dịch vụ trong bản cài on-prem (image Docker, ghim digest)

| Thành phần | Giấy phép |
|---|---|
| PostgreSQL 16 | PostgreSQL License |
| Valkey 8 | BSD-3-Clause |
| NATS Server 2 | Apache-2.0 |
| SeaweedFS | Apache-2.0 |
| MediaMTX | MIT |
| Caddy 2 | Apache-2.0 |

## Thư viện chính

| Thành phần | Giấy phép |
|---|---|
| FastAPI, Pydantic, SQLAlchemy, Alembic, Uvicorn, httpx | MIT |
| OR-Tools (CP-SAT) | Apache-2.0 |
| ONNX Runtime (CPU, DirectML, GPU) | MIT |
| OpenCV (opencv-contrib-python) | Apache-2.0 |
| NumPy, SciPy | BSD-3-Clause |
| cryptography | Apache-2.0 / BSD-3-Clause |
| Next.js, React | MIT |
| Base UI, shadcn/ui, Phosphor Icons, Recharts, TanStack Query | MIT |
| Thư viện CUDA/cuDNN (wheel NVIDIA, chỉ trong image Edge bản CUDA) | NVIDIA Software License — được phân phối lại theo điều khoản của NVIDIA |
