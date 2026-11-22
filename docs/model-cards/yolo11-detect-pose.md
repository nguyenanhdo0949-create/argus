# Model card — YOLO11 (người + tư thế, vật thể) trong ARGUS Edge

| Mục | Nội dung |
|---|---|
| Tệp | `models/yolo11n-pose.onnx` (640), `models/yolo11n.onnx` (640), `models/yolo11s-roi320.onnx` (320) — SHA-256 trong `models/manifest.json` |
| Nguồn | Ultralytics YOLO11 (2024), trọng số huấn luyện sẵn trên COCO 2017; xuất ONNX opset 17 bằng `scripts/export_yolo.py` |
| Giấy phép | AGPL-3.0 (Ultralytics) — tương thích vì ARGUS phát hành AGPL-3.0; triển khai thương mại đóng mã cần giấy phép Enterprise của Ultralytics hoặc thay bằng mô hình Apache-2.0 cùng định dạng đầu ra |
| Phần cứng đo | RTX 4050 Laptop (DirectML): pose@640 ≈ 10 ms, detect@640 ≈ 11 ms, ROI@320 ≈ 4,5 ms; i7-13620H (CPU): 32 / 29 / 24 ms |

## Mục đích sử dụng trong ARGUS
- **Pose**: phát hiện người và 17 keypoint COCO → theo dõi (ByteTrack), gán ghế, hướng đầu thô, vị trí tay.
- **Detect 640**: vật thể toàn khung cho camera bàn (CBT/từ xa).
- **Detect 320 trên ROI**: điện thoại/sách trong vùng bàn–tay đã cắt và phóng to (camera phòng).

## Ngoài phạm vi
- Không nhận dạng danh tính; không suy luận cảm xúc (bị cấm trong giáo dục theo EU AI Act); không
  dùng một mình để kết luận vi phạm — mọi cảnh báo phải qua người xem xét (bốn mắt cho mức nghiêm trọng).

## Chất lượng đã đo
- Ultralytics công bố trên COCO val2017 (640): YOLO11n mAP50-95 39,5; YOLO11s 47,0.
- ARGUS đo lại trên coco128 cho lớp person / cell phone / book, so PyTorch ↔ ONNX và 640 ↔ 320:
  xem `docs/evaluation/report.md` mục 3.
- **Chưa đo** trên video phòng thi thật (góc cao, vật nhỏ, che khuất) — cần bộ dữ liệu theo giao thức.

## Hạn chế đã biết
- Lớp COCO không có đồng hồ thông minh, tai nghe nhét tai, phao giấy nhỏ ⇒ V05/V06/V07 (phao) cần detector
  chuyên biệt (`ml/src/argus_ml/train.py`, 7 lớp nghiệp vụ).
- Vật < ~20 px suy giảm mạnh ⇒ ARGUS soi ROI theo lịch ngân sách; SAHI (`argus_vision/sahi.py`) cho camera góc rộng.
- Keypoint kém khi người cúi sát bàn hoặc bị người trước che; hướng đầu từ keypoint chỉ là ước lượng thô,
  vì vậy tín hiệu V08 dùng độ lệch so với **đường cơ sở cá nhân**, không dùng góc tuyệt đối.
- Hiệu năng có thể khác nhau theo trang phục, khăn che đầu, tông da — phải đo theo lát cắt (giao thức Q5).
