from app.core.db import SessionLocal
from app.services.demo import DEMO_EMAIL, DEMO_PASSWORD, seed_demo
from conftest import login, make_admin


def test_health(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Request-Id"]


def test_demo_data_flagged_and_excluded_from_admin_numbers(client):
    with SessionLocal() as db:
        seed_demo(db)
    demo = login(client, DEMO_EMAIL, DEMO_PASSWORD)
    ws = demo.get("/api/v1/workspaces", ws=None).json()[0]
    assert ws["is_demo"] is True
    demo.workspace_id = ws["id"]
    s = demo.get("/api/v1/dashboard/summary").json()
    assert s["includes_demo_data"] is True and s["counts"]["calls"] > 0
    admin = make_admin(client)
    o = admin.get("/api/v1/admin/overview", ws=None).json()
    assert o["usage"]["calls"] == 0 and o["customers"]["total"] == 0
    assert admin.get("/api/v1/admin/overview?include_demo=true", ws=None).json()["usage"]["calls"] >= s["counts"]["calls"]


def test_production_config_guard():
    from app.core.config import Settings
    import pytest
    with pytest.raises(RuntimeError):
        Settings(app_env="production").assert_production_safe()
