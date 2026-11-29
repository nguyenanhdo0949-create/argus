# Quyết định kiến trúc (ADR)

Mỗi ADR ghi một quyết định đã chốt: bối cảnh, phương án đã cân nhắc, hệ quả và nơi kiểm chứng trong mã. ADR không
sửa nội dung khi đã chấp nhận; quyết định mới thay thế quyết định cũ bằng một ADR mới ghi rõ "thay". Kiến trúc tổng
thể: [Kiến trúc C4](../architecture/index.md).

| ADR | Quyết định | Trạng thái |
|---|---|---|
| [0001](0001-modular-monolith.md) | Core là modular monolith | Đã chấp nhận (P0) |
| [0002](0002-edge-agent.md) | Tách Edge Agent chạy cạnh camera | Đã chấp nhận (P0) |
| [0003](0003-fastapi.md) | FastAPI thay Flask | Đã chấp nhận (P0) |
| [0004](0004-postgresql.md) | PostgreSQL 16 với Row-Level Security | Đã chấp nhận (P0) |
| [0005](0005-inference-runtime.md) | ONNX Runtime là runtime suy luận duy nhất | Đã chấp nhận (P2); TensorRT/Jetson hoãn |
| [0006](0006-webrtc-mediamtx.md) | Xem trực tiếp bằng WebRTC qua MediaMTX, khung phủ vẽ ở trình duyệt | Đã chấp nhận (P3) |
| [0007](0007-event-bus.md) | NATS JetStream trong Core; Edge ↔ Core qua HTTPS + mTLS | Đã chấp nhận (P1–P6) — sửa đổi kế hoạch ban đầu |
| [0008](0008-object-storage.md) | Kho bằng chứng chuẩn S3 (SeaweedFS) truy cập bằng URL ký | Đã chấp nhận (P1) |
| [0009](0009-web-stack.md) | Console bằng Next.js + TypeScript + Tailwind + shadcn/ui | Đã chấp nhận (P3) |
| [0010](0010-cp-sat.md) | OR-Tools CP-SAT cho xếp chỗ, mã đề và phân công giám thị | Đã chấp nhận (P1) |
| [0011](0011-valkey.md) | Valkey cho giới hạn tần suất | Đã chấp nhận (P1) |
| [0012](0012-model-licensing.md) | Chiến lược giấy phép mô hình; mã nguồn AGPL-3.0 | Đã chấp nhận (P2, P7) |
| [0013](0013-tamper-evident-audit.md) | Nhật ký kiểm toán chuỗi băm + gốc Merkle ký Ed25519 mỗi ngày | Đã chấp nhận (P1) |
| [0014](0014-edge-mtls-ca.md) | CA nội bộ tích hợp trong Core cho mTLS Edge ↔ Core | Đã chấp nhận (P6) — thay step-ca trong kế hoạch |
| [0015](0015-pdf-reportlab.md) | Biên bản PDF bằng reportlab với phông nhúng | Đã chấp nhận (P3) — thay HTML → PDF trong kế hoạch |
| [0016](0016-motion-css.md) | Chuyển động giao diện bằng CSS, không dùng GSAP | Đã chấp nhận (P3) |
| [0017](0017-proctor-assignment-hybrid.md) | Phân công giám thị lai: tham lam + cận dưới + CP-SAT | Đã chấp nhận (sau P7) |
| [0018](0018-exam-client-browser.md) | Thi trên máy (CBT) bằng trang thi trình duyệt + tác tử Python | Đã chấp nhận (P5) — Tauri hoãn |
| [0019](0019-envelope-encryption.md) | Mã hóa phong bì cho dữ liệu cá nhân, blind index, crypto-shredding | Đã chấp nhận (P1) |
| [0020](0020-human-in-the-loop-fusion.md) | Hợp nhất bằng chứng log-odds; con người quyết định | Đã chấp nhận (P2) |
| [0021](0021-no-internet-push.md) | PWA giám thị: không dùng Web Push qua dịch vụ Internet; ngoại tuyến + giữ màn hình sáng | Đã chấp nhận (sau P7) |
| [0022](0022-in-process-frame-bus.md) | Frame bus trong tiến trình thay bộ nhớ dùng chung; WebRTC qua MediaMTX; giám sát lệch giờ NTP | Đã chấp nhận (sau P7) |
| [0023](0023-in-app-component-catalog.md) | Thư viện giao diện ngay trong Console thay cho Storybook | Đã chấp nhận (sau P7) |
| [0024](0024-i18n-candidate-surfaces.md) | Đa ngôn ngữ: tiếng Anh cho màn hình thí sinh, Console cán bộ giữ tiếng Việt | Đã chấp nhận (sau P7) |

## Viết ADR mới

Sao chép một ADR gần nhất, đánh số tiếp theo, giữ đủ năm mục. Mở pull request kèm thay đổi mã liên quan.
