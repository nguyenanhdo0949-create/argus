"""Điểm danh bằng số CCCD đọc từ mã QR (P3.10): tra cứu qua blind index, không lưu số CCCD vào nhật ký."""

from types import SimpleNamespace

import cv2
import httpx
import numpy as np

from tests.integration.conftest import login, ok
from tests.integration.helpers import build_exam


def _jpeg() -> bytes:
    ok_, buf = cv2.imencode(".jpg", np.full((64, 64, 3), 128, np.uint8))
    assert ok_
    return bytes(buf)


async def test_checkin_by_national_id(client: httpx.AsyncClient, org: SimpleNamespace) -> None:
    ex = await build_exam(client, org, candidates=3)
    sid = ex.session["id"]
    ok(
        await client.post(
            f"/api/v1/sessions/{sid}/transitions", headers=ex.coord, json={"action": "schedule"}
        )
    )
    chief = await login(client, org.code, "chief")
    frame = {"frame_center": ("c.jpg", _jpeg(), "image/jpeg")}
    url = f"/api/v1/sessions/{sid}/check-in"

    # Thí sinh TS000 có CCCD 079203000000 (helpers.build_exam); chưa đăng ký khuôn mặt ⇒ giám thị xác nhận
    r = ok(await client.post(url, headers=chief, data={"national_id": "079203000000"}, files=frame))
    assert r["candidate_code"] == "TS000"
    assert r["decision"] == "MANUAL_REVIEW"
    assert r["seat_label"]

    # Không có trong ca / sai định dạng / thiếu hoặc thừa định danh ⇒ 422, không lộ thêm thông tin
    for data in (
        {"national_id": "079203099999"},
        {"national_id": "0792030"},
        {},
        {"national_id": "079203000001", "candidate_code": "TS001"},
    ):
        resp = await client.post(url, headers=chief, data=data, files=frame)
        assert resp.status_code == 422, (data, resp.text)

    # Nhật ký kiểm toán không chứa số CCCD
    auditor = await login(client, org.code, "auditor")
    records = ok(await client.get("/api/v1/audit", headers=auditor, params={"limit": 200}))
    assert records, "phải có bản ghi kiểm toán"
    assert "079203000000" not in str(records)
