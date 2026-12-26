"""Idempotent application of verified billing events and real usage invoicing."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.core.tenancy import bind_workspace
from app.models import (Campaign, FinancialTransaction, Invoice, Payment, Refund, RevenueRecord, Subscription,
                        SubscriptionPlan, SystemSetting, UsageRecord, WebhookEvent, Workspace)

D0 = Decimal("0.00")


def gst_rate(db: Session) -> Decimal:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == "billing"))
    try:
        rate = Decimal(str((row.value if row else {}).get("gst_percent", 18)))
    except Exception:
        rate = Decimal("18")
    return max(Decimal("0"), min(Decimal("100"), rate))


def split_gross(gross: Decimal, rate: Decimal) -> tuple[Decimal, Decimal]:
    if rate <= 0:
        return gross.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), D0
    net = (gross / (Decimal("1") + rate / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return net, (gross - net).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _period_from_gateway(sub: Subscription, data: dict) -> None:
    start, end = data.get("current_start"), data.get("current_end")
    if start:
        sub.current_period_start = datetime.fromtimestamp(int(start), timezone.utc)
    if end:
        sub.current_period_end = datetime.fromtimestamp(int(end), timezone.utc)


def _invoice_for_capture(db: Session, payment: Payment, sub: Subscription | None, amount: Decimal) -> Invoice | None:
    if payment.invoice_id:
        invoice = db.get(Invoice, payment.invoice_id)
        if invoice:
            return invoice
    if not sub:
        return None
    if sub.current_period_start and sub.current_period_end:
        start, end = sub.current_period_start.date(), sub.current_period_end.date()
    else:
        start, end = utcnow().date(), (utcnow() + timedelta(days=30 if sub.billing_cycle == "monthly" else 365)).date()
    number = f"AL-{utcnow():%Y%m%d}-{uuid4().hex[:8].upper()}"
    invoice = Invoice(subscription_id=sub.id, number=number, status="paid", currency=sub.plan.currency,
                      subtotal=payment.amount, tax_amount=payment.tax_amount, total=amount,
                      line_items=[{"description": f"{sub.plan.name} {sub.billing_cycle} subscription",
                                   "amount": str(payment.amount), "tax_amount": str(payment.tax_amount)}],
                      period_start=start, period_end=end, issued_at=utcnow(), due_at=utcnow(), paid_at=utcnow())
    db.add(invoice)
    db.flush()
    payment.invoice_id = invoice.id
    return invoice


def _capture(db: Session, payment: Payment, sub: Subscription | None, gross: Decimal, method: str | None) -> bool:
    was_captured = payment.status == "captured"
    if not was_captured:
        payment.status, payment.paid_at = "captured", utcnow()
        payment.method = method or payment.method
        if payment.amount is None or payment.amount == 0:
            payment.amount, payment.tax_amount = split_gross(gross, gst_rate(db))
        if payment.amount + (payment.tax_amount or D0) != gross:
            payment.amount, payment.tax_amount = split_gross(gross, gst_rate(db))
    invoice = _invoice_for_capture(db, payment, sub, payment.amount + (payment.tax_amount or D0))
    if invoice:
        invoice.status, invoice.paid_at = "paid", utcnow()
        if sub and not was_captured:
            for item in invoice.line_items or []:
                if item.get("description") == "Additional AI agents":
                    sub.extra_agents += int(Decimal(str(item.get("quantity") or 0)))
    if not was_captured and not db.scalar(select(RevenueRecord.id).where(RevenueRecord.payment_id == payment.id)):
        workspace = db.get(Workspace, payment.workspace_id)
        category = "subscription"
        if invoice and any("overage" in (item.get("description", "").lower()) for item in (invoice.line_items or [])):
            category = "overage"
        db.add(RevenueRecord(workspace_id=payment.workspace_id, category=category, amount=payment.amount,
                             tax_amount=payment.tax_amount or D0, currency=payment.currency,
                             recognized_on=utcnow().date(), payment_id=payment.id,
                             invoice_id=invoice.id if invoice else None, description=category,
                             is_demo=bool(workspace and workspace.is_demo)))
        db.add(FinancialTransaction(workspace_id=payment.workspace_id, kind="customer_payment", direction="credit",
                                    amount=payment.amount + (payment.tax_amount or D0), currency=payment.currency,
                                    reference_type="payment", reference_id=payment.id, occurred_at=utcnow()))
    return not was_captured


def _find_subscription(db: Session, remote_id: str | None) -> Subscription | None:
    if not remote_id:
        return None
    return db.scalar(select(Subscription).where(Subscription.gateway_ref == remote_id)
                     .execution_options(skip_tenant_filter=True))


def _find_payment(db: Session, payment_id: str | None, order_id: str | None, sub: Subscription | None) -> Payment | None:
    if payment_id:
        row = db.scalar(select(Payment).where(Payment.gateway_payment_ref == payment_id)
                        .execution_options(skip_tenant_filter=True))
        if row:
            return row
    if order_id:
        row = db.scalar(select(Payment).where(Payment.gateway_order_ref == order_id)
                        .execution_options(skip_tenant_filter=True))
        if row:
            return row
    if sub:
        return db.scalar(select(Payment).where(Payment.subscription_id == sub.id, Payment.status.in_(["created", "authorized"]))
                         .order_by(Payment.created_at.desc()).execution_options(skip_tenant_filter=True))
    return None


def apply_payment_event(db: Session, event: WebhookEvent) -> str:
    payload = event.payload or {}
    entities = payload.get("payload") or {}
    payment_data = ((entities.get("payment") or {}).get("entity") or {})
    order_data = ((entities.get("order") or {}).get("entity") or {})
    sub_data = ((entities.get("subscription") or {}).get("entity") or {})
    invoice_data = ((entities.get("invoice") or {}).get("entity") or {})
    refund_data = ((entities.get("refund") or {}).get("entity") or {})
    remote_sub_id = sub_data.get("id") or payment_data.get("subscription_id") or invoice_data.get("subscription_id")
    sub = _find_subscription(db, remote_sub_id)
    order_id = order_data.get("id") or payment_data.get("order_id")
    invoice = None
    if not sub and order_data.get("notes", {}).get("local_invoice_id"):
        invoice = db.get(Invoice, order_data["notes"]["local_invoice_id"],
                         execution_options={"skip_tenant_filter": True})
    if sub:
        event.workspace_id = sub.workspace_id
        bind_workspace(db, sub.workspace_id)
    elif invoice:
        event.workspace_id = invoice.workspace_id
        bind_workspace(db, invoice.workspace_id)
    payment = _find_payment(db, payment_data.get("id"), order_id, sub)
    if payment and not invoice and payment.invoice_id:
        invoice = db.get(Invoice, payment.invoice_id)
    if payment and not sub and payment.subscription_id:
        sub = db.get(Subscription, payment.subscription_id)
    if payment:
        event.workspace_id = payment.workspace_id
        bind_workspace(db, payment.workspace_id)
    event_name = event.event_type or ""
    now = utcnow()

    if event_name.startswith("refund."):
        payment_ref = refund_data.get("payment_id") or payment_data.get("id")
        payment = payment or _find_payment(db, payment_ref, order_id, sub)
        if not payment:
            return "refund isn't linked to a local payment"
        bind_workspace(db, payment.workspace_id)
        refund_ref = refund_data.get("id")
        row = db.scalar(select(Refund).where(Refund.gateway_refund_ref == refund_ref)
                        .execution_options(skip_tenant_filter=True)) if refund_ref else None
        if not row:
            row = Refund(payment_id=payment.id, amount=Decimal(str(refund_data.get("amount") or 0)) / 100,
                         currency=payment.currency, gateway_refund_ref=refund_ref)
            db.add(row)
        row.status = "processed" if event_name == "refund.processed" else ("failed" if event_name == "refund.failed" else "pending")
        db.flush()
        if row.status == "processed":
            paid_refunds = db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(
                Refund.payment_id == payment.id, Refund.status == "processed").execution_options(skip_tenant_filter=True)) or D0
            if paid_refunds >= payment.amount + (payment.tax_amount or D0):
                payment.status = "refunded"
            recorded = db.scalar(select(FinancialTransaction.id).where(
                FinancialTransaction.reference_type == "refund", FinancialTransaction.reference_id == row.id))
            if not recorded:
                workspace = db.get(Workspace, payment.workspace_id)
                tax_to_reverse = ((payment.tax_amount or D0) * row.amount /
                                  (payment.amount + (payment.tax_amount or D0))).quantize(Decimal("0.01"))
                net_to_reverse = row.amount - tax_to_reverse
                db.add(RevenueRecord(workspace_id=payment.workspace_id, category="refund", amount=-net_to_reverse,
                                     tax_amount=-tax_to_reverse, currency=payment.currency, recognized_on=now.date(),
                                     payment_id=payment.id, invoice_id=payment.invoice_id, description="Refund",
                                     is_demo=bool(workspace and workspace.is_demo)))
                db.add(FinancialTransaction(workspace_id=payment.workspace_id, kind="refund", direction="debit",
                                            amount=row.amount, currency=payment.currency, reference_type="refund",
                                            reference_id=row.id, occurred_at=now))
        return "refund event recorded"

    if event_name in {"payment.captured", "order.paid", "subscription.charged", "invoice.paid"}:
        if not payment and (sub or invoice):
            gross = Decimal(str(payment_data.get("amount") or invoice_data.get("amount_paid") or 0)) / 100
            net, tax = split_gross(gross, gst_rate(db))
            payment = Payment(subscription_id=sub.id if sub else invoice.subscription_id if invoice else None,
                              invoice_id=invoice.id if invoice else None, amount=net, tax_amount=tax,
                              currency=payment_data.get("currency") or invoice_data.get("currency") or "INR",
                              status="created")
            db.add(payment)
            db.flush()
        if not payment:
            return "payment isn't linked to a local invoice or subscription"
        bind_workspace(db, payment.workspace_id)
        payment.gateway_payment_ref = payment_data.get("id") or payment.gateway_payment_ref
        payment.gateway_order_ref = order_id or payment.gateway_order_ref
        gross = Decimal(str(payment_data.get("amount") or 0)) / 100
        if gross <= 0:
            gross = payment.amount + (payment.tax_amount or D0)
        if invoice and not payment.invoice_id:
            payment.invoice_id = invoice.id
        _capture(db, payment, sub, gross, payment_data.get("method"))

    if sub:
        status = sub_data.get("status")
        if event_name in {"subscription.activated", "subscription.charged"} or status == "active":
            old_period_start, old_period_end = sub.current_period_start, sub.current_period_end
            if (sub.status == "active" and event_name == "subscription.charged" and old_period_start and old_period_end
                    and old_period_end <= now):
                create_overage_invoice(db, sub, old_period_start.date(), old_period_end.date())
            sub.status, sub.past_due_since, sub.dunning_attempts = "active", None, 0
            _period_from_gateway(sub, sub_data)
            # Existing paid plans are scheduled for cancellation when checkout starts. Keep their
            # history intact until the upstream cancellation event confirms the end of the cycle.
        elif event_name in {"subscription.authenticated"}:
            if not sub.trial_ends_at or sub.trial_ends_at <= now:
                sub.status = "active"
                _period_from_gateway(sub, sub_data)
        elif event_name in {"subscription.halted"} or event_name == "payment.failed":
            sub.status = "past_due"
            sub.past_due_since = sub.past_due_since or now
            for campaign in db.scalars(select(Campaign).where(Campaign.status.in_(["running", "scheduled"]))):
                campaign.status = "paused"
        elif event_name in {"subscription.cancelled", "subscription.completed"}:
            sub.status, sub.cancelled_at = "cancelled", now
    elif event_name == "payment.failed" and payment:
        payment.status = "failed"
        payment.failure_reason = "The payment was declined. Update your payment method and try again."
    return "payment event applied"


def record_usage(db: Session, call_record, duration_seconds: int) -> None:
    if duration_seconds <= 0:
        return
    from math import ceil
    amount = Decimal(ceil(duration_seconds / 60))
    day = (call_record.ended_at or utcnow()).date()
    for metric in ("telephony_minutes", "ai_minutes"):
        ref = f"call:{call_record.id}"
        row = db.scalar(select(UsageRecord).where(UsageRecord.metric == metric, UsageRecord.reference == ref))
        if row:
            row.quantity, row.usage_date = amount, day
        else:
            db.add(UsageRecord(metric=metric, quantity=amount, unit="minutes", usage_date=day,
                               source="platform", reference=ref, is_demo=call_record.is_demo))


def create_overage_invoice(db: Session, sub: Subscription, start: date, end: date) -> Invoice | None:
    if sub.last_usage_invoice_period_end and sub.last_usage_invoice_period_end >= end:
        return None
    db.flush()
    records = db.scalars(select(UsageRecord).where(UsageRecord.workspace_id == sub.workspace_id,
        UsageRecord.usage_date >= start, UsageRecord.usage_date < end,
        UsageRecord.metric.in_(["telephony_minutes", "ai_minutes"]), UsageRecord.is_demo.is_(False))).all()
    telephony = sum((r.quantity for r in records if r.metric == "telephony_minutes"), Decimal("0"))
    ai = sum((r.quantity for r in records if r.metric == "ai_minutes"), Decimal("0"))
    over_minutes = max(Decimal("0"), telephony - sub.plan.included_minutes) + max(Decimal("0"), ai - sub.plan.included_ai_minutes)
    overage = (over_minutes * sub.plan.overage_per_minute).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    months = 1 if sub.billing_cycle == "monthly" else 12
    extra_agents = (sub.extra_agents * sub.plan.extra_agent_price * months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    subtotal = overage + extra_agents
    sub.last_usage_invoice_period_end = end
    if subtotal <= 0:
        return None
    tax = (subtotal * gst_rate(db) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    items = []
    if overage:
        items.append({"description": "Call minute overage", "quantity": str(over_minutes),
                      "unit_price": str(sub.plan.overage_per_minute), "amount": str(overage)})
    if extra_agents:
        items.append({"description": "Extra AI agents", "quantity": str(sub.extra_agents * months),
                      "unit_price": str(sub.plan.extra_agent_price), "amount": str(extra_agents)})
    invoice = Invoice(subscription_id=sub.id, number=f"AL-{utcnow():%Y%m%d}-{uuid4().hex[:8].upper()}",
                      status="issued", currency=sub.plan.currency, subtotal=subtotal, tax_amount=tax,
                      total=subtotal + tax, line_items=items, period_start=start, period_end=end,
                      issued_at=utcnow(), due_at=utcnow() + timedelta(days=14))
    db.add(invoice)
    return invoice
