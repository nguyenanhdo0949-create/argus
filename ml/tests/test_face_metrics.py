import numpy as np
import pytest
from argus_ml.face_eval import eer, tar_at_far
from sklearn.metrics import roc_curve


def test_eer_and_tar_on_separable_gaussians() -> None:
    rng = np.random.default_rng(0)
    genuine = rng.normal(0.7, 0.08, 5000)
    impostor = rng.normal(0.1, 0.08, 5000)
    y = np.r_[np.ones(5000), np.zeros(5000)]
    fpr, tpr, thr = roc_curve(y, np.r_[genuine, impostor])
    e, t = eer(fpr, tpr, thr)
    # Hai phân phối chuẩn cách nhau 0,6 = 7,5σ ⇒ EER lý thuyết Φ(−3,75) ≈ 8,8e-5
    assert e < 1e-3 and 0.3 < t < 0.5
    assert tar_at_far(fpr, tpr, 1e-3) > 0.999
    assert tar_at_far(fpr, tpr, 0.0) >= 0.0


def test_eer_symmetric_case() -> None:
    fpr = np.array([0.0, 0.1, 0.2, 0.3, 1.0])
    tpr = np.array([0.0, 0.6, 0.8, 0.9, 1.0])
    thr = np.array([1.0, 0.8, 0.6, 0.4, 0.0])
    e, t = eer(fpr, tpr, thr)
    assert e == pytest.approx(0.2) and t == pytest.approx(0.6)
