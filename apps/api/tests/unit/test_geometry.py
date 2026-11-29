import numpy as np
import pytest
from argus_api.domain.geometry import (
    apply_homography,
    dori_level,
    fit_homography,
    reprojection_rmse,
    row_label,
    seat_coverage,
    seat_grid,
)


def test_homography_recovers_known_transform() -> None:
    h_true = np.array([[0.012, 0.001, -1.5], [0.0005, 0.015, -0.8], [0.0001, 0.0002, 1.0]])
    src = np.array(
        [[100, 120], [1800, 140], [1750, 1000], [150, 980], [960, 540], [400, 700]], dtype=float
    )
    dst = apply_homography(h_true, src)
    h = fit_homography(src, dst)
    assert reprojection_rmse(h, src, dst) < 1e-6
    assert np.allclose(h, h_true, atol=1e-6)


def test_homography_rejects_degenerate_points() -> None:
    collinear = np.array([[0, 0], [1, 1], [2, 2], [3, 3]], dtype=float)
    with pytest.raises(ValueError):
        fit_homography(collinear, collinear)


def test_dori_example_from_plan() -> None:
    # Phòng 8×7 m, camera giữa tường trước nhìn vào phòng, HFOV 90°, ghế xa nhất 7 m (Phần VI.11)
    cov4 = seat_coverage(4.0, 0.0, 90.0, 90.0, 2560, 4.0, 7.0)
    cov8 = seat_coverage(4.0, 0.0, 90.0, 90.0, 3840, 4.0, 7.0)
    assert cov4.ppm == pytest.approx(182.9, abs=0.2)
    assert cov4.level == "RECOGNIZE"
    assert cov8.ppm == pytest.approx(274.3, abs=0.2)
    assert cov8.level == "IDENTIFY"
    behind = seat_coverage(4.0, 0.0, 90.0, 90.0, 3840, 4.0, -2.0)
    assert not behind.in_fov
    assert behind.level == "NONE"
    assert dori_level(30) == "DETECT"
    assert dori_level(10) == "NONE"


def test_seat_grid_with_aisle_and_labels() -> None:
    seats = seat_grid(
        2,
        4,
        spacing_x=1.0,
        spacing_y=1.2,
        origin_x=1.0,
        origin_y=2.0,
        aisles_after_cols=[1],
        aisle_width=0.8,
    )
    xs = [x for (r, c, x, y) in seats if r == 0]
    assert xs == [1.0, 2.0, 3.8, 4.8]
    assert row_label(0) == "A"
    assert row_label(25) == "Z"
    assert row_label(26) == "AA"


def test_degenerate_homography_reports_infinite_error_not_nan() -> None:
    """Điểm chiếu ra vô cực (w = 0) ⇒ sai số +inf để ngưỡng "≤ 0,3 m" từ chối; NaN sẽ lọt vì NaN > 0,3 luôn sai."""
    import math

    import numpy as np
    from argus_api.domain.geometry import reprojection_rmse

    h = np.array(
        [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]
    )  # w = x ⇒ điểm x = 0 ra vô cực
    src = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]])
    dst = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]])
    err = reprojection_rmse(h, src, dst)
    assert math.isinf(err) and err > 0
    assert not err <= 0.3  # đúng điều kiện từ chối trong API hiệu chuẩn


def test_api_models_keep_json_types_and_reject_nul() -> None:
    """ApiModel: số không nhận true/false, bool không nhận 0/1, chuỗi không chứa NUL, không nhận NaN/Infinity."""
    import pytest
    from argus_api.modules.org import CoverageCamera
    from argus_contracts import BehaviorParams
    from pydantic import ValidationError

    assert CoverageCamera(x_m=1, y_m=2).x_m == 1.0  # số nguyên vẫn hợp lệ cho trường số thực
    for bad in ({"x_m": False, "y_m": 0}, {"x_m": float("nan"), "y_m": 0}, {"x_m": 1e9, "y_m": 0}):
        with pytest.raises(ValidationError):
            CoverageCamera.model_validate(bad)
    ok = BehaviorParams.model_validate({"enabled": True}).model_dump()
    with pytest.raises(ValidationError):
        BehaviorParams.model_validate({**ok, "enabled": 0})
    from argus_api.modules.org import DeviceIn

    with pytest.raises(ValidationError, match="NUL"):
        DeviceIn.model_validate(
            {
                "site_id": "00000000-0000-0000-0000-000000000001",
                "kind": "camera",
                "name": "cam1",
                "source_uri": "rtsp://x\x00y",
            }
        )
