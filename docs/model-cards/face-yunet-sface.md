# Model card — Xác thực khuôn mặt 1:1 (YuNet + SFace)

| Mục | Nội dung |
|---|---|
| Tệp | `face_detection_yunet_2023mar.onnx` (MIT), `face_recognition_sface_2021dec.onnx` (Apache-2.0) — OpenCV Zoo, SHA-256 ghim trong `scripts/models.lock.json` |
| Nhiệm vụ | So **1:1** ảnh tại chỗ với mẫu đã đăng ký của đúng thí sinh (không tìm kiếm 1:N, không nhận diện người lạ) |
| Đầu ra | Embedding 128 chiều chuẩn hóa L2; điểm cosine; ngưỡng vận hành 0,363 (cấu hình trong hồ sơ chính sách) |

## Nơi dùng
1. **Kiosk điểm danh**: 3 ảnh (thẳng/trái/phải) — khớp khuôn mặt + liveness chủ động (hướng mặt phải đổi đúng chiều).
2. **Edge tại chỗ ngồi**: thăm dò định kỳ và sau khi thí sinh ra ngoài có phép; V01 chỉ phát sau **≥ 2 lần
   không khớp liên tiếp** với biên an toàn 0,05, chất lượng ảnh ≥ ngưỡng, mặt gốc ≥ 48 px.

## Bảo vệ quyền riêng tư (thiết kế)
- Chỉ xử lý khi có **đồng ý sinh trắc riêng**; rút đồng ý ⇒ xóa mẫu ngay.
- Mẫu mã hóa phong bì AES-256-GCM tại Core, **không bao giờ xuống Edge** (Edge gửi embedding thăm dò để Core so).
- Thời hạn lưu mẫu theo chính sách (mặc định 365 ngày), xóa bằng hủy khóa (crypto-shredding).

## Chất lượng đã đo
LFW 10-fold (6000 cặp), đúng cặp YuNet + SFace của hệ thống: xem `docs/evaluation/report.md` mục 2 (ROC AUC,
EER, TAR@FAR 1e-2/1e-3, FAR/FRR tại ngưỡng 0,363). Ảnh LFW là ảnh báo chí độ phân giải tốt.

## Hạn chế và rủi ro
- Ảnh camera phòng thi nhỏ, nghiêng, nén ⇒ chất lượng thấp hơn LFW; hệ thống bỏ qua lần so khi chất lượng
  thấp thay vì kết luận. Phải đo lại trên ảnh kiosk/camera thật (giao thức Q6).
- Liveness chủ động chống ảnh in/màn hình tĩnh; **chưa** đánh giá với tấn công video phát lại hay mặt nạ
  (APCER/BPCER cần bộ dữ liệu tấn công trình diễn — chưa có).
- Nguy cơ chênh lệch theo nhóm người (tông da, tuổi, giới) là đã biết với nhận dạng khuôn mặt nói chung —
  bắt buộc báo cáo theo lát cắt trước khi dùng thật; luôn có đường xác thực thủ công (CCCD + giám thị).
