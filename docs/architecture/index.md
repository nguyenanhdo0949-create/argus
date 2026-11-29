# Kiến trúc ARGUS (C4)

Tài liệu mô tả kiến trúc **đã xây** của ARGUS 2.0 theo mô hình C4 (ngữ cảnh → container → thành phần), kèm luồng
chạy chính và mô hình triển khai. Lý do của từng lựa chọn nằm trong [các ADR](../adr/README.md). Chỗ nào khác kế hoạch
ban đầu (`KE_HOACH_NANG_CAP.md` Phần III) được ghi ở mục 6.

## 1. Mức 1 — Ngữ cảnh hệ thống

```mermaid
flowchart TB
  coord["Hội đồng thi / Phòng khảo thí<br/>lập kế hoạch, quyết định vụ việc"]
  proctor["Giám thị<br/>xác nhận cảnh báo tại phòng"]
  cand["Thí sinh<br/>điểm danh, làm bài, khiếu nại"]
  admin["Quản trị CNTT<br/>cài đặt, thiết bị, sao lưu"]

  argus["ARGUS<br/>giám sát thi có kiểm chứng"]

  cam["Camera IP / webcam<br/>RTSP, USB"]
  rf["Cảm biến vô tuyến ESP32<br/>BLE, Wi-Fi"]
  pc["Máy thi CBT<br/>tác tử máy thi + trình duyệt"]
  mail["Máy chủ thư SMTP của trường"]

  coord --> argus
  proctor --> argus
  cand --> argus
  admin --> argus
  cam -->|"luồng video trong LAN"| argus
  rf -->|"bản tin RSSI qua USB/serial"| argus
  pc -->|"telemetry máy thi"| argus
  argus -->|"thông báo"| mail
```

Ranh giới quan trọng nhất: **video và âm thanh thô không rời phòng thi**. Chỉ sự kiện, tín hiệu đã tổng hợp và clip
bằng chứng ngắn (đã băm SHA-256) đi lên máy chủ; con người quyết định mọi vụ việc.

## 2. Mức 2 — Container

```mermaid
flowchart LR
  subgraph ROOM["Phòng thi (mỗi phòng hoặc cụm phòng)"]
    cam["Camera"]
    edge["Edge Agent (Python)<br/>suy luận ONNX Runtime, tracking,<br/>tín hiệu, hợp nhất bằng chứng, ghi clip"]
    edb[("SQLite cục bộ<br/>hàng đợi gửi bù")]
    cam --> edge
    edge --- edb
  end

  subgraph CORE["Máy chủ Core on-prem (Docker Compose)"]
    caddy["Caddy<br/>TLS 443 · mTLS Edge 8443 · URL ký 9443"]
    api["Core API (FastAPI)<br/>REST + WebSocket realtime"]
    worker["Worker<br/>outbox → NATS, chuyển cấp quá hạn,<br/>phân vùng, ký nhật ký, lưu giữ"]
    web["Console (Next.js)<br/>Console, PWA giám thị, kiosk, trang thi"]
    pg[("PostgreSQL 16<br/>RLS 44 bảng, mã hóa trường")]
    kv[("Valkey<br/>giới hạn tần suất")]
    nats[("NATS JetStream<br/>realtime + sự kiện miền")]
    s3[("SeaweedFS (S3)<br/>bằng chứng mã hóa")]
    mtx["MediaMTX<br/>WebRTC/WHEP xem trực tiếp"]
  end

  browser["Trình duyệt<br/>hội đồng, giám thị, thí sinh"]

  edge -->|"HTTPS + chứng chỉ client (mTLS)"| caddy
  edge -->|"PUT clip qua URL ký"| caddy
  cam -->|"RTSP"| mtx
  browser -->|"HTTPS"| caddy
  caddy --> api
  caddy --> web
  caddy -->|"chỉ URL ký"| s3
  caddy -->|"/media (WHEP)"| mtx
  api --> pg
  api --> kv
  api --> nats
  api --> s3
  worker --> pg
  worker --> nats
  worker --> s3
```

| Container | Công nghệ | Trách nhiệm | Mã nguồn |
|---|---|---|---|
| Edge Agent | Python 3.12, ONNX Runtime (CUDA/DirectML/CPU), OpenCV, MediaPipe | Nhận khung, suy luận, gán ghế, tín hiệu theo giây, hợp nhất log-odds, ghi clip, gửi bù khi mất mạng | `apps/edge-agent`, `packages/vision-core`, `audio-core`, `rf-core` |
| Core API | FastAPI, SQLAlchemy 2 async, Pydantic v2 | Nghiệp vụ, phân quyền, nhận sự kiện Edge, vụ việc, bằng chứng, báo cáo, WebSocket realtime | `apps/api` |
| Worker | cùng mã Core (`argus worker`) | Relay outbox, chuyển cấp vụ việc quá hạn, tạo phân vùng, ký gốc Merkle hằng ngày, áp chính sách lưu giữ | `apps/api/src/argus_api/worker.py` |
| Console | Next.js 16, React, Tailwind v4, shadcn (Base UI) | Trung tâm chỉ huy, xử lý vụ việc, lập kế hoạch thi, thiết bị, báo cáo, quản trị; PWA giám thị; kiosk; trang thi | `apps/web` |
| PostgreSQL | 16, RLS, `EXCLUDE` | Nguồn sự thật; cô lập tổ chức bằng Row-Level Security; chặn trùng lịch ngay ở CSDL | `apps/api/src/argus_api/migrations` |
| NATS JetStream | 2.x | Bus realtime (không bền) và sự kiện miền (bền, qua outbox) trong Core | `services/bus.py`, `services/outbox.py` |
| SeaweedFS | S3 | Clip/ảnh bằng chứng mã hóa; truy cập chỉ bằng URL ký ngắn hạn | `services/storage.py` |
| MediaMTX | RTSP → WebRTC | Xem trực tiếp cùng nguồn gốc qua `/media`, hook xác thực bằng bí mật | `deploy/onprem/mediamtx.yml` |
| Caddy | 2.x | TLS (nội bộ/ACME/tự mang), cổng mTLS riêng cho Edge, cổng URL ký giữ nguyên Host cho SigV4 | `deploy/onprem/Caddyfile` |

## 3. Mức 3 — Thành phần

### 3.1 Core API

```mermaid
flowchart TB
  subgraph IF["Giao diện (routers)"]
    auth["auth · admin<br/>đăng nhập, MFA, người dùng"]
    org["org · edge<br/>điểm thi, phòng, Edge, kích hoạt"]
    exams["exams · candidates · checkin<br/>kỳ thi, ca thi, xếp chỗ, giám thị, điểm danh"]
    inc["incidents · evidence<br/>vụ việc, bốn mắt, khiếu nại, biên bản"]
    ana["analytics · telemetry · exam_client<br/>thông đồng, máy thi, trang thi"]
    gov["audit_api · privacy · system<br/>kiểm toán, quyền chủ thể, health/metrics"]
    rt["realtime (WebSocket)"]
  end
  subgraph SV["Dịch vụ"]
    ingest["ingest<br/>lô sự kiện Edge, idempotent theo seq"]
    bus["bus + outbox<br/>at-least-once sang NATS"]
    storage["storage<br/>S3, URL ký, băm lại"]
    pdf["pdf<br/>biên bản (reportlab + phông nhúng)"]
    face["face<br/>YuNet + SFace, cổng chất lượng"]
    opt["argus_optimizer<br/>CP-SAT xếp chỗ, phân công"]
  end
  subgraph SEC["Bảo mật"]
    authz["authz<br/>RBAC + ABAC theo khung giờ"]
    crypto["crypto<br/>envelope AES-256-GCM"]
    signing["signing<br/>Ed25519, Merkle RFC 9162"]
    edgeca["edge_ca<br/>CA nội bộ cho mTLS"]
    tokens["tokens · totp · passwords<br/>JWT ngắn hạn, TOTP, Argon2id"]
  end
  IF --> SV
  IF --> SEC
  SV --> SEC
```

Quy tắc: router chỉ gọi dịch vụ và lớp bảo mật; mọi truy vấn chạy trong phiên CSDL gắn `org_id` (RLS áp cho tài khoản
ứng dụng `argus_app`, migration chạy bằng `argus_owner`). Sự kiện miền ghi vào bảng outbox **cùng giao dịch**, worker
đẩy sang NATS; bên nhận idempotent theo `event_id`.

### 3.2 Edge Agent

```mermaid
flowchart LR
  src["Nguồn khung<br/>RTSP · USB · tệp<br/>giữ khung mới nhất"] --> health["Sức khỏe camera<br/>che · tối · mờ · đóng băng · xoay"]
  src --> sched["Lập lịch khung<br/>đổ nước + AIMD"]
  sched --> infer["Suy luận ONNX Runtime<br/>YOLO11 pose/detect, ROI,<br/>FaceLandmarker, YuNet+SFace"]
  infer --> track["Tracking + gán ghế<br/>homography + Hungarian"]
  track --> sig["Tín hiệu theo giây<br/>máy trạng thái, trễ hồi"]
  audio["Âm thanh (tắt mặc định)<br/>VAD, giọng thứ hai, SRP-PHAT"] --> sig
  rf["Vô tuyến<br/>RSSI + Kalman"] --> sig
  sig --> fusion["Hợp nhất log-odds<br/>suy giảm theo nửa đời"]
  fusion --> builder["Tạo sự kiện<br/>gộp, chống bão cảnh báo"]
  src --> rec["Ghi clip<br/>vòng đệm, H.264, SHA-256"]
  builder --> store[("SQLite: hàng đợi<br/>sự kiện + bằng chứng")]
  rec --> store
  store --> up["Uplink mTLS<br/>gửi bù, thử lại lùi dần"]
```

## 4. Luồng chính: từ khung hình đến quyết định

```mermaid
sequenceDiagram
  autonumber
  participant E as Edge Agent
  participant C as Core API
  participant D as PostgreSQL
  participant N as NATS
  participant G as Giám thị (PWA)
  participant H as Hội đồng (Console)
  E->>E: tín hiệu vượt ngưỡng trễ hồi ⇒ sự kiện ACTIVE (seq tăng dần)
  E->>C: POST /api/v1/edge/events (mTLS, lô có seq)
  C->>D: ghi sự kiện + gộp vào vụ việc + outbox (một giao dịch)
  C-->>E: ack theo seq (trùng seq ⇒ bỏ qua, không nhân đôi)
  E->>C: xin URL ký ⇒ PUT clip ⇒ Core tự băm lại, so SHA-256
  C->>N: realtime: vụ việc mới / cập nhật
  N-->>G: thông báo nút lớn, vị trí ghế
  G->>C: xác nhận / bỏ qua kèm ghi chú, ảnh hiện trường
  H->>C: quyết định (bốn mắt nếu nghiêm trọng)
  C->>D: ghi quyết định + bản ghi kiểm toán chuỗi băm
  Note over C,D: Worker ký gốc Merkle hằng ngày (Ed25519) — sửa một bản ghi là vỡ niêm phong
```

## 5. Triển khai

| Môi trường | Thành phần | Tài liệu |
|---|---|---|
| Dev | `infra/compose/dev.yml` (PostgreSQL, Valkey, NATS, SeaweedFS, MediaMTX, Mailpit) + `argus serve` + `pnpm dev` | `README.md`, `justfile` |
| On-prem | `deploy/onprem/compose.yml`: mạng `frontend` (Caddy IP tĩnh), `backend` và `storage` nội bộ không ra Internet; container chỉ đọc, bỏ mọi capability, image ghim digest | [Máy chủ on-prem](../install/onprem.md) |
| Edge | Image Linux CPU/CUDA hoặc bộ cài Windows (Task Scheduler, ACL theo SID) | [Edge Agent](../install/edge.md) |

Cổng: 443 (Console + API cho người dùng), 8443 (chỉ Edge, bắt buộc chứng chỉ client cho API Edge), 9443 (chỉ URL ký
tới kho bằng chứng). API Edge bị chặn trên 443.

## 6. Khác với kế hoạch ban đầu

| Kế hoạch (Phần III) | Đã xây | Lý do / ADR |
|---|---|---|
| Edge ↔ Core qua NATS leaf node | HTTPS + mTLS, hàng đợi SQLite tại Edge, idempotent theo `seq` | Ít thành phần mở cổng ra ngoài, dễ qua proxy trường, kiểm chứng 0 mất 0 trùng bằng chaos test — [ADR-0007](../adr/0007-event-bus.md) |
| step-ca cho mTLS | CA nội bộ tích hợp trong Core (CSR, ghim dấu vân tay, gia hạn, thu hồi) | Bớt một dịch vụ phải vận hành — [ADR-0014](../adr/0014-edge-mtls-ca.md) |
| TensorRT trên Jetson | ONNX Runtime CUDA/DirectML/CPU | Chưa có Jetson để kiểm định; CUDA FP16 đã đạt 6,9 ms/khung — [ADR-0005](../adr/0005-inference-runtime.md) |
| HTML → PDF (Playwright/WeasyPrint) | reportlab + phông Be Vietnam Pro nhúng | Chạy mọi hệ điều hành, không kéo Chromium/GTK vào image — [ADR-0015](../adr/0015-pdf-reportlab.md) |
| GSAP cho chuyển động | CSS thuần, tôn trọng `prefers-reduced-motion` | Ngân sách hiệu năng của màn hình giám sát — [ADR-0016](../adr/0016-motion-css.md) |
| Exam Client Tauri | Trang thi trên trình duyệt + tác tử Python | Không cần toolchain Rust; đủ các tín hiệu máy thi cho bản 2.0 — [ADR-0018](../adr/0018-exam-client-browser.md) |
| Prometheus + Grafana + Loki đóng gói sẵn | Endpoint `/metrics` Prometheus + log JSON có cấu trúc | Trường tự gắn vào hệ giám sát sẵn có; chưa đóng gói Grafana |
