"""Đánh giá xác thực khuôn mặt 1:1 (YuNet + SFace — đúng cặp mô hình Core/Edge dùng) trên LFW.

Giao thức chuẩn "LFW 10-fold, unrestricted": 6000 cặp (3000 cùng người, 3000 khác người). Báo cáo:
- ROC, AUC, EER; TAR tại FAR = 1e-2 và 1e-3 (FAR thấp là điều kiện để V01 "thi hộ" không báo oan);
- độ chính xác 10-fold (ngưỡng chọn trên 9 phần, thử trên phần còn lại);
- FAR/FRR tại NGƯỠNG VẬN HÀNH 0,363 (giá trị cấu hình trong hồ sơ chính sách);
- tỷ lệ ảnh không phát hiện được mặt (tính là "không khớp" — bảo thủ).
Dữ liệu tải qua scikit-learn về ml/data/raw/lfw (không commit). LFW là ảnh người nổi tiếng — chỉ
dùng để đo, không dùng huấn luyện, không công bố ảnh.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from sklearn.metrics import auc, roc_curve

ROOT = Path(__file__).resolve().parents[3]
MODELS = ROOT / "models"
PRODUCTION_THRESHOLD = 0.363


class Embedder:
    def __init__(self) -> None:
        self.det = cv2.FaceDetectorYN.create(
            str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (250, 250), 0.6, 0.3, 5
        )
        self.rec = cv2.FaceRecognizerSF.create(
            str(MODELS / "face_recognition_sface_2021dec.onnx"), ""
        )

    def __call__(self, bgr: np.ndarray) -> np.ndarray | None:
        h, w = bgr.shape[:2]
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(bgr)
        if faces is None or len(faces) == 0:
            return None
        # LFW căn giữa mặt cần xác thực ⇒ chọn mặt gần tâm ảnh nhất
        face = min(
            faces, key=lambda f: (f[0] + f[2] / 2 - w / 2) ** 2 + (f[1] + f[3] / 2 - h / 2) ** 2
        )
        feat = self.rec.feature(self.rec.alignCrop(bgr, face)).reshape(-1).astype(np.float32)
        return feat / (np.linalg.norm(feat) or 1.0)


def eer(fpr: np.ndarray, tpr: np.ndarray, thr: np.ndarray) -> tuple[float, float]:
    fnr = 1 - tpr
    i = int(np.nanargmin(np.abs(fnr - fpr)))
    return float((fpr[i] + fnr[i]) / 2), float(thr[i])


def tar_at_far(fpr: np.ndarray, tpr: np.ndarray, target: float) -> float:
    ok = fpr <= target
    return float(tpr[ok].max()) if ok.any() else 0.0


def lfw_pairs(lfw_home: Path) -> tuple[list[tuple[Path, Path]], np.ndarray]:
    """Đọc pairs.txt chuẩn (10 phần × 300 cặp cùng người + 300 cặp khác người)."""
    lines = (lfw_home / "pairs.txt").read_text("utf-8").splitlines()
    root = lfw_home / "lfw_funneled"

    def img(name: str, k: str) -> Path:
        return root / name / f"{name}_{int(k):04d}.jpg"

    pairs, y = [], []
    for line in lines[1:]:
        p = line.split("	")
        if len(p) == 3:
            pairs.append((img(p[0], p[1]), img(p[0], p[2])))
            y.append(1)
        elif len(p) == 4:
            pairs.append((img(p[0], p[1]), img(p[2], p[3])))
            y.append(0)
    return pairs, np.array(y, dtype=int)


def evaluate_lfw(data_home: Path, out_dir: Path) -> dict[str, Any]:
    lfw_home = data_home / "lfw_home"
    if not (lfw_home / "pairs.txt").exists() or not (lfw_home / "lfw_funneled").exists():
        from sklearn.datasets import fetch_lfw_pairs

        # Chỉ để kích hoạt tải tệp gốc (ảnh nhỏ, tập test) — tránh nạp 12 000 ảnh màu vào RAM
        fetch_lfw_pairs(
            subset="test", resize=0.1, data_home=str(data_home), download_if_missing=True
        )
    pairs, y = lfw_pairs(lfw_home)
    emb = Embedder()
    cache: dict[Path, np.ndarray | None] = {}

    def embed(path: Path) -> np.ndarray | None:
        if path not in cache:
            im = cv2.imread(str(path))
            cache[path] = emb(im) if im is not None else None
        return cache[path]

    scores, misses = np.empty(len(y)), 0
    for k, (a, b) in enumerate(pairs):
        ea, eb = embed(a), embed(b)
        if ea is None or eb is None:
            misses += 1
            scores[k] = -1.0
        else:
            scores[k] = float(ea @ eb)
    fpr, tpr, thr = roc_curve(y, scores)
    e, e_thr = eer(fpr, tpr, thr)
    folds = np.repeat(
        np.arange(10), len(y) // 10
    )  # pairs.txt: 10 phần × 600 cặp (300 cùng người + 300 khác)
    accs = []
    for f in range(10):
        tr, te = folds != f, folds == f
        cand = np.unique(scores[tr])
        best = max(cand, key=lambda t: float(np.mean((scores[tr] >= t) == y[tr])))
        accs.append(float(np.mean((scores[te] >= best) == y[te])))
    prod = scores >= PRODUCTION_THRESHOLD
    res = {
        "dataset": "LFW 10-fold (6000 cặp)",
        "models": "YuNet 2023mar + SFace 2021dec (OpenCV Zoo)",
        "pairs": len(y),
        "face_not_found_pairs": misses,
        "roc_auc": round(float(auc(fpr, tpr)), 5),
        "eer": round(e, 4),
        "eer_threshold": round(e_thr, 4),
        "tar_at_far_1e-2": round(tar_at_far(fpr, tpr, 1e-2), 4),
        "tar_at_far_1e-3": round(tar_at_far(fpr, tpr, 1e-3), 4),
        "accuracy_10fold_mean": round(float(np.mean(accs)), 4),
        "accuracy_10fold_std": round(float(np.std(accs)), 4),
        "at_production_threshold": {
            "threshold": PRODUCTION_THRESHOLD,
            "far": round(float(np.mean(prod[y == 0])), 5),
            "frr": round(float(np.mean(~prod[y == 1])), 5),
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "face_lfw.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    _plot(fpr, tpr, res, out_dir / "face_lfw_roc.png")
    return res


def _plot(fpr: np.ndarray, tpr: np.ndarray, res: dict[str, Any], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(5.2, 4.2), dpi=150)
    ax.semilogx(np.clip(fpr, 1e-4, 1), tpr, color="#2a78d6", lw=2)
    far_op = res["at_production_threshold"]["far"] or 1e-4
    ax.axvline(far_op, color="#898781", lw=1, ls="--")
    ax.text(
        far_op * 1.15,
        0.55,
        f"ngưỡng vận hành {res['at_production_threshold']['threshold']}",
        color="#52514e",
        fontsize=8,
    )
    ax.set_xlabel("Tỷ lệ chấp nhận nhầm (FAR, thang log)")
    ax.set_ylabel("Tỷ lệ chấp nhận đúng (TAR)")
    ax.set_title(
        f"YuNet + SFace trên LFW — AUC {res['roc_auc']:.4f}, EER {res['eer']:.3f}", fontsize=9
    )
    ax.grid(True, which="both", color="#e1e0d9", lw=0.6)
    ax.set_xlim(1e-4, 1)
    ax.set_ylim(0.5, 1.001)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
