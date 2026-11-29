"""Suy luận theo ô chồng lấn (SAHI — Akyon et al., 2022) cho vật nhỏ trên toàn khung hình.

Chia ảnh thành các ô `tile`×`tile` chồng lấn `overlap`, chạy detector trên từng ô ở độ phân giải gốc
(vật nhỏ không bị thu nhỏ thêm), cộng một lượt toàn khung (vật lớn), rồi gộp bằng NMS theo lớp.
Chi phí tăng theo số ô ⇒ ARGUS dùng mặc định cách soi vùng bàn/tay theo lịch (roi.py); SAHI dành
cho camera ít người nhưng góc rộng, hoặc chế độ quét định kỳ toàn phòng.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from argus_vision.types import Box, Detection
from argus_vision.yolo import YoloDetector, nms


def tiles(width: int, height: int, tile: int, overlap: float) -> list[tuple[int, int, int, int]]:
    step = max(1, int(tile * (1 - overlap)))
    xs = list(range(0, max(1, width - tile) + 1, step))
    ys = list(range(0, max(1, height - tile) + 1, step))
    if xs[-1] + tile < width:
        xs.append(width - tile)
    if ys[-1] + tile < height:
        ys.append(height - tile)
    return [(x, y, min(width, x + tile), min(height, y + tile)) for y in ys for x in xs]


def sliced_detect(
    det: YoloDetector,
    img: npt.NDArray[np.uint8],
    tile: int = 640,
    overlap: float = 0.2,
    iou: float = 0.5,
    full_frame: bool = True,
) -> list[Detection]:
    h, w = img.shape[:2]
    found: list[Detection] = list(det(img)) if full_frame else []
    if w > tile or h > tile:
        for x1, y1, x2, y2 in tiles(w, h, tile, overlap):
            for d in det(img[y1:y2, x1:x2]):
                found.append(
                    Detection(
                        Box(d.box.x1 + x1, d.box.y1 + y1, d.box.x2 + x1, d.box.y2 + y1),
                        d.score,
                        d.cls,
                        d.label,
                    )
                )
    out: list[Detection] = []
    for c in {d.cls for d in found}:
        group = [d for d in found if d.cls == c]
        boxes = np.array([d.box.as_tuple() for d in group], dtype=np.float32)
        scores = np.array([d.score for d in group], dtype=np.float32)
        out += [group[i] for i in nms(boxes, scores, iou)]
    return sorted(out, key=lambda d: -d.score)
