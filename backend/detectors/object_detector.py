"""
╔══════════════════════════════════════════════════════════╗
║  detectors/object_detector.py — PHÁT HIỆN VẬT THỂ      ║
║                                                          ║
║  Phát hiện điện thoại, sách, laptop bằng YOLOv8-nano.  ║
╚══════════════════════════════════════════════════════════╝

YOLOv8 (You Only Look Once version 8):
    - Kiến trúc: CNN một giai đoạn (single-stage detector)
      → Nhanh hơn two-stage (Faster R-CNN) vì không có vùng đề xuất
    - Model nano: 6MB, ~3.2M parameters → chạy được trên CPU
    - Được train trên COCO dataset: 80 class vật thể thông dụng
    - Output: bounding box (x1,y1,x2,y2) + class_id + confidence

So sánh các model YOLOv8:
    | Model  | Size  | mAP50 | Speed (CPU) |
    |--------|-------|-------|-------------|
    | nano   | 6MB   | 37.3  | 80ms/img    |
    | small  | 22MB  | 44.9  | 128ms/img   |
    | medium | 52MB  | 50.2  | 234ms/img   |
    → Chọn nano: đủ nhanh ở 30fps, đủ chính xác để phát hiện điện thoại

COCO Classes được dùng:
    67: cell phone (điện thoại)
    73: book      (sách)
    63: laptop    (máy tính xách tay)
    76: scissors  (kéo)
"""
import logging
import cv2      # OpenCV: vẽ bounding box và text
from ultralytics import YOLO  # YOLOv8 Python API của Ultralytics
import config

logger = logging.getLogger(__name__)


class ObjectDetector:
    """
    Phát hiện các vật thể cấm trong phòng thi bằng YOLOv8-nano.

    Chỉ phát hiện các class được định nghĩa trong YOLO_TARGET_CLASSES,
    bỏ qua 70+ class còn lại của COCO (người, ghế, bàn...).
    """

    def __init__(self):
        self.model         = None                         # YOLOv8 model object (None khi chưa load)
        self.target_classes = config.YOLO_TARGET_CLASSES  # Dict {class_id: tên}
        self.confidence    = config.YOLO_CONFIDENCE       # Ngưỡng confidence (0.5)
        self._load_model()  # Load model ngay khi khởi tạo

    def _load_model(self):
        """
        Tải model YOLOv8-nano.

        Lần đầu chạy: Ultralytics tự download yolov8n.pt từ internet
        Từ lần sau: load từ cache local (thư mục dự án)

        Graceful degradation: nếu load thất bại (không có internet, corrupt file...)
        → self.model = None → process() trả về empty → không crash app
        """
        try:
            self.model = YOLO(config.YOLO_MODEL)  # "yolov8n.pt" → load hoặc download
            logger.info("YOLOv8 model loaded: %s", config.YOLO_MODEL)
        except Exception as e:
            logger.error("Không tải được YOLO model: %s", e)
            self.model = None  # Cho phép app tiếp tục chạy không có object detection

    def process(self, frame):
        """
        Chạy YOLOv8 inference trên 1 frame, lọc ra các vật thể cấm.

        Args:
            frame: numpy array BGR (H, W, 3) — YOLOv8 nhận BGR, không cần chuyển RGB

        Returns:
            dict:
                detected (bool): True nếu có ít nhất 1 vật thể cấm
                objects  (list): list of dict:
                    {
                        name:       str   — tên vật thể (ví dụ "cell phone")
                        confidence: float — độ tin cậy [0..1]
                        bbox:       tuple — (x1, y1, x2, y2) tọa độ pixel bounding box
                    }
        """
        result = {
            "detected": False,
            "objects":  [],
        }

        # Nếu model chưa load được → bỏ qua, không crash
        if self.model is None:
            return result

        try:
            # Chạy YOLO inference
            # verbose=False: không in ra console mỗi frame
            # conf=self.confidence: chỉ giữ detection có confidence ≥ 50%
            detections = self.model(frame, verbose=False, conf=self.confidence)

            # detections: list kết quả, mỗi phần tử = 1 ảnh (chỉ có 1 ảnh ở đây)
            for det in detections:
                # det.boxes: tất cả bounding box tìm được trong ảnh
                for box in det.boxes:
                    # cls: class ID (int) theo COCO dataset
                    cls_id = int(box.cls[0])

                    # Chỉ xử lý class có trong danh sách cấm
                    if cls_id in self.target_classes:
                        conf = float(box.conf[0])  # Confidence score [0..1]

                        # xyxy: tọa độ bounding box dạng [x1, y1, x2, y2] (pixel)
                        # x1,y1: góc trên trái | x2,y2: góc dưới phải
                        x1, y1, x2, y2 = [int(v) for v in box.xyxy[0]]

                        obj_name = self.target_classes[cls_id]  # "cell phone", "book", etc.

                        result["objects"].append({
                            "name":       obj_name,
                            "confidence": round(conf, 3),
                            "bbox":       (x1, y1, x2, y2),
                        })
                        result["detected"] = True  # Đánh dấu có phát hiện

        except Exception as e:
            logger.debug("YOLO detection error: %s", e)

        return result

    def draw(self, frame, objects):
        """
        Vẽ bounding box và nhãn cho các vật thể đã phát hiện.

        Thiết kế: box đỏ với label background đỏ → nổi bật, dễ nhận ra.

        Args:
            frame:   numpy array BGR để vẽ lên
            objects: list of dict từ process() (name, confidence, bbox)

        Returns:
            frame đã vẽ bounding boxes
        """
        for obj in objects:
            x1, y1, x2, y2 = obj["bbox"]

            # Label: "cell phone 85%" (tên + confidence %)
            label = f"{obj['name']} {obj['confidence']:.0%}"

            # Vẽ hình chữ nhật bounding box — màu đỏ BGR(0,0,255), dày 2px
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)

            # Tính kích thước text để vẽ background phù hợp
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)

            # Vẽ hình chữ nhật nền cho label (filled=-1) — màu đỏ
            # Vị trí: ngay trên bounding box (y1-th-10 đến y1)
            cv2.rectangle(frame, (x1, y1 - th - 10), (x1 + tw + 10, y1), (0, 0, 255), -1)

            # Vẽ text label màu trắng lên nền đỏ
            cv2.putText(frame, label, (x1 + 5, y1 - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)

        return frame
