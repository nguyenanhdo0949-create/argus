"""
╔══════════════════════════════════════════════════════════╗
║  detectors/emotion.py — NHẬN DIỆN CẢM XÚC (ASYNC)     ║
║                                                          ║
║  Phân tích cảm xúc bằng DeepFace, chạy trong thread    ║
║  riêng để không làm chậm camera feed chính.             ║
╚══════════════════════════════════════════════════════════╝

DeepFace Emotion Model:
    - Model mặc định: Mini-Xception (nhẹ và nhanh)
    - 7 nhãn cảm xúc: angry, disgust, fear, happy, sad, surprise, neutral
    - Input: ảnh BGR (OpenCV) hoặc RGB
    - Output: dominant_emotion (tên cảm xúc nổi trội nhất)

Tại sao chạy async?
    DeepFace.analyze() mất ~200-500ms/lần trên CPU
    Nếu chạy đồng bộ: block camera feed → FPS giảm từ 30 xuống 2-5
    Giải pháp: spawn thread riêng mỗi EMOTION_INTERVAL giây
    → Camera feed không bị ảnh hưởng, cảm xúc cập nhật mỗi 5 giây

Thread Safety:
    current_emotion được đọc bởi main thread (get_state_dict)
    và ghi bởi worker thread (_analyze).
    Dùng threading.Lock() để tránh race condition.
"""
import os
# Đặt trước khi import TensorFlow/protobuf
os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"

import threading  # Để spawn async thread
import time       # time.time(): lấy timestamp hiện tại
import logging
import config     # EMOTION_INTERVAL: khoảng thời gian giữa 2 lần phân tích

logger = logging.getLogger(__name__)


class EmotionDetector:
    """
    Detector cảm xúc khuôn mặt — chạy bất đồng bộ (async).

    Cơ chế:
        - Lần đầu import DeepFace được lazy-loaded (chỉ khi _analyze() chạy)
          → Tránh chậm startup của app
        - Mỗi lần phân tích: tạo 1 daemon thread mới
          → daemon thread tự kết thúc khi main thread kết thúc
    """

    def __init__(self):
        self.current_emotion   = "neutral"   # Cảm xúc mặc định khi chưa phân tích
        self.last_analysis_time = 0           # Timestamp lần phân tích gần nhất (0 = chưa lần nào)
        self.interval = config.EMOTION_INTERVAL  # Giây giữa 2 lần phân tích (mặc định 5)
        self._lock = threading.Lock()         # Mutex bảo vệ current_emotion

    def process_async(self, frame):
        """
        Kích hoạt phân tích cảm xúc nếu đã qua interval.

        Gọi trong main thread mỗi frame (mỗi ~33ms ở 30fps).
        Nhưng thực sự spawn thread chỉ mỗi EMOTION_INTERVAL giây.

        Args:
            frame: numpy array BGR từ OpenCV (frame camera hiện tại)
        """
        now = time.time()

        # Kiểm tra cooldown: nếu chưa đến lúc phân tích → return ngay
        if now - self.last_analysis_time < self.interval:
            return

        # Đến lúc phân tích → cập nhật timestamp và spawn thread
        self.last_analysis_time = now

        # frame.copy(): tạo bản sao để thread có thể xử lý độc lập
        # Quan trọng: nếu dùng frame gốc, main thread có thể modify nó
        # trong khi worker thread đang đọc → data corruption
        thread = threading.Thread(
            target   = self._analyze,
            args     = (frame.copy(),),
            daemon   = True,   # Thread tự kết thúc khi chương trình chính kết thúc
        )
        thread.start()  # Chạy ngay lập tức, không chờ kết quả

    def _analyze(self, frame):
        """
        Thread worker: thực sự phân tích cảm xúc bằng DeepFace.

        Chạy trong background thread — không block main thread.
        Khi hoàn thành → cập nhật current_emotion qua Lock.

        Args:
            frame: bản sao numpy array BGR để phân tích
        """
        try:
            # Lazy import: DeepFace chỉ được import khi thực sự cần
            # → Tránh chờ lần đầu khi khởi động app
            from deepface import DeepFace

            results = DeepFace.analyze(
                frame,
                actions          = ["emotion"],  # Chỉ phân tích cảm xúc, bỏ qua age/gender/race
                enforce_detection = False,        # Không raise lỗi nếu không thấy mặt → trả None
                silent           = True,          # Tắt progress bar và log của DeepFace
            )

            # results là list (1 phần tử cho 1 mặt, nhiều phần tử cho nhiều mặt)
            if results and len(results) > 0:
                # Lấy dominant_emotion của khuôn mặt đầu tiên
                dominant = results[0].get("dominant_emotion", "neutral")

                # Dùng Lock để ghi an toàn vào biến chia sẻ
                with self._lock:
                    self.current_emotion = dominant

        except Exception as e:
            # Không raise exception → thread kết thúc âm thầm
            # Chỉ ghi debug log (không phải error → không spam console)
            logger.debug("Emotion analysis error: %s", e)

    def get_emotion(self) -> str:
        """
        Lấy cảm xúc hiện tại (thread-safe).

        Gọi bởi main thread để đọc kết quả phân tích mới nhất.
        Dùng Lock vì có thể _analyze() đang ghi cùng lúc.

        Returns:
            str: tên cảm xúc ('neutral', 'happy', 'sad', 'angry',
                               'surprise', 'fear', 'disgust')
        """
        with self._lock:
            return self.current_emotion
