"""
╔══════════════════════════════════════════════════════════╗
║  detectors/lip_movement.py — PHÁT HIỆN THÌ THẦM        ║
║                                                          ║
║  Dùng thuật toán Mouth Aspect Ratio (MAR) từ các        ║
║  điểm landmark MediaPipe FaceMesh.                      ║
╚══════════════════════════════════════════════════════════╝

Giải thích thuật toán MAR (Mouth Aspect Ratio):
    Lấy cảm hứng từ EAR (Eye Aspect Ratio) trong phát hiện ngáp/ngủ gật.

    Công thức:
        MAR = (A + B) / (2 × C)

        Trong đó:
            A = khoảng cách Euclidean giữa điểm môi trên (82) và môi dưới (317)
            B = khoảng cách Euclidean giữa điểm môi trên (87) và môi dưới (312)
            C = khoảng cách Euclidean giữa khóe miệng trái (78) và phải (308)

        Giải thích:
            A, B: khoảng cách dọc của 2 cặp điểm → đo độ mở miệng theo chiều đứng
            C:    khoảng cách ngang → chiều rộng miệng (cố định khi mở/đóng miệng)
            MAR = tỷ lệ giữa độ mở dọc / chiều rộng ngang

        Giá trị:
            Miệng đóng: MAR ≈ 0.1 - 0.2 (khoảng cách dọc nhỏ hơn ngang nhiều)
            Miệng hơi mở: MAR ≈ 0.25 - 0.35
            Miệng mở (thì thầm): MAR > 0.35 (ngưỡng config)
            Miệng mở to: MAR ≈ 0.5 - 0.7

    Phát hiện liên tục:
        Không phải MAR > threshold 1 frame là alert ngay.
        Cần LIP_MOVEMENT_FRAMES frame liên tiếp (mặc định 20 frame)
        → tránh false positive khi cười, hắt hơi bình thường.
"""
import logging
import config  # Để đọc LIP_MAR_THRESHOLD và LIP_MOVEMENT_FRAMES

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════
#  LANDMARK INDICES (MediaPipe Face Mesh)
# ══════════════════════════════════════════════════════════
# Tra cứu tại: https://mediapipe.dev/solutions/face_mesh
# Tổng 478 landmark (468 face + 10 iris)

# 4 điểm khung miệng chính:
MOUTH_TOP    = 13    # Điểm môi trên trong (phía dưới răng trên)
MOUTH_BOTTOM = 14    # Điểm môi dưới trong (phía trên răng dưới)
MOUTH_LEFT   = 78    # Khóe miệng trái
MOUTH_RIGHT  = 308   # Khóe miệng phải

# 4 điểm phụ để tính MAR chính xác hơn (2 cặp vertical):
MOUTH_UPPER_1 = 82   # Môi trên, lệch trái
MOUTH_UPPER_2 = 87   # Môi trên, lệch phải
MOUTH_LOWER_1 = 312  # Môi dưới, tương ứng với UPPER_1
MOUTH_LOWER_2 = 317  # Môi dưới, tương ứng với UPPER_2
# → Dùng 2 cặp thay vì 1 cặp → kết quả ổn định hơn khi miệng hơi lệch


class LipMovementDetector:
    """
    Phát hiện chuyển động môi bất thường — dấu hiệu thí sinh thì thầm.

    State Machine (máy trạng thái):
        _lip_open_count: bộ đếm frame miệng đang mở
            - Tăng +1 mỗi frame có MAR > threshold
            - Giảm -1 mỗi frame có MAR ≤ threshold (không reset ngay về 0)
            - Khi đạt LIP_MOVEMENT_FRAMES → detected = True → alert
        → Thiết kế này tránh nhấp nháy (flickering) khi MAR dao động gần ngưỡng
    """

    def __init__(self):
        """Khởi tạo với ngưỡng từ config."""
        self.threshold   = config.LIP_MAR_THRESHOLD    # MAR threshold (mặc định 0.35)
        self.count_limit = config.LIP_MOVEMENT_FRAMES  # Frame liên tiếp cần (mặc định 20)
        self._lip_open_count = 0      # Bộ đếm frame miệng mở
        self._current_mar    = 0.0    # Giá trị MAR hiện tại (để hiển thị trên overlay)
        self._detected       = False  # Trạng thái phát hiện hiện tại

    def process(self, landmarks) -> dict:
        """
        Phân tích landmarks, tính MAR, cập nhật bộ đếm.

        Args:
            landmarks: danh sách 478 landmark objects (từ MediaPipe FaceMesh)
                       None nếu không thấy khuôn mặt trong frame

        Returns:
            dict:
                detected   (bool):  True nếu phát hiện thì thầm
                mar        (float): giá trị MAR hiện tại [0..1+]
                open_count (int):   số frame đang đếm trong chuỗi liên tiếp
        """
        result = {
            "detected":   False,
            "mar":        0.0,
            "open_count": 0,
        }

        if landmarks is None:
            # Không thấy mặt → reset bộ đếm
            self._lip_open_count = 0
            self._detected = False
            return result

        try:
            # Bước 1: Tính MAR
            mar = self._compute_mar(landmarks)
            self._current_mar = mar
            result["mar"] = round(mar, 3)

            # Bước 2: Cập nhật bộ đếm
            if mar > self.threshold:
                # Miệng đang mở quá ngưỡng → tăng đếm
                self._lip_open_count += 1
            else:
                # Miệng đóng → giảm đếm (không về 0 ngay → chống flickering)
                self._lip_open_count = max(0, self._lip_open_count - 1)

            result["open_count"] = self._lip_open_count

            # Bước 3: Kiểm tra ngưỡng frame
            if self._lip_open_count >= self.count_limit:
                # Đã thì thầm đủ lâu → cảnh báo
                result["detected"] = True
                self._detected = True
            else:
                self._detected = False

        except Exception as e:
            logger.debug("LipMovement error: %s", e)

        return result

    def _compute_mar(self, landmarks) -> float:
        """
        Tính Mouth Aspect Ratio (MAR).

        Công thức: MAR = (A + B) / (2 × C)
            A = dist(MOUTH_UPPER_1, MOUTH_LOWER_1)  # Khoảng dọc cặp 1
            B = dist(MOUTH_UPPER_2, MOUTH_LOWER_2)  # Khoảng dọc cặp 2
            C = dist(MOUTH_LEFT, MOUTH_RIGHT)        # Khoảng ngang

        Args:
            landmarks: danh sách 478 landmark objects

        Returns:
            float: giá trị MAR (thường 0.05 - 0.7)
        """
        # Khoảng cách dọc: trên - dưới (2 cặp để tính trung bình)
        A = self._dist(landmarks, MOUTH_UPPER_1, MOUTH_LOWER_1)
        B = self._dist(landmarks, MOUTH_UPPER_2, MOUTH_LOWER_2)

        # Khoảng cách ngang: trái - phải (độ rộng miệng — ổn định khi mở/đóng)
        C = self._dist(landmarks, MOUTH_LEFT, MOUTH_RIGHT)

        # Tránh chia cho 0 (landmark không hợp lệ)
        if C < 1e-6:
            return 0.0

        # MAR: tỷ lệ dọc/ngang (không có đơn vị — dimensionless ratio)
        mar = (A + B) / (2.0 * C)
        return mar

    def _dist(self, landmarks, idx1: int, idx2: int) -> float:
        """
        Tính khoảng cách Euclidean 2D giữa 2 landmark.

        Dùng tọa độ chuẩn hóa (.x, .y) thay vì pixel.
        → Kết quả không phụ thuộc vào độ phân giải frame.

        Công thức: dist = sqrt((x1-x2)² + (y1-y2)²)

        Args:
            landmarks: danh sách landmark objects
            idx1, idx2: chỉ số 2 landmark cần tính khoảng cách

        Returns:
            float: khoảng cách Euclidean (tọa độ chuẩn hóa [0..1])
        """
        p1 = landmarks[idx1]
        p2 = landmarks[idx2]
        # Công thức khoảng cách Euclidean (định lý Pythagoras trong 2D)
        return ((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2) ** 0.5

    def get_mar(self) -> float:
        """Lấy giá trị MAR hiện tại (thread-safe vì chỉ đọc float)."""
        return self._current_mar

    def is_detected(self) -> bool:
        """Trả về trạng thái phát hiện thì thầm hiện tại."""
        return self._detected

    def reset(self):
        """
        Reset toàn bộ state về ban đầu.
        Gọi khi bắt đầu phiên thi mới (processor.set_session() gọi hàm này).
        """
        self._lip_open_count = 0
        self._detected       = False
        self._current_mar    = 0.0
