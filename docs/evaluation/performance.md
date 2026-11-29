# Hiệu năng và năng lực (P6.3)

> Ngày đo: 23/11/2026 (Edge, mô hình, load test đầu) và 29/11/2026 (Core sau sửa, soak). Mọi số liệu tái lập được bằng lệnh ở mục 8. Đây là phép đo trên **một máy laptop phát
> triển** — dùng để định cỡ ban đầu và so sánh trước/sau tối ưu, không thay cho đo tại hiện trường (camera thật,
> mạng trường, máy chủ thật).

**Phần cứng**: Intel Core i7-13620H (10 lõi / 16 luồng), RAM 15,7 GB, NVIDIA GeForce RTX 4050 Laptop 6 GB,
Windows 11. **Phần mềm**: ONNX Runtime 1.24.4 (DirectML) cho Edge; Core: Python 3.12, PostgreSQL 16, Valkey 8,
NATS 2 trong Docker Desktop (WSL2).

## 1. Tóm tắt

| Hạng mục | Kết quả |
|---|---|
| Tối ưu mô hình | **FP16** cho GPU: độ chính xác như FP32 (mAP50-95 0,5052 = 0,5052; pose OKS 0,9999), nhanh hơn 3–10%, nửa bộ nhớ ⇒ **mặc định khi có GPU**. **INT8** cho CPU: nhanh hơn 28–37%, giảm mAP 1–3 điểm ⇒ chỉ bật khi chọn rõ. |
| Sức chứa một Edge (RTX 4050, phòng đông 9 người, 1080p) | Tuyến tính tới **6 camera × 7,3 khung/s**; một tiến trình bão hòa ở **~55 khung/s** (nút thắt: phần Python/GIL, GPU mới bận ~55%); **2 tiến trình: 64,7 khung/s** (GPU ~97%). |
| Edge chỉ có CPU | FP32 ~2,5 khung/s cả máy; INT8 ~4,8 ⇒ chỉ đủ 1 camera ở chế độ suy giảm. |
| Bộ lập lịch "đổ nước" | Tải trộn 10 camera: +6% thông lượng, tuổi khung p95 −20%; phòng có nghi vấn +14% khung/s; tự phát hiện quá tải. |
| Core API (image phát hành, 4 worker) | **480 người dùng: 182 yêu cầu/s, 0 lỗi** (chung mạng với PostgreSQL); quá tải chỉ làm tăng độ trễ |
| Soak | Edge 6 camera 29 phút: 40 khung/s ổn định, bộ nhớ +42 MB/giờ; Core 20 phút / 66.785 yêu cầu: 0 lỗi ngoài cửa sổ diễn tập khôi phục, bộ nhớ phẳng |
| Lỗi phát hiện nhờ đo | DirectML sập khi ≥ 4 camera; log dev in biến cục bộ (lộ bí mật, chặn event loop); chi phí khung đo sai; **deadlock + vụ việc trùng khi ingest đồng thời**; pool CSDL vượt `max_connections` và kết nối "tràn" bị đóng-mở liên tục — **tất cả đã sửa, có test** |

## 2. Tối ưu mô hình — FP16 / INT8

Công cụ: `ml/src/argus_ml/optimize.py` (`argus-ml optimize`). FP16: bộ chuyển đổi của ONNX Runtime, giữ đầu
vào/ra FP32. INT8: lượng tử tĩnh QDQ theo kênh, hiệu chuẩn MinMax trên 32 ảnh coco128. Cả hai **giữ FP32 cho phần
giải mã của đầu YOLO** (DFL, sigmoid, ghép tọa độ — lượng tử chung một thang cho tọa độ 0–640 và xác suất 0–1 sẽ
phá điểm tin cậy). Mỗi biến thể có manifest riêng (sha256, base_sha256); sự kiện ghi `yolo11n-pose+fp16@<băm>`.

**Độ chính xác** — detector: mAP trên coco128 (80 lớp, có nhãn; chạy CPU để so công bằng); pose: độ khớp với
FP32 trên 128 ảnh coco128 bằng đúng mã suy luận của Edge.

| Mô hình | Độ chính xác | mAP50 | mAP50-95 | AP người | AP điện thoại* | AP sách |
|---|---|---:|---:|---:|---:|---:|
| yolo11n @640 | FP32 | 0,6747 | 0,5052 | 0,5424 | 0,0585 | 0,2154 |
| | FP16 | 0,6751 | 0,5052 | 0,5424 | 0,0591 | 0,2156 |
| | INT8 | 0,6555 | 0,4783 | 0,5265 | 0,0762 | 0,1723 |
| yolo11s-roi320 @320 | FP32 | 0,6579 | 0,5043 | 0,4834 | 0,0717 | 0,1313 |
| | FP16 | 0,6594 | 0,5035 | 0,4827 | 0,0716 | 0,1362 |
| | INT8 | 0,6539 | 0,4936 | 0,4664 | 0,0817 | 0,1412 |

\* coco128 có rất ít điện thoại ⇒ AP lớp này nhiễu, không kết luận được.

| Pose yolo11n-pose | Recall so với FP32 | Precision so với FP32 | OKS trung bình so với FP32 |
|---|---:|---:|---:|
| FP16 | 1,000 | 1,000 | 0,9999 |
| INT8 | 0,945 | 0,976 | 0,936 |

**Độ trễ** (`argus-edge bench`, trung vị / p95 ms, gồm tiền + hậu xử lý, ảnh 1080p):

| Thiết bị | Độ chính xác | pose@640 | detect@640 | roi@320 |
|---|---|---:|---:|---:|
| RTX 4050 (DirectML) | FP32 | 12,6 / 14,6 | 15,4 / 24,3 | 5,4 / 6,1 |
| | FP16 | **12,4 / 15,7** | **14,5 / 16,8** | **4,8 / 5,9** |
| | INT8 | 13,8 / 15,1 | 14,9 / 16,5 | 6,3 / 6,9 |
| i7-13620H (CPU) | FP32 | 36,4 / 45,9 | 33,9 / 51,7 | 20,2 / 38,3 |
| | FP16 | 37,7 / 55,2 | 36,6 / 67,6 | 21,4 / 38,2 |
| | INT8 | **23,7 / 31,1** | **24,5 / 39,7** | **12,6 / 18,4** |

**Quyết định** (`ARGUS_EDGE_MODEL_PRECISION=auto`): GPU ⇒ FP16; CPU ⇒ FP32. INT8 chỉ khi chọn rõ cho máy chỉ có
CPU, sau khi thẩm định tại hiện trường (đánh đổi 1–3 điểm mAP lấy ~1,9× khung/s). Thiếu thư mục biến thể ⇒ tự quay
về FP32. **TensorRT chưa đo**: môi trường Edge dùng DirectML (đa hãng GPU trên Windows); máy NVIDIA dùng được
`--provider tensorrt` của ONNX Runtime (đã hỗ trợ trong `argus_vision.runtime`) — cần đo riêng khi có máy đích.

**Edge Linux trong container (P7.1, đo 29/11/2026)** — image `apps/edge-agent/Dockerfile`: bản `cuda` (onnxruntime-gpu
1.32, CUDA 13 + cuDNN 9 từ wheel NVIDIA) chạy `--gpus all` trên cùng RTX 4050 qua Docker Desktop/WSL2; bản `cpu`
(onnxruntime 1.32). `argus-edge bench --n 30`, trung vị / p95 ms, cùng ảnh, mô hình FP16 trên GPU và FP32 trên CPU:

| Môi trường | Provider | pose@640 | detect@640 | roi@320 |
|---|---|---:|---:|---:|
| Windows (gốc), DirectML, FP16 | DmlExecutionProvider | 12,4 / 15,7 | 14,5 / 16,8 | 4,8 / 5,9 |
| **Linux container, CUDA, FP16** | CUDAExecutionProvider | **6,9 / 7,4** | **7,4 / 10,4** | **4,2 / 7,3** |
| Linux container, CPU, FP32 | CPUExecutionProvider | 37,3 / 45,6 | 36,8 / 48,1 | 22,2 / 27,5 |

CUDA nhanh hơn DirectML ~1,8× ở pose/detect trên cùng GPU ⇒ máy Edge NVIDIA nên chạy bản Linux/CUDA (hoặc onnxruntime-gpu
trên Windows). Sức chứa nhiều camera với CUDA **chưa đo lại** — nút thắt GIL ở mục 4 không đổi nên lợi ích thực tế
nhỏ hơn tỷ lệ trên cho tới khi chạy nhiều tiến trình. TensorRT vẫn chưa đo.

## 3. Bộ lập lịch khung hình "đổ nước" + phản hồi

Trước P6.3 mỗi camera một luồng chạy cố định 8 khung/s và tự tranh bộ suy luận. `argus_vision/scheduler.py`:

    r_i = clamp(w_i·λ, sàn, mong_muốn_i)

- **Công bằng theo tốc độ** (max-min): mọi phòng cùng độ phân giải thời gian — phòng đông, nhiều ROI không bị giám
  sát thưa hơn. Phòng có sự kiện nghi vấn mở: trọng số `ARGUS_EDGE_SUSPECT_WEIGHT` (2).
- **Ngân sách bộ suy luận** `ARGUS_EDGE_INFER_BUDGET` (0,9 s/s) theo thời gian **thực sự giữ** GPU/ORT của mỗi khung
  (`INFER_CLOCK`) — không phải thời gian đồng hồ (bản đầu đo bằng đồng hồ ⇒ chi phí phồng theo hàng đợi ⇒ càng thêm
  camera tổng thông lượng càng **giảm**, 15 → 3 khung/s: đã sửa).
- **Trần phản hồi AIMD**: đo cho thấy khi đủ GPU, nút thắt chuyển sang phần Python (GIL)/giải mã. Mỗi cửa sổ 3 s:
  camera không đạt 85% tốc độ được cấp ⇒ hạ mực nước 15%; đạt ⇒ nâng 0,5 khung/s. Camera mất tín hiệu không kéo cả
  hệ thống xuống. Trạng thái quá tải ghi log và `status.json`.
- Kiểm thử: 9 test gồm 500 kịch bản ngẫu nhiên có seed (không vượt ngân sách, không lãng phí, giữ sàn, cân bằng
  max-min) và mô phỏng vòng phản hồi với đồng hồ giả.

**Lỗi nghiêm trọng phát hiện khi đo**: DirectML **không an toàn khi Run song song giữa các session khác nhau** —
từ 4 camera, `DmlCommandRecorder … 80004005`, luồng xử lý chết (Edge thật sẽ mất giám sát các phòng đó). Sửa: một
khóa chung cho mọi session DirectML (`yolo._DML_LOCK`).

**Sức chứa** (`argus-edge bench-cameras`, video 1080p cảnh đông 9 người, 25 khung/s, mục tiêu 8 khung/s/camera,
FP16 DirectML, sau tối ưu ở mục 4):

| Camera | Tổng khung/s | Thấp nhất | Jain | Khung p50 (ms) | Suy luận/khung p50 (ms) | Bộ suy luận bận | CPU | Tuổi khung p95 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6 | 43,7 | 7,20 | 1,000 | 48,8 | 4,8 | 42% | 19% | 170 |
| 8 | 55,4 | 6,85 | 1,000 | 92,7 | 4,8 | 54% | 25% | 237 |
| 10 | 52,4 | 5,10 | 1,000 | 143,5 | 5,4 | 62% | 32% | 301 |
| 12 | 45,6 | 3,75 | 1,000 | 181,3 | 18,4 | 62% | 34% | 422 |
| 2 tiến trình × 6 | **64,7** | 5,32 | 1,000 | 126 | 7,5 | ~97% | 54% | 273 |

So sánh có / không bộ lập lịch (trước tối ưu mục 4):

| Kịch bản | Không lập lịch | Có lập lịch |
|---|---|---|
| 8 camera đồng nhất | 50,3 khung/s, tuổi khung p95 276 ms | 50,4 khung/s, **234 ms**, phát hiện quá tải |
| 10 camera trộn đông/thưa | 50,7 khung/s; phòng đông 4,89 vs thưa 5,25 (−7%); p95 335 ms | **53,9** khung/s; 5,30 vs 5,48 (−3%); **268 ms** |
| 8 camera, 2 phòng có nghi vấn | (không ưu tiên được) | phòng nghi vấn **6,97** vs 6,12 khung/s |

Chỉ CPU (mất GPU / máy không GPU): FP32 1 camera 2,53 khung/s (tuổi khung p95 532 ms); INT8 1 camera 4,79 khung/s
(302 ms); thêm camera chỉ chia nhỏ tổng ~2,1 (FP32) / ~4,0 (INT8).

## 4. Profiling (py-spy) và tối ưu Edge

py-spy (`--subprocesses`, 50 Hz, 6 camera): **42,8%** mẫu ở giải mã video (`LiveSource`) — mỗi camera giải mã đủ
25 khung/s dù chỉ xử lý ~8; **16,2%** ở `letterbox` (3 bản sao mảng float 4,9 MB, phần lớn giữ GIL); 16,4% ORT;
~5% kiểm tra sức khỏe camera.

| Tối ưu | Đo |
|---|---|
| `letterbox` dùng `cv2.dnn.blobFromImage` (đổi kênh + chia 255 + HWC→NCHW một lượt C++) | 4,08 → **2,63 ms**/khung 1080p, sai khác ≤ 1 ulp |
| `LiveSource` đọc (`grab`) mọi khung nhưng chỉ `retrieve` (chuyển YUV→BGR, cấp phát) ≤ 1,5× tốc độ xử lý | CPU 30% → 25% ở 8 camera |
| Gộp: 8 camera | **50,4 → 55,4 khung/s (+10%)**; 6 camera: khung p50 65,8 → 48,8 ms |

## 5. Core API dưới tải

Locust 2.32.4 (`tests/load/`): 50 phòng / 50 Edge của một ca đang diễn ra; tỷ lệ Edge:Console = 5:1; Edge gửi lô
1–4 sự kiện mỗi ~2 s (mức "bão" — thực tế thưa hơn nhiều), heartbeat ~15 s; Console xem vụ việc/ca/sơ đồ mỗi 1–3 s.
Mỗi bậc 90 s.

| Cấu hình | 30 người dùng | 120 | 240 | 480 |
|---|---|---|---|---|
| 1 worker, Windows dev (proactor) | 14 yc/s, p95 290 ms | 54 yc/s, p95 1,1 s, 0% lỗi | sụp: 15 yc/s, p95 20 s | — |
| Image phát hành, 4 worker, **trước sửa** | 14 yc/s, p95 310 ms | p95 5,8 s | p95 16 s, 1,7% lỗi | sụp, 69% lỗi |
| Image phát hành, 4 worker, sau sửa deadlock + log | 13 yc/s, p95 290 ms | 45 yc/s, p95 330 ms | 93 yc/s, p95 2,1 s | 103 yc/s, p95 8,2 s, 1,8% lỗi |
| … + sửa pool (mặc định mới) | — | — | 98 yc/s, **0 lỗi** | 131 yc/s, p95 5,8 s, **0 lỗi** |
| … + Core chung mạng Docker với PostgreSQL | — | — | — | **182 yc/s**, p95 3,1 s, **0 lỗi** |

**Lỗi phát hiện và đã sửa:**
1. **Deadlock khi ingest đồng thời cùng phòng** (40 lần `deadlock detected` ở 4 worker): mỗi lô khóa vụ việc theo thứ
   tự sự kiện của nó; hai lô cùng phòng khóa chéo nhau. Cùng gốc: hai lô có thể cùng tạo vụ việc trùng. Sửa: khóa tư vấn
   theo (ca, phòng) lấy theo thứ tự đã sắp (`services/ingest.py`); test `test_ingest_concurrency.py` (mã cũ: deadlock 3/3
   lần). Sau sửa: 0 deadlock.
2. **Log dev in biến cục bộ bằng rich** (`show_locals`): mỗi traceback dựng đồng bộ trên event loop — vài lỗi khiến worker
   100% CPU hàng chục giây kể cả khi hết tải, và có thể lộ mật khẩu/token vào log. Sửa: traceback thuần
   (`logging.py`); test `tests/unit/test_logging.py`. Production (JSON) không bị.

3. **Pool CSDL vượt `max_connections`**: mỗi worker có pool ứng dụng + tràn 2× + pool owner ⇒ 4 worker × 26 = 104 > 100 ⇒
   `too many clients already` (HTTP 500) khi quá tải. Đồng thời SQLAlchemy **đóng kết nối "tràn" ngay khi trả về** ⇒ dưới
   tải bền Core liên tục mở kết nối mới (xác thực SCRAM tốn CPU) ⇒ `asyncpg.connect` hết thời gian chờ. Sửa: tràn chỉ
   còn `pool_size // 2`; mặc định 10 ⇒ 23 kết nối/worker ⇒ **4 worker vừa 100**; lúc khởi động mỗi worker tự so tổng pool
   với `max_connections` và cảnh báo `db_pool_oversubscribed` kèm cỡ pool khuyến nghị (`argus serve --workers N` truyền số
   worker). Test `tests/unit/test_pool_budget.py`.
4. Môi trường dev: container Core đi qua `host.docker.internal` → cổng chuyển tiếp Docker Desktop → container PostgreSQL;
   đường này nghẽn khi mở kết nối hàng loạt. Đặt Core **chung mạng Docker** với PostgreSQL: thông lượng +39%, p95 −47%
   ở 480 người dùng. Bộ cài production (P7.1) đặt các dịch vụ chung mạng nội bộ.

Chi phí nội tại khi rảnh: lô 1 sự kiện 23 ms, lô 4 sự kiện 38 ms, heartbeat 14 ms, danh sách vụ việc 49 ms.
PostgreSQL không phải nút thắt (CPU ~50% một lõi, phiên chủ yếu chờ ứng dụng).

## 6. Soak

**Lần 1 (29/11/2026, 30 phút)** — chạy đồng thời: Core 4 worker chịu 120 người dùng (Locust), Edge 6 camera phòng đông
(GPU), lấy mẫu tài nguyên mỗi 30 s (`tests/load/sample_procs.ps1`, `tests/load/soak_report.py`):

| Thành phần | Kết quả |
|---|---|
| Edge (6 camera, 29 phút) | 40,2 khung/s tổng, thấp nhất 6,69/camera, Jain 1,0; 5 phút đầu 39,4 → 5 phút cuối 41,6 khung/s; tuổi khung p95 247 → 232 ms |
| Bộ nhớ Edge | 1.843 → 1.892 MB (+42 MB/giờ sau khởi động); handle 1.604 → 1.707 |
| Bộ nhớ Core (container) | 1.032 → 1.031 MB — phẳng |
| PostgreSQL | 396 → 541 MB (bộ đệm + bảng lớn dần — dự kiến) |
| Core yêu cầu | 98.579 yêu cầu; p95 cuối kỳ 168 ms |

Lỗi của lần 1 và nguyên nhân: ~9.000 lỗi **401** từ phút 15 là **lỗi của công cụ đo** — token Console dùng chung hết hạn
sau 15 phút mà `locustfile` không đăng nhập lại (đã sửa); 80 lỗi 500 do mở kết nối CSDL hết thời gian (mục 5.3–5.4).

**Lần 2 (20 phút, sau sửa pool + công cụ đo)**: 66.785 yêu cầu, **28 lỗi (0,04%) — tất cả trong 06:39–06:43**, trùng lúc
chạy diễn tập khôi phục (`pg_restore` trên cùng máy chủ PostgreSQL) và khởi động lại một Core khác dùng chung CSDL;
**15 phút còn lại 0 lỗi**, không còn 401 sau mốc hết hạn token; p95 304 → 154 ms. Bài học vận hành: diễn tập khôi phục
chạy trên máy chủ CSDL riêng, không trên máy chủ đang phục vụ.

**Chưa làm:** soak 8 giờ liên tục (Edge) / 24 giờ (Core) theo kế hoạch — lệnh và công cụ đã sẵn, cần chạy trên máy đích.
Rò rỉ nhỏ ở Edge (+42 MB/giờ, +100 handle/30 phút) cần soak dài để kết luận.

## 7. Khuyến nghị cấu hình (khởi điểm, cần xác nhận tại hiện trường)

| Thành phần | Khuyến nghị |
|---|---|
| Máy Edge | GPU rời (≥ RTX 3050/4050 hoặc tương đương) — CPU thuần chỉ đủ 1 camera ở chế độ suy giảm. Một tiến trình Edge ≤ 6–8 camera × 8 khung/s; nhiều hơn ⇒ chạy 2 tiến trình (mỗi tiến trình một danh tính Edge) để vượt giới hạn GIL — tới ~8 camera/máy ở 8 khung/s hoặc 12 camera ở ~5,4 khung/s trên RTX 4050 laptop |
| Độ chính xác mô hình | `auto` (GPU ⇒ FP16). INT8 chỉ cho máy chỉ có CPU sau khi thẩm định |
| Đĩa Edge | ≥ 256 GB SSD (ghi hình liên tục 30 ngày ≈ 108 GB/phòng 2 camera — kế hoạch VIII.3); ngưỡng `ARGUS_EDGE_EVIDENCE_MIN_FREE_MB` 2048 |
| Core | 4 worker cho ~50 phòng ở mức "bão" sự kiện (480 người dùng mô phỏng: 182 yc/s, 0 lỗi); pool mặc định 10 ⇒ 92 kết nối — tăng `max_connections` hoặc dùng PgBouncer khi tăng worker; Core và PostgreSQL chung mạng nội bộ |
| PostgreSQL | `max_connections` ≥ số worker × 23 + 10; sao lưu `pg_dump` hằng ngày (51 MB ⇒ 6 s) ra máy khác |

## 8. Cách tái lập

```powershell
ml\.venv\Scripts\python ml\src\argus_ml\optimize.py build        # sinh models/fp16, models/int8
ml\.venv\Scripts\python ml\src\argus_ml\optimize.py eval         # mAP coco128
apps\edge-agent\.venv\Scripts\python ml\src\argus_ml\optimize.py pose-agreement --variant int8
apps\edge-agent\.venv\Scripts\argus-edge bench --provider dml --precision fp16 --n 100
apps\edge-agent\.venv\Scripts\argus-edge bench-cameras <video.avi> [<video2.avi> …] --cameras 4,6,8,10 --seconds 20 [--no-allocator] [--suspects 2] --out var\bench\cap.json
py -3.12 -m uv run python tests/load/setup_load.py --api http://127.0.0.1:8030 --rooms 50
py -3.12 -m uv tool run --from locust==2.32.4 locust -f tests/load/locustfile.py --headless -u 240 -r 30 -t 90s --csv var/load/run
python tests/load/summarize.py run ; python tests/load/soak_report.py
```

## 9. Hạn chế

- Một laptop; video phát lại từ tệp (MJPEG) thay vì RTSP H.264 thật; cảnh đông dựng từ một ảnh coco128 tĩnh + nhiễu.
- Độ chính xác lượng tử đo trên coco128 (128 ảnh) — chưa đo trên dữ liệu phòng thi thật (docs/data/protocol.md).
- TensorRT, giải mã phần cứng (NVDEC/D3D11VA), gộp lô suy luận nhiều camera và Python không GIL (3.13t) là các hướng
  tăng sức chứa tiếp theo, chưa đo.
