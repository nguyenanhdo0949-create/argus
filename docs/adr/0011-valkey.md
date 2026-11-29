# ADR-0011 — Valkey cho giới hạn tần suất

**Trạng thái:** Đã chấp nhận (P1)

## Bối cảnh

Cần bộ đếm chia sẻ giữa các worker uvicorn cho giới hạn đăng nhập, kích hoạt Edge và API.

## Quyết định

Valkey (fork BSD-3 của Redis) giữ bộ đếm rate limit; nếu Valkey không sẵn sàng, hành vi đóng/mở theo cấu hình `rate_limit_fail_open`.

## Phương án đã cân nhắc

- Redis: đổi giấy phép (RSAL/SSPL rồi AGPL) — rủi ro khi phân phối on-prem.

## Hệ quả

- (+) Giấy phép rõ ràng; giao thức tương thích Redis.
- (−) Thêm một dịch vụ; dữ liệu trong đó không quan trọng (đếm).

## Kiểm chứng trong mã

- `apps/api/src/argus_api/security/rate_limit.py`
- `apps/api/src/argus_api/container.py`
