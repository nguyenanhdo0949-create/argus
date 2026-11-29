# ADR-0016 — Chuyển động giao diện bằng CSS, không dùng GSAP

**Trạng thái:** Đã chấp nhận (P3)

## Bối cảnh

Màn hình giám sát chạy hàng giờ trên máy cấu hình vừa phải; chuyển động chỉ được phép khi mang thông tin.

## Quyết định

Chỉ dùng chuyển động có nghĩa bằng CSS (nhịp quét đăng nhập, ghế nháy khi có cảnh báo, mục mới trượt vào), tôn trọng `prefers-reduced-motion`; không thêm thư viện animation.

## Phương án đã cân nhắc

- GSAP: mạnh nhưng thêm JavaScript chạy liên tục mà không thêm thông tin.

## Hệ quả

- (+) Không tốn ngân sách CPU/GPU của trình duyệt giám sát.
- (−) Hiệu ứng phức tạp (nếu cần sau này) phải viết tay.

## Kiểm chứng trong mã

- `apps/web/app/globals.css`
