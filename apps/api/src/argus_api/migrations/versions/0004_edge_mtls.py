"""mTLS Edge↔Core: lưu chứng chỉ client hiện hành của từng Edge (dấu vân tay, số sê-ri, hạn).

Revision ID: 0004_edge_mtls
Revises: 0003_exam_client
"""

from __future__ import annotations

from alembic import op

revision = "0004_edge_mtls"
down_revision = "0003_exam_client"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE edge_node ADD COLUMN cert_fingerprint varchar(64)")
    op.execute("ALTER TABLE edge_node ADD COLUMN cert_serial varchar(40)")
    op.execute("ALTER TABLE edge_node ADD COLUMN cert_not_after timestamptz")
    op.execute(
        "CREATE UNIQUE INDEX ix_edge_node_cert_fingerprint ON edge_node (cert_fingerprint) WHERE cert_fingerprint IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_edge_node_cert_fingerprint")
    op.execute("ALTER TABLE edge_node DROP COLUMN IF EXISTS cert_not_after")
    op.execute("ALTER TABLE edge_node DROP COLUMN IF EXISTS cert_serial")
    op.execute("ALTER TABLE edge_node DROP COLUMN IF EXISTS cert_fingerprint")
