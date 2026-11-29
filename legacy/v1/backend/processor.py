"""
╔══════════════════════════════════════════════════════════╗
║  processor.py — FRAME PROCESSOR (NÃO XỬ LÝ TRUNG TÂM) ║
║                                                          ║
║  Nhận từng frame camera → chạy 8 detector → tính Risk  ║
║  Score → ghi vi phạm → vẽ overlay → trả về frame.     ║
╚══════════════════════════════════════════════════════════╝

Design Pattern: Facade Pattern
    FrameProcessor là "mặt ngoài" đơn giản che đi sự phức tạp
    của 8 detector bên trong. Caller (app.py) chỉ cần gọi
    processor.process(frame) mà không cần biết bên trong làm gì.

Quan trọng: Thread Safety
    get_state_dict() và save_violation() dùng threading.Lock()
    để tránh race condition khi face_recognition chạy async thread riêng.
"""

import cv2          # OpenCV: vẽ overlay (rectangle, putText, v.v.)
import torch        # Preload torch runtime to prevent Windows paging file WinError 1455
import numpy as np  # NumPy: kiểu dữ liệu frame (np.ndarray)
import time         # time.time(): lấy timestamp hiện tại
import datetime     # datetime: format timestamp cho tên file vi phạm
import logging      # Ghi log
import threading    # threading.Lock(): đảm bảo thread safety
import config       # Cấu hình (ngưỡng, trọng số, thư mục...)
import database     # Lưu vi phạm vào SQLite

# Import tất cả 7 detector (8 tính năng AI)
from detectors.face_mesh       import FaceMeshDetector   # Face detection + Head Pose
from detectors.gaze            import GazeDetector        # Gaze/Iris tracking
from detectors.emotion         import EmotionDetector     # Emotion (async)
from detectors.hand_detector   import HandDetector        # Hand detection
from detectors.object_detector import ObjectDetector      # YOLOv8 object detection
from detectors.face_recognition import FaceRecognizer    # DeepFace VGG-Face
from detectors.lip_movement    import LipMovementDetector # MAR lip detection

logger = logging.getLogger(__name__)

# ── Bảng ánh xạ trạng thái → màu BGR để vẽ status bar ──
# BGR (Blue-Green-Red) là thứ tự màu của OpenCV (khác với RGB thông thường)
STATUS_COLOR = {
    "NORMAL":           (0, 220, 100),   # Xanh lá: an toàn
    "NO FACE":          (0, 0, 255),     # Đỏ: nguy hiểm
    "MULTIPLE FACES":   (0, 0, 255),     # Đỏ: nguy hiểm
    "LOOKING AWAY":     (0, 180, 255),   # Vàng cam: cảnh báo
    "HEAD TURNED":      (0, 100, 255),   # Cam: cảnh báo
    "HAND DETECTED":    (255, 150, 0),   # Xanh dương: chú ý
    "PHONE DETECTED":   (0, 0, 255),     # Đỏ: nguy hiểm
    "OBJECT DETECTED":  (0, 0, 255),     # Đỏ: nguy hiểm
    "UNKNOWN FACE":     (0, 0, 255),     # Đỏ: nguy hiểm
    "EMOTION: NERVOUS": (255, 200, 0),   # Xanh cyan: chú ý
    "LIP MOVEMENT":     (200, 100, 255), # Tím: cảnh báo
}


def _risk_color(score: float):
    """
    Trả về màu BGR tương ứng với mức Risk Score.

    Args:
        score: float từ 0 đến 100

    Returns:
        Tuple (B, G, R) màu cho OpenCV

    Dải màu:
        0-29:   Xanh lá (an toàn)
        30-59:  Vàng (đáng chú ý)
        60-79:  Cam (nguy cơ cao)
        80-100: Đỏ (nguy hiểm)
    """
    if score < 30:
        return (0, 220, 100)    # Xanh lá
    elif score < 60:
        return (0, 200, 255)    # Vàng
    elif score < 80:
        return (0, 140, 255)    # Cam
    else:
        return (0, 0, 255)      # Đỏ


class FrameProcessor:
    """
    Bộ xử lý frame trung tâm.

    Nhiệm vụ:
        1. Khởi tạo tất cả detector
        2. Mỗi frame: chạy tuần tự các detector
        3. Xác định trạng thái vi phạm
        4. Gọi alert() nếu cần → lưu ảnh + ghi DB + phát beep + emit SocketIO
        5. Vẽ overlay thông tin lên frame
        6. Quản lý Risk Score (cộng/trừ/decay)
    """

    def __init__(self, socketio=None):
        """
        Khởi tạo tất cả detector và state nội bộ.

        Args:
            socketio: Flask-SocketIO instance → để emit event khi có vi phạm
        """
        self.socketio = socketio

        # ── Khởi tạo 7 detector (8 tính năng) ──
        self.face_mesh  = FaceMeshDetector()   # MediaPipe FaceMesh + solvePnP
        self.gaze       = GazeDetector()        # Iris tracking
        self.emotion    = EmotionDetector()     # DeepFace emotion (async)
        self.hands      = HandDetector()        # MediaPipe Hands
        self.objects    = ObjectDetector()      # YOLOv8
        self.face_recog = FaceRecognizer()      # DeepFace VGG-Face
        self.lips       = LipMovementDetector() # MAR algorithm

        # ── State: trạng thái hiện tại của thí sinh ──
        # Dict này được emit qua SocketIO mỗi 10 frame → cập nhật UI browser
        self.state = {
            "status":           "NORMAL",   # Trạng thái hiện tại
            "violation_count":  0,           # Số vi phạm đã xảy ra
            "gaze_score":       0.0,         # Gaze deviation [0..1]
            "emotion":          "neutral",   # Cảm xúc hiện tại
            "head_pose":        (0.0, 0.0, 0.0),  # (Pitch, Yaw, Roll) độ
            "hand_visible":     False,       # Có tay trong khung hình không
            "phone_detected":   False,       # Có điện thoại không
            "face_count":       0,           # Số khuôn mặt phát hiện
            "face_match":       "",          # Kết quả xác thực danh tính
            "objects_detected": [],          # Danh sách vật thể phát hiện
            "lip_moving":       False,       # Đang thì thầm không
            "lip_mar":          0.0,         # Giá trị MAR hiện tại
            "risk_score":       0.0,         # Điểm rủi ro [0..100]
        }

        # ── Biến đếm nội bộ ──
        self.no_face_count         = 0     # Frame liên tiếp không thấy mặt
        self.look_away_count       = 0     # Frame liên tiếp HEAD quay lệch (HEAD_TURNED)
        self.gaze_away_count       = 0     # Frame liên tiếp mắt nhìn lệch (LOOKING_AWAY)
        self.last_alert_time       = {}    # Dict: {vtype: timestamp} → cooldown
        self.last_face_verify_time = 0     # Timestamp lần verify khuôn mặt gần nhất
        self.session_id            = None  # ID phiên thi đang active (None nếu chưa có)
        self.start_time            = time.time()  # Thời điểm bắt đầu phiên
        self._risk_score           = 0.0   # Risk Score nội bộ (float chính xác)
        self._frame_count          = 0     # Tổng frame đã xử lý

        # threading.Lock(): mutex để bảo vệ shared state
        # Tránh race condition khi face_recognition thread async cập nhật state cùng lúc
        self._lock = threading.Lock()

    def set_session(self, session_id):
        """
        Gán phiên thi mới và reset tất cả bộ đếm.
        Gọi khi admin tạo phiên thi mới hoặc chuyển sang phiên khác.
        """
        self.session_id            = session_id
        self.state["violation_count"] = 0  # Reset đếm vi phạm
        self.no_face_count         = 0
        self.look_away_count       = 0
        self.gaze_away_count       = 0
        self.start_time            = time.time()
        self._risk_score           = 0.0   # Risk Score về 0 khi bắt đầu phiên mới
        self.lips.reset()                  # Reset trạng thái lip detector

    def can_alert(self, vtype: str) -> bool:
        """
        Kiểm tra cooldown — có được phép alert loại vi phạm này không?

        Cooldown tránh spam: cùng 1 loại vi phạm không alert quá 1 lần / ALERT_COOLDOWN giây.

        Args:
            vtype: mã vi phạm (ví dụ: "PHONE_DETECTED", "HEAD_TURNED")

        Returns:
            True → được phép alert; False → còn trong cooldown, bỏ qua
        """
        now = time.time()
        # Lấy timestamp lần alert gần nhất của vtype, default là 0 (chưa từng alert)
        if now - self.last_alert_time.get(vtype, 0) > config.ALERT_COOLDOWN:
            self.last_alert_time[vtype] = now  # Cập nhật timestamp
            return True
        return False

    def save_violation(self, frame, vtype: str, severity: str = "warning"):
        """
        Lưu một sự kiện vi phạm:
            1. Chụp ảnh frame hiện tại → lưu vào violations/
            2. Ghi vào database SQLite
            3. Cộng điểm Risk Score

        Args:
            frame:    numpy array, frame camera tại thời điểm vi phạm
            vtype:    mã vi phạm (ví dụ: "PHONE_DETECTED")
            severity: "warning" hoặc "danger"
        """
        ts       = datetime.datetime.now()                      # Timestamp hiện tại
        tag      = ts.strftime("%Y%m%d_%H%M%S")                # "20240101_120000"
        img_path = f"{config.VIOLATION_DIR}/{vtype}_{tag}.jpg"  # Đường dẫn ảnh
        cv2.imwrite(img_path, frame)  # Ghi frame thành file JPEG

        # Chỉ ghi vào DB nếu có phiên thi đang active
        if self.session_id:
            database.add_violation(
                session_id  = self.session_id,
                vtype       = vtype,
                severity    = severity,
                image_path  = img_path,
                emotion     = self.state["emotion"],
                head_yaw    = round(self.state["head_pose"][1], 2),  # [1] = Yaw
                gaze_score  = round(self.state["gaze_score"], 3),
            )

        self.state["violation_count"] += 1  # Tăng bộ đếm vi phạm

        # Cộng Risk Score theo trọng số đã cấu hình
        # config.RISK_SCORE_WEIGHTS.get(vtype, 5) → nếu không có vtype, mặc định +5
        weight = config.RISK_SCORE_WEIGHTS.get(vtype, 5)
        # min(): đảm bảo Risk Score không vượt quá 100
        self._risk_score = min(config.RISK_SCORE_MAX, self._risk_score + weight)
        self.state["risk_score"] = round(self._risk_score, 1)

        logger.warning("VIOLATION: %s → %s (risk=%.1f)", vtype, img_path, self._risk_score)
        
        return f"{vtype}_{tag}.jpg"

    def alert(self, frame, vtype: str, severity: str = "warning"):
        """
        Quy trình xử lý vi phạm đầy đủ (nếu qua được cooldown).

        Gọi: save_violation() + phát beep + emit SocketIO event.

        Args:
            frame:    frame camera tại thời điểm vi phạm
            vtype:    mã vi phạm
            severity: "warning" hoặc "danger"
        """
        if self.can_alert(vtype):
            img_filename = self.save_violation(frame, vtype, severity)

            # Phát tiếng beep cảnh báo (Windows only)
            self._play_beep()

            # Emit event "violation" xuống browser qua WebSocket
            # Browser JavaScript lắng nghe và hiển thị toast notification
            if self.socketio:
                self.socketio.emit("violation", {
                    "type":       vtype,
                    "severity":   severity,
                    "risk_score": self.state["risk_score"],
                    "time":       datetime.datetime.now().isoformat(),
                    "image_url":  f"/violations/{img_filename}"
                })

    def _play_beep(self):
        """
        Phát âm thanh beep cảnh báo.

        winsound.Beep(frequency_hz, duration_ms):
            - 1000 Hz: tần số âm (âm trung bình, dễ nghe)
            - 300 ms: độ dài tiếng beep
        Chạy trong daemon thread → không block main thread.
        ImportError silently ignored → không crash trên Linux/Mac.
        """
        try:
            import winsound  # Chỉ có trên Windows
            threading.Thread(
                target=lambda: winsound.Beep(1000, 300),
                daemon=True  # daemon=True → thread tự kết thúc khi main thread kết thúc
            ).start()
        except ImportError:
            pass  # Linux/Mac không có winsound → bỏ qua

    def _decay_risk(self):
        """
        Giảm Risk Score dần khi thí sinh không vi phạm.

        Công thức: risk = risk * RISK_SCORE_DECAY
        Ví dụ: DECAY=0.98, risk=50
            Sau 1 lần decay: 50 * 0.98 = 49.0
            Sau 30 lần (≈1 giây ở 30fps): 50 * 0.98^30 ≈ 27.4
        Khi risk < 0.5 → gán về 0 (sạch hoàn toàn)
        """
        self._risk_score *= config.RISK_SCORE_DECAY
        if self._risk_score < 0.5:
            self._risk_score = 0.0
        self.state["risk_score"] = round(self._risk_score, 1)

    def process(self, frame: np.ndarray) -> np.ndarray:
        """
        Xử lý MỘT frame camera qua toàn bộ AI pipeline.

        Args:
            frame: numpy array BGR (H, W, 3) từ OpenCV

        Returns:
            frame đã vẽ overlay (status bar, risk score, bounding box, mesh...)

        Pipeline thứ tự:
            1. Face Mesh + Head Pose (MediaPipe)
            2. Head Pose Analysis (ngưỡng yaw)
            3. Gaze / Iris Tracking
            4. Hand Detection (MediaPipe)
            5. Object Detection (YOLOv8)
            6. Lip Movement (MAR)
            7. Emotion Detection (DeepFace async)
            8. Face Recognition (DeepFace async, mỗi 10 giây)
            → Decay Risk Score
            → Vẽ overlay lên frame
        """
        self._frame_count += 1

        h, w = frame.shape[:2]
        # frame.shape → (height, width, channels)
        # Dùng h, w để tính tọa độ tương đối

        # Chuyển BGR (OpenCV) → RGB (MediaPipe, DeepFace yêu cầu RGB)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        status = "NORMAL"  # Trạng thái mặc định — sẽ bị ghi đè nếu phát hiện vi phạm

        # ── BƯỚC 1: Face Mesh + Head Pose ──────────────────────────────
        # face_data dict: {face_count, landmarks, head_pose, mesh_results}
        face_data = self.face_mesh.process(rgb)
        n_faces   = face_data["face_count"]    # Số khuôn mặt phát hiện
        landmarks = face_data["landmarks"]     # 468 landmark 3D (hoặc None nếu không thấy mặt)
        head_pose = face_data["head_pose"]     # (pitch, yaw, roll) đơn vị độ

        # Convert numpy types to standard Python types for JSON serialization (SocketIO)
        if head_pose:
            head_pose = (float(head_pose[0]), float(head_pose[1]), float(head_pose[2]))

        # Cập nhật state
        self.state["head_pose"]  = head_pose or (0.0, 0.0, 0.0)
        self.state["face_count"] = int(n_faces)

        if n_faces == 0:
            # Không thấy mặt → tăng bộ đếm
            self.no_face_count += 1
            if self.no_face_count >= config.NO_FACE_THRESHOLD:
                # Đã mất mặt đủ lâu → cảnh báo NO_FACE
                status = "NO FACE"
                self.alert(frame, "NO_FACE", "danger")
        else:
            self.no_face_count = 0  # Reset khi thấy mặt lại

        if n_faces > 1:
            # Nhiều hơn 1 khuôn mặt → có người khác trong phòng
            status = "MULTIPLE FACES"
            self.alert(frame, "MULTIPLE_FACES", "danger")

        # ── BƯỚC 2: Head Pose Analysis ──────────────────────────────────
        if landmarks:
            pitch, yaw, roll = head_pose
            # Yaw: góc quay trái-phải
            # abs(yaw) > HEAD_YAW_LIMIT → thí sinh quay đầu quá giới hạn
            if abs(yaw) > config.HEAD_YAW_LIMIT:
                self.look_away_count += 1
                if self.look_away_count >= config.LOOK_AWAY_THRESHOLD:
                    status = "HEAD TURNED"
                    self.alert(frame, "HEAD_TURNED")
            # Pitch: góc cúi đầu lên-xuống. pitch > HEAD_PITCH_DOWN_LIMIT → cúi đầu quá sâu
            elif pitch > config.HEAD_PITCH_DOWN_LIMIT:
                self.look_away_count += 1
                if self.look_away_count >= config.LOOK_AWAY_THRESHOLD:
                    status = "HEAD DOWN"
                    self.alert(frame, "HEAD_DOWN")
            else:
                # Giảm dần counter (không reset ngay) → tránh nhấp nháy status
                self.look_away_count = max(0, self.look_away_count - 2)

        # ── BƯỚC 3: Gaze / Iris Tracking ────────────────────────────────────────────
        # gaze_score: float [0..1], 0=nhìn thẳng, 1=nhìn lệch tối đa
        gaze_score = self.gaze.process(landmarks, w, h)
        self.state["gaze_score"] = float(gaze_score)
        # KHÔNG tự động cảnh báo còi LOOKING_AWAY nữa để tránh false positive khi cúi đầu chép bài.
        # Chỉ hiển thị số đo Gaze trên UI.

        # ── BƯỚC 4: Hand Detection ──────────────────────────────────────
        # hand_data: {detected: bool, hand_count: int, results: mp_results}
        hand_data = self.hands.process(rgb)
        self.state["hand_visible"] = bool(hand_data["detected"])
        if hand_data["detected"] and status == "NORMAL":
            status = "HAND DETECTED"
            self.alert(frame, "HAND_DETECTED")

        # ── BƯỚC 5: Object Detection (YOLOv8) ──────────────────────────
        # obj_data: {detected: bool, objects: [{name, confidence, bbox}]}
        obj_data = self.objects.process(frame)  # YOLOv8 nhận BGR, không cần RGB
        self.state["objects_detected"] = obj_data["objects"]
        if obj_data["detected"]:
            obj_names = [o["name"] for o in obj_data["objects"]]
            if "cell phone" in obj_names:
                # Điện thoại = vi phạm nặng nhất (+25 Risk Score)
                self.state["phone_detected"] = True
                status = "PHONE DETECTED"
                self.alert(frame, "PHONE_DETECTED", "danger")  # Luôn ghi đè status khác
            elif status == "NORMAL":
                # Vật thể khác (sách, laptop...) → cảnh báo nhẹ hơn
                status = "OBJECT DETECTED"
                self.alert(frame, "OBJECT_DETECTED")
        else:
            self.state["phone_detected"] = False

        # ── BƯỚC 6: Lip Movement (MAR Algorithm) ────────────────────────
        # lip_data: {detected: bool, mar: float, open_count: int}
        lip_data = self.lips.process(landmarks)
        self.state["lip_moving"] = bool(lip_data["detected"])
        self.state["lip_mar"]    = float(lip_data["mar"])
        # KHÔNG báo lỗi LIP_MOVEMENT ra còi để tránh false positive khi thở/nhấp môi bình thường.
        # Chỉ hiển thị trạng thái nhấp nháy trên UI (báo hiệu thì thầm).

        # ── BƯỚC 7: Emotion Detection (async) ──────────────────────────
        # Gọi process_async → chỉ spawn thread nếu đã qua EMOTION_INTERVAL giây
        # Thread tự chạy và cập nhật current_emotion khi xong
        self.emotion.process_async(frame)
        self.state["emotion"] = self.emotion.get_emotion()  # Lấy kết quả cũ (thread-safe)

        # ── BƯỚC 8: Face Recognition (mỗi FACE_RECOGNITION_INTERVAL giây) ──
        now = time.time()
        if now - self.last_face_verify_time > config.FACE_RECOGNITION_INTERVAL and n_faces == 1:
            # Chỉ verify khi đúng 1 khuôn mặt (0 hoặc >1 không verify)
            self.last_face_verify_time = now

            def _verify(f):
                """Thread worker: verify khuôn mặt với database."""
                try:
                    result = self.face_recog.verify(f)
                    with self._lock:  # Dùng lock khi ghi vào shared state
                        self.state["face_match"] = result.get("message", "")
                    # KHÔNG alert lỗi UNKNOWN_FACE ra còi cảnh báo nữa.
                    # Chỉ cập nhật kết quả lên màn hình để hiển thị danh tính.
                except Exception:
                    pass

            # Chạy verify trong thread riêng → không block camera feed
            threading.Thread(target=_verify, args=(frame.copy(),), daemon=True).start()

        # ── Decay Risk Score ────────────────────────────────────────────
        if self._frame_count % 30 == 0:  # Mỗi 30 frame (≈1 giây ở 30fps)
            if status == "NORMAL":
                self._decay_risk()  # Chỉ decay khi không vi phạm

        # ── Cập nhật Risk Score vào DB mỗi 150 frame (≈5 giây) ──────────
        if self._frame_count % 150 == 0 and self.session_id:
            database.update_session_risk(self.session_id, self._risk_score)

        self.state["status"] = status

        # ── Vẽ overlay lên frame ────────────────────────────────────────
        frame = self._draw_overlay(frame, face_data, hand_data, obj_data)
        return frame  # Trả về frame đã vẽ overlay

    def _draw_overlay(self, frame, face_data, hand_data, obj_data):
        """
        Vẽ tất cả thông tin phân tích AI lên frame.

        Các lớp vẽ (từ dưới lên):
            1. Status bar (góc trên trái): trạng thái hiện tại
            2. Timestamp (góc trên phải)
            3. Risk Score bar (thanh tiến trình)
            4. Face Match info
            5. Thông số: Pitch/Yaw/Roll, Gaze, Emotion, MAR
            6. Face Mesh (468 điểm xanh)
            7. Hand skeleton (MediaPipe)
            8. YOLO bounding boxes
            9. Viền đỏ khi vi phạm

        Args:
            frame:     frame BGR gốc để vẽ lên
            face_data: kết quả từ FaceMeshDetector
            hand_data: kết quả từ HandDetector
            obj_data:  kết quả từ ObjectDetector

        Returns:
            frame đã vẽ overlay
        """
        h, w = frame.shape[:2]

        # ── 1. Status Bar (dải nền tối trên cùng) ──
        color = STATUS_COLOR.get(self.state["status"], (0, 220, 100))
        # Vẽ hình chữ nhật làm nền: góc trên trái (0,0) đến (w,65)
        # -1 = fill đặc (không phải outline)
        cv2.rectangle(frame, (0, 0), (w, 65), (8, 8, 12), -1)
        # Vẽ text status
        cv2.putText(frame, self.state["status"], (15, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 2)
        # Timestamp góc phải
        time_str = datetime.datetime.now().strftime("%H:%M:%S  %d/%m/%Y")
        cv2.putText(frame, time_str, (w - 285, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        # ── 2. Risk Score Bar (thanh progress góc phải) ──
        risk       = self._risk_score
        risk_color = _risk_color(risk)
        bar_w = 180   # Chiều rộng thanh (pixel)
        bar_h = 14    # Chiều cao thanh
        bx    = w - bar_w - 15   # Tọa độ X bắt đầu thanh
        by    = 50                # Tọa độ Y bắt đầu thanh

        # Nền thanh (màu tối)
        cv2.rectangle(frame, (bx, by), (bx + bar_w, by + bar_h), (30, 30, 30), -1)

        # Fill thanh theo tỷ lệ risk/100
        fill = int(bar_w * min(risk, 100) / 100)
        if fill > 0:
            cv2.rectangle(frame, (bx, by), (bx + fill, by + bar_h), risk_color, -1)

        # Viền thanh
        cv2.rectangle(frame, (bx, by), (bx + bar_w, by + bar_h), (60, 60, 60), 1)

        # Text % Risk
        cv2.putText(frame, f"RISK: {risk:.0f}%", (bx, by - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, risk_color, 1)

        # ── 3. Face Match Info ──
        if self.state.get("face_match"):
            cv2.putText(frame, self.state["face_match"], (15, 88),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (100, 255, 100), 1)

        # ── 4. Thông số AI (3 dòng dưới cùng) ──
        p, y, r = self.state["head_pose"]  # Pitch, Yaw, Roll
        lip_str = f"MAR:{self.state['lip_mar']:.2f}" + (" ⚠" if self.state["lip_moving"] else "")
        info_lines = [
            f"Pitch:{p:+.1f}  Yaw:{y:+.1f}  Roll:{r:+.1f}",
            f"Gaze:{self.state['gaze_score']:.2f}  Emotion:{self.state['emotion']}  {lip_str}",
            f"Faces:{self.state['face_count']}  Violations:{self.state['violation_count']}  Risk:{risk:.0f}",
        ]
        for i, line in enumerate(info_lines):
            cv2.putText(frame, line, (15, h - 80 + i * 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, (220, 220, 220), 1)

        # ── 5. Face Mesh ──
        self.face_mesh.draw(frame, face_data["mesh_results"])

        # ── 6. Hand Skeleton ──
        self.hands.draw(frame, hand_data["results"])

        # ── 7. YOLO Bounding Boxes ──
        self.objects.draw(frame, obj_data["objects"])

        # ── 8. Viền đỏ/cam khi vi phạm ──
        if self.state["status"] != "NORMAL":
            # Viền đỏ đậm cho vi phạm nghiêm trọng, cam nhạt cho cảnh báo
            border_color = (0, 0, 255) if (
                "PHONE"    in self.state["status"] or
                "MULTIPLE" in self.state["status"] or
                "NO FACE"  in self.state["status"]
            ) else (0, 140, 255)
            # Vẽ hình chữ nhật viền dọc theo 4 cạnh frame, dày 4 pixel
            cv2.rectangle(frame, (0, 0), (w - 1, h - 1), border_color, 4)

        return frame

    def get_state_dict(self):
        """
        Trả về dict state để gửi qua SocketIO đến browser.

        Dùng threading.Lock() để đảm bảo thread safety:
            Face Recognition chạy async thread riêng và có thể đang ghi
            vào self.state["face_match"] cùng lúc hàm này được gọi.
            Lock đảm bảo chỉ 1 thread đọc/ghi tại một thời điểm.

        Returns:
            dict với các key browser JavaScript cần để update UI
        """
        with self._lock:
            return {
                "status":          self.state["status"],
                "violation_count": self.state["violation_count"],
                "emotion":         self.state["emotion"],
                "gaze_score":      self.state["gaze_score"],
                "head_pose":       list(self.state["head_pose"]),  # tuple → list để JSON serialize
                "face_count":      self.state["face_count"],
                "hand_visible":    self.state["hand_visible"],
                "phone_detected":  self.state["phone_detected"],
                "face_match":      self.state.get("face_match", ""),
                "objects":         [o["name"] for o in self.state.get("objects_detected", [])],
                "lip_moving":      self.state["lip_moving"],
                "lip_mar":         self.state["lip_mar"],
                "risk_score":      self.state["risk_score"],
                "elapsed":         int(time.time() - self.start_time),  # Giây đã trôi qua
            }
