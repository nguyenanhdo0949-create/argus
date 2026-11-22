"""
╔══════════════════════════════════════════════════════════╗
║  app.py — ENTRY POINT CHÍNH CỦA HỆ THỐNG               ║
║                                                          ║
║  Đây là file đầu tiên được chạy: `python app.py`        ║
║  Khởi tạo Flask app, SocketIO, đăng ký routes,          ║
║  và cung cấp MJPEG video stream từ camera.              ║
╚══════════════════════════════════════════════════════════╝

Kiến trúc tổng quan:
    Camera (OpenCV) → gen_frames() → FrameProcessor → SocketIO → Browser

Chạy:
    .venv312\\Scripts\\activate
    python app.py
    Mở browser: http://localhost:5000  |  Đăng nhập: admin / admin123
"""

# ── Thiết lập biến môi trường TRƯỚC KHI import bất kỳ thư viện AI nào ──
# Lý do: TensorFlow/protobuf đọc biến này khi load lần đầu
import os
import torch  # Preload torch runtime to prevent Windows paging file WinError 1455

# ROOT_DIR = thư mục gốc dự án (DU-AN-CAMERA/), cha của backend/
# os.path.abspath(__file__) → D:\DU-AN-CAMERA\backend\app.py
# dirname → D:\DU-AN-CAMERA\backend
# dirname lần 2 → D:\DU-AN-CAMERA
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"
# Tắt tối ưu hóa oneDNN của TensorFlow — tránh warning rác trong console
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"

# ── Thư viện chuẩn ──
import cv2         # OpenCV: xử lý camera, encode JPEG
import time        # Đo thời gian, sleep
import logging     # Ghi log ra console
import threading   # Thread timeout cho gen_frames
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

# ── Modules nội bộ của dự án ──
import config   # Tất cả cấu hình tập trung (camera index, ngưỡng, v.v.)
import database # CRUD functions cho SQLite database

# ── Flask và extensions ──
from flask import Flask, Response, send_from_directory, render_template
# Flask      → web framework chính
# Response   → tạo HTTP response tùy chỉnh (dùng cho MJPEG stream)
# send_from_directory → serve file tĩnh từ thư mục (ảnh vi phạm, face_db)

from flask_socketio import SocketIO
# SocketIO → thư viện WebSocket cho Flask
# Cho phép server "đẩy" data xuống browser mà không cần browser request trước
# Dùng để cập nhật Risk Score, vi phạm, status real-time

# ── Auth và routes (Flask Blueprints) ──
from auth import auth_bp, login_manager
# auth_bp      → Blueprint xử lý /login, /logout
# login_manager → Flask-Login manager (session management)

from flask_wtf.csrf import CSRFProtect
# CSRFProtect: bảo vệ form POST khỏi tấn công CSRF
# Tự thêm/kiểm tra token ẩn trong tất cả form HTML

from routes.dashboard import dashboard_bp  # Blueprint cho trang /dashboard
from routes.admin     import admin_bp      # Blueprint cho /admin (quản lý thí sinh, phiên thi)
from routes.api       import api_bp        # Blueprint cho /api (REST JSON endpoints)
from routes.report    import report_bp     # Blueprint cho báo cáo và xuất CSV

# ── Core processing modules ──
from processor import FrameProcessor
# FrameProcessor: nhận từng frame từ camera, chạy 8 detector,
# tính Risk Score, ghi vi phạm → đây là "não" của hệ thống

from recorder import ViolationRecorder
# ViolationRecorder: buffer các frame gần nhất,
# khi có vi phạm thì lưu thành video clip MP4

from phone_stream import PhoneFrameBuffer, gen_phone_frames
# PhoneFrameBuffer: buffer thread-safe nhận frame từ điện thoại
# gen_phone_frames: generator MJPEG stream thứ 2 cho phone cam

# ══════════════════════════════════════════════════════════
#  CẤU HÌNH LOGGING
# ══════════════════════════════════════════════════════════
logging.basicConfig(
    level=logging.INFO,                          # Chỉ hiện INFO trở lên (không hiện DEBUG)
    format="%(asctime)s [%(levelname)s] %(message)s",  # Format: "2024-01-01 10:00:00 [INFO] ..."
)
logger = logging.getLogger(__name__)
# __name__ = "app" (tên module hiện tại)
# Dùng logger riêng cho từng module → dễ debug, biết log đến từ đâu

# ══════════════════════════════════════════════════════════
#  KHỞI TẠO FLASK APP
# ══════════════════════════════════════════════════════════
app = Flask(
    __name__,
    # Chỉ định rõ đường dẫn tới frontend/ vì app.py nằm trong backend/
    # Flask mặc định tìm templates/ và static/ cạnh app.py — cần override
    template_folder=os.path.join(ROOT_DIR, "frontend", "templates"),
    static_folder=os.path.join(ROOT_DIR, "frontend", "static"),
)
# Flask(__name__) → tạo app
# template_folder → D:\DU-AN-CAMERA\frontend\templates
# static_folder   → D:\DU-AN-CAMERA\frontend\static

app.secret_key = config.SECRET_KEY
# secret_key → ký cookie session (Flask-Login dùng để nhớ trạng thái đăng nhập)
# Nếu đổi secret_key → tất cả session cũ bị vô hiệu hóa

app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
app.config["TEMPLATES_AUTO_RELOAD"] = True
# Giới hạn kích thước request body tối đa = 16MB
# Dùng khi upload ảnh khuôn mặt (base64 ảnh ~300KB)

# WTF CSRF config
app.config["WTF_CSRF_TIME_LIMIT"] = 3600   # Token CSRF hết hạn sau 1 giờ
app.config["WTF_CSRF_SSL_STRICT"] = False  # Không bắt buộc HTTPS (dev environment)

# Khởi tạo CSRF protection
csrf = CSRFProtect(app)
# Tự động:
#   - Thêm một "csrf_token" ẩn vào tất cả form template qua {{ csrf_token() }}
#   - Xác thực token này trên mọi POST request
#   - Nếu thiếu/sai token → 403 Forbidden
# Ngoại lệ: đánh dấu route với @csrf.exempt (ví dụ: API endpoints dùng JSON)

# ══════════════════════════════════════════════════════════
#  KHỞI TẠO SOCKETIO
# ══════════════════════════════════════════════════════════
socketio = SocketIO(
    app,
    cors_allowed_origins="*",   # Cho phép kết nối từ bất kỳ origin nào (CORS)
    async_mode="threading",      # Dùng threading mode (không cần eventlet/gevent)
                                  # threading: mỗi client 1 thread riêng
                                  # Phù hợp khi có 1 client (demo trên máy local)
)

# ══════════════════════════════════════════════════════════
#  KHỞI TẠO FLASK-LOGIN MANAGER
# ══════════════════════════════════════════════════════════
login_manager.init_app(app)
# Gắn login_manager vào app → Flask-Login biết dùng app này để quản lý session

# ══════════════════════════════════════════════════════════
#  ĐĂNG KÝ FLASK BLUEPRINTS
# ══════════════════════════════════════════════════════════
# Blueprint = module routes độc lập, dễ tổ chức code theo tính năng
app.register_blueprint(auth_bp)       # /login, /logout
app.register_blueprint(dashboard_bp)  # / (trang chủ dashboard)
app.register_blueprint(admin_bp)      # /admin (quản lý)
app.register_blueprint(api_bp)        # /api/... (REST endpoints)
app.register_blueprint(report_bp)     # /admin/report/..., /admin/export/...

# CSRF exempt cho các JSON API endpoints (không dùng HTML form)
# JSON request có cơ chế bảo vệ riêng (Same-Origin Policy, CORS)
csrf.exempt(api_bp)    # Toàn bộ /api/* miễn CSRF check

# Exempt route JSON capture cụ thể — gọi sau khi register_blueprint
# Flask-WTF 1.x: dùng csrf.exempt(view_function) thay vì @csrf_exempt decorator
with app.app_context():
    # Lấy view function từ url_map sau khi đã register blueprint
    from routes.admin import capture_face
    csrf.exempt(capture_face)
    # Phone upload: sử dụng decorator @csrf.exempt trực tiếp trên route

# ══════════════════════════════════════════════════════════
#  KHỞI TẠO PROCESSOR VÀ RECORDER
# ══════════════════════════════════════════════════════════
processor = FrameProcessor(socketio=socketio)
# Truyền socketio vào processor để khi có vi phạm,
# processor tự emit event "violation" xuống browser ngay lập tức

recorder = ViolationRecorder()
# Buffer 8 giây frame × 15 FPS = 120 frame trong bộ nhớ

phone_buffer = PhoneFrameBuffer(socketio=socketio, processor=processor)
# Buffer nhận frame từ điện thoại qua POST /phone/upload (có liên kết processor để cộng dồn vi phạm)

# ══════════════════════════════════════════════════════════
#  SERVE FILE TĨNH (ẢNH KHUÔN MẶT VÀ ẢNH VI PHẠM)
# ══════════════════════════════════════════════════════════
@app.route("/face_db/<path:filename>")
def serve_face_db(filename):
    """
    Serve ảnh từ thư mục face_db/ (ảnh đăng ký khuôn mặt thí sinh).
    URL: /face_db/SV001.jpg → trả về file face_db/SV001.jpg
    <path:filename> → chấp nhận cả đường dẫn có dấu / bên trong
    """
    return send_from_directory(config.FACE_DB_DIR, filename)


@app.route("/violations/<path:filename>")
def serve_violations(filename):
    """
    Serve ảnh/video vi phạm từ thư mục violations/.
    URL: /violations/PHONE_DETECTED_20240101_120000.jpg
    Dùng trong trang báo cáo để hiển thị gallery ảnh bằng chứng.
    """
    return send_from_directory(config.VIOLATION_DIR, filename)


# ══════════════════════════════════════════════════════════
#  VIDEO FEED — MJPEG STREAM
# ══════════════════════════════════════════════════════════
def gen_frames():
    """
    Generator function cho MJPEG video stream.

    MJPEG (Motion JPEG):
        - Mỗi frame được encode thành JPEG riêng lẻ
        - Gửi liên tiếp qua HTTP với content-type multipart/x-mixed-replace
        - Browser hiển thị từng frame liên tiếp → trông như video
        - Đơn giản hơn WebRTC, không cần thư viện phức tạp

    Luồng hoạt động:
        1. Mở camera với OpenCV
        2. Đọc frame liên tục trong vòng lặp while True
        3. Mỗi frame → đưa qua processor.process() → vẽ overlay AI
        4. Encode frame thành JPEG → yield ra response
        5. Browser nhận và hiển thị
        6. Song song: mỗi 10 frame → emit state qua SocketIO
    """
    # Chọn nguồn camera: WiFi (DroidCam) hoặc webcam USB
    src = config.DROIDCAM_WIFI_URL if config.USE_WIFI else config.CAMERA_INDEX
    logger.info("Đang mở camera: %s", src)

    cap = cv2.VideoCapture(src)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  config.CAMERA_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)

    if not cap.isOpened():
        logger.error("Không mở được camera!")
        socketio.emit("camera_error", {"message": "Không mở được camera"})
        return

    logger.info("Camera đã mở thành công (%dx%d)",
                int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))

    active_session = database.get_active_session()
    if active_session:
        processor.set_session(active_session["id"])
        logger.info("Phiên thi active: #%d - %s", active_session["id"], active_session["title"])

    frame_count = 0
    retry_count = 0
    max_retries = 50

    # ── Thread pool dùng chung — 1 executor cho cả session ──
    # Tạo ngoài vòng lặp để tránh tạo/hủy executor mỗi frame (gây crash)
    process_executor = ThreadPoolExecutor(max_workers=1)

    try:
        while True:
            try:
                ret, frame = cap.read()
            except Exception as e:
                logger.error("Lỗi đọc frame từ camera (có thể cạn bộ nhớ hệ thống): %s", e)
                time.sleep(0.1)
                continue

            if not ret:
                retry_count += 1
                if retry_count > max_retries:
                    logger.error("Camera mất kết nối sau %d lần thử.", max_retries)
                    socketio.emit("camera_error", {"message": "Camera mất kết nối"})
                    break
                time.sleep(0.05)
                continue

            retry_count  = 0
            frame_count += 1

            # ── Xử lý frame với timeout 3s ──
            try:
                future    = process_executor.submit(processor.process, frame)
                processed = future.result(timeout=3.0)
            except FutureTimeout:
                future.cancel()
                logger.warning("Frame timeout — bỏ qua frame %d", frame_count)
                processed = frame
            except Exception as exc:
                logger.error("Lỗi xử lý frame: %s", exc)
                processed = frame

            recorder.add_frame(frame)

            if frame_count % 10 == 0:
                socketio.emit("state_update", processor.get_state_dict())
                if frame_count % 100 == 0:
                    active_session = database.get_active_session()
                    if active_session and processor.session_id != active_session["id"]:
                        processor.set_session(active_session["id"])
                        logger.info("Chuyển phiên thi: #%d", active_session["id"])

            # ── Encode → JPEG → yield MJPEG ──
            _, buf = cv2.imencode(".jpg", processed, [cv2.IMWRITE_JPEG_QUALITY, 80])
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + buf.tobytes()
                + b"\r\n"
            )

    finally:
        process_executor.shutdown(wait=False)
        cap.release()
        logger.info("Camera đã đóng.")




@app.route("/video_feed")
def video_feed():
    """
    HTTP endpoint trả về MJPEG video stream.

    URL: /video_feed
    Được nhúng vào HTML: <img src="/video_feed">
    Browser tự động xử lý multipart response và hiển thị như video live.

    mimetype="multipart/x-mixed-replace; boundary=frame"
        → Báo cho browser đây là multipart stream
        → Mỗi lần nhận frame mới thì thay thế ảnh cũ (tạo hiệu ứng video)
    """
    return Response(
        gen_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


# ══════════════════════════════════════════════════════════
#  PHONE CAMERA — Camera điện thoại góc rộng
# ══════════════════════════════════════════════════════════

@app.route("/phone")
def phone_capture_page():
    """
    Trang HTML cho điện thoại mở để bật camera sau và gửi stream.
    Điện thoại truy cập: http://<IP máy tính>:5000/phone
    Không yêu cầu đăng nhập để dễ dùng trên điện thoại.
    """
    return render_template("phone_capture.html")


@app.route("/phone/upload", methods=["POST"])
@csrf.exempt
def phone_upload():
    """
    Nhận frame JPEG từ điện thoại.

    Request body: raw JPEG bytes (Content-Type: image/jpeg)
    Điện thoại gửi mỗi ~66ms (15 FPS).

    Returns:
        JSON {ok: true} nếu nhận thành công
    """
    from flask import request, jsonify
    jpeg_bytes = request.data
    if jpeg_bytes:
        phone_buffer.put(jpeg_bytes)
    return jsonify({"ok": True})


@app.route("/phone_feed")
def phone_feed():
    """
    MJPEG stream thứ 2 — camera điện thoại.
    Nhúng vào dashboard: <img src="/phone_feed">
    """
    return Response(
        gen_phone_frames(phone_buffer),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.route("/phone/status")
def phone_status():
    """API kiểm tra trạng thái kết nối điện thoại."""
    from flask import jsonify
    return jsonify({
        "connected": phone_buffer.is_connected(),
        "pull_url":  phone_buffer.get_pull_url(),
    })


@app.route("/phone/set_url", methods=["POST"])
@csrf.exempt
def phone_set_url():
    """
    Nhận URL IP Webcam từ Dashboard để bắt đầu kéo stream.
    Body JSON: {"url": "http://192.168.1.20:8080"}
    """
    from flask import request, jsonify
    data = request.get_json(silent=True) or {}
    url  = data.get("url", "").strip()
    if url:
        phone_buffer.start_pull(url)
        return jsonify({"ok": True, "url": url})
    else:
        phone_buffer.stop_pull()
        return jsonify({"ok": True, "stopped": True})


# ══════════════════════════════════════════════════════════
#  SOCKETIO EVENT HANDLERS
# ══════════════════════════════════════════════════════════
@socketio.on("connect")
def on_connect():
    """
    Xử lý khi một client WebSocket kết nối (browser mở trang Dashboard).
    Gửi ngay state hiện tại để browser hiển thị ngay mà không cần đợi 10 frame.
    """
    logger.info("Client connected")
    # Emit state_update ngay khi connect → UI không bị trống lúc đầu
    socketio.emit("state_update", processor.get_state_dict())


@socketio.on("disconnect")
def on_disconnect():
    """Xử lý khi client ngắt kết nối (đóng tab browser, tắt mạng...)."""
    logger.info("Client disconnected")


# ══════════════════════════════════════════════════════════
#  ENTRY POINT — CHẠY KHI `python app.py`
# ══════════════════════════════════════════════════════════
if __name__ == "__main__":
    # if __name__ == "__main__": đảm bảo code này chỉ chạy khi file được chạy trực tiếp
    # Không chạy khi file bị import bởi module khác

    # Bước 1: Khởi tạo database
    database.init_db()
    # Tạo bảng nếu chưa có, thêm tài khoản admin mặc định nếu chưa có

    # Bước 2: In thông tin khởi động ra console
    logger.info("=" * 60)
    logger.info("  🎓 %s v%s", config.APP_NAME, config.APP_VERSION)
    logger.info("  📊 Dashboard:  http://localhost:5000")
    logger.info("  🔑 Đăng nhập:  admin / admin123")
    if config.USE_WIFI:
        logger.info("  📷 Camera:     DroidCam WiFi → %s", config.DROIDCAM_WIFI_URL)
    else:
        logger.info("  📷 Camera:     Index %d (webcam/DroidCam USB)", config.CAMERA_INDEX)
    logger.info("=" * 60)

    # Bước 3: Chạy Flask app qua SocketIO
    # HTTP  port 5000 → Dashboard máy tính dùng như bình thường
    # HTTPS port 5443 → Điện thoại cần HTTPS để getUserMedia() bật camera
    #
    # Dùng ssl_context='adhoc' → Werkzeug tự tạo self-signed certificate
    # Điện thoại sẽ thấy cảnh báo "Kết nối không an toàn" → nhấn "Tiếp tục" là OK
    try:
        import threading

        def run_https():
            """Chạy HTTPS server trên port 5443 cho điện thoại."""
            import ssl
            from werkzeug.serving import make_ssl_devcert
            logger.info("  🔒 HTTPS:      https://%s:5443/phone  (dành cho điện thoại)",
                        "192.168.1.23")  # IP sẽ hiện đúng khi chạy thật
            socketio.run(
                app,
                host="0.0.0.0",
                port=5443,
                debug=False,
                allow_unsafe_werkzeug=True,
                ssl_context="adhoc",   # pyopenssl tự tạo cert tạm
            )

        https_thread = threading.Thread(target=run_https, daemon=True)
        https_thread.start()
        logger.info("  🔒 HTTPS phone cam: https://<IP>:5443/phone")
    except Exception as e:
        logger.warning("Không thể khởi động HTTPS: %s — Dùng Firefox Android thay thế.", e)

    socketio.run(
        app,
        host="0.0.0.0",    # Lắng nghe trên tất cả interface (localhost + LAN)
        port=5000,           # Port 5000 (mặc định Flask)
        debug=False,         # Tắt debug mode
        allow_unsafe_werkzeug=True,
    )

