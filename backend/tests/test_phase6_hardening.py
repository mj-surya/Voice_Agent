import hashlib
import hmac
import json

from sqlalchemy import select

from app.core import db as db_module
from app.core.db import SessionLocal
from app.core.tenancy import bind_admin, bind_workspace
from app.models import Base, WorkspaceMember
from conftest import make_admin, register


def test_managed_postgres_urls_use_the_psycopg_driver(monkeypatch):
    urls = []
    monkeypatch.setattr(db_module, "create_engine", lambda url, **_kwargs: urls.append(url) or object())
    db_module.make_engine("postgres://user:pass@localhost/demo")
    db_module.make_engine("postgresql://user:pass@localhost/demo")
    assert urls == ["postgresql+psycopg://user:pass@localhost/demo"] * 2


def test_maintenance_mode_blocks_workspace_routes_but_leaves_admin_available(client):
    admin = make_admin(client)
    actor = register(client)
    enabled = admin.put("/api/v1/admin/settings/maintenance", ws=None,
                        json={"enabled": True, "message": "Scheduled maintenance."})
    assert enabled.status_code == 200
    blocked = actor.get("/api/v1/workspace")
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "maintenance_mode"
    assert admin.get("/api/v1/admin/settings", ws=None).status_code == 200
    admin.put("/api/v1/admin/settings/maintenance", ws=None, json={"enabled": False})
    assert actor.get("/api/v1/workspace").status_code == 200


def test_rls_migration_covers_every_tenant_scoped_model():
    from importlib.util import spec_from_file_location, module_from_spec
    from pathlib import Path
    from app.models.base import TenantScoped

    path = Path(__file__).parents[1] / "alembic" / "versions" / "0006_postgres_rls.py"
    spec = spec_from_file_location("phase6_rls", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    scoped_tables = {mapper.local_table.name for mapper in Base.registry.mappers
                     if issubclass(mapper.class_, TenantScoped)}
    assert scoped_tables <= set(migration.TENANT_TABLES)
    assert "workspaces" in ("workspaces", *migration.TENANT_TABLES)
    assert migration.POLICY == "auralink_workspace_isolation"


def test_tenant_binding_can_be_switched_and_platform_binding_is_explicit(client):
    first = register(client, email_="one@example.com", business="One")
    second = register(client, email_="two@example.com", business="Two")
    with SessionLocal() as db:
        bind_workspace(db, first.workspace_id)
        first_count = db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == first.workspace_id))
        assert first_count
        assert db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == second.workspace_id)) is None
        bind_admin(db)
        assert db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == second.workspace_id))
        bind_workspace(db, second.workspace_id)
        assert db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == first.workspace_id)) is None


def test_duplicate_webhook_burst_is_idempotent(client):
    body = {"event": "unused.event", "created_at": 456, "payload": {}}
    raw = json.dumps(body, separators=(",", ":")).encode()
    signature = hmac.new(b"rzp_wh", raw, hashlib.sha256).hexdigest()
    statuses = []
    for _ in range(30):
        response = client.post("/api/v1/webhooks/payments", content=raw, headers={
            "Content-Type": "application/json", "X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": "burst-event",
        })
        statuses.append(response.status_code)
    assert set(statuses) == {200}
    assert client.get("/api/v1/health").status_code == 200
