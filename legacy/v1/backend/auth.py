"""
╔══════════════════════════════════════════════════════════╗
║  auth.py — XÁC THỰC VÀ QUẢN LÝ PHIÊN ĐĂNG NHẬP        ║
║                                                          ║
║  Dùng Flask-Login để quản lý session người dùng.        ║
╚══════════════════════════════════════════════════════════╝

Flask-Login hoạt động như thế nào?
    1. User đăng nhập → login_user(user) → Flask-Login lưu user.id vào cookie session
    2. Mỗi request sau → Flask-Login đọc user.id từ cookie
       → gọi load_user(user_id) để load lại User object từ DB
       → gắn vào flask.g.current_user
    3. @login_required: decorator kiểm tra current_user.is_authenticated
       → nếu chưa đăng nhập → redirect về login_view

Bảo mật:
    - Mật khẩu không lưu plaintext → dùng Werkzeug check_password_hash (bcrypt)
    - Cookie session được ký bằng SECRET_KEY → không thể giả mạo
    - remember=True → cookie tồn tại sau khi đóng browser (không chỉ trong session)
"""
import logging
from flask import Blueprint, redirect, url_for, request, flash
# Blueprint: nhóm các route liên quan (auth) thành 1 module độc lập
# redirect:  chuyển hướng HTTP (302)
# url_for:   tạo URL từ tên function (không hardcode URL → dễ thay đổi)
# request:   truy cập dữ liệu request (form data, query params...)
# flash:     thông báo tạm thời hiển thị 1 lần (lưu trong session)

from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required
# LoginManager: quản lý toàn bộ quy trình đăng nhập
# UserMixin:    cung cấp các method mặc định (is_authenticated, is_active...)
# login_user:   tạo session đăng nhập
# logout_user:  xóa session
# login_required: decorator bảo vệ route (phải đăng nhập mới vào được)

from werkzeug.security import check_password_hash
# check_password_hash: kiểm tra mật khẩu nhập vào với hash lưu trong DB
# Dùng bcrypt internally → chống brute force, rainbow table

import database  # Để query user từ SQLite

logger = logging.getLogger(__name__)

# ── Tạo Blueprint cho auth routes ──
# url_prefix không đặt → login/logout ở /, /login, /logout
auth_bp = Blueprint("auth", __name__)

# ── Khởi tạo LoginManager ──
login_manager = LoginManager()
login_manager.login_view    = "auth.login"          # Route redirect khi chưa đăng nhập
login_manager.login_message = "Vui lòng đăng nhập để tiếp tục."  # Thông báo flash


class User(UserMixin):
    """
    Model User cho Flask-Login.

    Kế thừa UserMixin để có sẵn các method Flask-Login cần:
        - is_authenticated: True (vì đã tạo object → đã đăng nhập)
        - is_active:        True (account đang hoạt động)
        - is_anonymous:     False
        - get_id():         trả về self.id (dạng string)

    Không phải SQLAlchemy model — đây là lightweight Python class
    chỉ dùng cho session management.
    """

    def __init__(self, user_id, username, full_name, role):
        self.id        = user_id   # Flask-Login dùng id để lưu vào cookie
        self.username  = username
        self.full_name = full_name
        self.role      = role      # "admin" (hiện chỉ có 1 role)


@login_manager.user_loader
def load_user(user_id):
    """
    Callback bắt buộc của Flask-Login.

    Được gọi tự động mỗi request để load User từ user_id trong cookie.
    Nếu trả về None → session không hợp lệ → user bị logout tự động.

    Args:
        user_id: str — ID từ cookie (Flask-Login luôn truyền dạng string)

    Returns:
        User object nếu tìm thấy, None nếu không
    """
    conn = database.get_db()
    row  = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()

    if row:
        # Tạo User object từ dữ liệu DB
        return User(row["id"], row["username"], row["full_name"], row["role"])
    return None  # User không tồn tại (đã bị xóa?) → logout


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """
    Xử lý trang đăng nhập.

    GET  /login → hiển thị form đăng nhập
    POST /login → xử lý form → đăng nhập hoặc báo lỗi

    Quy trình đăng nhập:
        1. Lấy username + password từ form data
        2. Query user từ DB theo username
        3. check_password_hash: so sánh password nhập với hash trong DB
        4. Nếu đúng: login_user() → tạo session → redirect về trang trước
        5. Nếu sai: flash() thông báo lỗi → render lại form
    """
    from flask import render_template

    if request.method == "POST":
        # Lấy dữ liệu từ form HTML (POST body)
        username = request.form.get("username", "").strip()  # strip(): bỏ khoảng trắng đầu/cuối
        password = request.form.get("password", "")

        # Query database tìm user theo username (UNIQUE constraint trong DB)
        conn = database.get_db()
        row  = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()

        if row and check_password_hash(row["password"], password):
            # check_password_hash: so sánh password với bcrypt hash → True nếu đúng
            user = User(row["id"], row["username"], row["full_name"], row["role"])
            login_user(user, remember=True)
            # remember=True: lưu cookie lâu dài (không mất khi đóng browser)

            logger.info("User logged in: %s", username)

            # Redirect về trang người dùng muốn vào trước khi bị chặn
            # next: query param Flask-Login tự thêm vào URL login (?next=/dashboard)
            next_page = request.args.get("next", "/")
            return redirect(next_page)
        else:
            # Sai thông tin đăng nhập → flash message + render lại form
            flash("Sai tên đăng nhập hoặc mật khẩu!", "error")

    # GET request hoặc POST thất bại → render form đăng nhập
    return render_template("login.html")


@auth_bp.route("/logout")
@login_required  # Phải đăng nhập mới logout được (tránh lỗi nếu chưa đăng nhập)
def logout():
    """
    Đăng xuất: xóa session và redirect về trang login.

    logout_user(): Flask-Login xóa cookie session → user cần đăng nhập lại
    """
    logout_user()
    return redirect(url_for("auth.login"))
