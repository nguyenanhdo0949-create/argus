# ADR-0002 — Tách Edge Agent chạy cạnh camera

**Trạng thái:** Đã chấp nhận (P0)

## Bối cảnh

Video nhiều camera tốn băng thông; cảnh báo cần độ trễ vài giây; phòng thi phải chạy tiếp khi mất mạng; nguyên tắc riêng tư: dữ liệu thô không rời phòng.

## Quyết định

Mỗi phòng (hoặc cụm phòng) có một Edge Agent: suy luận, tracking, tín hiệu, hợp nhất bằng chứng và ghi clip ngay tại chỗ; chỉ gửi sự kiện, tín hiệu tổng hợp và clip bằng chứng ngắn lên Core. Hàng đợi SQLite cục bộ giữ mọi thứ khi mất mạng và gửi bù khi có kết nối.

## Phương án đã cân nhắc

- Xử lý tập trung trên máy chủ: kéo mọi luồng video về Core — băng thông lớn, một điểm hỏng làm mù cả kỳ thi.

## Hệ quả

- (+) Mất mạng không mất dữ liệu (chaos test: 0 mất, 0 trùng — `docs/ops/reliability.md`).
- (+) Video thô không rời phòng; Core chỉ thấy bằng chứng gắn với vụ việc.
- (−) Phải phân phối, cập nhật và giám sát nhiều nút Edge (có bộ cài Windows, image CPU/CUDA, heartbeat).

## Kiểm chứng trong mã

- `apps/edge-agent/`
- `apps/edge-agent/src/argus_edge/store.py`
- `deploy/edge/`
