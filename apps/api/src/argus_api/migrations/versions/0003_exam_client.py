"""Phiếu trả lời nộp từ ứng dụng thi: nguồn, thời điểm cập nhật/nộp bài.

Revision ID: 0003_exam_client
Revises: 0002_event_source
"""

from __future__ import annotations

from alembic import op

revision = "0003_exam_client"
down_revision = "0002_event_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE response_sheet ADD COLUMN source varchar(16) NOT NULL DEFAULT 'import'")
    op.execute("ALTER TABLE response_sheet ADD COLUMN updated_at timestamptz")
    op.execute("ALTER TABLE response_sheet ADD COLUMN submitted_at timestamptz")
    op.execute(
        "ALTER TABLE response_sheet ADD CONSTRAINT ck_response_sheet_source "
        "CHECK (source IN ('import', 'exam_client'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE response_sheet DROP CONSTRAINT IF EXISTS ck_response_sheet_source")
    op.execute("ALTER TABLE response_sheet DROP COLUMN IF EXISTS submitted_at")
    op.execute("ALTER TABLE response_sheet DROP COLUMN IF EXISTS updated_at")
    op.execute("ALTER TABLE response_sheet DROP COLUMN IF EXISTS source")
