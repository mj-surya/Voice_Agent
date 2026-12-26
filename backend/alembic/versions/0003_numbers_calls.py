"""phone number routing state, call initiator and purpose

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("telephony_accounts") as b:
        b.add_column(sa.Column("routing_app_ref", sa.String(40), nullable=True))
    with op.batch_alter_table("phone_numbers") as b:
        b.add_column(sa.Column("routing_status", sa.String(20), nullable=False, server_default="not_configured"))
        b.add_column(sa.Column("routing_error", sa.String(300), nullable=True))
        b.add_column(sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("call_records") as b:
        b.add_column(sa.Column("initiated_by_id", sa.String(32), nullable=True))
        b.add_column(sa.Column("purpose", sa.String(20), nullable=True))
        b.create_foreign_key("fk_call_records_initiated_by_id_users", "users", ["initiated_by_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("call_records") as b:
        b.drop_constraint("fk_call_records_initiated_by_id_users", type_="foreignkey")
        b.drop_column("purpose")
        b.drop_column("initiated_by_id")
    with op.batch_alter_table("phone_numbers") as b:
        b.drop_column("last_synced_at")
        b.drop_column("routing_error")
        b.drop_column("routing_status")
    with op.batch_alter_table("telephony_accounts") as b:
        b.drop_column("routing_app_ref")
