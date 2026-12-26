"""PostgreSQL row-level security policies for workspace-owned records.

Revision ID: 0006
Revises: 0005
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "workspace_members", "workspace_invitations", "subscriptions", "invoices", "payments", "refunds",
    "agents", "agent_versions", "agent_test_sessions", "knowledge_bases", "knowledge_documents",
    "telephony_accounts", "phone_numbers", "number_agent_mappings", "contacts", "contact_tags",
    "suppression_entries", "campaigns", "campaign_contacts", "call_records", "conversations",
    "conversation_transcripts", "call_recordings", "call_summaries", "usage_records", "revenue_records",
    "email_reports", "email_report_deliveries", "notifications",
)

# These rows can be workspace-owned or platform-wide (NULL workspace_id). A NULL row is visible only to
# explicitly bound platform operations. The workspace table itself is scoped by its primary key.
WORKSPACE_ID_TABLES = ("integration_credentials", "cost_records", "financial_transactions", "audit_logs", "webhook_events")
ADMIN_ONLY_TABLES = ("provider_invoices",)
POLICY = "auralink_workspace_isolation"


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if not _is_postgres():
        return
    for table in TENANT_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS "{POLICY}" ON "{table}"')
        op.execute(f'''CREATE POLICY "{POLICY}" ON "{table}"
            USING (current_setting('auralink.workspace_id', true) = '*' OR
                   workspace_id::text = current_setting('auralink.workspace_id', true))
            WITH CHECK (current_setting('auralink.workspace_id', true) = '*' OR
                        workspace_id::text = current_setting('auralink.workspace_id', true))''')
    op.execute('ALTER TABLE "workspaces" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "workspaces" FORCE ROW LEVEL SECURITY')
    op.execute(f'DROP POLICY IF EXISTS "{POLICY}" ON "workspaces"')
    op.execute(f'''CREATE POLICY "{POLICY}" ON "workspaces"
        USING (current_setting('auralink.workspace_id', true) = '*' OR
               id::text = current_setting('auralink.workspace_id', true))
        WITH CHECK (current_setting('auralink.workspace_id', true) = '*' OR
                    id::text = current_setting('auralink.workspace_id', true))''')
    for table in WORKSPACE_ID_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS "{POLICY}" ON "{table}"')
        op.execute(f'''CREATE POLICY "{POLICY}" ON "{table}"
            USING (current_setting('auralink.workspace_id', true) = '*' OR
                   workspace_id::text = current_setting('auralink.workspace_id', true))
            WITH CHECK (current_setting('auralink.workspace_id', true) = '*' OR
                        workspace_id::text = current_setting('auralink.workspace_id', true))''')
    for table in ADMIN_ONLY_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS "{POLICY}" ON "{table}"')
        op.execute(f'''CREATE POLICY "{POLICY}" ON "{table}"
            USING (current_setting('auralink.workspace_id', true) = '*')
            WITH CHECK (current_setting('auralink.workspace_id', true) = '*')''')


def downgrade() -> None:
    if not _is_postgres():
        return
    for table in (*TENANT_TABLES, "workspaces", *WORKSPACE_ID_TABLES, *ADMIN_ONLY_TABLES):
        op.execute(f'DROP POLICY IF EXISTS "{POLICY}" ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
