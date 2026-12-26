"""store provider purchase and rental costs for numbers

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("phone_numbers") as batch:
        batch.add_column(sa.Column("purchase_cost", sa.Numeric(16, 6), nullable=True))
        batch.add_column(sa.Column("monthly_rental_cost", sa.Numeric(16, 6), nullable=True))
        batch.add_column(sa.Column("cost_currency", sa.String(length=3), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("phone_numbers") as batch:
        batch.drop_column("cost_currency")
        batch.drop_column("monthly_rental_cost")
        batch.drop_column("purchase_cost")
