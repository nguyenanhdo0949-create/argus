import re
from datetime import UTC, datetime, timedelta

from argus_api.services.pdf import (
    SeatPlanData,
    SeatPlanRoom,
    SeatPlanSeat,
    _short_name,
    render_seat_plan,
)


def test_short_name_keeps_family_and_given_name() -> None:
    assert _short_name("Nguyễn Thị Minh Anh", 40) == "Nguyễn Thị Minh Anh"
    assert _short_name("Nguyễn  Thị Minh   Anh", 12) == "Nguyễn T. M…"
    assert _short_name("Nguyễn Thị Minh Anh", 16) == "Nguyễn T. M. Anh"
    assert _short_name("Tôn Nữ", 3) == "Tô…"


def test_seat_plan_pages_and_empty_room() -> None:
    now = datetime.now(UTC)
    seats = [
        SeatPlanSeat(
            f"{chr(65 + r)}{c + 1}",
            r,
            c,
            f"TS{r}{c}",
            "Lê Văn Mô Phỏng",
            "12A1",
            str(101 + (r + c) % 2),
        )
        for r in range(3)
        for c in range(4)
    ]
    seats[5] = SeatPlanSeat("B2", 1, 1)  # ghế trống
    pdf = render_seat_plan(
        SeatPlanData(
            org_name="Đơn vị thử",
            exam_name="Kiểm tra <Tin học> & thử",  # ký tự đặc biệt phải được thoát
            session_code="CA1",
            starts_at=now,
            ends_at=now + timedelta(hours=1),
            rooms=[
                SeatPlanRoom("A1", "Phòng A1", seats),
                SeatPlanRoom("Z9", "Phòng chưa khai báo ghế", []),
            ],
            generated_at=now,
        )
    )
    assert pdf.startswith(b"%PDF")
    # Phòng có ghế: sơ đồ + danh sách; phòng không có ghế: 1 trang thông báo
    assert len(re.findall(rb"/Type /Page\b(?!s)", pdf)) == 3
