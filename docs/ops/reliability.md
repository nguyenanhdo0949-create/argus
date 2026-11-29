# Độ tin cậy — cơ chế chịu lỗi và kết quả chaos test (P6.4)

## 1. Cơ chế

| Tình huống | Hành vi của ARGUS | Kiểm thử |
|---|---|---|
| **Mất mạng Edge ↔ Core / Core ngừng** | Edge tiếp tục giám sát; sự kiện, tổng hợp phút, bằng chứng vào hàng đợi SQLite (lưu-chuyển tiếp) và gửi bù khi kết nối lại. Core nhận idempotent theo `(event_id, ts_start)` — gửi lại không tạo trùng; sự kiện gửi trễ vẫn nhận nếu ca chưa niêm phong | `tests/chaos/edge_core_outage.py` (mục 2), `test_store_uplink.py` |
| **Mất GPU khi đang chạy** (driver sập, eGPU bị rút, "device removed") | Mỗi mô hình tự tạo lại phiên suy luận trên CPU **một lần** và chạy tiếp (trước P6.4: mọi khung sau đó đều lỗi); heartbeat báo `DEGRADED` + "GPU lỗi — đang suy luận bằng CPU"; bộ lập lịch khung tự hạ tốc độ theo năng lực CPU | `test_runtime_fallback.py` |
| **Đĩa Edge sắp đầy** | Dưới `ARGUS_EDGE_EVIDENCE_MIN_FREE_MB` (2048 MB): ngừng ghi clip bằng chứng, sự kiện vẫn gửi (rất nhỏ); heartbeat `DEGRADED` + dung lượng còn lại. Tệp bằng chứng cục bộ **xóa ngay khi Core đã tự băm lại bản trên kho và khớp** (trước P6.4 không bao giờ xóa ⇒ đĩa đầy dần qua các ca thi) | `test_store_uplink.py` |
| DirectML nhiều camera | Một khóa chung cho mọi phiên DirectML (trước P6.3: ≥ 4 camera làm luồng xử lý chết) | `bench-cameras` (performance.md) |
| Quá tải Core | Pool CSDL vừa `max_connections` (cảnh báo lúc khởi động nếu không vừa); quá tải chỉ làm tăng độ trễ, không lỗi (480 người dùng: 0 lỗi) | performance.md §5 |
| Mất dữ liệu máy chủ | Sao lưu trực tuyến + diễn tập khôi phục có kiểm chứng niêm phong/kiểm toán | [backup-restore.md](backup-restore.md) |

## 2. Chaos test Edge ↔ Core

`tests/chaos/edge_core_outage.py` dùng đúng `Store` + `Uplink` + `CoreClient` của Edge, gửi 5 sự kiện/giây tới Core thật
(image phát hành, 4 worker) qua một proxy TCP có thể cắt: 0–20 s bình thường → 20–50 s **mất mạng** (proxy từ chối kết
nối) → khôi phục → 80–105 s **Core ngừng hẳn** (`docker stop`) → khởi động lại. Kiểm chứng trực tiếp trong PostgreSQL.

| Lượt (29/11/2026) | Sự kiện sinh / Core nhận / khác nhau | Thư chết | Hàng đợi đỉnh (mất mạng / Core ngừng) | Gửi bù xong sau phục hồi (mất mạng / Core ngừng) |
|---|---|---|---|---|
| Trước sửa | 542 / 542 / 542 | 0 | 147 / 134 | 19,0 s / 18,5 s |
| **Sau sửa** | 543 / 543 / 543 | 0 | 149 / 131 | **5,5 s / 0,5 s** |

**Không mất, không trùng** trong cả hai lượt (Core nhận idempotent). Phát hiện: mỗi sự kiện chờ gửi lại theo backoff mũ
riêng (tới 300 s) nên sau khi mạng có lại, hàng đợi cũ phải đợi hết thời gian chờ của chính nó — cảnh báo tới hội đồng
trễ hàng chục giây đến vài phút. Sửa (`Uplink`): (1) khi đang mất kết nối, cứ 5 s thăm dò nhẹ `whoami`; (2) ngay khi có
phản hồi thật từ Core (thăm dò hoặc một lô mới gửi được), đặt lại backoff cho toàn bộ hàng đợi và gửi bù trong cùng chu
kỳ. Khi Core vẫn hỏng thì backoff được giữ nguyên — không dội cả hàng đợi vào Core mỗi chu kỳ. Test:
`test_offline_then_online_delivers_everything_exactly_once`, `test_backlog_flushes_when_new_traffic_reconnects`.

## 3. Mất GPU, đầy đĩa

Đã kiểm bằng test đơn vị với phiên suy luận giả (không cần rút GPU thật): GPU báo lỗi `device removed` ⇒ đúng một lần tạo
lại phiên CPU, các khung sau chạy CPU, không tạo lại phiên lặp lại; phiên CPU lỗi thì báo lỗi (không lặp vô hạn). Ngưỡng
đĩa trống và xóa bản cục bộ sau xác minh kiểm bằng `test_store_uplink.py`. Năng lực ở chế độ CPU: performance.md §3.

## 4. Chưa làm

- Soak 8 giờ (đã chạy 30 + 20 phút — performance.md §6); thử rút GPU vật lý trên máy Edge thật; tắt nguồn đột ngột Edge
  khi đang ghi SQLite (WAL đã bật, cần thử thật); giới hạn tốc độ gửi bù khi hàng trăm Edge cùng phục hồi một lúc.
