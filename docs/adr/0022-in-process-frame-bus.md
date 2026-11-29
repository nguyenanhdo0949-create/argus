# ADR-0022 — Frame bus trong tiến trình thay cho bộ nhớ dùng chung; nguồn WebRTC qua MediaMTX; đồng hồ NTP có giám sát

**Trạng thái:** Đã chấp nhận (sau P7) — chốt hạng mục P2.1

## Bối cảnh

Kế hoạch P2.1 dự kiến: trừu tượng nguồn (USB/RTSP/WebRTC/tệp), **frame bus bằng bộ nhớ dùng chung (shared memory)**,
đồng hồ đơn điệu + NTP, sức khỏe camera. Khi triển khai và đo (P6.3), kiến trúc Edge đã định hình khác giả định ban
đầu:

- Mỗi camera một luồng đọc (`LiveSource`) giữ **khung mới nhất**; luồng xử lý lấy tham chiếu mảng numpy — không sao
  chép. Giải mã (FFmpeg trong OpenCV) và suy luận (ONNX Runtime) đều nhả GIL nên các luồng chạy song song thật.
- Người tiêu thụ khung khác (bộ đệm vòng clip bằng chứng) ở cùng tiến trình. Ghi liên tục (P2.7) dùng ffmpeg
  **sao chép luồng nén** thẳng từ camera — không cần khung đã giải mã.
- Đo sức chứa (`docs/evaluation/performance.md` mục 3–4): khi đủ GPU, nút thắt là phần Python giữ GIL. Hai tiến trình
  × 6 camera đạt **64,7** khung/s so với 55,4 của một tiến trình 8 camera — mỗi tiến trình là **một đường ống đầy đủ**
  (đọc → suy luận → sự kiện) cho nhóm camera của mình, không trao khung giữa tiến trình.

Đo trực tiếp chi phí trao một khung 1920×1080 BGR (6,2 MB) — `scripts/bench_frame_bus.py`, 300 lần:

| Cách trao khung | p50 | p99 |
|---|---:|---:|
| Khe khung mới nhất trong tiến trình (hiện tại) | 0,0005 ms | 0,001 ms |
| Bộ nhớ dùng chung giữa hai tiến trình (ghi vào + chép ra) | 1,49 ms | 1,93 ms |

Với 6 camera × 8 khung/s xử lý, bộ nhớ dùng chung tốn thêm ~72 ms CPU mỗi giây cho mỗi bên đọc (chưa kể đồng bộ giữa
tiến trình) mà không gỡ được nút thắt nào: GPU/ONNX Runtime vẫn là tài nguyên dùng chung phải tuần tự hóa (DirectML
còn bắt buộc một khóa chung — P6.3).

## Quyết định

1. **Frame bus = khe "khung mới nhất" trong tiến trình** (`argus_edge.camera.LiveSource`): không sao chép, khung cũ bị
   bỏ thay vì xếp hàng (độ trễ thấp khi suy luận chậm hơn camera), mỗi khung kèm số thứ tự và giờ thu.
2. **Mở rộng vượt giới hạn GIL bằng chia nhóm phòng theo tiến trình**, mỗi tiến trình một đường ống đầy đủ — không
   tách giải mã/suy luận sang hai tiến trình nối nhau bằng bộ nhớ dùng chung.
3. **Nguồn WebRTC qua MediaMTX**: trình duyệt/điện thoại phát WHIP (P2.10) hoặc camera IP đẩy RTSP vào MediaMTX; Core
   cấp cho Edge địa chỉ `media_rtsp_base/<đường dẫn camera>` (`modules/edge.py`) ⇒ Edge chỉ cần đọc RTSP/USB/tệp, không
   mang ngăn xếp WebRTC (ICE/DTLS/SRTP) riêng. Một chỗ xác thực phát/xem (hook MediaMTX → Core).
4. **Đồng hồ**: khoảng thời gian (FPS, lập lịch khung, backoff, đo hiệu năng) dùng `time.monotonic()`; mốc sự kiện,
   clip, đoạn ghi dùng giờ thực UTC do hệ điều hành đồng bộ NTP (Windows Time / chrony). Không tự chỉnh giờ trong ứng
   dụng — chỉ **giám sát**: Core tính độ lệch từ mỗi nhịp tim (`clock_skew_s`), Console cảnh báo khi lệch quá ±2 s,
   `argus-edge doctor` kiểm qua tiêu đề `Date` của Core.

## Phương án đã cân nhắc

- **Frame bus bằng bộ nhớ dùng chung + tiến trình giải mã riêng**: cách ly lỗi bộ giải mã tốt hơn, nhưng chép 6,2 MB
  mỗi khung mỗi bên đọc, thêm đồng bộ giữa tiến trình, và không tăng thông lượng vì GPU vẫn tuần tự. Lỗi bộ giải mã đã
  được xử lý bằng tự kết nối lại theo lũy thừa trong luồng đọc và tác vụ hệ thống tự khởi động lại Edge (lưu-chuyển
  tiếp nên không mất sự kiện).
- **Tự chỉnh giờ theo Core** (cộng độ lệch vào mốc sự kiện): che giấu máy cấu hình sai, độ phân giải tiêu đề `Date` chỉ
  1 giây; để NTP của hệ điều hành làm đúng việc của nó và cảnh báo khi sai.
- **Ngăn xếp WebRTC trong Edge** (aiortc): thêm phụ thuộc lớn, hai đường xác thực; MediaMTX đã làm cầu nối WebRTC↔RTSP.

## Hệ quả

- (+) Không sao chép khung, độ trễ thấp, mã đơn giản; WebRTC và camera IP đi chung một đường; giờ lệch được phát hiện
  trước khi làm sai mốc vụ việc và phát lại đồng bộ nhiều góc quay.
- (−) Một tiến trình Edge bị giới hạn bởi GIL (~55 khung/s trên máy đo); phòng thi lớn chia nhóm phòng cho nhiều Edge.
  Xem lại khi có Python không GIL (3.13t+), giải mã phần cứng (NVDEC/D3D11VA) hoặc gộp lô suy luận nhiều camera.

## Kiểm chứng trong mã

- `apps/edge-agent/src/argus_edge/camera.py` (khe khung mới nhất)
- `scripts/bench_frame_bus.py` (số đo ở trên)
- `apps/api/src/argus_api/modules/edge.py` (địa chỉ nguồn qua MediaMTX; `clock_skew_s` từ nhịp tim)
- `apps/edge-agent/src/argus_edge/client.py` (`clock_offset`), `cli.py` (`doctor`: đồng bộ giờ)
- `apps/edge-agent/tests/test_clock.py`, `apps/api/tests/integration/test_edge_clock.py`
