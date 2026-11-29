# ADR-0013 — Nhật ký kiểm toán chuỗi băm + gốc Merkle ký Ed25519 mỗi ngày

**Trạng thái:** Đã chấp nhận (P1)

## Bối cảnh

Quyết định xử lý thí sinh có giá trị pháp lý; phải chứng minh được nhật ký không bị sửa sau sự việc, kể cả bởi người có quyền quản trị CSDL.

## Quyết định

Mỗi bản ghi kiểm toán nối băm với bản trước; worker dựng cây Merkle theo RFC 9162 (lá 0x00, nút 0x01) cho từng ngày và ký gốc bằng Ed25519. Bên thứ ba kiểm chứng được bằng khóa công khai; trang landing tái lập gốc Merkle ngay trong trình duyệt bằng Web Crypto (khớp với Core).

## Phương án đã cân nhắc

- Bảng log thường: quản trị viên CSDL sửa được không để lại dấu vết.

## Hệ quả

- (+) Sửa một bản ghi bất kỳ làm vỡ chuỗi băm và chữ ký ngày đó.
- (−) Khóa ký phải được bảo vệ và xoay vòng có quy trình.

## Kiểm chứng trong mã

- `apps/api/src/argus_api/audit/`
- `apps/api/src/argus_api/security/signing.py`
- `apps/landing/app.js`
