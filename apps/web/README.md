# ARGUS Console (Web)

Giao diện điều hành ARGUS: Trung tâm chỉ huy, hàng đợi xử lý vụ việc, lập kế hoạch thi, thiết bị và
hiệu chuẩn, báo cáo/hậu kiểm, quản trị; kèm chế độ giám thị (PWA điện thoại) và kiosk điểm danh.

Next.js 16 (App Router) · TypeScript strict · Tailwind v4 · shadcn/ui (Base UI, preset lyra) ·
TanStack Query · openapi-fetch (kiểu sinh từ OpenAPI của Core) · Recharts.

## Chạy cục bộ

```bash
pnpm install
pnpm dev                     # http://localhost:3000 — gọi Core qua rewrite /api → ARGUS_CORE_URL
```

- `ARGUS_CORE_URL` (mặc định `http://127.0.0.1:8000`): địa chỉ Core API.
- `NEXT_PUBLIC_ARGUS_WS_URL` (tùy chọn): địa chỉ WebSocket realtime khi Console và Core khác nguồn gốc.

## Sinh lại kiểu API khi Core thay đổi

```bash
uv run python apps/api/scripts/export_openapi.py   # từ thư mục gốc monorepo
pnpm gen:api                                      # trong apps/web
```

## Kiểm tra

```bash
pnpm typecheck && pnpm lint && pnpm build
```

Bảo mật phía trình duyệt: access token chỉ nằm trong bộ nhớ; refresh token là cookie HttpOnly
SameSite=Strict giới hạn path `/api/v1/auth`; header bảo mật đặt trong `next.config.ts`.
