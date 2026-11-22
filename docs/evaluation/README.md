# Báo cáo đánh giá ARGUS

Mọi báo cáo sinh tự động từ mã trong `ml/` — số liệu không gõ tay; lệnh tái lập ở cuối mỗi báo cáo.

| Báo cáo | Mô-đun | Dữ liệu | Lệnh |
|---|---|---|---|
| [report.md](report.md) | Thị giác: pipeline hành vi, khuôn mặt 1:1, detector, hiệu năng (P4) | ARGUS-SYNTH v1 (video tổng hợp), LFW, coco128 | `argus-ml bench synth`, `python -m argus_ml.report` |
| [audio.md](audio.md) | Âm thanh: VAD, hướng nguồn âm, giọng thứ hai, thì thầm (P5.4) | Giọng TTS Windows + lời nói tổng hợp, phòng mô phỏng nguồn ảnh | `argus-ml bench audio` |
| [rf.md](rf.md) | Vô tuyến: định vị RSSI + Kalman, phát hiện thiết bị (P5.5) | Mô phỏng suy hao log-khoảng cách + che khuất | `argus-ml bench rf` |
| [watermark.md](watermark.md) | Watermark đề thi và truy vết lộ đề (P5.8) | Trang đề tổng hợp A4 | `argus-ml bench watermark` |

**Giới hạn chung:** các mô-đun P5 mới được kiểm chứng trên dữ liệu tổng hợp/mô phỏng. Trước khi bật cho
kỳ thi thật cần thu dữ liệu phòng thi có gán nhãn theo [giao thức dữ liệu](../data/protocol.md) (ghi âm có
đồng ý, đo RSSI tại phòng, in–quét bằng thiết bị của đơn vị) và chạy lại các báo cáo trên.
