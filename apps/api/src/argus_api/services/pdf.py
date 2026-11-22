"""Xuất PDF (biên bản xử lý vi phạm, báo cáo ca thi) bằng ReportLab + font Be Vietnam Pro đi kèm.

Font nằm trong gói (assets/fonts, giấy phép SIL OFL) → chạy giống nhau trên Windows/Linux/Docker
(khắc phục B20 của v1 vốn gắn cứng C:\\Windows\\Fonts).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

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
                Paragraph(d.org_name.upper(), st["center"]),
                Paragraph("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", st["center"]),
            ],
            [
                Paragraph(f"Kỳ thi: {d.exam_name}", st["center_r"]),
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
        [[Paragraph(k, st["cellb"]), Paragraph(v, st["cell"])] for k, v in rows],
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
        story.append(Paragraph(f"• {note}", st["body"]))
    story += [
        Spacer(1, 0.3 * cm),
        Paragraph("<b>Bằng chứng kèm theo (mã băm SHA-256):</b>", st["body"]),
    ]
    for kind, sha in d.evidence or [("—", "—")]:
        story.append(Paragraph(f"• {kind}: <font name='Courier'>{sha[:32]}…</font>", st["body"]))
    if d.seal_root:
        story.append(
            Paragraph(
                f"Gốc niêm phong Merkle của ca thi: <font name='Courier'>{d.seal_root}</font>",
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
            f"Biên bản do hệ thống ARGUS lập lúc {fmt_dt(d.generated_at)} · Mã vụ việc {d.incident_id}. "
            "Kết luận vi phạm do con người đưa ra; hệ thống chỉ cung cấp bằng chứng và gợi ý. "
            "Thí sinh có quyền khiếu nại theo quy chế thi của đơn vị.",
            st["small"],
        )
    )
    doc.build(story)
    return buf.getvalue()
