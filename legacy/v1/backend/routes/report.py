"""
╔══════════════════════════════════════════════════════════╗
║  routes/report.py — BÁO CÁO, XUẤT CSV VÀ XUẤT PDF      ║
║                                                          ║
║  Hiển thị báo cáo chi tiết phiên thi + xuất CSV + PDF.  ║
╚══════════════════════════════════════════════════════════╝

CSV Export kỹ thuật:
    - Dùng io.StringIO: tạo file CSV trong memory (không cần file tạm)
    - Encode UTF-8 với BOM (\\ufeff): Excel đọc được tiếng Việt
    - Response với Content-Disposition: attachment → browser tự download

PDF Export kỹ thuật:
    - Dùng reportlab: thư viện PDF chuyên nghiệp
    - Tạo file PDF trong memory (io.BytesIO) — không cần file tạm
    - Layout: tiêu đề, bảng tổng hợp, bảng vi phạm chi tiết
    - Font: Helvetica (có sẵn, không cần embed font tiếng Việt riêng)
"""
import csv       # Module CSV chuẩn: tạo file CSV đúng chuẩn RFC 4180
import io        # io.StringIO, io.BytesIO: file-like object trong memory
import os        # Đường dẫn file ảnh vi phạm
import datetime  # Timestamp cho tên file download
import logging

from flask import Blueprint, render_template, abort, Response, request
from flask_login import login_required, current_user
import database

# ── ReportLab imports cho PDF ──
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

# Đăng ký font hỗ trợ Tiếng Việt (Arial)
try:
    pdfmetrics.registerFont(TTFont('Arial', 'C:\\Windows\\Fonts\\arial.ttf'))
    pdfmetrics.registerFont(TTFont('Arial-Bold', 'C:\\Windows\\Fonts\\arialbd.ttf'))
    FONT_NORMAL = 'Arial'
    FONT_BOLD = 'Arial-Bold'
except Exception as e:
    logger.warning(f"Không thể load font Arial: {e}")
    FONT_NORMAL = 'Helvetica'
    FONT_BOLD = 'Helvetica-Bold'

# url_prefix="/admin": các route /admin/report/..., /admin/export/...
report_bp = Blueprint("report", __name__, url_prefix="/admin")


@report_bp.route("/report/<int:session_id>")
@login_required
def session_report(session_id):
    """
    Trang báo cáo chi tiết 1 phiên thi.

    Lấy đầy đủ dữ liệu báo cáo từ database.get_session_report()
    và render vào template report.html (Chart.js charts, violation gallery...).

    GET /admin/report/5 → báo cáo phiên thi ID 5
    """
    report = database.get_session_report(session_id)
    if not report:
        abort(404)  # Phiên thi không tồn tại → 404 Not Found

    all_sessions = database.get_all_sessions()  # Để sidebar navigation
    return render_template("report.html", report=report, all_sessions=all_sessions)


@report_bp.route("/export/csv/current")
@login_required
def export_csv_current():
    """
    Xuất báo cáo vi phạm ra file CSV cho phiên thi ĐANG CHẠY.
    Sử dụng từ Dashboard.
    """
    active = database.get_active_session()
    if not active:
        abort(404, description="Không có phiên thi nào đang chạy.")
    return export_csv(active["id"])


@report_bp.route("/export/csv/<int:session_id>")
@login_required
def export_csv(session_id):
    """
    Xuất báo cáo vi phạm ra file CSV.

    Kỹ thuật:
        1. Tạo io.StringIO (file trong RAM, không cần ổ cứng)
        2. csv.writer ghi vào StringIO
        3. Encode chuỗi sang bytes UTF-8 với BOM
        4. Trả về Response với header Content-Disposition: attachment
           → Browser nhận → hỏi nơi lưu file (download dialog)

    UTF-8 BOM (\\ufeff):
        Excel mặc định không nhận biết UTF-8 → hiển thị sai tiếng Việt
        BOM (Byte Order Mark) = 3 bytes đầu file báo cho Excel đây là UTF-8
        → Tiếng Việt hiển thị đúng trong Excel

    GET /admin/export/csv/5 → download file CSV phiên thi ID 5
    """
    report = database.get_session_report(session_id)
    if not report:
        abort(404)

    session    = report["session"]
    violations = report["violations"]

    # Tạo file CSV trong memory (StringIO = file-like object thuần Python)
    output = io.StringIO()
    writer = csv.writer(output)  # csv.writer: tự xử lý escape, quote, newline đúng chuẩn

    # ── Phần header: thông tin phiên thi ──
    writer.writerow(["AI EXAM PROCTORING SYSTEM — BÁO CÁO VI PHẠM"])
    writer.writerow(["Phiên thi:",  session.get("title",        "")])
    writer.writerow(["Thí sinh:",   session.get("student_name", "N/A")])
    writer.writerow(["Mã SV:",      session.get("student_code", "N/A")])
    writer.writerow(["Bắt đầu:",    session.get("started_at",   "")])
    writer.writerow(["Kết thúc:",   session.get("ended_at",     "Đang thi")])
    writer.writerow(["Thời lượng:", report.get("duration",      "N/A")])
    writer.writerow(["Risk Score:", f"{session.get('risk_score', 0):.1f}/100"])
    writer.writerow(["Tổng vi phạm:", report["total_violations"]])
    writer.writerow([])  # Dòng trống ngăn cách

    # ── Header cột ──
    writer.writerow([
        "STT", "Thời gian", "Loại vi phạm", "Mức độ",
        "Cảm xúc", "Góc Yaw (°)", "Gaze Score", "Ảnh"
    ])

    # ── Dữ liệu từng vi phạm ──
    for i, v in enumerate(violations, 1):
        img_name = ""
        if v.get("image_path"):
            img_name = os.path.basename(v["image_path"])

        writer.writerow([
            i,
            v.get("created_at",   ""),
            v.get("type",         ""),
            v.get("severity",     ""),
            v.get("emotion",      ""),
            v.get("head_yaw",      0),
            v.get("gaze_score",    0),
            img_name,
        ])

    output.seek(0)

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename  = f"violation_report_session{session_id}_{timestamp}.csv"

    csv_bytes = ("\ufeff" + output.getvalue()).encode("utf-8")

    return Response(
        csv_bytes,
        mimetype = "text/csv; charset=utf-8",
        headers  = {
            "Content-Disposition": f"attachment; filename={filename}",
            "Content-Type":        "text/csv; charset=utf-8",
        }
    )


@report_bp.route("/export/pdf/<int:session_id>")
@login_required
def export_pdf(session_id):
    """
    Xuất báo cáo vi phạm ra file PDF bằng ReportLab.

    Layout PDF:
        1. Tiêu đề hệ thống
        2. Thông tin phiên thi (bảng 2 cột)
        3. Tổng hợp số liệu (bảng 4 cột)
        4. Danh sách vi phạm chi tiết (bảng đầy đủ)

    ReportLab "platypus" API:
        - Dùng Flowable objects: Paragraph, Table, Spacer
        - SimpleDocTemplate tự layout chúng theo trang A4
        - Table: tạo bảng với TableStyle (màu sắc, border, padding)

    GET /admin/export/pdf/5 → download file PDF phiên thi ID 5
    """
    report = database.get_session_report(session_id)
    if not report:
        abort(404)

    session    = report["session"]
    violations = report["violations"]

    # ── Tạo PDF trong memory ──
    buffer = io.BytesIO()
    doc    = SimpleDocTemplate(
        buffer,
        pagesize     = A4,
        rightMargin  = 2*cm,
        leftMargin   = 2*cm,
        topMargin    = 2*cm,
        bottomMargin = 2*cm,
    )

    # ── Styles ──
    styles = getSampleStyleSheet()
    style_title = ParagraphStyle(
        "title", parent=styles["Title"], fontName=FONT_BOLD,
        fontSize=16, spaceAfter=6, textColor=colors.HexColor("#6366f1"),
        alignment=TA_CENTER,
    )
    style_subtitle = ParagraphStyle(
        "subtitle", parent=styles["Normal"], fontName=FONT_NORMAL,
        fontSize=10, spaceAfter=14, textColor=colors.grey,
        alignment=TA_CENTER,
    )
    style_section = ParagraphStyle(
        "section", parent=styles["Heading2"], fontName=FONT_BOLD,
        fontSize=11, spaceBefore=14, spaceAfter=6,
        textColor=colors.HexColor("#1e293b"),
    )
    style_normal = ParagraphStyle(
        "normal2", parent=styles["Normal"], fontName=FONT_NORMAL,
        fontSize=9, leading=14,
    )

    # ── Màu bảng ──
    COLOR_HEADER = colors.HexColor("#6366f1")
    COLOR_LIGHT  = colors.HexColor("#f1f5f9")
    COLOR_DANGER = colors.HexColor("#fef2f2")
    COLOR_WARN   = colors.HexColor("#fffbeb")

    story = []

    # ── Tiêu đề ──
    story.append(Paragraph("AI EXAM PROCTORING SYSTEM", style_title))
    story.append(Paragraph("Báo cáo vi phạm phiên thi", style_subtitle))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#6366f1")))
    story.append(Spacer(1, 0.3*cm))

    # ── Thông tin phiên thi ──
    story.append(Paragraph("Thông tin phiên thi", style_section))
    info_data = [
        ["Phiên thi:", session.get("title", "")],
        ["Thí sinh:",  session.get("student_name", "N/A")],
        ["Mã SV:",     session.get("student_code", "N/A")],
        ["Bắt đầu:",   str(session.get("started_at", ""))],
        ["Kết thúc:",  str(session.get("ended_at", "Đang thi"))],
        ["Thời lượng:", report.get("duration", "N/A")],
        ["Risk Score:", f"{session.get('risk_score', 0):.1f} / 100"],
    ]
    info_table = Table(info_data, colWidths=[4*cm, 13*cm])
    info_table.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (0, -1), COLOR_LIGHT),
        ("FONTNAME",    (0, 0), (0, -1), FONT_BOLD),
        ("FONTNAME",    (1, 0), (1, -1), FONT_NORMAL),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("GRID",        (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("PADDING",     (0, 0), (-1, -1), 6),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 0.3*cm))

    # ── Tổng hợp số liệu ──
    story.append(Paragraph("Tổng hợp", style_section))
    summary_data = [
        ["Tổng vi phạm", "Mức nguy hiểm", "Mức cảnh báo", "Risk Score"],
        [
            str(report.get("total_violations", 0)),
            str(report.get("danger_count",     0)),
            str(report.get("warning_count",    0)),
            f"{session.get('risk_score', 0):.1f}",
        ],
    ]
    summary_table = Table(summary_data, colWidths=[4.25*cm]*4)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, 0), COLOR_HEADER),
        ("TEXTCOLOR",   (0, 0), (-1, 0), colors.white),
        ("FONTNAME",    (0, 0), (-1, 0), FONT_BOLD),
        ("FONTNAME",    (0, 1), (-1, 1), FONT_BOLD),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("ALIGN",       (0, 0), (-1, -1), "CENTER"),
        ("GRID",        (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("PADDING",     (0, 0), (-1, -1), 8),
        ("FONTSIZE",    (0, 1), (-1, 1), 14),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 0.3*cm))

    # ── Danh sách vi phạm ──
    story.append(Paragraph(f"Danh sách vi phạm chi tiết ({len(violations)} mục)", style_section))

    viol_header = ["#", "Thời gian", "Loại vi phạm", "Mức độ", "Cảm xúc", "Yaw (°)", "Gaze"]
    viol_rows   = [viol_header]
    for i, v in enumerate(violations, 1):
        viol_rows.append([
            str(i),
            str(v.get("created_at", ""))[:19],
            v.get("type", ""),
            v.get("severity", ""),
            v.get("emotion", "") or "—",
            f"{v.get('head_yaw', 0):.1f}",
            f"{v.get('gaze_score', 0):.2f}",
        ])

    viol_table = Table(
        viol_rows,
        colWidths=[0.8*cm, 4*cm, 3.5*cm, 2*cm, 2*cm, 1.8*cm, 1.8*cm],
        repeatRows=1,  # Lặp header trên mỗi trang
    )

    viol_style = [
        ("BACKGROUND",  (0, 0), (-1, 0), COLOR_HEADER),
        ("TEXTCOLOR",   (0, 0), (-1, 0), colors.white),
        ("FONTNAME",    (0, 0), (-1, 0), FONT_BOLD),
        ("FONTNAME",    (0, 1), (-1, -1), FONT_NORMAL),
        ("FONTSIZE",    (0, 0), (-1, -1), 8),
        ("GRID",        (0, 0), (-1, -1), 0.3, colors.lightgrey),
        ("PADDING",     (0, 0), (-1, -1), 4),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN",       (0, 0), (0, -1), "CENTER"),    # STT căn giữa
        ("ALIGN",       (5, 1), (-1, -1), "CENTER"),   # Số liệu căn giữa
    ]
    # Tô màu xen kẽ + màu theo mức độ vi phạm
    for idx, v in enumerate(violations, 1):
        row_color = COLOR_DANGER if v.get("severity") == "danger" else (
            COLOR_WARN if idx % 2 == 0 else colors.white
        )
        viol_style.append(("BACKGROUND", (0, idx), (-1, idx), row_color))

    viol_table.setStyle(TableStyle(viol_style))
    story.append(viol_table)

    # ── Footer ──
    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
    ts = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    story.append(Paragraph(
        f"Xuất bởi AI Proctoring System — {ts}",
        ParagraphStyle("footer", parent=styles["Normal"], fontName=FONT_NORMAL, fontSize=8,
                       textColor=colors.grey, alignment=TA_CENTER)
    ))

    # ── Build PDF ──
    doc.build(story)
    buffer.seek(0)

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename  = f"violation_report_session{session_id}_{timestamp}.pdf"

    return Response(
        buffer.getvalue(),
        mimetype = "application/pdf",
        headers  = {
            "Content-Disposition": f"attachment; filename={filename}",
            "Content-Type":        "application/pdf",
        }
    )
