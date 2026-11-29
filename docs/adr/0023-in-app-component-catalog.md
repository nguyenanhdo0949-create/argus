# ADR-0023 — Thư viện giao diện ngay trong Console thay cho Storybook

**Trạng thái:** Đã chấp nhận (sau P7) — chốt hạng mục P3.1

## Bối cảnh

Kế hoạch P3.1 có Storybook cho hệ thiết kế "Scientific Mission Control". Mục đích của Storybook ở dự án này là:
(1) xem mọi thành phần ở mọi biến thể và trạng thái, (2) phát hiện hồi quy hình ảnh khi đổi token/biến thể,
(3) kiểm trợ năng. Console dùng Next.js 16 + React 19 + Tailwind v4 + shadcn (Base UI); Storybook cần bộ dựng riêng
(Vite/Webpack) phải tự tái tạo cấu hình Tailwind v4, font, chủ đề, alias — thêm hàng trăm gói phụ thuộc, một chuỗi
cung ứng phải kiểm định và cập nhật riêng, và dễ lệch khỏi ứng dụng thật (câu chuyện thành phần chạy trong môi trường
khác trang thật).

Dự án đã có sẵn Playwright (e2e, ảnh chuẩn theo nền tảng) và axe-core (WCAG 2.1 AA) chạy trên bản build thật.

## Quyết định

- Trang **Thư viện giao diện** `/design` trong Console (mở từ bảng lệnh Ctrl+K): token màu ngữ nghĩa, chữ, nút (mọi
  biến thể × kích thước × trạng thái), huy hiệu (gồm bốn mức độ vi phạm), biểu mẫu (bình thường/lỗi/khóa), lựa chọn,
  phản hồi, trạng thái trống, bảng, thẻ — dựng bằng **chính** các thành phần thật, cùng CSS, font và chủ đề.
- `e2e/design.spec.ts` (@visual): chụp ảnh chuẩn ở **chế độ tối và sáng** + axe; đổi token hay biến thể là test báo
  khác biệt; cập nhật có chủ đích bằng `--update-snapshots`.

## Phương án đã cân nhắc

- **Storybook 9/10**: tài liệu tương tác tốt và có addon, nhưng thêm bộ dựng thứ hai, cấu hình lặp lại, phụ thuộc lớn;
  hồi quy hình ảnh vẫn cần thêm dịch vụ/addon. Có thể bổ sung sau nếu đội giao diện lớn lên và cần hộp cát cô lập.
- **Ladle/Histoire**: nhẹ hơn Storybook nhưng vẫn là bộ dựng và cấu hình thứ hai.

## Hệ quả

- (+) Không thêm phụ thuộc; không thể lệch khỏi ứng dụng thật; hồi quy hình ảnh và trợ năng chạy trong CI như mọi e2e.
- (−) Không có bảng điều khiển đổi thuộc tính tương tác (controls) như Storybook; thành phần nghiệp vụ lớn (sơ đồ phòng,
  phát lại nhiều góc quay…) được kiểm qua e2e của chính màn hình đó thay vì câu chuyện riêng.

## Kiểm chứng trong mã

- `apps/web/app/(console)/design/page.tsx`
- `apps/web/e2e/design.spec.ts`, ảnh chuẩn `apps/web/e2e/__screenshots__/win32/desktop/design.spec.ts/`
