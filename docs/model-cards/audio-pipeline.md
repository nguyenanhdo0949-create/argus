# Thẻ mô hình — chuỗi xử lý âm thanh ARGUS (P5.4)

| Mục | Nội dung |
|---|---|
| Thành phần | Silero VAD v5 (ONNX, MIT) · VAD năng lượng · hồ sơ giọng MFCC + log-F0 (Gaussian, không học sâu) · SRP-PHAT có trọng số khởi âm · bộ quy tắc thì thầm · đồng bộ môi |
| Mã nguồn | `packages/audio-core` (thư viện), `apps/edge-agent/src/argus_edge/audio.py` (tích hợp Edge) |
| Đầu ra | V09 "trao đổi, thì thầm" (phòng thi, kèm hướng nguồn và chùm ghế); V15 "giọng nói thứ hai" (thi từ xa) |
| Mặc định | **Tắt** (`audio_enabled=false`) — chỉ bật khi đơn vị đã thông báo/được đồng ý theo quy chế và DPIA |

## Mục đích sử dụng

Gợi ý cho giám thị chú ý một **vùng** phòng thi có tiếng trao đổi, hoặc báo có giọng khác giọng thí sinh đã
đăng ký trong bài thi từ xa. Không dùng để kết luận vi phạm, không nhận dạng danh tính người nói ngoài
việc so với chính hồ sơ của thí sinh trong ca thi đó.

## Dữ liệu đánh giá và kết quả

Xem [docs/evaluation/audio.md](../evaluation/audio.md). Toàn bộ là dữ liệu tổng hợp: giọng TTS tiếng Anh
(2 giọng Windows), lời nói tổng hợp nguồn–bộ lọc, phòng mô phỏng bằng nguồn ảnh. **Chưa có** đánh giá trên
giọng tiếng Việt thật, giọng trẻ em/người cao tuổi, giọng địa phương, hay phòng thi thật.

## Rủi ro công bằng và giới hạn đã biết

- Hồ sơ giọng dựa nhiều vào cao độ (F0): hai người cùng giới, giọng gần nhau khó tách — có thể bỏ sót;
  thí sinh bị cảm/khàn giọng giữa giờ có thể bị coi là "giọng khác" ⇒ ngưỡng chọn bảo thủ (≥ 2 cửa sổ
  hoặc bằng chứng rất mạnh) và luôn để giám thị xác minh.
- Thì thầm được nhận bằng quy tắc (độ hữu thanh thấp + cấu trúc formant + mức âm nhỏ) đã hiệu chỉnh trên
  mô phỏng; tiếng động có cấu trúc giống lời nói (lật giấy gần mic) có thể gây báo nhầm.
- Hướng nguồn âm từ một mảng mic chỉ khoanh vùng 6–8 ghế; muốn chỉ đúng ghế cần ≥ 2 mảng.

## Quyền riêng tư

Âm thanh thô chỉ nằm trong bộ đệm RAM của khối đang phân tích (8 s), không ghi đĩa, không gửi đi. Hồ sơ
giọng (dữ liệu sinh trắc, nhóm C4) chỉ tồn tại trong bộ nhớ máy biên/máy thi trong ca thi. Ra khỏi máy
chỉ có phát hiện + đặc trưng số (thời điểm, độ tin cậy, góc hướng, danh sách ghế trong chùm).
