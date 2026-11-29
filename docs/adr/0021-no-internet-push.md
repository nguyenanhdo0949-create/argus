# ADR-0021 — PWA giám thị: không dùng Web Push qua dịch vụ Internet; ngoại tuyến + giữ màn hình sáng

**Trạng thái:** Đã chấp nhận (sau P7)

## Bối cảnh

Kế hoạch P3.9 có "thông báo đẩy khi đóng ứng dụng". Web Push trên trình duyệt bắt buộc đi qua dịch vụ đẩy của nhà
cung cấp trình duyệt (FCM của Google cho Chrome/Android, APNs của Apple cho Safari, autopush của Mozilla). Máy chủ
Core triển khai on-prem trong mạng trường, thường **không có đường ra Internet** (ADR-0002, `deploy/onprem`), và
nguyên tắc dữ liệu là không để siêu dữ liệu phòng thi đi ra ngoài trường. Mạng Wi-Fi phòng thi thì chập chờn.

## Quyết định

- **Không** bật Web Push qua dịch vụ Internet trong bản on-prem.
- PWA giám thị dùng: cảnh báo realtime qua WebSocket kèm âm báo và rung khi ứng dụng mở; nút **Giữ màn hình sáng**
  (Screen Wake Lock) cho ca trực; **chế độ ngoại tuyến** — service worker giữ tài nguyên tĩnh và trang ngoại tuyến,
  thao tác (tiếp nhận/xác nhận/bỏ qua) bấm khi mất mạng được xếp hàng trên máy và tự gửi theo thứ tự khi có mạng,
  xóa ngay sau khi gửi; phản hồi API (dữ liệu cá nhân) không bao giờ vào cache.
- Cảnh báo không mất khi giám thị mất mạng: Edge ghi nhận tại phòng, Core giữ vụ việc và tự chuyển cấp Trưởng điểm
  khi quá hạn SLA (`worker.escalate_overdue`).

## Phương án đã cân nhắc

- Web Push qua FCM/APNs: cần Core ra Internet, lộ siêu dữ liệu (thời điểm, tần suất cảnh báo) cho bên thứ ba, phụ
  thuộc dịch vụ ngoài trường trong giờ thi.
- Tự dựng dịch vụ đẩy trong LAN: trình duyệt không cho chọn dịch vụ đẩy tùy ý.
- Ứng dụng di động gốc với kết nối nền: thêm kho ứng dụng, ký ứng dụng, chi phí bảo trì lớn.

## Hệ quả

- (+) Không phụ thuộc Internet, không lộ siêu dữ liệu; PWA chịu được mạng chập chờn (kiểm bằng e2e ngoại tuyến).
- (−) Khi giám thị đóng hẳn ứng dụng thì không có thông báo; bù bằng giữ màn hình sáng và chuyển cấp tự động khi quá
  hạn. Bản SaaS có Internet có thể bật Web Push sau bằng một ADR mới.

## Kiểm chứng trong mã

- `apps/web/public/sw.js`
- `apps/web/lib/offline.ts`
- `apps/web/app/proctor/page.tsx`
- `apps/web/e2e/mobile.spec.ts`
