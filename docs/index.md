# ARGUS — Nền tảng liêm chính thi cử

ARGUS giám sát phòng thi bằng thị giác máy tính chạy **tại chỗ** (edge-AI), gom bằng chứng có thể kiểm chứng độc lập
và đưa cảnh báo có giải thích tới giám thị — còn **quyết định luôn thuộc về con người**. Hệ thống được thiết kế cho
trường học và hội đồng thi tại Việt Nam: chạy trong mạng nội bộ, không gửi video ra ngoài, tuân thủ Luật Bảo vệ dữ liệu
cá nhân 2025.

<div class="grid cards" markdown>

- **Cài đặt** — máy chủ on-prem bằng một trình cài đặt hỏi–đáp (đo: dưới 6 phút máy), Edge trên Windows/Linux.
  [Bắt đầu →](install/onprem.md)
- **Hướng dẫn sử dụng** — cho [quản trị, điều phối, hội đồng](guides/admin.md) và [giám thị](guides/proctor.md).
- **Bảo mật & tuân thủ** — [mô hình mối đe dọa](security/threat-model.md), [ASVS L2](security/asvs-l2.md),
  [kiểm thử xâm nhập](security/pentest-report.md), [DPIA](compliance/dpia.md).
- **Đánh giá khoa học** — [báo cáo đánh giá](evaluation/report.md), [hiệu năng](evaluation/performance.md),
  [bộ tối ưu CP-SAT](evaluation/optimizer.md), [thẻ mô hình](model-cards/argus-behavior-pipeline.md).

</div>

## Kiến trúc

```mermaid
flowchart LR
  subgraph site["Điểm thi"]
    CAM[Camera RTSP] --> EDGE
    MIC[Mảng micro · cảm biến RF] -.tùy chọn.-> EDGE
    EDGE["Edge Agent<br/>YOLO11 pose/detect · ROI · FaceMesh<br/>máy trạng thái hành vi · hợp nhất log-odds<br/>ghi clip + SHA-256 · hàng đợi SQLite"]
    KIOSK[Kiosk điểm danh<br/>khuôn mặt + liveness]
    PHONE[Điện thoại giám thị]
  end
  subgraph core["Core on-prem"]
    API["API FastAPI<br/>RBAC + ABAC · RLS · mã hóa trường"]
    WEB[Console Next.js]
    BUS[(NATS)]
    DB[(PostgreSQL)]
    S3[(Kho bằng chứng)]
    AUD[Nhật ký chuỗi băm<br/>+ gốc Merkle ký Ed25519]
  end
  EDGE -- "sự kiện, clip (mTLS)" --> API
  KIOSK & PHONE & WEB --> API
  API --- DB & S3 & BUS & AUD
```

- **Edge** xử lý video tại phòng thi, chỉ gửi *sự kiện* (vài trăm byte) và *clip bằng chứng đã băm* về Core; mất mạng
  vẫn chạy và gửi bù.
- **Core** quản lý kỳ thi, vụ việc, quyền truy cập, chuỗi lưu giữ bằng chứng; mọi thao tác nhạy cảm ghi nhật ký kiểm
  toán không sửa được.
- **Con người trong vòng lặp**: giám thị xác nhận/bỏ qua, vụ nghiêm trọng cần hai người ký, hội đồng quyết định, thí
  sinh khiếu nại được.

## Phát hiện gì

18 hành vi theo quy chế (V01–V18): thi hộ/sai danh tính, vắng mặt, người lạ, điện thoại, thiết bị đeo, tai nghe, tài
liệu, nhìn bài, trao đổi, chuyền vật, ám hiệu, chụp đề, gian lận trên máy thi, người khác gõ phím, giọng nói thứ hai,
phá hoại camera, thông đồng (hậu kiểm bài làm), phát sóng vô tuyến bất thường. Hành vi tín hiệu yếu chỉ mở vụ việc
khi xác suất hợp nhất từ nhiều nguồn đủ cao; mỗi cảnh báo kèm giải thích đóng góp của từng tín hiệu.

!!! warning "Phạm vi đánh giá hiện tại"
    Độ chính xác của các hành vi tinh (điện thoại, tài liệu, nhìn bài, trao đổi) **chưa được đo trên video phòng thi
    thật có nhãn** — cần thí điểm có sự cho phép theo [giao thức dữ liệu](data/protocol.md) và
    [kế hoạch thí điểm](pilot/plan.md). Các số đã đo và giới hạn của chúng nằm ở [báo cáo đánh giá](evaluation/report.md).
