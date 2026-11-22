# Đánh giá mô-đun vô tuyến (P5.5)

> Sinh tự động bởi `argus-ml bench rf` lúc 2026-11-23 02:45 (seed 9, 84 s). Dữ liệu
> **mô phỏng** theo mô hình suy hao log-khoảng cách + che khuất log-chuẩn — chưa có phép đo trong phòng thi
> thật. Firmware cảm biến (apps/rf-sensor) chưa được biên dịch/nạp trên phần cứng trong môi trường này.

## 1. Định vị điện thoại bằng RSSI (60 s, Kalman)

Phòng 8×7 m, lưới 30 ghế 1,2 × 1,1 m; điện thoại tại ghế ngẫu nhiên, suy hao cơ thể/túi 0–10 dB (chưa
biết); P0 = −59 dBm, n = 2,2; fading nhanh 4 dB/gói; 40 lượt mỗi cấu hình.

| Cảm biến | σ che khuất (dB) | Ước lượng công suất chưa biết | Sai số trung vị (m) | p90 (m) | Đúng ghế (top-1) | Ghế thật trong 3 ghế gần nhất |
|---:|---:|---|---:|---:|---:|---:|
| 3 | 2 | không | 1.56 | 3.65 | 15% | 55% |
| 3 | 3 | không | 2.26 | 4.14 | 20% | 42% |
| 3 | 5 | không | 2.15 | 5.59 | 10% | 38% |
| 4 | 2 | có | 0.82 | 1.42 | 40% | 80% |
| 4 | 2 | không | 1.06 | 1.87 | 35% | 78% |
| 4 | 3 | có | 1.20 | 2.16 | 28% | 57% |
| 4 | 3 | không | 1.48 | 2.67 | 20% | 52% |
| 4 | 5 | có | 2.19 | 3.76 | 10% | 28% |
| 4 | 5 | không | 2.20 | 3.62 | 10% | 30% |
| 6 | 2 | có | 0.53 | 1.23 | 57% | 85% |
| 6 | 2 | không | 1.70 | 2.66 | 32% | 52% |
| 6 | 3 | có | 0.87 | 1.53 | 42% | 78% |
| 6 | 3 | không | 1.62 | 3.08 | 32% | 60% |
| 6 | 5 | có | 1.40 | 2.74 | 25% | 55% |
| 6 | 5 | không | 1.72 | 3.03 | 25% | 48% |

**Đọc kết quả.** RSSI trong nhà chỉ khoanh được **vùng**, không chỉ đích danh ghế. Cấu hình điển hình (4
cảm biến góc phòng, che khuất 3 dB): sai số trung vị 1.20 m, ghế thật là ghế gần nhất
28% số lần và nằm trong 3 ghế gần nhất 57%. Che khuất mạnh (5 dB — phòng đông,
nhiều vật chắn) giảm còn 28%. Ước lượng thêm công suất chưa biết (cần ≥ 4 cảm biến) giảm sai số trung vị
1.48 → 1.20 m (4 cảm biến) và 1.62 → 0.87 m (6 cảm biến) ở che khuất 3 dB; lợi ích mất dần
khi che khuất lớn. Tốt nhất đo được: 6 cảm biến, 2 dB — 0.53 m, top-3 85%.
Che khuất tĩnh không giảm theo thời gian (Kalman chỉ khử dao động nhanh) ⇒ Edge cộng sai số nền 1 m
vào độ bất định và báo **danh sách ghế lân cận** cho giám thị xác minh, không kết luận một ghế cụ thể.

## 2. Phát hiện thiết bị bật sau giờ thi (4 cảm biến)

| Chỉ số | Giá trị |
|---|---:|
| Số lượt thử / phát hiện được | 20 / 20 |
| Độ trễ trung vị / tối đa (s) | 60.0 / 60.0 |
| Ghế thật nằm trong 3 ghế được báo | 0.55 |
| Cảnh báo sai trong 60 phút chỉ có thiết bị nền | 0 |

Độ trễ ≈ ngưỡng bền vững 60 s (cố ý: thiết bị đi ngang qua hành lang hay điện thoại giám thị bật thoáng
qua không gây cảnh báo). Ở lần báo đầu tiên (mới 60 s dữ liệu), ghế thật nằm trong 3 ghế được báo
55% số lần — tức cảnh báo đúng PHÒNG gần như chắc chắn, còn vùng ghế chỉ là gợi ý để giám thị đi
kiểm tra; vị trí tốt dần khi thiết bị tiếp tục phát. Không phát hiện được điện thoại tắt nguồn/chế độ máy bay; điện thoại đổi MAC
ngẫu nhiên liên tục được bắt bởi cơ chế "tăng đột biến hoạt động" so với nền (kiểm thử đơn vị).

## Tái lập

```powershell
ml/.venv/Scripts/argus-ml bench rf --out ml/runs/rf
```
