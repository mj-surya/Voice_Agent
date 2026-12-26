import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal

import httpx

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.tenancy import bind_workspace
from app.integrations.base import HttpClient
from app.models import (CostRecord, FinancialTransaction, Invoice, Payment, RevenueRecord, Subscription,
                        SubscriptionPlan, UsageRecord, WebhookEvent)
from app.services.billing import create_overage_invoice
from conftest import make_admin, mock_http, register


def test_paid_checkout_creates_remote_subscription_but_returns_local_checkout_link(client):
    settings.payments_key_id = "test_public_key"
    settings.payments_key_secret = "test_secret"

    def handler(request):
        if request.url.path == "/v1/plans":
            return httpx.Response(200, json={"id": "plan_private_123"})
        if request.url.path == "/v1/subscriptions":
            return httpx.Response(200, json={"id": "subscription_private_456"})
        return httpx.Response(404, json={"error": {"description": "not found"}})

    mock_http(handler)
    actor = register(client)
    response = actor.post("/api/v1/billing/checkout", json={"plan_code": "starter", "billing_cycle": "monthly"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "pending"
    assert data["checkout_url"].startswith(settings.public_api_url)
    assert "subscription_private_456" not in response.text
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        sub = db.scalar(__import__("sqlalchemy").select(Subscription).where(Subscription.status == "pending"))
        assert sub and sub.gateway_ref == "subscription_private_456"
        assert db.scalar(__import__("sqlalchemy").select(Payment).where(Payment.subscription_id == sub.id))


def _post_payment_webhook(client, payload, event_id):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(b"rzp_wh", raw, hashlib.sha256).hexdigest()
    return client.post("/api/v1/webhooks/payments", content=raw, headers={
        "Content-Type": "application/json", "X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": event_id,
    })


def test_payment_webhooks_activate_subscription_and_record_net_revenue_once(client):
    actor = register(client)
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        plan = db.scalar(__import__("sqlalchemy").select(SubscriptionPlan).where(SubscriptionPlan.code == "starter"))
        sub = Subscription(plan_id=plan.id, status="pending", billing_cycle="monthly", gateway_ref="sub_remote")
        db.add(sub)
        db.flush()
        payment = Payment(subscription_id=sub.id, amount=Decimal("100.00"), tax_amount=Decimal("18.00"),
                          currency="INR", status="created", gateway_order_ref="order_remote")
        db.add(payment)
        db.commit()
        local_sub_id = sub.id

    captured = {"event": "order.paid", "created_at": 123,
        "payload": {"payment": {"entity": {"id": "payment_remote", "order_id": "order_remote",
            "amount": 11800, "currency": "INR", "method": "upi"}}}}
    assert _post_payment_webhook(client, captured, "capture-event").status_code == 200
    activated = {"event": "subscription.activated", "created_at": 124,
        "payload": {"subscription": {"entity": {"id": "sub_remote", "status": "active",
            "current_start": 1_800_000_000, "current_end": 1_802_592_000}}}}
    assert _post_payment_webhook(client, activated, "activate-event").status_code == 200
    assert _post_payment_webhook(client, activated, "activate-event").json()["duplicate"] is True

    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        sub = db.get(Subscription, local_sub_id)
        payment = db.scalar(__import__("sqlalchemy").select(Payment).where(Payment.gateway_payment_ref == "payment_remote"))
        revenue = db.scalars(__import__("sqlalchemy").select(RevenueRecord).where(RevenueRecord.payment_id == payment.id)).all()
        assert sub.status == "active"
        assert payment.status == "captured"
        assert sum((r.amount for r in revenue), Decimal("0")) == Decimal("100.00")
        assert sum((r.tax_amount for r in revenue), Decimal("0")) == Decimal("18.00")


def test_processed_refund_is_partial_refund_safe_and_idempotent(client):
    actor = register(client)
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        plan = db.scalar(__import__("sqlalchemy").select(SubscriptionPlan).where(SubscriptionPlan.code == "starter"))
        sub = Subscription(plan_id=plan.id, status="active", billing_cycle="monthly")
        db.add(sub)
        db.flush()
        payment = Payment(subscription_id=sub.id, amount=Decimal("100.00"), tax_amount=Decimal("18.00"),
                          currency="INR", status="captured", gateway_payment_ref="payment_refund_test")
        db.add(payment)
        db.flush()
        db.add(RevenueRecord(workspace_id=actor.workspace_id, category="subscription", amount=Decimal("100.00"),
                             tax_amount=Decimal("18.00"), currency="INR", recognized_on=date.today(), payment_id=payment.id))
        db.commit()

    event = WebhookEvent(source="payments", idempotency_key="refund-event", event_type="refund.processed",
        payload={"payload": {"refund": {"entity": {"id": "refund_remote", "payment_id": "payment_refund_test", "amount": 5900}}}},
        signature_valid=True)
    with SessionLocal() as db:
        db.add(event)
        db.flush()
        from app.services.billing import apply_payment_event
        apply_payment_event(db, event)
        db.commit()
    with SessionLocal() as db:
        event = WebhookEvent(source="payments", idempotency_key="refund-event-2", event_type="refund.processed",
            payload={"payload": {"refund": {"entity": {"id": "refund_remote", "payment_id": "payment_refund_test", "amount": 5900}}}},
            signature_valid=True)
        db.add(event)
        db.flush()
        from app.services.billing import apply_payment_event
        apply_payment_event(db, event)
        db.commit()
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        refunds = db.scalars(__import__("sqlalchemy").select(RevenueRecord).where(RevenueRecord.category == "refund")).all()
        assert len(refunds) == 1
        assert refunds[0].amount == Decimal("-50.00")
        assert refunds[0].tax_amount == Decimal("-9.00")


def test_overage_invoice_is_idempotent_and_uses_real_usage(client):
    actor = register(client)
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        plan = db.scalar(__import__("sqlalchemy").select(SubscriptionPlan).where(SubscriptionPlan.code == "starter"))
        plan.included_minutes = 1
        plan.included_ai_minutes = 1
        plan.overage_per_minute = Decimal("5.00")
        sub = Subscription(plan_id=plan.id, status="active", billing_cycle="monthly")
        db.add(sub)
        db.flush()
        day = date.today()
        for metric in ("telephony_minutes", "ai_minutes"):
            db.add(UsageRecord(metric=metric, quantity=Decimal("2"), unit="minutes", usage_date=day,
                               source="platform", reference="test-call", is_demo=False))
        first = create_overage_invoice(db, sub, day, day + timedelta(days=1))
        second = create_overage_invoice(db, sub, day, day + timedelta(days=1))
        db.commit()
        assert first and first.subtotal == Decimal("10.00")
        assert second is None


def test_provider_invoice_upload_reconciles_estimate_and_export_shows_actual(client, tmp_path):
    actor = register(client)
    admin = make_admin(client)
    settings.storage_dir = str(tmp_path)
    day = date.today()
    with SessionLocal() as db:
        db.add(CostRecord(workspace_id=actor.workspace_id, category="telephony_call", basis="estimate",
                          amount=Decimal("8.25"), currency="INR", incurred_on=day, is_demo=False))
        db.commit()
    response = admin.post("/api/v1/admin/finance/provider-invoices", ws=None,
        data={"service": "phone_system", "invoice_number": "INV-LOCAL-1", "period_start": str(day),
              "period_end": str(day), "amount": "7.50", "tax_amount": "1.35", "currency": "INR"},
        files={"file": ("invoice.pdf", b"%PDF-1.4 invoice", "application/pdf")})
    assert response.status_code == 201, response.text
    invoice_id = response.json()["id"]
    finance = admin.get("/api/v1/admin/finance", ws=None).json()
    inr_row = next(row for row in finance["by_currency"] if row["currency"] == "INR")
    assert Decimal(str(inr_row["actual_costs"])) == Decimal("7.50")
    assert Decimal(str(inr_row["estimated_costs"])) == Decimal("0")
    assert admin.get(f"/api/v1/admin/finance/provider-invoices/{invoice_id}/file", ws=None).status_code == 200
    assert "record_type" in admin.get("/api/v1/admin/finance/export.csv", ws=None).text


def test_admin_refund_requests_use_gateway_and_store_pending_local_refund(client):
    settings.payments_key_id = "test_public_key"
    settings.payments_key_secret = "test_secret"
    admin = make_admin(client)
    actor = register(client)
    with SessionLocal() as db:
        bind_workspace(db, actor.workspace_id)
        plan = db.scalar(__import__("sqlalchemy").select(SubscriptionPlan).where(SubscriptionPlan.code == "starter"))
        sub = Subscription(plan_id=plan.id, status="active", billing_cycle="monthly")
        db.add(sub)
        db.flush()
        payment = Payment(subscription_id=sub.id, amount=Decimal("100.00"), tax_amount=Decimal("18.00"),
                          currency="INR", status="captured", gateway_payment_ref="captured_remote")
        db.add(payment)
        db.commit()
        payment_id = payment.id
    mock_http(lambda request: httpx.Response(200, json={"id": "refund_remote", "status": "pending"}))
    response = admin.post(f"/api/v1/admin/payments/{payment_id}/refund", ws=None,
                          json={"amount": "25.00", "reason": "Customer request"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending"
