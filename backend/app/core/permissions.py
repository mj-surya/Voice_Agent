"""Workspace roles and permission catalogue (seeded into the roles/permissions tables)."""

PERMISSIONS: dict[str, str] = {
    "workspace.manage": "Edit business profile and workspace settings",
    "workspace.delete": "Delete the workspace",
    "members.view": "View team members",
    "members.manage": "Invite, remove and change roles of team members",
    "billing.view": "View subscription, usage and invoices",
    "billing.manage": "Change plans, purchase add-ons and manage payment",
    "connections.manage": "Connect and configure the business phone system",
    "numbers.view": "View phone numbers",
    "numbers.manage": "Import, assign and configure phone numbers",
    "agents.view": "View AI agents",
    "agents.manage": "Create, edit, activate and delete AI agents",
    "knowledge.manage": "Manage knowledge bases",
    "contacts.view": "View contacts",
    "contacts.manage": "Add, import, edit and delete contacts",
    "campaigns.view": "View campaigns",
    "campaigns.manage": "Create, schedule and control campaigns",
    "calls.place": "Place manual and test calls",
    "conversations.view": "View conversations, transcripts and recordings",
    "reports.view": "View analytics and reports",
    "reports.manage": "Configure email reports",
    "audit.view": "View the workspace activity log",
}

_ALL = set(PERMISSIONS)
_VIEW = {p for p in PERMISSIONS if p.endswith(".view")}

ROLES: dict[str, dict] = {
    "owner": {"name": "Workspace Owner", "rank": 100, "description": "Full control, including billing and deletion.",
              "permissions": _ALL},
    "admin": {"name": "Administrator", "rank": 90, "description": "Everything except deleting the workspace.",
              "permissions": _ALL - {"workspace.delete"}},
    "manager": {"name": "Manager", "rank": 70, "description": "Runs day-to-day operations: agents, numbers, contacts, campaigns.",
                "permissions": _VIEW | {"numbers.manage", "agents.manage", "knowledge.manage", "contacts.manage",
                                        "campaigns.manage", "calls.place", "reports.manage"}},
    "agent_manager": {"name": "Agent Manager", "rank": 50, "description": "Builds and tests AI agents and knowledge.",
                      "permissions": {"agents.view", "agents.manage", "knowledge.manage", "numbers.view",
                                      "conversations.view", "reports.view", "calls.place"}},
    "campaign_manager": {"name": "Campaign Manager", "rank": 50, "description": "Manages contacts and outbound campaigns.",
                         "permissions": {"contacts.view", "contacts.manage", "campaigns.view", "campaigns.manage",
                                         "agents.view", "numbers.view", "conversations.view", "reports.view", "calls.place"}},
    "analyst": {"name": "Analyst", "rank": 30, "description": "Read-only access to analytics, conversations and reports.",
                "permissions": {"reports.view", "conversations.view", "agents.view", "campaigns.view", "contacts.view"}},
    "viewer": {"name": "Viewer", "rank": 10, "description": "Read-only access to agents, numbers and dashboards.",
               "permissions": {"agents.view", "numbers.view", "reports.view"}},
}
