"""Xuất PDF (biên bản xử lý vi phạm, sơ đồ phòng thi) bằng ReportLab + font Be Vietnam Pro đi kèm.

Font nằm trong gói (assets/fonts, giấy phép SIL OFL) → chạy giống nhau trên Windows/Linux/Docker
(khắc phục B20 của v1 vốn gắn cứng C:\\Windows\\Fonts).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import BaseDocTemplate

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
_registered = False


def _fonts() -> tuple[str, str]:
    global _registered
    regular, bold = FONT_DIR / "BeVietnamPro-Regular.ttf", FONT_DIR / "BeVietnamPro-Bold.ttf"
    if not (regular.exists() and bold.exists()):
        return "Helvetica", "Helvetica-Bold"
    if not _registered:
        pdfmetrics.registerFont(TTFont("BeVietnamPro", str(regular)))
        pdfmetrics.registerFont(TTFont("BeVietnamPro-Bold", str(bold)))
        _registered = True
    return "BeVietnamPro", "BeVietnamPro-Bold"


def _esc(text: object) -> str:
    """Thoát ký tự đánh dấu của ReportLab: chuỗi người dùng nhập (ghi chú, tên…) không được hiểu là thẻ —
    tránh lỗi 500 khi có dấu "<" và chặn chèn thẻ <link>/<img> vào biên bản."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fmt_dt(dt: datetime | None) -> str:
    return dt.astimezone(VN_TZ).strftime("%H:%M:%S ngày %d/%m/%Y") if dt else "—"


@dataclass
class MinutesData:
    org_name: str
    exam_name: str
    session_code: str
    room_code: str
    seat_label: str
    candidate_code: str
    candidate_name: str
    incident_id: str
    behaviors_vi: list[str]
    opened_at: datetime
    decided_at: datetime | None
    severity: str
    proctor_notes: list[str]
    sanction: str | None
    evidence: list[tuple[str, str]]  # (loại, sha256)
    seal_root: str | None
    generated_at: datetime


def render_minutes(d: MinutesData) -> bytes:
    regular, bold = _fonts()
    st = {
        "center": ParagraphStyle("c", fontName=bold, fontSize=11, alignment=TA_CENTER, leading=15),
        "center_r": ParagraphStyle(
            "cr", fontName=regular, fontSize=10, alignment=TA_CENTER, leading=14
        ),
        "title": ParagraphStyle(
            "t", fontName=bold, fontSize=14, alignment=TA_CENTER, leading=20, spaceBefore=10
        ),
        "body": ParagraphStyle("b", fontName=regular, fontSize=10.5, leading=16),
        "small": ParagraphStyle(
            "s", fontName=regular, fontSize=8, leading=11, textColor=colors.HexColor("#555555")
        ),
        "cell": ParagraphStyle("cell", fontName=regular, fontSize=9.5, leading=13),
        "cellb": ParagraphStyle("cellb", fontName=bold, fontSize=9.5, leading=13),
    }
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2.2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title=f"Bien ban vu viec {d.incident_id}",
        author="ARGUS",
    )
    header = Table(
        [
            [
                Paragraph(_esc(d.org_name.upper()), st["center"]),
                Paragraph("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", st["center"]),
            ],
            [
                Paragraph(f"Kỳ thi: {_esc(d.exam_name)}", st["center_r"]),
                Paragraph("Độc lập - Tự do - Hạnh phúc", st["center"]),
            ],
        ],
        colWidths=[7.5 * cm, 9.3 * cm],
    )
    story = [
        header,
        Spacer(1, 0.4 * cm),
        Paragraph("BIÊN BẢN XỬ LÝ THÍ SINH VI PHẠM QUY CHẾ THI", st["title"]),
        Spacer(1, 0.3 * cm),
    ]
    rows = [
        ("Ca thi / Phòng thi", f"{d.session_code} / {d.room_code}"),
        ("Số báo danh / Họ tên", f"{d.candidate_code} — {d.candidate_name}"),
        ("Vị trí ghế", d.seat_label or "—"),
        ("Thời điểm phát hiện", fmt_dt(d.opened_at)),
        ("Hành vi", "; ".join(d.behaviors_vi)),
        ("Mức độ (hệ thống đề xuất)", d.severity),
        ("Hình thức xử lý (do Hội đồng quyết định)", d.sanction or "Chưa quyết định"),
        ("Thời điểm quyết định", fmt_dt(d.decided_at)),
    ]
    table = Table(
        [[Paragraph(k, st["cellb"]), Paragraph(_esc(v), st["cell"])] for k, v in rows],
        colWidths=[6.2 * cm, 10.6 * cm],
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa4b2")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f5")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story += [
        table,
        Spacer(1, 0.35 * cm),
        Paragraph("<b>Diễn biến và ghi nhận của giám thị:</b>", st["body"]),
    ]
    for note in d.proctor_notes or ["(không có ghi chú)"]:
        story.append(Paragraph(f"• {_esc(note)}", st["body"]))
    story += [
        Spacer(1, 0.3 * cm),
        Paragraph("<b>Bằng chứng kèm theo (mã băm SHA-256):</b>", st["body"]),
    ]
    for kind, sha in d.evidence or [("—", "—")]:
        story.append(
            Paragraph(f"• {_esc(kind)}: <font name='Courier'>{_esc(sha[:32])}…</font>", st["body"])
        )
    if d.seal_root:
        story.append(
            Paragraph(
                f"Gốc niêm phong Merkle của ca thi: <font name='Courier'>{_esc(d.seal_root)}</font>",
                st["small"],
            )
        )
    story.append(Spacer(1, 0.8 * cm))
    sign = Table(
        [
            [
                Paragraph("GIÁM THỊ 1", st["center"]),
                Paragraph("GIÁM THỊ 2", st["center"]),
                Paragraph("THÍ SINH", st["center"]),
            ],
            [Paragraph("(Ký, ghi rõ họ tên)", st["center_r"])] * 3,
            [Spacer(1, 2 * cm)] * 3,
        ],
        colWidths=[5.6 * cm] * 3,
    )
    story += [sign, Spacer(1, 0.6 * cm)]
    story.append(
        Paragraph(
            f"Biên bản do hệ thống ARGUS lập lúc {fmt_dt(d.generated_at)} · Mã vụ việc {_esc(d.incident_id)}. "
            "Kết luận vi phạm do con người đưa ra; hệ thống chỉ cung cấp bằng chứng và gợi ý. "
            "Thí sinh có quyền khiếu nại theo quy chế thi của đơn vị.",
            st["small"],
        )
    )
    doc.build(story)
    return buf.getvalue()


# ── Sơ đồ phòng thi (dán cửa phòng + danh sách ký tên cho giám thị) ──
#: Nền nhạt theo mã đề (in đen trắng vẫn đọc được nhờ chữ mã đề trong ô); thứ tự cố định theo mã đề
VARIANT_TINTS = (
    "#dbe9f7",
    "#fbe3c8",
    "#d8efdc",
    "#efdcef",
    "#f7efc0",
    "#d5eeee",
    "#eadfd2",
    "#e3e3f5",
)


@dataclass
class SeatPlanSeat:
    label: str
    row: int
    col: int
    candidate_code: str | None = None
    candidate_name: str | None = None
    class_group: str | None = None
    variant: str | None = None


@dataclass
class SeatPlanRoom:
    code: str
    name: str
    seats: list[SeatPlanSeat]


@dataclass
class SeatPlanData:
    org_name: str
    exam_name: str
    session_code: str
    starts_at: datetime
    ends_at: datetime
    rooms: list[SeatPlanRoom]
    generated_at: datetime


def _fmt_window(a: datetime, b: datetime) -> str:
    a, b = a.astimezone(VN_TZ), b.astimezone(VN_TZ)
    return f"{a:%H:%M}–{b:%H:%M} ngày {a:%d/%m/%Y}"


def _clip(text: str, max_chars: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= max_chars else text[: max(1, max_chars - 1)].rstrip() + "…"


def _short_name(name: str, max_chars: int) -> str:
    """Họ tên dài: giữ họ và tên (người Việt gọi theo tên), viết tắt tên đệm — "Nguyễn T. M. Anh"."""
    name = " ".join(name.split())
    parts = name.split(" ")
    if len(name) > max_chars and len(parts) > 2:
        name = " ".join([parts[0], *(p[0] + "." for p in parts[1:-1]), parts[-1]])
    return _clip(name, max_chars)


def _seat_grid(
    room: SeatPlanRoom, width: float, height: float, tints: dict[str, str], font: tuple[str, str]
) -> Table:
    """Lưới ghế theo (hàng, cột) thật của phòng; ô trống = chỗ không có ghế; hàng đầu = phía bảng."""
    regular, bold = font
    rows = sorted({x.row for x in room.seats})
    cols = sorted({x.col for x in room.seats})
    ri, ci = {r: i for i, r in enumerate(rows)}, {c: i for i, c in enumerate(cols)}
    cw = width / len(cols)
    rh = min(2.3 * cm, height / len(rows))
    # Cỡ chữ vừa ô: 3 dòng (nhãn + mã đề, SBD, họ tên) nếu đủ cao, ngược lại 2 dòng
    lines = 3 if rh >= 1.25 * cm else 2
    fs = max(5.5, min(9.0, (rh - 7) / (lines * 1.22), cw / 8.5))
    cell = ParagraphStyle("seat", fontName=regular, fontSize=fs, leading=fs * 1.2)
    # Họ tên được xuống tối đa 2 dòng nếu ô đủ cao; ước lượng ký tự/dòng theo bề rộng chữ trung bình
    name_lines = max(1, min(2, int((rh - 4) // (fs * 1.2)) - 2))
    max_chars = max(6, int(cw / (fs * 0.52) * name_lines * 0.85))
    data: list[list[Paragraph | str]] = [["" for _ in cols] for _ in rows]
    style: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    for seat in room.seats:
        r, c = ri[seat.row], ci[seat.col]
        head = f"<font name='{bold}'>{_esc(seat.label)}</font>"
        if seat.candidate_code:
            if seat.variant:
                head += f"&nbsp;&nbsp;Đề <font name='{bold}'>{_esc(seat.variant)}</font>"
            body = [head, _esc(seat.candidate_code)]
            if lines == 3:
                body.append(_esc(_short_name(seat.candidate_name or "", max_chars)))
            bg = tints.get(seat.variant or "", "#ffffff")
        else:
            body = [head, "<font color='#8a8f98'>trống</font>"]
            bg = "#f4f5f7"
        data[r][c] = Paragraph("<br/>".join(body), cell)
        style += [
            ("BOX", (c, r), (c, r), 0.7, colors.HexColor("#4b5563")),
            ("BACKGROUND", (c, r), (c, r), colors.HexColor(bg)),
        ]
    t = Table(data, colWidths=[cw] * len(cols), rowHeights=[rh] * len(rows))
    t.setStyle(TableStyle(style))
    return t


def _roster(room: SeatPlanRoom, width: float, st: dict[str, ParagraphStyle]) -> Table:
    seated = sorted(
        (x for x in room.seats if x.candidate_code), key=lambda x: x.candidate_code or ""
    )
    head = ["STT", "Ghế", "Số báo danh", "Họ và tên", "Lớp", "Mã đề", "Chữ ký thí sinh", "Ghi chú"]
    ratios = [0.05, 0.06, 0.12, 0.27, 0.1, 0.07, 0.18, 0.15]
    rows: list[list[Paragraph | str]] = [[Paragraph(h, st["cellb"]) for h in head]]
    for i, x in enumerate(seated, 1):
        rows.append(
            [
                str(i),
                Paragraph(_esc(x.label), st["cell"]),
                Paragraph(_esc(x.candidate_code or ""), st["cell"]),
                Paragraph(_esc(x.candidate_name or ""), st["cell"]),
                Paragraph(_esc(x.class_group or ""), st["cell"]),
                Paragraph(_esc(x.variant or ""), st["cell"]),
                "",
                "",
            ]
        )
    t = Table(rows, colWidths=[r * width for r in ratios], repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa4b2")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f5")),
                ("FONTNAME", (0, 0), (-1, -1), st["cell"].fontName),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 1), (0, -1), "CENTER"),
                ("TOPPADDING", (0, 1), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 7),
            ]
        )
    )
    return t


def render_seat_plan(d: SeatPlanData) -> bytes:
    """Mỗi phòng: 1 trang sơ đồ (dán cửa phòng, tô nền theo mã đề) + danh sách ký tên theo SBD."""
    regular, bold = _fonts()
    page = landscape(A4)
    margin = 1.3 * cm
    width, height = page[0] - 2 * margin, page[1] - 2 * margin
    st = {
        "title": ParagraphStyle("t", fontName=bold, fontSize=15, alignment=TA_CENTER, leading=19),
        "sub": ParagraphStyle("s", fontName=regular, fontSize=10, alignment=TA_CENTER, leading=14),
        "front": ParagraphStyle(
            "f", fontName=bold, fontSize=9, alignment=TA_CENTER, leading=12, textColor=colors.white
        ),
        "body": ParagraphStyle("b", fontName=regular, fontSize=10, leading=14),
        "center": ParagraphStyle("c", fontName=bold, fontSize=10, alignment=TA_CENTER, leading=14),
        "center_r": ParagraphStyle(
            "cr", fontName=regular, fontSize=9, alignment=TA_CENTER, leading=12
        ),
        "cell": ParagraphStyle("cell", fontName=regular, fontSize=9.5, leading=12),
        "cellb": ParagraphStyle("cellb", fontName=bold, fontSize=9.5, leading=12),
    }
    variants = sorted({x.variant for r in d.rooms for x in r.seats if x.variant})
    tints = {v: VARIANT_TINTS[i % len(VARIANT_TINTS)] for i, v in enumerate(variants)}
    meta = (
        f"Kỳ thi: {_esc(d.exam_name)} — Ca {_esc(d.session_code)} — "
        f"{_fmt_window(d.starts_at, d.ends_at)}"
    )

    def footer(canvas: Canvas, doc: BaseDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawString(
            margin,
            0.75 * cm,
            f"{d.org_name} — ARGUS lập lúc {fmt_dt(d.generated_at)}. Tài liệu chứa dữ liệu cá nhân: "
            "chỉ dùng cho tổ chức thi, thu hồi sau ca thi.",
        )
        canvas.drawRightString(page[0] - margin, 0.75 * cm, f"Trang {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=page,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=f"So do phong thi {d.session_code}",
        author="ARGUS",
    )
    story: list[Flowable] = []
    for i, room in enumerate(d.rooms):
        if i:
            story.append(PageBreak())
        seated = sum(1 for x in room.seats if x.candidate_code)
        story += [
            Paragraph(f"SƠ ĐỒ CHỖ NGỒI — PHÒNG {_esc(room.code)}", st["title"]),
            Paragraph(meta, st["sub"]),
            Paragraph(f"{_esc(room.name)}: {seated} thí sinh / {len(room.seats)} chỗ", st["sub"]),
            Spacer(1, 0.25 * cm),
        ]
        if not room.seats:
            story.append(Paragraph("Phòng chưa có ghế nào được khai báo.", st["body"]))
            continue
        front = Table(
            [[Paragraph("PHÍA TRƯỚC — BẢNG, BÀN GIÁM THỊ", st["front"])]], colWidths=[width]
        )
        front.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#374151"))]))
        grid_h = height - 4.6 * cm  # trừ tiêu đề, dải "phía trước", chú giải
        story += [
            front,
            Spacer(1, 0.2 * cm),
            _seat_grid(room, width, grid_h, tints, (regular, bold)),
            Spacer(1, 0.25 * cm),
        ]
        if variants:
            legend = Table(
                [
                    [Paragraph("Mã đề:", st["cellb"])]
                    + [Paragraph(_esc(v), st["cell"]) for v in variants]
                ],
                colWidths=[1.6 * cm] + [1.5 * cm] * len(variants),
                hAlign="LEFT",
            )
            legend.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (k + 1, 0), (k + 1, 0), colors.HexColor(tints[v]))
                        for k, v in enumerate(variants)
                    ]
                    + [
                        ("BOX", (k + 1, 0), (k + 1, 0), 0.5, colors.HexColor("#4b5563"))
                        for k in range(len(variants))
                    ]
                    + [("ALIGN", (1, 0), (-1, -1), "CENTER")]
                )
            )
            story.append(legend)
        story += [
            PageBreak(),
            Paragraph(f"DANH SÁCH THÍ SINH — PHÒNG {_esc(room.code)}", st["title"]),
            Paragraph(meta, st["sub"]),
            Spacer(1, 0.3 * cm),
            _roster(room, width, st),
            Spacer(1, 0.35 * cm),
        ]
        sign = Table(
            [
                [
                    Paragraph(
                        f"Tổng số thí sinh: {seated}. Có mặt: ......... Vắng: .........", st["body"]
                    ),
                    Paragraph("GIÁM THỊ 1", st["center"]),
                    Paragraph("GIÁM THỊ 2", st["center"]),
                ],
                [
                    "",
                    Paragraph("(Ký, ghi rõ họ tên)", st["center_r"]),
                    Paragraph("(Ký, ghi rõ họ tên)", st["center_r"]),
                ],
                ["", Spacer(1, 1.6 * cm), Spacer(1, 1.6 * cm)],
            ],
            colWidths=[width * 0.44, width * 0.28, width * 0.28],
        )
        story.append(KeepTogether([sign]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
