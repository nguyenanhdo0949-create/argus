"""Sự kiện từ nguồn không phải Edge (ứng dụng thi CBT/từ xa): cho phép detection_event.edge_node_id trống.

Nguồn của sự kiện được ghi trong features.source ("exam_client" | "exam_agent"); ràng buộc khóa ngoại
giữ nguyên cho sự kiện từ Edge. Bảng phân vùng: ALTER trên bảng cha lan xuống mọi phân vùng (PG ≥ 11).
"""

from __future__ import annotations

from alembic import op

revision = "0002_event_source"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE detection_event ALTER COLUMN edge_node_id DROP NOT NULL")


def downgrade() -> None:
    op.execute("DELETE FROM detection_event WHERE edge_node_id IS NULL")
    op.execute("ALTER TABLE detection_event ALTER COLUMN edge_node_id SET NOT NULL")
