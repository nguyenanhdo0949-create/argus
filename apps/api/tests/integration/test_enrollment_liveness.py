"""Đăng ký khuôn mặt có liveness chủ động (P3.5): chụp webcam kèm hai khung quay trái/phải.

Bộ phân tích khuôn mặt được thay bằng bản giả lập (ảnh màu đặc → kết quả phân tích định trước): kiểm thử logic nghiệp
vụ mà không cần ảnh người thật (không đưa dữ liệu sinh trắc vào kho mã).
"""

from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest
from argus_api.services.face import FaceAnalysis

from tests.integration.conftest import login, ok

rng = np.random.default_rng(3)
ME = rng.standard_normal(128).astype(np.float32)
ME /= np.linalg.norm(ME)
OTHER = rng.standard_normal(128).astype(np.float32)
OTHER /= np.linalg.norm(OTHER)


def _face(yaw: float, emb: np.ndarray = ME, faces: int = 1) -> FaceAnalysis:
    return FaceAnalysis(
        embedding=emb,
        bbox=(10, 10, 200, 200),
        landmarks=[],
        score=0.95,
        face_px=200,
        sharpness=200.0,
        brightness=120.0,
        yaw_ratio=yaw,
        quality=0.9,
        face_count=faces,
    )


# Ảnh màu đặc khác nhau ⇒ khung khác nhau thật; giá trị điểm ảnh chọn kết quả phân tích
TABLE = {
    10: _face(0.0),  # nhìn thẳng
    20: _face(0.25),  # quay trái
    30: _face(-0.25),  # quay phải
    40: _face(0.02),  # "quay trái" nhưng thực ra vẫn nhìn thẳng (ảnh in)
    50: _face(-0.25, OTHER),  # quay phải nhưng là NGƯỜI KHÁC
    60: _face(0.25, faces=2),  # hai khuôn mặt trong khung
}


def _png(v: int) -> bytes:
    ok_, buf = cv2.imencode(".png", np.full((64, 64, 3), v, np.uint8))
    assert ok_
    return buf.tobytes()


class FakeFace:
    def analyze(self, img: np.ndarray) -> FaceAnalysis:
        return TABLE[int(img[0, 0, 0])]


async def test_enrollment_with_active_liveness(
    client: httpx.AsyncClient,
    org: SimpleNamespace,
    ctx: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ctx.c, "face", FakeFace())
    coord = await login(client, org.code, "coord")
    cand = ok(
        await client.post(
            "/api/v1/candidates",
            headers=coord,
            json={"code": "LIV1", "full_name": "Thí Sinh Liveness"},
        )
    )
    ok(
        await client.post(
            f"/api/v1/candidates/{cand['id']}/consents",
            headers=coord,
            json={"purpose": "BIOMETRIC_VERIFICATION", "granted": True},
        ),
        204,
    )
    url = f"/api/v1/candidates/{cand['id']}/enrollment"

    def frames(center: int, left: int | None = None, right: int | None = None) -> dict:
        f = {"image": ("c.png", _png(center), "image/png")}
        if left is not None:
            f["frame_left"] = ("l.png", _png(left), "image/png")
        if right is not None:
            f["frame_right"] = ("r.png", _png(right), "image/png")
        return f

    # Thiếu một khung ⇒ từ chối
    r = await client.post(url, headers=coord, files=frames(10, left=20))
    assert r.status_code == 422 and "hai khung" in r.json()["detail"]
    # Ảnh in không quay đầu được
    r = await client.post(url, headers=coord, files=frames(10, 40, 30))
    assert r.status_code == 422 and "TRÁI" in r.json()["detail"]
    # Người khác ở khung quay phải
    r = await client.post(url, headers=coord, files=frames(10, 20, 50))
    assert r.status_code == 422 and "không nhất quán" in r.json()["detail"]
    # Phát lại cùng một ảnh cho cả ba khung
    r = await client.post(url, headers=coord, files=frames(10, 10, 10))
    assert r.status_code == 422 and "trùng nhau" in r.json()["detail"]
    # Hai khuôn mặt trong khung quay trái
    r = await client.post(url, headers=coord, files=frames(10, 60, 30))
    assert r.status_code == 422 and "đúng một khuôn mặt" in r.json()["detail"]
    detail = ok(await client.get(f"/api/v1/candidates/{cand['id']}", headers=coord))
    assert detail["has_template"] is False  # mọi lần không đạt đều không lưu mẫu

    # Đạt: nhìn thẳng → quay trái → quay phải, cùng một người
    enr = ok(await client.post(url, headers=coord, files=frames(10, 20, 30)), 201)
    assert enr["liveness_passed"] is True
    # Tải ảnh có sẵn (không có khung liveness) vẫn được — liveness để trống, người vận hành chịu trách nhiệm đối chiếu
    enr = ok(await client.post(url, headers=coord, files=frames(10)), 201)
    assert enr["liveness_passed"] is None
    detail = ok(await client.get(f"/api/v1/candidates/{cand['id']}", headers=coord))
    assert detail["has_template"] is True
