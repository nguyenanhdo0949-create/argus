"""Baseline ARGUS v2: toàn bộ bảng + RLS + trigger + partition + quyền.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-22
"""

from __future__ import annotations

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

HERE = Path(__file__).resolve().parent


def _exec_file(name: str) -> None:
    """Chạy nguyên file SQL qua giao thức simple-query của asyncpg (cho phép nhiều câu lệnh,
    vẫn nằm trong giao dịch của migration)."""
    sql = (HERE / name).read_text("utf-8")
    raw = op.get_bind().connection.dbapi_connection
    driver = getattr(raw, "driver_connection", None) or raw._connection  # type: ignore[union-attr]
    await_only(driver.execute(sql))


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    _exec_file("0001_baseline_tables.sql")
    _exec_file("0001_baseline_security.sql")


def downgrade() -> None:
    # Chỉ dùng cho môi trường phát triển/kiểm thử
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
