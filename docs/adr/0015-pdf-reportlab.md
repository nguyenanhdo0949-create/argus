# ADR-0015 — Biên bản PDF bằng reportlab với phông nhúng

**Trạng thái:** Đã chấp nhận (P3) — thay HTML → PDF trong kế hoạch

## Bối cảnh

v1 lỗi phông tiếng Việt khi xuất PDF trên Windows (B20). Kế hoạch dự định dựng HTML rồi in PDF bằng Playwright/WeasyPrint.

## Quyết định

Dựng biên bản trực tiếp bằng reportlab, nhúng Be Vietnam Pro (OFL) trong gói Core.

## Phương án đã cân nhắc

- Playwright: kéo Chromium (~300 MB) vào image Core.
- WeasyPrint: cần Pango/GTK — khó cài trên Windows và làm image phình.

## Hệ quả

- (+) Chạy giống nhau trên Windows/Linux, image Core gọn, không còn lỗi phông.
- (−) Bố cục viết bằng mã Python thay vì HTML/CSS.

## Kiểm chứng trong mã

- `apps/api/src/argus_api/services/pdf.py`
- `apps/api/src/argus_api/assets/fonts/`
