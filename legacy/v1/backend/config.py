"""
╔══════════════════════════════════════════════════════════╗
║  config.py — CẤU HÌNH TẬP TRUNG CHO TOÀN BỘ HỆ THỐNG  ║
║                                                          ║
║  Mọi tham số điều chỉnh được đặt ở đây để dễ thay đổi  ║
║  mà không cần sửa code logic bên trong các module.      ║
╚══════════════════════════════════════════════════════════╝

Cách dùng:
    import config
    config.CAMERA_INDEX       → 0 (chỉ số webcam)
    config.RISK_SCORE_WEIGHTS → dict trọng số vi phạm

Thiết kế:
    Dùng module-level constants (hằng số ở cấp module) thay vì class
    → Python tự động cache, không cần khởi tạo object, import rất nhanh.
"""
import os  # Thư viện chuẩn để thao tác với đường dẫn và thư mục

# ══════════════════════════════════════════════════════════
#  THÔNG TIN ỨNG DỤNG
# ══════════════════════════════════════════════════════════

APP_NAME        = "AI Exam Proctoring System"   # Tên hiển thị trên console
APP_VERSION     = "2.0.0"                        # Phiên bản — dùng Semantic Versioning
APP_DESCRIPTION = "Hệ thống giám sát thi cử thông minh bằng AI"

# os.path.abspath(__file__) → lấy đường dẫn tuyệt đối của file config.py
# os.path.dirname(...)      → lấy thư mục chứa file đó
# → BASE_DIR = D:\DU-AN-CAMERA\backend  (thư mục chứa toàn bộ code Python + data)
# Tất cả data (violations, face_db, data, reports) đều nằm trong backend/
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ══════════════════════════════════════════════════════════
#  FLASK — WEB FRAMEWORK
# ══════════════════════════════════════════════════════════

# SECRET_KEY dùng để ký cookie session (Flask-Login, flash messages)
# os.environ.get(...) → đọc từ biến môi trường nếu có (production an toàn hơn)
# Nếu không có biến môi trường, dùng giá trị mặc định (chỉ dùng khi dev/demo)
SECRET_KEY = os.environ.get("SECRET_KEY", "proctoring-secret-key-change-in-production")

# ══════════════════════════════════════════════════════════
#  DATABASE — SQLITE
# ══════════════════════════════════════════════════════════

# os.path.join → nối đường dẫn đúng với mọi hệ điều hành (Windows/Linux/Mac)
# Kết quả: D:\DU-AN-CAMERA\data\proctoring.db
DATABASE_PATH = os.path.join(BASE_DIR, "data", "proctoring.db")

# ══════════════════════════════════════════════════════════
#  CAMERA
# ══════════════════════════════════════════════════════════

CAMERA_INDEX      = 0                              # 0 = webcam mặc định, 1 = camera thứ 2
DROIDCAM_WIFI_URL = "http://192.168.1.x:4747/video" # URL stream từ app DroidCam qua WiFi
USE_WIFI          = False                           # True → dùng DroidCam WiFi; False → webcam USB
CAMERA_WIDTH      = 640                             # Độ rộng frame (pixel) — 640x360 tiết kiệm 75% RAM/CPU so với 1280x720
CAMERA_HEIGHT     = 360                             # Độ cao frame (pixel) — Vẫn giữ tỉ lệ 16:9 chuẩn rộng

# ══════════════════════════════════════════════════════════
#  PHONE CAMERA — Camera điện thoại góc rộng
# ══════════════════════════════════════════════════════════
# Điện thoại mở http://<IP>:5000/phone → tự bật cam sau
# gửi frame JPEG lên POST /phone/upload mỗi ~66ms (15 FPS)

PHONE_CAM_ENABLED    = True   # Bật/tắt tính năng phone cam
PHONE_YOLO_ENABLED   = True   # Chạy YOLO trên frame điện thoại (phát hiện vật thể góc rộng)
PHONE_CAM_QUALITY    = 70     # Chất lượng JPEG khi relay stream [0..100]
PHONE_TIMEOUT_SEC    = 5      # Giây không nhận frame → coi phone đã ngắt kết nối

# IP Webcam app (Android) — cài miễn phí trên Play Store
# Mở app → nhấn "Start server" → thấy URL dạng http://192.168.1.x:8080
# Điền URL vào đây hoặc nhập trực tiếp trên Dashboard
PHONE_IPWEBCAM_URL   = ""     # VD: "http://192.168.1.20:8080"  — để "" nếu chưa dùng

# ══════════════════════════════════════════════════════════
#  THƯ MỤC LƯU TRỮ
# ══════════════════════════════════════════════════════════

# Tất cả đường dẫn đều tính từ BASE_DIR để portable (có thể chạy trên bất kỳ máy nào)
VIOLATION_DIR = os.path.join(BASE_DIR, "violations")   # Lưu ảnh/video bằng chứng vi phạm
FACE_DB_DIR   = os.path.join(BASE_DIR, "face_db")      # Lưu ảnh khuôn mặt thí sinh đã đăng ký
DATA_DIR      = os.path.join(BASE_DIR, "data")          # Lưu file database SQLite
REPORT_DIR    = os.path.join(BASE_DIR, "reports")       # Lưu báo cáo đã xuất (future use)

# ══════════════════════════════════════════════════════════
#  NGƯỠNG PHÁT HIỆN VI PHẠM
# ══════════════════════════════════════════════════════════
# Các giá trị này quyết định độ nhạy của hệ thống.
# Giảm → nhạy hơn (nhiều cảnh báo). Tăng → ít nhạy hơn (ít false positive).

ALERT_COOLDOWN      = 5    # giây: khoảng thời gian tối thiểu giữa 2 lần alert cùng loại
                            # Tránh spam cùng 1 cảnh báo liên tiếp → UX tốt hơn

NO_FACE_THRESHOLD   = 30   # frame: số frame liên tiếp không thấy mặt → cảnh báo NO_FACE
                            # @30fps → 30 frame ≈ 1 giây (tránh false positive khi nhấp mắt)

LOOK_AWAY_THRESHOLD = 15   # frame: số frame liên tiếp HEAD quay lệch → cảnh báo HEAD_TURNED

HEAD_YAW_LIMIT      = 25   # độ: góc Yaw tối đa trước khi cảnh báo HEAD_TURNED
                            # Yaw = góc quay trái-phải. 25° ≈ nhìn lệch sang bên rõ ràng

HEAD_PITCH_DOWN_LIMIT = 22 # độ: góc Pitch tối đa trước khi cảnh báo cúi đầu quá sâu (cúi xuống chép bài)

GAZE_LIMIT          = 0.55 # tỷ lệ [0..1]: gaze score tối đa trước khi cảnh báo LOOKING_AWAY
                            # 0 = nhìn thẳng hoàn toàn, 1 = nhìn lệch tối đa
                            # Tăng từ 0.45 → 0.55 để giảm false positive khi camera
                            # đặt hơi lệch so với mắt nhìn (rất phổ biến trong thực tế)

GAZE_FRAMES         = 10   # frame: số frame liên tiếp gaze > GAZE_LIMIT → mới cảnh báo LOOKING_AWAY
                            # Tránh false positive do nhấp mắt hoặc nhìn liếc ngắn

EMOTION_INTERVAL    = 5    # giây: khoảng thời gian giữa 2 lần phân tích cảm xúc
                            # DeepFace tốn CPU → chạy thưa để không ảnh hưởng FPS

LIP_MAR_THRESHOLD   = 0.35 # Mouth Aspect Ratio: ngưỡng phân biệt miệng mở/đóng
                            # MAR = (khoảng cách dọc) / (khoảng cách ngang của miệng)
                            # ~0.1-0.2 = miệng đóng, ~0.4+ = miệng mở rõ

LIP_MOVEMENT_FRAMES = 20   # frame: số frame liên tiếp có MAR > threshold → cảnh báo LIP_MOVEMENT

# ══════════════════════════════════════════════════════════
#  YOLO — OBJECT DETECTION
# ══════════════════════════════════════════════════════════

YOLO_MODEL      = "yolov8n.pt"  # "n" = nano, model nhỏ nhất (6MB) — nhanh nhất trên CPU
                                  # Các lựa chọn khác: yolov8s.pt, yolov8m.pt (lớn hơn, chính xác hơn)
YOLO_CONFIDENCE = 0.5             # Ngưỡng confidence tối thiểu để chấp nhận một detection
                                  # 0.5 = 50% tin cậy. Hạ xuống → phát hiện nhiều hơn nhưng nhiều false positive

# Bộ lọc class COCO — chỉ phát hiện các vật thể này, bỏ qua phần còn lại (80 class)
# Key = class ID trong dataset COCO, Value = tên hiển thị
YOLO_TARGET_CLASSES = {
    67: "cell phone",   # Điện thoại di động — vi phạm NGUY HIỂM nhất
    73: "book",         # Sách, tài liệu — vật thể cần theo dõi
    63: "laptop",       # Máy tính xách tay
    76: "scissors",     # Kéo — dụng cụ bất thường trong phòng thi
    84: "book",         # Một số phiên bản COCO đánh class book ở 84
}

# ══════════════════════════════════════════════════════════
#  VIDEO RECORDER — GHI CLIP VI PHẠM
# ══════════════════════════════════════════════════════════

VIOLATION_CLIP_SECONDS = 8    # Độ dài video clip khi ghi vi phạm (giây)
                               # = FPS * SECONDS frame trong buffer
VIOLATION_CLIP_FPS     = 15   # FPS khi lưu video clip vi phạm
                               # 15 FPS vừa đủ mượt, file nhỏ hơn 30 FPS

# ══════════════════════════════════════════════════════════
#  FACE RECOGNITION — NHẬN DIỆN KHỔ MẶT
# ══════════════════════════════════════════════════════════

FACE_MATCH_THRESHOLD      = 0.6   # Ngưỡng confidence tối thiểu để xác nhận danh tính
                                    # Confidence = 1 - cosine_distance
                                    # 0.6 = 60% → nếu thấp hơn → UNKNOWN_FACE

FACE_RECOGNITION_INTERVAL = 10    # giây: thực hiện verify khuôn mặt mỗi 10 giây
                                    # DeepFace VGG-Face tốn thời gian → không verify mỗi frame

# ══════════════════════════════════════════════════════════
#  RISK SCORE — HỆ THỐNG ĐIỂM RỦI RO TỔNG HỢP (0–100)
# ══════════════════════════════════════════════════════════
# Mỗi vi phạm cộng thêm điểm vào Risk Score.
# Điểm tự giảm dần (decay) khi không vi phạm.
# Ý tưởng: tương tự credit score trong ngân hàng.

RISK_SCORE_WEIGHTS = {
    "NO_FACE":          15,   # Mất mặt khỏi camera — nghiêm trọng
    "MULTIPLE_FACES":   20,   # Có người khác trong khung hình — rất nghiêm trọng
    "PHONE_DETECTED":   25,   # Điện thoại — vi phạm nặng nhất (+25 điểm)
    "UNKNOWN_FACE":     20,   # Khuôn mặt không khớp với thí sinh đã đăng ký
    "HEAD_TURNED":       8,   # Quay đầu nhẹ — cảnh báo
    "HEAD_DOWN":         8,   # Cúi đầu quá sâu
    "LOOKING_AWAY":      5,   # Nhìn lệch khỏi màn hình — nhẹ nhất
    "HAND_DETECTED":    10,   # Tay xuất hiện bất thường
    "LIP_MOVEMENT":      7,   # Có khẩu hình thì thầm
    "OBJECT_DETECTED":  10,   # Vật thể lạ (sách, laptop...) trừ điện thoại
    "PHONE_CAM_PHONE":  25,   # Điện thoại phát hiện từ camera góc rộng (+25 điểm)
    "PHONE_CAM_LAPTOP": 15,   # Laptop phát hiện từ camera góc rộng (+15 điểm)
    "PHONE_CAM_BOOK":   12,   # Sách/Phao thi phát hiện từ camera góc rộng (+12 điểm)
    "PHONE_CAM_OBJECT": 10,   # Vật thể lạ từ camera góc rộng (+10 điểm)
}

# Decay factor: mỗi 30 frame bình thường, risk_score *= 0.98
# Ví dụ: score=50 → sau 30 frame → 50*0.98=49 → tiếp → 49*0.98=48.02...
# Tốc độ giảm: ở 30fps, giảm ~36%/phút khi không vi phạm
RISK_SCORE_DECAY = 0.98   # Hệ số decay (0 < decay < 1)
RISK_SCORE_MAX   = 100    # Điểm tối đa — score không vượt quá 100

# ══════════════════════════════════════════════════════════
#  TÀI KHOẢN ADMIN MẶC ĐỊNH
# ══════════════════════════════════════════════════════════

DEFAULT_ADMIN_USERNAME = "admin"     # Tài khoản mặc định khi khởi tạo DB lần đầu
DEFAULT_ADMIN_PASSWORD = "admin123"  # Mật khẩu — được hash bcrypt trước khi lưu DB
                                      # THAY ĐỔI trong môi trường production!

# ══════════════════════════════════════════════════════════
#  TỰ ĐỘNG TẠO THƯ MỤC NẾU CHƯA TỒN TẠI
# ══════════════════════════════════════════════════════════
# Chạy ngay khi import config → đảm bảo các thư mục cần thiết luôn có sẵn
# exist_ok=True → không báo lỗi nếu thư mục đã tồn tại
for _d in [VIOLATION_DIR, FACE_DB_DIR, DATA_DIR, REPORT_DIR]:
    os.makedirs(_d, exist_ok=True)
