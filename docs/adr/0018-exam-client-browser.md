# ADR-0018 — Thi trên máy (CBT) bằng trang thi trình duyệt + tác tử Python

**Trạng thái:** Đã chấp nhận (P5) — Tauri hoãn

## Bối cảnh

Kế hoạch có Exam Client Tauri (khóa máy). Máy phát triển không có toolchain Rust; các trường thường đã có phần mềm khóa máy riêng.

## Quyết định

Chế độ nhẹ trên trình duyệt (`/exam`: phiếu trả lời tự lưu, nộp bài có kiểm toán, telemetry, nhịp gõ chỉ thống kê thời gian) cộng tác tử Python `apps/exam-agent` phát hiện tiến trình cấm, máy ảo, RDP, đa màn hình, clipboard. Telemetry mở vụ việc mà không cần Edge.

## Phương án đã cân nhắc

- Tauri ngay ở bản 2.0: thêm một toolchain và quy trình ký ứng dụng.

## Hệ quả

- (+) Không cần cài ứng dụng mới cho thí sinh; tác tử chạy được trên máy phòng thi sẵn có.
- (−) Chưa khóa được máy ở mức hệ điều hành như ứng dụng kiosk gốc.

## Kiểm chứng trong mã

- `apps/exam-agent/`
- `apps/api/src/argus_api/modules/exam_client.py`
- `apps/api/src/argus_api/modules/telemetry.py`
