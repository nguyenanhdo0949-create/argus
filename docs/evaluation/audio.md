# Đánh giá mô-đun âm thanh (P5.4)

> Sinh tự động bởi `argus-ml bench audio` lúc 2026-11-23 02:41 — mọi số liệu dưới đây đến từ lần chạy
> này (seed 7), không gõ tay. Thời gian chạy 235 s.

**Phạm vi và giới hạn.** Dữ liệu hoàn toàn tổng hợp/mô phỏng: câu đọc TTS của Windows (2 giọng tiếng Anh),
lời nói tổng hợp nguồn–bộ lọc, phòng mô phỏng bằng phương pháp nguồn ảnh. Đây là bằng chứng thuật toán
đúng và có biên an toàn, **chưa phải** số đo vận hành: trước khi bật âm thanh trong kỳ thi thật phải đo
lại trên ghi âm phòng thi có gán nhãn (docs/data/protocol.md), đặc biệt với tiếng Việt và giọng thật.

## 1. Phát hiện tiếng nói (VAD)

Câu đọc TTS ghép khoảng lặng 0,6–2 s, nhiễu hồng; nhãn chuẩn = năng lượng tín hiệu sạch ≥ đỉnh − 35 dB
(lấp ngắt < 0,3 s). Chấm theo khung 32 ms sau phân đoạn có trễ (đoạn ≥ 0,25 s, gộp lặng < 0,3 s).

| SNR (dB) | VAD | Precision | Recall | F1 |
|---:|---|---:|---:|---:|
| 20 | Năng lượng | 0.990 | 0.997 | **0.994** |
| 20 | Silero VAD v5 | 0.949 | 0.999 | **0.973** |
| 10 | Năng lượng | 0.698 | 1.000 | **0.822** |
| 10 | Silero VAD v5 | 0.948 | 0.997 | **0.972** |
| 5 | Năng lượng | 0.675 | 1.000 | **0.806** |
| 5 | Silero VAD v5 | 0.943 | 0.997 | **0.969** |
| 0 | Năng lượng | 0.675 | 1.000 | **0.806** |
| 0 | Silero VAD v5 | 0.932 | 0.995 | **0.962** |

![F1 của VAD theo SNR](img/audio_vad_f1.png)

**Đọc kết quả.** VAD năng lượng tốt ở phòng yên tĩnh (SNR cao) nhưng sụp khi nhiễu lớn vì chỉ so mức âm
với nền; Silero giữ F1 cao hơn ở SNR thấp nhờ học đặc trưng phổ–thời gian của lời nói. Vì vậy: thi từ xa
(phòng ồn không kiểm soát) dùng Silero; phòng thi tập trung yên tĩnh dùng VAD năng lượng cho mảng mic
vì nó nhạy với thì thầm (Silero học chủ yếu trên giọng hữu thanh).

## 2. Hướng nguồn âm (SRP-PHAT) và gán ghế

Phòng 8×7×3 m, mảng 4 mic tròn gắn tường trước (cao 2,5 m), nguồn ở vị trí ghế ngẫu nhiên (cao 1,2 m),
lưới 30 ghế 1,2 × 1,1 m, nhiễu cảm biến 20 dB; mỗi cấu hình 14 vị trí.

| RT60 (s) | Đường kính mảng (cm) | Trọng số khung | Sai số trung vị (°) | p90 (°) | Ghế thật nằm trong chùm ±12° |
|---:|---:|---|---:|---:|---|
| 0.3 | 6.5 | khởi âm | 2.7 | 10.6 | 100% (chùm ~7 ghế) |
| 0.3 | 6.5 | đều | 5.5 | 11.7 |  |
| 0.3 | 20 | khởi âm | 1.0 | 5.4 | 100% (chùm ~7 ghế) |
| 0.3 | 20 | đều | 1.5 | 7.0 |  |
| 0.5 | 6.5 | khởi âm | 5.0 | 11.1 | 93% (chùm ~7.5 ghế) |
| 0.5 | 6.5 | đều | 6.5 | 11.8 |  |
| 0.5 | 20 | khởi âm | 1.9 | 9.5 | 93% (chùm ~7 ghế) |
| 0.5 | 20 | đều | 2.8 | 13.4 |  |
| 0.7 | 6.5 | khởi âm | 5.7 | 19.1 | 79% (chùm ~6 ghế) |
| 0.7 | 6.5 | đều | 11.7 | 32.3 |  |
| 0.7 | 20 | khởi âm | 2.7 | 15.5 | 79% (chùm ~6.5 ghế) |
| 0.7 | 20 | đều | 4.1 | 17.0 |  |

![Sai số hướng theo độ vang và kích thước mảng](img/audio_doa_error.png)

**Đọc kết quả.** Trọng số "khởi âm" (âm trực tiếp đến trước phản xạ — precedence effect) cho sai số
thấp hơn cộng đều các khung ở các cấu hình đo. Tốt nhất: RT60 0.3 s, mảng Ø20 cm —
trung vị 1.0°; khó nhất: RT60 0.7 s, mảng Ø6.5 cm — p90 19.1°.
Nhưng một mảng chỉ cho **hướng**, không cho khoảng cách: chùm ±12° kéo dài từ bàn đầu đến cuối phòng nên
chứa trung vị 6–7.5 ghế ⇒ âm thanh từ một mảng chỉ khoanh **vùng** để giám thị quan sát. Edge
chỉ gắn ghế khi chùm ≤ 2 ghế (hiếm với một mảng), còn lại phát sự kiện cấp phòng kèm danh sách ghế trong
chùm; muốn chỉ đúng ghế cần ≥ 2 mảng đặt ở hai tường (giao tia — `triangulate`) hoặc kết hợp camera.

## 3. Giọng nói thứ hai (thi từ xa — V15)

Hồ sơ giọng = Gaussian MFCC c1..c19 + phân bố log-F0, hiệu chuẩn theo từng thí sinh (leave-one-out trên
cửa sổ 3 s chồng lấn 50%). Quyết định: một đợt có ≥ 4.5 s cửa sổ z < −5, hoặc một cửa sổ có
z < −15 (bằng chứng rất mạnh — bắt được câu ngắn). Quần thể 24 người nói tổng hợp;
432 cửa sổ thật, 288 cửa sổ giả.

| Chỉ số | Giá trị |
|---|---:|
| EER theo cửa sổ 3 s | 0.056 |
| Tỉ lệ cửa sổ thật có z < −5 | 0.014 |
| Tỉ lệ cửa sổ giả có z < −5 | 0.906 |
| Câu 6 s của người khác gây cảnh báo | 0.906 |
| Câu 3 s của người khác gây cảnh báo | 0.740 |
| Cảnh báo sai trên 0.40 giờ lời nói của chính thí sinh | 0 (≈ 0.0/giờ; cận trên 95%: 7.5/giờ) |

![Phân bố điểm z: cùng người và người khác](img/audio_speaker_z.png)

Cặp giọng TTS (đăng ký bằng 4 câu giọng Zira, thử 4 câu khác của mỗi giọng):

| Giọng thử | Số lượng | Khoảng z | Câu bị cảnh báo |
|---|---|---|---:|
| Zira | 4 câu / 3 cửa sổ | 0.11 … 0.28 | 0/4 |
| David | 4 câu / 3 cửa sổ | -41.16 … -35.51 | 3/4 |

**Đọc kết quả.** Khác giới/khác cao độ rõ (F0) tách gần như tuyệt đối; khó nhất là hai người cùng giới,
giọng gần nhau — đó là phần đuôi chồng lấn của biểu đồ. Cửa sổ 3 s (thay vì 1,5 s), sàn phương sai log-F0
và chặn trên KL từng thành phần làm co đuôi điểm "cùng người"; quy tắc đợt (≥ 2 cửa sổ) giữ cảnh báo sai
thấp. Lưu ý thống kê: số giờ lời nói thử còn ít nên cận trên cảnh báo sai còn rộng — cần dữ liệu thật. Đồng bộ môi (`lip_sync`) bổ sung chứng cứ độc lập
với nhận dạng giọng: có tiếng nói mà môi trên webcam không động ⇒ người ngoài khung hình.

## 4. Thì thầm và nói thường (phòng vang RT60 0,4 s)

| Thực tế \ Dự đoán | Thì thầm | Nói thường | Không phát hiện |
|---|---:|---:|---:|
| Thì thầm | 12 | 0 | 0 |
| Nói thường | 0 | 12 | 0 |

Cả hai lớp đều ánh xạ sang V09 (trao đổi, thì thầm); phân loại chỉ dùng làm đặc trưng giải thích và cộng
độ tin cậy. Thì thầm thật có phổ đa dạng hơn mô phỏng ⇒ ngưỡng phải hiệu chỉnh lại trên dữ liệu thật.

## Tái lập

```powershell
uv sync --project ml
ml/.venv/Scripts/argus-ml bench audio --out ml/runs/audio
```
