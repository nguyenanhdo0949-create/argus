"""
╔══════════════════════════════════════════════════════════╗
║  detectors/gaze.py — GAZE / IRIS TRACKING               ║
║                                                          ║
║  Phát hiện hướng nhìn dựa trên vị trí iris trong mắt.  ║
║  Công nghệ: MediaPipe FaceMesh Iris Landmarks           ║
╚══════════════════════════════════════════════════════════╝

Giải thích thuật toán:
    MediaPipe FaceMesh (với refine_landmarks=True) cung cấp thêm
    5 landmark cho mỗi iris (tổng 10 landmark iris cho 2 mắt).

    Cách tính Gaze Score:
        1. Lấy vị trí iris (tâm iris) theo trục X
        2. Lấy giới hạn trái/phải của vùng mắt
        3. Tính tỷ lệ: iris_ratio = (iris_x - eye_left) / (eye_right - eye_left)
           → 0.0 = iris ở cực trái mắt (nhìn sang trái rất mạnh)
           → 0.5 = iris ở giữa mắt (nhìn thẳng)
           → 1.0 = iris ở cực phải mắt (nhìn sang phải rất mạnh)
        4. Deviation từ 0.5: deviation = |ratio - 0.5| * 2 → [0..1]
        5. Gaze Score = trung bình deviation của 2 mắt
"""

# Chỉ số landmark MediaPipe cho vùng viền mắt (Eye Contour)
# Các điểm này tạo thành đường viền ngoài của mắt trái/phải
# Dùng để xác định giới hạn trái/phải của mắt (eye_min_x, eye_max_x)
LEFT_EYE_OUTER  = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
RIGHT_EYE_OUTER = [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]

# Chỉ số tâm iris (điểm 468/473 trong bộ landmark mở rộng của MediaPipe)
# MediaPipe thêm 5 điểm iris mỗi mắt khi refine_landmarks=True:
#   Mắt trái:  468 (tâm), 469, 470, 471, 472
#   Mắt phải: 473 (tâm), 474, 475, 476, 477
LEFT_IRIS_IDX  = 468   # Tâm iris mắt trái
RIGHT_IRIS_IDX = 473   # Tâm iris mắt phải


class GazeDetector:
    """
    Phát hiện hướng nhìn dựa vào vị trí tương đối của iris trong mắt.

    Ưu điểm so với phương pháp khác:
        - Không cần model AI riêng → nhanh, nhẹ
        - Dùng lại kết quả FaceMesh → không tốn thêm tài nguyên
        - Đủ chính xác để phát hiện nhìn lệch rõ ràng
    """

    def process(self, landmarks, w, h):
        """
        Tính Gaze Score cho một frame.

        Args:
            landmarks: danh sách 478 landmark (468 face + 10 iris)
                       None nếu không phát hiện khuôn mặt
            w, h:      chiều rộng và cao frame (không dùng trực tiếp,
                       vì MediaPipe đã chuẩn hóa tọa độ [0..1])

        Returns:
            float [0..1]:
                0.0 → nhìn thẳng (iris ở giữa mắt)
                1.0 → nhìn lệch tối đa (iris ở cực trái hoặc cực phải mắt)
        """
        if landmarks is None:
            return 0.0  # Không có mặt → không thể tính gaze

        try:
            # Tính tỷ lệ iris cho từng mắt
            lr = self._iris_ratio(landmarks, LEFT_EYE_OUTER,  LEFT_IRIS_IDX)
            rr = self._iris_ratio(landmarks, RIGHT_EYE_OUTER, RIGHT_IRIS_IDX)

            # Trung bình 2 mắt → ổn định hơn khi một mắt bị che
            avg = (lr + rr) / 2.0

            # Tính độ lệch từ 0.5 (trung tâm)
            # abs(avg - 0.5): khoảng cách tuyệt đối từ trung tâm
            # * 2: chuẩn hóa về [0..1] (vì max distance từ 0.5 là 0.5)
            deviation = abs(avg - 0.5) * 2.0

            return round(deviation, 3)  # Làm tròn 3 chữ số thập phân

        except Exception:
            return 0.0  # Nếu có lỗi (landmark index out of range...) → trả 0

    def _iris_ratio(self, landmarks, eye_pts, iris_idx):
        """
        Tính tỷ lệ vị trí iris trong vùng mắt theo trục X.

        Công thức:
            ratio = (iris_x - eye_min_x) / (eye_max_x - eye_min_x)

        Args:
            landmarks: danh sách 478 landmark objects (có thuộc tính .x, .y)
            eye_pts:   list chỉ số landmark tạo thành viền mắt
            iris_idx:  chỉ số landmark tâm iris

        Returns:
            float [0..1]:
                0.0 → iris ở cạnh trái viền mắt (nhìn cực trái)
                0.5 → iris ở giữa mắt (nhìn thẳng)
                1.0 → iris ở cạnh phải viền mắt (nhìn cực phải)
        """
        # Lấy tất cả tọa độ X của các điểm viền mắt
        ex = [landmarks[i].x for i in eye_pts]

        # Biên trái và phải của mắt
        ex_min = min(ex)   # Cạnh trái mắt
        ex_max = max(ex)   # Cạnh phải mắt

        # Vị trí X của tâm iris (tọa độ chuẩn hóa [0..1])
        iris_x = landmarks[iris_idx].x

        # Tránh chia cho 0 (mắt không có chiều rộng → landmark không hợp lệ)
        if ex_max - ex_min < 1e-6:
            return 0.5  # Trả về trung tâm nếu không tính được

        # Tỷ lệ vị trí iris trong khoảng [ex_min, ex_max]
        return (iris_x - ex_min) / (ex_max - ex_min)
