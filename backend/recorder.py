"""
╔══════════════════════════════════════════════════════════╗
║  recorder.py — GHI VIDEO CLIP VI PHẠM                  ║
║                                                          ║
║  Buffer các frame camera, lưu thành file MP4 khi có     ║
║  vi phạm nghiêm trọng.                                  ║
╚══════════════════════════════════════════════════════════╝

Cơ chế hoạt động:
    1. Mỗi frame camera: add_frame() → thêm vào deque buffer
    2. deque với maxlen: tự động bỏ frame cũ khi đầy
       → Luôn giữ N frame gần nhất (N = FPS × buffer_seconds)
    3. Khi vi phạm: save_clip() → lấy toàn bộ buffer → ghi video async
    4. Ghi trong thread riêng → không block camera feed

Tính toán buffer size:
    FPS = 15 frame/giây
    buffer_seconds = 8 giây
    buffer_size = 15 × 8 = 120 frame
    → Video clip dài 8 giây trước thời điểm vi phạm
"""
import cv2          # VideoWriter: ghi video MP4
import os           # Đường dẫn file
import datetime     # Format timestamp cho tên file
import threading    # Thread để ghi video không block main thread
import logging
from collections import deque  # deque với maxlen → circular buffer (queue tự xóa cũ)
import config

logger = logging.getLogger(__name__)


class ViolationRecorder:
    """
    Ghi clip video bằng chứng khi phát hiện vi phạm.

    Pattern: Circular Buffer (Ring Buffer)
        deque(maxlen=N) → khi thêm phần tử mới vào deque đầy,
        phần tử cũ nhất bị tự động xóa.
        → Luôn có N frame gần nhất trong bộ nhớ.
    """

    def __init__(self, fps=None, buffer_seconds=None):
        """
        Khởi tạo buffer và cấu hình.

        Args:
            fps:            FPS khi ghi video (None → dùng từ config)
            buffer_seconds: Độ dài clip (giây) (None → dùng từ config)
        """
        self.fps            = fps or config.VIOLATION_CLIP_FPS       # 15 fps
        self.buffer_seconds = buffer_seconds or config.VIOLATION_CLIP_SECONDS  # 8 giây
        self.buffer_size    = self.fps * self.buffer_seconds          # 120 frame

        # deque: double-ended queue, O(1) cho append và popleft
        # maxlen: khi đầy, phần tử cũ nhất bị xóa tự động
        self.frame_buffer = deque(maxlen=self.buffer_size)

        self._recording = False          # Flag: đang ghi video không?
        self._lock      = threading.Lock()  # Mutex bảo vệ frame_buffer (thread safety)

    def add_frame(self, frame):
        """
        Thêm frame vào circular buffer.

        Gọi từ gen_frames() trong app.py mỗi frame camera.
        Dùng Lock vì save_clip() có thể đang đọc buffer cùng lúc.

        Args:
            frame: numpy array BGR (ảnh gốc, KHÔNG có overlay)
                   Dùng frame gốc để video bằng chứng rõ ràng hơn
        """
        if frame is None:
            return

        # Giảm độ phân giải xuống 640x360 để tiết kiệm 75% bộ nhớ (RAM)
        # Tránh lỗi numpy.core._exceptions._ArrayMemoryError khi chạy trên máy yếu
        try:
            h, w = frame.shape[:2]
            if w > 640 or h > 360:
                frame_resized = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
            else:
                frame_resized = frame.copy()
        except Exception:
            frame_resized = frame.copy()

        with self._lock:
            self.frame_buffer.append(frame_resized)

    def save_clip(self, vtype: str) -> str:
        """
        Lưu buffer hiện tại thành video clip MP4.

        Non-blocking: ghi trong thread riêng → hàm này trả về ngay lập tức.
        Chỉ 1 clip được ghi tại một thời điểm (_recording flag).

        Args:
            vtype: mã vi phạm để đặt tên file (ví dụ "PHONE_DETECTED")

        Returns:
            str: đường dẫn file video (rỗng nếu đang bận ghi hoặc buffer trống)
        """
        # Tránh ghi nhiều clip đồng thời (gây đụng độ file writer)
        if self._recording:
            return ""

        self._recording = True
        frames = []

        # Lấy snapshot của buffer (thread-safe)
        with self._lock:
            frames = list(self.frame_buffer)  # Chuyển deque → list để ghi ra ngoài lock

        if not frames:
            self._recording = False
            return ""

        # Tạo tên file theo timestamp
        ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{vtype}_{ts}.mp4"
        filepath = os.path.join(config.VIOLATION_DIR, filename)

        # Ghi video trong background thread để không block camera
        thread = threading.Thread(
            target = self._write_video,
            args   = (frames, filepath),
            daemon = True,  # Kết thúc khi main thread kết thúc
        )
        thread.start()

        return filepath  # Trả về path ngay, chưa ghi xong

    def _write_video(self, frames, filepath):
        """
        Thread worker: ghi danh sách frames thành file MP4.

        cv2.VideoWriter:
            fourcc: codec dùng để encode video
                'mp4v' → MPEG-4 codec, tương thích rộng rãi
            fps: frame rate khi phát lại (15 fps → video dài 8 giây ở 120 frame)
            (w, h): kích thước frame

        Args:
            frames:   list of numpy array BGR (120 frame)
            filepath: đường dẫn file output (.mp4)
        """
        try:
            h, w = frames[0].shape[:2]  # Lấy kích thước từ frame đầu tiên

            # Khởi tạo VideoWriter
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")  # *"mp4v" → unpack string thành 4 ký tự
            writer = cv2.VideoWriter(filepath, fourcc, self.fps, (w, h))

            # Ghi từng frame vào video
            for frame in frames:
                writer.write(frame)

            writer.release()  # Đóng và finalize file video
            logger.info("Đã ghi video vi phạm: %s (%d frames)", filepath, len(frames))

        except Exception as e:
            logger.error("Lỗi ghi video: %s", e)
        finally:
            self._recording = False  # Luôn reset flag dù thành công hay thất bại
