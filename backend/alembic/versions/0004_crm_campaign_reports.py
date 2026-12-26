"""phase 4: agent email reports and report delivery tracking

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as b:
        b.add_column(sa.Column("send_email_report", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("email_reports") as b:
        b.add_column(sa.Column("last_daily_sent_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("last_weekly_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "email_report_deliveries",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("workspace_id", sa.String(length=32), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("conversation_id", "recipient", name="uq_email_report_deliveries_conversation_recipient"),
    )
    op.create_index("ix_email_report_deliveries_conversation_id", "email_report_deliveries", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_email_report_deliveries_conversation_id", table_name="email_report_deliveries")
    op.drop_table("email_report_deliveries")
    with op.batch_alter_table("email_reports") as b:
        b.drop_column("last_weekly_sent_at")
        b.drop_column("last_daily_sent_at")
    with op.batch_alter_table("agents") as b:
        b.drop_column("send_email_report")
