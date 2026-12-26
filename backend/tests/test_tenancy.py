import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.tenancy import CrossTenantWrite, bind_workspace
from app.models import Agent
from conftest import register


def test_cannot_access_other_workspace_via_header(client):
    a = register(client, "a@example.com", "Alpha")
    b = register(client, "b@example.com", "Beta")
    r = b.get("/api/v1/workspace", ws=a.workspace_id)
    assert r.status_code == 404  # indistinguishable from "doesn't exist"
    assert b.patch("/api/v1/workspace", ws=a.workspace_id, json={"name": "Hacked"}).status_code == 404
    assert b.get("/api/v1/workspace/members", ws=a.workspace_id).status_code == 404
    assert b.get("/api/v1/dashboard/summary", ws=a.workspace_id).status_code == 404
    assert a.get("/api/v1/workspace").json()["name"] == "Alpha"


def test_orm_queries_are_scoped_to_bound_workspace(client):
    a = register(client, "a@example.com", "Alpha")
    b = register(client, "b@example.com", "Beta")
    with SessionLocal() as db:
        db.add_all([Agent(workspace_id=a.workspace_id, name="A agent"), Agent(workspace_id=b.workspace_id, name="B agent")])
        db.commit()
    with SessionLocal() as db:
        bind_workspace(db, a.workspace_id)
        names = [x.name for x in db.scalars(select(Agent))]
        assert names == ["A agent"]
        # Even an explicit filter for the other tenant returns nothing
        assert db.scalars(select(Agent).where(Agent.workspace_id == b.workspace_id)).all() == []


def test_cross_tenant_write_is_refused(client):
    a = register(client, "a@example.com", "Alpha")
    b = register(client, "b@example.com", "Beta")
    with SessionLocal() as db:
        bind_workspace(db, a.workspace_id)
        db.add(Agent(workspace_id=b.workspace_id, name="sneaky"))
        with pytest.raises(CrossTenantWrite):
            db.flush()
    with SessionLocal() as db:
        bind_workspace(db, a.workspace_id)
        ag = Agent(name="stamped")
        db.add(ag)
        db.flush()
        assert ag.workspace_id == a.workspace_id


def test_dashboard_counts_only_own_data(client):
    a = register(client, "a@example.com", "Alpha")
    b = register(client, "b@example.com", "Beta")
    with SessionLocal() as db:
        db.add(Agent(workspace_id=a.workspace_id, name="A agent", status="active"))
        db.commit()
    assert a.get("/api/v1/dashboard/summary").json()["counts"]["agents"] == 1
    assert b.get("/api/v1/dashboard/summary").json()["counts"]["agents"] == 0
