from datetime import date
from decimal import Decimal

from app.core.db import SessionLocal
from app.models import CostRecord, RevenueRecord
from conftest import make_admin, register

PLAN = {"code": "pro", "name": "Pro", "monthly_price": "4999.00", "yearly_price": "49990.00", "included_minutes": 1000,
        "included_ai_minutes": 1000, "max_agents": 3, "max_numbers": 2, "max_users": 5, "max_concurrent_calls": 3,
        "overage_per_minute": "5.50", "extra_agent_price": "899.00", "trial_days": 7, "features": ["x"]}


def test_public_plans_and_trial_selection(client):
    plans = client.get("/api/v1/plans").json()
    assert [p["code"] for p in plans] == ["starter", "growth", "scale"]
    a = register(client)
    r = a.post("/api/v1/billing/subscription", json={"plan_code": "starter", "billing_cycle": "yearly"})
    assert r.status_code == 200 and r.json()["status"] == "trialing"
    sub = a.get("/api/v1/billing/subscription").json()
    assert sub["limits"]["max_agents"] == 1 and sub["payments_enabled"] is False
    # Trial plan can be switched; it never becomes "active" without a verified payment
    r = a.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    assert r.json()["plan"]["code"] == "growth" and r.json()["status"] == "trialing"


def test_admin_routes_forbidden_for_customers(client):
    a = register(client)
    for url in ["/api/v1/admin/overview", "/api/v1/admin/customers", "/api/v1/admin/plans", "/api/v1/admin/settings"]:
        assert a.get(url, ws=None).status_code == 403


def test_plan_crud_is_versioned_and_audited(client):
    admin = make_admin(client)
    r = admin.post("/api/v1/admin/plans", ws=None, json=PLAN)
    assert r.status_code == 201
    pid = r.json()["id"]
    r = admin.put(f"/api/v1/admin/plans/{pid}", ws=None, json={**PLAN, "monthly_price": "5499.00"})
    assert r.json()["version"] == 2 and Decimal(str(r.json()["monthly_price"])) == Decimal("5499.00")
    versions = admin.get(f"/api/v1/admin/plans/{pid}/versions", ws=None).json()
    assert [v["version"] for v in versions] == [2, 1] and versions[1]["snapshot"]["monthly_price"] == "4999.00"
    assert admin.put(f"/api/v1/admin/plans/{pid}", ws=None, json={**PLAN, "code": "other"}).status_code == 422
    logs = admin.get("/api/v1/admin/audit-logs", ws=None).json()
    assert {"admin.plan_created", "admin.plan_updated"} <= {l["action"] for l in logs}
    assert admin.delete(f"/api/v1/admin/plans/{pid}", ws=None).status_code == 200


def test_plan_with_subscribers_cannot_be_deleted(client):
    admin = make_admin(client)
    a = register(client)
    a.post("/api/v1/billing/subscription", json={"plan_code": "starter", "billing_cycle": "monthly"})
    starter = next(p for p in admin.get("/api/v1/admin/plans", ws=None).json() if p["code"] == "starter")
    assert starter["subscribers"] == 1
    assert admin.delete(f"/api/v1/admin/plans/{starter['id']}", ws=None).status_code == 409


def test_suspend_blocks_workspace_and_custom_limits(client):
    admin = make_admin(client)
    a = register(client)
    assert admin.post(f"/api/v1/admin/customers/{a.workspace_id}/suspend", ws=None, json={"reason": "abuse"}).status_code == 200
    assert a.get("/api/v1/workspace").status_code == 403
    admin.post(f"/api/v1/admin/customers/{a.workspace_id}/activate", ws=None)
    assert a.get("/api/v1/workspace").status_code == 200
    r = admin.put(f"/api/v1/admin/customers/{a.workspace_id}/limits", ws=None, json={"max_agents": 9})
    assert r.json()["limits"]["max_agents"] == 9
    detail = admin.get(f"/api/v1/admin/customers/{a.workspace_id}", ws=None).json()
    assert detail["owner"]["email"] == "owner@example.com"
    assert admin.get("/api/v1/admin/customers?q=acme", ws=None).json()["total"] == 1


def test_gross_profit_uses_actual_costs_only_and_excludes_demo(client):
    admin = make_admin(client)
    a = register(client)
    with SessionLocal() as db:
        db.add_all([
            RevenueRecord(workspace_id=a.workspace_id, category="subscription", amount=Decimal("10000.00"), recognized_on=date.today()),
            RevenueRecord(workspace_id=a.workspace_id, category="refund", amount=Decimal("-1000.00"), recognized_on=date.today()),
            CostRecord(workspace_id=a.workspace_id, category="telephony_outbound", basis="provider_api", amount=Decimal("1234.50"), incurred_on=date.today()),
            CostRecord(workspace_id=a.workspace_id, category="ai_conversation", basis="invoice", amount=Decimal("765.50"), incurred_on=date.today()),
            CostRecord(workspace_id=a.workspace_id, category="ai_conversation", basis="estimate", amount=Decimal("999.00"), incurred_on=date.today()),
            CostRecord(workspace_id=None, category="other", basis="invoice", amount=Decimal("50.00"), incurred_on=date.today(), is_demo=True),
        ])
        db.commit()
    f = admin.get("/api/v1/admin/overview", ws=None).json()["finance"]
    assert Decimal(str(f["recognized_revenue"])) == Decimal("9000.00")
    assert Decimal(str(f["actual_costs"])) == Decimal("2000.00")
    assert Decimal(str(f["estimated_costs"])) == Decimal("999.00")
    assert Decimal(str(f["gross_profit"])) == Decimal("7000.00")


def test_admin_settings_validated_and_audited(client):
    admin = make_admin(client)
    assert admin.put("/api/v1/admin/settings/branding", ws=None, json={"brand_name": "Voxa"}).json()["brand_name"] == "Voxa"
    assert admin.put("/api/v1/admin/settings/branding", ws=None, json={"evil": 1}).status_code == 422
    assert admin.put("/api/v1/admin/settings/maintenance", ws=None, json={"enabled": "yes"}).status_code == 422
    assert admin.put("/api/v1/admin/settings/nope", ws=None, json={}).status_code == 404
