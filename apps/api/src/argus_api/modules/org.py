"""Tổ chức & hạ tầng phòng thi: điểm thi, phòng, sơ đồ ghế, thiết bị, Edge node, hiệu chuẩn (F1)."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import numpy as np
from argus_contracts import ExamMode
from argus_contracts.base import ApiModel
from argus_contracts.ids import uuid7
from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from argus_api.container import Container
from argus_api.db.models import (
    CameraCalibration,
    Device,
    EdgeNode,
    Room,
    Seat,
    SeatAssignment,
    Site,
)
from argus_api.deps import get_container, require
from argus_api.domain.geometry import (
    fit_homography,
    reprojection_rmse,
    row_label,
    seat_coverage,
    seat_grid,
)
from argus_api.errors import Conflict, Unprocessable
from argus_api.modules.common import Out, audit, found, utcnow
from argus_api.security.authz import Perm, Principal
from argus_api.security.crypto import DataClass, aad_for
from argus_api.security.tokens import new_activation_code

router = APIRouter(prefix="/api/v1", tags=["Tổ chức & hạ tầng"])


# ── Điểm thi ──
class SiteIn(ApiModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)


class SiteOut(Out):
    id: uuid.UUID
    code: str
    name: str
    address: str | None


@router.get("/sites", response_model=list[SiteOut])
async def list_sites(
    p: Principal = Depends(require(Perm.EXAM_READ)), c: Container = Depends(get_container)
) -> Any:
    async with c.db.session(p.org_id) as s:
        return (await s.scalars(select(Site).order_by(Site.code))).all()


@router.post("/sites", response_model=SiteOut, status_code=201)
async def create_site(
    body: SiteIn,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        site = Site(org_id=p.org_id, code=body.code.upper(), name=body.name, address=body.address)
        s.add(site)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Mã điểm thi đã tồn tại") from exc
        await audit(c, s, p, "site.created", "site", site.id, {"code": site.code})
        return site


# ── Phòng & sơ đồ ghế ──
class RoomIn(ApiModel):
    site_id: uuid.UUID
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    mode: ExamMode = ExamMode.HALL
    width_m: float = Field(8.0, gt=1, le=100)
    depth_m: float = Field(7.0, gt=1, le=100)


class RoomOut(Out):
    id: uuid.UUID
    site_id: uuid.UUID
    edge_node_id: uuid.UUID | None
    code: str
    name: str
    mode: str
    width_m: float
    depth_m: float
    layout: dict[str, Any]
    seat_count: int = 0


class LayoutIn(ApiModel):
    rows: int = Field(ge=1, le=40)
    cols: int = Field(ge=1, le=40)
    spacing_x_m: float = Field(1.2, gt=0.3, le=5)
    spacing_y_m: float = Field(1.1, gt=0.3, le=5)
    origin_x_m: float = Field(1.0, ge=0)
    origin_y_m: float = Field(1.5, ge=0)
    aisles_after_cols: list[int] = Field(default_factory=list)
    aisle_width_m: float = Field(0.8, ge=0, le=5)
    orientation_deg: float = Field(
        90.0, description="Hướng mặt thí sinh trong hệ tọa độ phòng (90° = hướng lên bảng)"
    )
    accessible_seats: list[str] = Field(default_factory=list)


class SeatOut(Out):
    id: uuid.UUID
    label: str
    row: int
    col: int
    x_m: float
    y_m: float
    orientation_deg: float
    is_accessible: bool
    is_active: bool


async def _room_out(s: Any, room: Room) -> RoomOut:
    count = await s.scalar(
        select(func.count()).select_from(Seat).where(Seat.room_id == room.id, Seat.is_active)
    )
    out = RoomOut.model_validate(room)
    out.seat_count = int(count or 0)
    return out


@router.get("/rooms", response_model=list[RoomOut])
async def list_rooms(
    site_id: uuid.UUID | None = None,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        q = select(Room).order_by(Room.code)
        if site_id:
            q = q.where(Room.site_id == site_id)
        return [await _room_out(s, r) for r in (await s.scalars(q)).all()]


@router.post("/rooms", response_model=RoomOut, status_code=201)
async def create_room(
    body: RoomIn,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        found(await s.get(Site, body.site_id), "Điểm thi")
        room = Room(org_id=p.org_id, **body.model_dump(exclude={"code"}), code=body.code.upper())
        s.add(room)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Mã phòng đã tồn tại") from exc
        await audit(c, s, p, "room.created", "room", room.id, {"code": room.code})
        return await _room_out(s, room)


@router.get("/rooms/{room_id}", response_model=RoomOut)
async def get_room(
    room_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        return await _room_out(s, found(await s.get(Room, room_id), "Phòng"))


@router.put("/rooms/{room_id}/layout", response_model=list[SeatOut])
async def set_layout(
    room_id: uuid.UUID,
    body: LayoutIn,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    """Sinh lại lưới ghế. Không cho đổi khi ghế đã được xếp cho ca thi (bảo toàn lịch sử)."""
    async with c.db.session(p.org_id) as s:
        room = found(await s.get(Room, room_id), "Phòng")
        used = await s.scalar(
            select(func.count())
            .select_from(SeatAssignment)
            .join(Seat, Seat.id == SeatAssignment.seat_id)
            .where(Seat.room_id == room_id)
        )
        if used:
            raise Conflict(
                "Phòng đã có ca thi xếp chỗ — tạo phòng mới hoặc hủy xếp chỗ trước khi đổi sơ đồ"
            )
        for seat in (await s.scalars(select(Seat).where(Seat.room_id == room_id))).all():
            await s.delete(seat)
        await s.flush()
        grid = seat_grid(
            body.rows,
            body.cols,
            spacing_x=body.spacing_x_m,
            spacing_y=body.spacing_y_m,
            origin_x=body.origin_x_m,
            origin_y=body.origin_y_m,
            aisles_after_cols=body.aisles_after_cols,
            aisle_width=body.aisle_width_m,
        )
        accessible = {a.upper() for a in body.accessible_seats}
        seats = []
        for r, col, x, y in grid:
            label = f"{row_label(r)}{col + 1}"
            seat = Seat(
                org_id=p.org_id,
                room_id=room_id,
                label=label,
                row=r,
                col=col,
                x_m=x,
                y_m=y,
                orientation_deg=body.orientation_deg,
                is_accessible=label in accessible,
            )
            s.add(seat)
            seats.append(seat)
        room.layout = body.model_dump()
        max_x = max(x for *_, x, _ in grid) + body.origin_x_m
        max_y = max(y for *_, y in grid) + 1.0
        room.width_m = max(room.width_m, round(max_x, 2))
        room.depth_m = max(room.depth_m, round(max_y, 2))
        await s.flush()
        await audit(
            c, s, p, "room.layout_set", "room", room_id, {"rows": body.rows, "cols": body.cols}
        )
        return seats


#: Khoảng cách tâm-tâm tối thiểu giữa hai ghế (một bàn thi ~0,5 m) — chặn kéo chồng ghế lên nhau
MIN_SEAT_GAP_M = 0.5


class SeatPosition(ApiModel):
    id: uuid.UUID
    x_m: float = Field(ge=0, le=200)
    y_m: float = Field(ge=0, le=200)
    orientation_deg: float | None = Field(None, ge=-360, le=360)


class SeatPositionsIn(ApiModel):
    seats: list[SeatPosition] = Field(min_length=1, max_length=1600)


def _natural(label: str) -> tuple[tuple[int, int | str], ...]:
    """Khóa sắp xếp tự nhiên cho nhãn ghế: A2 trước A10."""
    return tuple((0, int(t)) if t.isdigit() else (1, t) for t in re.split(r"(\d+)", label) if t)


def _too_close(points: list[tuple[str, float, float]], gap: float) -> tuple[str, str, float] | None:
    """Cặp ghế gần nhau hơn `gap` (quét theo trục x đã sắp — O(n log n) với sơ đồ thực tế)."""
    pts = sorted(points, key=lambda t: t[1])
    for i, (a, xa, ya) in enumerate(pts):
        for b, xb, yb in pts[i + 1 :]:
            if xb - xa >= gap:
                break
            d = float(np.hypot(xb - xa, yb - ya))
            if (
                d < gap - 1e-6
            ):  # dung sai làm tròn: đúng 0,5 m là hợp lệ (Console bắt dính lưới 0,05 m)
                first, second = sorted((a, b), key=_natural)
                return first, second, d
    return None


@router.put("/rooms/{room_id}/seat-positions", response_model=list[SeatOut])
async def move_seats(
    room_id: uuid.UUID,
    body: SeatPositionsIn,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    """Chỉnh tay vị trí ghế (kéo-thả trên sơ đồ — P3.5). Cùng quy tắc với sinh lưới: không đổi khi phòng đã có ca
    xếp chỗ (khoảng cách chống thông đồng của ca đó dựa trên vị trí cũ)."""
    async with c.db.session(p.org_id) as s:
        room = found(await s.get(Room, room_id), "Phòng")
        used = await s.scalar(
            select(func.count())
            .select_from(SeatAssignment)
            .join(Seat, Seat.id == SeatAssignment.seat_id)
            .where(Seat.room_id == room_id)
        )
        if used:
            raise Conflict(
                "Phòng đã có ca thi xếp chỗ — tạo phòng mới hoặc hủy xếp chỗ trước khi đổi sơ đồ"
            )
        seats = {
            seat.id: seat
            for seat in (await s.scalars(select(Seat).where(Seat.room_id == room_id))).all()
        }
        ids = [x.id for x in body.seats]
        if len(set(ids)) != len(ids):
            raise Unprocessable("Một ghế xuất hiện nhiều lần trong yêu cầu")
        unknown = [str(i) for i in ids if i not in seats]
        if unknown:
            raise Unprocessable(f"Ghế không thuộc phòng này: {', '.join(unknown[:3])}")
        moved = {x.id: x for x in body.seats}
        for x in body.seats:
            if x.x_m > room.width_m or x.y_m > room.depth_m:
                raise Unprocessable(
                    f"Ghế {seats[x.id].label} nằm ngoài phòng ({room.width_m} × {room.depth_m} m)"
                )
        clash = _too_close(
            [
                (
                    seat.label,
                    moved[sid].x_m if sid in moved else seat.x_m,
                    moved[sid].y_m if sid in moved else seat.y_m,
                )
                for sid, seat in seats.items()
            ],
            MIN_SEAT_GAP_M,
        )
        if clash:
            a, b, d = clash
            raise Unprocessable(
                f"Ghế {a} và {b} cách nhau {d:.2f} m — tối thiểu {MIN_SEAT_GAP_M} m"
            )
        for sid, x in moved.items():
            seat = seats[sid]
            seat.x_m, seat.y_m = round(x.x_m, 3), round(x.y_m, 3)
            if x.orientation_deg is not None:
                seat.orientation_deg = x.orientation_deg
        room.layout = {**(room.layout or {}), "manual": True}
        await s.flush()
        await audit(c, s, p, "room.seats_moved", "room", room_id, {"count": len(moved)})
        return sorted(seats.values(), key=lambda t: (t.row, t.col))


@router.get("/rooms/{room_id}/seats", response_model=list[SeatOut])
async def list_seats(
    room_id: uuid.UUID,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        return (
            await s.scalars(
                select(Seat).where(Seat.room_id == room_id).order_by(Seat.row, Seat.col)
            )
        ).all()


class SeatPatch(ApiModel):
    is_accessible: bool | None = None
    is_active: bool | None = None


@router.patch("/seats/{seat_id}", response_model=SeatOut)
async def patch_seat(
    seat_id: uuid.UUID,
    body: SeatPatch,
    p: Principal = Depends(require(Perm.ORG_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        seat = found(await s.get(Seat, seat_id), "Ghế")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(seat, k, v)
        await audit(c, s, p, "seat.updated", "seat", seat_id, body.model_dump(exclude_none=True))
        return seat


class CoverageCamera(ApiModel):
    x_m: float = Field(ge=-1000, le=1000)  # mét trong sơ đồ phòng
    y_m: float = Field(ge=-1000, le=1000)
    yaw_deg: float = Field(90.0, ge=-360, le=360)
    hfov_deg: float = Field(90.0, gt=10, lt=180)
    resolution_px: int = Field(2560, ge=320, le=8192)


class CoverageIn(ApiModel):
    cameras: list[CoverageCamera] = Field(min_length=1, max_length=8)


@router.post("/rooms/{room_id}/coverage")
async def room_coverage(
    room_id: uuid.UUID,
    body: CoverageIn,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> dict[str, Any]:
    """Công cụ thiết kế camera DORI: mật độ điểm ảnh tốt nhất tại từng ghế (Phần VI.11)."""
    async with c.db.session(p.org_id) as s:
        seats = (await s.scalars(select(Seat).where(Seat.room_id == room_id, Seat.is_active))).all()
    result = []
    summary: dict[str, int] = {"IDENTIFY": 0, "RECOGNIZE": 0, "OBSERVE": 0, "DETECT": 0, "NONE": 0}
    for seat in seats:
        best = max(
            (
                seat_coverage(
                    cam.x_m,
                    cam.y_m,
                    cam.yaw_deg,
                    cam.hfov_deg,
                    cam.resolution_px,
                    seat.x_m,
                    seat.y_m,
                )
                for cam in body.cameras
            ),
            key=lambda cv: (cv.in_fov, cv.ppm),
        )
        summary[best.level] += 1
        result.append(
            {
                "seat": seat.label,
                "x_m": seat.x_m,
                "y_m": seat.y_m,
                "ppm": best.ppm,
                "level": best.level,
                "distance_m": best.distance_m,
            }
        )
    total = max(1, len(result))
    return {
        "seats": result,
        "summary": summary,
        "identify_ratio": round(summary["IDENTIFY"] / total, 3),
        "recommendation": (
            "Đủ mật độ điểm ảnh để nhận dạng khuôn mặt toàn phòng"
            if summary["IDENTIFY"] == total
            else "Cần camera độ phân giải cao hơn, ống kính hẹp hơn hoặc thêm camera để đạt mức Nhận dạng cho mọi ghế"
        ),
    }


# ── Thiết bị ──
class DeviceIn(ApiModel):
    site_id: uuid.UUID
    room_id: uuid.UUID | None = None
    kind: Literal["camera", "microphone", "rf_sensor", "kiosk"]
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    role: str = Field("room_front", max_length=32)
    source_uri: str | None = Field(default=None, max_length=500)
    stream_path: str | None = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9/_.-]+$")
    config: dict[str, Any] = Field(default_factory=dict)


class DeviceOut(Out):
    id: uuid.UUID
    site_id: uuid.UUID
    room_id: uuid.UUID | None
    kind: str
    name: str
    role: str
    stream_path: str | None
    config: dict[str, Any]
    status: str
    last_seen_at: Any
    source_hint: str | None = None


def _mask_uri(uri: str | None) -> str | None:
    """Chỉ hiển thị scheme://host:port — không bao giờ trả lại tài khoản/mật khẩu camera."""
    if not uri:
        return None
    parts = urlsplit(uri)
    host = parts.hostname or ""
    return (
        f"{parts.scheme}://{host}{':' + str(parts.port) if parts.port else ''}"
        if parts.scheme
        else "(cục bộ)"
    )


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(
    room_id: uuid.UUID | None = None,
    p: Principal = Depends(require(Perm.EXAM_READ)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        q = select(Device).order_by(Device.name)
        if room_id:
            q = q.where(Device.room_id == room_id)
        out = []
        for d in (await s.scalars(q)).all():
            o = DeviceOut.model_validate(d)
            if d.source_uri_enc:
                uri = await c.keyring.decrypt_str(
                    s,
                    p.org_id,
                    DataClass.DEVICE,
                    d.source_uri_enc,
                    aad_for("device", "source_uri", d.id),
                )
                o.source_hint = _mask_uri(uri)
            out.append(o)
        return out


@router.post("/devices", response_model=DeviceOut, status_code=201)
async def create_device(
    body: DeviceIn,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        site = found(await s.get(Site, body.site_id), "Điểm thi")
        room = found(await s.get(Room, body.room_id), "Phòng") if body.room_id else None
        if room is not None and room.site_id != site.id:
            raise Unprocessable("Phòng không thuộc điểm thi đã chọn")
        dev_id = uuid7()
        enc = (
            await c.keyring.encrypt_str(
                s,
                p.org_id,
                DataClass.DEVICE,
                body.source_uri,
                aad_for("device", "source_uri", dev_id),
            )
            if body.source_uri
            else None
        )
        stream_path = body.stream_path or (
            f"room-{room.code.lower()}/{body.name.lower()}" if room else body.name.lower()
        )
        dev = Device(
            id=dev_id,
            org_id=p.org_id,
            site_id=body.site_id,
            room_id=body.room_id,
            kind=body.kind,
            name=body.name,
            role=body.role,
            source_uri_enc=enc,
            stream_path=stream_path,
            config=body.config,
        )
        s.add(dev)
        await s.flush()
        await audit(
            c, s, p, "device.created", "device", dev.id, {"kind": body.kind, "name": body.name}
        )
        out = DeviceOut.model_validate(dev)
        out.source_hint = _mask_uri(body.source_uri)
        return out


class CalibrationPoint(ApiModel):
    px: list[Annotated[float, Field(ge=-20000, le=20000)]] = Field(
        min_length=2, max_length=2, description="Tọa độ điểm ảnh (u, v)"
    )
    room_m: list[Annotated[float, Field(ge=-1000, le=1000)]] = Field(
        min_length=2, max_length=2, description="Tọa độ trên sơ đồ phòng (x, y) mét"
    )


class CalibrationIn(ApiModel):
    image_width: int = Field(gt=0, le=10000)
    image_height: int = Field(gt=0, le=10000)
    points: list[CalibrationPoint] = Field(min_length=4, max_length=50)
    yaw_deg: float = Field(90.0, ge=-360, le=360)


class CalibrationOut(Out):
    id: uuid.UUID
    device_id: uuid.UUID
    version: int
    homography: list[Any]
    reprojection_error_m: float
    yaw_deg: float


@router.post("/devices/{device_id}/calibrations", response_model=CalibrationOut, status_code=201)
async def calibrate(
    device_id: uuid.UUID,
    body: CalibrationIn,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    """Tính homography mặt phẳng bàn: điểm ảnh → tọa độ phòng (mét). Sai số > 0.3 m bị từ chối."""
    src = np.array([pt.px for pt in body.points], dtype=float)
    dst = np.array([pt.room_m for pt in body.points], dtype=float)
    try:
        h = fit_homography(src, dst)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    err = reprojection_rmse(h, src, dst)
    if not err <= 0.3:  # cũng chặn inf/NaN của hiệu chuẩn suy biến
        raise Unprocessable(f"Sai số chiếu lại {err:.2f} m quá lớn — kiểm tra lại các điểm đã chọn")
    async with c.db.session(p.org_id) as s:
        found(await s.get(Device, device_id), "Thiết bị")
        version = (
            await s.scalar(
                select(func.max(CameraCalibration.version)).where(
                    CameraCalibration.device_id == device_id
                )
            )
            or 0
        ) + 1
        await s.execute(
            update(CameraCalibration)
            .where(CameraCalibration.device_id == device_id)
            .values(is_active=False)
        )
        cal = CameraCalibration(
            org_id=p.org_id,
            device_id=device_id,
            version=version,
            homography=h.round(10).tolist(),
            image_width=body.image_width,
            image_height=body.image_height,
            points=[pt.model_dump() for pt in body.points],
            yaw_deg=body.yaw_deg,
            reprojection_error_m=round(err, 4),
            created_by=p.user_id,
        )
        s.add(cal)
        await s.flush()
        await audit(
            c,
            s,
            p,
            "device.calibrated",
            "device",
            device_id,
            {"version": version, "rmse_m": round(err, 4)},
        )
        return cal


# ── Edge node ──
class EdgeIn(ApiModel):
    site_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    room_ids: list[uuid.UUID] = Field(default_factory=list)


class EdgeOut(Out):
    id: uuid.UUID
    site_id: uuid.UUID
    name: str
    status: str
    api_key_prefix: str | None
    activated_at: Any
    last_heartbeat_at: Any
    version: str | None
    heartbeat: dict[str, Any]


class EdgeCreatedOut(EdgeOut):
    activation_code: str
    activation_expires_at: Any


@router.get("/edge-nodes", response_model=list[EdgeOut])
async def list_edges(
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)), c: Container = Depends(get_container)
) -> Any:
    async with c.db.session(p.org_id) as s:
        return (await s.scalars(select(EdgeNode).order_by(EdgeNode.name))).all()


@router.post("/edge-nodes", response_model=EdgeCreatedOut, status_code=201)
async def create_edge(
    body: EdgeIn,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    """Tạo Edge node + mã kích hoạt một lần (hiệu lực 24 giờ, chỉ hiển thị một lần)."""
    code, code_hash = new_activation_code()
    async with c.db.session(p.org_id) as s:
        edge = EdgeNode(
            org_id=p.org_id,
            site_id=body.site_id,
            name=body.name,
            status="PENDING",
            activation_code_hash=code_hash,
            activation_expires_at=utcnow() + timedelta(hours=24),
        )
        s.add(edge)
        try:
            await s.flush()
        except IntegrityError as exc:
            raise Conflict("Tên Edge node đã tồn tại") from exc
        if body.room_ids:
            await s.execute(
                update(Room).where(Room.id.in_(body.room_ids)).values(edge_node_id=edge.id)
            )
        await audit(
            c,
            s,
            p,
            "edge.created",
            "edge_node",
            edge.id,
            {"name": body.name, "rooms": [str(r) for r in body.room_ids]},
        )
        out = EdgeCreatedOut.model_validate(
            {
                **EdgeOut.model_validate(edge).model_dump(),
                "activation_code": code,
                "activation_expires_at": edge.activation_expires_at,
            }
        )
        return out


@router.post("/edge-nodes/{edge_id}/revoke", response_model=EdgeOut)
async def revoke_edge(
    edge_id: uuid.UUID,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        edge = found(await s.get(EdgeNode, edge_id), "Edge node")
        edge.status = "REVOKED"
        edge.api_key_hash = None
        await audit(c, s, p, "edge.revoked", "edge_node", edge_id)
        return edge


class RoomEdgeIn(ApiModel):
    edge_node_id: uuid.UUID | None


@router.put("/rooms/{room_id}/edge", response_model=RoomOut)
async def assign_room_edge(
    room_id: uuid.UUID,
    body: RoomEdgeIn,
    p: Principal = Depends(require(Perm.DEVICE_MANAGE)),
    c: Container = Depends(get_container),
) -> Any:
    async with c.db.session(p.org_id) as s:
        room = found(await s.get(Room, room_id), "Phòng")
        room.edge_node_id = body.edge_node_id
        await audit(
            c, s, p, "room.edge_assigned", "room", room_id, {"edge_node_id": str(body.edge_node_id)}
        )
        return await _room_out(s, room)
