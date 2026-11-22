"""
Dashboard route — Trang giám sát chính với live camera feed.
"""
from flask import Blueprint, render_template
from flask_login import login_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    return render_template("dashboard.html")


@dashboard_bp.route("/wide")
@login_required
def wide():
    """
    Dashboard 2 dành riêng cho camera góc rộng (điện thoại).
    """
    return render_template("dashboard_wide.html")
