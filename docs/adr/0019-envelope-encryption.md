# ADR-0019 — Mã hóa phong bì cho dữ liệu cá nhân, blind index, crypto-shredding

**Trạng thái:** Đã chấp nhận (P1)

## Bối cảnh

CSDL chứa họ tên, CCCD, mẫu sinh trắc; bản sao lưu cũng phải an toàn; quyền xóa của chủ thể dữ liệu phải thực hiện được kể cả trên bản sao lưu.

## Quyết định

KEK nằm ngoài CSDL (`.env`/Vault) bọc các DEK theo (tổ chức, lớp dữ liệu, phiên bản). Bản mã AES-256-GCM có AAD gắn với bảng/cột/hàng; tra cứu CCCD bằng blind index HMAC-SHA256; xóa DEK của một lớp dữ liệu ⇒ mọi bản sao (kể cả backup) vô dụng.

## Phương án đã cân nhắc

- Mã hóa toàn đĩa: không bảo vệ khi CSDL đang chạy hay khi lộ bản dump.

## Hệ quả

- (+) Lộ bản dump CSDL không lộ dữ liệu cá nhân; chép bản mã sang hàng khác thì giải mã thất bại.
- (−) Mất KEK là mất dữ liệu ⇒ trình cài không bao giờ ghi đè `.env`, tài liệu vận hành yêu cầu sao lưu KEK riêng.

## Kiểm chứng trong mã

- `apps/api/src/argus_api/security/crypto.py`
- `docs/compliance/dpia.md`
