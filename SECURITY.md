# Chính sách bảo mật

## Phiên bản được hỗ trợ

| Phiên bản | Nhận bản vá bảo mật |
|---|---|
| 2.0.x | ✅ |
| 1.x (mã v1 trong `legacy/`, thẻ `v1.0-legacy`) | ❌ — chỉ lưu trữ, không triển khai |

## Báo lỗ hổng

**Không mở issue công khai.** Dùng nút **Report a vulnerability** ở thẻ **Security** của kho GitHub (báo cáo riêng tư
tới người duy trì). Nếu kho chưa bật tính năng này, liên hệ người duy trì qua hồ sơ GitHub của họ và chỉ gửi chi tiết
kỹ thuật sau khi đã có kênh riêng.

Nội dung nên có: phiên bản/commit, cấu hình triển khai (on-prem, Edge Windows/Linux), các bước tái hiện, tác động dự
kiến. Không gửi dữ liệu cá nhân thật của thí sinh trong báo cáo.

Mục tiêu phản hồi: xác nhận đã nhận trong 3 ngày làm việc, đánh giá mức độ trong 10 ngày, bản vá cho mức
Critical/High càng sớm càng tốt kèm khuyến cáo phát hành.

## Phạm vi

Trong phạm vi: Core API, Worker, Console, Edge Agent, tác tử máy thi, bộ cài on-prem/Edge, workflow phát hành và chuỗi
cung ứng image.

Ngoài phạm vi: tấn công từ chối dịch vụ bằng lưu lượng lớn, lỗi chỉ tái hiện khi đã có quyền quản trị máy chủ, phát
hiện tự động không kèm bằng chứng khai thác.

## Tài liệu liên quan

- Mô hình mối đe dọa STRIDE: `docs/security/threat-model.md`
- Đối chiếu OWASP ASVS L2: `docs/security/asvs-l2.md`
- Báo cáo kiểm thử xâm nhập: `docs/security/pentest-report.md`
- mTLS Edge ↔ Core: `docs/security/mtls.md`
- Chuỗi cung ứng (SBOM, ký image, xác minh): `docs/security/supply-chain.md`
- Ứng phó sự cố lộ dữ liệu: `docs/compliance/breach-response.md`
