"""
╔══════════════════════════════════════════════════════════╗
║  routes/admin.py — QUẢN LÝ THÍ SINH VÀ PHIÊN THI       ║
║                                                          ║
║  Flask Blueprint: /admin                                ║
║  Xử lý: thêm/xóa thí sinh, đăng ký Face ID,           ║
║          tạo/kết thúc phiên thi, xem vi phạm.          ║
╚══════════════════════════════════════════════════════════╝

Flask Blueprint Pattern:
    Blueprint = module routes độc lập, có url_prefix riêng.
    Đăng ký vào app chính: app.register_blueprint(admin_bp)
    → Tất cả route trong file này có prefix /admin

REST-like API:
    GET  /admin/          → trang tổng quan
    POST /admin/students/add           → thêm thí sinh
    POST /admin/students/delete/<id>   → xóa thí sinh
    GET  /admin/register-face          → trang đăng ký khuôn mặt
    POST /admin/register-face/capture  → nhận ảnh base64, lưu face
    POST /admin/sessions/create        → tạo phiên thi
    POST /admin/sessions/end/<id>      → kết thúc phiên
"""
import os       # Đường dẫn file
import cv2      # decode ảnh
import base64   # decode base64 → bytes
import numpy as np

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
# render_template: render Jinja2 template với biến truyền vào
# redirect:  HTTP 302 chuyển hướng
# url_for:   tạo URL từ tên function (không hardcode)
# flash:     thông báo một lần (lưu trong session, hiện sau redirect)
# jsonify:   chuyển dict Python → JSON response

from flask_login import login_required  # Decorator: yêu cầu đăng nhập
import database
import config
from detectors.face_recognition import FaceRecognizer

# Tạo Blueprint với url_prefix='/admin'
# → Tất cả @admin_bp.route('/xxx') → thực tế là /admin/xxx
admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

# Tạo 1 instance FaceRecognizer dùng chung cho toàn module
# (không tạo mới mỗi request → tiết kiệm memory)
face_recognizer = FaceRecognizer()


@admin_bp.route("/")
@login_required  # Phải đăng nhập → nếu không → redirect /login
def index():
    """
    Trang Admin tổng quan.

    Lấy tất cả dữ liệu cần thiết từ DB và truyền vào template admin.html.
    Jinja2 template có thể dùng {{ stats.total_sessions }}, v.v.

    GET /admin/
    """
    stats    = database.get_stats()          # dict: tổng phiên, vi phạm, thí sinh...
    sessions = database.get_all_sessions()   # list: tất cả phiên thi (mới nhất trước)
    students = database.get_all_students()   # list: tất cả thí sinh
    return render_template("admin.html", stats=stats, sessions=sessions, students=students)


@admin_bp.route("/students/add", methods=["POST"])
@login_required
def add_student():
    """
    Thêm thí sinh mới.

    Nhận POST form với: student_code, full_name
    Validate → thêm vào DB → flash thông báo → redirect về /admin/

    POST /admin/students/add
    """
    # Lấy dữ liệu từ form HTML (Content-Type: application/x-www-form-urlencoded)
    student_code = request.form.get("student_code", "").strip()
    full_name    = request.form.get("full_name",    "").strip()

    # Validate: không được để trống
    if not student_code or not full_name:
        flash("Vui lòng nhập đầy đủ thông tin!", "error")
        return redirect(url_for("admin.index"))

    try:
        database.add_student(student_code, full_name)
        flash(f"Đã thêm thí sinh: {full_name} ({student_code})", "success")
    except Exception as e:
        # Có thể bị lỗi UNIQUE constraint nếu student_code đã tồn tại
        flash(f"Lỗi: {e}", "error")

    # Redirect về trang admin (PRG pattern: Post-Redirect-Get)
    # Ngăn việc submit lại form khi refresh trang
    return redirect(url_for("admin.index"))


@admin_bp.route("/students/delete/<int:student_id>", methods=["POST"])
@login_required
def delete_student(student_id):
    """
    Xóa thí sinh và khuôn mặt đã đăng ký.

    <int:student_id>: Flask tự parse URL parameter thành int
    Chỉ nhận POST (không phải DELETE) vì HTML form không hỗ trợ DELETE.

    POST /admin/students/delete/5 → xóa student ID 5
    """
    student = database.get_student(student_id)
    if student:
        # Xóa ảnh khuôn mặt khỏi face_db (và cache DeepFace)
        face_recognizer.delete_face(student["student_code"])
        # Xóa khỏi database
        database.delete_student(student_id)
        flash(f"Đã xóa thí sinh: {student['full_name']}", "success")
    return redirect(url_for("admin.index"))


@admin_bp.route("/register-face")
@login_required
def register_face_page():
    """
    Trang đăng ký khuôn mặt thí sinh.

    Hiển thị danh sách thí sinh để chọn → bật webcam trình duyệt → chụp → submit.

    GET /admin/register-face
    GET /admin/register-face?code=SV001  → pre-select thí sinh SV001
    """
    students  = database.get_all_students()
    preselect = request.args.get("code", "")  # student_code để pre-select dropdown
    return render_template("register_face.html", students=students, preselect=preselect)


@admin_bp.route("/register-face/capture", methods=["POST"])
@login_required
def capture_face():
    """
    Nhận ảnh base64 từ webcam trình duyệt và đăng ký khuôn mặt.

    Quy trình:
        1. JavaScript chụp ảnh từ webcam → chuyển thành base64 string
        2. Ajax POST JSON: {"student_code": "SV001", "image": "data:image/jpeg;base64,..."}
        3. Server nhận → decode base64 → OpenCV frame → lưu vào face_db/SV001.jpg
        4. Cập nhật đường dẫn ảnh vào database

    base64 encoding:
        Chuyển binary data (ảnh) thành chuỗi ASCII → gửi được qua JSON
        Format: "data:image/jpeg;base64,/9j/4AAQSkZJRg..." → phần sau dấu phẩy là data

    POST /admin/register-face/capture
    """
    data = request.get_json()  # Nhận JSON body (Content-Type: application/json)
    student_code = data.get("student_code", "").strip()
    image_data   = data.get("image", "")

    if not student_code or not image_data:
        return jsonify({"success": False, "message": "Thiếu dữ liệu"})

    try:
        # Bước 1: Tách header và data từ base64 string
        # "data:image/jpeg;base64,/9j/4AA..." → split tại dấu phẩy đầu tiên
        header, encoded = image_data.split(",", 1)

        # Bước 2: Decode base64 → bytes
        img_bytes = base64.b64decode(encoded)

        # Bước 3: Chuyển bytes → numpy array → OpenCV image (BGR)
        nparr = np.frombuffer(img_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)  # BGR

        if frame is None:
            return jsonify({"success": False, "message": "Không thể decode ảnh"})

        # Bước 4: Lưu khuôn mặt vào face_db/
        img_path = face_recognizer.register_face(frame, student_code, student_code)

        # Bước 5: Cập nhật đường dẫn ảnh trong database
        conn = database.get_db()
        conn.execute(
            "UPDATE students SET face_image = ? WHERE student_code = ?",
            (img_path, student_code)
        )
        conn.commit()
        conn.close()

        return jsonify({"success": True, "message": f"Đã đăng ký khuôn mặt cho {student_code}"})

    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@admin_bp.route("/sessions/create", methods=["POST"])
@login_required
def create_session():
    """
    Tạo phiên thi mới.

    Sau khi tạo, hệ thống camera sẽ tự nhận phiên mới này
    (gen_frames() kiểm tra mỗi 100 frame).

    POST /admin/sessions/create
    Form data: title (tên), student_id (ID thí sinh)
    """
    title      = request.form.get("title",      "").strip()
    student_id = request.form.get("student_id", type=int)  # Tự convert sang int, None nếu không có

    if not title:
        flash("Vui lòng nhập tên phiên thi!", "error")
        return redirect(url_for("admin.index"))

    session_id = database.create_session(title, student_id)
    flash(f"Đã tạo phiên thi: {title} (ID: {session_id})", "success")
    return redirect(url_for("admin.index"))


@admin_bp.route("/sessions/end/<int:session_id>", methods=["POST"])
@login_required
def end_session(session_id):
    """
    Kết thúc phiên thi: status='ended', ghi timestamp ended_at.

    POST /admin/sessions/end/3 → kết thúc phiên ID 3
    """
    database.end_session(session_id)
    flash("Đã kết thúc phiên thi.", "success")
    return redirect(url_for("admin.index"))


@admin_bp.route("/sessions/delete/<int:session_id>", methods=["POST"])
@login_required
def delete_session(session_id):
    """Xóa phiên thi và lịch sử vi phạm."""
    database.delete_session(session_id)
    flash(f"Đã xóa phiên thi #{session_id}.", "success")
    return redirect(url_for("admin.index"))


@admin_bp.route("/violations")
@login_required
def violations():
    """
    Xem danh sách vi phạm (có thể lọc theo phiên thi).

    Query param: ?session_id=3 → xem vi phạm của phiên 3

    GET /admin/violations
    GET /admin/violations?session_id=3
    """
    session_id = request.args.get("session_id", type=int)  # None nếu không có
    violations = database.get_violations(session_id)
    return render_template(
        "admin.html",
        stats            = database.get_stats(),
        sessions         = database.get_all_sessions(),
        students         = database.get_all_students(),
        violations       = violations,
        selected_session = session_id,
    )
