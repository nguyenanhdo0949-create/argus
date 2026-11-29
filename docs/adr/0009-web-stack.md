# ADR-0009 — Console bằng Next.js + TypeScript + Tailwind + shadcn/ui

**Trạng thái:** Đã chấp nhận (P3)

## Bối cảnh

Console mật độ thông tin cao, nhiều màn hình (chỉ huy, xử lý vụ việc, lập kế hoạch, báo cáo), có PWA giám thị và kiosk điểm danh.

## Quyết định

Next.js 16 (App Router) + TypeScript strict + Tailwind v4 + shadcn/ui (Base UI, icon Phosphor), TanStack Query, client sinh từ OpenAPI. Chỉ một gói Node (`apps/web`) nên pnpm workspace đặt trong `apps/web`, không dựng workspace gốc; landing là trang tĩnh không cần build.

## Phương án đã cân nhắc

- Giữ Jinja như v1.
- Vue/Nuxt: hệ sinh thái component cho bảng điều khiển nhỏ hơn.

## Hệ quả

- (+) Một codebase cho Console, PWA, kiosk và trang thi; kiểu dữ liệu khớp API.
- (−) Next.js đổi API nhanh giữa các bản lớn; ghim phiên bản trong lockfile.

## Kiểm chứng trong mã

- `apps/web/`
- `apps/web/components.json`
- `apps/landing/`
