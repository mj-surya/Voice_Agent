"""phase 5: billing gateway references and dunning state

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("subscription_plans") as b:
        b.add_column(sa.Column("gateway_monthly_plan_ref", sa.String(80), nullable=True))
        b.add_column(sa.Column("gateway_yearly_plan_ref", sa.String(80), nullable=True))
        b.add_column(sa.Column("gateway_plan_version", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("gateway_monthly_plan_version", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("gateway_yearly_plan_version", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("gateway_monthly_tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"))
        b.add_column(sa.Column("gateway_yearly_tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"))
    with op.batch_alter_table("subscriptions") as b:
        b.add_column(sa.Column("past_due_since", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("dunning_attempts", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("last_dunning_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("last_usage_invoice_period_end", sa.Date(), nullable=True))
    with op.batch_alter_table("conversations") as b:
        b.add_column(sa.Column("provider_cost_amount", sa.Numeric(16, 6), nullable=True))
        b.add_column(sa.Column("provider_cost_currency", sa.String(3), nullable=True))
    with op.batch_alter_table("cost_records") as b:
        b.add_column(sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("cost_records") as b:
        b.drop_column("reconciled_at")
    with op.batch_alter_table("conversations") as b:
        b.drop_column("provider_cost_currency")
        b.drop_column("provider_cost_amount")
    with op.batch_alter_table("subscriptions") as b:
        b.drop_column("last_usage_invoice_period_end")
        b.drop_column("last_dunning_at")
        b.drop_column("dunning_attempts")
        b.drop_column("past_due_since")
    with op.batch_alter_table("subscription_plans") as b:
        b.drop_column("gateway_yearly_tax_rate")
        b.drop_column("gateway_monthly_tax_rate")
        b.drop_column("gateway_yearly_plan_version")
        b.drop_column("gateway_monthly_plan_version")
        b.drop_column("gateway_plan_version")
        b.drop_column("gateway_yearly_plan_ref")
        b.drop_column("gateway_monthly_plan_ref")
