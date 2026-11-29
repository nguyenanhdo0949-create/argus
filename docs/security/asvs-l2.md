# Đối chiếu OWASP ASVS mức 2 — ARGUS Core, Console, ứng dụng thi

Tham chiếu: OWASP Application Security Verification Standard (bản 5.0, tổ chức theo chương). Bảng ghi
từng nhóm yêu cầu ở mức 2, trạng thái và **bằng chứng** (tệp mã hoặc kiểm thử). "Một phần" luôn kèm
việc còn thiếu. Rà soát: 23/11/2026 (P6.1).

Ký hiệu: ✅ đạt · ◐ một phần · ✗ chưa · — không áp dụng.

## V1 Mã hóa đầu ra và làm sạch

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Dữ liệu người dùng hiển thị trên web được mã hóa theo ngữ cảnh | ✅ | React tự thoát. `dangerouslySetInnerHTML` chỉ có ở `components/ui/chart.tsx` (shadcn) để sinh biến CSS màu từ cấu hình biểu đồ là hằng số (`countCfg`) — không có dữ liệu người dùng đi vào; CSS không chạy được script và CSP chặn tải tài nguyên ngoài |
| Đầu ra sang định dạng khác (PDF) được thoát ký tự đánh dấu | ✅ | `services/pdf.py::_esc` (sửa P6); test `test_minutes_pdf_escapes_user_markup` |
| Truy vấn CSDL tham số hóa, không ghép chuỗi | ✅ | SQLAlchemy Core/ORM; SQLite Edge dùng tham số + danh sách cột cho phép (sửa P6) |
| Không dựng lệnh hệ điều hành từ dữ liệu ngoài | ✅ | Lệnh con chỉ có tham số cố định (ffmpeg, SAPI kiểm thử); Bandit sạch mức cao |

## V2 Kiểm tra đầu vào và logic nghiệp vụ

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Lược đồ đầu vào chặt chẽ ở mọi API | ✅ | Pydantic v2 (kiểu, độ dài, mẫu regex, khoảng giá trị); fuzz Schemathesis 1309 yêu cầu/103 thao tác: 0 lỗi 5xx |
| Giới hạn kích thước/tần suất nghiệp vụ | ✅ | Telemetry ≤ 200 sự kiện, dữ liệu ≤ 24 khóa/2 KB; giới hạn tần suất theo thí sinh/khóa |
| Luồng nghiệp vụ tuần tự không bị bỏ bước | ✅ | Máy trạng thái ca thi/vụ việc (`domain/state_machines.py`); bốn mắt cho vụ CRITICAL |
| Chống lạm dụng tự động hóa (đăng nhập, lưu bài) | ✅ | Khóa lũy tiến, giới hạn tần suất Valkey |

## V3 Bảo mật giao diện web

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Content-Security-Policy chặn script nội tuyến/ngoài | ✅ | `apps/web/proxy.ts`: nonce + `strict-dynamic`, `object-src 'none'`, `frame-ancestors 'none'` (P6) |
| Chống clickjacking | ✅ | `frame-ancestors 'none'` + X-Frame-Options DENY |
| HSTS khi chạy HTTPS | ◐ | Đặt trong `proxy.ts` khi yêu cầu là HTTPS; reverse proxy production cũng phải đặt (P7) |
| Cookie phiên: Secure, HttpOnly, SameSite | ✅ | Refresh cookie HttpOnly + SameSite=Strict + Secure bắt buộc ở prod (`settings.py`) |
| Không lộ thông tin qua Referrer | ✅ | `Referrer-Policy` same-origin (web), no-referrer (API) |
| Bí mật không nằm trong URL | ✅ | Token phiên thi đặt sau `#` và bị xóa khỏi thanh địa chỉ ngay |

## V4 API và dịch vụ web

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Lỗi trả về định dạng chuẩn, không lộ nội bộ | ✅ | RFC 9457 `application/problem+json`; test `test_security_headers_and_cors` |
| CORS chỉ cho nguồn gốc khai báo | ✅ | `cors_origins` cấu hình; preflight từ nguồn lạ không được phản hồi |
| Header bảo mật trên API | ✅ | CSP `default-src 'none'`, nosniff, X-Frame-Options, COOP, Permissions-Policy (`main.py`) |
| WebSocket xác thực trước khi nhận dữ liệu | ✅ | Thông điệp `auth` đầu tiên + ABAC từng kênh (`realtime.py`) |

## V5 Xử lý tệp

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Giới hạn loại và kích thước tệp tải lên | ✅ | Bằng chứng: loại MIME cho phép + ≤ 200 MB + SHA-256 khai báo; ảnh khuôn mặt giải mã bằng OpenCV, hỏng ⇒ từ chối |
| Tên/đường dẫn lưu trữ do máy chủ sinh | ✅ | Khóa S3 do Core sinh, không nhận đường dẫn từ máy khách |
| Tệp tải xuống không bị trình duyệt hiểu nhầm loại | ✅ | `Content-Disposition` + nosniff; PDF/ZIP sinh từ máy chủ |

## V6 Xác thực

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Mật khẩu ≥ 10 ký tự, chặn mật khẩu phổ biến/chứa tên đăng nhập | ◐ | `security/passwords.py::policy_errors`; ASVS khuyến nghị đối chiếu danh sách mật khẩu đã lộ — mới có danh sách nội bộ |
| Băm mật khẩu bằng hàm chậm có muối | ✅ | Argon2id (t=3, m=64 MiB), tự băm lại khi đổi tham số |
| Chống dò mật khẩu, thông báo lỗi đồng nhất | ✅ | Khóa lũy tiến; test `test_bruteforce_locks_account_even_with_right_password` |
| Xác thực đa yếu tố | ✅ | TOTP (`/auth/mfa/*`); bắt buộc theo vai trò qua `ARGUS_MFA_REQUIRED_ROLES` (production mặc định: các vai trò đặc quyền) — chưa bật MFA thì phiên bị hạn chế, chỉ gọi được API tự khắc phục |
| Thiết bị/máy (Edge) xác thực bằng bí mật mạnh, thu hồi được | ✅ | Khóa API ngẫu nhiên lưu dạng băm, mã kích hoạt 1 lần, thu hồi từ Console; cộng chứng chỉ client mTLS ghim theo thiết bị ([mtls.md](mtls.md)) |

## V7 Quản lý phiên

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Phiên ngắn hạn, gia hạn bằng refresh xoay vòng | ✅ | Access 15 phút, refresh 7 ngày xoay vòng, phát hiện dùng lại ⇒ thu hồi cả họ |
| Đổi mật khẩu thu hồi các phiên khác | ✅ | `auth.py` đổi mật khẩu ⇒ thu hồi refresh còn lại |
| Đăng xuất hủy phiên phía máy chủ | ✅ | Thu hồi refresh token khi đăng xuất |

## V8 Phân quyền

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Kiểm quyền phía máy chủ ở mọi thao tác | ✅ | `deps.require(Perm…)` + ABAC phòng/ca/thời gian (`security/authz.py`) |
| Cô lập dữ liệu giữa tổ chức | ✅ | RLS PostgreSQL; test `test_cross_tenant_access_is_invisible`, `test_rls_audit.py` |
| Chống leo thang dọc | ✅ | test `test_vertical_privilege_escalation_is_denied` |
| Tách nhiệm vụ cho quyết định quan trọng | ✅ | Bốn mắt (giám thị + trưởng điểm), quyết định do hội đồng |

## V9 Token tự chứa

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Cố định thuật toán, kiểm chữ ký, hạn, loại | ✅ | `security/tokens.py` (HS256, `typ`, `iss`, `exp`); test giả mạo 5 kiểu |
| Token có loại riêng cho từng mục đích | ✅ | access / mfa / media / candidate tách biệt |
| Thời hạn token phù hợp mục đích | ✅ | Token phiên thi hết theo giờ kết thúc ca + 30 phút (sửa P5) |

## V11 Mật mã

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Thuật toán hiện đại, có xác thực | ✅ | AES-256-GCM (mã hóa phong bì, AAD gắn bản ghi), Ed25519 (niêm phong), SHA-256 |
| Số ngẫu nhiên an toàn mật mã | ✅ | `secrets`/`os.urandom` cho khóa, token, muối RF |
| Quản lý khóa, bắt buộc khóa thật ở production | ◐ | Prod từ chối khóa/mật khẩu dev (`settings.py`); KEK trong biến môi trường — nên dùng HSM/KMS khi mở rộng |

## V12 Kênh truyền

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| TLS cho mọi kết nối từ trình duyệt | ◐ | Thiết kế qua reverse proxy (Caddy) — cổng Console đóng gói ở P7.1; dev chạy HTTP nội bộ |
| Xác thực hai chiều thiết bị–máy chủ | ✅ | mTLS Edge↔Core qua Caddy (TLS 1.2/1.3): CA nội bộ, CSR sinh tại Edge, ghim dấu vân tay theo thiết bị, gia hạn tự động, thu hồi tức thì; kiểm thử đầu-cuối 8/8 ([mtls.md](mtls.md)) |
| Chỉ tin header chuyển tiếp từ proxy khai báo | ✅ | `security/proxy.py` (`TrustedProxyMiddleware`, `ARGUS_TRUSTED_PROXIES`) — xét IP kết nối trực tiếp; test hai chiều trong `test_edge_mtls.py`, `test_proxy.py` |

## V13 Cấu hình

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Không chạy production với mặc định nguy hiểm | ✅ | Validator prod (khóa, cookie Secure, mật khẩu dev, bí mật hook MediaMTX); test `test_prod_settings_reject_dev_defaults` |
| Phụ thuộc không có lỗ hổng đã biết | ✅ | pip-audit Core/Edge sạch; `pnpm audit --prod` sạch; ngoại lệ ghi nhận trong báo cáo |
| Không có bí mật trong mã nguồn/lịch sử | ✅ | gitleaks toàn bộ lịch sử: 0 rò rỉ (1 dương tính giả đã loại trừ có lý do) |
| Dịch vụ nội bộ không mở ra ngoài | ◐ | API điều khiển MediaMTX chỉ nghe 127.0.0.1; UDP RF mặc định localhost; cổng Edge chỉ mở `/api/v1/edge/*`. Core nghe mạng nội bộ sau Caddy — áp dụng khi đóng gói Compose (P7.1) |
| Thành phần triển khai được gia cố, có SBOM, ký số | ✅ | Image không chạy root, không pip/npm, không setuid, base ghim digest; SBOM CycloneDX/SPDX; Trivy chặn CRITICAL/HIGH có bản sửa; ký cosign + chứng thực SBOM ([supply-chain.md](supply-chain.md)) |

## V14 Bảo vệ dữ liệu

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Phân loại dữ liệu, mã hóa dữ liệu nhạy cảm khi lưu | ✅ | Lớp C1–C4, mã hóa trường C3/C4 |
| Lưu giữ có thời hạn, xóa tự động | ✅ | Chính sách lưu giữ theo lớp + job trong worker (`worker.apply_retention`) |
| Không lưu dữ liệu không cần thiết | ✅ | Không lưu âm thanh thô; telemetry chỉ siêu dữ liệu; RF băm MAC |
| Quyền của chủ thể dữ liệu (xem, xóa) | ✅ | `GET /candidates/{id}/data-export`, `POST /candidates/{id}/erase` (giữ pháp lý khi còn vụ việc, chứng nhận xóa), tra cứu không trả PII; quy trình `docs/compliance/dsr-process.md`; `test_privacy.py` |
| Chia sẻ dữ liệu tối thiểu khi cung cấp ra ngoài | ✅ | Gói bằng chứng làm mờ khuôn mặt người không liên quan, loại âm thanh, vẫn kiểm chứng được niêm phong (`?redact=true`); `test_redaction_export.py` |
| Không đặt dữ liệu nhạy cảm vào cache trình duyệt | ✅ | `Cache-Control: no-store` cho PDF, ảnh, ZIP |

## V16 Ghi log và xử lý lỗi

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Log sự kiện bảo mật (đăng nhập, thất bại, khóa, thu hồi) | ✅ | Audit `auth.login`, `auth.login_failed`, `auth.login_blocked`… |
| Log chống sửa đổi | ✅ | Chuỗi băm + gốc ngày ký Ed25519, `/audit/verify` |
| Không ghi bí mật/dữ liệu nhạy cảm vào log | ✅ | SecretStr cho khóa; nộp bài ghi băm phiếu thay vì đáp án; log cổng Edge (Caddy) lọc `X-Edge-Key`; traceback không in biến cục bộ (`tests/unit/test_logging.py`) |

## V17 WebRTC

| Yêu cầu | TT | Bằng chứng / ghi chú |
|---|---|---|
| Chỉ người được phép xem/phát luồng | ✅ | Token media theo path, hạn 120 s; hook MediaMTX có bí mật chung |

## Kết luận

Mức 2: đạt ở hầu hết nhóm. mTLS Edge↔Core và chuỗi cung ứng (SBOM, quét, ký) đã hoàn thành ở P6.2. Các mục
"một phần" còn lại: **TLS cho Console** và **cô lập mạng nội bộ** (áp dụng khi đóng gói reverse proxy/Compose ở
P7.1), **quản lý khóa ở quy mô lớn** (KMS/HSM) và **đối chiếu mật khẩu đã lộ**. Chi tiết phát hiện và trạng thái
sửa: [pentest-report.md](pentest-report.md).
