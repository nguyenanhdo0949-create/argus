"""
╔══════════════════════════════════════════════════════════╗
║  phone_stream.py — CAMERA ĐIỆN THOẠI (GÓC RỘNG)        ║
║                                                          ║
║  Hỗ trợ 2 chế độ nhận stream từ điện thoại:            ║
║                                                          ║
║  PUSH mode (browser):                                    ║
║    Điện thoại mở /phone → getUserMedia → POST JPEG      ║
║    Yêu cầu HTTPS hoặc Chrome flag                       ║
║                                                          ║
║  PULL mode (IP Webcam app — KHUYẾN NGHỊ):               ║
║    Cài "IP Webcam" (Play Store) → Start server          ║
║    Server Python tự kéo MJPEG từ điện thoại            ║
║    Không cần HTTPS, không cần browser permission!       ║
╚══════════════════════════════════════════════════════════╝
"""

import cv2
import time
import threading
import numpy as np
import logging

import config

logger = logging.getLogger(__name__)


class PhoneFrameBuffer:
    """
    Buffer thread-safe cho frame từ điện thoại.
    Hỗ trợ 2 nguồn:
      - PUSH: nhận JPEG từ POST /phone/upload (browser)
      - PULL: kéo MJPEG từ IP Webcam app qua cv2.VideoCapture
    """

    def __init__(self, socketio=None, processor=None):
        self._frame_bytes  = None
        self._frame_np     = None
        self._lock         = threading.Lock()
        self._last_recv    = 0.0
        self._connected    = False
        self._socketio     = socketio
        self._processor    = processor
        self._pull_url     = ""          # URL IP Webcam đang dùng
        self._pull_thread  = None
        self._pull_running = False

        # YOLO lazy init & thread-safety
        self._yolo       = None
        self._yolo_ready = False
        self._yolo_busy  = False
        if config.PHONE_YOLO_ENABLED:
            threading.Thread(target=self._init_yolo, daemon=True).start()

        # Daemon watch connection timeout (chỉ cho PUSH mode)
        threading.Thread(target=self._watch_connection, daemon=True).start()

        # Tự động bắt đầu PULL nếu đã cấu hình URL trong config
        if config.PHONE_IPWEBCAM_URL:
            self.start_pull(config.PHONE_IPWEBCAM_URL)

    # ── YOLO ────────────────────────────────────────────────

    def _init_yolo(self):
        try:
            from ultralytics import YOLO
            self._yolo = YOLO(config.YOLO_MODEL)
            self._yolo_ready = True
            logger.info("📱 Phone YOLO loaded OK")
        except Exception as e:
            logger.warning("Phone YOLO init failed: %s", e)

    # ── PULL MODE — kéo stream từ IP Webcam ─────────────────

    def start_pull(self, url: str):
        """
        Bắt đầu kéo MJPEG stream từ IP Webcam app.

        Args:
            url: URL base của IP Webcam, VD: "http://192.168.1.20:8080"
                 Hàm sẽ tự thêm /video để lấy MJPEG stream.
        """
        url = url.strip().rstrip("/")
        if not url:
            return

        # Dừng pull cũ nếu đang chạy
        self.stop_pull()

        self._pull_url     = url
        self._pull_running = True
        self._pull_thread  = threading.Thread(
            target=self._pull_loop,
            args=(url,),
            daemon=True
        )
        self._pull_thread.start()
        logger.info("📱 Bắt đầu kéo stream từ IP Webcam: %s", url)

    def stop_pull(self):
        """Dừng pull thread."""
        self._pull_running = False
        self._pull_url     = ""

    def _pull_loop(self, base_url: str):
        """
        Thread kéo MJPEG từ IP Webcam liên tục.
        IP Webcam cung cấp stream tại /video (MJPEG) hoặc /shot.jpg (snapshot).
        Dùng cv2.VideoCapture để đọc liên tục.
        """
        # Thử các đường dẫn stream phổ biến của IP Webcam app
        stream_urls = [
            base_url + "/video",          # MJPEG stream chính
            base_url + "/videofeed",       # Một số phiên bản khác
            base_url + "/shot.jpg",        # Snapshot (fallback)
        ]

        cap = None
        connected_url = None

        # Thử từng URL cho đến khi kết nối được
        for url in stream_urls:
            logger.info("📱 Thử kết nối: %s", url)
            cap = cv2.VideoCapture(url)
            if cap.isOpened():
                connected_url = url
                logger.info("📱 Kết nối thành công: %s", url)
                break
            cap.release()
            cap = None

        if cap is None:
            logger.warning("📱 Không kết nối được với IP Webcam tại: %s", base_url)
            self._pull_running = False
            if self._socketio:
                self._socketio.emit("phone_connected", {
                    "status": False,
                    "error": f"Không kết nối được: {base_url}"
                })
            return

        # Emit connected
        was_connected = self._connected
        with self._lock:
            self._connected = True
        if not was_connected and self._socketio:
            self._socketio.emit("phone_connected", {"status": True, "url": connected_url})

        fail_count = 0
        MAX_FAILS  = 30  # Cho phép 30 frame lỗi liên tiếp trước khi coi là ngắt kết nối

        while self._pull_running:
            ret, frame = cap.read()
            if not ret or frame is None:
                fail_count += 1
                if fail_count >= MAX_FAILS:
                    logger.warning("📱 IP Webcam mất kết nối (timeout)")
                    break
                time.sleep(0.1)
                continue

            fail_count = 0  # Reset khi đọc thành công

            # Encode sang JPEG để lưu vào buffer
            _, jpeg_buf = cv2.imencode(
                ".jpg", frame,
                [cv2.IMWRITE_JPEG_QUALITY, config.PHONE_CAM_QUALITY]
            )
            jpeg_bytes = jpeg_buf.tobytes()

            with self._lock:
                self._frame_bytes = jpeg_bytes
                self._frame_np    = frame
                self._last_recv   = time.time()

            # YOLO (fire and forget, chống tràn bộ nhớ/RAM)
            if config.PHONE_YOLO_ENABLED and self._yolo_ready and not self._yolo_busy:
                self._yolo_busy = True
                threading.Thread(
                    target=self._run_yolo,
                    args=(frame.copy(),),
                    daemon=True
                ).start()

            time.sleep(0.066)  # ~15 FPS

        # Cleanup
        cap.release()
        with self._lock:
            self._connected   = False
            self._frame_bytes = None
        if self._socketio:
            self._socketio.emit("phone_connected", {"status": False})
        logger.info("📱 IP Webcam stream đã dừng")

    # ── PUSH MODE — nhận JPEG từ browser ────────────────────

    def put(self, jpeg_bytes: bytes):
        """
        Lưu frame JPEG từ POST /phone/upload (PUSH mode).
        """
        np_arr   = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame_np = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if frame_np is None:
            return

        with self._lock:
            self._frame_bytes = jpeg_bytes
            self._frame_np    = frame_np
            self._last_recv   = time.time()
            was_connected     = self._connected
            self._connected   = True

        if not was_connected and self._socketio:
            self._socketio.emit("phone_connected", {"status": True})
            logger.info("📱 Điện thoại kết nối qua browser push")

        if config.PHONE_YOLO_ENABLED and self._yolo_ready and not self._yolo_busy:
            self._yolo_busy = True
            threading.Thread(
                target=self._run_yolo,
                args=(frame_np.copy(),),
                daemon=True
            ).start()

    # ── YOLO Processing ─────────────────────────────────────

    def _run_yolo(self, frame_np):
        """Phát hiện vật thể trong frame điện thoại và cộng dồn vi phạm vào processor chính."""
        try:
            results = self._yolo(frame_np, verbose=False)[0]
            detected = []
            for box in results.boxes:
                cls_id = int(box.cls[0])
                conf   = float(box.conf[0])
                if cls_id in config.YOLO_TARGET_CLASSES and conf >= config.YOLO_CONFIDENCE:
                    detected.append(config.YOLO_TARGET_CLASSES[cls_id])

            annotated = results.plot()
            _, jpeg_buf = cv2.imencode(
                ".jpg", annotated,
                [cv2.IMWRITE_JPEG_QUALITY, config.PHONE_CAM_QUALITY]
            )
            with self._lock:
                self._frame_bytes = jpeg_buf.tobytes()

            if detected:
                detected_set = set(detected)
                # 1. Phát sự kiện phone_violation cho UI góc rộng
                if self._socketio:
                    self._socketio.emit("phone_violation", {
                        "objects":  list(detected_set),
                        "severity": "danger" if any(o in ["cell phone", "laptop"] for o in detected_set) else "warning",
                        "time":     __import__("datetime").datetime.now().isoformat(),
                        "source":   "phone_cam",
                    })

                # 2. Cộng dồn vi phạm vào bộ đếm tổng và Risk Score của Processor chính
                if self._processor and self._processor.session_id:
                    for obj in detected_set:
                        if obj == "cell phone":
                            vtype = "PHONE_CAM_PHONE"
                            sev   = "danger"
                        elif obj == "laptop":
                            vtype = "PHONE_CAM_LAPTOP"
                            sev   = "danger"
                        elif obj == "book":
                            vtype = "PHONE_CAM_BOOK"
                            sev   = "warning"
                        else:
                            vtype = "PHONE_CAM_OBJECT"
                            sev   = "warning"

                        # Gọi processor.alert → kiểm tra cooldown, lưu ảnh chứng cứ vào DB violations,
                        # tăng violation_count += 1, cộng điểm risk_score theo trọng số, emit sự kiện violation!
                        self._processor.alert(annotated, vtype, severity=sev)

        except Exception as e:
            logger.debug("Phone YOLO error: %s", e)
        finally:
            self._yolo_busy = False

    # ── Public API ───────────────────────────────────────────

    def get_jpeg(self) -> bytes | None:
        with self._lock:
            return self._frame_bytes

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def get_pull_url(self) -> str:
        return self._pull_url

    def _watch_connection(self):
        """Timeout cho PUSH mode."""
        while True:
            time.sleep(1)
            with self._lock:
                # Chỉ áp dụng timeout cho PUSH mode (không có pull đang chạy)
                if (self._connected
                        and not self._pull_running
                        and time.time() - self._last_recv > config.PHONE_TIMEOUT_SEC):
                    self._connected   = False
                    self._frame_bytes = None
                    if self._socketio:
                        self._socketio.emit("phone_connected", {"status": False})
                    logger.info("📱 Browser push timeout — disconnected")


# ── Placeholder frame ────────────────────────────────────────

_PLACEHOLDER_FRAME = None

def _get_placeholder() -> bytes:
    global _PLACEHOLDER_FRAME
    if _PLACEHOLDER_FRAME is not None:
        return _PLACEHOLDER_FRAME

    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (20, 20, 30)

    lines = [
        ("Phone Camera - Goc Rong",         (640//2-150, 120), 0.75, (80, 200, 120), 2),
        ("Chua co dien thoai ket noi",       (640//2-155, 165), 0.55, (150,150,150), 1),
        ("",                                  (0,0),             0,    (0,0,0),       0),
        ("Cach 1: Cai IP Webcam (Play Store)",(640//2-185, 210), 0.5,  (120,180,255), 1),
        ("Mo app -> Start server -> lay URL", (640//2-170, 238), 0.45, (100,160,230), 1),
        ("Nhap URL vao o ben phai Dashboard", (640//2-165, 262), 0.45, (100,160,230), 1),
        ("",                                  (0,0),             0,    (0,0,0),       0),
        ("Cach 2: Dung Firefox Android",      (640//2-155, 300), 0.5,  (180,120,255), 1),
        ("Vao http://192.168.1.23:5000/phone",(640//2-185, 325), 0.45, (160,100,230), 1),
    ]
    for text, pos, scale, color, thickness in lines:
        if scale > 0:
            cv2.putText(img, text, pos, cv2.FONT_HERSHEY_SIMPLEX,
                        scale, color, thickness, cv2.LINE_AA)

    cv2.rectangle(img, (15, 15), (624, 344), (40, 70, 50), 1)

    _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    _PLACEHOLDER_FRAME = buf.tobytes()
    return _PLACEHOLDER_FRAME


# ── MJPEG Generator ──────────────────────────────────────────

def gen_phone_frames(phone_buffer: PhoneFrameBuffer):
    """Generator MJPEG stream từ phone buffer."""
    while True:
        jpeg = phone_buffer.get_jpeg()
        if jpeg is None:
            jpeg = _get_placeholder()

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + jpeg
            + b"\r\n"
        )
        time.sleep(0.066)
