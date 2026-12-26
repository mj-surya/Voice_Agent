"""allow a released phone number to be purchased again

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("phone_numbers") as batch:
        batch.drop_constraint("uq_phone_numbers_e164", type_="unique")
    op.create_index("uq_phone_numbers_e164_active", "phone_numbers", ["e164"], unique=True,
                    sqlite_where=sa.text("status != 'released'"),
                    postgresql_where=sa.text("status != 'released'"))


def downgrade() -> None:
    op.drop_index("uq_phone_numbers_e164_active", table_name="phone_numbers")
    with op.batch_alter_table("phone_numbers") as batch:
        batch.create_unique_constraint("uq_phone_numbers_e164", ["e164"])
