"""index report deliveries by workspace

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_email_report_deliveries_workspace_id", "email_report_deliveries", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_email_report_deliveries_workspace_id", table_name="email_report_deliveries")
