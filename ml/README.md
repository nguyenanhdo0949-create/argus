# ARGUS ML — dữ liệu, gán nhãn, đánh giá, hiệu chỉnh, huấn luyện

Môi trường riêng (PyTorch CUDA 12.8 + ultralytics + scikit-learn): `uv sync --project ml`.

| Lệnh | Việc |
|---|---|
| `argus-ml labels import --format csv\|label-studio <tệp> --out <thư mục>` | Chuyển nhãn về `argus.gt.v1` (kiểm tra hợp lệ) |
| `argus-ml labels agreement a.json b.json` | κ Cohen theo hành vi (lưới 1 s) + F1 sự kiện; trả mã 2 nếu κ < 0,7 |
| `argus-ml eval <nhãn> <dự đoán> --t0 <epoch>` | P/R/F1, CI bootstrap theo video, Wilson, FAPH, độ trễ |
| `argus-ml bench synth --out ml/runs/synth` | Sinh bộ kiểm chứng tổng hợp → chạy `argus-edge replay` → đánh giá |
| `argus-ml bench audio --out ml/runs/audio` | Âm thanh (P5.4): VAD theo SNR, hướng nguồn trong phòng mô phỏng, giọng thứ hai, thì thầm → docs/evaluation/audio.md |
| `argus-ml bench rf --out ml/runs/rf` | Vô tuyến (P5.5): định vị RSSI + Kalman theo số cảm biến/che khuất, phát hiện thiết bị → docs/evaluation/rf.md |
| `argus-ml bench watermark --out ml/runs/watermark` | Watermark đề thi (P5.8): độ ẩn, độ bền theo kiểu biến đổi, nhận nhầm → docs/evaluation/watermark.md |
| `python -m argus_ml.eval_public face\|detector\|report` | LFW, coco128, sinh `docs/evaluation/report.md` |

Thư viện: `labels.py` (nhãn), `agreement.py` (κ), `evaluate.py` (ghép Hungary + chỉ số), `calibration.py`
(Platt/isotonic/ECE, LLR bằng hồi quy logistic, ngưỡng theo FAPH), `synth.py`, `bench.py`, `face_eval.py`,
`detector_eval.py`, `train.py` (huấn luyện tái lập 7 lớp nghiệp vụ + xuất ONNX + bản ghi `run.json`).

Dữ liệu (`ml/data/raw`, `/datasets`) và kết quả chạy (`ml/runs`) không được commit. Giao thức thu thập và hướng
dẫn gán nhãn: `docs/data/`. Kiểm thử: `ml/.venv/Scripts/python -m pytest ml/tests`.
