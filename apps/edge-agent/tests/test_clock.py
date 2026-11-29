"""Đo lệch giờ Edge–Core từ tiêu đề Date (P2.1: đồng hồ + NTP) — `argus-edge doctor` báo máy chưa đồng bộ giờ."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from argus_edge.client import CoreClient, CoreRejected


def _core(shift_s: float, *, date: bool = True) -> CoreClient:
    def handler(_: httpx.Request) -> httpx.Response:
        now = datetime.now(UTC) + timedelta(seconds=shift_s)
        headers = {"date": format_datetime(now, usegmt=True)} if date else {}
        return httpx.Response(200, json={"name": "argus"}, headers=headers)

    return CoreClient("http://core.test", "k", transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("shift", [0.0, 30.0, -125.0])
def test_clock_offset_from_date_header(shift: float) -> None:
    # Date cắt về giây ⇒ sai số tối đa ±0,5 s (+ thời gian gọi)
    assert abs(_core(shift).clock_offset() - shift) <= 0.6


def test_missing_date_header_is_rejected() -> None:
    with pytest.raises(CoreRejected):
        _core(0, date=False).clock_offset()
