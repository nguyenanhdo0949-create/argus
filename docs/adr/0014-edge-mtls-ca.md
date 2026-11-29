# ADR-0014 — CA nội bộ tích hợp trong Core cho mTLS Edge ↔ Core

**Trạng thái:** Đã chấp nhận (P6) — thay step-ca trong kế hoạch

## Bối cảnh

Edge cần chứng chỉ client để kết nối Core; thu hồi phải có hiệu lực ngay; trường không có PKI sẵn.

## Quyết định

Core có CA riêng: Edge tự sinh khóa EC P-256 và gửi CSR khi kích hoạt/gia hạn (khóa riêng không rời Edge); Core tự đặt chủ thể và SAN `urn:argus:edge:<org>:<edge>`, chỉ EKU clientAuth. Khóa CA mã hóa bằng khóa dẫn xuất từ KEK. Caddy xác minh chứng chỉ ở cổng 8443; Core so dấu vân tay với bản ghi Edge ⇒ thu hồi ngay, không cần CRL/OCSP.

## Phương án đã cân nhắc

- step-ca: thêm một dịch vụ phải vận hành và sao lưu.
- Chỉ dùng khóa API: lộ khóa là giả mạo được Edge.

## Hệ quả

- (+) Không thêm dịch vụ; vòng đời chứng chỉ quản lý ngay trên Console.
- (−) Mất KEK là mất khóa CA (cùng chính sách với dữ liệu mã hóa — `.env` không bao giờ bị ghi đè).

## Kiểm chứng trong mã

- `apps/api/src/argus_api/security/edge_ca.py`
- `docs/security/mtls.md`
- `deploy/onprem/Caddyfile`
