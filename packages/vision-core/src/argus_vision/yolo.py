"""Detector + pose họ YOLO (v8/11) chạy ONNX — tiền xử lý letterbox, hậu xử lý NMS bằng numpy/OpenCV.

Đầu ra ONNX chuẩn (không NMS trong đồ thị):
  detect: (1, 4 + C, N)  — cx, cy, w, h, điểm C lớp
  pose:   (1, 5 + 51, N) — cx, cy, w, h, điểm người, 17 × (x, y, conf)
Có thể thay bằng mô hình Apache-2.0 cùng định dạng (V.7) mà không đổi code.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from argus_vision.runtime import active_provider, create_session, timed_run
from argus_vision.types import Box, Detection, Person

#: DirectML không an toàn khi gọi Run song song — KỂ CẢ giữa các session khác nhau trên cùng thiết bị (pose, detect,
#: ROI của nhiều camera): ≥ 4 camera ⇒ lỗi `DmlCommandRecorder … 80004005`, luồng xử lý chết (đo ở P6.3). GPU vốn
#: phục vụ tuần tự ⇒ một khóa chung cho mọi session DML; CUDA/CPU giữ khóa riêng từng session.
_DML_LOCK = threading.Lock()
log = logging.getLogger(__name__)

COCO = [
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "airplane",
    "bus",
    "train",
    "truck",
    "boat",
    "traffic light",
    "fire hydrant",
    "stop sign",
    "parking meter",
    "bench",
    "bird",
    "cat",
    "dog",
    "horse",
    "sheep",
    "cow",
    "elephant",
    "bear",
    "zebra",
    "giraffe",
    "backpack",
    "umbrella",
    "handbag",
    "tie",
    "suitcase",
    "frisbee",
    "skis",
    "snowboard",
    "sports ball",
    "kite",
    "baseball bat",
    "baseball glove",
    "skateboard",
    "surfboard",
    "tennis racket",
    "bottle",
    "wine glass",
    "cup",
    "fork",
    "knife",
    "spoon",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
    "chair",
    "couch",
    "potted plant",
    "bed",
    "dining table",
    "toilet",
    "tv",
    "laptop",
    "mouse",
    "remote",
    "keyboard",
    "cell phone",
    "microwave",
    "oven",
    "toaster",
    "sink",
    "refrigerator",
    "book",
    "clock",
    "vase",
    "scissors",
    "teddy bear",
    "hair drier",
    "toothbrush",
]
#: Ánh xạ nhãn COCO → nhãn nghiệp vụ ARGUS (mô hình chuyên biệt P4 dùng trực tiếp nhãn nghiệp vụ)
#: Không ánh xạ "clock" → watch: lớp clock của COCO chủ yếu là đồng hồ treo tường ⇒ báo động giả.
COCO_TO_ARGUS = {
    "cell phone": "phone",
    "remote": "phone",
    "book": "book",
    "laptop": "laptop",
    "keyboard": "keyboard",
    "mouse": "mouse",
    "tv": "screen",
}

Arr = npt.NDArray[np.float32]


def letterbox(img: npt.NDArray[np.uint8], size: int) -> tuple[Arr, float, tuple[float, float]]:
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nw, nh = round(w * r), round(h * r)
    resized = (
        cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR) if (nw, nh) != (w, h) else img
    )
    pad_w, pad_h = (size - nw) / 2, (size - nh) / 2
    top, bottom = round(pad_h - 0.1), round(pad_h + 0.1)
    left, right = round(pad_w - 0.1), round(pad_w + 0.1)
    canvas = cv2.copyMakeBorder(
        resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114)
    )
    # BGR→RGB, /255, HWC→NCHW trong MỘT lượt C++ (nhả GIL) thay cho cvtColor+transpose+astype+chia+ascontiguousarray
    # (3 bản sao float 4,9 MB, phần lớn giữ GIL): 4,1 → 2,6 ms/khung 1080p, sai khác ≤ 1 ulp (đo P6.3)
    blob = cv2.dnn.blobFromImage(canvas, 1 / 255.0, swapRB=True)
    return np.asarray(blob, dtype=np.float32), float(r), (float(left), float(top))


def nms(boxes: Arr, scores: Arr, iou: float) -> list[int]:
    """NMS tham lam (vector hóa) — boxes dạng x1,y1,x2,y2."""
    order = scores.argsort()[::-1]
    keep: list[int] = []
    x1, y1, x2, y2 = boxes.T
    areas = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = (xx2 - xx1).clip(0) * (yy2 - yy1).clip(0)
        ovr = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][ovr <= iou]
    return keep


def _xywh_to_xyxy(b: Arr) -> Arr:
    out = np.empty_like(b)
    out[:, 0] = b[:, 0] - b[:, 2] / 2
    out[:, 1] = b[:, 1] - b[:, 3] / 2
    out[:, 2] = b[:, 0] + b[:, 2] / 2
    out[:, 3] = b[:, 1] + b[:, 3] / 2
    return out


def decode_detect(
    raw: Arr, conf: float, iou: float, names: list[str], max_det: int = 100
) -> list[tuple[Arr, float, int]]:
    """raw: (4 + C, N) → [(box xyxy trong không gian letterbox, điểm, lớp)]; NMS theo từng lớp."""
    pred = raw.T  # (N, 4 + C)
    cls_scores = pred[:, 4:]
    cls = cls_scores.argmax(axis=1)
    score = cls_scores[np.arange(len(cls)), cls]
    mask = score >= conf
    if not mask.any():
        return []
    boxes = _xywh_to_xyxy(pred[mask, :4])
    score, cls = score[mask], cls[mask]
    out: list[tuple[Arr, float, int]] = []
    for c in np.unique(cls):
        idx = np.where(cls == c)[0]
        for k in nms(boxes[idx], score[idx], iou):
            j = idx[k]
            out.append((boxes[j], float(score[j]), int(c)))
    out.sort(key=lambda t: t[1], reverse=True)
    return out[:max_det]


def decode_pose(
    raw: Arr, conf: float, iou: float, max_det: int = 60
) -> list[tuple[Arr, float, Arr]]:
    pred = raw.T  # (N, 56)
    mask = pred[:, 4] >= conf
    if not mask.any():
        return []
    p = pred[mask]
    boxes = _xywh_to_xyxy(p[:, :4])
    keep = nms(boxes, p[:, 4], iou)[:max_det]
    return [(boxes[i], float(p[i, 4]), p[i, 5:].reshape(17, 3)) for i in keep]


class _Base:
    def __init__(self, model: Path | str, size: int, conf: float, iou: float, prefer: str) -> None:
        self.model_path = Path(model)
        self.session = create_session(model, prefer)
        self.input = self.session.get_inputs()[0].name
        shape = self.session.get_inputs()[0].shape
        self.size = int(shape[2]) if isinstance(shape[2], int) else size
        self.conf, self.iou = conf, iou
        # Một session không được Run song song (DirectML); với DirectML khóa còn phải dùng chung giữa các session
        self._lock = (
            _DML_LOCK
            if active_provider(self.session) == "DmlExecutionProvider"
            else threading.Lock()
        )
        self.fell_back = False  # đã chuyển sang CPU vì GPU lỗi khi đang chạy (chế độ suy giảm)
        self._swap = threading.Lock()

    def _infer(self, blob: Arr) -> Arr:
        """Chạy mô hình; GPU lỗi khi đang chạy (driver sập, eGPU bị rút, "device removed") ⇒ tạo lại session trên
        CPU một lần và chạy lại — không để mọi khung sau đó đều lỗi (chaos test P6.4)."""
        session, lock = self.session, self._lock
        try:
            return timed_run(session, lock, {self.input: blob})[0][0]  # type: ignore[index, no-any-return]
        except Exception:
            if active_provider(session) == "CPUExecutionProvider":
                raise
            with self._swap:
                if self.session is session:  # luồng khác có thể đã chuyển
                    log.exception(
                        "GPU lỗi khi suy luận %s — chuyển sang CPU (chế độ suy giảm)",
                        self.model_path.name,
                    )
                    self.session, self._lock, self.fell_back = (
                        create_session(self.model_path, "cpu"),
                        threading.Lock(),
                        True,
                    )
            return timed_run(self.session, self._lock, {self.input: blob})[0][0]  # type: ignore[index, no-any-return]

    def _run(self, img: npt.NDArray[np.uint8]) -> tuple[Arr, float, tuple[float, float]]:
        blob, r, (dx, dy) = letterbox(img, self.size)
        return self._infer(blob), r, (dx, dy)


def _unletter(b: Arr, r: float, dx: float, dy: float, w: int, h: int) -> Box:
    return Box(
        float(np.clip((b[0] - dx) / r, 0, w - 1)),
        float(np.clip((b[1] - dy) / r, 0, h - 1)),
        float(np.clip((b[2] - dx) / r, 0, w - 1)),
        float(np.clip((b[3] - dy) / r, 0, h - 1)),
    )


class YoloDetector(_Base):
    def __init__(
        self,
        model: Path | str,
        size: int = 640,
        conf: float = 0.3,
        iou: float = 0.5,
        prefer: str = "auto",
        names: list[str] | None = None,
    ) -> None:
        super().__init__(model, size, conf, iou, prefer)
        self.names = names or COCO

    def __call__(self, img: npt.NDArray[np.uint8]) -> list[Detection]:
        h, w = img.shape[:2]
        raw, r, (dx, dy) = self._run(img)
        out = []
        for b, s, c in decode_detect(raw, self.conf, self.iou, self.names):
            name = self.names[c] if c < len(self.names) else str(c)
            out.append(
                Detection(_unletter(b, r, dx, dy, w, h), s, c, COCO_TO_ARGUS.get(name, name))
            )
        return out


class YoloPose(_Base):
    def __init__(
        self,
        model: Path | str,
        size: int = 640,
        conf: float = 0.35,
        iou: float = 0.5,
        prefer: str = "auto",
    ) -> None:
        super().__init__(model, size, conf, iou, prefer)

    def __call__(self, img: npt.NDArray[np.uint8]) -> list[Person]:
        h, w = img.shape[:2]
        raw, r, (dx, dy) = self._run(img)
        people = []
        for b, s, k in decode_pose(raw, self.conf, self.iou):
            kp = k.astype(np.float32).copy()
            kp[:, 0] = np.clip((kp[:, 0] - dx) / r, 0, w - 1)
            kp[:, 1] = np.clip((kp[:, 1] - dy) / r, 0, h - 1)
            people.append(Person(_unletter(b, r, dx, dy, w, h), s, kp))
        return people
