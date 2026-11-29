# ARGUS — Kế hoạch nâng cấp toàn diện

> Từ đồ án môn học **"AI Exam Proctoring System v2.0"** thành **Nền tảng Liêm chính Thi cử (Exam Integrity Platform)** có thể triển khai thật tại phòng thi và thương mại hóa.

| | |
|---|---|
| **Trạng thái** | Bản 1.0 — **CHỜ DUYỆT** (chưa sửa bất kỳ dòng code nào của dự án) |
| **Ngày lập** | 22/11/2026 |
| **Tên sản phẩm** | **ARGUS** — tên làm việc (Argus Panoptes: người khổng lồ trăm mắt trong thần thoại Hy Lạp). Cần tra cứu nhãn hiệu trước khi thương mại hóa. |
| **Căn cứ đánh giá** | Đọc toàn bộ `backend/` (≈4.600 dòng Python), `frontend/` (7 template, 3 file JS, 1 file CSS), CSDL `backend/data/proctoring.db`, log `backend/stderr.txt`, slide thuyết trình; kiểm tra máy phát triển (i7-13620H, 16 GB RAM, **RTX 4050 6 GB**, Docker, Node 24, pnpm, git). |
| **Cách đọc** | Phần 0 (5 phút) → Phần I (đánh giá) → Phần XII (lộ trình) → Phần XIV (quyết định cần chốt). Các phần còn lại là đặc tả chi tiết để tra cứu khi triển khai. |

**Mục lục**

- Phần 0 — Tóm tắt điều hành
- Phần I — Đánh giá hiện trạng (Audit)
- Phần II — Tầm nhìn sản phẩm & nguyên tắc thiết kế
- Phần III — Kiến trúc mục tiêu
- Phần IV — Thiết kế dữ liệu & lưu trữ thông tin mật
- Phần V — AI Engine v2 (thị giác · âm thanh · vô tuyến · số)
- Phần VI — Nghiệp vụ, luồng hoạt động & các bài toán tối ưu nhiều ràng buộc
- Phần VII — Bảo mật, quyền riêng tư & tuân thủ pháp luật
- Phần VIII — Hiệu năng, khả năng mở rộng & độ tin cậy
- Phần IX — Giao diện & trải nghiệm (UI/UX)
- Phần X — Kiểm thử & đảm bảo chất lượng
- Phần XI — DevOps & vận hành
- Phần XII — Lộ trình thực hiện chi tiết (P0 → P7)
- Phần XIII — Quản trị rủi ro
- Phần XIV — Các quyết định cần bạn chốt
- Phụ lục A–G (ma trận truy vết, API, lược đồ sự kiện, phần cứng, thuật ngữ, gợi ý CV, tài liệu tham khảo)

---

## Phần 0 — Tóm tắt điều hành

**Hiện trạng.** v1 là một ứng dụng Flask nguyên khối (monolith) xử lý **1 webcam + 1 camera điện thoại cho đúng 1 thí sinh**, chạy tuần tự các mô-đun AI trên CPU, lưu SQLite, giao diện Jinja. Đây là một **bản thử nghiệm học tập tốt** (có ý tưởng Risk Score, cooldown chống spam, camera góc rộng, xuất CSV/PDF), nhưng:

- **20 lỗi chức năng**, nhiều tính năng *có trên slide nhưng không chạy thật*: video bằng chứng không bao giờ được ghi; phát hiện thi hộ, thì thầm, nhìn lệch đã bị tắt; bấm "Kết thúc phiên" làm Risk Score về 0.
- **15 lỗ hổng bảo mật/quyền riêng tư**, trong đó 2 lỗi **nghiêm trọng**: camera trực tiếp và ảnh khuôn mặt (dữ liệu sinh trắc học) **truy cập được mà không cần đăng nhập**.
- **Kiến trúc không mở rộng được**: một đối tượng `processor` toàn cục cho cả hệ thống ⇒ không thể giám sát một phòng thi 24–40 thí sinh, chưa nói đến nhiều phòng.
- **Thiếu cơ sở khoa học**: không có bộ dữ liệu đánh giá, không đo Precision/Recall/FAR/FRR; con số trên slide là benchmark gốc của mô hình hoặc chưa được đo.
- **Chưa tuân thủ** Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (hiệu lực 01/01/2026) đối với dữ liệu sinh trắc học.

Mức sẵn sàng công nghệ (TRL — Technology Readiness Level, thang 1–9) hiện tại ≈ **TRL 3–4** (kiểm chứng ý tưởng trong phòng lab).

**Mục tiêu.** Xây dựng **ARGUS** — nền tảng **phòng thủ nhiều lớp**, **xử lý tại biên** (edge) ngay trong phòng thi, **con người ra quyết định cuối cùng** (human-in-the-loop), **bằng chứng có giá trị pháp lý** (chuỗi băm + chữ ký số), hỗ trợ 3 chế độ: **Phòng thi giấy (Hall)**, **Phòng máy (CBT Lab)**, **Thi từ xa (Remote)**. Đích đến: **TRL 6–7** (chạy thử nghiệm trong phòng thi thật).

**Lộ trình.** 8 giai đoạn (P0 → P7), ≈ **24 tuần** làm bán thời gian (đã tính nghỉ Tết), 5 mốc nghiệm thu, có **đường cắt MVP ≈ 14 tuần** nếu cần nộp sớm. Mỗi giai đoạn kết thúc bằng một buổi demo + checklist để bạn duyệt trước khi đi tiếp.

**Bảng điểm trưởng thành (0 = chưa có, 5 = chuẩn sản phẩm doanh nghiệp)**

| Khía cạnh | v1 | Mục tiêu v2 | Khoảng cách chính |
|---|:-:|:-:|---|
| Kiến trúc & khả năng mở rộng | 1 | 4 | Singleton toàn cục, 1 camera – 1 thí sinh – 1 phiên |
| AI & độ chính xác | 1,5 | 4 | Mô hình COCO chung chung, không đo lường, nhiều báo động giả |
| Thuật toán & nghiệp vụ | 1 | 4 | Không có kỳ thi/ca thi/phòng/ghế/giám thị; Risk Score cộng dồn |
| Bảo mật | 1 | 4 | Camera & ảnh sinh trắc công khai, SSRF, tài khoản mặc định |
| Quyền riêng tư & pháp lý | 0 | 4 | Không consent, không mã hóa, không chính sách lưu giữ |
| Dữ liệu & CSDL | 1 | 4 | SQLite, không ràng buộc nghiệp vụ, lệch múi giờ |
| Hiệu năng | 1,5 | 4 | Chạy CPU dù có GPU, tuần tự, MJPEG vẽ overlay ở server |
| Độ tin cậy & vận hành | 0,5 | 4 | Không log có cấu trúc, không giám sát, không sao lưu |
| Kiểm thử & chất lượng | 0 | 4 | 0 test, không CI |
| UI/UX | 2 | 4,5 | Mẫu dashboard phổ biến, chỉ 1 thí sinh, không có luồng xử lý vụ việc |
| Tài liệu | 2 | 4 | Chú thích dày trong code nhưng thiếu tài liệu kiến trúc, ADR, API |

---

## Phần I — Đánh giá hiện trạng (Audit)

### I.1 Kiến trúc hiện tại (as-is)

```mermaid
flowchart LR
  WC["Webcam (OpenCV)"] --> GF["gen_frames()<br/>mỗi tab trình duyệt = 1 vòng lặp camera"]
  GF --> FP["FrameProcessor (singleton toàn cục)<br/>FaceMesh → Gaze → Hands → YOLO → MAR<br/>+ thread Emotion mỗi 5s + thread FaceRecog mỗi 10s"]
  FP --> DB[("SQLite<br/>users · students · exam_sessions · violations")]
  FP --> FS["violations/*.jpg · face_db/*.jpg<br/>(không mã hóa, phục vụ công khai)"]
  FP -->|"overlay vẽ ở server + MJPEG"| BR["Trình duyệt<br/>Jinja + Chart.js"]
  FP -->|"Socket.IO broadcast, không xác thực"| BR
  PH["Điện thoại<br/>POST JPEG / IP Webcam"] --> PB["PhoneFrameBuffer<br/>+ bản sao YOLO thứ hai"]
  PB --> FP
```

### I.2 Điểm mạnh nên kế thừa

- Tư duy **mô-đun hóa detector** + mẫu Facade `FrameProcessor` → sẽ tiến hóa thành pipeline dạng plug-in.
- Ý tưởng **Risk Score** + **cooldown chống spam** → nâng cấp thành mô hình hợp nhất bằng chứng có hiệu chuẩn xác suất.
- **Camera góc rộng thứ hai** (điện thoại, 2 chế độ push/pull) → tổng quát hóa thành đa camera RTSP/ONVIF/WebRTC.
- Bảo mật cơ bản đúng hướng: băm mật khẩu, CSRF cho form, truy vấn tham số hóa (chống SQL injection), SQLite WAL.
- Thuật toán MAR (độ mở miệng) và solvePnP (góc đầu) cho thấy hiểu biết hình học → sẽ được làm lại đúng chuẩn (Phần V).
- Xuất CSV (UTF-8 BOM) / PDF có font tiếng Việt; giao diện sáng/tối; responsive.
- Tài liệu hóa trong code rất kỹ — thể hiện tinh thần học hỏi tốt.

### I.3 Lỗi chức năng (B1–B20)

> Vị trí ghi theo cấu trúc thư mục v1. Mức: **Nghiêm trọng** > **Cao** > **TB** (trung bình).

| Mã | Mức | Mô tả | Vị trí (v1) | Hệ quả |
|---|---|---|---|---|
| B1 | Nghiêm trọng | Video bằng chứng **không bao giờ được ghi**: `ViolationRecorder.save_clip()` không được gọi ở đâu cả, trong khi `add_frame()` vẫn giữ liên tục 120 khung hình (~83 MB RAM). | `recorder.py:90`, `app.py:287` | Slide nói "ghi bằng chứng tự động" nhưng chỉ có ảnh JPG; tốn RAM vô ích. |
| B2 | Nghiêm trọng | **Không phát hiện được thi hộ**: nhận diện chỉ tìm "người giống nhất trong toàn bộ `face_db`", không so với **thí sinh được gán cho phiên**; cảnh báo `UNKNOWN_FACE` đã bị tắt. | `processor.py:414–432`, `face_recognition.py:122` | A thi thay B (cả hai đều đã đăng ký) vẫn hiện "Xác thực: OK". |
| B3 | Cao | Xóa thí sinh nhưng **cache embedding không bị xóa**: code xóa `representations_vgg_face.pkl`, còn DeepFace bản đang dùng lưu `ds_model_vggface_...pkl`. | `face_recognition.py:214` | Thí sinh đã xóa vẫn có thể được "nhận diện". |
| B4 | Nghiêm trọng | **Bấm "Kết thúc phiên" đặt Risk Score về 0** (`end_session()` dùng giá trị mặc định `0.0`). | `routes/admin.py:226` → `database.py:295` | Mất kết quả quan trọng nhất của phiên thi. |
| B5 | Cao | Sau khi kết thúc phiên, `processor` **vẫn ghi vi phạm vào phiên đã đóng** (chỉ đổi phiên khi có phiên active mới). | `app.py:291–295` | Dữ liệu sai lệch, báo cáo không tin cậy. |
| B6 | TB | 2 biểu đồ trang Quản trị **không bao giờ hiển thị**: `admin.js` không được nạp trong `admin.html`. | `templates/admin.html` | Tính năng "chết". |
| B7 | Cao | `LOOKING_AWAY`, `LIP_MOVEMENT`, `UNKNOWN_FACE` **đã bị tắt cảnh báo** vì nhiều báo động giả; `GAZE_FRAMES` không dùng; trọng số vẫn nằm trong config. | `processor.py:371, 405, 426` | Thực tế chỉ còn 7 loại cảnh báo; 3 năng lực quảng bá không hoạt động. |
| B8 | TB | **Lệch múi giờ 7 tiếng**: CSDL ghi `CURRENT_TIMESTAMP` (UTC) còn tên file/overlay dùng giờ máy (UTC+7); timeline nhóm theo phút UTC. | `database.py:452`, `processor.py:192` | Timeline, báo cáo, đối chiếu ảnh sai giờ. |
| B9 | Cao | **Mỗi tab mở `/video_feed` lại mở camera và chạy pipeline riêng**, nhưng dùng chung `processor` toàn cục. | `app.py:206–330` | 2 tab ⇒ đếm vi phạm gấp đôi, tranh chấp camera, ghi DB trùng. |
| B10 | Cao | Timeout 3 giây **không hủy được tác vụ đang chạy** (`future.cancel()` vô tác dụng với tác vụ đã bắt đầu). | `app.py:276–282` | Tác vụ dồn ứ, nhiều luồng cùng sửa trạng thái ⇒ race condition. |
| B11 | Cao | Mọi ngưỡng tính theo **số khung hình** với giả định 30 FPS, trong khi FPS thực tế trên CPU thấp hơn nhiều. | `config.py:96–121`, `processor.py:435–441` | Độ nhạy thay đổi theo phần cứng; "1 giây" thực tế có thể thành 5–10 giây. |
| B12 | Cao | **Risk Score bão hòa ở 100**: cộng dồn tuyến tính mỗi cảnh báo, chỉ suy giảm ×0,98 mỗi 30 khung hình *khi trạng thái NORMAL*; log cho thấy `risk=100.0` liên tục. | `processor.py:211–216, 269–282`, `stderr.txt` | Chỉ số mất khả năng phân biệt. |
| B13 | Cao | Lớp COCO `book` bắt nhầm **chính đề thi/giấy làm bài**, `laptop` bắt nhầm **máy thi**; class `84` không tồn tại trong YOLO (chỉ 0–79). | `config.py:134–140` | Báo động giả hàng loạt (rất nhiều ảnh `PHONE_CAM_BOOK`). |
| B14 | Cao | `HAND_DETECTED` chiếm **20/42 vi phạm** trong CSDL — bàn tay xuất hiện khi viết bài là hành vi **bình thường**. | `processor.py:376–380` | Tỷ lệ báo động giả rất cao. |
| B15 | Cao | Mô hình nặng bị nạp trùng: YOLO ×2, FaceRecognizer ×2; nạp cả **TensorFlow lẫn PyTorch** ⇒ tràn RAM (code đang "chữa cháy" WinError 1455/MemoryError). | `processor.py:105–112`, `phone_stream.py:65–72`, `routes/admin.py:47`, `app.py:22` | Hay sập, không thể nhân lên nhiều luồng camera. |
| B16 | TB | Máy có **RTX 4050** nhưng môi trường cài **PyTorch bản CPU** (`torch 2.12.0+cpu`) ⇒ toàn bộ AI chạy CPU. | `.venv312` | Lãng phí phần lớn năng lực tính toán sẵn có. |
| B17 | Cao | Thiếu đồng bộ luồng: cờ `_yolo_busy` không khóa; luồng điện thoại gọi `processor.alert()` sửa `state`/`_risk_score` không khóa; luồng cảm xúc sinh thread mới mỗi 5 giây không giới hạn. | `phone_stream.py:178–184, 277`, `emotion.py:77–82` | Race condition, rò rỉ thread. |
| B18 | TB | Góc đầu: mô hình 3D tham chiếu ngược trục Y rồi "vá" bằng ±180°, tiêu cự giả định = chiều rộng ảnh, **không hiệu chuẩn tư thế gốc** từng thí sinh. | `face_mesh.py:37–44, 192–203` | Camera đặt lệch ⇒ `HEAD_TURNED` liên tục (10/42 vi phạm). |
| B19 | TB | Gaze chỉ tính trục ngang, không bù góc đầu ⇒ đo trùng với head pose; không phát hiện được nhìn xuống đùi/gầm bàn. | `gaze.py:68–79` | Tín hiệu yếu, không độc lập. |
| B20 | TB | `requirements.txt` thiếu `flask-wtf`, `reportlab`, `pyopenssl`, `tf-keras`; lệch phiên bản `deepface` (khai 0.0.93, cài 0.0.100); font PDF và `winsound` gắn cứng Windows; API `mediapipe.solutions` đã thuộc diện legacy. | `requirements.txt`, `routes/report.py:43`, `processor.py:261` | Không cài lại được trên máy khác/Linux/Docker. |

### I.4 Lỗ hổng bảo mật & quyền riêng tư (S1–S15)

> Phân loại theo OWASP Top 10 (2021).

| Mã | Mức | Lỗ hổng | Vị trí (v1) | OWASP |
|---|---|---|---|---|
| S1 | Nghiêm trọng | `/video_feed`, `/phone_feed` **không yêu cầu đăng nhập** → bất kỳ ai trong mạng LAN xem trực tiếp camera phòng thi. | `app.py:314, 366` | A01 |
| S2 | Nghiêm trọng | `/face_db/<file>` và `/violations/<file>` **công khai** → ảnh khuôn mặt (sinh trắc học) và ảnh bằng chứng lộ ra ngoài. | `app.py:183–200` | A01, A02 |
| S3 | Cao | `/phone/set_url` không xác thực + miễn CSRF → **SSRF**: buộc server mở kết nối tới URL tùy ý trong mạng nội bộ. | `app.py:388–403`, `phone_stream.py:123–131` | A10 |
| S4 | Cao | `/phone/upload` không xác thực, không giới hạn tần suất → **bơm khung hình giả** để tạo/che giấu vi phạm, hoặc DoS (16 MB/request). | `app.py:347–363` | A01, A04 |
| S5 | Cao | Socket.IO `cors_allowed_origins="*"`, không xác thực khi kết nối, phát sóng cho mọi client → nghe lén sự kiện vi phạm realtime. | `app.py:131–137, 409–417` | A01 |
| S6 | Cao | Tài khoản mặc định `admin/admin123` **in ra log**, **lộ trong HTML** trang đăng nhập (thuộc tính `title`); `SECRET_KEY` mặc định nằm trong code. | `app.py:441`, `login.html`, `config.py:41` | A07, A05 |
| S7 | TB | **Open redirect** qua `/login?next=` (không kiểm tra URL đích). | `auth.py:138–139` | A01 |
| S8 | TB | Không chống dò mật khẩu (rate limit/khóa tài khoản), không 2FA, `remember=True` luôn bật. | `auth.py:116–143` | A07 |
| S9 | TB | Chỉ có 1 vai trò `admin`; bảng `audit_log` tồn tại nhưng `log_audit()` **không bao giờ được gọi** (0 bản ghi). | `database.py:601`, CSDL | A01, A09 |
| S10 | TB | Trả nguyên thông điệp exception cho người dùng. | `routes/admin.py:92, 191` | A05 |
| S11 | TB | Chạy **Werkzeug dev server** (`allow_unsafe_werkzeug=True`), TLS tự ký `adhoc`, server HTTPS thứ hai chạy trên thread phụ. | `app.py:454–484` | A05 |
| S12 | Nghiêm trọng (pháp lý) | Ảnh khuôn mặt lưu JPG **không mã hóa**, không có **đồng ý (consent)**, không có chính sách lưu giữ/xóa. | `face_db/` | A02 + Luật 91/2025/QH15 |
| S13 | Cao | Bằng chứng **không có tính toàn vẹn**: không hash, không chữ ký, không chuỗi lưu giữ (chain of custody) → có thể bị sửa mà không ai biết; thí sinh khiếu nại là "mất trắng". | `violations/` | A08 |
| S14 | TB | Xóa thí sinh/phiên **không xóa file ảnh** → dữ liệu mồ côi tồn tại vô thời hạn. | `database.py:247–266, 309–315` | A04 |
| S15 | TB | Chèn `innerHTML` từ dữ liệu sự kiện → nguy cơ XSS. | `static/js/dashboard.js:250–255, 331–333` | A03 |

### I.5 Hạn chế kiến trúc (A1–A8)

| Mã | Hạn chế | Tác động |
|---|---|---|
| A1 | Một `processor` toàn cục: 1 camera chính, 1 thí sinh, 1 phiên "active" cho cả hệ thống (`get_active_session()` lấy phiên mới nhất). | Không thể dùng cho phòng thi 24–40 người hay nhiều phòng. |
| A2 | Không có mô hình nghiệp vụ: Kỳ thi, Ca thi, Phòng, Ghế, Giám thị, Mã đề, Lịch thi. | Không khớp quy trình thi thật. |
| A3 | SQLite, mở kết nối mới cho mỗi truy vấn, không index, không công cụ migration, không `ON DELETE CASCADE`, không ràng buộc nghiệp vụ. | Không chịu tải, dữ liệu dễ sai. |
| A4 | Pipeline AI tuần tự đồng bộ; server tự vẽ overlay rồi nén MJPEG cho từng người xem. | Tốn CPU/băng thông, không nhân bản được. |
| A5 | Không ghi hình liên tục. | Không thể xem lại khi tranh chấp. |
| A6 | Không có hàng đợi sự kiện, không cơ chế chịu lỗi. | Mất mạng/mất điện = mất dữ liệu. |
| A7 | Cấu hình gắn cứng trong code (IP `192.168.1.23`, đường dẫn Windows), không có `.env`, không tách môi trường. | Không triển khai được ở nơi khác. |
| A8 | Trộn trách nhiệm: `app.py` vừa chạy vòng lặp camera, vừa định tuyến điện thoại, vừa khởi động server; route chạy SQL trực tiếp. | Khó bảo trì, khó kiểm thử. |

### I.6 Hạn chế về AI & tính khoa học (M1–M9)

| Mã | Hạn chế |
|---|---|
| M1 | Không có bộ dữ liệu đánh giá, không đo Precision/Recall, FAR/FRR, độ trễ, thông lượng. Con số "97,4%" là kết quả benchmark LFW của mô hình VGG-Face gốc, không phải của hệ thống; "~30 FPS" không đạt được khi chạy 5 mô hình trên CPU; "68% sinh viên thừa nhận gian lận" không có nguồn. |
| M2 | Dùng mô hình COCO chung, chưa fine-tune cho phòng thi → không phát hiện được **đồng hồ thông minh, tai nghe siêu nhỏ, kính thông minh, phao giấy nhỏ, điện thoại dưới gầm bàn**. |
| M3 | Không có **liveness/anti-spoofing**: giơ ảnh in hoặc màn hình điện thoại có mặt thí sinh là qua được xác thực. |
| M4 | Không phân tích **âm thanh** (thì thầm, người thứ hai, đọc đề ra ngoài). |
| M5 | Không **tracking**, không **tư thế cơ thể** → không biết *ai* làm gì, không nhận ra quay sang bạn, chuyền tài liệu, tay dưới gầm bàn, rời chỗ. |
| M6 | Dùng **nhận diện cảm xúc** làm tín hiệu gian lận: thiếu cơ sở khoa học; **bị cấm trong môi trường giáo dục tại EU** (EU AI Act, Điều 5(1)(f)); hệ thống giám sát hành vi thí sinh khi thi thuộc nhóm **rủi ro cao** (Phụ lục III) → muốn bán ra quốc tế phải loại bỏ. |
| M7 | Risk Score cộng dồn tuyến tính, không hiệu chuẩn, không giải thích được, không có **con người trong vòng lặp** và **quy trình khiếu nại** → nguy cơ "kết tội oan". |
| M8 | Không hiệu chuẩn theo từng thí sinh/vị trí camera; không có chuẩn bố trí camera (độ phân giải điểm ảnh trên khuôn mặt). |
| M9 | Không đánh giá **công bằng** (sai số theo nhóm: màu da, giới tính, đeo kính, khẩu trang…), không quản lý phiên bản mô hình. |

### I.7 Kỹ thuật phần mềm & vận hành (E1–E8)

| Mã | Hạn chế |
|---|---|
| E1 | 0 test, không CI/CD, không lint/type-check. |
| E2 | Không có Docker/môi trường tái lập; chỉ chạy trên Windows (`run.bat`, `winsound`, font `C:\Windows\Fonts`). |
| E3 | Thư mục dự án **không phải git repo** (bản cục bộ); `yolov8n.pt` (6,5 MB) lặp 2 lần; script thừa (`debug_logo.py`, `embed_logo.py` trỏ tới file không tồn tại); `stderr.txt` (UTF-16) nằm trong mã nguồn. |
| E4 | Template trùng lặp (`dashboard.html` ≈ `dashboard_wide.html`), CSS 43 KB một file, style inline khắp nơi, emoji trong giao diện, hàm JS trùng (`filterTable` ở 2 file). |
| E5 | Chú thích kiểu giáo trình trên từng dòng → tốt khi học, nhưng không phải phong cách mã nguồn chuyên nghiệp (nên chuyển kiến thức sang docstring + tài liệu kiến trúc + ADR). |
| E6 | Không có log có cấu trúc, metrics, cảnh báo vận hành. |
| E7 | API không có phiên bản (`/api/v1`) và tài liệu OpenAPI. |
| E8 | **Cần rà soát repo GitHub công khai**: nếu đã đẩy ảnh khuôn mặt, ảnh vi phạm (ảnh người thật) hoặc file CSDL lên thì đó là rủi ro quyền riêng tư cần xử lý ngay. |

### I.8 Tuyên bố trên slide ↔ thực tế trong mã nguồn

| Tuyên bố | Thực tế |
|---|---|
| "8 AI detectors chạy song song trong ThreadPoolExecutor" | `ThreadPoolExecutor(max_workers=1)`; các detector chạy **tuần tự** trong một hàm. |
| "~30 FPS thời gian thực" | Chưa từng đo; các ngưỡng được viết với giả định 30 FPS. |
| "97,4% độ chính xác" | Số benchmark LFW của VGG-Face (DeepFace), không đo trên hệ thống. |
| "Phát hiện ≥ 7 loại: thì thầm, tráo thí sinh, nhìn ngoài…" | Thì thầm, tráo thí sinh, nhìn lệch đều **đã tắt cảnh báo**. |
| "Ghi bằng chứng tự động" | Chỉ có ảnh JPG; video không bao giờ được ghi. |
| Nêu vấn đề tai nghe Bluetooth, smartwatch | Hệ thống không có cơ chế nào phát hiện các thiết bị này. |
| "Chạy offline trên CPU phổ thông, chi phí 0đ" | Đúng một phần; nạp 2 framework học sâu nên thường xuyên tràn RAM. |

### I.9 Kết luận đánh giá

v1 hoàn thành tốt mục tiêu của một đồ án môn học. Tuy nhiên, để đặt vào phòng thi thật, cần **xây lại kiến trúc thay vì vá**, vì các vấn đề nằm ở thiết kế nền: singleton toàn cục, chỉ 1 thí sinh, không có mô hình nghiệp vụ, không bảo mật theo thiết kế, không đo lường. Mã v1 sẽ được **lưu trữ nguyên trạng** (tag `v1.0-legacy`) để đối chiếu, làm mốc so sánh "trước/sau" trong báo cáo đánh giá và hồ sơ CV.

---

## Phần II — Tầm nhìn sản phẩm & nguyên tắc thiết kế

### II.1 Định vị

> **ARGUS** là nền tảng liêm chính thi cử **đa lớp**, xử lý **tại biên** ngay trong phòng thi, kết hợp **thị giác máy tính – âm thanh – cảm biến vô tuyến – dữ liệu bài làm** để **phát hiện → ghi bằng chứng toàn vẹn → hỗ trợ con người xử lý** vi phạm quy chế thi, tuân thủ pháp luật Việt Nam về dữ liệu cá nhân.

### II.2 Khách hàng mục tiêu

| Nhóm khách hàng | Nỗi đau | Chế độ | Giá trị ARGUS mang lại |
|---|---|---|---|
| Trường ĐH/CĐ (thi kết thúc học phần) | 1 giám thị phải bao quát 30–40 thí sinh; tranh chấp vì thiếu bằng chứng | Hall + CBT | "Giám thị số", hàng đợi cảnh báo ưu tiên, biên bản tự động |
| Sở GD&ĐT, điểm thi THPT | Nhiều phòng; camera đã lắp nhưng chỉ ghi hình thụ động | Hall (tận dụng camera sẵn có qua RTSP/ONVIF) | Biến camera thụ động thành giám sát chủ động |
| Trung tâm sát hạch, thi tin học/ngoại ngữ, thi tuyển công chức trên máy tính | Thi hộ, thiết bị thu phát | CBT Lab | Xác thực danh tính + khóa máy thi + camera |
| Doanh nghiệp tuyển dụng, đào tạo nội bộ | Bài đánh giá trực tuyến dễ gian lận | Remote | Giám sát từ xa + phân tích sau thi |

### II.3 Ba chế độ vận hành

| | **Hall** (phòng thi giấy) | **CBT Lab** (phòng máy) | **Remote** (từ xa) |
|---|---|---|---|
| Nguồn dữ liệu | 2–4 camera IP/phòng, micro, cảm biến RF | Webcam từng máy + camera phòng + telemetry máy thi | Webcam + micro + màn hình + camera điện thoại thứ hai |
| Đơn vị phân tích | Nhiều người trong một khung hình, gán theo ghế | 1 người/luồng + toàn cảnh phòng | 1 người/luồng |
| Trọng tâm AI | Tư thế cơ thể, vật thể, tương tác giữa các ghế, rời chỗ | Danh tính, ánh nhìn, vật thể, hành vi trên máy | Danh tính, người thứ hai, giọng nói, môi trường xung quanh |
| Phía thí sinh | Không cài gì (chỉ check-in ở kiosk) | Exam Client khóa máy | Exam Client hoặc trình duyệt |

### II.4 Tám nguyên tắc thiết kế

| # | Nguyên tắc | Ý nghĩa cụ thể |
|---|---|---|
| P1 | **Phòng thủ nhiều lớp** | Không phụ thuộc một cảm biến; các lớp độc lập bù điểm mù cho nhau. |
| P2 | **Con người quyết định** | AI chỉ *đề xuất* (cảnh báo, xếp ưu tiên, gom bằng chứng); giám thị/hội đồng *kết luận*. Không có chế tài tự động. |
| P3 | **Bằng chứng trước tiên** | Mọi cảnh báo đi kèm clip/ảnh/tín hiệu gốc, băm SHA-256, chuỗi lưu giữ, kiểm chứng độc lập được. |
| P4 | **Riêng tư & bảo mật từ thiết kế** | Thu tối thiểu, mã hóa mặc định, phân quyền theo phạm vi + khung giờ, xóa đúng hạn. |
| P5 | **Ưu tiên biên, chịu được mất mạng** | Mất kết nối máy chủ, phòng thi vẫn giám sát và ghi hình; đồng bộ lại khi có mạng. |
| P6 | **Đo lường được** | Mọi tuyên bố về độ chính xác/hiệu năng tái lập được bằng một lệnh. |
| P7 | **Độc lập mô hình, ý thức license** | Đổi mô hình bằng cấu hình; mỗi mô hình có model card và license rõ ràng. |
| P8 | **Công bằng & minh bạch** | Đo sai số theo nhóm người dùng; thí sinh được biết hệ thống giám sát gì và cách khiếu nại. |

### II.5 Mô hình phòng thủ nhiều lớp (Defense-in-depth)

| Lớp | Thời điểm | Mục tiêu | Công nghệ chính | Hành vi bị chặn |
|---|---|---|---|---|
| L0 Danh tính | Trước giờ thi | Đúng người, đúng ghế | Khuôn mặt 1:1 + liveness; (tùy chọn) chip CCCD qua NFC | Thi hộ |
| L1 Sắp xếp phòng thi | Trước giờ thi | Giảm cơ hội chép | Tối ưu xếp chỗ + phân bổ mã đề (CP-SAT) | Nhìn bài, trao đổi |
| L2 Thị giác máy tính | Trong giờ | Phát hiện hành vi & vật thể | Detector chuyên biệt, pose, tracking, góc đầu/ánh nhìn | Điện thoại, phao, quay ngang, chuyền bài, rời chỗ |
| L3 Âm thanh | Trong giờ | Phát hiện trao đổi bằng lời | VAD, phát hiện thì thầm, định hướng nguồn âm | Nhắc bài, đọc đề |
| L4 Vô tuyến | Trước & trong giờ | Phát hiện thiết bị phát sóng | Quét BLE/Wi-Fi (ESP32), đo năng lượng băng di động (SDR) | Tai nghe Bluetooth, smartwatch, điện thoại, camera cúc áo |
| L5 Số (CBT/Remote) | Trong giờ | Khóa môi trường làm bài | Exam Client: kiosk, tiến trình, VM/RDP, đa màn hình, nhịp gõ phím | Tra cứu, AI trả lời hộ, điều khiển từ xa, người khác làm thay |
| L6 Bảo mật nội dung | Trước & sau thi | Truy vết lộ đề | Đảo câu/đáp án, watermark theo thí sinh | Chụp đề gửi ra ngoài |
| L7 Hậu kiểm | Sau thi | Phát hiện thông đồng | Thống kê trùng đáp án (ω-index) + kiểm soát FDR + vị trí ghế | Chép bài, đường dây |
| L8 Quản trị | Xuyên suốt | Xử lý công bằng | Quy trình xem xét, biên bản, khiếu nại, audit | Oan sai, lạm quyền |

Cơ sở định lượng của "triệt để":

```
P(gian lận lọt qua mọi lớp) = Π_i (1 − p_i)        (giả định các lớp độc lập)

Ví dụ hành vi "dùng điện thoại": p = 0,7 (thị giác) · 0,6 (vô tuyến) · 0,5 (âm thanh) · 0,5 (hậu kiểm)
⇒ P(lọt) = 0,3 × 0,4 × 0,5 × 0,5 = 0,03 (3%)   — so với 30% nếu chỉ có lớp thị giác
```

> Thực tế các lớp có tương quan nên P(lọt) thực sẽ cao hơn tích trên; các giá trị `p_i` **phải được đo** ở giai đoạn P4, không giả định.

### II.6 Cam kết trung thực kỹ thuật

Không hệ thống nào chặn được 100% gian lận. ARGUS hướng tới bốn mục tiêu đo được: **(1) răn đe** — thí sinh biết mọi lớp đang hoạt động; **(2) phát hiện với xác suất cao** ở nhiều lớp; **(3) bằng chứng** đủ sức thuyết phục hội đồng; **(4) không oan sai** — mọi kết luận do con người đưa ra, có quyền khiếu nại. Mọi con số trong README, slide và CV phải trích từ báo cáo đánh giá tái lập được.

### II.7 So sánh v1 → v2

| Khía cạnh | v1 | ARGUS v2 |
|---|---|---|
| Quy mô | 1 thí sinh, 1 máy | Nhiều phòng, nhiều điểm thi, nhiều tổ chức |
| Camera | 1 webcam + 1 điện thoại | Không giới hạn: IP RTSP/ONVIF (tận dụng camera sẵn có), webcam, điện thoại WebRTC |
| Cảm biến | Hình ảnh | Hình ảnh + âm thanh + vô tuyến + telemetry máy thi + dữ liệu bài làm |
| AI | COCO chung, ngưỡng theo số khung hình | Detector chuyên biệt, tracking, pose, hiệu chuẩn cá nhân, hợp nhất xác suất |
| Danh tính | Tìm gần đúng trong thư mục ảnh | 1:1 với thí sinh của ghế + liveness + tái xác thực định kỳ |
| Bằng chứng | Ảnh JPG sửa được | Clip trước/sau sự kiện, SHA-256, cây Merkle, chữ ký số, chuỗi lưu giữ |
| Quyết định | Risk Score tự động | AI đề xuất → giám thị xác nhận → hội đồng → khiếu nại |
| Dữ liệu | SQLite, ảnh không mã hóa | PostgreSQL + RLS, mã hóa trường, object storage mã hóa, tự động lưu giữ/xóa |
| Bảo mật | Endpoint công khai | Xác thực mọi nơi, 2FA, RBAC/ABAC theo khung giờ, audit bất biến, mTLS |
| Giao diện | 1 dashboard | Trung tâm điều khiển đa phòng, hàng đợi xử lý, không gian điều tra, PWA giám thị, kiosk, cổng thí sinh |
| Chất lượng | 0 test | CI, ≥ 80% coverage phần lõi, hồi quy AI bằng video, kiểm thử tải & bảo mật |

### II.8 Mô hình kinh doanh (định hướng)

- **On-prem**: license theo phòng/năm + gói thiết bị (edge box, cảm biến) + dịch vụ khảo sát bố trí camera, đào tạo.
- **SaaS**: tính theo lượt thí sinh-bài thi cho chế độ Remote.
- **Khác biệt**: các giải pháp quốc tế (Proctorio, Honorlock, ProctorU/Meazure Learning, Respondus…) chủ yếu phục vụ thi trực tuyến; ARGUS **tập trung phòng thi trực tiếp**, dữ liệu nằm tại chỗ, theo quy chế và biểu mẫu Việt Nam, tận dụng camera có sẵn, chi phí thấp.

---

## Phần III — Kiến trúc mục tiêu

### III.1 Tổng quan hệ thống

```mermaid
flowchart TB
  subgraph EDGE["Phòng thi — Edge (1 node cho mỗi phòng hoặc cụm phòng)"]
    direction LR
    C1["Camera IP RTSP/ONVIF<br/>trước + sau phòng"]
    C2["Webcam máy thi / điện thoại<br/>WebRTC (WHIP)"]
    M1["Micro / mic array"]
    R1["Cảm biến RF<br/>ESP32 BLE·Wi-Fi · SDR"]
    MX1["MediaMTX (edge)"]
    EA["Edge Agent<br/>Ingest · Suy luận · Tracking<br/>Fusion · Recorder · Store-and-forward"]
    C1 --> MX1
    C2 --> MX1
    MX1 --> EA
    M1 --> EA
    R1 --> EA
  end

  subgraph CORE["Core — máy chủ on-prem hoặc cloud"]
    BUS[("NATS JetStream")]
    API["Core API (FastAPI)<br/>modular monolith"]
    RT["Realtime Gateway<br/>WebSocket"]
    WK["Workers<br/>báo cáo · tối ưu · phân tích · dọn dữ liệu"]
    PG[("PostgreSQL 16<br/>RLS · mã hóa trường")]
    KV[("Valkey<br/>cache · rate limit")]
    S3[("Object storage S3<br/>bằng chứng mã hóa")]
    MX2["MediaMTX (core)<br/>WebRTC xem trực tiếp"]
    OBS["Prometheus · Grafana · Loki"]
  end

  subgraph USERS["Ứng dụng người dùng"]
    WEB["Web Console (Next.js)"]
    PWA["Proctor PWA"]
    KIOSK["Kiosk check-in"]
    EXC["Exam Client (Tauri)"]
  end

  EA -->|"sự kiện · mTLS"| BUS
  EA -->|"clip + SHA-256"| S3
  MX1 -->|"relay video"| MX2
  BUS --> API
  BUS --> RT
  BUS --> WK
  API --> PG
  API --> KV
  API --> S3
  WK --> PG
  WK --> S3
  RT --> WEB
  RT --> PWA
  WEB --> API
  PWA --> API
  KIOSK --> API
  EXC -->|"telemetry"| API
  EXC -->|"WebRTC"| MX1
  MX2 --> WEB
  EA -.->|"metrics"| OBS
  API -.->|"metrics · traces"| OBS
```

### III.2 Các quyết định kiến trúc (ADR)

> Mỗi dòng sẽ thành một file `docs/adr/NNN-*.md` đầy đủ (bối cảnh, phương án, hệ quả) ở giai đoạn P0.

| ADR | Quyết định | Phương án đã cân nhắc | Lý do chọn |
|---|---|---|---|
| 001 | **Core là modular monolith** | Microservices | Triển khai on-prem đơn giản (1 máy chủ), giao dịch nhất quán, đội nhỏ; ranh giới module rõ ràng để tách sau nếu cần. |
| 002 | **Tách Edge Agent** chạy cạnh camera | Xử lý tập trung tại máy chủ | Video tốn băng thông, cần độ trễ thấp, phòng thi phải chạy được khi mất mạng, dữ liệu thô không rời phòng. |
| 003 | **FastAPI** thay Flask | Django, giữ Flask | Async gốc, WebSocket tốt, OpenAPI tự sinh, Pydantic v2 kiểm tra dữ liệu chặt chẽ. |
| 004 | **PostgreSQL 16** thay SQLite | MySQL, MongoDB | RLS đa tổ chức, ràng buộc loại trừ (EXCLUDE) cho lịch, partition, JSONB, độ tin cậy cao. |
| 005 | **ONNX Runtime/TensorRT** là runtime suy luận duy nhất | Giữ TF + PyTorch + DeepFace | Giảm RAM nhiều lần, một mô hình chạy được CPU/GPU/Jetson, đổi mô hình không cần đổi code. |
| 006 | **WebRTC qua MediaMTX**, overlay vẽ ở trình duyệt | MJPEG vẽ ở server | Một nguồn → nhiều người xem, độ trễ dưới 1 giây, server không tốn CPU vẽ và nén lại. |
| 007 | **NATS JetStream** làm event bus edge↔core | Redis Streams, Kafka, MQTT | Nhẹ, có leaf node + store-and-forward cho edge, Apache-2.0; Kafka quá nặng cho on-prem trường học. |
| 008 | **Object storage chuẩn S3** cho bằng chứng/video | Lưu file thẳng trên đĩa | Mã hóa phía server, URL ký có hạn, quản lý vòng đời tự động; đánh giá SeaweedFS (Apache-2.0) hoặc MinIO (AGPL-3.0) khi khởi tạo. |
| 009 | **Next.js + TypeScript + shadcn/ui + Tailwind** | Giữ Jinja, Vue | Hệ sinh thái lớn, component hiện đại, SSR cho landing page, giá trị cao trên CV. |
| 010 | **OR-Tools CP-SAT** cho xếp chỗ/phân công | Heuristic tự viết, MILP | Bộ giải ràng buộc mạnh, miễn phí (Apache-2.0), giải thích được khi bài toán vô nghiệm. |
| 011 | **Valkey** cho cache/rate limit | Redis | Bản fork BSD-3 của Redis, tránh rủi ro license khi phân phối on-prem. |
| 012 | **Chiến lược license mô hình** (Phần V.7) | — | Bản mã nguồn mở dùng AGPL hợp lệ; bản thương mại đổi sang mô hình Apache-2.0 hoặc mua license. |

### III.3 Công nghệ theo tầng

> Phiên bản cụ thể được chốt khi khởi tạo (P0) và khóa bằng lockfile (`uv.lock`, `pnpm-lock.yaml`).

| Tầng | Công nghệ |
|---|---|
| Ngôn ngữ | Python 3.12 (backend, AI), TypeScript (frontend), Rust (Exam Client – Tauri), C++ (firmware ESP32) |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0 async + asyncpg, Alembic, structlog, OpenTelemetry |
| Tác vụ nền | Worker riêng tiêu thụ NATS: báo cáo, tối ưu, phân tích, dọn dữ liệu |
| Dữ liệu | PostgreSQL 16, Valkey, object storage chuẩn S3 |
| Media | MediaMTX (RTSP/WebRTC/WHIP), FFmpeg/PyAV; GStreamer (tùy chọn trên Jetson) |
| AI runtime | ONNX Runtime (CUDA / DirectML / CPU), TensorRT (Jetson), OpenVINO (Intel, tùy chọn) |
| Mô hình | Detector (YOLO26/YOLO11 hoặc RT-DETR/D-FINE), RTMPose/YOLO-pose, MediaPipe Face Landmarker, embedding khuôn mặt, MiniFASNet, ByteTrack, Silero VAD |
| Huấn luyện | PyTorch (CUDA), Ultralytics, SAHI, MLflow, DVC, CVAT/Label Studio |
| Tối ưu & toán | OR-Tools CP-SAT, SciPy (thuật toán Hungarian, thống kê), NumPy |
| Frontend | Next.js (App Router), React, TypeScript strict, Tailwind CSS, shadcn/ui, TanStack Query, Zustand, react-hook-form + zod, next-intl, GSAP, ECharts/visx, React Three Fiber |
| Ứng dụng khác | PWA (giám thị), Kiosk (web trên tablet), Tauri 2 (Exam Client) |
| Hạ tầng | Docker, Docker Compose, Caddy (reverse proxy + TLS tự động), step-ca (CA nội bộ cho mTLS); Kubernetes/Helm chỉ khi lên SaaS |
| Quan sát | Prometheus, Grafana, Loki, OpenTelemetry Collector |
| Chất lượng | uv, ruff, mypy, pytest, Hypothesis, Testcontainers, Schemathesis, Vitest, Playwright, k6/Locust, Bandit, Semgrep, pip-audit, gitleaks, Trivy |

### III.4 Cấu trúc monorepo

```
argus/
├── apps/
│   ├── api/              # Core: FastAPI modular monolith
│   ├── worker/           # Tác vụ nền: báo cáo, tối ưu, phân tích, dọn dữ liệu
│   ├── edge-agent/       # Tại phòng thi: ingest, AI, fusion, recorder, uplink
│   ├── web/              # Next.js: console + landing + cổng thí sinh + PWA + kiosk
│   ├── exam-client/      # Tauri: ứng dụng thi khóa máy (P5)
│   └── rf-sensor/        # Firmware ESP32 quét BLE/Wi-Fi (P5)
├── packages/
│   ├── vision-core/      # Thư viện Python: nguồn video, detector, tracker, tín hiệu, fusion
│   ├── optimizer/        # Xếp chỗ, phân bổ mã đề, phân công giám thị (CP-SAT)
│   ├── analytics/        # Phân tích thông đồng, thống kê
│   ├── contracts/        # Lược đồ sự kiện/API dùng chung (JSON Schema → Pydantic + TypeScript)
│   └── ui/               # Design system (token, component)
├── ml/
│   ├── data/             # Chỉ metadata/con trỏ DVC — KHÔNG commit ảnh/video người thật
│   ├── training/         # Cấu hình huấn luyện, notebook
│   ├── evaluation/       # Bộ đánh giá tái lập: `just eval`
│   └── export/           # Xuất ONNX/TensorRT + kiểm tra sai lệch số học
├── infra/                # compose/, docker/, caddy/, step-ca/, observability/
├── docs/                 # tài liệu này, architecture/, adr/, compliance/, model-cards/, runbooks/, user-guides/
├── tests/                # e2e (Playwright), tải (k6), video hồi quy
├── legacy/v1/            # Mã v1 lưu trữ nguyên trạng
└── .github/workflows/
```

### III.5 Core — modular monolith

| Module | Trách nhiệm | Thực thể chính |
|---|---|---|
| `identity` | Đăng nhập, 2FA, phiên, vai trò, chính sách truy cập | User, Role, Grant, MfaFactor, RefreshToken |
| `org` | Tổ chức, điểm thi, phòng, sơ đồ ghế, thiết bị | Organization, Site, Room, Seat, Device, EdgeNode |
| `candidates` | Hồ sơ thí sinh, đồng ý, sinh trắc học, hỗ trợ đặc biệt | Candidate, Consent, FaceTemplate, Accommodation |
| `exams` | Kỳ thi, ca thi, mã đề, xếp phòng/chỗ, phân công | Exam, ExamSession, Variant, RoomAllocation, SeatAssignment, ProctorAssignment |
| `checkin` | Xác thực danh tính tại cửa phòng | CheckIn, VerificationAttempt |
| `proctoring` | Nhận sự kiện từ edge, trạng thái realtime, chính sách giám sát | Signal, DetectionEvent, PolicyProfile, PermittedAbsence |
| `incidents` | Vụ việc, xem xét, chuyển cấp, khiếu nại, biên bản | Incident, Review, Appeal, Minutes |
| `evidence` | Lưu trữ, toàn vẹn, niêm phong, xuất gói bằng chứng | Evidence, Seal, CustodyLog |
| `analytics` | Thông đồng, báo cáo liêm chính, thống kê | ResponseSheet, CollusionFinding, IntegrityReport |
| `audit` | Nhật ký bất biến, xác minh toàn vẹn | AuditRecord, DailyRoot |
| `notifications` | Email, thông báo đẩy (PWA), webhook | Notification, Subscription, Webhook |
| `ml_registry` | Phiên bản mô hình, cấu hình detector | ModelVersion, DetectorConfig |

Phân lớp bên trong mỗi module (quy tắc phụ thuộc chỉ hướng vào trong):

```
interfaces      router FastAPI, schema Pydantic, WebSocket handler
    ↓
application     use case, giao dịch, kiểm tra quyền, phát domain event
    ↓
domain          thực thể, value object, máy trạng thái, quy tắc nghiệp vụ — KHÔNG phụ thuộc framework
    ↑ (được hiện thực bởi)
infrastructure  repository SQLAlchemy, S3, NATS, mã hóa, email
```

- Module chỉ giao tiếp qua application service hoặc domain event, **không đọc bảng của module khác**.
- Domain event ghi vào bảng **outbox trong cùng giao dịch** → relay đẩy sang NATS (at-least-once) → bên nhận **idempotent** theo `event_id` (UUIDv7). Không bao giờ có chuyện "đã lưu DB nhưng mất sự kiện" hoặc ngược lại.

### III.6 Edge Agent — pipeline xử lý tại phòng thi

```mermaid
flowchart LR
  IN["Ingest<br/>RTSP · WebRTC · USB · file replay<br/>giải mã phần cứng"] --> FB["Frame Bus<br/>ring buffer shared memory<br/>timestamp đơn điệu"]
  FB --> CH["Camera Health<br/>che · mờ · đóng băng · dịch chuyển"]
  FB --> SC["Adaptive Scheduler<br/>motion gating · water-filling"]
  SC --> INF["Inference Workers<br/>ONNX Runtime / TensorRT<br/>detector · pose · face · embedding · liveness<br/>batch động"]
  INF --> TR["Tracking (ByteTrack)<br/>+ gán ghế (homography + Hungarian)"]
  TR --> FE["Trích đặc trưng<br/>góc đầu · ánh nhìn · vùng tay · vật trên tay · hiện diện"]
  AU["Âm thanh<br/>VAD · thì thầm · hướng nguồn"] --> SIG
  RFS["Vô tuyến<br/>BLE/Wi-Fi · định vị RSSI"] --> SIG
  FE --> SIG["Lớp tín hiệu<br/>máy trạng thái theo giây · hysteresis"]
  SIG --> FU["Fusion Engine<br/>log-odds suy giảm theo thời gian"]
  FU --> IB["Incident Builder<br/>gộp · ưu tiên · chống bão cảnh báo"]
  FB --> REC["Recorder<br/>segment H.264 2s · ring buffer<br/>ghi liên tục bitrate thấp"]
  IB --> EV["Evidence Clipper<br/>pre/post-roll · SHA-256"]
  REC --> EV
  IB --> UP["Uplink<br/>NATS JetStream store-and-forward"]
  EV --> UP
```

**Mô hình tiến trình** (tiến trình thay cho thread để tránh GIL và cô lập lỗi — một camera hỏng không kéo sập cả phòng):

| Tiến trình | Số lượng | Nhiệm vụ |
|---|---|---|
| `ingest` | 1 / camera | Giải mã (NVDEC/Quick Sync khi có), ghi khung vào ring buffer, gắn timestamp |
| `infer` | 1 / GPU | Gom batch động từ nhiều camera, chạy mô hình, trả kết quả theo khung |
| `analytics` | 1 / phòng | Tracking, gán ghế, đặc trưng, tín hiệu, fusion, tạo vụ việc |
| `recorder` | 1 / camera | FFmpeg segment muxer, ring buffer trên đĩa, cắt clip |
| `uplink` | 1 | Đẩy sự kiện/clip, nhận cấu hình & chính sách, heartbeat |
| `supervisor` | 1 | Watchdog, tự khởi động lại, chuyển chế độ "degraded" (ví dụ mất GPU → CPU, giảm FPS) và báo về Core |

### III.7 Đường dữ liệu realtime & ngân sách độ trễ

| Chặng | Ngân sách (p95) |
|---|---|
| Camera → giải mã | ≤ 80 ms |
| Hàng đợi + lập lịch | ≤ 100 ms |
| Suy luận (batch) | ≤ 120 ms |
| Tracking + đặc trưng + tín hiệu | ≤ 30 ms |
| **Thời gian xác nhận hành vi** (hysteresis — cố ý để giảm báo động giả) | 0,5–3 s tùy hành vi |
| Uplink → Realtime Gateway → giao diện | ≤ 300 ms |
| **Tổng** | **≤ 2 s** với hành vi tức thời (điện thoại trên tay) · **≤ 5 s** với hành vi cần kéo dài (quay ngang, rời chỗ) |

Xem trực tiếp: video đi WebRTC qua MediaMTX; khung bao/nhãn/màu rủi ro được gửi dưới dạng **metadata** qua WebSocket và vẽ trên `<canvas>` phủ lên video, đồng bộ theo timestamp (sai lệch mục tiêu ≤ 100 ms).

### III.8 Mô hình triển khai

| Mô hình | Thành phần | Dùng khi |
|---|---|---|
| **Demo/Dev** | 1 laptop (RTX 4050): Docker Compose toàn bộ Core + 1 Edge Agent; webcam + 1–2 điện thoại làm camera phòng | Phát triển, bảo vệ đồ án, quay video demo |
| **On-prem trường học** | 1 máy chủ Core (CPU, ≥ 32 GB RAM, SSD) + mỗi phòng hoặc cụm 2–4 phòng 1 Edge (PC có GPU hoặc Jetson Orin) + camera/cảm biến | Triển khai thật — dữ liệu không rời trường |
| **Cloud SaaS** (sau này) | Core trên Kubernetes đa tổ chức (dữ liệu đặt tại Việt Nam); Edge tại khách hàng, hoặc xử lý trên cloud cho chế độ Remote | Thương mại hóa diện rộng |

---

## Phần IV — Thiết kế dữ liệu & lưu trữ thông tin mật

### IV.1 Mô hình thực thể (ERD rút gọn)

```mermaid
erDiagram
  ORGANIZATION ||--o{ SITE : "có"
  SITE ||--o{ ROOM : "có"
  SITE ||--o{ EDGE_NODE : "có"
  ROOM ||--o{ SEAT : "có"
  ROOM ||--o{ DEVICE : "lắp"
  ORGANIZATION ||--o{ APP_USER : "có"
  APP_USER ||--o{ ROLE_GRANT : "được cấp"
  ORGANIZATION ||--o{ CANDIDATE : "quản lý"
  CANDIDATE ||--o{ CONSENT : "ký"
  CANDIDATE ||--o{ FACE_TEMPLATE : "đăng ký"
  ORGANIZATION ||--o{ EXAM : "tổ chức"
  EXAM ||--o{ EXAM_SESSION : "gồm ca"
  EXAM ||--o{ VARIANT : "có mã đề"
  EXAM_SESSION ||--o{ ROOM_ALLOCATION : "dùng phòng"
  ROOM ||--o{ ROOM_ALLOCATION : "được xếp"
  ROOM_ALLOCATION ||--o{ SEAT_ASSIGNMENT : "xếp chỗ"
  CANDIDATE ||--o{ SEAT_ASSIGNMENT : "ngồi"
  SEAT ||--o{ SEAT_ASSIGNMENT : "được dùng"
  VARIANT ||--o{ SEAT_ASSIGNMENT : "phát đề"
  ROOM_ALLOCATION ||--o{ PROCTOR_ASSIGNMENT : "phân công"
  APP_USER ||--o{ PROCTOR_ASSIGNMENT : "coi thi"
  SEAT_ASSIGNMENT ||--o{ CHECK_IN : "xác thực"
  ROOM_ALLOCATION ||--o{ INCIDENT : "phát sinh"
  CANDIDATE ||--o{ INCIDENT : "liên quan"
  INCIDENT ||--o{ DETECTION_EVENT : "gom"
  INCIDENT ||--o{ EVIDENCE : "kèm"
  INCIDENT ||--o{ REVIEW : "được xem xét"
  INCIDENT ||--o{ APPEAL : "bị khiếu nại"
  EXAM_SESSION ||--o{ SEAL : "niêm phong"
  EXAM_SESSION ||--o{ INTEGRITY_REPORT : "tổng kết"
  EXAM ||--o{ RESPONSE_SHEET : "bài làm"
  EXAM ||--o{ COLLUSION_FINDING : "hậu kiểm"
```

### IV.2 Danh mục bảng chính

| Module | Bảng | Cột / ràng buộc đáng chú ý |
|---|---|---|
| identity | `app_user`, `role`, `role_grant`, `mfa_factor`, `refresh_token`, `login_attempt` | `password_hash` (Argon2id); `role_grant(scope_type, scope_id, valid_during tstzrange)` → quyền theo phạm vi **và khung giờ**; `refresh_token(family_id, revoked_at)` để phát hiện tái sử dụng |
| org | `organization`, `site`, `room`, `seat`, `device`, `edge_node`, `camera_calibration` | `room.layout jsonb` (lưới ghế, lối đi); `seat(row, col, x, y, orientation_deg)`; `camera_calibration(homography 3×3, extrinsics, version)`; `device.credentials_enc` |
| candidates | `candidate`, `consent`, `face_template`, `accommodation` | PII mã hóa: `full_name_enc`, `dob_enc`, `national_id_enc` + `national_id_bidx` (blind index); `face_template(embedding_enc, model_version, quality, liveness_score)`; `consent(purpose, text_version, granted_at, withdrawn_at, text_hash)` |
| exams | `exam`, `exam_session`, `variant`, `room_allocation`, `seat_assignment`, `proctor_assignment`, `policy_profile` | `exam_session(status, time_window tstzrange)`; `seat_assignment` duy nhất theo (ca, ghế) và (ca, thí sinh); `policy_profile(version, rules jsonb)` bất biến theo phiên bản |
| checkin | `check_in`, `verification_attempt` | `match_score`, `liveness_score`, `decision`, `operator_id`, `fallback_reason` (khi phải xác thực thủ công) |
| proctoring | `detection_event` (partition theo tháng), `signal_minute`, `permitted_absence` | `event_id uuid` khóa chính (idempotent), `behavior`, `confidence`, `log_lr`, `ts_range`, `model_versions jsonb` |
| incidents | `incident`, `incident_event`, `review`, `appeal`, `minutes` | `incident(status, severity, priority, p_cheat, explanation jsonb)`; `review(decision, reason_code, notes, reviewer_id)` |
| evidence | `evidence`, `seal`, `custody_log` | `evidence(storage_key, sha256, size, mime, captured_range, camera_id)`; `seal(session_id, merkle_root, signature, signed_at, tsa_token)`; `custody_log` ghi mọi lần xem/tải |
| analytics | `response_sheet`, `collusion_finding`, `integrity_report` | `response_sheet(answers_canonical)`; `collusion_finding(candidate_a, candidate_b, omega, p_value, q_value, seat_distance)` |
| audit | `audit_record`, `audit_daily_root` | Chỉ INSERT; `prev_hash`, `hash`; trigger chặn UPDATE/DELETE |
| platform | `outbox`, `idempotency_key`, `retention_policy`, `deletion_certificate`, `model_version` | Hạ tầng cho độ tin cậy & tuân thủ |

### IV.3 Ràng buộc nghiệp vụ ngay tại tầng CSDL

Nguyên tắc: quy tắc quan trọng được bảo vệ **hai lớp** — trong service (thông báo lỗi thân thiện) **và** trong CSDL (không thể bị vượt qua kể cả khi có lỗi code).

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- (1) Một giám thị không thể coi 2 ca chồng lấn thời gian
ALTER TABLE proctor_assignment
  ADD CONSTRAINT proctor_no_overlap
  EXCLUDE USING gist (user_id WITH =, time_window WITH &&);

-- (2) Một thí sinh không thể có mặt ở 2 ca chồng lấn thời gian
ALTER TABLE seat_assignment
  ADD CONSTRAINT candidate_no_overlap
  EXCLUDE USING gist (candidate_id WITH =, time_window WITH &&);

-- (3) Một phòng không thể được xếp cho 2 ca chồng lấn thời gian
ALTER TABLE room_allocation
  ADD CONSTRAINT room_no_overlap
  EXCLUDE USING gist (room_id WITH =, time_window WITH &&);

-- (4) Một ghế – một thí sinh, một thí sinh – một ghế trong mỗi ca
ALTER TABLE seat_assignment ADD CONSTRAINT seat_once      UNIQUE (session_id, seat_id);
ALTER TABLE seat_assignment ADD CONSTRAINT candidate_once UNIQUE (session_id, candidate_id);

-- (5) Miền giá trị
ALTER TABLE detection_event ADD CONSTRAINT confidence_range CHECK (confidence BETWEEN 0 AND 1);
ALTER TABLE exam_session    ADD CONSTRAINT window_valid     CHECK (lower(time_window) < upper(time_window));

-- (6) Cách ly đa tổ chức bằng Row-Level Security (áp dụng cho mọi bảng nghiệp vụ)
ALTER TABLE incident ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON incident
  USING (org_id = current_setting('app.org_id')::uuid);
```

- `time_window` được sao xuống các bảng phân công (đồng bộ bằng trigger) để ràng buộc `EXCLUDE` hoạt động trên cùng một bảng.
- Chuyển trạng thái ca thi/vụ việc chỉ theo máy trạng thái (Phần VI.3); trigger từ chối chuyển trạng thái không hợp lệ.
- Edge chỉ được ghi sự kiện cho ca thi đang `IN_PROGRESS` tại đúng phòng nó được cấp phép → khắc phục B5.
- Không xóa cứng dữ liệu nghiệp vụ; xóa đi theo quy trình lưu giữ (IV.7).

### IV.4 Phân loại & mã hóa dữ liệu mật

| Cấp | Dữ liệu | Biện pháp |
|---|---|---|
| **C4 – Tối mật** | Embedding & ảnh khuôn mặt, số CCCD, ngày sinh, âm thanh gốc | Mã hóa trường AES-256-GCM (envelope); chỉ giải mã trong use case có mục đích; ghi log mọi lần giải mã; không bao giờ trả ra API ở dạng thô |
| **C3 – Mật** | Video/ảnh bằng chứng, kết luận vi phạm, đề thi, đáp án | Object storage mã hóa phía server; URL ký hết hạn sau 5 phút; watermark tên người xem khi hiển thị; nhật ký truy cập |
| **C2 – Nội bộ** | Lịch thi, phân công, cấu hình, thống kê tổng hợp | Phân quyền RBAC/ABAC |
| **C1 – Công khai** | Tài liệu sản phẩm, landing page | — |

Mã hóa phong bì (envelope encryption):

```
KEK (Key Encryption Key)   nằm NGOÀI CSDL: biến môi trường / Vault / KMS; xoay vòng hằng năm
 └─ DEK (Data Encryption Key)   1 khóa / tổ chức / lớp dữ liệu, lưu dạng đã bọc bởi KEK
     └─ ciphertext = AES-256-GCM(DEK, plaintext, nonce 96-bit, AAD = bảng|cột|id_hàng)
```

- **AAD** gắn bản mã với đúng hàng/cột → chép bản mã sang hàng khác sẽ giải mã thất bại.
- **Blind index** để tìm kiếm mà không giải mã: `national_id_bidx = HMAC-SHA256(K_bidx, chuẩn_hóa(số CCCD))`.
- **Crypto-shredding**: xóa DEK của một lớp dữ liệu ⇒ mọi bản sao (kể cả trong backup) không thể giải mã — cách xóa triệt để đúng nghĩa.
- Embedding khuôn mặt (512 chiều, float16 ≈ 1 KB) được mã hóa; ảnh đăng ký gốc chỉ lưu nếu chính sách cho phép (mặc định: ảnh thu nhỏ đã mã hóa, phục vụ đối chiếu thủ công).

### IV.5 Nhật ký kiểm toán bất biến (tamper-evident)

```
h_0 = SHA-256("ARGUS-GENESIS" ‖ org_id)
h_i = SHA-256(h_{i−1} ‖ canonical_json(record_i))     record: người thực hiện, hành động, đối tượng, trước/sau, IP, thời điểm
Root_ngày = MerkleRoot(mọi h_i trong ngày)  → ký Ed25519 bằng khóa hệ thống
            (tùy chọn) đóng dấu thời gian RFC 3161 bởi bên thứ ba
```

- Bảng chỉ cho INSERT (thu hồi quyền UPDATE/DELETE + trigger chặn).
- Chức năng **"Xác minh toàn vẹn"** (API + giao diện): tính lại chuỗi, so với root đã ký → chỉ ra chính xác bản ghi bị sửa nếu có.
- Ghi nhận bắt buộc: đăng nhập, xem video trực tiếp, xem/tải bằng chứng, giải mã dữ liệu C4, quyết định vụ việc, thay đổi chính sách/ngưỡng, xuất dữ liệu, thay đổi quyền.

### IV.6 Dữ liệu theo thời gian

- Tín hiệu từng giây **ở lại Edge** (giữ ≤ 24 giờ để gỡ lỗi), không đẩy về Core.
- Core lưu `detection_event` (khi trạng thái hành vi thay đổi) + `signal_minute` (tổng hợp theo phút/thí sinh) → giảm lượng ghi hàng trăm lần.
- `detection_event` partition theo tháng, chỉ mục BRIN theo thời gian + B-tree `(session_id, candidate_id, ts)`.
- Mọi thời điểm lưu kiểu `timestamptz` (UTC), hiển thị theo `Asia/Ho_Chi_Minh` → khắc phục B8.

### IV.7 Lưu giữ & xóa dữ liệu (cấu hình được theo tổ chức)

| Loại dữ liệu | Mặc định đề xuất | Cơ chế |
|---|---|---|
| Video ghi liên tục | Xóa khi hết hạn khiếu nại của ca thi (vd 30 ngày) | Job vòng đời object storage |
| Bằng chứng vụ việc bị bác bỏ | Xóa khi hết hạn khiếu nại | Job + chứng nhận xóa |
| Bằng chứng vụ việc đã xác nhận | Theo quy định lưu hồ sơ thi của đơn vị | Lưu trữ lạnh, mã hóa |
| Embedding khuôn mặt | Đến khi kết thúc khóa học hoặc thí sinh rút đồng ý | Crypto-shredding |
| Âm thanh | Không lưu thô; chỉ đặc trưng + clip ngắn khi có vụ việc | Như bằng chứng |
| Audit log | ≥ 5 năm (chỉ metadata, không chứa dữ liệu C4) | Lưu trữ lạnh |

Mỗi lần xóa sinh **chứng nhận xóa** (phạm vi, thời điểm, người duyệt, hash danh mục) ghi vào audit.

### IV.8 Migration, sao lưu, khôi phục

- Alembic theo chiến lược **expand → migrate → contract** (không gián đoạn dịch vụ); mỗi migration có test.
- Sao lưu: WAL archiving + bản đầy đủ hằng ngày (pgBackRest); object storage nhân bản sang ổ/vị trí khác; bản sao lưu được mã hóa.
- Mục tiêu on-prem: **RPO ≤ 15 phút, RTO ≤ 1 giờ**; diễn tập khôi phục định kỳ theo runbook.

---

## Phần V — AI Engine v2 (thị giác · âm thanh · vô tuyến · số)

### V.1 Danh mục hành vi vi phạm (taxonomy)

| Mã | Hành vi | Tín hiệu & phương pháp | Chế độ | Mức mặc định |
|---|---|---|---|---|
| V01 | Thi hộ / sai danh tính | Khuôn mặt 1:1 với thí sinh của ghế + liveness lúc check-in; tái xác thực định kỳ và khi quay lại chỗ; (tùy chọn) ảnh chip CCCD | Tất cả | Nghiêm trọng |
| V02 | Vắng mặt / rời chỗ không phép | Mất gán ghế > T giây; đối chiếu "vắng có phép" do giám thị cấp | Tất cả | Cao |
| V03 | Người lạ trong vùng ghế / nhiều khuôn mặt | Số người gắn với một ghế > 1; Remote: > 1 khuôn mặt | Tất cả | Cao |
| V04 | Sử dụng điện thoại | Detector chuyên biệt + liên kết vật–cổ tay (vật trên tay) + xác nhận theo thời gian | Tất cả | Nghiêm trọng |
| V05 | Thiết bị đeo thông minh (đồng hồ, kính) | Detector vật nhỏ trên vùng cắt độ phân giải cao (SAHI) + tín hiệu BLE | Tất cả | Cao |
| V06 | Tai nghe siêu nhỏ / Bluetooth | Khó thấy bằng hình → chủ yếu qua **RF** (BLE, năng lượng băng di động) + hành vi phụ (chạm tai lặp lại) | Hall/CBT | Cao |
| V07 | Tài liệu, phao | Detector "giấy nhỏ/ghi chú" ngoài vùng đề thi cho phép; tay dưới mép bàn kéo dài + cúi nhìn đùi | Tất cả | Cao |
| V08 | Nhìn bài người khác | Góc đầu (hệ tọa độ phòng) hướng về ghế bên > t giây, lặp lại n lần/5 phút, so với baseline cá nhân | Hall/CBT | TB |
| V09 | Trao đổi, thì thầm | VAD/thì thầm + hướng nguồn âm + hai người quay mặt vào nhau + chuyển động môi (CBT/Remote) | Tất cả | Cao |
| V10 | Chuyền tài liệu/vật | Cổ tay hai người cùng ở vùng giữa hai ghế; vật thể di chuyển qua ranh giới ghế | Hall/CBT | Cao |
| V11 | Ra ám hiệu (thử nghiệm) | Cử động tay/ngón lặp lại có chu kỳ (phân tích tần số chuỗi keypoint) | Hall | Thấp (R&D) |
| V12 | Chụp đề đưa ra ngoài | Điện thoại hướng xuống giấy + tư thế chụp; truy vết bằng watermark (lớp L6) | Tất cả | Nghiêm trọng |
| V13 | Gian lận trên máy | Thoát toàn màn hình, chuyển cửa sổ, tiến trình cấm, máy ảo/remote desktop, đa màn hình, dán văn bản lớn | CBT/Remote | Cao |
| V14 | Người khác làm thay trên máy | Nhịp gõ phím/chuột lệch khỏi hồ sơ của thí sinh | CBT/Remote | Cao |
| V15 | Giọng nói thứ hai | Phát hiện đổi người nói (speaker embedding) + VAD | Remote | Cao |
| V16 | Phá hoại/giả mạo camera | Che, làm mờ, xoay camera, khung hình đóng băng, camera ảo, phát lại video | Tất cả | Nghiêm trọng |
| V17 | Thông đồng (hậu kiểm) | Thống kê trùng đáp án + khoảng cách ghế + sự kiện trong giờ | Tất cả | Theo kết quả thống kê |
| V18 | Phát sóng vô tuyến bất thường | Thiết bị BLE/Wi-Fi mới xuất hiện sau khi niêm phong phòng; năng lượng uplink di động | Hall/CBT | Cao |

**Loại bỏ** nhận diện cảm xúc (lý do: M6). **Không còn** dùng "thấy bàn tay" làm vi phạm (B14) — thay bằng *vị trí tay so với mặt bàn* và *vật trên tay*.

### V.2 Các mô-đun nhận thức

**a) Ingest & đồng bộ thời gian.** Nguồn: RTSP/ONVIF (tận dụng camera có sẵn), USB, WebRTC/WHIP (điện thoại, trình duyệt), file (replay để kiểm thử). Giải mã phần cứng khi có. Mọi khung gắn timestamp từ đồng hồ đơn điệu + NTP; đa camera đồng bộ theo thời gian, không theo số khung.

**b) Sức khỏe & chống phá camera (V16).** Che khuất: entropy/độ tương phản giảm đột ngột · mờ: phương sai Laplacian giảm · dịch chuyển: so khớp đặc trưng ORB với ảnh tham chiếu lúc hiệu chuẩn · đóng băng: perceptual hash không đổi > 3 giây · camera ảo/phát lại: kiểm tra định danh thiết bị + phân tích nhiễu cảm biến.

**c) Phát hiện người & vật cấm.** Một detector cho `person` + các lớp chuyên biệt (điện thoại, đồng hồ thông minh, tai nghe, kính thông minh, máy tính bỏ túi, giấy nhỏ/ghi chú, sách, laptop/tablet). Vật nhỏ: suy luận theo ô cắt (SAHI) **chỉ trên vùng ghế đang có chuyển động hoặc rủi ro cao** để tiết kiệm tính toán. Danh sách vật "được phép" (đề thi, giấy nháp được phát, máy tính bỏ túi khi quy chế cho phép) do **hồ sơ chính sách** quy định → hết báo nhầm đề thi là "book" (B13).

**d) Tracking & gán ghế.** ByteTrack giữ ID qua các khung. Khi hiệu chuẩn: đánh dấu ≥ 4 góc bàn trên ảnh camera ↔ tọa độ trên sơ đồ phòng → **homography H** (RANSAC) của mặt phẳng mặt bàn, và **ngoại tham số camera** (solvePnP với các điểm 3D đã biết). Gán người–ghế bằng **thuật toán Hungarian** (chi tiết VI.6).

**e) Tư thế cơ thể.** 17 keypoint (RTMPose hoặc YOLO-pose): hướng thân, vị trí cổ tay so với mép bàn (trên/dưới), cánh tay vươn sang ghế bên, đứng dậy.

**f) Khuôn mặt, góc đầu & ánh nhìn có hiệu chuẩn.** MediaPipe Face Landmarker (API Tasks) trả về **ma trận biến đổi khuôn mặt 4×4** → góc đầu ổn định, không cần mô hình 3D tự chế (sửa B18). Chuyển sang **hệ tọa độ phòng**: `R_phòng = R_camᵀ · R_đầu`, so với hướng ghế trên sơ đồ → phân vùng chú ý: *bàn mình / ghế trái / ghế phải / phía trước / phía sau / đùi*. Mặt nhỏ ở camera trần: ước lượng hướng đầu từ keypoint mũi–mắt–tai. **Baseline cá nhân**: 60 giây đầu ca, trung vị góc đầu khi "nhìn bàn mình". CBT/Remote (mặt lớn): gaze theo mống mắt + **hiệu chuẩn 5 điểm trên màn hình** trong Exam Client → phát hiện nhìn ra ngoài màn hình chính xác (sửa B19).

**g) Danh tính & chống giả mạo.** Embedding khuôn mặt (họ ArcFace), **xác thực 1:1** với thí sinh được gán cho ghế thay vì tìm 1:N trong cả kho (sửa B2). Cổng chất lượng trước khi so (kích thước mặt, độ nét, góc, ánh sáng). Ngưỡng chọn từ đường ROC trên dữ liệu thật tại FAR mục tiêu. Liveness: thụ động (MiniFASNet) + **thử thách chủ động** ngẫu nhiên lúc check-in (quay trái/phải, chớp mắt); phát hiện phát lại qua màn hình (moiré, phản chiếu). Không tự cập nhật mẫu khuôn mặt (chống "đầu độc mẫu").

**h) Âm thanh.** Silero VAD; phát hiện thì thầm (giọng không thanh: không có tần số cơ bản F0, độ phẳng phổ cao — bộ phân loại riêng, R&D); Hall: mic array + GCC-PHAT ước lượng **hướng nguồn âm** → vùng ghế; Remote: phát hiện **đổi người nói** bằng speaker embedding (ECAPA-TDNN). Xử lý hoàn toàn tại edge; mặc định **không lưu âm thanh thô**.

**i) Vô tuyến (RF).** 3–4 cảm biến ESP32 ở góc phòng quét gói quảng bá BLE (RSSI, loại gói, mã nhà sản xuất) và Wi-Fi probe request. **Baseline** lúc phòng trống/sau khi thu thiết bị → trong giờ thi phát hiện thiết bị **mới và tồn tại bền vững**. Định vị: mô hình suy hao `RSSI = P₀ − 10·n·log₁₀(d)` + bình phương tối thiểu phi tuyến + bộ lọc Kalman → xác suất theo vùng ghế. (Tùy chọn, R&D) RTL-SDR đo năng lượng một số băng **uplink** di động nằm trong dải thu của thiết bị để phát hiện điện thoại đang phát.
- **Giới hạn trung thực**: thiết bị tắt hẳn hoặc tắt sóng thì RF không thấy; MAC ngẫu nhiên hóa khiến việc đếm chỉ gần đúng; sai số định vị RSSI cỡ 1–3 m nên **luôn kết hợp với thị giác**.
- **Pháp lý**: chỉ thu thụ động, không giải mã nội dung, **không phá sóng** (gây nhiễu vô tuyến trái phép là vi phạm pháp luật).

**j) Telemetry số (CBT/Remote).** Sự kiện từ Exam Client: mất focus, thoát toàn màn hình, tiến trình trong danh sách cấm, dấu hiệu máy ảo/remote desktop, số màn hình, clipboard, thao tác dán lớn, nhịp gõ phím (keystroke dynamics), quay màn hình.

### V.3 Xử lý tín hiệu theo thời gian (không phụ thuộc FPS)

Mỗi hành vi là một **máy trạng thái theo giây** có hysteresis — không còn đếm khung hình (sửa B11):

```
s(t) = EMA_τ(x(t))                                      làm mượt đặc trưng thô bằng hằng số thời gian τ (giây), không theo FPS
IDLE   → ACTIVE  khi s(t) ≥ θ_on  liên tục ≥ t_on  giây
ACTIVE → IDLE    khi s(t) ≤ θ_off liên tục ≥ t_off giây     (θ_off < θ_on ⇒ không nhấp nháy)
Phát DetectionEvent khi vào ACTIVE; cập nhật độ dài và độ tin cậy; đóng sự kiện khi về IDLE
```

- **Phát hiện thay đổi** cho hành vi lặp lại (V08): CUSUM trên tần suất quay đầu so với baseline cá nhân và baseline cả phòng (z-score) → phân biệt "người hay vươn vai" với "người liên tục liếc bài".
- **Phát hiện đang nói** (thay ngưỡng MAR tĩnh của v1): năng lượng phổ của chuỗi MAR trong dải 2–7 Hz (nhịp âm tiết) thay vì "miệng đang mở".
- **Giai đoạn ca thi** lấy từ hồ sơ chính sách: phát đề → làm bài → 15 phút cuối → thu bài; tự nới/siết ngưỡng theo giai đoạn (lúc thu bài mọi người đều đứng dậy).

### V.4 Hợp nhất bằng chứng & Integrity Score

Mô hình log-odds có suy giảm theo thời gian, thay cho Risk Score cộng dồn (sửa B12):

```
ℓ_e    = log [ P(x_e | gian lận) / P(x_e | bình thường) ]          tỷ số hợp lý đã hiệu chuẩn của sự kiện e
L_c(t) = L₀ + Σ_e  w_b(e) · g(ℓ_e) · 2^(−(t − t_e) / T½_b)         T½_b: chu kỳ bán rã theo nhóm hành vi (giây)
P_c(t) = σ(L_c(t)) = 1 / (1 + e^(−L_c(t)))                        xác suất có hành vi bất thường của thí sinh c
L₀     = ln(π / (1 − π)),   π = tỷ lệ nền (vd π = 2% ⇒ L₀ ≈ −3,89)
g(·)   hàm bão hòa: tín hiệu lặp lại cùng loại không bị "đếm trùng"
```

- Trọng số `w` và **số hạng tương tác** (vd quay đầu sang phải *và* ghế phải có bài làm hướng về phía đó) được học bằng **hồi quy logistic** trên dữ liệu gán nhãn (P4) — tự xử lý tương quan giữa các tín hiệu.
- **Hiệu chuẩn** xác suất bằng Platt/isotonic; đánh giá bằng **Brier score**, **ECE** và biểu đồ độ tin cậy (reliability diagram).
- **Giải thích được**: mô hình cộng tính → liệt kê top-k đóng góp kèm link bằng chứng (vd "68% do điện thoại trên tay lúc 08:14:03; 21% do quay sang phải 3 lần trong 5 phút").
- **Hai đầu ra**: (1) **độ ưu tiên cảnh báo trực tiếp** cho hàng đợi giám thị; (2) **báo cáo liêm chính sau ca** (sự kiện trong giờ + xác thực danh tính + hậu kiểm thông đồng) xếp mức Xanh/Vàng/Cam/Đỏ để **con người xem xét** — không phải phán quyết.
- Ngưỡng cảnh báo chọn theo **ngân sách báo động giả** FAPH (số cảnh báo sai trên mỗi thí sinh-giờ) mà giám thị chịu được.

### V.5 Vòng đời dữ liệu & mô hình (MLOps)

| Bước | Nội dung |
|---|---|
| Thu thập | (1) Dữ liệu công khai cho lớp vật thể (chỉ chọn bộ có license phù hợp); (2) **tự ghi hình có kịch bản** với tình nguyện viên đã ký đồng ý: ma trận *hành vi × ánh sáng × góc camera × trang phục/kính/khẩu trang/tóc dài*; (3) tăng cường tổng hợp: dán vật nhỏ vào tay/bàn (copy-paste augmentation). Mục tiêu tối thiểu: ≥ 20 người, ≥ 10 giờ video, ≥ 1.500 sự kiện hành vi, ≥ 8.000 ảnh có khung bao cho lớp chuyên biệt. |
| Gán nhãn | CVAT/Label Studio: khung bao + nhãn sự kiện theo thời gian; hướng dẫn gán nhãn bằng văn bản; 2 người gán độc lập 10% dữ liệu → **Cohen's κ ≥ 0,7**. |
| Chia tập | Theo **người tham gia** (subject-independent) để khuôn mặt không rò rỉ giữa train/test; K-fold khi dữ liệu ít. |
| Huấn luyện | PyTorch CUDA trên RTX 4050 (mô hình cỡ n/s, ảnh 640–960, mixed precision); mô hình lớn hơn dùng Colab/Kaggle; theo dõi thí nghiệm bằng MLflow, phiên bản dữ liệu bằng DVC. |
| Xuất | ONNX FP16 → TensorRT (Jetson) / OpenVINO; INT8 có bộ hiệu chỉnh; **kiểm tra sai lệch** đầu ra trước/sau khi xuất. |
| Đánh giá | Replay pipeline tất định trên video test → so khớp sự kiện với nhãn (IoU thời gian ≥ 0,3) → Precision/Recall/F1 theo hành vi với **khoảng tin cậy bootstrap 95%**, FAPH, độ trễ phát hiện, thông lượng; **ablation** (bỏ từng lớp/tín hiệu); so sánh v1 vs v2 bằng bootstrap ghép cặp; **lát cắt công bằng** theo nhóm. |
| Phát hành | Model registry; mỗi sự kiện ghi `model_versions` → tái lập được; model card cho từng mô hình. |
| Giám sát | Phân phối độ tin cậy, tỷ lệ cảnh báo theo phòng/ca so với baseline → cảnh báo trôi dữ liệu (drift). |

### V.6 Chỉ tiêu chất lượng mục tiêu

> Mục tiêu ban đầu để định hướng; sẽ hiệu chỉnh theo số đo thật ở P4.

| Chỉ tiêu | Mục tiêu |
|---|---|
| Điện thoại trên tay trong vùng bàn — Recall | ≥ 0,90 |
| Báo động giả toàn hệ thống (FAPH) | ≤ 0,5 / thí sinh-giờ (sau P2) → ≤ 0,2 (sau hiệu chuẩn P4) |
| Rời chỗ/vắng mặt — Recall · độ trễ | ≥ 0,98 · ≤ 5 s |
| Xác thực khuôn mặt 1:1 | FRR ≤ 3% tại FAR ≤ 0,1% |
| Liveness (ảnh in, phát lại màn hình), đo theo ISO/IEC 30107-3 | APCER ≤ 5% tại BPCER ≤ 5% |
| Chênh lệch FRR giữa các nhóm người dùng | ≤ 1,5 lần |
| Độ trễ cảnh báo đầu–cuối p95 | ≤ 2 s (tức thời) · ≤ 5 s (kéo dài) |
| Thông lượng trên RTX 4050 laptop | ≥ 6 luồng 1080p @ 10 FPS phân tích (cần kiểm chứng) |
| Chỉ dùng CPU (i7-13620H) | ≥ 2 luồng 720p @ 8 FPS (cần kiểm chứng) |
| Bộ nhớ Edge Agent | Không tăng quá 5% sau soak test 8 giờ |

### V.7 Chiến lược license mô hình

| Thành phần | Dùng cho | License | Bán dạng đóng nguồn? |
|---|---|---|---|
| Ultralytics YOLO11 / YOLO26 | detector, pose | AGPL-3.0 — áp dụng cả cho mô hình tự huấn luyện | Cần Enterprise License, hoặc mở toàn bộ mã nguồn |
| RT-DETR, D-FINE, YOLOX | detector thay thế | Apache-2.0 | Được |
| RTMPose (MMPose) | pose | Apache-2.0 | Được |
| MediaPipe Face Landmarker | landmark, góc đầu | Apache-2.0 | Được |
| InsightFace (buffalo_l…) | embedding khuôn mặt | Mã nguồn MIT, **mô hình huấn luyện sẵn chỉ dùng phi thương mại** | Không — cần mô hình có license thương mại hoặc tự huấn luyện trên dữ liệu có quyền |
| MiniFASNet (Silent-Face-Anti-Spoofing) | liveness | Apache-2.0 (cần kiểm tra thêm dữ liệu huấn luyện) | Được, sau khi kiểm tra |
| Silero VAD | phát hiện giọng nói | MIT | Được |
| ByteTrack | tracking | MIT | Được |
| ONNX Runtime | runtime suy luận | MIT | Được |

**Chiến lược**: bản mã nguồn mở trên GitHub (phục vụ CV/học thuật) phát hành **AGPL-3.0** → dùng YOLO hợp lệ. Bản thương mại: đổi detector sang mô hình Apache-2.0 (kiến trúc độc lập mô hình cho phép đổi bằng cấu hình) hoặc mua Enterprise License; nhận diện khuôn mặt dùng mô hình có license thương mại.

---

## Phần VI — Nghiệp vụ, luồng hoạt động & các bài toán tối ưu nhiều ràng buộc

### VI.1 Tác nhân (actors)

| Vai trò | Việc chính |
|---|---|
| Quản trị nền tảng (Super Admin) | Quản lý tổ chức khách hàng, cập nhật hệ thống — **không** xem dữ liệu thí sinh |
| Quản trị tổ chức (Org Admin) | Người dùng, điểm thi, phòng, thiết bị, chính sách lưu giữ |
| Cán bộ khảo thí (Exam Coordinator) | Kỳ thi, ca thi, danh sách thí sinh, xếp chỗ, phân công |
| Trưởng điểm thi (Chief Proctor) | Giám sát toàn điểm, nhận chuyển cấp, đồng xác nhận vụ việc nghiêm trọng |
| Giám thị (Proctor) | Coi phòng được phân công, xử lý cảnh báo trong ca |
| Hội đồng xét (Reviewer) | Xem xét hồ sơ, kết luận, giải quyết khiếu nại |
| Thanh tra / kiểm toán (Auditor) | Chỉ đọc nhật ký, xác minh toàn vẹn |
| Thí sinh (Candidate) | Đồng ý, đăng ký khuôn mặt, check-in, nhận thông báo, khiếu nại |
| Thiết bị (Edge / Kiosk) | Tài khoản máy với chứng chỉ riêng, quyền tối thiểu |

### VI.2 Luồng nghiệp vụ đầu–cuối

**F1 — Thiết lập hạ tầng phòng thi**
1. Org Admin tạo điểm thi → phòng → vẽ sơ đồ ghế (lưới, lối đi, hướng ghế).
2. Kích hoạt Edge node bằng mã một lần → Edge nhận chứng chỉ mTLS.
3. Thêm camera (tự dò ONVIF hoặc nhập RTSP), micro, cảm biến RF; đổi mật khẩu mặc định của camera.
4. Công cụ thiết kế camera (VI.11) kiểm tra độ phủ và mật độ điểm ảnh từng ghế.
5. Wizard hiệu chuẩn: chụp ảnh nền, đánh dấu góc bàn ↔ sơ đồ → homography + ngoại tham số → tự chiếu đa giác ghế lên ảnh, chỉnh tay nếu cần → lưu phiên bản hiệu chuẩn.
6. Kiểm thử thực địa: một người lần lượt ngồi vài ghế, hệ thống phải gán đúng ghế.

**F2 — Lập kế hoạch kỳ thi**
1. Tạo kỳ thi, mã đề, hồ sơ chính sách (vật được phép, ngưỡng, giai đoạn ca thi).
2. Nhập thí sinh từ Excel/CSV, nhận báo cáo lỗi từng dòng (trùng mã, thiếu trường, sai định dạng).
3. Tạo ca thi (khung giờ) → CSDL tự chặn xung đột lịch (ràng buộc `EXCLUDE`).
4. Xếp phòng, xếp chỗ, phân bổ mã đề bằng bộ tối ưu (VI.4) → xem báo cáo ràng buộc → duyệt.
5. Phân công giám thị bằng bộ tối ưu (VI.5) → duyệt → gửi thông báo.
6. Công bố: thí sinh nhận phòng/ghế/giờ; in danh sách cửa phòng và sơ đồ ghế.

**F3 — Đăng ký sinh trắc học**
1. Thí sinh đọc thông báo xử lý dữ liệu → **đồng ý riêng cho dữ liệu sinh trắc học** (lưu phiên bản văn bản, thời điểm, hash).
2. Chụp khuôn mặt có hướng dẫn chất lượng realtime (đủ sáng, nhìn thẳng, không che) + liveness chủ động.
3. Sinh embedding → mã hóa → lưu; ảnh gốc xử lý theo chính sách.
4. Thí sinh không đồng ý → phương án thay thế: xác thực thủ công bằng giấy tờ tại cửa phòng (không bị loại khỏi kỳ thi).

**F4 — Ngày thi**

```mermaid
sequenceDiagram
  autonumber
  participant TS as Thí sinh
  participant K as Kiosk check-in
  participant API as Core API
  participant EA as Edge Agent
  participant GT as Giám thị (PWA)
  participant TD as Trưởng điểm
  Note over EA: 30 phút trước giờ thi - quét baseline RF, kiểm tra sức khỏe camera
  TS->>K: Quét mã QR/CCCD và nhìn camera
  K->>API: Xác thực khuôn mặt 1-1 và liveness
  API-->>K: Hợp lệ, hiển thị phòng và số ghế
  API->>EA: Cấu hình ca thi (ghế - thí sinh, chính sách)
  GT->>API: Mở ca (IN_PROGRESS)
  EA->>EA: Baseline 60 giây mỗi thí sinh, giám sát liên tục
  EA->>API: Sự kiện + vụ việc (kèm clip, SHA-256)
  API-->>GT: Đẩy cảnh báo ưu tiên + vị trí ghế
  GT->>GT: Đến tận ghế kiểm tra
  alt Báo động giả
    GT->>API: Bác bỏ (kèm lý do)
  else Có vi phạm
    GT->>API: Xác nhận + ảnh hiện trường + ghi chú
    API-->>TD: Thông báo vụ việc nghiêm trọng
  end
  Note over GT,API: Quá 60 giây chưa xử lý thì tự động chuyển cấp Trưởng điểm
  GT->>API: Kết thúc ca, thu bài
  API->>EA: Dừng giám sát, đẩy nốt dữ liệu
  API->>API: Niêm phong (Merkle root + chữ ký), ca chuyển SEALED
```

**F5 — Hậu kiểm & xử lý**
1. Ca kết thúc → Edge đẩy nốt dữ liệu → **niêm phong** → ca chuyển `SEALED`.
2. Nhập đáp án (CBT: tự động; thi giấy: từ hệ thống chấm) → phân tích thông đồng (VI.9).
3. Hệ thống lập báo cáo liêm chính từng thí sinh (Xanh/Vàng/Cam/Đỏ).
4. Hội đồng xem xét vụ việc đã xác nhận + phát hiện thông đồng → kết luận → **biên bản** → thông báo thí sinh.
5. Thí sinh khiếu nại trong thời hạn → người xem xét **khác** xử lý → quyết định cuối.
6. Hết hạn → lưu trữ hoặc xóa theo chính sách (IV.7).

**F6 — Thi từ xa (Remote)**
1. Kiểm tra hệ thống (camera, micro, mạng, trình duyệt/Exam Client).
2. Xác thực danh tính + liveness; quét phòng 360° bằng camera điện thoại thứ hai; quét mặt bàn.
3. Hiệu chuẩn ánh nhìn 5 điểm; khóa môi trường làm bài.
4. Làm bài dưới giám sát liên tục; giám thị từ xa theo dõi nhiều thí sinh qua hàng đợi ưu tiên.
5. Nộp bài → hậu kiểm như F5.

### VI.3 Máy trạng thái

**Ca thi (ExamSession)**

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> SCHEDULED: công bố
  SCHEDULED --> CHECK_IN: mở check-in
  CHECK_IN --> IN_PROGRESS: bắt đầu tính giờ
  IN_PROGRESS --> PAUSED: sự cố
  PAUSED --> IN_PROGRESS: tiếp tục
  IN_PROGRESS --> ENDED: hết giờ và thu bài
  ENDED --> SEALED: niêm phong bằng chứng
  SEALED --> ARCHIVED: hết hạn khiếu nại
  DRAFT --> CANCELLED: hủy
  SCHEDULED --> CANCELLED: hủy
  ARCHIVED --> [*]
  CANCELLED --> [*]
```

**Vụ việc (Incident)**

```mermaid
stateDiagram-v2
  [*] --> OPEN: AI tạo vụ việc
  OPEN --> ACKNOWLEDGED: giám thị nhận
  OPEN --> MERGED: gộp vào vụ việc khác
  OPEN --> ESCALATED: quá hạn 60 giây
  ACKNOWLEDGED --> DISMISSED: báo động giả
  ACKNOWLEDGED --> CONFIRMED: xác nhận
  ACKNOWLEDGED --> ESCALATED: chuyển cấp
  ESCALATED --> CONFIRMED
  ESCALATED --> DISMISSED
  CONFIRMED --> DECIDED: hội đồng kết luận
  DECIDED --> APPEALED: thí sinh khiếu nại
  APPEALED --> UPHELD: giữ nguyên
  APPEALED --> OVERTURNED: hủy kết luận
  DECIDED --> CLOSED: hết hạn khiếu nại
  UPHELD --> CLOSED
  OVERTURNED --> CLOSED
  DISMISSED --> CLOSED
  MERGED --> [*]
  CLOSED --> [*]
```

Bất biến nghiệp vụ:
- Chỉ người có quyền **trong phạm vi và trong khung giờ** mới được chuyển trạng thái.
- `CONFIRMED` cần ≥ 1 bằng chứng đã xác minh toàn vẹn + ghi chú; mức Nghiêm trọng cần Trưởng điểm **đồng xác nhận** (nguyên tắc bốn mắt).
- Người kết luận `DECIDED` không được xử lý `APPEALED` của cùng vụ việc.
- Mọi chuyển trạng thái đều ghi audit.

### VI.4 Bài toán 1 — Xếp chỗ ngồi & phân bổ mã đề

```
Dữ liệu:  thí sinh C (|C| = n); ghế S; đồ thị kề G = (S, E) với (s,t) ∈ E nếu dist(s,t) ≤ d (tính cả chéo)
          mã đề V; tập cặp xung đột K ⊆ C × C (cùng lớp/nhóm, từng có phát hiện thông đồng…); khoảng tách tối thiểu d_min
Biến:     x[c,s] ∈ {0,1}  thí sinh c ngồi ghế s
          y[s,v] ∈ {0,1}  ghế s nhận mã đề v
Ràng buộc cứng:
  (1) Σ_s x[c,s] = 1                      ∀c               mỗi thí sinh đúng 1 ghế
  (2) Σ_c x[c,s] ≤ 1                      ∀s               mỗi ghế tối đa 1 thí sinh
  (3) Σ_v y[s,v] = Σ_c x[c,s]             ∀s               ghế có người nhận đúng 1 mã đề
  (4) y[s,v] + y[t,v] ≤ 1                 ∀(s,t) ∈ E, ∀v   hai ghế kề nhau khác mã đề
  (5) x[a,s] + x[b,t] ≤ 1                 ∀(a,b) ∈ K, ∀(s,t): dist(s,t) < d_min    tách cặp xung đột
  (6) x[c,s] = 0                          nếu ghế s không phù hợp nhu cầu đặc biệt của c
  (7) ⌊n/|V|⌋ ≤ Σ_s y[s,v] ≤ ⌈n/|V|⌉     ∀v               cân bằng số lượng mỗi mã đề
Mục tiêu: tối đa hóa khoảng cách nhỏ nhất giữa các cặp xung đột; phá đối xứng bằng seed ngẫu nhiên
          (seed ghi vào audit → kết quả tái lập được, chứng minh được là xếp ngẫu nhiên công bằng)
```

> **Mệnh đề.** Với lưới ghế đầy đủ và quan hệ kề 8 hướng (đồ thị vua — *king's graph*), số mã đề tối thiểu để mọi cặp ghế kề nhau (kể cả chéo) khác đề là **4**.
> *Chứng minh.* Mỗi khối 2×2 ghế đôi một kề nhau (đồ thị đầy đủ K₄) nên cần ≥ 4 mã đề; phép gán `v(r, c) = 2·(r mod 2) + (c mod 2)` dùng đúng 4 mã và hợp lệ (hai ô kề nhau luôn khác tính chẵn lẻ của hàng hoặc của cột) ⇒ số màu đúng bằng 4. ∎
> Hệ quả thực tế: nếu chỉ có **2 mã đề**, chỉ tách được kề ngang/dọc (tô kiểu bàn cờ), các cặp chéo trùng đề ⇒ hệ thống **cảnh báo người lập kế hoạch** nên dùng ≥ 4 mã đề.

**Giải thuật**: kỳ thi lớn được **phân rã** — (i) phân phòng: rải các nhóm xung đột sang nhiều phòng, cân bằng sĩ số (CP-SAT với giới hạn "mỗi nhóm tối đa k người/phòng"); (ii) mỗi phòng (≤ 40 ghế) giải CP-SAT riêng trong vài giây, chạy song song. Phương án dự phòng: tô màu DSatur + simulated annealing.
**Đầu ra**: sơ đồ ghế PDF, danh sách cửa phòng, **báo cáo ràng buộc** (mọi ràng buộc cứng đã thỏa ✔, giá trị mục tiêu), bản ghi audit (seed, phiên bản bộ giải, thời gian giải). Kiểm thử thuộc tính (Hypothesis): với dữ liệu ngẫu nhiên, mọi lời giải trả về đều thỏa (1)–(7).

### VI.5 Bài toán 2 — Phân công giám thị

```
Biến:   a[p,r,k] ∈ {0,1}  giám thị p coi phòng r ở ca k
Ràng buộc cứng:
  (1) Σ_p a[p,r,k] = m_rk                      đủ số giám thị (thường 2), trong đó ≥ 1 người đủ điều kiện "giám thị 1"
  (2) Σ_r a[p,r,k] ≤ rảnh[p,k]                 chỉ phân khi rảnh; tối đa 1 phòng mỗi ca
  (3) a[p,r,k] = 0 nếu có xung đột lợi ích      p dạy môn thi của ca k; p chủ nhiệm lớp thi tại r; p có người thân dự thi tại r
  (4) Σ_{r, k∈ngày} a ≤ Lmax_ngày[p] ;  Σ_{r, k∈tuần} a ≤ Lmax_tuần[p]
  (5) hai ca liên tiếp ở hai tòa nhà khác nhau phải cách nhau ≥ Δ phút
  (6) cặp (p, q) không coi chung quá N lần trong kỳ          chống "quen cặp", tăng tính độc lập
Mục tiêu (thứ tự từ điển): (i) khả thi → (ii) min (tải_max − tải_min) để công bằng → (iii) tối đa nguyện vọng
Khi vô nghiệm: gắn mỗi nhóm ràng buộc một biến giả định (assumption literal) → CP-SAT trả về tập ràng buộc mâu thuẫn
               → diễn giải tiếng Việt, vd "Ca 2 ngày 15/12 thiếu 3 giám thị: 5 người trùng lịch dạy, 2 người vượt tải ngày"
```

Ràng buộc (2) còn được CSDL bảo vệ lần nữa bằng `EXCLUDE` (IV.3).

### VI.6 Bài toán 3 — Gán người–ghế theo thời gian thực

```
Với mỗi khung đã lấy mẫu của phòng r:
  p_i    = điểm neo của người i (trung điểm hai vai/hông, chiếu xuống mặt phẳng bàn qua homography H)
  c_j    = tâm ghế j trên sơ đồ
  C[i,j] = ‖H·p_i − c_j‖²      (= +∞ nếu vượt ngưỡng cổng d_max)
  Gán    = Hungarian(C)        O(n³), n ≤ 40 ⇒ dưới 1 ms
  Trễ    : chỉ đổi ghế của một track khi gán mới ổn định ≥ 2 giây (chống nhảy ghế)
  Đa camera: cùng một ghế thấy từ 2 camera → hợp nhất xác suất hiện diện (noisy-OR);
             chọn camera có mật độ điểm ảnh cao hơn cho phân tích khuôn mặt
```

Tình huống biên: bị che khuất ngắn → giữ gán ghế trong thời gian ân hạn; hai người cạnh một ghế → V03; rời ghế → V02; **hai thí sinh đổi chỗ cho nhau** → lần tái xác thực khuôn mặt tiếp theo phát hiện sai danh tính → V01.

### VI.7 Bài toán 4 — Phân bổ năng lực tính toán thích ứng (water-filling)

```
Bài toán: N vùng-ghế cần phân tích, ngân sách GPU B (lượt suy luận/giây)
  max   Σ_i w_i · log(1 + f_i / f₀)                       lợi ích giảm dần theo tần suất lấy mẫu f_i
  s.t.  Σ_i c_i · f_i ≤ B ,    f_min ≤ f_i ≤ f_max
  w_i(t) = α + β · P_i(t) + γ · chuyển_động_i(t)          ưu tiên thí sinh đang rủi ro hoặc đang cử động
Nghiệm (điều kiện KKT):   f_i* = clip( w_i / (λ · c_i) − f₀ ,  f_min ,  f_max )
  λ tìm bằng chia đôi sao cho Σ c_i · f_i* = B            O(N · log(1/ε)), giải lại mỗi giây
```

Ý nghĩa: thí sinh đang ngồi yên được lấy mẫu ở `f_min` (vd 2 FPS), thí sinh đáng ngờ được tăng tới `f_max` (vd 15 FPS); tổng tải luôn nằm trong ngân sách ⇒ hệ thống **không bao giờ quá tải** và một GPU phục vụ được nhiều camera hơn.

### VI.8 Bài toán 5 — Hợp nhất sự kiện & chống "bão cảnh báo"

- **Gộp**: các sự kiện cùng (thí sinh, nhóm hành vi) cách nhau ≤ `g_b` giây thuộc cùng một vụ việc (hợp khoảng thời gian, O(n log n)).
- **Giới hạn**: tối đa `k` cảnh báo/thí sinh/5 phút; vượt quá thì nâng mức vụ việc hiện có thay vì tạo mới.
- **Hàng đợi ưu tiên** toàn điểm thi: `priority = w_mức_độ × P_c(t) × e^(−tuổi/τ) + bonus_chờ(tuổi)` — số hạng "chờ" tránh vụ việc bị bỏ đói.
- **SLA**: quá 60 giây chưa xử lý → chuyển cấp; giám thị đang bận vụ khác → chuyển cho giám thị còn lại của phòng.

### VI.9 Bài toán 6 — Phát hiện thông đồng từ bài làm (hậu kiểm)

```
Chuẩn bị: quy đổi đáp án của mọi mã đề về thứ tự câu hỏi & phương án của đề gốc (BẮT BUỘC — nếu không sẽ so sai)
Với mỗi cặp (i, j) cùng ca thi:
  M_ij = số câu trả lời trùng nhau;   W_ij = số câu SAI trùng nhau (cùng chọn một phương án sai)
  Giả thuyết làm bài độc lập:   P(trùng ở câu q) = Σ_o P_i(o | q) · P_j(o | q)
       P_i(o | q): xác suất thí sinh i chọn phương án o ở câu q, ước lượng theo nhóm năng lực (IRT / phi tham số)
  Chỉ số ω (Wollack, 1997):   ω_ij = (M_ij − E[M_ij]) / sqrt(Var[M_ij])   ≈ N(0, 1)
  p-value một phía → hiệu chỉnh đa kiểm định Benjamini–Hochberg (kiểm soát FDR, vd q = 0,01)
Kết hợp ngữ cảnh: khoảng cách ghế; cặp có sự kiện "nhìn bài"/"trao đổi" trong giờ → tăng ưu tiên xem xét (KHÔNG tự kết luận)
Độ phức tạp: n(n−1)/2 cặp; 2.000 thí sinh ≈ 2 triệu cặp → one-hot + nhân ma trận NumPy, xong trong vài giây
Đồ thị thông đồng: đỉnh = thí sinh, cạnh = cặp có ý nghĩa thống kê → thành phần liên thông / Louvain → phát hiện "đường dây"
CBT bổ sung: tương quan chéo dấu thời gian trả lời của hai thí sinh ngồi cạnh ("trả lời đồng bộ")
```

### VI.10 Bài toán 7 — Niêm phong bằng chứng & chuỗi lưu giữ

```
Lá   = SHA-256( SHA-256(nội dung bằng chứng) ‖ SHA-256(canonical_json(metadata)) )
Root = MerkleRoot(mọi lá của ca thi)            lá sắp theo (thời điểm, evidence_id) để kết quả tất định
Seal = Ed25519_sign(K_hệ_thống, Root ‖ session_id ‖ thời_điểm)      (+ dấu thời gian RFC 3161, tùy chọn)
```

- **Gói bằng chứng** (ZIP): `manifest.json` (danh sách lá + đường dẫn Merkle), clip/ảnh, báo cáo PDF, chữ ký, khóa công khai → **bất kỳ ai cũng kiểm chứng độc lập được** bằng công cụ CLI đi kèm.
- **Chuỗi lưu giữ**: mọi lần xem/tải/xuất ghi `custody_log` (ai, lúc nào, mục đích).
- Khi xuất ra ngoài: **làm mờ khuôn mặt người không liên quan** trong clip.

### VI.11 Bài toán 8 — Bố trí camera theo chuẩn DORI (IEC 62676-4)

Mật độ điểm ảnh yêu cầu: Phát hiện 25 px/m · Quan sát 63 px/m · Nhận biết 125 px/m · **Nhận dạng 250 px/m**.

```
Bề rộng cảnh tại khoảng cách d:   W(d)   = 2 · d · tan(HFOV / 2)
Mật độ điểm ảnh:                  PPM(d) = số_điểm_ảnh_ngang / W(d)

Ví dụ: phòng 8 m × 7 m, camera giữa tường trước, HFOV 90°, ghế xa nhất d = 7 m ⇒ W = 14 m
  Camera 4 MP (2560 px)  ⇒ PPM ≈ 183  → đủ "Nhận biết" hành vi, KHÔNG đủ "Nhận dạng" khuôn mặt hàng cuối
  Camera 8 MP (3840 px)  ⇒ PPM ≈ 274  → đủ "Nhận dạng" toàn phòng
  Hoặc 2 camera 4 MP, mỗi camera phủ nửa phòng với ống kính hẹp hơn
```

Công cụ trong ARGUS: nhập kích thước phòng + thông số camera → **bản đồ nhiệt PPM** từng ghế + đề xuất vị trí/ống kính. Đây cũng là sản phẩm dịch vụ "khảo sát phòng thi" khi bán hàng.

### VI.12 Bài toán 9 — Watermark truy vết lộ đề (R&D)

- Mỗi thí sinh nhận bản đề có **dấu vết riêng không nhìn thấy**: ID thí sinh (vd 20 bit) mã hóa bằng mã sửa lỗi (BCH/Reed–Solomon) thành những dịch chuyển rất nhỏ của khoảng cách giữa các từ/dòng.
- Khi ảnh đề bị lộ: phát hiện trang giấy → nắn phối cảnh (homography) → đo khoảng cách → giải mã → ra thí sinh/phòng.
- Đánh giá độ bền với nén JPEG, cắt xén, chụp nghiêng, thiếu sáng.
- CBT: mỗi thí sinh một hoán vị câu hỏi/đáp án + watermark mờ trên màn hình (ID + thời gian) để ảnh chụp màn hình truy được nguồn.

### VI.13 Hồ sơ chính sách, vắng có phép & biên bản

- **Policy profile** (JSON Schema, có phiên bản, gắn vào ca thi lúc mở ca — không đổi giữa ca): hành vi bật/tắt, ngưỡng, vật được phép, giai đoạn ca thi, thời gian ân hạn.
- **Vắng có phép**: thí sinh xin ra ngoài → giám thị bấm trên PWA → Edge tạm tắt cảnh báo vắng mặt của ghế đó và đếm thời gian; **khi quay lại phải xác thực lại khuôn mặt** (chống tráo người).
- **Hỗ trợ đặc biệt** (accommodation): thí sinh khuyết tật/có tật vận động cần cử động nhiều → giảm trọng số hành vi tương ứng, ghi chú trong hồ sơ.
- **Biên bản xử lý vi phạm**: tự điền từ dữ liệu vụ việc (ca thi, thí sinh, hành vi, thời điểm, mã bằng chứng + hash, giám thị), mẫu cấu hình theo quy chế của đơn vị; xuất PDF để ký tay hoặc ký số. Hình thức xử lý (khiển trách, cảnh cáo, đình chỉ thi…) **do con người chọn**; hệ thống chỉ gợi ý điều khoản quy chế tương ứng.

---

## Phần VII — Bảo mật, quyền riêng tư & tuân thủ pháp luật

### VII.1 Mô hình mối đe dọa (STRIDE)

| Tài sản | Mối đe dọa | Biện pháp |
|---|---|---|
| Video trực tiếp | Nghe lén (I), giả mạo luồng (S/T) | Token WebRTC ngắn hạn theo phạm vi; mTLS edge↔core; camera ở VLAN riêng |
| Mẫu sinh trắc học | Lộ lọt (I) | Mã hóa trường + KEK ngoài CSDL + truy cập theo mục đích + audit mọi lần giải mã |
| Bằng chứng | Sửa/xóa (T), chối bỏ (R) | SHA-256 + Merkle + chữ ký + bảng chỉ thêm + custody log |
| Tài khoản giám thị | Chiếm quyền (S), leo thang (E) | Argon2id, 2FA, khóa lũy tiến, quyền theo khung giờ, phiên ngắn |
| Edge node | Bị lấy cắp/can thiệp (T), giả node (S) | Mã hóa đĩa, chứng chỉ thiết bị thu hồi được, tự kiểm tra toàn vẹn, cập nhật có chữ ký |
| API | DoS (D), injection (T) | Rate limit, giới hạn kích thước, kiểm tra Pydantic, ORM tham số hóa |
| Đề thi/đáp án | Lộ trước giờ (I) | Mã hóa C3, chỉ mở khóa đúng thời điểm theo lịch ca, audit truy cập |

### VII.2 Danh tính & phân quyền

- Mật khẩu băm **Argon2id**; chính sách theo NIST SP 800-63B (ưu tiên độ dài, đối chiếu danh sách mật khẩu phổ biến/đã lộ chạy offline, không ép đổi định kỳ).
- Access token JWT 15 phút + refresh token xoay vòng trong cookie `HttpOnly; Secure; SameSite=Strict`; phát hiện tái sử dụng refresh → thu hồi cả "họ" token.
- **TOTP 2FA bắt buộc** cho Org Admin, Trưởng điểm, Hội đồng; passkey (WebAuthn) tùy chọn.
- **Không có tài khoản mặc định**: admin đầu tiên tạo bằng lệnh CLI, mật khẩu ngẫu nhiên hiện một lần, bắt buộc đổi + bật 2FA (sửa S6).
- SSO tùy chọn: OIDC qua Keycloak để dùng tài khoản Google Workspace/Microsoft 365 của trường.

Ma trận quyền (rút gọn):

| Quyền \ Vai trò | Org Admin | Khảo thí | Trưởng điểm | Giám thị | Hội đồng | Kiểm toán | Thí sinh |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Quản lý phòng/thiết bị | ✔ | – | đọc | – | – | đọc | – |
| Lập kỳ thi, xếp chỗ, phân công | – | ✔ | đọc | – | – | đọc | – |
| Xem trực tiếp | – | – | điểm thi của mình | phòng được phân công, **trong khung giờ** | – | – | – |
| Xử lý cảnh báo | – | – | ✔ | phòng của mình | – | – | – |
| Xem bằng chứng | – | – | ✔ | vụ việc phòng mình | vụ việc được giao | metadata | của chính mình (sau kết luận) |
| Kết luận vụ việc | – | – | đồng xác nhận | xác nhận ban đầu | ✔ | – | – |
| Xem/xác minh audit | đọc | – | – | – | – | ✔ | – |
| Khiếu nại | – | – | – | – | xử lý | – | ✔ |

Dữ liệu sinh trắc học **không vai trò nào giải mã trực tiếp được** — chỉ use case xác thực của hệ thống, có ghi log.

Quy tắc ABAC tiêu biểu (quyền gắn với lịch thật):

```
cho_phép(user, "live.view", room)  ⇔  ∃ phân công p:  p.user = user  ∧  p.room = room
                                        ∧  now ∈ [p.bắt_đầu − 30 phút,  p.kết_thúc + 15 phút]
```

### VII.3 Bảo vệ dữ liệu khi truyền và khi xem

- TLS 1.3 cho mọi kết nối (Caddy; on-prem dùng CA nội bộ); mTLS edge↔core bằng step-ca, chứng chỉ thiết bị ngắn hạn tự gia hạn.
- Object storage mã hóa phía server + URL ký 5 phút; trình xem bằng chứng **chèn watermark tên người xem + thời điểm** (răn đe chụp màn hình phát tán).
- Mạng camera tách VLAN, camera không ra Internet; bắt buộc đổi mật khẩu mặc định của camera khi đăng ký thiết bị.
- Dữ liệu lưu trữ: xem IV.4–IV.7.

### VII.4 An toàn ứng dụng — mục tiêu OWASP ASVS mức L2

- Xác thực/ủy quyền ở **mọi** endpoint HTTP/WebSocket/WebRTC; test tự động "không token → 401, sai phạm vi → 403" cho toàn bộ route sinh từ OpenAPI (sửa S1, S2, S4, S5).
- Kiểm tra dữ liệu vào bằng Pydantic; giới hạn kích thước request; ảnh tải lên kiểm tra magic bytes rồi giải mã lại.
- **Chống SSRF**: URL camera chỉ khai báo qua quy trình đăng ký thiết bị và chỉ trong dải mạng camera; Core không mở kết nối tới địa chỉ người dùng nhập tùy ý (sửa S3).
- Redirect sau đăng nhập chỉ nhận đường dẫn nội bộ (sửa S7); rate limit + khóa lũy tiến (sửa S8).
- Header bảo mật: CSP nghiêm ngặt (nonce), HSTS, `X-Content-Type-Options`, `frame-ancestors`; cookie an toàn.
- Lỗi trả theo RFC 9457 (problem+json), không lộ chi tiết nội bộ (sửa S10); log chi tiết phía server có request-id.
- Frontend không chèn HTML thô từ dữ liệu động (sửa S15).
- Chuỗi cung ứng: lockfile, pip-audit/npm audit, Trivy quét image, gitleaks quét bí mật, SBOM, ký image (cosign).
- Quét tự động trong CI: Bandit + Semgrep (SAST), OWASP ZAP baseline (DAST).

### VII.5 An toàn thiết bị biên

- Kích hoạt bằng mã một lần → cấp chứng chỉ thiết bị; thu hồi ngay từ console khi mất thiết bị.
- Mã hóa đĩa (LUKS/BitLocker), tắt dịch vụ thừa, tường lửa chỉ mở cổng cần thiết.
- Agent tự kiểm tra hash của chính nó và cấu hình, báo về Core; cập nhật bằng gói có chữ ký.
- Can thiệp phần cứng không phát hiện được bằng phần mềm → khuyến nghị tủ khóa + niêm phong vật lý.

### VII.6 Quyền riêng tư & tuân thủ pháp luật Việt Nam

Căn cứ: **Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15** (Quốc hội thông qua 26/6/2025, hiệu lực 01/01/2026) và **Nghị định 356/2025/NĐ-CP** hướng dẫn thi hành. Dữ liệu sinh trắc học thuộc nhóm dữ liệu cá nhân nhạy cảm → yêu cầu bảo vệ tăng cường.

| Yêu cầu | Hiện thực trong ARGUS |
|---|---|
| Căn cứ xử lý & sự đồng ý | Thông báo xử lý dữ liệu + **đồng ý riêng** cho sinh trắc học; lưu phiên bản văn bản, thời điểm, hash; rút đồng ý được |
| Giới hạn mục đích | Chỉ dùng cho liêm chính thi cử; chặn mục đích khác bằng chính sách + kiểm soát truy cập |
| Tối thiểu hóa | Không AI cảm xúc; không lưu âm thanh thô; tín hiệu từng giây ở lại edge; làm mờ người không liên quan |
| Quyền của chủ thể dữ liệu | Quy trình yêu cầu truy cập/chỉnh sửa/xóa/phản đối, theo dõi hạn xử lý |
| Đánh giá tác động | Hồ sơ đánh giá tác động xử lý dữ liệu cá nhân (DPIA) trong `docs/compliance/` |
| Bảo mật | Toàn bộ Phần VII |
| Sự cố lộ lọt | Runbook phát hiện → khoanh vùng → thông báo cơ quan chức năng và chủ thể dữ liệu theo thời hạn luật định |
| Lưu giữ & xóa | Phần IV.7, chứng nhận xóa |
| Vị trí dữ liệu | On-prem tại trường; bản SaaS đặt dữ liệu tại Việt Nam |

> Cần rà soát với chuyên gia pháp lý trước khi triển khai thật; tài liệu này không thay thế tư vấn pháp lý.

Nếu bán ra quốc tế (EU): bắt buộc loại bỏ nhận diện cảm xúc (Điều 5(1)(f) EU AI Act); hệ thống giám sát thí sinh thuộc nhóm **rủi ro cao** (Phụ lục III) → cần quản lý rủi ro, quản trị dữ liệu, ghi log, minh bạch, giám sát của con người, độ chính xác và độ bền — kiến trúc ARGUS đã được thiết kế sẵn cho các yêu cầu này.

### VII.7 Đạo đức & công bằng

- Không có chế tài tự động; thí sinh có quyền khiếu nại; người xem xét lần hai độc lập.
- Đo FRR/FAPH theo nhóm (giới tính, tông màu da, kính, khẩu trang, khăn trùm đầu…), công bố trong model card.
- Thí sinh được biết rõ những gì bị giám sát (trang minh bạch); không giám sát ngoài khung giờ thi.
- Hỗ trợ thí sinh khuyết tật thay vì phạt các hành vi do khuyết tật gây ra.

---

## Phần VIII — Hiệu năng, khả năng mở rộng & độ tin cậy

### VIII.1 Mục tiêu mức dịch vụ (SLO)

| Chỉ số | Mục tiêu |
|---|---|
| API đọc p95 | ≤ 200 ms |
| API ghi p95 | ≤ 400 ms |
| WebSocket fan-out p95 | ≤ 300 ms |
| Cảnh báo đầu–cuối p95 | ≤ 2 s (tức thời) · ≤ 5 s (kéo dài) |
| Xem trực tiếp WebRTC | độ trễ ≤ 1 s |
| Sẵn sàng của Core trong khung giờ thi | ≥ 99,9% |
| Edge khi mất kết nối Core | tiếp tục giám sát & ghi hình; store-and-forward ≥ 8 giờ |

### VIII.2 Kỹ thuật tối ưu theo tầng

- **AI**: chạy GPU (CUDA/TensorRT); FP16/INT8 có kiểm định độ chính xác; batch động nhiều camera; chỉ chạy mô hình nặng trên vùng ghế có chuyển động (motion gating); lập lịch thích ứng (VI.7); mỗi mô hình **nạp đúng một lần** trong tiến trình `infer` (sửa B15); bỏ hẳn TensorFlow/DeepFace.
- **Video**: cắt clip theo segment có sẵn, không giải mã lại; xem trực tiếp qua WebRTC (1 nguồn → nhiều người xem); lưới nhiều camera dùng luồng phụ độ phân giải thấp, chỉ chuyển luồng chính khi phóng to.
- **Edge**: tiến trình + shared memory (không sao chép khung); hàng đợi có giới hạn với back-pressure — bỏ khung cũ thay vì dồn ứ (sửa B10).
- **Core**: asyncpg + connection pool; chỉ mục theo truy vấn thực; partition; materialized view cho thống kê; cache Valkey; phân trang keyset; tránh N+1; nén phản hồi.
- **Frontend**: React Server Components cho trang nặng dữ liệu; chia nhỏ bundle; ảo hóa danh sách dài; vẽ overlay bằng canvas + `requestAnimationFrame`; WebSocket tự kết nối lại có backoff.

### VIII.3 Hoạch định năng lực (ví dụ — số liệu thật đo ở P6: `docs/evaluation/performance.md` §7)

```
Video ghi liên tục (H.264 720p, 1 Mbps):        0,45 GB / giờ / camera
  1 phòng × 2 camera × 4 giờ thi/ngày            ≈ 3,6 GB / ngày
  Giữ 30 ngày (giả sử ngày nào cũng thi)         ≈ 108 GB / phòng
Dữ liệu về Core: chỉ sự kiện đổi trạng thái + tổng hợp theo phút
  40 thí sinh × 240 phút                          = 9.600 dòng signal_minute / ca / phòng
Bus sự kiện: 50 phòng × 40 thí sinh               = 2.000 thí sinh → đỉnh cỡ 2.000 msg/s, trong khả năng NATS một node
```

### VIII.4 Kiểm thử tải & độ bền

- Bộ sinh sự kiện giả lập 50 phòng × 40 thí sinh (phân phối cảnh báo gần thực tế) → k6/Locust đo API, WebSocket, CSDL.
- Soak test Edge 8 giờ (bộ nhớ, FPS, nhiệt độ GPU); soak test Core 24 giờ.
- Mục tiêu: 200 người dùng console đồng thời; không rò bộ nhớ; không mất sự kiện.

### VIII.5 Độ tin cậy

- Store-and-forward trên Edge (JetStream lưu đĩa) + sự kiện idempotent (UUIDv7) → mất mạng không mất dữ liệu, có mạng lại không bị trùng.
- Outbox pattern ở Core; retry có backoff + jitter; circuit breaker với dịch vụ ngoài.
- **Chế độ suy giảm**: mất GPU → chuyển CPU với FPS thấp hơn + báo vàng trên console; mất 1 camera → báo phòng "giảm độ phủ".
- Health/readiness probe, watchdog tự khởi động lại; khuyến nghị UPS cho Edge và Core.
- Sao lưu/khôi phục: IV.8 (RPO ≤ 15 phút, RTO ≤ 1 giờ).

---

## Phần IX — Giao diện & trải nghiệm (UI/UX)

### IX.1 Định hướng thẩm mỹ: "Scientific Mission Control"

Cảm hứng từ thiết bị đo khoa học (máy hiện sóng, máy phân tích phổ), phòng điều khiển hàng không vũ trụ, màn hình radar — **không** đi theo mẫu "glassmorphism + gradient tím" đại trà của v1:

- Nền graphite gần đen, các lớp bề mặt phân cấp bằng độ sáng thay vì đổ bóng; lưới tọa độ mảnh, góc khung kiểu HUD, đường kẻ 1 px.
- **Một màu tín hiệu chủ đạo** + bộ màu ngữ nghĩa cho trạng thái; hiệu ứng phát sáng tiết chế, chỉ dành cho trạng thái động.
- Chữ số dạng bảng (tabular numerals), nhãn chữ hoa đơn cách cỡ nhỏ, mật độ thông tin cao nhưng dễ đọc.
- **Bình thường thì tĩnh, bất thường thì nổi**: chỉ sự kiện bất thường mới có chuyển động/màu mạnh, tận dụng khả năng chú ý tiền-ý-thức của mắt người.
- Không phụ thuộc riêng màu đỏ/xanh: luôn kèm hình dạng, biểu tượng hoặc hoa văn (thân thiện với người mù màu).

Token khởi điểm (chốt trong design system ở P3.1):

| Token | Giá trị đề xuất | Dùng cho |
|---|---|---|
| `--bg-0 / --bg-1 / --bg-2` | `#06080C` / `#0B0F15` / `#111722` | Nền, bề mặt, thẻ |
| `--line` | `rgba(148,163,184,.12)` | Đường kẻ, lưới |
| `--signal` | `#3CE5D0` | Màu chủ đạo ("ion teal") |
| `--spectral` | `#8B7CFF` | Phân tích, chuỗi dữ liệu phụ |
| `--ok / --warn / --crit / --info` | `#47E79B` / `#FFB547` / `#FF4D6A` / `#5AA9FF` | Trạng thái |
| Chủ đề sáng | nền giấy `#F7F8FA`, mực `#0B1220` | Báo cáo, in ấn, cổng thí sinh |

Chữ: **bắt buộc hỗ trợ đầy đủ dấu tiếng Việt** — đề xuất *Be Vietnam Pro* (nội dung), *Chakra Petch* hoặc *Space Grotesk* (tiêu đề, nhãn HUD), *JetBrains Mono* (số liệu, mã); kiểm tra subset `vietnamese` của từng font trước khi chốt.

### IX.2 Phân công "đội skill" giao diện

| Skill | Vai trò trong dự án |
|---|---|
| `ui-ux-pro-max` | Xây design system: bảng màu, thang chữ, khoảng cách, đặc tả component, quy tắc UX |
| `frontend-design` | Thiết kế và dựng các màn hình console có bản sắc riêng, chất lượng production |
| `shadcn` | Nền component: bảng dữ liệu, dialog, form, command palette, toast |
| `dataviz` | Biểu đồ timeline, phân phối rủi ro, heatmap theo ghế, đồ thị thông đồng — nhất quán ở cả hai chủ đề sáng/tối |
| `gsap-core` + `premium-frontend-ui` | Chuyển động: HUD xuất hiện, "vũ đạo" cảnh báo, chuyển trang — có ngân sách hiệu năng |
| `design-taste-frontend` | Landing page bán sản phẩm (P7) |
| `minimalist-ui` | Cổng thí sinh và kiosk: tối giản, trấn an, không gây áp lực |
| Browser pane | QA trực quan: chụp màn hình desktop/tablet/mobile, kiểm tra tương tác thật |

### IX.3 Danh mục màn hình

| # | Màn hình | Người dùng | Thành phần chính |
|---|---|---|---|
| 1 | Đăng nhập · 2FA · quên mật khẩu | Tất cả | Form, TOTP, cảnh báo bảo mật |
| 2 | **Command Center — tường đa phòng** | Trưởng điểm | Lưới phòng, sức khỏe thiết bị, số cảnh báo chờ, bản đồ điểm thi |
| 3 | **Phòng thi trực tiếp** | Giám thị, Trưởng điểm | Lưới camera WebRTC + overlay; sơ đồ ghế tô màu rủi ro realtime; bản sao số 3D của phòng (React Three Fiber); radar RF |
| 4 | **Theo dõi thí sinh** | Giám thị | Video phóng to, các làn tín hiệu (góc đầu, hiện diện, vật thể, âm thanh), lịch sử |
| 5 | **Hàng đợi xử lý (Triage)** | Giám thị, Trưởng điểm | Danh sách ưu tiên; phím tắt J/K (di chuyển), C (xác nhận), D (bác bỏ), E (chuyển cấp) |
| 6 | **Không gian điều tra vụ việc** | Trưởng điểm, Hội đồng | Phát lại đồng bộ đa camera; làn thời gian sự kiện kiểu phần mềm dựng phim; xem song song ghế bên cạnh; huy hiệu "bằng chứng toàn vẹn"; giải thích đóng góp xác suất; quyết định và bình luận |
| 7 | Kỳ thi & ca thi | Khảo thí | Lịch, trạng thái, mã đề, hồ sơ chính sách |
| 8 | **Trình chỉnh sơ đồ phòng & xếp chỗ** | Khảo thí | Kéo-thả ghế/lối đi, chạy bộ tối ưu, báo cáo ràng buộc, xuất PDF sơ đồ |
| 9 | Phân công giám thị | Khảo thí | Ma trận người × ca, giải thích khi vô nghiệm, cân bằng tải |
| 10 | Thí sinh & đăng ký khuôn mặt | Khảo thí, Thí sinh | Nhập Excel, đồng ý, chụp có hướng dẫn chất lượng + liveness |
| 11 | Kiosk check-in | Thí sinh | Quét QR/CCCD, xác thực, hiển thị ghế — chữ lớn, tối giản |
| 12 | Thiết bị & hiệu chuẩn | Org Admin | Danh sách camera/edge/cảm biến, wizard hiệu chuẩn, công cụ DORI |
| 13 | Báo cáo & phân tích | Khảo thí, Hội đồng | Báo cáo liêm chính, đồ thị thông đồng, heatmap theo ghế, xu hướng |
| 14 | Biên bản & khiếu nại | Hội đồng, Thí sinh | Biên bản PDF, luồng khiếu nại |
| 15 | Quản trị | Org Admin, Kiểm toán | Người dùng/vai trò, chính sách lưu giữ, nhật ký + xác minh toàn vẹn, model registry |
| 16 | **Proctor PWA (điện thoại giám thị)** | Giám thị | Thông báo đẩy + rung, vị trí ghế cần kiểm tra trên sơ đồ, xác nhận một chạm, chụp ảnh hiện trường |
| 17 | Cổng thí sinh | Thí sinh | Kiểm tra hệ thống, trang minh bạch giám sát, kết quả xử lý, khiếu nại |
| 18 | Landing page | Khách hàng | Giới thiệu sản phẩm, demo, liên hệ |

### IX.4 UX tối ưu cho giám thị

- Cảnh báo luôn mở đúng **thời điểm** trong clip (pre-roll 5 giây), kèm khung khoanh vùng.
- Vụ việc "nhìn bài" hiển thị **song song hai ghế** liên quan.
- Một vụ việc = một thẻ (đã gộp), không spam; âm báo khác nhau theo mức độ.
- Mọi thao tác xử lý làm được bằng bàn phím; mục tiêu **≤ 10 giây** cho một thao tác xác nhận/bác bỏ.
- Đo khả dụng bằng **SUS** (System Usability Scale) với giám thị thật, mục tiêu ≥ 75.

### IX.5 Trải nghiệm thí sinh

Tối giản, trấn an; giải thích rõ hệ thống giám sát gì và vì sao; chế độ thi thử trước kỳ thi; hỗ trợ người khuyết tật; tiếng Việt là ngôn ngữ chính.

### IX.6 Tiếp cận & quốc tế hóa

WCAG 2.2 mức AA (tương phản, điều hướng bàn phím, nhãn cho trình đọc màn hình); tôn trọng `prefers-reduced-motion`; chế độ tương phản cao; next-intl (vi/en); thời gian lưu UTC, hiển thị Asia/Ho_Chi_Minh.

### IX.7 Kiến trúc frontend

Next.js App Router · TypeScript strict · client API sinh tự động từ OpenAPI · TanStack Query (dữ liệu từ server) · Zustand (trạng thái giao diện) · react-hook-form + zod · WebSocket client tự kết nối lại và đăng ký lại kênh · Storybook (catalog component) · Vitest + Playwright + kiểm thử hồi quy hình ảnh.

---

## Phần X — Kiểm thử & đảm bảo chất lượng

| Tầng | Công cụ | Mục tiêu |
|---|---|---|
| Unit (domain, thuật toán, fusion) | pytest, Hypothesis | Coverage ≥ 80%; kiểm thử thuộc tính: mọi lời giải xếp chỗ thỏa mọi ràng buộc cứng, phép gộp khoảng bảo toàn tổng độ dài… |
| Integration | Testcontainers (PostgreSQL, Valkey, NATS, S3) | Repository, outbox, RLS, ràng buộc `EXCLUDE` |
| Contract API | Schemathesis từ OpenAPI | Không lỗi 5xx với dữ liệu ngẫu nhiên; mọi route đều yêu cầu xác thực |
| Hồi quy AI | Replay harness + bộ "video vàng" | Sự kiện đầu ra không lệch quá dung sai giữa các phiên bản |
| Frontend | Vitest, Testing Library, Storybook | Component và hook |
| E2E | Playwright | Các luồng F1–F6 |
| Tải & độ bền | k6/Locust, soak test | Đạt SLO Phần VIII |
| Bảo mật | Bandit, Semgrep, OWASP ZAP, pip-audit, npm audit, Trivy, gitleaks | 0 lỗi Critical/High |
| Hỗn loạn (chaos) | Kịch bản ngắt mạng, tắt dịch vụ, đầy đĩa, mất GPU | Không mất dữ liệu, tự hồi phục |
| UAT | Pilot với giám thị thật | SUS ≥ 75, thu phản hồi có cấu trúc |

**Cổng chất lượng trong CI** (PR đỏ thì không merge): ruff, mypy, pytest + coverage, ESLint, tsc, Vitest, Playwright (luồng chính), quét bảo mật, build image. Quy ước Conventional Commits; PR template có checklist; review bắt buộc (kết hợp `/code-review`).

---

## Phần XI — DevOps & vận hành

- **Môi trường**: `dev` (Compose trên laptop) → `staging` (bản sao on-prem thu nhỏ) → `production` (on-prem tại trường).
- **Image Docker**: `api`, `worker`, `web`, `edge-agent` (biến thể CPU / CUDA / Jetson) cùng các dịch vụ hạ tầng.
- **Phát hành**: Semantic Versioning, CHANGELOG tự động, image có chữ ký, migration expand/contract, feature flag cho tính năng R&D.
- **Quan sát**: OpenTelemetry trace xuyên suốt (API → NATS → worker); metrics (FPS/luồng, độ trễ suy luận, độ sâu hàng đợi, tỷ lệ cảnh báo, nhiệt độ GPU); log JSON → Loki; dashboard Grafana; cảnh báo vận hành qua email/Telegram.
- **Runbook**: camera mất kết nối, edge offline, GPU quá nhiệt, đầy ổ đĩa, khôi phục CSDL, xoay vòng khóa, sự cố bảo mật.

---

## Phần XII — Lộ trình thực hiện chi tiết (P0 → P7)

### XII.1 Giả định & cách làm việc

- 2 thành viên × 15–20 giờ/tuần; Claude Code viết phần lớn mã nguồn theo từng giai đoạn; các bạn review, chạy thử, thu thập dữ liệu và **làm chủ kiến trúc** (để trả lời được mọi câu hỏi phỏng vấn).
- Gợi ý phân vai theo thế mạnh hiện có: **Thành viên A** — backend, CSDL, bảo mật, hạ tầng (P1, P6, P7.1); **Thành viên B** — giao diện, tích hợp AI, thu thập dữ liệu (P3, P4); P2 và P5 làm chung.
- Mỗi giai đoạn: (1) Claude tách danh sách công việc chi tiết từ tài liệu này → (2) làm trên nhánh tính năng, commit nhỏ, test đi kèm → (3) review (`/code-review`) → (4) **phase gate**: demo + checklist DoD + đánh dấu ✔ trong tài liệu này → bạn duyệt mới sang giai đoạn sau.

### XII.2 Chi tiết các giai đoạn

#### P0 — Khởi động & nền móng · Tuần 1 (23/11 – 29/11/2026)

- [x] P0.1 `git init` tại thư mục dự án, commit nguyên trạng v1, gắn tag `v1.0-legacy`; liên kết repo GitHub của bạn; rà soát lịch sử repo xem đã đẩy ảnh khuôn mặt/ảnh vi phạm/CSDL lên public chưa (nếu có: gỡ bằng `git filter-repo` — **chỉ làm khi bạn đồng ý**). — ✅ git init, commit v1, tag `v1.0-legacy` · ⏳ còn: liên kết repo GitHub + rà lịch sử (cần URL repo và sự đồng ý của bạn)
- [x] P0.2 Chuyển v1 vào `legacy/v1/` (vẫn chạy được để đối chiếu); dọn file thừa (`yolov8n.pt` trùng, `debug_logo.py`, `embed_logo.py`, `stderr.txt`). — ✅
- [x] P0.3 Dựng monorepo: `uv` workspace (Python 3.12), `pnpm` workspace (Node 24), cấu trúc thư mục Phần III.4; task runner `just` (chạy được trên Windows và Linux). — ✅ uv workspace (Core) + môi trường riêng Edge/ML; `justfile` 24 lệnh chạy trên PowerShell và sh (`uv run just`, `just` nằm trong nhóm dev); pnpm workspace đặt trong `apps/web` vì chỉ có một gói Node (ADR-0009)
- [x] P0.4 Chuẩn chất lượng: ruff, mypy, pytest, pre-commit, ESLint/Prettier, commitlint, EditorConfig. — ✅ ruff format/check toàn repo, **mypy strict sạch** Core (101 tệp) + Edge (49 tệp), pre-commit 15 hook (gồm gitleaks, mypy, ESLint, tsc, Conventional Commits ở `commit-msg`), EditorConfig, ESLint/Prettier cho Console
- [x] P0.5 `infra/compose/dev.yml`: PostgreSQL 16, Valkey, NATS JetStream, S3-compatible storage, MediaMTX, Mailpit; Prometheus/Grafana (profile tùy chọn). — ✅ (Prometheus/Grafana để P6)
- [x] P0.6 Cài PyTorch bản CUDA (huấn luyện) + ONNX Runtime GPU (suy luận); script kiểm tra GPU (sửa B16). — ✅ PyTorch 2.11 + CUDA 12.8 (RTX 4050) trong `ml/`; ONNX Runtime DirectML cho Edge; `argus-edge doctor`/`bench`
- [x] P0.7 GitHub Actions: lint/type/test Python & TS, build Docker, quét bảo mật (gitleaks, pip-audit, npm audit, Trivy). — ✅ `.github/workflows/ci.yml`: Core (kiểm thử tích hợp trên PostgreSQL/Valkey/S3 thật), Edge, Console (lint/kiểu/build), tài liệu `--strict`, bảo mật (gitleaks toàn lịch sử, actionlint, pip-audit, Bandit, pnpm audit, Trivy cấu hình), build 3 image + kiểm không chạy root; action ghim SHA, công cụ ghim digest; workflow phát hành chỉ đẩy/ký khi chủ kho bật
- [x] P0.8 Tài liệu: `docs/architecture/` (C4 mức 1–3 bằng Mermaid), 12 ADR (III.2), `CONTRIBUTING.md`, quy ước nhánh (trunk-based + nhánh tính năng ngắn), PR template, Definition of Done. — ✅ C4 ba mức + luồng tuần tự + triển khai + bảng khác biệt so với kế hoạch; **20 ADR** (12 theo kế hoạch + 8 quyết định phát sinh); `CONTRIBUTING.md` (nhánh, Conventional Commits, DoD), `SECURITY.md`, mẫu PR/issue, Dependabot

**Bàn giao**: một lệnh dựng toàn bộ hạ tầng; CI xanh; tài liệu kiến trúc. **DoD**: máy mới clone về chạy được hạ tầng trong ≤ 15 phút theo README.

#### P1 — Core Platform · Tuần 2–4 (30/11 – 20/12/2026)

- [x] P1.1 Khung FastAPI: cấu hình `pydantic-settings` (.env), log JSON (structlog), lỗi chuẩn RFC 9457, request-id, OpenTelemetry, health/readiness. — ✅ (OpenTelemetry để P6)
- [x] P1.2 CSDL: SQLAlchemy 2.0 async + asyncpg + Alembic; lược đồ Phần IV với đầy đủ FK, CHECK, UNIQUE, EXCLUDE; RLS đa tổ chức; dữ liệu mẫu (không dùng người thật). — ✅ RLS trên 44 bảng, ràng buộc EXCLUDE/CHECK, trigger trạng thái & chỉ-ghi-thêm
- [x] P1.3 Identity & Access: Argon2id, JWT + refresh xoay vòng, TOTP 2FA, khóa lũy tiến, rate limit, RBAC + ABAC theo phạm vi và khung giờ, khởi tạo admin bằng CLI. — ✅
- [x] P1.4 Audit log bất biến (chuỗi băm) + middleware ghi hành động nhạy cảm + API xác minh toàn vẹn. — ✅ chuỗi băm + gốc Merkle theo ngày ký Ed25519
- [x] P1.5 Crypto service: envelope AES-256-GCM, blind index, xoay vòng khóa, crypto-shredding. — ✅
- [x] P1.6 Module Tổ chức & Hạ tầng: điểm thi, phòng, sơ đồ ghế, thiết bị, vòng đời Edge node. — ✅
- [x] P1.7 Module Thí sinh: CRUD, nhập Excel/CSV có báo cáo lỗi từng dòng, consent, API đăng ký khuôn mặt (nhận embedding, lưu mã hóa). — ✅
- [x] P1.8 Module Kỳ thi: kỳ thi, ca thi (máy trạng thái), mã đề, xếp phòng, xếp chỗ, phân công (ràng buộc CSDL). — ✅
- [x] P1.9 Module Vụ việc & Bằng chứng: máy trạng thái vụ việc, S3 + URL ký + SHA-256, xem xét, khiếu nại, niêm phong Merkle + Ed25519. — ✅
- [x] P1.10 Contracts & ingestion: lược đồ sự kiện dùng chung (Phụ lục C), consumer NATS idempotent, transactional outbox. — ✅ ingest HTTPS idempotent (event_id) + transactional outbox → NATS; thêm vụ việc cấp phòng (V16) và ngưỡng P_c cho hành vi mềm
- [x] P1.11 Realtime Gateway: WebSocket có xác thực, đăng ký kênh theo ABAC, back-pressure. — ✅
- [x] P1.12 Kiểm thử: unit + integration (Testcontainers) + contract (Schemathesis); coverage domain ≥ 80%. — ✅ 161 test Core (113 đơn vị + 48 tích hợp trên PostgreSQL/S3 thật, dùng hạ tầng compose thay Testcontainers) + **kiểm thử hợp đồng Schemathesis 113/113 thao tác** (tìm và sửa 6 lỗi: 3 loại lỗi 500, đặc tả lỗi sai, ép kiểu lỏng, hiệu chuẩn suy biến lọt ngưỡng); độ phủ domain 97,7%, contracts 98,1%, analytics 97,5%, optimizer 91,3% (`docs/evaluation/quality.md`)

**Bàn giao**: API v1 có tài liệu OpenAPI; kịch bản "tạo kỳ thi → xếp chỗ → phân công → mở ca → nhận sự kiện giả lập → tạo vụ việc → xem xét → niêm phong" chạy được qua API. **DoD**: test xanh; 0 lỗi mức cao từ Bandit/Semgrep; mọi route có test 401/403.

#### P2 — Edge AI Engine v2 · Tuần 4–8 (14/12/2026 – 17/01/2027)

- [x] P2.1 `vision-core`: trừu tượng nguồn (USB/RTSP/WebRTC/file), frame bus shared memory, đồng hồ đơn điệu + NTP, sức khỏe camera (che/mờ/đóng băng/dịch chuyển). — ✅ nguồn RTSP/USB/tệp (luồng riêng, giữ khung mới nhất, tự kết nối lại) + WebRTC qua MediaMTX (WHIP → RTSP, P2.10); sức khỏe camera che/tối/mờ/đóng băng/xoay; đồng hồ đơn điệu cho khoảng thời gian, giờ thực NTP có giám sát (lệch giờ từ nhịp tim, cảnh báo Console > ±2 s, `doctor` kiểm qua tiêu đề Date); frame bus: khe khung mới nhất trong tiến trình thay bộ nhớ dùng chung — **ADR-0022** (đo: 0,0005 ms vs 1,49 ms/khung 1080p; mở rộng bằng chia nhóm phòng theo tiến trình)
- [x] P2.2 Runtime suy luận: ONNX Runtime (CUDA → DirectML → CPU), model registry, script xuất ONNX FP16, benchmark tự động. — ✅ CUDA → DirectML → CPU, manifest SHA-256, `scripts/export_yolo.py`, benchmark (FP32; FP16/TensorRT để P6)
- [ ] P2.3 Mô hình: detector người + vật thể (bản huấn luyện sẵn, fine-tune ở P4), pose, Face Landmarker (góc đầu từ ma trận biến đổi), embedding + cổng chất lượng, liveness thụ động. — ⏳ đã có YOLO11n-pose, YOLO11n/YOLO11s-ROI, FaceLandmarker (hướng đầu từ 478 điểm 3D + blendshape), YuNet+SFace có cổng chất lượng; còn liveness thụ động
- [x] P2.4 ByteTrack; công cụ hiệu chuẩn (homography mặt bàn + ngoại tham số); gán ghế Hungarian + hysteresis. — ✅ ByteTrack hai tầng, homography từ API hiệu chuẩn, Hungarian + trễ, chế độ ghế ảo khi chưa hiệu chuẩn (wizard giao diện ở P3.6)
- [x] P2.5 Lớp tín hiệu: máy trạng thái theo giây cho V01–V10 và V16; baseline cá nhân; giai đoạn ca thi. — ✅ máy trạng thái theo giây (V01–V10, V12, V16), đường cơ sở cá nhân, giai đoạn phát/làm/thu bài
- [x] P2.6 Fusion engine (log-odds suy giảm theo thời gian, trọng số cấu hình) + Incident builder + hàng đợi ưu tiên. — ✅ log-odds có bán rã + điều chỉnh theo nhu cầu đặc biệt; Core gộp vụ việc + hàng đợi ưu tiên
- [x] P2.7 Recorder: segment H.264 2 giây, ring buffer, cắt clip pre/post-roll không mã hóa lại, ghi liên tục bitrate thấp, SHA-256, tải lên qua URL ký (sửa B1). — ✅ bộ đệm vòng + clip có chú thích (dự phòng); `segments.py`: ghi liên tục `-c copy` thành đoạn MPEG-TS ~2 s (mặc định tắt, bật theo chính sách lưu giữ), vòng lưu theo tuổi + hạn mức đĩa, clip bằng chứng ghép đoạn gốc không mã hóa lại (test so từng pixel khung đầu), SHA-256, tải qua URL ký
- [x] P2.8 Uplink: NATS store-and-forward; nhận cấu hình/chính sách từ Core; heartbeat + metrics Prometheus; supervisor & chế độ suy giảm. — ✅ lưu-và-chuyển tiếp bằng SQLite + HTTPS (thay NATS ở Edge: đơn giản hơn, cùng đảm bảo), cấu hình/trạng thái ca từ Core, heartbeat, CPU fallback (metrics Prometheus để P6)
- [x] P2.9 Replay harness: chạy pipeline tất định trên video ghi sẵn → JSON sự kiện (nền tảng cho P4 và kiểm thử hồi quy). — ✅ `argus-edge replay` → JSONL sự kiện + video chú thích
- [x] P2.10 Chế độ desk-cam (CBT/Remote): WebRTC/WHIP từ trình duyệt → MediaMTX → Edge; "phát hiện đang nói" theo phổ chuyển động môi (kế thừa ý tưởng MAR của v1). — ✅ chế độ desk-cam (người chính + người thừa, detector toàn khung), hoạt động miệng; trang **Phát camera từ trình duyệt** (`/devices/<id>/capture`): token phát ngắn hạn theo đường dẫn thiết bị, WHIP vào MediaMTX (hook Core xác thực từng lần), camera chỉ bật khi bấm và tắt ngay khi dừng, không thu âm; e2e với camera giả của Chrome xác nhận MediaMTX nhận luồng (`apps/web/e2e/media.spec.ts`)

**Bàn giao**: laptop chạy Edge Agent với webcam + 1–2 điện thoại làm camera phòng; sự kiện → Core → vụ việc kèm clip. **DoD**: đo được FPS/luồng và độ trễ p95; RAM ổn định sau soak test 2 giờ; test hồi quy trên ≥ 10 video mẫu.

#### P3 — Web Console & ứng dụng · Tuần 5–10 (21/12/2026 – 31/01/2027), song song P2

- [x] P3.1 Design system (`ui-ux-pro-max`): token màu/chữ/khoảng cách/chuyển động, chủ đề sáng/tối, font tiếng Việt; Storybook. — ✅ hệ token "Scientific Mission Control" (mực đêm + tím mực tím + đỏ con dấu), sáng/tối, Be Vietnam Pro + JetBrains Mono, bảng màu biểu đồ kiểm định CVD, tương phản WCAG ≥ 4,5:1; thay Storybook bằng **Thư viện giao diện** `/design` dựng từ chính thành phần thật + ảnh chuẩn tối/sáng + axe trong e2e — **ADR-0023**
- [x] P3.2 Khung Next.js + TypeScript strict + shadcn/ui; client API sinh từ OpenAPI; i18n vi/en; đăng nhập + 2FA; command palette. — ✅ Next.js 16 + TS strict + shadcn (Base UI, preset lyra), client có kiểu sinh từ OpenAPI, đăng nhập + 2FA, bảng lệnh Ctrl+K; i18n Việt/Anh cho **màn hình thí sinh** (kiosk điểm danh, trang thi — từ điển có kiểu, `lang` theo ngôn ngữ, e2e + axe bản tiếng Anh); Console cán bộ giữ tiếng Việt theo quyết định **ADR-0024**
- [x] P3.3 Command Center: tường đa phòng → phòng (lưới WebRTC + overlay canvas + sơ đồ ghế nhiệt) → thí sinh (video + làn tín hiệu). — ✅ tường phòng (sơ đồ ghế theo mét, tô màu theo vụ việc, nháy khi có cảnh báo realtime), phòng trực tiếp (WebRTC/WHEP + sơ đồ + vụ việc); **làn tín hiệu theo phút của thí sinh** trên trang vụ việc (có mặt, lệch khỏi bài làm, xác suất hợp nhất; vạch mở vụ; bảng số liệu tương đương) qua `GET /incidents/{id}/signals` — cùng quyền ABAC với vụ việc
- [x] P3.4 Triage & Không gian điều tra: hàng đợi phím tắt, phát lại đồng bộ đa camera, làn sự kiện, huy hiệu toàn vẹn, quyết định/bình luận/chuyển cấp. — ✅ hàng đợi phím J/K + A/E/C/D tự chuyển vụ kế tiếp, giải thích "vì sao cảnh báo", bốn mắt, quyết định, khiếu nại, biên bản PDF, huy hiệu toàn vẹn SHA-256; **phát lại đồng bộ nhiều camera** (`sync-playback.tsx`: đồng hồ chung theo giờ thực, chờ góc đang tải, tua chính xác khung, 0,5×/1×/2×) — Edge cắt clip cùng khoảnh khắc từ mọi camera của phòng (đoạn ghi liên tục, một giao dịch), Core kèm tên/vị trí camera; e2e kiểm hai góc chạy cùng đồng hồ
- [x] P3.5 Lập kế hoạch thi: kỳ thi, ca thi, trình chỉnh sơ đồ phòng (kéo-thả), nhập thí sinh, đăng ký khuôn mặt có hướng dẫn chất lượng + liveness, phân công giám thị. — ✅ kỳ thi, ca thi (máy trạng thái), xếp phòng, xếp chỗ CP-SAT, phân công giám thị tối ưu, sinh sơ đồ theo lưới có xem trước, **trình kéo-thả sơ đồ** (chuột/cảm ứng/phím mũi tên, chặn ghế < 0,5 m và ra ngoài phòng ở cả Console và Core, khóa khi đã xếp chỗ), nhập Excel/CSV kiểm tra trước, đồng ý dữ liệu, đăng ký khuôn mặt có cổng chất lượng + **liveness chủ động khi chụp webcam** (3 khung nhìn thẳng/quay trái/quay phải, dùng chung bộ kiểm với kiosk; tải ảnh có sẵn thì cán bộ đối chiếu)
- [x] P3.6 Thiết bị & hiệu chuẩn: wizard vẽ đa giác ghế trên ảnh camera, kiểm tra homography, sức khỏe thiết bị. — ✅ hiệu chuẩn bằng điểm chấm trên ảnh + chiếu ngược ghế để kiểm tra, công cụ DORI có nón nhìn, sức khỏe Edge/camera, mã kích hoạt một lần
- [x] P3.7 Báo cáo & phân tích (`dataviz`): báo cáo phiên/thí sinh, biên bản PDF (HTML → PDF bằng Playwright/WeasyPrint — chạy mọi hệ điều hành, hết lỗi font Windows của B20). — ✅ biểu đồ theo hành vi/mức độ/thời gian (kèm chế độ bảng), phân tích thông đồng ω-index + đồ thị, làn tín hiệu theo phút; biên bản PDF bằng **reportlab + phông nhúng** thay HTML → PDF — đạt cùng mục tiêu (mọi hệ điều hành, hết lỗi phông B20) mà không kéo Chromium/GTK vào image (ADR-0015)
- [x] P3.8 Quản trị: người dùng/vai trò, hồ sơ chính sách, nhật ký + xác minh toàn vẹn, cấu hình lưu giữ. — ✅ người dùng/vai trò (mật khẩu tạm hiện một lần), hồ sơ chính sách (θ/t/LLR/bán rã), nhật ký + xác minh chuỗi băm, lưu giữ dữ liệu
- [x] P3.9 Proctor PWA: thông báo đẩy, định vị ghế, xác nhận nhanh, chụp ảnh hiện trường, vắng có phép. — ✅ PWA (manifest), danh sách cảnh báo nút lớn, định vị ghế, xác nhận/bỏ qua, ảnh hiện trường, âm báo + rung; **chế độ ngoại tuyến** (service worker: tài nguyên tĩnh + trang ngoại tuyến, không cache dữ liệu API; thao tác khi mất mạng xếp hàng và tự gửi đúng thứ tự khi có mạng), **giữ màn hình sáng** (Wake Lock); e2e ngoại tuyến. Web Push qua FCM/APNs **không dùng** cho on-prem — ADR-0021
- [x] P3.10 Kiosk check-in: quét QR/CCCD, xác thực 1:1 + liveness chủ động, hiển thị ghế. — ✅ kiosk số báo danh **hoặc quét mã QR trên CCCD gắn chip** (BarcodeDetector khi có, không thì jsQR; chỉ giữ số CCCD — họ tên/ngày sinh/địa chỉ bỏ ngay trên kiosk; Core tra cứu bằng blind index HMAC, nhật ký không chứa số CCCD) + 3 ảnh liveness chủ động + hiện phòng/ghế; e2e với camera giả phát mã QR tổng hợp (mã tỉnh 000 không có thật). Đọc chip NFC: P5.9
- [x] P3.11 Chuyển động (`gsap-core`, `premium-frontend-ui`) có ngân sách hiệu năng và `prefers-reduced-motion`. — ✅ chủ đích tiết chế: chỉ chuyển động có ý nghĩa bằng CSS (nhịp quét đăng nhập, ghế nháy khi có cảnh báo, mục mới trượt vào), tôn trọng prefers-reduced-motion; **quyết định không dùng GSAP** cho màn hình giám sát chạy nhiều giờ (ADR-0016)
- [x] P3.12 QA giao diện: chụp 3 kích thước màn hình bằng browser pane, kiểm tra a11y (axe), Playwright e2e + hồi quy hình ảnh. — ✅ Playwright 13 test (desktop + Pixel 7) chạy trên Core/Console production dựng tự động, **axe WCAG 2.1 AA ở 9 màn hình** (gói @axe-core/playwright cục bộ, không chèn script từ CDN), 2 ảnh chuẩn hồi quy hình ảnh; sửa 6 nhóm lỗi trợ năng tìm được (tương phản nút chính và huy hiệu mức độ, nhãn không khớp chữ hiển thị, ô chọn tệp/ô chọn thiếu tên, ARIA sai vai trò); job `e2e` trong CI

**Bàn giao**: demo trọn luồng F1–F5 qua giao diện. **DoD**: không lỗi a11y nghiêm trọng; e2e xanh; Lighthouse ≥ 90 (Performance, Accessibility) cho các trang chính.

#### P4 — Dữ liệu, huấn luyện & đánh giá khoa học · Tuần 7–10 và 13–14 (song song)

- [x] P4.1 Giao thức thu thập dữ liệu: mẫu đồng ý tham gia, ma trận kịch bản hành vi, lịch quay, phân vai tình nguyện viên. — ✅ `docs/data/protocol.md`: đạo đức/pháp lý, ma trận kịch bản + hành vi gây nhầm, cỡ mẫu theo độ rộng CI (recall ±0,05 ⇒ 139 sự kiện/hành vi; FAPH ±0,25 ⇒ 31 giờ), chia tập theo người; phiếu đồng ý chính thức do nhà trường ban hành
- [ ] P4.2 Ghi hình tại phòng học mô phỏng: mục tiêu tối thiểu ≥ 20 người, ≥ 10 giờ video. — ⏳ chưa thực hiện — cần văn bản cho phép của nhà trường và tình nguyện viên
- [ ] P4.3 Gán nhãn (CVAT/Label Studio) theo hướng dẫn; đo độ đồng thuận Cohen's κ ≥ 0,7. — ⏳ đã có hướng dẫn gán nhãn, cấu hình Label Studio, nhập CSV/Label Studio → `argus.gt.v1`, đo κ Cohen + F1 sự kiện (`argus-ml labels agreement`); chưa có dữ liệu để gán
- [ ] P4.4 Fine-tune detector cho lớp chuyên biệt + SAHI cho vật nhỏ; MLflow + DVC. — ⏳ đã có quy trình huấn luyện tái lập 7 lớp nghiệp vụ (bản ghi run.json: commit git, SHA-256, tham số) — chạy thử trên GPU thành công; SAHI (`argus_vision/sahi.py`); chưa fine-tune vì chưa có dữ liệu; dùng bản ghi run + manifest thay MLflow/DVC
- [ ] P4.5 Hiệu chuẩn fusion: hồi quy logistic → trọng số; Platt/isotonic; chọn ngưỡng theo ngân sách FAPH. — ⏳ công cụ xong (`calibration.py`: Platt/isotonic + ECE, LLR bằng hồi quy logistic có CI bootstrap, chọn ngưỡng theo ngân sách FAPH), có test; chờ dữ liệu thật để áp dụng
- [ ] P4.6 Báo cáo đánh giá: P/R/F1 từng hành vi (bootstrap 95%), FAPH, độ trễ, thông lượng (RTX 4050 và CPU), ablation, so sánh v1 vs v2, lát cắt công bằng, ROC/DET khuôn mặt, APCER/BPCER. — ⏳ báo cáo đợt 1 `docs/evaluation/report.md`: bộ tổng hợp ARGUS-SYNTH (V02, V16), khuôn mặt LFW (AUC 0,9946, EER 1,28%, TAR 98,0% @ FAR 1e-3), detector coco128 (PyTorch ↔ ONNX, 640 ↔ 320), hiệu năng GPU/CPU; chưa: hành vi tinh, ablation, v1↔v2, lát cắt công bằng, APCER/BPCER
- [x] P4.7 Model card cho từng mô hình + datasheet cho bộ dữ liệu. — ✅ model card YOLO11, YuNet+SFace, system card pipeline (`docs/model-cards/`), datasheet bộ dữ liệu

**Bàn giao**: lệnh `just eval` tái lập toàn bộ số liệu; báo cáo HTML/PDF. **DoD**: mọi con số trong README/slide mới đều trích từ báo cáo này.

#### P5 — Mô-đun chống gian lận tinh vi · Tuần 13–18 (15/02 – 28/03/2027)

- [x] P5.1 Tối ưu xếp chỗ & mã đề (CP-SAT) + giao diện + sơ đồ ghế PDF + kiểm thử thuộc tính. ✅ Sơ đồ PDF mỗi phòng (dán cửa phòng, tô nền theo mã đề) + danh sách ký tên; kiểm thử thuộc tính Hypothesis cho xếp chỗ có cặp xung đột/ghế hỗ trợ.
- [x] P5.2 Tối ưu phân công giám thị + giải thích vô nghiệm bằng tiếng Việt. ✅ (có từ P1) + kiểm thử thuộc tính: mọi lời giải thỏa ràng buộc cứng kiểm bằng bộ kiểm độc lập, vô nghiệm luôn kèm giải thích, dư người không bao giờ vô nghiệm.
- [x] P5.3 Phân tích thông đồng: nhập đáp án, quy đổi mã đề, ω-index, Benjamini–Hochberg, đồ thị thông đồng. ✅ (có từ P1/P3); phiếu làm trên ứng dụng thi nay đi chung bảng `response_sheet`.
- [x] P5.4 Âm thanh: VAD, phát hiện thì thầm (R&D), hướng nguồn âm với mic array, đổi người nói (Remote). ✅ `packages/audio-core` + tích hợp Edge (mặc định tắt, không lưu âm thô) + `argus-edge audio-replay`; đánh giá: docs/evaluation/audio.md. ⏳ Bộ nhúng ECAPA-TDNN và đánh giá trên giọng tiếng Việt thật.
- [x] P5.5 Vô tuyến: firmware ESP32 (BLE + Wi-Fi probe), gateway, baseline/delta, định vị RSSI + Kalman; (tùy chọn) SDR đo năng lượng băng uplink. ✅ `apps/rf-sensor` (mã nguồn firmware, băm MAC tại chỗ), `packages/rf-core`, gateway Edge + `rf-sim`/`rf-replay`; đánh giá mô phỏng: docs/evaluation/rf.md. ⏳ Biên dịch/nạp và đo trên phần cứng thật; SDR chưa làm.
- [ ] P5.6 Exam Client (Tauri) cho CBT/Remote: kiosk, danh sách đen tiến trình, phát hiện máy ảo/remote desktop/đa màn hình, clipboard, quay màn hình, hiệu chuẩn ánh nhìn 5 điểm, nhịp gõ phím; chế độ "nhẹ" chỉ cần trình duyệt. ✅ Chế độ nhẹ trên trình duyệt (`/exam`: phiếu trả lời tự lưu, nộp bài có audit, telemetry, nhịp gõ chỉ thống kê thời gian) + tác tử Python `apps/exam-agent` (tiến trình cấm, máy ảo, RDP, đa màn hình, đếm clipboard). ⏳ Bản Tauri, webcam tự giám sát, hiệu chuẩn ánh nhìn.
- [x] P5.7 Công cụ bố trí camera theo DORI. ✅ (có từ P1).
- [x] P5.8 (R&D) Watermark đề thi & công cụ truy vết lộ đề. ✅ `packages/watermark` (DCT trải phổ + kênh DC, đồng bộ theo ô, ước lượng tỉ lệ, CRC-32) + sổ đăng ký bản in + `argus-watermark trace`; đánh giá: docs/evaluation/watermark.md. ⏳ Nắn phối cảnh ảnh chụp điện thoại, thử in–quét thật.
- [ ] P5.9 (Tùy chọn) Đọc chip CCCD qua NFC (chuẩn ICAO 9303, có xác thực thụ động chữ ký chip) trên kiosk Android. ⏳ Chưa làm — cần thiết bị Android có NFC.

**Bàn giao**: từng mô-đun bật/tắt được theo hồ sơ chính sách, có test, tài liệu và kịch bản demo riêng.

#### P6 — Gia cố: bảo mật, hiệu năng, độ tin cậy, tuân thủ · Tuần 19–21 (29/03 – 18/04/2027)

- [x] P6.1 Rà soát mô hình mối đe dọa STRIDE; checklist OWASP ASVS L2; quét ZAP; tự kiểm thử xâm nhập theo checklist; sửa toàn bộ lỗi mức cao. — ✅ `docs/security/` (threat-model, asvs-l2, pentest-report): Bandit, pip-audit, pnpm audit, gitleaks, Schemathesis, ZAP 0 FAIL; 25 phát hiện qua cả P6, 0 Critical/High chưa xử lý
- [x] P6.2 mTLS edge↔core (step-ca), ký image (cosign), SBOM. — ✅ mTLS bằng CA tích hợp trong Core (thay step-ca, lý do trong `docs/security/mtls.md`), đầu-cuối qua Caddy 8/8; Dockerfile Core/Web gia cố, SBOM CycloneDX/SPDX, Trivy 0 CRITICAL/0 có bản sửa, cosign ký + chứng thực SBOM, workflow phát hành keyless (`docs/security/supply-chain.md`)
- [x] P6.3 Hiệu năng: profiling (py-spy, Nsight), TensorRT/FP16/INT8 có kiểm định độ chính xác, bộ lập lịch water-filling, kiểm thử tải k6/Locust, soak test 8 giờ; báo cáo năng lực. — ✅ py-spy (Edge + Core), FP16/INT8 kiểm định trên coco128, bộ lập lịch đổ nước + phản hồi AIMD, Locust (480 người dùng: 0 lỗi), soak 30 + 20 phút, `docs/evaluation/performance.md`. **Chưa làm:** Nsight, TensorRT, soak 8 giờ liên tục
- [x] P6.4 Độ tin cậy: chaos test (ngắt mạng edge, tắt Core, đầy đĩa, mất GPU); diễn tập sao lưu/khôi phục. — ✅ mất mạng/Core ngừng: 0 mất, 0 trùng, gửi bù 0,5–5,5 s; mất GPU ⇒ tự chuyển CPU; đầy đĩa ⇒ ngưỡng + xóa bản cục bộ sau xác minh; diễn tập sao lưu/khôi phục kiểm chứng kiểm toán + niêm phong (`docs/ops/`)
- [x] P6.5 Gói tuân thủ: DPIA, thông báo quyền riêng tư, mẫu đồng ý, quy trình yêu cầu của chủ thể dữ liệu, job lưu giữ/xóa, làm mờ người không liên quan khi xuất bằng chứng. — ✅ `docs/compliance/` (theo Luật 91/2025/QH15, NĐ 356/2025/NĐ-CP — cần pháp chế rà soát); API + trang quản trị xuất/xóa dữ liệu thí sinh (giữ pháp lý, chứng nhận xóa); gói bằng chứng làm mờ (Edge gửi vùng chủ thể)

**Bàn giao**: báo cáo bảo mật (0 lỗi Critical/High), báo cáo hiệu năng & năng lực, bộ runbook.

#### P7 — Đóng gói, thử nghiệm thực tế & hồ sơ · Tuần 22–24 (19/04 – 09/05/2027)

- [x] P7.1 Bộ cài on-prem (Docker Compose + image Edge), trình thiết lập ban đầu, trang tài liệu (MkDocs Material): hướng dẫn quản trị, giám thị, lắp đặt. — ✅ `deploy/onprem` (compose production: Caddy TLS + cổng mTLS Edge + cổng URL ký, mạng nội bộ, container chỉ đọc, image ghim digest; trình cài `install.sh`/`install.ps1`), `argus setup env|models|init|admin|check` (21 test đơn vị + 2 tích hợp), image Edge CPU/CUDA (CUDA FP16 pose 6,9 ms), bộ cài Edge Windows (Task Scheduler, ACL, log xoay vòng), nghiệm thu tự động 30 bước; trang tài liệu `mkdocs build --strict` sạch. **DoD đo được**: bản sao mã nguồn mới, BuildKit không bộ đệm — build 142 s + cài 34 s + nghiệm thu 30/30 trong 34 s; Edge Windows 26 s (chưa đo thời gian cài Docker trên máy sạch thật).
- [x] P7.2 Landing page bán sản phẩm (`design-taste-frontend`), video demo, pitch deck. — ✅ `apps/landing` (tĩnh, không tài nguyên ngoài; phần tương tác "Sửa một chữ, niêm phong vỡ" tính SHA-256/Merkle RFC 9162 trên trình duyệt, đối chiếu khớp Core), ảnh Console thật với dữ liệu mô phỏng (`scripts/showcase.py`, `scripts/capture_screens.mjs`), pitch deck 13 slide (Artifact Slides), kịch bản video 3 phút (`docs/product/demo-video.md`); **video demo dựng tự động** từ Console thật trên dữ liệu tổng hợp (`uv run just demo-video` → MP4 1920×1080 1 phút 43 giây, phụ đề tiếng Việt, 7 cảnh, chỉ dùng số đã đo). Bản có lời dẫn quay tay theo kịch bản vẫn để ngỏ.
- [ ] P7.3 Pilot (UAT) tại một phòng học/phòng máy của trường — **chỉ khi có văn bản cho phép và đồng ý của người tham gia**; đo SUS với giám thị; thu số liệu vận hành thật. — ⏳ **Bộ thí điểm đã sẵn** (`docs/pilot`: kế hoạch chế độ bóng, đơn đề nghị, phiếu đồng ý, 36 kịch bản UAT, bảng hỏi SUS + `scripts/sus_score.py`, mẫu báo cáo). Chưa thí điểm: cần văn bản cho phép và đồng ý của người tham gia.
- [x] P7.4 GitHub: README chuyên nghiệp (kiến trúc, ảnh chụp, benchmark, license), release `v2.0.0`, CHANGELOG, bài viết kỹ thuật; cập nhật CV (Phụ lục F). — ✅ README, `CHANGELOG.md`, `LICENSE` (AGPL-3.0), `THIRD_PARTY_NOTICES.md`, `docs/articles/argus-ky-thuat.md`, Phụ lục F điền số đã đo; thẻ `v2.0.0` chỉ tạo cục bộ (chưa đẩy lên GitHub — cần chủ dự án duyệt).

**DoD**: cài mới trên máy sạch ≤ 30 phút theo tài liệu; có báo cáo pilot.

### XII.2b Trạng thái thực hiện (cập nhật 29/11/2026)

| Hạng mục | Kết quả đo/kiểm chứng |
|---|---|
| Core API (P0–P1) | 79 test unit + integration qua trên PostgreSQL 16 thật (RLS, mã hóa, audit, luồng Edge → vụ việc → niêm phong) |
| Thư viện thị giác + Edge (P2) | 59 test qua (47 đơn vị có đáp án tổng hợp, 4 tích hợp mô hình ONNX thật, 8 Edge: SQLite, uplink, clip H.264, replay đầu-cuối) |
| Độ trễ suy luận — RTX 4050 Laptop (DirectML) | pose@640 **10,3 ms** · detect@640 **11,0 ms** · ROI@320 **4,5 ms** (trung vị, 40 lần) |
| Độ trễ suy luận — i7-13620H (CPU) | pose@640 32,2 ms · detect@640 29,2 ms · ROI@320 23,7 ms |
| Chạy thử đầu–cuối (`scripts/e2e_edge.py`) | Core thật + Edge thật trên GPU: đúng 2 vụ việc kỳ vọng (V02 gắn đúng ghế A2 + thí sinh; V16 cấp phòng), 4/4 bằng chứng VERIFIED (Core tự băm lại), 0 thư chết, 0 vụ việc ngoài kịch bản |
| Báo giả phát hiện & đã sửa | V10 kích hoạt khi hai người đứng sát nhau (ảnh mẫu) ⇒ thêm khoảng cách tối thiểu 1,8 × bề rộng vai + yêu cầu tay vươn ra |
| Web Console (P3) | 25 trang, build production sạch; typecheck + ESLint sạch; chạy với Core thật (vụ việc, clip bằng chứng, xếp chỗ, sơ đồ); QA ở 375/768/1440 px, sáng/tối |
| Lỗi bảo mật–trải nghiệm phát hiện khi QA | Tải lại trang đúng lúc làm mới phiên ⇒ Core coi là dùng lại token và đăng xuất người dùng ⇒ thêm ân hạn 20 s (cùng trình duyệt, kế nhiệm chưa dùng), vẫn thu hồi cả họ khi dùng lại thật; có test |
| Lỗi cấu hình phát hiện khi QA | Mẫu `reports/` trong .gitignore nuốt cả mã nguồn `apps/web/**/reports/` (không commit được, Tailwind không quét) ⇒ neo mẫu runtime vào đúng thư mục dữ liệu |
| Bộ kiểm chứng tổng hợp ARGUS-SYNTH v1 (P4) | 9 video, 10,8 phút qua đúng `argus-edge replay`: 6/6 sự kiện đúng (5 V16 + 1 V02), 0 cảnh báo sai (FAPH cận trên 95% ≤ 16,6/giờ do thời lượng ngắn), độ trễ V16 2,4–5,6 s, V02 8,8 s |
| Xác thực khuôn mặt trên LFW (P4) | 6000 cặp: AUC 0,9946, EER 1,28%, TAR 98,0% @ FAR 1e-3, chính xác 10-fold 99,03% ± 0,43%; tại ngưỡng 0,363: FAR 0,10%, FRR 2,1% |
| Detector trên coco128 (P4) | ONNX ≈ PyTorch ở lớp người (mAP50 0,782 vs 0,786); điện thoại giảm 0,258 → 0,060 khi thu ảnh 640 → 320 (chỉ 8 mẫu, nhiễu lớn) ⇒ căn cứ cho soi ROI |
| Âm thanh (P5.4, dữ liệu tổng hợp) | Silero VAD F1 0,962–0,973 ở SNR 0–20 dB (VAD năng lượng 0,994 ở 20 dB nhưng 0,806 ở ≤ 5 dB); hướng nguồn mảng Ø20 cm sai số trung vị 1,0–2,7° (RT60 0,3–0,7 s), một mảng chỉ khoanh 6–7,5 ghế; giọng thứ hai: EER cửa sổ 3 s 0,056, bắt 90,6% câu 6 s và 74% câu 3 s của người khác, 0 cảnh báo sai trong 0,4 giờ lời nói (cận trên 95%: 7,5/giờ) |
| Vô tuyến (P5.5, mô phỏng) | 4 cảm biến, che khuất 3 dB: sai số định vị trung vị 1,20 m, ghế thật trong 3 ghế gần nhất 57%; phát hiện điện thoại bật sau giờ thi 20/20 lượt sau 60 s, 0 cảnh báo sai trong 60 phút chỉ có thiết bị nền |
| Watermark đề thi (P5.8, trang đề tổng hợp) | PSNR 41,8 dB, SSIM 0,976; truy đúng bản in 6/6 lượt với JPEG 30–90, nhiễu, đổi tương phản, đổi cỡ, cắt còn 25% mỗi cạnh, chụp màn hình lan truyền (tỉ lệ lạ + cắt + JPEG), in–quét mô phỏng; 0/15 nhận nhầm trên trang không có watermark. Xoay 1° chưa nắn thẳng: 0/6 ⇒ cần bước nắn phối cảnh |
| Ứng dụng thi & tác tử máy thi (P5.6) | Kiểm chứng trên trình duyệt với Core thật: telemetry → vụ việc không cần Edge, phiếu tự lưu, nộp bài khóa phiếu + ghi audit; trang thi tách khỏi phiên nhân viên; tác tử Python gửi telemetry về Core thành công |
| Lỗi phát hiện & đã sửa ở P5 | (1) Telemetry chỉ gửi trạng thái ENDED ⇒ không bao giờ mở được vụ việc, và đòi phòng phải có Edge ⇒ thi từ xa không ghi nhận gì; (2) token phiên thi báo hiệu lực 4 giờ nhưng thực tế hết sau 1 giờ ⇒ hạn theo giờ kết thúc ca + 30 phút; (3) mẫu `models/` trong .gitignore nuốt gói ORM `apps/api/src/argus_api/db/models` ⇒ các commit P0–P4 thiếu mã này, nay neo về `/models/`; (4) bộ mô phỏng cộng cùng một chuỗi nhiễu cho mọi mic ⇒ làm sai đánh giá hướng nguồn, đã sửa trước khi báo cáo |
| Kiểm thử sau P5 | Core 102 (gồm 5 kiểm thử thuộc tính Hypothesis), Edge 95 (thị giác + âm thanh + vô tuyến), ML 13; web typecheck + ESLint + build production sạch (build đã bắt lỗi điều kiện tách trang thi khớp nhầm `/exams` của Console — đã sửa) |
| Bảo mật (P6.1–6.2) | 25 phát hiện tự kiểm thử (2 Cao, 10 Trung bình, 9 Thấp, 4 thông tin) — đều đã xử lý hoặc chấp nhận có lý do; mTLS đầu-cuối 8/8 kịch bản (gồm chứng chỉ CA lạ, header giả, chứng chỉ của Edge khác); image Core/Web: 0 CRITICAL, 0 lỗ hổng có bản sửa, ký cosign, 3/3 ca giả mạo bị từ chối |
| Hiệu năng Edge (P6.3) | FP16 = FP32 về độ chính xác (mAP50-95 0,5052), mặc định khi có GPU; INT8 CPU nhanh hơn ~30%, −2,7 điểm mAP; một tiến trình 6 camera × 7,3 khung/s, bão hòa ~55 khung/s; 2 tiến trình 64,7 khung/s; lỗi DirectML ≥ 4 camera đã sửa |
| Hiệu năng Core (P6.3) | Image phát hành 4 worker: 480 người dùng mô phỏng (50 phòng, mức "bão") 182 yêu cầu/s, 0 lỗi; sửa deadlock ingest, log lộ biến cục bộ, pool CSDL vượt max_connections |
| Độ tin cậy (P6.4) | Chaos mất mạng 30 s + Core ngừng 25 s: 543/543 sự kiện, không trùng, gửi bù 5,5 s / 0,5 s; sao lưu trực tuyến 51 MB trong 6 s, khôi phục 10 s, kiểm toán 12.411 bản ghi + niêm phong + bằng chứng đều khớp |
| Kiểm thử sau P6 | Core 122, Edge + thị giác + âm thanh + vô tuyến 117, ML 13; web typecheck + ESLint + build production sạch |
| Kiểm thử trước phát hành 2.0.0 (30/11/2026) | Core 192 (138 đơn vị + 54 tích hợp trên PostgreSQL/S3 thật) + hợp đồng Schemathesis **115/115 thao tác** ở cả 6 và 50 ví dụ/thao tác; Edge 127; ML 13; e2e Playwright **22/22** + axe WCAG 2.1 AA; mypy strict Core 102 + Edge 50 tệp, ruff, ESLint, tsc, Prettier sạch; build production Console sạch; MkDocs `--strict` sạch; pip-audit Core/Edge, pnpm audit, bandit: 0 lỗ hổng; gitleaks toàn bộ lịch sử: 0 bí mật; actionlint sạch |
| CI GitHub Actions lần đầu (Ubuntu, 30/11/2026) | Phát hiện và đã sửa 3 lỗi mà máy Windows không lộ: Core **treo vô hạn** lúc khởi động khi NATS chưa chạy (nats-py thử lại mãi từ lần nối đầu) ⇒ chờ tối đa 5 s rồi nối nền; mypy trên Linux (`ctypes.WinDLL`); 23 test (tác tử máy thi, watermark, SUS) nằm ngoài `testpaths` nên chưa từng chạy, một test hỏng vì ghi cứng phiên bản |

Lưu ý trung thực: số đo độ chính xác hành vi (P/R/F1, FAPH) CHƯA có — cần bộ dữ liệu ghi hình có nhãn ở P4;
các ngưỡng hiện tại là giá trị khởi điểm do chuyên gia đặt, sẽ hiệu chuẩn bằng dữ liệu.

### XII.2c Hạng mục còn mở — điều kiện để hoàn tất (cập nhật 30/11/2026)

58/67 hạng mục đã xong. Chín hạng mục còn lại **không thể hoàn tất chỉ bằng mã nguồn**: chúng cần dữ liệu thật có
người tham gia, thiết bị, giấy phép hoặc chuỗi công cụ ngoài dự án. Phần làm được bằng mã đã làm sẵn để khi có điều
kiện chỉ còn chạy.

| Hạng mục | Đã sẵn sàng | Còn thiếu (chặn bởi) | Việc cần làm khi có điều kiện |
|---|---|---|---|
| P2.3 liveness **thụ động** | Liveness **chủ động** (quay đầu theo hiệu lệnh) ở kiosk và đăng ký webcam; cổng chất lượng ảnh | Mô hình chống giả mạo có giấy phép dùng thương mại + bộ dữ liệu tấn công trình diện (ảnh in, màn hình, mặt nạ) để đo APCER/BPCER — không triển khai mô hình chưa đo | Thu bộ PAD tại trường (có đồng ý), đo APCER/BPCER theo ISO/IEC 30107-3, chỉ bật khi đạt ngưỡng |
| P4.2 ghi hình phòng mô phỏng | Quy trình dữ liệu (`docs/data/protocol.md`), phiếu đồng ý, bộ tổng hợp ARGUS-SYNTH | Văn bản cho phép của nhà trường + tình nguyện viên (≥ 20 người, ≥ 10 giờ) | Ghi theo protocol, lưu theo chính sách dữ liệu |
| P4.3 gán nhãn | Hướng dẫn gán nhãn, cấu hình Label Studio, nhập CSV/Label Studio, đo κ Cohen + F1 sự kiện | Dữ liệu của P4.2 | Hai người gán độc lập, κ ≥ 0,7 |
| P4.4 fine-tune detector | Quy trình huấn luyện tái lập 7 lớp (đã chạy thử GPU), SAHI, manifest + bản ghi run | Dữ liệu có nhãn của P4.3 | Huấn luyện, so với bản gốc trên tập giữ lại |
| P4.5 hiệu chuẩn fusion | Platt/isotonic + ECE, LLR bằng hồi quy logistic có CI bootstrap, chọn ngưỡng theo ngân sách FAPH | Dữ liệu có nhãn | Chạy `calibration.py`, cập nhật hồ sơ chính sách |
| P4.6 báo cáo đánh giá đầy đủ | Báo cáo đợt 1 (tổng hợp, LFW, coco128, hiệu năng), công cụ bootstrap/FAPH | Dữ liệu có nhãn cho P/R/F1 từng hành vi, lát cắt công bằng, APCER/BPCER | Bổ sung các mục còn trống của `docs/evaluation/report.md` |
| P5.6 phần còn lại | Chế độ nhẹ trên trình duyệt (song ngữ), tác tử Python (tiến trình cấm, máy ảo, RDP, đa màn hình, clipboard) | Bản Tauri cần chuỗi công cụ Rust + ký ứng dụng (ADR-0018 hoãn); webcam tự giám sát/hiệu chuẩn ánh nhìn cho thi từ xa cần đánh giá pháp lý và dữ liệu để đo sai số | Quyết định có làm thi từ xa có webcam hay không trước khi làm |
| P5.9 đọc chip CCCD qua NFC | Quét mã QR trên CCCD gắn chip (P3.10), blind index tra cứu | Máy Android có NFC + thư viện ICAO 9303 có xác thực thụ động | Ứng dụng kiosk Android đọc chip, gửi số CCCD như luồng QR |
| P7.3 thí điểm (UAT) | Bộ thí điểm đủ (kế hoạch chế độ bóng, đơn, phiếu đồng ý, 36 kịch bản UAT, SUS + `scripts/sus_score.py`) | Văn bản cho phép + đồng ý của người tham gia | Chạy chế độ bóng một ca, đo SUS, báo cáo |

### XII.3 Biểu đồ Gantt

```mermaid
gantt
    title ARGUS v2 - Lộ trình dự kiến (dời theo ngày duyệt)
    dateFormat YYYY-MM-DD
    axisFormat %d/%m
    section Nền móng
    P0 Khởi động và nền móng         :p0, 2026-11-23, 7d
    section Lõi hệ thống
    P1 Core Platform                 :p1, 2026-11-30, 21d
    M1 Core API                      :milestone, m1, 2026-12-20, 0d
    P2 Edge AI Engine v2             :p2, 2026-12-14, 35d
    M2 AI đầu cuối                   :milestone, m2, 2027-01-17, 0d
    section Giao diện
    P3 Web Console và ứng dụng       :p3, 2026-12-21, 42d
    M3 Demo Day 1                    :milestone, m3, 2027-01-31, 0d
    section Khoa học dữ liệu
    P4a Thu thập - gán nhãn - huấn luyện :p4a, 2027-01-04, 28d
    Nghỉ Tết (đệm)                   :crit, tet, 2027-02-01, 14d
    P4b Hiệu chuẩn và báo cáo đánh giá :p4b, 2027-02-15, 14d
    section Nâng cao
    P5 Mô-đun chống gian lận tinh vi :p5, 2027-02-15, 42d
    M4 Khoa học và nâng cao          :milestone, m4, 2027-03-28, 0d
    section Phát hành
    P6 Gia cố bảo mật và hiệu năng   :p6, 2027-03-29, 21d
    P7 Đóng gói - pilot - hồ sơ      :p7, 2027-04-19, 21d
    M5 Phát hành v2.0                :milestone, m5, 2027-05-09, 0d
```

### XII.4 Mốc nghiệm thu

| Mốc | Ngày dự kiến | Tiêu chí |
|---|---|---|
| M1 — Core API | 20/12/2026 | Kịch bản API đầu–cuối P1 chạy được; bảo mật xác thực hoàn chỉnh |
| M2 — AI đầu–cuối | 17/01/2027 | Camera thật → sự kiện → vụ việc kèm clip toàn vẹn; số đo FPS/độ trễ |
| M3 — Demo Day 1 | 31/01/2027 | Trọn luồng qua giao diện mới (trước Tết) |
| M4 — Khoa học & nâng cao | 28/03/2027 | Báo cáo đánh giá tái lập; tối ưu xếp chỗ, thông đồng, âm thanh, RF chạy được |
| M5 — Phát hành v2.0 | 09/05/2027 | Gia cố xong, bộ cài, pilot, hồ sơ CV |

### XII.5 Đường cắt MVP (khi cần nộp sớm, ≈ 14 tuần)

P0 + P1 + P2 + P3 (các mục 3.1–3.5, 3.7) + P4 rút gọn (5 giờ video, 3 hành vi chủ lực: điện thoại, rời chỗ, nhìn bài) + P5.1 (xếp chỗ & mã đề) + P6.1 (bảo mật thiết yếu). Các mô-đun còn lại giữ trong lộ trình phiên bản kế tiếp.

---

## Phần XIII — Quản trị rủi ro

| # | Rủi ro | Khả năng | Ảnh hưởng | Biện pháp giảm thiểu |
|---|---|---|---|---|
| R1 | Phạm vi quá lớn so với thời gian | Cao | Cao | Đường cắt MVP, timebox từng giai đoạn, phase gate |
| R2 | Thiếu dữ liệu huấn luyện/đánh giá thực tế | Cao | Cao | Thu thập sớm (P4 chạy song song từ tuần 7), dữ liệu công khai + tổng hợp |
| R3 | Báo động giả cao làm mất niềm tin | TB | Cao | Human-in-the-loop, baseline cá nhân, hiệu chuẩn, ngân sách FAPH |
| R4 | GPU 6 GB hạn chế khi huấn luyện | TB | TB | Mô hình cỡ n/s, mixed precision, Colab/Kaggle |
| R5 | Rủi ro pháp lý với dữ liệu sinh trắc | TB | Cao | Đồng ý riêng, tối thiểu hóa, DPIA, hỏi ý kiến pháp lý trước pilot |
| R6 | License AGPL của YOLO khi thương mại hóa | Chắc chắn nếu bán đóng nguồn | TB | Kiến trúc độc lập mô hình; bản mở AGPL; phương án Apache-2.0 |
| R7 | Phần cứng camera đa dạng | TB | TB | Chuẩn RTSP/ONVIF, wizard hiệu chuẩn, kiểm tra sức khỏe camera |
| R8 | Phát triển trên Windows, triển khai trên Linux | TB | TB | Docker cho mọi thứ, WSL2, CI chạy Linux |
| R9 | Phải học nhiều công nghệ mới (FastAPI, React/TS, Docker) | Cao | TB | Học theo giai đoạn, tài liệu đi kèm code, Claude giải thích từng phần khi làm |
| R10 | Lo ngại giám sát quá mức từ thí sinh/nhà trường | TB | TB | Minh bạch, tối thiểu dữ liệu, không AI cảm xúc, quyền khiếu nại |
| R11 | Không được phép pilot tại trường | TB | TB | Xin phép sớm từ tuần đầu; dự phòng phòng học mô phỏng với tình nguyện viên |
| R12 | Trùng mùa thi cuối kỳ/Tết làm chậm tiến độ | Cao | TB | Đã đệm 2 tuần Tết; ưu tiên phần lõi trước mùa thi |

---

## Phần XIV — Các quyết định cần bạn chốt

| # | Quyết định | Đề xuất | Phương án khác |
|---|---|---|---|
| D1 | Cách tiếp cận | **Xây kiến trúc mới**, v1 lưu ở `legacy/` | Nâng cấp dần trên Flask (nhanh lúc đầu nhưng mang theo mọi giới hạn nền) |
| D2 | Thứ tự chế độ | **Hall + CBT Lab trước**, Remote ở P5 | Remote trước (gần v1 hơn nhưng ít khác biệt trên thị trường) |
| D3 | Ngăn xếp công nghệ | **FastAPI + PostgreSQL + Next.js/TypeScript** (III.3) | Toàn Python (FastAPI + HTMX): dễ hơn nhưng giao diện kém ấn tượng |
| D4 | License mã nguồn | **Công khai AGPL-3.0** cho bản CV | Đóng nguồn → phải thay YOLO hoặc mua license ngay từ đầu |
| D5 | Ngân sách phần cứng | **Gói khuyến nghị (~2–5 triệu đồng)** | Gói 0 đồng (laptop + điện thoại cũ) hoặc gói nâng cao (+ Jetson) |
| D6 | Tên sản phẩm | **ARGUS** | Tên khác do bạn đặt |
| D7 | Thời hạn | Lộ trình ≈ 24 tuần | Nếu có hạn chót (nộp hồ sơ, xin việc) → áp dụng đường cắt MVP |
| D8 | Pilot tại trường | Xin phép sớm | Chỉ dùng phòng học mô phỏng |
| D9 | Repo GitHub | Cho biết đường dẫn repo để liên kết lịch sử và rà soát dữ liệu nhạy cảm đã đẩy lên | Tạo repo mới |

---

## Phụ lục A — Ma trận truy vết (vấn đề v1 → giải pháp → giai đoạn)

| Vấn đề | Giải pháp trong ARGUS | Giai đoạn |
|---|---|---|
| B1 | Recorder theo segment + cắt clip theo vụ việc | P2.7 |
| B2 | Xác thực 1:1 với thí sinh của ghế/ca + liveness + tái xác thực | P2.3, P3.10 |
| B3 | Mẫu khuôn mặt nằm trong CSDL mã hóa, không cache file; xóa bằng crypto-shredding | P1.5, P1.7 |
| B4, B5 | Máy trạng thái ca thi; Edge chỉ ghi vào ca `IN_PROGRESS` được cấp phép | P1.8, P2.8 |
| B6 | Frontend mới + e2e test | P3 |
| B7 | Hành vi thiết kế lại với tín hiệu đa nguồn + hiệu chuẩn | P2.5, P4.5 |
| B8 | `timestamptz` UTC, hiển thị Asia/Ho_Chi_Minh | P1.2, P3 |
| B9 | Xem trực tiếp qua MediaMTX (1 nguồn → nhiều người xem); pipeline tách khỏi HTTP | P2, P3.3 |
| B10, B17 | Mô hình tiến trình + hàng đợi có giới hạn, không chia sẻ trạng thái giữa thread | P2.1 |
| B11 | Mọi ngưỡng tính theo giây | P2.5 |
| B12 | Fusion log-odds có hiệu chuẩn | P2.6, P4.5 |
| B13, B14 | Detector chuyên biệt + ROI + danh sách vật được phép + vùng tay thay cho "thấy tay" | P2.5, P4.4 |
| B15, B16 | Chỉ ONNX Runtime, chạy GPU, mỗi mô hình nạp một lần | P0.6, P2.2 |
| B18, B19 | Ma trận biến đổi MediaPipe + ngoại tham số camera + baseline cá nhân + gaze hiệu chuẩn | P2.3, P5.6 |
| B20 | Lockfile + Docker + PDF từ HTML | P0, P3.7 |
| S1–S5 | Xác thực/ủy quyền mọi endpoint, WebSocket có xác thực, WebRTC có token, đăng ký thiết bị thay endpoint mở | P1.3, P1.11, P2.8 |
| S6 | Không tài khoản mặc định; admin tạo bằng CLI + bắt buộc 2FA | P1.3 |
| S7, S8 | Redirect nội bộ; rate limit, khóa lũy tiến, 2FA | P1.3, P3.2 |
| S9 | RBAC/ABAC + audit chuỗi băm | P1.3, P1.4 |
| S10 | Lỗi RFC 9457, không lộ chi tiết | P1.1 |
| S11 | Uvicorn sau reverse proxy Caddy với TLS thật | P0.5, P6 |
| S12 | Mã hóa trường, consent, lưu giữ/xóa, DPIA | P1.5, P1.7, P6.5 |
| S13 | SHA-256 + Merkle + Ed25519 + chuỗi lưu giữ | P1.9 |
| S14 | Xóa có điều phối (CSDL + object storage) + crypto-shredding | P1.5 |
| S15 | React tự escape + CSP nghiêm ngặt | P3, P6.1 |
| A1–A8 | Kiến trúc Core/Edge, mô hình nghiệp vụ, PostgreSQL, WebRTC, event bus, cấu hình theo môi trường | P1, P2 |
| M1–M9 | Bộ dữ liệu + đánh giá tái lập, detector chuyên biệt, liveness, âm thanh, pose/tracking, bỏ AI cảm xúc, fusion hiệu chuẩn, DORI, công bằng | P2, P4, P5 |
| E1–E8 | CI/CD, Docker, git + dọn repo, design system, tài liệu kiến trúc, quan sát | P0, P3, P6, P7 |

## Phụ lục B — Danh mục API chính (tiền tố `/api/v1`)

| Nhóm | Endpoint | Mô tả |
|---|---|---|
| Xác thực | `POST /auth/login` · `POST /auth/mfa/verify` · `POST /auth/refresh` · `POST /auth/logout` | Đăng nhập hai bước, xoay vòng token |
| Tổ chức | `/sites` · `/rooms` · `PUT /rooms/{id}/layout` · `/devices` · `POST /edge-nodes:activate` | Hạ tầng phòng thi |
| Hiệu chuẩn | `POST /rooms/{id}/calibrations` · `GET /rooms/{id}/coverage` | Homography, bản đồ DORI |
| Thí sinh | `/candidates` · `POST /candidates:import` · `POST /candidates/{id}/consents` · `POST /candidates/{id}/enrollments` | Hồ sơ, đồng ý, đăng ký khuôn mặt |
| Kỳ thi | `/exams` · `/exams/{id}/sessions` · `POST /sessions/{id}:allocate-seats` · `POST /exams/{id}:assign-proctors` · `POST /sessions/{id}/transitions` | Lập kế hoạch, tối ưu (chạy nền, trả mã công việc), chuyển trạng thái |
| Check-in | `POST /sessions/{id}/check-ins` | Xác thực 1:1 + liveness |
| Giám sát | `WS /ws` (kênh `room:{id}`, `session:{id}`, `alerts:{scope}`) · `GET /live/{room_id}/token` · `POST /sessions/{id}/permitted-absences` | Realtime, token WebRTC, vắng có phép |
| Vụ việc | `GET /incidents` (lọc theo trạng thái, phòng, mức độ) · `POST /incidents/{id}/reviews` · `POST /incidents/{id}:escalate` · `POST /incidents/{id}/appeals` | Xử lý, chuyển cấp, khiếu nại |
| Bằng chứng | `GET /evidence/{id}/url` · `GET /evidence/{id}:verify` · `GET /sessions/{id}/evidence-package` | URL ký, xác minh, gói bằng chứng |
| Phân tích | `POST /exams/{id}/responses:import` · `POST /exams/{id}:collusion-analysis` · `GET /exams/{id}/integrity-report` | Hậu kiểm |
| Báo cáo | `GET /incidents/{id}/minutes.pdf` · `GET /sessions/{id}/report.pdf` | Biên bản, báo cáo |
| Quản trị | `/users` · `/roles` · `/policy-profiles` · `/retention-policies` · `GET /audit?verify=true` | Quản trị & kiểm toán |
| Edge (mTLS) | `GET /edge/config` · NATS subject `argus.{org}.{site}.{room}.events` | Cấu hình & sự kiện |

## Phụ lục C — Lược đồ sự kiện (ví dụ)

```json
{
  "schema": "argus.detection_event.v1",
  "event_id": "0193a4f2-7c1e-7b3a-9d2e-4f5a6b7c8d9e",
  "edge_node": "edge-a101",
  "seq": 48213,
  "org_id": "…", "site_id": "…", "room_id": "…", "session_id": "…",
  "seat_id": "B4", "track_id": 17, "candidate_id": "…",
  "behavior": "V04_PHONE_USE",
  "state": "ACTIVE",
  "ts_start": "2026-12-15T01:31:02.120Z",
  "ts_end": null,
  "confidence": 0.87,
  "log_lr": 2.31,
  "features": { "object": "phone", "in_hand": true, "duration_s": 4.4, "camera_ids": ["cam-02"] },
  "evidence": [
    { "type": "clip", "storage_key": "evidence/…/c-48213.mp4", "sha256": "9f2c…" }
  ],
  "model_versions": { "detector": "argus-det-0.3.1", "pose": "rtmpose-m-1.0", "fusion": "fusion-0.2.0" }
}
```

`event_id` dùng UUIDv7 (sắp xếp được theo thời gian, khử trùng khi gửi lại); `seq` tăng đơn điệu theo từng Edge để phát hiện mất gói.

## Phụ lục D — Phần cứng tham khảo

| Gói | Thiết bị | Ước tính chi phí |
|---|---|---|
| **Tối thiểu** | Laptop hiện có (RTX 4050) + 1–2 điện thoại cũ làm camera IP (ứng dụng IP Webcam/RTSP) | 0 đ |
| **Khuyến nghị** (phòng thi mô phỏng) | 2 camera IP hỗ trợ RTSP/ONVIF · 3 bo mạch ESP32 · 1 micro USB đa hướng hoặc mic array · 1 tablet/điện thoại cũ làm kiosk | ≈ 2–5 triệu đồng |
| **Nâng cao** | NVIDIA Jetson Orin Nano Super Developer Kit (giá công bố 249 USD) làm Edge thật · RTL-SDR · camera 8 MP | thêm ≈ 8–12 triệu đồng |

> Giá chỉ mang tính tham khảo, cần khảo sát lại khi mua.

## Phụ lục E — Thuật ngữ

| Thuật ngữ | Giải thích |
|---|---|
| Edge (biên) | Máy tính đặt gần camera, xử lý ngay tại chỗ |
| Human-in-the-loop | Con người đưa ra quyết định cuối cùng |
| FAPH | Số cảnh báo sai trên mỗi thí sinh-giờ |
| FAR / FRR | Tỷ lệ chấp nhận nhầm / từ chối nhầm khi xác thực khuôn mặt |
| APCER / BPCER | Tỷ lệ tấn công giả mạo lọt qua / người thật bị từ chối (ISO/IEC 30107-3) |
| Liveness | Kiểm tra người thật, chống ảnh hoặc video giả |
| ROI | Vùng quan tâm trong khung hình |
| Homography | Phép biến đổi giữa hai mặt phẳng (ảnh camera ↔ sơ đồ phòng) |
| Hungarian | Thuật toán gán tối ưu, độ phức tạp O(n³) |
| CP-SAT | Bộ giải bài toán ràng buộc của Google OR-Tools |
| Hysteresis | Hai ngưỡng bật/tắt khác nhau để tránh nhấp nháy |
| Log-odds | Logarit tỷ lệ cược — cho phép cộng dồn bằng chứng một cách có cơ sở xác suất |
| Brier score / ECE | Thước đo độ hiệu chuẩn của xác suất dự đoán |
| FDR | Tỷ lệ phát hiện sai khi kiểm định nhiều giả thuyết cùng lúc |
| Merkle tree | Cây băm cho phép kiểm chứng toàn vẹn từng phần tử |
| RLS | Row-Level Security — cách ly dữ liệu theo từng hàng |
| mTLS | TLS hai chiều, cả hai bên đều có chứng chỉ |
| WebRTC / WHIP | Truyền video thời gian thực / giao thức đẩy luồng WebRTC |
| SAHI | Suy luận theo ô cắt để phát hiện vật nhỏ |
| ONNX / TensorRT | Định dạng mô hình trung lập / bộ tăng tốc suy luận của NVIDIA |
| DPIA | Đánh giá tác động xử lý dữ liệu cá nhân |
| DORI | Mức mật độ điểm ảnh: Detect / Observe / Recognize / Identify |
| TRL | Mức sẵn sàng công nghệ (thang 1–9) |
| SUS | Thang đo khả dụng hệ thống (0–100) |

## Phụ lục F — Gợi ý mô tả trên CV

> Chỉ điền số sau khi có báo cáo đánh giá ở P4/P6 — không dùng số ước đoán. **Cập nhật 29/11/2026 (P7.4):** các số
> dưới đây đã đo, kèm nguồn; mục detector chuyên biệt **chưa có số** (chưa có dữ liệu phòng thi thật — cần thí điểm P7.3)
> nên được viết lại theo đúng những gì đã làm. Không thêm số nào chưa có trong báo cáo.

- Thiết kế và xây dựng **ARGUS**, nền tảng giám sát liêm chính thi cử đa lớp (edge-AI + core on-prem, con người quyết
  định): một máy Edge xử lý **6 luồng camera × 7,3 khung/giây** trên GPU laptop RTX 4050 (suy luận tư thế **6,9 ms**/khung
  với CUDA FP16); độ trễ cảnh báo p95 **8,0 giây** trên bộ kiểm chứng tổng hợp ARGUS-SYNTH
  (`docs/evaluation/performance.md`, `docs/evaluation/report.md`).
- Xây dựng quy trình dữ liệu và đánh giá khoa học (giao thức thu thập, hướng dẫn gán nhãn, đánh giá mức sự kiện với
  khoảng tin cậy Wilson/bootstrap, hiệu chỉnh Platt/isotonic) và hợp nhất bằng chứng log-odds có bán rã; tối ưu mô hình
  FP16 **giữ nguyên mAP50-95 (0,5052)** và INT8 nhanh hơn **28–37%** trên CPU. *Chưa có: detector chuyên biệt (điện
  thoại, đồng hồ, tai nghe, phao) trên dữ liệu tự xây — chờ dữ liệu thí điểm.*
- Xây dựng bộ tối ưu xếp chỗ/phân bổ mã đề và phân công giám thị bằng **CP-SAT**: xếp **1.000 thí sinh / 43 phòng trong
  1,9 giây** (43/43 tối ưu, 0 vi phạm), phân công **407 giám thị cho 756 phòng-buổi (3.000 thí sinh) tối ưu trong 0,3 giây** (trước đó: không ra lời giải sau 145 giây), có giải thích khi vô
  nghiệm (`docs/evaluation/optimizer.md`).
- Thiết kế kiến trúc bảo mật: mã hóa trường dữ liệu (envelope AES-256-GCM), audit log chuỗi băm + Merkle ký Ed25519,
  mTLS bằng CA nội bộ, RBAC/ABAC theo khung giờ, Row-Level Security 44 bảng; đối chiếu OWASP ASVS L2, kiểm thử xâm nhập
  25 phát hiện, 0 mức nghiêm trọng/cao còn mở; hồ sơ tuân thủ Luật Bảo vệ dữ liệu cá nhân 2025 (mẫu, cần pháp chế rà soát).
- Xây dựng phân tích thông đồng hậu kiểm (ω-index + Benjamini–Hochberg) và chuỗi lưu giữ bằng chứng kiểm chứng độc lập
  được; độ tin cậy đã thử bằng chaos test: **0 sự kiện mất, 0 trùng** khi mất mạng/tắt máy chủ giữa ca; Core **480 người
  dùng, 182 yêu cầu/giây, 0 lỗi**.
- Đóng gói bản cài on-prem một lệnh (Docker Compose, trình thiết lập sinh khóa, không tài khoản mặc định): từ mã nguồn
  tới khi **nghiệm thu tự động 30/30** trong khoảng 6 phút trên máy phát triển (`docs/install/onprem.md`).

## Phụ lục G — Tài liệu tham khảo

- Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 — [thuvienphapluat.vn](https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Luat-Bao-ve-du-lieu-ca-nhan-2025-so-91-2025-QH15-625628.aspx)
- Nghị định 356/2025/NĐ-CP hướng dẫn Luật Bảo vệ dữ liệu cá nhân — [vbpl.moj.gov.vn](https://vbpl.moj.gov.vn/TW/Lists/vbpq/Attachments/187276/ND.356.2025.doc)
- Ultralytics — điều khoản license AGPL-3.0/Enterprise — [ultralytics.com/license](https://www.ultralytics.com/license); thông cáo ra mắt YOLO26 (14/01/2026) — [businesswire.com](https://www.businesswire.com/news/home/20260114168538/en)
- Regulation (EU) 2024/1689 — EU AI Act — [eur-lex.europa.eu](https://eur-lex.europa.eu/eli/reg/2024/1689/oj)
- IEC 62676-4 — Video surveillance systems, application guidelines (DORI).
- ISO/IEC 30107-3 — Biometric presentation attack detection, testing and reporting.
- NIST SP 800-63B — Digital Identity Guidelines (Authentication).
- OWASP ASVS và OWASP Top 10 (2021).
- Wollack, J. A. (1997). A nominal response model approach for detecting answer copying. *Applied Psychological Measurement*.
- Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate. *Journal of the Royal Statistical Society, Series B*.
- Zhang, Y. et al. (2022). ByteTrack: Multi-Object Tracking by Associating Every Detection Box. *ECCV*.
- Akyon, F. C. et al. (2022). Slicing Aided Hyper Inference and Fine-tuning for Small Object Detection. *ICIP*.
- Deng, J. et al. (2019). ArcFace: Additive Angular Margin Loss for Deep Face Recognition. *CVPR*.
- Google OR-Tools — CP-SAT Solver.

---

### Lịch sử tài liệu

| Phiên bản | Ngày | Nội dung |
|---|---|---|
| 1.0 | 22/11/2026 | Bản đầu tiên: đánh giá hiện trạng + kiến trúc mục tiêu + lộ trình — chờ duyệt |
| 1.1 | 29/11/2026 | Đánh dấu tiến độ P0–P7 theo kết quả thực hiện, bổ sung số đo kiểm chứng (XII.2b) |
| 1.2 | 30/11/2026 | Hoàn thiện trước phát hành 2.0.0: P2.1, P2.7, P3.1, P3.2, P3.4, P3.5 xong (ADR-0022–0024); 58/67 hạng mục; mục XII.2c ghi điều kiện cho 9 hạng mục còn mở |
