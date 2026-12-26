import base64
import hashlib
import hmac
import secrets
import time
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, require_permission
from app.core.db import get_db
from app.core.config import settings
from app.core.errors import AppError, NotFound
from app.core.security import utcnow
from app.core.tenancy import bind_admin, bind_workspace
from app.models import Invoice, Payment, Subscription, SubscriptionPlan, SystemSetting, User
from app.schemas.workspace import SelectPlanIn
from app.integrations.base import ProviderError
from app.integrations.errors import to_app_error
from app.integrations import payments as payment_api
from app.services import audit, billing as billing_svc, entitlements

router = APIRouter(tags=["billing"])

PLAN_FIELDS = ("id", "code", "name", "description", "currency", "monthly_price", "yearly_price", "included_minutes",
               "included_ai_minutes", "max_agents", "max_numbers", "max_users", "max_concurrent_calls",
               "overage_per_minute", "extra_agent_price", "trial_days", "is_enterprise", "features", "version")


def plan_out(p: SubscriptionPlan) -> dict:
    return {f: getattr(p, f) for f in PLAN_FIELDS}


def sub_out(s: Subscription | None) -> dict | None:
    if not s:
        return None
    return {"id": s.id, "status": s.status, "billing_cycle": s.billing_cycle, "plan": plan_out(s.plan),
            "plan_version": s.plan_version, "trial_ends_at": s.trial_ends_at,
            "current_period_start": s.current_period_start, "current_period_end": s.current_period_end,
            "cancel_at_period_end": s.cancel_at_period_end, "extra_agents": s.extra_agents,
            "discount_percent": s.discount_percent}


@router.get("/plans")
def public_plans(db: Session = Depends(get_db)):
    plans = db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.is_active.is_(True), SubscriptionPlan.is_public.is_(True))
                       .order_by(SubscriptionPlan.sort_order)).all()
    return [plan_out(p) for p in plans]


@router.get("/billing/subscription")
def my_subscription(ctx: WorkspaceContext = Depends(require_permission("billing.view"))):
    sub = entitlements.current_subscription(ctx.db, ctx.workspace_id)
    from app.integrations.payments import payments_enabled
    return {"subscription": sub_out(sub), "limits": entitlements.limits(ctx.db, ctx.workspace),
            "usage": entitlements.usage(ctx.db, ctx.workspace), "payments_enabled": payments_enabled()}


@router.post("/billing/subscription")
def select_plan(body: SelectPlanIn, request: Request, ctx: WorkspaceContext = Depends(require_permission("billing.manage"))):
    """Choose a plan. Without an existing subscription this starts the plan's free trial.
    Paid activation happens only through a verified payment webhook (payments module)."""
    plan = ctx.db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == body.plan_code,
                                                        SubscriptionPlan.is_active.is_(True)))
    if not plan:
        raise NotFound("Plan")
    sub = entitlements.current_subscription(ctx.db, ctx.workspace_id)
    now = utcnow()
    if sub is None:
        if plan.is_enterprise:
            raise AppError("Enterprise plans are set up by our team. Please contact sales.", "contact_sales", 400)
        sub = Subscription(plan_id=plan.id, plan_version=plan.version, status="trialing", billing_cycle=body.billing_cycle,
                           trial_ends_at=now + timedelta(days=plan.trial_days), current_period_start=now,
                           current_period_end=now + timedelta(days=plan.trial_days))
        ctx.db.add(sub)
        action = "subscription.trial_started"
    elif sub.status == "trialing":
        sub.plan_id, sub.plan_version, sub.billing_cycle = plan.id, plan.version, body.billing_cycle
        action = "subscription.trial_plan_changed"
    else:
        raise AppError("Changing a paid plan requires checkout. Use the billing page to upgrade or downgrade.",
                       "checkout_required", 409)
    ctx.db.flush()
    audit.record(ctx.db, action, actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="subscription",
                 target_id=sub.id, details={"plan": plan.code, "cycle": body.billing_cycle}, request=request)
    ctx.db.commit()
    ctx.db.refresh(sub)
    return sub_out(sub)


@router.get("/billing/invoices")
def invoices(ctx: WorkspaceContext = Depends(require_permission("billing.view"))):
    rows = ctx.db.scalars(select(Invoice).order_by(Invoice.created_at.desc()).limit(100)).all()
    return [{"id": i.id, "number": i.number, "status": i.status, "total": i.total, "tax_amount": i.tax_amount,
             "currency": i.currency, "issued_at": i.issued_at, "paid_at": i.paid_at} for i in rows]


@router.get("/billing/payments")
def payments(ctx: WorkspaceContext = Depends(require_permission("billing.view"))):
    rows = ctx.db.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(100)).all()
    return [{"id": p.id, "amount": p.amount, "currency": p.currency, "status": p.status, "method": p.method,
             "paid_at": p.paid_at, "created_at": p.created_at, "failure_reason": p.failure_reason} for p in rows]


def _token(payment_id: str) -> str:
    expires = int(time.time()) + 900
    data = f"{payment_id}:{expires}"
    signature = hmac.new(settings.secret_key.encode(), data.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(f"{data}:{signature.hex()}".encode()).decode().rstrip("=")


def _token_payment(token: str) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        payment_id, expires, supplied = raw.rsplit(":", 2)
        if int(expires) < int(time.time()):
            return None
        data = f"{payment_id}:{expires}"
        expected = hmac.new(settings.secret_key.encode(), data.encode(), hashlib.sha256).hexdigest()
        return payment_id if hmac.compare_digest(expected, supplied) else None
    except (ValueError, TypeError):
        return None


def _checkout_url(payment: Payment) -> str:
    token = _token(payment.id)
    return f"{settings.public_api_url.rstrip('/')}/api/v1/billing/checkout/session/{token}"


def _plan_price(plan: SubscriptionPlan, cycle: str) -> Decimal:
    return Decimal(str(plan.monthly_price if cycle == "monthly" else plan.yearly_price))


def _ensure_gateway_plan(ctx: WorkspaceContext, plan: SubscriptionPlan, cycle: str, gross: Decimal,
                         tax_rate: Decimal) -> str:
    field = "gateway_monthly_plan_ref" if cycle == "monthly" else "gateway_yearly_plan_ref"
    version_field = "gateway_monthly_plan_version" if cycle == "monthly" else "gateway_yearly_plan_version"
    rate_field = "gateway_monthly_tax_rate" if cycle == "monthly" else "gateway_yearly_tax_rate"
    ref = getattr(plan, field)
    if ref and getattr(plan, version_field) == plan.version and Decimal(str(getattr(plan, rate_field))) == tax_rate:
        return ref
    ref = payment_api.create_plan(name=plan.name, amount=gross, currency=plan.currency,
                                  period=cycle, version=plan.version)
    setattr(plan, field, ref)
    setattr(plan, version_field, plan.version)
    setattr(plan, rate_field, tax_rate)
    plan.gateway_plan_version = plan.version
    ctx.db.commit()
    return ref


class CheckoutIn(BaseModel):
    plan_code: str = Field(min_length=2, max_length=40)
    billing_cycle: str = Field(pattern="^(monthly|yearly)$")


class ExtraAgentsIn(BaseModel):
    quantity: int = Field(ge=1, le=100)


class CheckoutConfirmIn(BaseModel):
    token: str = Field(min_length=40, max_length=512)
    payment_id: str = Field(min_length=3, max_length=80)
    signature: str = Field(min_length=16, max_length=256)
    order_id: str | None = Field(default=None, max_length=80)
    subscription_id: str | None = Field(default=None, max_length=80)


@router.post("/billing/checkout")
def checkout(body: CheckoutIn, request: Request,
             ctx: WorkspaceContext = Depends(require_permission("billing.manage"))):
    if not payment_api.payments_enabled():
        raise AppError("Online billing isn't available yet. Contact support if you need help.", "payments_unavailable", 503)
    plan = ctx.db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == body.plan_code,
                                                        SubscriptionPlan.is_active.is_(True)))
    if not plan:
        raise NotFound("Plan")
    if plan.is_enterprise:
        raise AppError("Enterprise plans are set up by our team. Please contact sales.", "contact_sales", 400)
    prior = ctx.db.scalar(select(Subscription).where(Subscription.status == "pending")
                          .order_by(Subscription.created_at.desc()))
    if prior and prior.plan_id == plan.id and prior.billing_cycle == body.billing_cycle:
        existing = ctx.db.scalar(select(Payment).where(Payment.subscription_id == prior.id, Payment.status.in_(["created", "authorized"]))
                                 .order_by(Payment.created_at.desc()))
        if existing:
            return {"checkout_url": _checkout_url(existing), "status": "pending"}
    if prior:
        prior.status = "expired"
    rate = billing_svc.gst_rate(ctx.db)
    net = _plan_price(plan, body.billing_cycle).quantize(Decimal("0.01"))
    tax = (net * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    gross = net + tax
    try:
        gateway_plan = _ensure_gateway_plan(ctx, plan, body.billing_cycle, gross, rate)
        now = utcnow()
        old = entitlements.current_subscription(ctx.db, ctx.workspace_id)
        start_at = None
        if old and old.status == "trialing" and old.trial_ends_at and old.trial_ends_at > now:
            start_at = int(old.trial_ends_at.timestamp())
        elif old and old.status == "active" and old.current_period_end and old.current_period_end > now:
            start_at = int(old.current_period_end.timestamp())
        sub = Subscription(plan_id=plan.id, plan_version=plan.version, status="pending", billing_cycle=body.billing_cycle,
                           current_period_start=now, trial_ends_at=old.trial_ends_at if start_at and old else None)
        ctx.db.add(sub)
        ctx.db.flush()
        remote = payment_api.create_subscription(plan_ref=gateway_plan, start_at=start_at,
            workspace_id=ctx.workspace_id, local_subscription_id=sub.id,
            total_count=1200 if body.billing_cycle == "monthly" else 30)
        sub.gateway_ref = remote["id"]
        if old and old.status == "active" and old.gateway_ref:
            try:
                payment_api.cancel_subscription(old.gateway_ref, at_cycle_end=True)
                old.cancel_at_period_end = True
            except ProviderError:
                try:
                    payment_api.cancel_subscription(remote["id"], at_cycle_end=False)
                except ProviderError:
                    pass
                raise
        payment = Payment(subscription_id=sub.id, amount=net, tax_amount=tax, currency=plan.currency, status="created")
        ctx.db.add(payment)
        audit.record(ctx.db, "subscription.checkout_created", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                     target_type="subscription", target_id=sub.id,
                     details={"plan": plan.code, "cycle": body.billing_cycle}, request=request)
        ctx.db.commit()
        return {"checkout_url": _checkout_url(payment), "status": "pending"}
    except ProviderError as e:
        ctx.db.rollback()
        raise to_app_error(e)


@router.post("/billing/invoices/{invoice_id}/checkout")
def invoice_checkout(invoice_id: str, request: Request,
                     ctx: WorkspaceContext = Depends(require_permission("billing.manage"))):
    if not payment_api.payments_enabled():
        raise AppError("Online billing isn't available yet. Contact support if you need help.", "payments_unavailable", 503)
    invoice = ctx.db.get(Invoice, invoice_id)
    if not invoice:
        raise NotFound("Invoice")
    if invoice.status == "paid":
        raise AppError("This invoice has already been paid.", "invoice_paid", 409)
    if invoice.status != "issued":
        raise AppError("This invoice isn't ready for payment.", "invoice_unavailable", 409)
    payment = ctx.db.scalar(select(Payment).where(Payment.invoice_id == invoice.id, Payment.status.in_(["created", "authorized"]))
                            .order_by(Payment.created_at.desc()))
    try:
        if not payment:
            payment = Payment(invoice_id=invoice.id, subscription_id=invoice.subscription_id,
                              amount=invoice.subtotal, tax_amount=invoice.tax_amount,
                              currency=invoice.currency, status="created")
            ctx.db.add(payment)
            ctx.db.flush()
        if not payment.gateway_order_ref:
            order_ref = payment_api.create_order(amount=invoice.total, currency=invoice.currency,
                receipt=invoice.number[:40], notes={"local_invoice_id": invoice.id})
            payment.gateway_order_ref = order_ref
        ctx.db.commit()
        return {"checkout_url": _checkout_url(payment), "status": "pending"}
    except ProviderError as e:
        ctx.db.rollback()
        raise to_app_error(e)


@router.post("/billing/extra-agents/checkout")
def extra_agents_checkout(body: ExtraAgentsIn, request: Request,
                          ctx: WorkspaceContext = Depends(require_permission("billing.manage"))):
    if not payment_api.payments_enabled():
        raise AppError("Online billing isn't available yet. Contact support if you need help.", "payments_unavailable", 503)
    sub = entitlements.current_subscription(ctx.db, ctx.workspace_id)
    if not sub or sub.status not in {"active", "trialing"}:
        raise AppError("Choose a plan before adding agents.", "subscription_required", 409)
    months = 1 if sub.billing_cycle == "monthly" else 12
    unit = Decimal(str(sub.plan.extra_agent_price)) * months
    if unit <= 0:
        raise AppError("Your plan doesn't offer paid extra agents.", "addon_unavailable", 409)
    subtotal = unit * body.quantity
    tax = (subtotal * billing_svc.gst_rate(ctx.db) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    invoice = Invoice(subscription_id=sub.id, number=f"AL-{utcnow():%Y%m%d}-{secrets.token_hex(4).upper()}",
                      status="issued", currency=sub.plan.currency, subtotal=subtotal, tax_amount=tax,
                      total=subtotal + tax, line_items=[{"description": "Additional AI agents", "quantity": str(body.quantity),
                                                         "unit_price": str(unit), "amount": str(subtotal)}],
                      period_start=utcnow().date(), period_end=sub.current_period_end.date() if sub.current_period_end else None,
                      issued_at=utcnow(), due_at=utcnow() + timedelta(days=14))
    ctx.db.add(invoice)
    audit.record(ctx.db, "billing.extra_agents_checkout_created", actor_id=ctx.user.id,
                 workspace_id=ctx.workspace_id, target_type="invoice", target_id=invoice.id,
                 details={"quantity": body.quantity}, request=request)
    ctx.db.flush()
    try:
        order_ref = payment_api.create_order(amount=invoice.total, currency=invoice.currency,
            receipt=invoice.number[:40], notes={"local_invoice_id": invoice.id})
        payment = Payment(invoice_id=invoice.id, subscription_id=sub.id, amount=subtotal, tax_amount=tax,
                          currency=invoice.currency, status="created", gateway_order_ref=order_ref)
        ctx.db.add(payment)
        ctx.db.commit()
        return {"checkout_url": _checkout_url(payment), "status": "pending"}
    except ProviderError as e:
        ctx.db.rollback()
        raise to_app_error(e)


@router.get("/billing/checkout/session/{token}", response_class=HTMLResponse, include_in_schema=False)
def checkout_session(token: str):
    # The URL is a short-lived capability for one local payment. It contains no upstream identifier.
    from app.core.db import SessionLocal
    payment_id = _token_payment(token)
    if not payment_id:
        raise NotFound("Checkout session")
    with SessionLocal() as db:
        bind_admin(db)
        payment = db.get(Payment, payment_id)
        if not payment or payment.status not in {"created", "authorized"}:
            raise NotFound("Checkout session")
        bind_workspace(db, payment.workspace_id)
        if payment.subscription_id:
            sub = db.get(Subscription, payment.subscription_id)
            remote_ref = sub.gateway_ref if sub else None
            options = {"key": settings.payments_key_id, "name": "Auralink", "description": "Subscription billing",
                       "subscription_id": remote_ref, "theme": {"color": "#4f46e5"}}
        else:
            remote_ref = payment.gateway_order_ref
            options = {"key": settings.payments_key_id, "name": "Auralink", "description": "Invoice payment",
                       "order_id": remote_ref, "amount": payment_api.to_minor(payment.amount + (payment.tax_amount or Decimal("0"))),
                       "currency": payment.currency, "theme": {"color": "#4f46e5"}}
        if not remote_ref:
            raise NotFound("Checkout session")
        nonce = secrets.token_urlsafe(18)
        page = payment_api.checkout_html(options=options, session_token=token, nonce=nonce,
                                         return_url=f"{settings.public_app_url.rstrip('/')}/app/billing")
        return HTMLResponse(page, headers={"Cache-Control": "no-store", "Content-Security-Policy":
            f"default-src 'none'; script-src 'self' https://checkout.razorpay.com 'nonce-{nonce}'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-src https://api.razorpay.com https://checkout.razorpay.com; img-src 'self' data: https:"})


@router.post("/billing/checkout/confirm", include_in_schema=False)
def checkout_confirm(body: CheckoutConfirmIn):
    from app.core.db import SessionLocal
    payment_id = _token_payment(body.token)
    if not payment_id:
        raise NotFound("Checkout session")
    with SessionLocal() as db:
        bind_admin(db)
        payment = db.get(Payment, payment_id)
        if not payment or payment.status not in {"created", "authorized", "captured"}:
            raise NotFound("Checkout session")
        bind_workspace(db, payment.workspace_id)
        remote_ref = body.order_id
        if body.subscription_id:
            sub = db.get(Subscription, payment.subscription_id) if payment.subscription_id else None
            if not sub or sub.gateway_ref != body.subscription_id:
                raise NotFound("Checkout session")
            remote_ref = body.subscription_id
        elif not payment.gateway_order_ref or payment.gateway_order_ref != body.order_id:
            raise NotFound("Checkout session")
        if not remote_ref or not payment_api.verify_checkout_signature(remote_ref, body.payment_id, body.signature):
            raise AppError("We couldn't verify this payment. Please return to billing and check its status.", "payment_verification_failed", 400)
        if payment.gateway_payment_ref and payment.gateway_payment_ref != body.payment_id:
            raise AppError("This checkout session was already used.", "checkout_used", 409)
        payment.gateway_payment_ref, payment.status = body.payment_id, "authorized"
        db.commit()
        return {"status": "verification_pending"}


@router.post("/billing/subscription/cancel")
def cancel_subscription(request: Request, ctx: WorkspaceContext = Depends(require_permission("billing.manage"))):
    sub = entitlements.current_subscription(ctx.db, ctx.workspace_id)
    if not sub:
        raise NotFound("Subscription")
    if sub.gateway_ref:
        try:
            payment_api.cancel_subscription(sub.gateway_ref, at_cycle_end=True)
        except ProviderError as e:
            raise to_app_error(e)
        sub.cancel_at_period_end = True
    else:
        sub.status, sub.cancelled_at = "cancelled", utcnow()
    audit.record(ctx.db, "subscription.cancel_requested", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="subscription", target_id=sub.id, request=request)
    ctx.db.commit()
    ctx.db.refresh(sub)
    return sub_out(sub)
