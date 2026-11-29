# ADR-0001 — Core là modular monolith

**Trạng thái:** Đã chấp nhận (P0)

## Bối cảnh

Trường học triển khai on-prem trên một máy chủ, đội vận hành nhỏ. Nghiệp vụ thi (kỳ thi → ca thi → phòng → vụ việc → quyết định) cần giao dịch nhất quán xuyên nhiều thực thể.

## Quyết định

Một tiến trình FastAPI (`argus serve`) chứa mọi module nghiệp vụ, cộng một tiến trình worker (`argus worker`) dùng chung mã. Ranh giới module là thư mục `modules/` + `services/`; giao tiếp không đồng bộ qua sự kiện miền (outbox → NATS).

## Phương án đã cân nhắc

- Microservices: mỗi dịch vụ một CSDL — tăng số container phải vận hành, mất giao dịch xuyên dịch vụ, khó cài trong 30 phút.

## Hệ quả

- (+) Một image Core, một CSDL, giao dịch ACID cho luồng vụ việc; cài on-prem bằng một lệnh.
- (+) Có thể tách module ra dịch vụ riêng sau này vì đã giao tiếp qua sự kiện miền.
- (−) Mở rộng theo chiều ngang bằng nhân bản cả Core (đã đo 480 người dùng đồng thời, 0 lỗi — `docs/evaluation/performance.md`).

## Kiểm chứng trong mã

- `apps/api/src/argus_api/main.py`
- `apps/api/src/argus_api/worker.py`
- `apps/api/src/argus_api/modules/`
