# ADR-0004 — PostgreSQL 16 với Row-Level Security

**Trạng thái:** Đã chấp nhận (P0)

## Bối cảnh

Nhiều tổ chức (trường/khoa) dùng chung một Core; lịch giám thị không được chồng lấn; dữ liệu cá nhân cần mã hóa trường và nhật ký bất biến.

## Quyết định

PostgreSQL 16 là nguồn sự thật. RLS bật trên 44 bảng, tài khoản ứng dụng `argus_app` không có BYPASSRLS; migration chạy bằng `argus_owner`. Ràng buộc `EXCLUDE` trên khoảng thời gian chặn trùng lịch ngay ở CSDL; bảng sự kiện phân vùng theo thời gian.

## Phương án đã cân nhắc

- MySQL: không có RLS và EXCLUDE.
- MongoDB: không có giao dịch quan hệ và ràng buộc cần cho lịch thi.

## Hệ quả

- (+) Lỗi phân quyền ở tầng ứng dụng vẫn không lộ dữ liệu tổ chức khác (kiểm thử tích hợp chạy trên PostgreSQL thật).
- (+) Trùng lịch giám thị bị CSDL từ chối kể cả khi gọi API song song.
- (−) Kiểm thử tích hợp cần PostgreSQL thật (CI dựng bằng `infra/compose/dev.yml`).

## Kiểm chứng trong mã

- `apps/api/src/argus_api/migrations/versions/0001_baseline_security.sql`
- `infra/postgres/init/01-roles.sh`
- `apps/api/tests/integration/`
