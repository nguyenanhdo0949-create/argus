"""
╔══════════════════════════════════════════════════════════╗
║  routes/api.py — REST API ENDPOINTS (JSON)              ║
║                                                          ║
║  Cung cấp dữ liệu JSON cho JavaScript frontend.         ║
║  Dùng cho Chart.js charts và dashboard real-time.       ║
╚══════════════════════════════════════════════════════════╝

REST API Design:
    Tất cả endpoint đều:
    - Yêu cầu đăng nhập (@login_required)
    - Trả về JSON (jsonify)
    - URL prefix: /api/

    Không dùng @login_required ở level Blueprint
    → Áp dụng từng route để linh hoạt hơn
"""
from flask import Blueprint, jsonify, request
# jsonify: chuyển Python dict/list → JSON Response với Content-Type: application/json

from flask_login import login_required
import database

# Blueprint với prefix /api → tất cả route /api/...
api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/violations")
@login_required
def get_violations():
    """
    Lấy danh sách vi phạm dạng JSON.

    Query param (tuỳ chọn):
        ?session_id=5 → vi phạm của phiên 5
        (không có) → 200 vi phạm gần nhất

    GET /api/violations
    GET /api/violations?session_id=5

    Returns: JSON array of violation objects
    """
    session_id = request.args.get("session_id", type=int)
    data = database.get_violations(session_id)
    return jsonify(data)


@api_bp.route("/violations/timeline/<int:session_id>")
@login_required
def violation_timeline(session_id):
    """
    Lấy timeline vi phạm theo phút — dành cho Chart.js line chart.

    Output format:
        [{"minute": "08:12", "count": 3}, {"minute": "08:15", "count": 1}]

    GET /api/violations/timeline/5
    """
    data = database.get_violation_timeline(session_id)
    return jsonify(data)


@api_bp.route("/violations/types")
@login_required
def violation_types():
    """
    Lấy phân bố loại vi phạm — dành cho Chart.js donut/bar chart.

    Output format:
        [{"type": "PHONE_DETECTED", "count": 4}, {"type": "HEAD_TURNED", "count": 3}]

    GET /api/violations/types
    GET /api/violations/types?session_id=5
    """
    session_id = request.args.get("session_id", type=int)
    data = database.get_violation_type_distribution(session_id)
    return jsonify(data)


@api_bp.route("/stats")
@login_required
def get_stats():
    """
    Thống kê tổng quan (số phiên, vi phạm, thí sinh, phiên active).

    GET /api/stats
    """
    return jsonify(database.get_stats())


@api_bp.route("/sessions")
@login_required
def get_sessions():
    """
    Danh sách tất cả phiên thi (mới nhất trước).

    GET /api/sessions
    """
    return jsonify(database.get_all_sessions())


@api_bp.route("/students")
@login_required
def get_students():
    """
    Danh sách tất cả thí sinh.

    GET /api/students
    """
    return jsonify(database.get_all_students())


@api_bp.route("/session/active")
@login_required
def active_session():
    """
    Phiên thi đang active hiện tại (nếu có).

    Trả về {} nếu không có phiên active.

    GET /api/session/active
    """
    session = database.get_active_session()
    return jsonify(session or {})  # None → {} (JSON null gây lỗi ở một số client)


@api_bp.route("/report/<int:session_id>")
@login_required
def session_report_data(session_id):
    """
    Đầy đủ dữ liệu báo cáo phiên thi dạng JSON.

    Dùng khi muốn lấy dữ liệu báo cáo mà không cần load HTML template.

    GET /api/report/5
    """
    report = database.get_session_report(session_id)
    return jsonify(report)


@api_bp.route("/dashboard/overview")
@login_required
def dashboard_overview():
    """
    Tổng hợp tất cả dữ liệu cần thiết cho Admin dashboard.

    1 request thay vì nhiều request riêng lẻ → giảm network roundtrip.

    GET /api/dashboard/overview

    Returns:
        JSON object:
            stats:           thống kê tổng quan
            sessions:        10 phiên gần nhất
            students:        số thí sinh (chỉ đếm)
            violation_types: phân bố vi phạm
    """
    stats    = database.get_stats()
    sessions = database.get_all_sessions()
    students = database.get_all_students()
    types    = database.get_violation_type_distribution()
    return jsonify({
        "stats":           stats,
        "sessions":        sessions[:10],    # Chỉ 10 phiên gần nhất để không quá nặng
        "students":        len(students),    # Chỉ trả số lượng, không trả toàn bộ list
        "violation_types": types,
    })
