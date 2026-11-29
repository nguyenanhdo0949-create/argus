# Nhật ký thay đổi

Định dạng theo [Keep a Changelog](https://keepachangelog.com/vi/1.1.0/); phiên bản theo [SemVer](https://semver.org/lang/vi/).

## 2.0.0 — 2026-11-30

Viết lại toàn bộ thành nền tảng **ARGUS**: Edge-AI tại phòng thi + Core on-prem, con người quyết định, bằng chứng
kiểm chứng độc lập được. Không tương thích ngược với v1 (dữ liệu v1 không được chuyển đổi).

### Hoàn thiện trước phát hành (sau P7)

- **Ghi liên tục tại Edge** (P2.7): ffmpeg sao chép nguyên luồng H.264 thành đoạn ~2 s (không giải mã, không nén
  lại), vòng lưu theo tuổi + hạn mức đĩa; clip bằng chứng ghép từ đoạn gốc — đúng chất lượng camera. Mặc định tắt.
- **Phát lại đồng bộ nhiều góc quay** (P3.4): Edge cắt clip cùng khoảnh khắc từ mọi camera của phòng (một giao dịch);
  Console phát chung một đồng hồ theo giờ thực, chờ góc đang tải, tua chính xác khung, 0,5×/1×/2×.
- **Kéo-thả sơ đồ ghế** (P3.5): chuột/cảm ứng/phím mũi tên; Core chặn ghế < 0,5 m, ra ngoài phòng, khóa khi đã xếp chỗ.
- **Liveness chủ động khi đăng ký khuôn mặt** qua webcam (3 khung theo hiệu lệnh, dùng chung bộ kiểm với kiosk).
- **Kiosk điểm danh bằng mã QR trên CCCD gắn chip** (P3.10): chỉ giữ số CCCD, tra bằng blind index, không giải mã.
- **PWA giám thị chịu mất mạng** (P3.9): thao tác xếp hàng khi mất mạng và tự gửi theo thứ tự, trang ngoại tuyến,
  giữ màn hình sáng; không dùng Web Push qua Internet (ADR-0021).
- **Phát camera từ trình duyệt qua WHIP** (P2.10) — điện thoại/laptop làm camera tạm; **làn tín hiệu theo phút** của
  thí sinh trong vụ việc (P3.3).
- **Tiếng Anh cho màn hình thí sinh** (P3.2): kiosk và trang thi song ngữ, từ điển có kiểu; Console giữ tiếng Việt
  (ADR-0024).
- **Thư viện giao diện `/design`** thay Storybook (P3.1, ADR-0023): mọi thành phần ở mọi biến thể, ảnh chuẩn tối/sáng.
- **Giám sát lệch giờ Edge–Core** (NTP): Core tính từ nhịp tim, Console cảnh báo > ±2 s, `argus-edge doctor` kiểm qua
  tiêu đề Date; ADR-0022 chốt frame bus trong tiến trình và nguồn WebRTC qua MediaMTX (P2.1).
- **Core không treo khi NATS chưa chạy** (CI lần đầu phát hiện): chỉ chờ NATS tối đa 5 s rồi nối nền, realtime trong
  tiến trình vẫn hoạt động; thêm 23 test trước đây nằm ngoài danh sách chạy (tác tử máy thi, watermark, SUS).
- **Bộ tối ưu**: phân công giám thị 3.000 thí sinh tối ưu trong 0,3 s (trước: không ra lời giải sau 145 s) — tham
  lam + tìm kiếm cục bộ + cận dưới số học + gợi ý đầy đủ cho CP-SAT, giải thích vô nghiệm bằng assumptions.
- **Kiểm thử hợp đồng Schemathesis** trên mọi thao tác OpenAPI (tìm và sửa 6 nhóm lỗi: ép kiểu bool↔số, ký tự NUL,
  NaN/vô cực, lỗi CSDL thành 500…); lỗi theo RFC 9457 được mô tả trong OpenAPI.
- **Playwright e2e + axe WCAG 2.1 AA + hồi quy hình ảnh** cho Console, kiosk, PWA, trang thi (tìm và sửa 6 nhóm lỗi
  trợ năng); video demo dựng tự động từ Console thật với dữ liệu tổng hợp.
- **Kỹ thuật**: CI GitHub Actions (action ghim SHA, image ghim digest; gitleaks toàn lịch sử, actionlint, pip-audit,
  pnpm audit, bandit, Trivy), pre-commit, justfile, EditorConfig; mypy strict sạch Core + Edge; tài liệu kiến trúc
  C4 và 24 ADR.
- Hạng mục còn mở và điều kiện để làm (dữ liệu có người tham gia, thiết bị, giấy phép):
  `docs/KE_HOACH_NANG_CAP.md` mục XII.2c.

### Cài đặt và phát hành (P7)

- Bản cài on-prem `deploy/onprem/`: Docker Compose production (Caddy TLS + cổng mTLS cho Edge + cổng URL ký cho kho
  bằng chứng, mạng nội bộ không ra Internet, container chỉ đọc/không đặc quyền, image ghim digest) và trình cài đặt
  hỏi–đáp `install.sh` / `install.ps1`.
- Trình thiết lập `argus setup env|models|init|admin|check`: sinh mọi bí mật bằng CSPRNG, không ghi đè `.env`, tải mô
  hình có kiểm SHA-256, migration + CA Edge + bucket idempotent, quản trị viên đầu tiên với mật khẩu tạm một lần (không
  có tài khoản mặc định), 15 mục kiểm tra sau cài; khôi phục mật khẩu/MFA của quản trị viên có kiểm toán.
- Image Edge Linux (`apps/edge-agent/Dockerfile`): bản CPU và bản CUDA 13/cuDNN 9 (wheel NVIDIA ghim băm); bộ cài Edge
  Windows (`deploy/edge/install-edge.ps1`): Python riêng, kiểm SHA-256 mô hình, khóa quyền thư mục dữ liệu, kích hoạt
  mTLS, tác vụ chạy nền tự khởi động lại, nhật ký xoay vòng (`argus-edge run --log-file`).
- Nghiệm thu tự động sau cài (`tests/e2e/onprem_acceptance.py`, 30 bước). Đo: build không cache 142 s + cài 34 s +
  nghiệm thu 30/30 trong 34 s; cài Edge Windows 26 s (`docs/install/onprem.md`).
- Trang tài liệu MkDocs Material (cài đặt, quản trị, giám thị, vận hành, bảo mật, tuân thủ, đánh giá); bộ thí điểm/UAT
  (kế hoạch chế độ bóng, đơn xin phép, phiếu đồng ý, 36 kịch bản nghiệm thu, SUS + `scripts/sus_score.py`).
- Đo bộ tối ưu CP-SAT trên kỳ thi 1.000/3.000 thí sinh (`scripts/bench_optimizer.py`,
  `docs/evaluation/optimizer.md`).
- Phiên bản mọi gói → 2.0.0; giấy phép AGPL-3.0.

### Gia cố (P6)

- Bảo mật: STRIDE, OWASP ASVS L2, kiểm thử xâm nhập (25 phát hiện, 0 Critical/High còn mở); phiên hạn chế khi mật khẩu
  tạm/chưa bật MFA; CSP có nonce; bí mật hook MediaMTX; Core từ chối chạy production với cấu hình yếu.
- mTLS Edge ↔ Core bằng CA tích hợp (CSR, ghim dấu vân tay, gia hạn, thu hồi); TrustedProxyMiddleware.
- Chuỗi cung ứng: Dockerfile gia cố, SBOM CycloneDX/SPDX, Trivy, ký cosign, workflow phát hành keyless.
- Hiệu năng: mô hình FP16/INT8 có kiểm định, bộ lập lịch khung "đổ nước" + AIMD, Core 480 người dùng 0 lỗi; sửa
  deadlock ingest, ngân sách pool CSDL, khóa chung DirectML.
- Độ tin cậy: chaos test mất mạng/Core ngừng (0 mất, 0 trùng), gửi bù ngay khi có kết nối, tự chuyển CPU khi mất GPU,
  ngưỡng đĩa, diễn tập sao lưu/khôi phục có kiểm chứng.
- Tuân thủ Luật BVDLCN 2025: DPIA, thông báo, mẫu đồng ý, quy trình DSR, ứng phó sự cố; xuất/xóa dữ liệu thí sinh;
  gói bằng chứng làm mờ người không liên quan.

### Chống gian lận tinh vi (P5)

- Âm thanh (Silero VAD, giọng thứ hai, đồng bộ môi, định hướng SRP-PHAT, thì thầm) — mặc định tắt, không lưu âm thô.
- Vô tuyến: firmware cảm biến ESP32, định vị RSSI + Kalman, gateway Edge.
- Ứng dụng thi trên trình duyệt + tác tử máy thi; telemetry mở vụ việc không cần Edge.
- Watermark đề thi (DCT trải phổ, CRC-32, truy vết bản in); hậu kiểm thông đồng ω-index + Benjamini–Hochberg.

### Dữ liệu và đánh giá khoa học (P4)

- Giao thức thu thập ARGUS-EXAM v1, hướng dẫn gán nhãn, datasheet, model/system card.
- Bộ đánh giá mức sự kiện (ghép Hungary, Wilson, bootstrap theo cụm, FAPH, độ trễ, lát cắt công bằng), hiệu chỉnh
  Platt/isotonic + ECE, LLR bằng hồi quy logistic; bộ kiểm chứng tổng hợp ARGUS-SYNTH; LFW, coco128.

### Console web (P3)

- Next.js 16 + Tailwind v4 + shadcn: Trung tâm chỉ huy thời gian thực, hàng đợi xử lý, vụ việc có giải thích và
  bằng chứng huy hiệu SHA-256, bốn mắt, quyết định/khiếu nại, biên bản PDF; kỳ thi, xếp chỗ CP-SAT, phân công giám
  thị; phòng + thiết kế camera DORI + hiệu chuẩn; báo cáo; quản trị; PWA giám thị; kiosk điểm danh liveness.

### Edge Agent (P2)

- YOLO11 pose/detect + ROI, ByteTrack, gán ghế, hướng đầu + FaceLandmarker, tín hiệu giải thích được, máy trạng thái
  hysteresis theo giây, hợp nhất log-odds có bán rã, sức khỏe camera; hàng đợi SQLite lưu-chuyển tiếp; clip bằng chứng
  pre/post-roll có băm.

### Core API (P0–P1)

- Monorepo uv; FastAPI 91 endpoint; PostgreSQL RLS 44 bảng; mã hóa phong bì AES-256-GCM + blind index; Argon2id,
  JWT + refresh xoay vòng, TOTP; RBAC + ABAC theo khung giờ; nhật ký chuỗi băm + Merkle + Ed25519; niêm phong và gói
  bằng chứng; ingest idempotent; realtime WebSocket; worker (outbox, SLA, lưu giữ).

## 1.0-legacy — 2026-11-22

Mã nguồn v1 (đồ án ban đầu: phát hiện gian lận bằng camera) giữ nguyên trạng ở `legacy/v1`, thẻ `v1.0-legacy`.
