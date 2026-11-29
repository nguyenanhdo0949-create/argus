# ADR-0006 — Xem trực tiếp bằng WebRTC qua MediaMTX, khung phủ vẽ ở trình duyệt

**Trạng thái:** Đã chấp nhận (P3)

## Bối cảnh

v1 vẽ khung bao lên ảnh rồi phát MJPEG từ máy chủ — tốn CPU, độ trễ cao, mỗi người xem một luồng.

## Quyết định

Camera đẩy RTSP vào MediaMTX; trình duyệt xem bằng WebRTC (WHEP) qua đường `/media` cùng nguồn gốc với Console. Khung bao và màu rủi ro đi dạng metadata qua WebSocket, vẽ trên `<canvas>` phủ lên video.

## Phương án đã cân nhắc

- MJPEG vẽ ở máy chủ như v1.

## Hệ quả

- (+) Một nguồn nhiều người xem, độ trễ dưới 1 giây, máy chủ không phải nén lại video.
- (−) Cần cấu hình ICE/UDP cho mạng trường; đã có hook xác thực MediaMTX bằng bí mật và tắt giao thức không dùng.

## Kiểm chứng trong mã

- `deploy/onprem/mediamtx.yml`
- `apps/api/src/argus_api/modules/media.py`
