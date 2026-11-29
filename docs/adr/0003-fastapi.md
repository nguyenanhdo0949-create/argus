# ADR-0003 — FastAPI thay Flask

**Trạng thái:** Đã chấp nhận (P0)

## Bối cảnh

v1 dùng Flask đồng bộ, không có lược đồ dữ liệu, không có OpenAPI; Console mới cần client có kiểu và kênh WebSocket realtime.

## Quyết định

FastAPI + Pydantic v2 + SQLAlchemy 2 async (asyncpg). OpenAPI xuất ra `apps/web/lib/api/openapi.json`, sinh kiểu TypeScript cho Console.

## Phương án đã cân nhắc

- Giữ Flask: thiếu async và WebSocket gốc.
- Django: nặng, ORM đồng bộ là mặc định, admin không cần thiết.

## Hệ quả

- (+) Kiểm tra dữ liệu chặt ở biên API; client TypeScript luôn khớp lược đồ (sinh lại bằng một lệnh).
- (+) WebSocket realtime cùng tiến trình với REST.
- (−) Phải tự chọn và ghép các thư viện (auth, rate limit) thay vì có sẵn như Django.

## Kiểm chứng trong mã

- `apps/api/src/argus_api/main.py`
- `apps/api/scripts/export_openapi.py`
- `apps/web/lib/api/schema.d.ts`
