# Báo cáo đánh giá ARGUS — đợt 1 (P4)

> Mọi số liệu dưới đây sinh tự động từ các lần chạy trong `ml/` (lệnh ở cuối báo cáo).
> **Phạm vi trung thực:** chưa có bộ dữ liệu phòng thi quay thật có nhãn (cần thực hiện theo
> `docs/data/protocol.md`). Vì vậy báo cáo này đo (1) tính đúng đầu–cuối của pipeline với các
> hành vi tái tạo được bằng biến đổi ảnh có kiểm soát, (2) các mô hình thành phần trên dữ liệu
> công khai. Độ chính xác của hành vi tinh (V04, V07–V10) **chưa được đo**.

## 1. Bộ kiểm chứng tổng hợp ARGUS-SYNTH v1

9 video, 10.8 phút, xử lý 8 khung/giây qua đúng lệnh `argus-edge replay` bản phát hành.

| Hành vi | TP | FP | FN | Precision | Recall [Wilson 95%] | FAPH (cận trên 95%) | Độ trễ trung vị / p95 |
|---|---|---|---|---|---|---|---|
| V02 Rời chỗ | 1 | 0 | 0 | 1.00 | 1.00 [0.21; 1.00] | 0.00 (≤ 16.6) | 8.8 / 8.8 s |
| V16 Phá camera | 5 | 0 | 0 | 1.00 | 1.00 [0.57; 1.00] | 0.00 (≤ 16.6) | 2.5 / 5.0 s |
| Tổng | 6 | 0 | 0 | 1.00 | 1.00 [0.61; 1.00] | 0.00 (≤ 16.6) | 2.5 / 8.0 s |

![Recall theo hành vi](img/synth_recall.png)

![Độ trễ cảnh báo](img/synth_latency.png)

| Kịch bản | Kỳ vọng | TP | FP | FN | Cảnh báo sai |
|---|---|---|---|---|---|
| normal — Phòng bình thường — chỉ nhiễu cảm biến; đo cảnh báo sai nền | không có (âm tính) | 0 | 0 | 0 | — |
| confusers — Người đi ngang che camera < 1,5 s, ánh sáng dao động ±10% | không có (âm tính) | 0 | 0 | 0 | — |
| lens_cover — Che ống kính 12 s | V16_CAMERA_TAMPER@30–42s | 1 | 0 | 0 | — |
| lights_off — Tắt đèn: độ sáng còn 15% | V16_CAMERA_TAMPER@25–37s | 1 | 0 | 0 | — |
| camera_bump — Camera bị đẩy lệch 6% khung hình và giữ nguyên | V16_CAMERA_TAMPER@30–60s | 1 | 0 | 0 | — |
| defocus — Mất nét/bôi bẩn ống kính 15 s | V16_CAMERA_TAMPER@25–40s | 1 | 0 | 0 | — |
| frozen_feed — Luồng bị thay bằng ảnh tĩnh 15 s | V16_CAMERA_TAMPER@25–40s | 1 | 0 | 0 | — |
| leave_seat — Thí sinh ghế A2 rời chỗ 30 s không xin phép | V02_ABSENCE@30–60s | 1 | 0 | 0 | — |
| short_leave — Rời chỗ 4 s (dưới ân hạn) — KHÔNG được cảnh báo | không có (âm tính) | 0 | 0 | 0 | — |

Đọc kết quả: độ trễ V16 ≈ t_on (2 s) + làm mượt; "đóng băng hình" cần thêm 3 s để phân biệt với cảnh tĩnh;
độ trễ V02 ≈ ân hạn vắng mặt t_on (8 s) + làm mượt — đúng thiết kế "không cảnh báo khi thí sinh chỉ cúi nhặt
bút" (kịch bản rời chỗ 4 s không bị cảnh báo). FAPH = 0 trên 0,18 giờ chỉ cho cận trên 95% theo quy tắc
"3/n" — muốn khẳng định FAPH ≤ 0,5/giờ cần ≥ 6 giờ âm tính không cảnh báo sai; khoảng Wilson rộng vì ít
sự kiện. Đây là kiểm chứng tính đúng đầu–cuối, không phải ước lượng hiệu năng ngoài thực tế.

## 2. Xác thực khuôn mặt 1:1 (YuNet + SFace) trên LFW

| Chỉ số | Giá trị |
|---|---|
| Số cặp | 6000 (không tìm thấy mặt: 0 cặp, tính là không khớp) |
| ROC AUC | 0.9946 |
| EER | 0.0128 (ngưỡng 0.284) |
| TAR @ FAR 1e-2 | 0.9880 |
| TAR @ FAR 1e-3 | 0.9803 |
| Độ chính xác 10-fold | 0.9903 ± 0.0043 |
| Tại ngưỡng vận hành 0.363 | FAR 0.0010, FRR 0.0210 |

![ROC khuôn mặt](img/face_lfw_roc.png)

Ý nghĩa vận hành: ở ngưỡng 0,363 cứ khoảng 2 lần so trong 100 lần của đúng người bị từ chối nhầm; Edge chỉ
phát V01 sau ≥ 2 lần không khớp liên tiếp có biên an toàn và bỏ qua ảnh chất lượng thấp, nên tỷ lệ báo oan
thấp hơn nhiều (không nhân thẳng xác suất được vì các lần so của cùng người không độc lập). LFW là ảnh báo
chí chất lượng cao; ảnh camera phòng thi nhỏ và nghiêng hơn ⇒ phải đo lại trên dữ liệu thật (giao thức Q6).

## 3. Detector trên coco128 (kiểm tra xuất ONNX và ảnh hưởng độ phân giải)

Số đối tượng thật: người 261, điện thoại 8, sách 29 — AP của điện thoại dựa trên rất ít mẫu nên dao động mạnh.

| Mô hình | Ảnh | mAP50 (person) | mAP50 (cell phone) | mAP50 (book) | mAP50-95 chung |
|---|---|---|---|---|---|
| yolo11n.pt | 640 | 0.786 | 0.129 | 0.426 | 0.283 |
| yolo11n.onnx | 640 | 0.782 | 0.112 | 0.380 | 0.272 |
| yolo11s.pt | 640 | 0.826 | 0.258 | 0.442 | 0.325 |
| yolo11s.pt | 320 | 0.693 | 0.060 | 0.311 | 0.209 |
| yolo11s-roi320.onnx | 320 | 0.683 | 0.178 | 0.321 | 0.229 |

So sánh PyTorch ↔ ONNX cùng độ phân giải cho biết việc xuất mô hình có làm sai lệch kết quả không (ONNX đánh
giá với khung vuông cố định, PyTorch với khung chữ nhật tối thiểu ⇒ chênh lệch nhỏ là bình thường; với 8 mẫu
điện thoại, chênh lệch ở lớp này nằm trong nhiễu). Với lớp người (261 mẫu), bản xuất gần như trùng bản gốc.
so sánh 640 ↔ 320 cho thấy vật nhỏ suy giảm mạnh khi thu nhỏ ảnh — lý do ARGUS cắt vùng bàn/tay
rồi mới phát hiện (vật được phóng to thay vì thu nhỏ). coco128 chỉ 128 ảnh: dùng để kiểm tra, không
thay cho đánh giá trên dữ liệu phòng thi.

## 4. Hiệu năng suy luận (máy phát triển)

| Thiết bị | pose@640 | detect@640 | ROI@320 |
|---|---|---|---|
| RTX 4050 Laptop (DmlExecutionProvider) | 12.79 ms | 13.59 ms | 4.96 ms |
| i7-13620H (CPUExecutionProvider) | 35.27 ms | 38.69 ms | 21.02 ms |

Trung vị 40 lần trên ảnh 810×1080 (đo khi Console và Core dev đang chạy cùng máy).

| Thiết bị | Ngân sách 1 khung (pose + 6 vùng ROI) | Khung/giây tối đa | Số camera ở 8 khung/giây |
|---|---|---|---|
| RTX 4050 Laptop | 42.5 ms | 23.5 | 2.9 |
| i7-13620H | 161.4 ms | 6.2 | 0.8 |

Đối chiếu đầu–cuối (replay bộ tổng hợp, 2 người, đủ các tầng xử lý): 27.1–37.8 khung/giây trên GPU.

Đây là ước lượng cận dưới từ số đo thành phần (mỗi khung luôn soi đủ 6 vùng ROI); thực tế bộ lập lịch soi ít vùng hơn
khi phòng yên tĩnh. Muốn khẳng định năng lực cho phòng 30 thí sinh cần đo trên video phòng thật (giai đoạn P6).

## Tái lập

```bash
uv sync --project ml && uv sync --project apps/edge-agent
ml/.venv/Scripts/argus-ml bench synth --out ml/runs/synth          # mục 1
ml/.venv/Scripts/python -m argus_ml.eval_public face               # mục 2 (tải LFW ~230 MB vào ml/data/raw)
ml/.venv/Scripts/python -m argus_ml.eval_public detector           # mục 3 (tải coco128 ~7 MB)
apps/edge-agent/.venv/Scripts/argus-edge bench --image <ảnh>       # mục 4
ml/.venv/Scripts/python -m argus_ml.eval_public report             # sinh lại tệp này
```
