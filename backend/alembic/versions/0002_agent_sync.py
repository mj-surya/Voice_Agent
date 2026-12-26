"""agent sync status, voice catalogue refresh, knowledge storage

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as b:
        b.add_column(sa.Column("sync_status", sa.String(20), nullable=False, server_default="pending"))
        b.add_column(sa.Column("sync_error", sa.String(300), nullable=True))
        b.add_column(sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("voices") as b:
        b.add_column(sa.Column("category", sa.String(30), nullable=True))
        b.add_column(sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()))
    with op.batch_alter_table("knowledge_documents") as b:
        b.add_column(sa.Column("storage_path", sa.String(500), nullable=True))
        b.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as b:
        b.drop_column("attempts")
        b.drop_column("storage_path")
    with op.batch_alter_table("voices") as b:
        b.drop_column("is_available")
        b.drop_column("category")
    with op.batch_alter_table("agents") as b:
        b.drop_column("last_synced_at")
        b.drop_column("sync_error")
        b.drop_column("sync_status")
