"""
╔══════════════════════════════════════════════════════════╗
║  detectors/hand_detector.py — PHÁT HIỆN BÀN TAY        ║
║                                                          ║
║  Phát hiện tay trong khung hình bằng MediaPipe Hands.   ║
╚══════════════════════════════════════════════════════════╝

MediaPipe Hands:
    - Phát hiện và track tay với 21 landmark mỗi bàn tay
    - Landmark: 5 ngón × 4 khớp + cổ tay = 21 điểm
    - Đánh dấu cả bàn tay trái và phải
    - Chạy real-time trên CPU (nhẹ hơn các model tay khác)

Ứng dụng trong phòng thi:
    Thí sinh bình thường ngồi thi: tay đặt trên bàn, dưới khung hình camera.
    Nếu tay xuất hiện rõ trong khung hình → nghi ngờ:
        - Đang lấy phao thi từ túi
        - Đang truyền tay (nhìn bài)
        - Đang dùng vật dụng không được phép
"""
import mediapipe.python.solutions.hands         as mp_hands  # Model nhận diện tay
import mediapipe.python.solutions.drawing_utils as mp_draw   # Vẽ skeleton tay


class HandDetector:
    """
    Phát hiện bàn tay xuất hiện trong khung hình camera.

    Đơn giản và nhanh: chỉ cần biết "có tay không?" — không cần
    phân tích cử chỉ hay đếm ngón tay.
    """

    def __init__(self, max_hands=2, detection_conf=0.5, tracking_conf=0.5):
        """
        Khởi tạo MediaPipe Hands model.

        Args:
            max_hands:      Số tay tối đa cần track (2 = đủ cho 1 người)
            detection_conf: Confidence tối thiểu để phát hiện tay lần đầu [0..1]
            tracking_conf:  Confidence tối thiểu để tiếp tục track [0..1]
        """
        self.hands = mp_hands.Hands(
            max_num_hands            = max_hands,       # Tối đa 2 bàn tay
            min_detection_confidence = detection_conf,  # 0.5 = 50% tin cậy để detect
            min_tracking_confidence  = tracking_conf,   # 0.5 = 50% tin cậy để track liên tục
        )

    def process(self, rgb_frame):
        """
        Phát hiện tay trong 1 frame.

        Args:
            rgb_frame: numpy array RGB (H, W, 3)
                       MediaPipe yêu cầu RGB, không phải BGR

        Returns:
            dict:
                detected   (bool): True nếu có ít nhất 1 bàn tay
                hand_count (int):  Số bàn tay phát hiện được
                results    (obj):  MediaPipe raw results (để vẽ skeleton)
        """
        results = self.hands.process(rgb_frame)

        # multi_hand_landmarks: list các bàn tay, None nếu không phát hiện
        detected   = bool(results.multi_hand_landmarks)
        hand_count = len(results.multi_hand_landmarks) if detected else 0

        return {
            "detected":   detected,
            "hand_count": hand_count,
            "results":    results,   # Trả về raw results để _draw_overlay() vẽ
        }

    def draw(self, frame, results):
        """
        Vẽ skeleton bàn tay (21 điểm + đường nối) lên frame.

        HAND_CONNECTIONS: danh sách các cặp điểm cần nối thành đường
        (ngón tay, lòng bàn tay...)

        Màu:
            Điểm landmark: vàng cam (255, 180, 0) BGR
            Đường nối:     cam đậm (200, 120, 0) BGR

        Args:
            frame:   numpy array BGR để vẽ lên
            results: MediaPipe Hands raw results

        Returns:
            frame đã vẽ skeleton tay
        """
        if results and results.multi_hand_landmarks:
            for hlm in results.multi_hand_landmarks:
                mp_draw.draw_landmarks(
                    frame,
                    hlm,                       # Landmark của 1 bàn tay
                    mp_hands.HAND_CONNECTIONS, # Danh sách kết nối giữa các điểm
                    # DrawingSpec điểm: màu vàng cam, dày 2px, bán kính 3px
                    mp_draw.DrawingSpec(color=(255, 180, 0), thickness=2, circle_radius=3),
                    # DrawingSpec đường nối: màu cam đậm, dày 2px
                    mp_draw.DrawingSpec(color=(200, 120, 0), thickness=2),
                )
        return frame
