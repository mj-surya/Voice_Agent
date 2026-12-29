"""Allow user-owned account audit events without a workspace scope.

Revision ID: 0010
Revises: 0009
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if not _is_postgres():
        return
    op.execute('DROP POLICY IF EXISTS "auralink_actor_audit_insert" ON "audit_logs"')
    op.execute('''CREATE POLICY "auralink_actor_audit_insert" ON "audit_logs"
        FOR INSERT WITH CHECK (
            workspace_id IS NULL AND actor_user_id IS NOT NULL AND
            actor_user_id::text = current_setting('auralink.actor_user_id', true)
        )''')


def downgrade() -> None:
    if not _is_postgres():
        return
    op.execute('DROP POLICY IF EXISTS "auralink_actor_audit_insert" ON "audit_logs"')
