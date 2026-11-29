# Mô hình mối đe dọa ARGUS (STRIDE) — rà soát P6.1

Phiên bản: 23/11/2026 · Phạm vi: Core API, Worker, Web Console, Kiosk, PWA giám thị, ứng dụng thi trên
trình duyệt, tác tử máy thi, Edge Agent, cảm biến RF/âm thanh, hạ tầng (PostgreSQL, Valkey, NATS, S3,
MediaMTX). Mỗi biện pháp dẫn tới mã nguồn hoặc kiểm thử chứng minh; mục "còn lại" là rủi ro chấp nhận
hoặc việc của giai đoạn sau.

## 1. Tài sản cần bảo vệ

| Tài sản | Phân loại | Vì sao quan trọng |
|---|---|---|
| Mẫu sinh trắc khuôn mặt, hồ sơ giọng | C4 — tối mật | Không thể "đổi" như mật khẩu khi lộ |
| Họ tên, CCCD, ngày sinh thí sinh | C3 | Dữ liệu cá nhân theo pháp luật Việt Nam |
| Clip/ảnh bằng chứng, âm thanh | C3–C4 | Có hình ảnh người thật; là căn cứ xử lý vi phạm |
| Đề thi trước giờ thi, đáp án | Bí mật nghiệp vụ | Lộ đề phá hỏng cả kỳ thi |
| Quyết định xử lý, biên bản | Toàn vẹn | Hệ quả pháp lý với thí sinh; phải chống sửa đổi |
| Nhật ký kiểm toán, gốc niêm phong | Toàn vẹn | Chứng minh không ai sửa dữ liệu sau ca thi |
| Khóa: KEK, khóa ký Ed25519, bí mật JWT, khóa Edge | Bí mật | Lộ khóa = mất toàn bộ bảo đảm trên |

## 2. Ranh giới tin cậy

```text
 Internet/LAN trường ─┬─ Console (nhân viên) ──HTTPS──┐
                      ├─ Kiosk / PWA giám thị ─HTTPS──┤
                      ├─ Ứng dụng thi + tác tử (thí sinh, KHÔNG tin cậy) ─HTTPS─┤
                      │                                ▼
 Phòng thi (LAN) ── Edge Agent ──mTLS──► Caddy (cổng Edge) ──► Core API ──► PostgreSQL (RLS) · Valkey · NATS · S3
      │  ▲ camera RTSP · mic · cảm biến RF (USB)        ▲  MediaMTX (hook xác thực có bí mật chung)
      └──┴── tín hiệu vật lý: KHÔNG tin cậy tuyệt đối (có thể bị che, giả, gây nhiễu)
```

Nguyên tắc: máy thí sinh, cảm biến và mọi dữ liệu đầu vào từ phòng thi là **không tin cậy**; Edge chỉ được
tin trong phạm vi phòng nó phụ trách; Core tin CSDL nhưng CSDL tự cô lập tổ chức bằng RLS.

## 3. Mối đe dọa theo STRIDE

### 3.1 Core API

| STRIDE | Mối đe dọa | Biện pháp hiện có (bằng chứng) | Còn lại |
|---|---|---|---|
| S | Giả mạo token (alg=none, sai khóa, đổi nội dung, đổi thuật toán) | JWT HS256 cố định thuật toán, kiểm `iss/exp/iat/sub/typ` (`security/tokens.py`); test `test_token_type_confusion_and_forgery` | Bí mật JWT đối xứng — xoay vòng bằng runbook |
| S | Dò mật khẩu | Argon2id, khóa lũy tiến sau 5 lần sai, thông báo lỗi đồng nhất; test `test_bruteforce_locks_account_even_with_right_password` | MFA bắt buộc cho quản trị là cấu hình tổ chức |
| S | Dùng lại refresh token bị đánh cắp | Xoay vòng, phát hiện dùng lại ⇒ thu hồi cả họ (ân hạn 20 s cùng trình duyệt); test trong `test_auth.py` | — |
| T | Sửa vụ việc/quyết định sau khi chốt | Máy trạng thái, bốn mắt cho vụ CRITICAL, chuỗi băm audit + gốc Merkle ký Ed25519 khi niêm phong | Quản trị CSDL có thể sửa trực tiếp ⇒ phát hiện được qua `/audit/verify`, không ngăn được |
| R | Chối bỏ thao tác | Audit mọi thao tác ghi (người, IP, thời điểm, băm); nộp bài của thí sinh cũng ghi audit | — |
| I | Đọc chéo tổ chức (IDOR) | RLS PostgreSQL theo `org_id` + vai trò ứng dụng không phải owner; trả 404 chứ không 403; test `test_cross_tenant_access_is_invisible` | — |
| I | Lộ dữ liệu C3/C4 khi CSDL bị sao chép | Mã hóa phong bì AES-256-GCM theo lớp dữ liệu, AAD gắn bản ghi; xóa = hủy khóa | KEK nằm trong biến môi trường ⇒ khuyến nghị HSM/KMS khi lên quy mô |
| I | Chèn thẻ vào PDF biên bản (liên kết độc, lỗi 500) | **Sửa P6**: thoát ký tự mọi chuỗi động (`services/pdf.py`); test `test_minutes_pdf_escapes_user_markup` | — |
| D | Bão yêu cầu | Giới hạn tần suất theo khóa (Valkey) cho đăng nhập, telemetry, lưu bài; phân trang | Chống DDoS mạng là việc của tường lửa/CDN |
| E | Leo thang quyền | RBAC + ABAC theo phân công phòng/ca/thời gian; test `test_vertical_privilege_escalation_is_denied` | — |

### 3.2 Edge Agent và phòng thi

| STRIDE | Mối đe dọa | Biện pháp | Còn lại |
|---|---|---|---|
| S | Kẻ gian giả làm Edge gửi sự kiện giả để vu cáo thí sinh | Khóa API băm trong CSDL, mã kích hoạt dùng 1 lần, chỉ nhận sự kiện của phòng Edge phụ trách, kiểm khung giờ ca, ca đã niêm phong thì từ chối; **mTLS (P6.2)**: khóa riêng sinh tại Edge, chứng chỉ ghim theo thiết bị, chứng chỉ CA lạ bị cắt ở tầng TLS ([mtls.md](mtls.md)) | Lấy cắp cả ổ đĩa Edge (khóa API + khóa mTLS) ⇒ mã hóa ổ đĩa, thu hồi trên Console |
| S | Giả header dấu vân tay chứng chỉ / `X-Forwarded-For` | Proxy ghi đè header; Core chỉ tin header khi **kết nối trực tiếp** đến từ `ARGUS_TRUSTED_PROXIES` (`security/proxy.py`) | Core phải nằm sau Caddy trong mạng nội bộ (P7.1) |
| T | Sửa clip bằng chứng | SHA-256 tính tại Edge, Core tự băm lại khi tải lên (VERIFIED), niêm phong Merkle | — |
| T | Che/xoay camera | V16 (sức khỏe camera, tương quan pha) | — |
| R | Edge chối đã gửi | seq + event_id idempotent, store-and-forward SQLite | — |
| I | Lộ luồng video | WHEP cần token media ngắn hạn theo đúng path; hook MediaMTX yêu cầu bí mật chung (**sửa P6**) | Luồng RTSP trong LAN nên tách VLAN camera |
| D | Cắt mạng Edge để "tắt" giám sát | Edge vẫn phân tích + ghi cục bộ, gửi bù khi có mạng; Console báo Edge mất kết nối | Kiểm chứng ở chaos test P6.4 |
| E | Chiếm máy Edge | Chạy quyền thường, khóa API lưu quyền 600 | Cứng hóa hệ điều hành Edge (P7) |

### 3.3 Ứng dụng thi, tác tử máy thi (thí sinh không tin cậy)

| STRIDE | Mối đe dọa | Biện pháp | Còn lại |
|---|---|---|---|
| S | Thí sinh dùng token của người khác | Token phiên thi gắn đúng một phân chỗ, chỉ cấp sau check-in, hết hạn theo ca; token trong `#` của URL (không vào log máy chủ) | Chia sẻ đường dẫn cho người khác làm hộ ⇒ phát hiện qua V01/V14 |
| T | Gửi telemetry giả "sạch" / tắt tác tử | Mất heartbeat là tín hiệu; tác tử là prototype | Bản Tauri có tự bảo vệ, chữ ký tệp |
| I | Token phiên thi đọc được dữ liệu nhân viên | Tách loại token (`typ`), trang `/exam` tách khỏi phiên nhân viên | — |
| D | Gửi telemetry ồ ạt để lấp vụ việc | Giới hạn 600 sự kiện/phút/thí sinh, dữ liệu ≤ 24 khóa, ≤ 2 KB | — |
| E | Từ token thí sinh gọi API quản trị | Kiểm `typ` ở mọi phụ thuộc xác thực; test | — |

### 3.4 Web Console, Kiosk, PWA

| STRIDE | Mối đe dọa | Biện pháp | Còn lại |
|---|---|---|---|
| T/E | XSS qua dữ liệu người dùng (tên, ghi chú) | React tự thoát; **CSP nonce + strict-dynamic (P6, `apps/web/proxy.ts`)** chặn script chèn | `style-src 'unsafe-inline'` (rủi ro thấp) |
| I | Token truy cập bị đọc trộm | Access token chỉ trong bộ nhớ; refresh là cookie HttpOnly SameSite=Strict | — |
| T | Clickjacking | `frame-ancestors 'none'`, X-Frame-Options DENY | — |
| I | Lộ phiên nhân viên trên máy thi dùng chung | Trang thi không chạy AuthProvider/Realtime (P5) | — |

### 3.5 Cảm biến RF/âm thanh

| STRIDE | Mối đe dọa | Biện pháp | Còn lại |
|---|---|---|---|
| S | Cảm biến giả gửi báo cáo | Gateway chỉ nhận cảm biến khai báo trong cấu hình, phân tích phòng thủ từng trường | Cảm biến USB không xác thực mật mã |
| I | Theo dõi thiết bị cá nhân lâu dài | MAC băm HMAC tại chỗ với muối mới mỗi ca | — |
| I | Ghi âm lén | Âm thanh thô chỉ trong RAM, mặc định tắt | — |
| D | Gây nhiễu RF/âm thanh | Các mô-đun chỉ là gợi ý, không là điều kiện kết luận | — |

### 3.6 Chuỗi cung ứng phần mềm

| STRIDE | Mối đe dọa | Biện pháp | Còn lại |
|---|---|---|---|
| T | Image bị thay/đầu độc giữa build và triển khai | Ký cosign theo digest + chứng thực SBOM; CI ký keyless (OIDC, Rekor); khách hàng xác minh trước khi chạy ([supply-chain.md](supply-chain.md)) | Bản dev ký bằng khóa cục bộ, không ghi Rekor |
| T/E | Phụ thuộc có lỗ hổng/độc hại | Lockfile `uv.lock`/`pnpm-lock` cài `--frozen`; image nền ghim digest; Trivy chặn CRITICAL/HIGH có bản sửa; pip-audit/pnpm audit; action CI ghim SHA | CVE hệ điều hành chưa có bản vá: theo dõi, build lại |
| E | Leo quyền trong container | Chạy uid không đặc quyền, mã chỉ đọc, không pip/npm, không setuid/setgid | Nên chạy với `no-new-privileges`, rootfs chỉ đọc (P7.1) |
| I | Bí mật lọt vào image | `.dockerignore` dạng danh sách cho phép (chặn `.env`, `var/`, dữ liệu); Trivy quét bí mật trong image: 0 | — |

## 4. Kịch bản lạm dụng đặc thù thi cử

1. **Vu cáo thí sinh** bằng sự kiện giả ⇒ cần khóa Edge + phòng hợp lệ + bằng chứng VERIFIED + người xác nhận
   (bốn mắt cho CRITICAL); hệ thống không bao giờ tự kết luận vi phạm.
2. **Giám thị làm sai lệch hồ sơ** ⇒ audit chuỗi băm, đồng ký, niêm phong ca; quyết định thuộc hội đồng.
3. **Lộ đề qua ảnh chụp** ⇒ watermark từng bản in, truy vết (P5.8).
4. **Thi hộ** ⇒ xác thực khuôn mặt 1:1 + kiểm tra sống, đối chiếu định kỳ trong ca (V01).

## 5. Việc tiếp theo

Đã xong ở P6.2: mTLS Edge↔Core, SBOM, quét và ký image. Tiếp: chaos test mất mạng/Core (P6.4), HSM/KMS cho KEK
khi triển khai nhiều đơn vị, cô lập mạng Core sau Caddy + `no-new-privileges`/rootfs chỉ đọc trong Compose,
cứng hóa hệ điều hành Edge và bản Tauri của ứng dụng thi (P7).
