# ADR-0008 — Kho bằng chứng chuẩn S3 (SeaweedFS) truy cập bằng URL ký

**Trạng thái:** Đã chấp nhận (P1)

## Bối cảnh

Clip/ảnh bằng chứng cần mã hóa, chống sửa, có thời hạn truy cập và vòng đời lưu giữ.

## Quyết định

SeaweedFS (Apache-2.0) cung cấp API S3. Edge và trình duyệt chỉ truy cập qua URL ký ngắn hạn tại cổng 9443 (Caddy giữ nguyên Host để chữ ký SigV4 hợp lệ); Core băm lại tệp sau khi tải lên và so SHA-256 do Edge gửi.

## Phương án đã cân nhắc

- Lưu tệp thẳng trên đĩa máy chủ: không có URL ký, khó tách quyền.
- MinIO: giấy phép AGPL-3.0, bản cộng đồng bị cắt tính năng.

## Hệ quả

- (+) Không ai truy cập kho trực tiếp; mỗi lần xem là một URL hết hạn sau vài phút.
- (+) Huy hiệu toàn vẹn trên Console dựa trên băm Core tự tính lại.
- (−) Thêm một dịch vụ lưu trữ phải sao lưu (có diễn tập sao lưu/khôi phục kiểm chứng).

## Kiểm chứng trong mã

- `apps/api/src/argus_api/services/storage.py`
- `deploy/onprem/Caddyfile`
- `scripts/backup_restore_drill.py`
