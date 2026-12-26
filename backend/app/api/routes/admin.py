"""Platform administration console API (super admins only). Uses an unscoped session by design."""
import csv
import io
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_super_admin
from app.api.routes.billing import plan_out, sub_out
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.core.security import utcnow
from app.integrations import capabilities, payments as payment_api
from app.integrations.base import ProviderError
from app.integrations.errors import friendly, to_app_error
from app.integrations.voice_ai import client as voice_ai
from app.models import (Agent, AuditLog, CallRecord, Campaign, CostRecord, FinancialTransaction, Invoice, Payment,
                        PhoneNumber, ProviderInvoice, Refund, RevenueRecord, Subscription,
                        SubscriptionPlan, SubscriptionPlanVersion, SystemSetting, User, WebhookEvent, Workspace,
                        WorkspaceMember)
from app.services import audit, billing as billing_svc, entitlements, finance as finance_svc
from app.services.seed import plan_snapshot

router = APIRouter(prefix="/admin", tags=["admin"])
D0 = Decimal("0")


def _sum(db, col, *where):
    return db.scalar(select(func.coalesce(func.sum(col), 0)).where(*where)) or D0


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(require_super_admin), include_demo: bool = False):
    ws_filter = [] if include_demo else [Workspace.is_demo.is_(False)]
    count = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w)) or 0
    subs = db.scalars(select(Subscription).join(Workspace, Workspace.id == Subscription.workspace_id).where(*ws_filter)).all()
    mrr = D0
    for s in subs:
        if s.status == "active":
            price = s.plan.monthly_price if s.billing_cycle == "monthly" else (s.plan.yearly_price / 12)
            mrr += price * (1 - (s.discount_percent or D0) / 100)
    finance_rows = _finance_by_currency(db, include_demo)
    inr_row = next((r for r in finance_rows if r["currency"] == "INR"),
                   {"recognized_revenue": D0, "actual_costs": D0, "estimated_costs": D0})
    revenue = inr_row["recognized_revenue"]
    actual_cost = inr_row["actual_costs"]
    estimated_cost = inr_row["estimated_costs"]
    demo_calls = [] if include_demo else [CallRecord.is_demo.is_(False)]
    return {
        "customers": {"total": count(Workspace, *ws_filter),
                      "active": count(Workspace, Workspace.status == "active", *ws_filter),
                      "suspended": count(Workspace, Workspace.status == "suspended", *ws_filter)},
        "subscriptions": {"total": len(subs), "active": sum(s.status == "active" for s in subs),
                          "trialing": sum(s.status == "trialing" for s in subs),
                          "cancelled": sum(s.status == "cancelled" for s in subs),
                          "past_due": sum(s.status == "past_due" for s in subs)},
        "finance": {
            "currency": "INR",
            "mrr": round(mrr, 2), "arr": round(mrr * 12, 2),
            "recognized_revenue": revenue,
            "actual_costs": actual_cost,
            "estimated_costs": estimated_cost,
            # Gross profit uses ACTUAL costs only; estimates are reported separately and never mixed in.
            "gross_profit": revenue - actual_cost,
            "has_cost_data": any(r["actual_costs"] or r["estimated_costs"] for r in finance_rows),
            "by_currency": finance_rows,
        },
        "usage": {"calls": count(CallRecord, *demo_calls),
                  "failed_calls": count(CallRecord, CallRecord.status.in_(["failed", "busy", "no_answer"]), *demo_calls),
                  "minutes": round(int(_sum(db, CallRecord.duration_seconds, *demo_calls)) / 60, 1),
                  "active_campaigns": count(Campaign, Campaign.status == "running")},
        "webhooks": {"dead": count(WebhookEvent, WebhookEvent.status == "dead"),
                     "failed": count(WebhookEvent, WebhookEvent.status == "failed")},
        "includes_demo": include_demo,
    }


# ---- Customers --------------------------------------------------------------------------------

@router.get("/customers")
def customers(db: Session = Depends(get_db), _: User = Depends(require_super_admin), q: str | None = None,
              status: str | None = None, limit: int = Query(50, le=200), offset: int = 0):
    stmt = select(Workspace, User).join(User, User.id == Workspace.owner_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Workspace.name).like(like), func.lower(User.email).like(like)))
    if status:
        stmt = stmt.where(Workspace.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Workspace.created_at.desc()).limit(limit).offset(offset)).all()
    out = []
    for ws, owner in rows:
        sub = entitlements.current_subscription(db, ws.id)
        out.append({"id": ws.id, "name": ws.name, "owner_name": owner.full_name, "owner_email": owner.email,
                    "status": ws.status, "is_demo": ws.is_demo, "created_at": ws.created_at, "industry": ws.industry,
                    "plan": sub.plan.name if sub else None, "subscription_status": sub.status if sub else None})
    return {"total": total, "items": out}


def _ws(db: Session, wid: str) -> Workspace:
    ws = db.get(Workspace, wid)
    if not ws:
        raise NotFound("Customer")
    return ws


@router.get("/customers/{workspace_id}")
def customer(workspace_id: str, db: Session = Depends(get_db), _: User = Depends(require_super_admin)):
    ws = _ws(db, workspace_id)
    owner = db.get(User, ws.owner_id)
    count = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(m.workspace_id == ws.id, *w)) or 0
    members = db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id,
                                                       WorkspaceMember.status == "active")).all()
    logs = db.execute(select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
                      .where(AuditLog.workspace_id == ws.id).order_by(AuditLog.created_at.desc()).limit(25)).all()
    return {
        "id": ws.id, "name": ws.name, "slug": ws.slug, "status": ws.status, "suspended_reason": ws.suspended_reason,
        "industry": ws.industry, "country": ws.country, "timezone": ws.timezone, "website": ws.website,
        "business_email": ws.business_email, "contact_number": ws.contact_number, "created_at": ws.created_at,
        "is_demo": ws.is_demo, "custom_limits": ws.custom_limits or {},
        "owner": {"id": owner.id, "name": owner.full_name, "email": owner.email,
                  "email_verified": owner.email_verified_at is not None, "last_login_at": owner.last_login_at},
        "subscription": sub_out(entitlements.current_subscription(db, ws.id)),
        "limits": entitlements.limits(db, ws), "usage": entitlements.usage(db, ws),
        "counts": {"agents": count(Agent), "numbers": count(PhoneNumber), "calls": count(CallRecord),
                   "minutes": round(int(_sum(db, CallRecord.duration_seconds, CallRecord.workspace_id == ws.id)) / 60, 1)},
        "finance": {"revenue": _sum(db, RevenueRecord.amount, RevenueRecord.workspace_id == ws.id),
                    "actual_costs": _sum(db, CostRecord.amount, CostRecord.workspace_id == ws.id,
                                         CostRecord.basis.in_(["invoice", "provider_api"])),
                    "estimated_costs": _sum(db, CostRecord.amount, CostRecord.workspace_id == ws.id,
                                            CostRecord.basis == "estimate")},
        "members": [{"name": m.user.full_name, "email": m.user.email, "role": m.role.name} for m in members],
        "audit": [{"action": a.action, "actor": n, "created_at": a.created_at, "details": a.details} for a, n in logs],
    }


class StatusIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


@router.post("/customers/{workspace_id}/suspend")
def suspend(workspace_id: str, body: StatusIn, request: Request, db: Session = Depends(get_db),
            admin: User = Depends(require_super_admin)):
    ws = _ws(db, workspace_id)
    ws.status, ws.suspended_reason = "suspended", body.reason
    audit.record(db, "admin.customer_suspended", actor_id=admin.id, workspace_id=ws.id, target_type="workspace",
                 target_id=ws.id, details={"reason": body.reason}, request=request)
    db.commit()
    return {"status": ws.status}


@router.post("/customers/{workspace_id}/activate")
def activate(workspace_id: str, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_super_admin)):
    ws = _ws(db, workspace_id)
    ws.status, ws.suspended_reason = "active", None
    audit.record(db, "admin.customer_activated", actor_id=admin.id, workspace_id=ws.id, target_type="workspace",
                 target_id=ws.id, request=request)
    db.commit()
    return {"status": ws.status}


class LimitsIn(BaseModel):
    max_agents: int | None = Field(default=None, ge=0, le=10000)
    max_numbers: int | None = Field(default=None, ge=0, le=10000)
    max_users: int | None = Field(default=None, ge=0, le=10000)
    max_concurrent_calls: int | None = Field(default=None, ge=0, le=1000)
    included_minutes: int | None = Field(default=None, ge=0)
    included_ai_minutes: int | None = Field(default=None, ge=0)


@router.put("/customers/{workspace_id}/limits")
def set_limits(workspace_id: str, body: LimitsIn, request: Request, db: Session = Depends(get_db),
               admin: User = Depends(require_super_admin)):
    ws = _ws(db, workspace_id)
    old = ws.custom_limits or {}
    ws.custom_limits = body.model_dump(exclude_none=True)
    audit.record(db, "admin.customer_limits_changed", actor_id=admin.id, workspace_id=ws.id, target_type="workspace",
                 target_id=ws.id, details={"from": old, "to": ws.custom_limits}, request=request)
    db.commit()
    return {"custom_limits": ws.custom_limits, "limits": entitlements.limits(db, ws)}


class AdminSubIn(BaseModel):
    plan_code: str
    billing_cycle: str = Field(pattern="^(monthly|yearly)$")
    discount_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    extra_agents: int = Field(default=0, ge=0, le=1000)


@router.put("/customers/{workspace_id}/subscription")
def set_subscription(workspace_id: str, body: AdminSubIn, request: Request, db: Session = Depends(get_db),
                     admin: User = Depends(require_super_admin)):
    """Admin plan change. Status is not changed to 'active' here: paid status comes only from verified payments
    (or an explicit manual-invoice workflow in the billing phase). A workspace without a subscription gets a trial."""
    ws = _ws(db, workspace_id)
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == body.plan_code))
    if not plan:
        raise NotFound("Plan")
    sub = entitlements.current_subscription(db, ws.id)
    if not sub:
        from datetime import timedelta
        now = utcnow()
        sub = Subscription(workspace_id=ws.id, plan_id=plan.id, status="trialing", trial_ends_at=now + timedelta(days=plan.trial_days),
                           current_period_start=now, current_period_end=now + timedelta(days=plan.trial_days))
        db.add(sub)
    before = {"plan": sub.plan.code if sub.plan_id and sub.plan else None, "discount": str(sub.discount_percent or 0)}
    sub.plan_id, sub.plan_version, sub.billing_cycle = plan.id, plan.version, body.billing_cycle
    sub.discount_percent, sub.extra_agents = body.discount_percent, body.extra_agents
    db.flush()
    audit.record(db, "admin.subscription_changed", actor_id=admin.id, workspace_id=ws.id, target_type="subscription",
                 target_id=sub.id, details={"from": before, "to": body.model_dump(mode="json")}, request=request)
    db.commit()
    db.refresh(sub)
    return sub_out(sub)


# ---- Plans ------------------------------------------------------------------------------------

class PlanIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,39}$")
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    currency: str = Field(default="INR", pattern="^[A-Z]{3}$")
    monthly_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    yearly_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    included_minutes: int = Field(ge=0)
    included_ai_minutes: int = Field(ge=0)
    max_agents: int = Field(ge=0)
    max_numbers: int = Field(ge=0)
    max_users: int = Field(ge=1)
    max_concurrent_calls: int = Field(ge=0)
    overage_per_minute: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    extra_agent_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    trial_days: int = Field(ge=0, le=90)
    is_active: bool = True
    is_public: bool = True
    is_enterprise: bool = False
    features: list[str] = Field(default_factory=list, max_length=20)
    sort_order: int = 0


@router.get("/plans")
def plans(db: Session = Depends(get_db), _: User = Depends(require_super_admin)):
    out = []
    for p in db.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.sort_order)):
        d = plan_out(p)
        d.update(is_active=p.is_active, is_public=p.is_public, sort_order=p.sort_order,
                 subscribers=db.scalar(select(func.count()).select_from(Subscription).where(
                     Subscription.plan_id == p.id, Subscription.status.in_(["trialing", "active", "past_due"]))))
        out.append(d)
    return out


@router.post("/plans", status_code=201)
def create_plan(body: PlanIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_super_admin)):
    if db.scalar(select(SubscriptionPlan.id).where(SubscriptionPlan.code == body.code)):
        raise Conflict("A plan with that code already exists.")
    plan = SubscriptionPlan(**body.model_dump())
    db.add(plan)
    db.flush()
    db.add(SubscriptionPlanVersion(plan_id=plan.id, version=1, snapshot=plan_snapshot(plan), changed_by_id=admin.id))
    audit.record(db, "admin.plan_created", actor_id=admin.id, target_type="plan", target_id=plan.id,
                 details=plan_snapshot(plan), request=request)
    db.commit()
    return plan_out(plan)


@router.put("/plans/{plan_id}")
def update_plan(plan_id: str, body: PlanIn, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_super_admin)):
    plan = db.get(SubscriptionPlan, plan_id)
    if not plan:
        raise NotFound("Plan")
    if body.code != plan.code:
        raise AppError("A plan's code can't be changed.", "validation_error", 422, {"fields": {"code": "Can't be changed"}})
    before = plan_snapshot(plan)
    for k, v in body.model_dump().items():
        setattr(plan, k, v)
    after = plan_snapshot(plan)
    if after != before:
        plan.version += 1
        db.add(SubscriptionPlanVersion(plan_id=plan.id, version=plan.version, snapshot=after, changed_by_id=admin.id))
        audit.record(db, "admin.plan_updated", actor_id=admin.id, target_type="plan", target_id=plan.id,
                     details={"version": plan.version, "changes": {k: [before[k], after[k]] for k in after if before[k] != after[k]}},
                     request=request)
    db.commit()
    return plan_out(plan)


@router.get("/plans/{plan_id}/versions")
def plan_versions(plan_id: str, db: Session = Depends(get_db), _: User = Depends(require_super_admin)):
    rows = db.scalars(select(SubscriptionPlanVersion).where(SubscriptionPlanVersion.plan_id == plan_id)
                      .order_by(SubscriptionPlanVersion.version.desc())).all()
    return [{"version": v.version, "snapshot": v.snapshot, "created_at": v.created_at} for v in rows]


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: str, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_super_admin)):
    plan = db.get(SubscriptionPlan, plan_id)
    if not plan:
        raise NotFound("Plan")
    if db.scalar(select(func.count()).select_from(Subscription).where(Subscription.plan_id == plan.id)):
        raise Conflict("This plan has (or had) subscribers, so it can't be deleted. Disable it instead.")
    audit.record(db, "admin.plan_deleted", actor_id=admin.id, target_type="plan", target_id=plan.id,
                 details=plan_snapshot(plan), request=request)
    db.delete(plan)
    db.commit()
    return {"message": "Plan deleted."}


# ---- Platform -------------------------------------------------------------------------------

@router.get("/audit-logs")
def all_audit(db: Session = Depends(get_db), _: User = Depends(require_super_admin), limit: int = Query(100, le=500),
              action: str | None = None, workspace_id: str | None = None):
    q = (select(AuditLog, User.email, Workspace.name).outerjoin(User, User.id == AuditLog.actor_user_id)
         .outerjoin(Workspace, Workspace.id == AuditLog.workspace_id).order_by(AuditLog.created_at.desc()).limit(limit))
    if action:
        q = q.where(AuditLog.action.startswith(action))
    if workspace_id:
        q = q.where(AuditLog.workspace_id == workspace_id)
    return [{"id": a.id, "action": a.action, "actor": email, "workspace": wname, "target_type": a.target_type,
             "target_id": a.target_id, "details": a.details, "ip_address": a.ip_address, "created_at": a.created_at,
             "correlation_id": a.correlation_id} for a, email, wname in db.execute(q).all()]


SETTING_DEFAULTS = {
    "branding": {"brand_name": "Auralink", "support_email": "support@auralink.local", "primary_color": "#4f46e5"},
    "localization": {"currency": "INR", "timezone": "Asia/Kolkata", "language": "en"},
    "billing": {"default_plan": "starter", "trial_days": 14, "gst_percent": 18},
    "security": {"password_min_length": 10, "session_days": settings.refresh_token_days, "require_email_verification": False},
    "maintenance": {"enabled": False, "message": ""},
    "notifications": {"admin_alert_emails": []},
}


def _get_setting(db: Session, key: str) -> dict:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return {**SETTING_DEFAULTS[key], **(row.value if row else {})}


@router.get("/settings")
def get_settings_(db: Session = Depends(get_db), _: User = Depends(require_super_admin)):
    return {k: _get_setting(db, k) for k in SETTING_DEFAULTS}


@router.put("/settings/{key}")
def put_setting(key: str, body: dict, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_super_admin)):
    if key not in SETTING_DEFAULTS:
        raise NotFound("Setting")
    allowed = SETTING_DEFAULTS[key]
    unknown = set(body) - set(allowed)
    if unknown:
        raise AppError(f"Unknown fields: {', '.join(sorted(unknown))}", "validation_error", 422)
    for k, v in body.items():
        if type(v) is not type(allowed[k]) and not (isinstance(allowed[k], (int, float)) and isinstance(v, (int, float))):
            raise AppError(f"{k} has the wrong type.", "validation_error", 422, {"fields": {k: "Wrong type"}})
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    before = _get_setting(db, key)
    if not row:
        row = SystemSetting(key=key, value={})
        db.add(row)
    row.value = {**(row.value or {}), **body}
    row.updated_by_id = admin.id
    audit.record(db, "admin.setting_changed", actor_id=admin.id, target_type="setting", target_id=None,
                 details={"key": key, "from": before, "to": {**before, **body}}, request=request)
    db.commit()
    return _get_setting(db, key)


@router.get("/integrations")
def integrations(_: User = Depends(require_super_admin)):
    voice = {"name": "Voice AI engine", "configured": voice_ai.configured(), "status": "not_configured", "message": None}
    if voice["configured"]:
        try:
            acct = voice_ai.account()
            voice.update(status="connected", message=f"Service level: {acct.get('tier') or 'unknown'}")
        except ProviderError as e:
            voice.update(status="error", message=friendly(e))
    from app.integrations.payments import payments_enabled
    return {
        "voice_ai": voice,
        "telephony": {"name": "Telephony network", "configured": True, "status": "per_customer",
                      "message": "Each customer connects their own business phone account.",
                      "callbacks_enabled": bool(settings.telephony_webhook_token and settings.public_api_url.startswith("https://"))},
        "payments": {"name": "Payment gateway", "configured": payments_enabled(),
                     "status": "configured" if payments_enabled() else "not_configured"},
        "email": {"name": "Email delivery", "configured": settings.email_backend == "smtp",
                  "status": settings.email_backend},
        "capabilities": capabilities.registry(),
    }


@router.get("/webhooks")
def webhook_events(db: Session = Depends(get_db), _: User = Depends(require_super_admin), status: str | None = None):
    q = select(WebhookEvent).order_by(WebhookEvent.created_at.desc()).limit(100)
    if status:
        q = q.where(WebhookEvent.status == status)
    source_label = {"telephony": "Telephony network", "voice_ai": "Voice AI engine", "payments": "Payment gateway"}
    return [{"id": e.id, "source": source_label.get(e.source, e.source), "event_type": e.event_type, "status": e.status,
             "attempts": e.attempts, "last_error": e.last_error, "created_at": e.created_at,
             "processed_at": e.processed_at} for e in db.scalars(q)]


@router.post("/webhooks/{event_id}/replay")
def replay(event_id: str, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_super_admin)):
    ev = db.get(WebhookEvent, event_id)
    if not ev:
        raise NotFound("Event")
    ev.status, ev.attempts = "failed", 0
    audit.record(db, "admin.webhook_replayed", actor_id=admin.id, target_type="webhook_event", target_id=ev.id, request=request)
    db.commit()
    from app.workers.tasks import process_webhook_event
    process_webhook_event.delay(ev.id)
    db.refresh(ev)
    return {"status": ev.status}


class RefundIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str | None = Field(default=None, max_length=200)


@router.post("/payments/{payment_id}/refund")
def issue_refund(payment_id: str, body: RefundIn, request: Request, db: Session = Depends(get_db),
                 admin: User = Depends(require_super_admin)):
    payment = db.get(Payment, payment_id)
    if not payment:
        raise NotFound("Payment")
    from app.core.tenancy import bind_workspace
    bind_workspace(db, payment.workspace_id)
    if payment.status not in {"captured", "refunded"} or not payment.gateway_payment_ref:
        raise Conflict("Only a captured online payment can be refunded.")
    gross = payment.amount + (payment.tax_amount or D0)
    refunded = db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.payment_id == payment.id, Refund.status.in_(["pending", "processed"]))) or D0
    if body.amount > gross - refunded:
        raise AppError("The refund amount is higher than the remaining refundable balance.", "refund_too_large", 422)
    try:
        remote = payment_api.create_refund(payment.gateway_payment_ref, amount=body.amount,
                                           receipt=f"rf-{secrets.token_hex(8)}", reason=body.reason)
    except ProviderError as e:
        raise to_app_error(e)
    refund = Refund(payment_id=payment.id, amount=body.amount, currency=payment.currency, status="pending",
                    reason=body.reason, gateway_refund_ref=remote.get("id"))
    db.add(refund)
    db.flush()
    db.add(FinancialTransaction(workspace_id=payment.workspace_id, kind="refund_requested", direction="debit",
                                amount=body.amount, currency=payment.currency, reference_type="refund_request",
                                reference_id=refund.id, occurred_at=utcnow()))
    audit.record(db, "admin.payment_refund_requested", actor_id=admin.id, workspace_id=payment.workspace_id,
                 target_type="payment", target_id=payment.id, details={"amount": str(body.amount)}, request=request)
    db.commit()
    return {"status": refund.status, "amount": refund.amount, "currency": refund.currency}


@router.get("/payments")
def admin_payments(db: Session = Depends(get_db), _: User = Depends(require_super_admin), include_demo: bool = False):
    stmt = select(Payment).order_by(Payment.created_at.desc()).limit(200)
    if not include_demo:
        stmt = stmt.join(Workspace, Workspace.id == Payment.workspace_id).where(Workspace.is_demo.is_(False))
    rows = db.scalars(stmt).all()
    out = []
    for payment in rows:
        workspace = db.get(Workspace, payment.workspace_id)
        out.append({"id": payment.id, "workspace": workspace.name if workspace else "Platform",
                    "amount": payment.amount, "tax_amount": payment.tax_amount, "currency": payment.currency,
                    "status": payment.status, "method": payment.method, "paid_at": payment.paid_at,
                    "created_at": payment.created_at})
    return out


def _finance_by_currency(db: Session, include_demo: bool) -> list[dict]:
    revenue_filter = [] if include_demo else [RevenueRecord.is_demo.is_(False)]
    cost_filter = [] if include_demo else [CostRecord.is_demo.is_(False)]
    revenues = db.execute(select(RevenueRecord.currency, func.coalesce(func.sum(RevenueRecord.amount), 0))
                          .where(*revenue_filter).group_by(RevenueRecord.currency)).all()
    costs = db.execute(select(CostRecord.currency, CostRecord.basis, func.coalesce(func.sum(CostRecord.amount), 0))
                       .where(*cost_filter).group_by(CostRecord.currency, CostRecord.basis)).all()
    out = {}
    for currency, amount in revenues:
        out.setdefault(currency, {"currency": currency, "recognized_revenue": D0, "actual_costs": D0, "estimated_costs": D0})
        out[currency]["recognized_revenue"] = amount
    for currency, basis, amount in costs:
        out.setdefault(currency, {"currency": currency, "recognized_revenue": D0, "actual_costs": D0, "estimated_costs": D0})
        if basis == "estimate":
            # Once an invoice reconciles a period, the estimate stays available in records but leaves the estimate total.
            amount = db.scalar(select(func.coalesce(func.sum(CostRecord.amount), 0)).where(
                CostRecord.currency == currency, CostRecord.basis == "estimate", CostRecord.reconciled_at.is_(None),
                *(cost_filter))) or D0
            out[currency]["estimated_costs"] = amount
        else:
            out[currency]["actual_costs"] += amount
    rows = list(out.values())
    for row in rows:
        row["gross_profit"] = row["recognized_revenue"] - row["actual_costs"]
    return sorted(rows, key=lambda x: x["currency"])


@router.get("/finance")
def finance_overview(db: Session = Depends(get_db), _: User = Depends(require_super_admin), include_demo: bool = False):
    invoices = db.scalars(select(ProviderInvoice).order_by(ProviderInvoice.created_at.desc()).limit(100)).all()
    rows = _finance_by_currency(db, include_demo)
    return {"by_currency": rows, "provider_invoices": [
        {"id": row.id, "service": {"telephony": "Phone system", "voice_ai": "Voice service",
            "payments": "Payment processing"}.get(row.service, "Other"), "invoice_number": row.invoice_number,
         "period_start": row.period_start, "period_end": row.period_end, "amount": row.amount,
         "tax_amount": row.tax_amount, "currency": row.currency, "reconciled_at": row.reconciled_at,
         "has_file": bool(row.file_ref)} for row in invoices]}


@router.get("/finance/export.csv")
def finance_export(db: Session = Depends(get_db), _: User = Depends(require_super_admin), include_demo: bool = False):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", "record_type", "workspace", "category", "basis", "amount", "tax_amount", "currency", "description"])
    revenues = select(RevenueRecord).order_by(RevenueRecord.recognized_on)
    costs = select(CostRecord).order_by(CostRecord.incurred_on)
    if not include_demo:
        revenues = revenues.where(RevenueRecord.is_demo.is_(False))
        costs = costs.where(CostRecord.is_demo.is_(False))
    for row in db.scalars(revenues):
        workspace = db.get(Workspace, row.workspace_id) if row.workspace_id else None
        writer.writerow([row.recognized_on, "revenue", workspace.name if workspace else "Platform", row.category,
                         "recognized", row.amount, row.tax_amount, row.currency, row.description or ""])
    for row in db.scalars(costs):
        workspace = db.get(Workspace, row.workspace_id) if row.workspace_id else None
        writer.writerow([row.incurred_on, "cost", workspace.name if workspace else "Platform", row.category,
                         row.basis, row.amount, row.tax_amount, row.currency, row.notes or ""])
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=auralink-finance.csv"})


@router.post("/finance/provider-invoices", status_code=201)
def upload_provider_invoice(service: str = Form(), invoice_number: str = Form(min_length=2, max_length=80),
                            period_start: date = Form(), period_end: date = Form(), amount: Decimal = Form(gt=0),
                            tax_amount: Decimal = Form(default=D0, ge=0), currency: str = Form(default="INR", pattern="^[A-Z]{3}$"),
                            file: UploadFile = File(), db: Session = Depends(get_db),
                            admin: User = Depends(require_super_admin)):
    mapping = {"phone_system": "telephony", "voice_service": "voice_ai", "payment_processing": "payments", "other": "other"}
    if service not in mapping:
        raise AppError("Choose a supported invoice service.", "validation_error", 422, {"fields": {"service": "Choose a service."}})
    if period_end < period_start:
        raise AppError("Invoice end date must be after its start date.", "validation_error", 422,
                       {"fields": {"period_end": "Choose a valid invoice period."}})
    if db.scalar(select(ProviderInvoice.id).where(ProviderInvoice.service == mapping[service],
                                                   ProviderInvoice.invoice_number == invoice_number)):
        raise Conflict("That invoice number has already been uploaded.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".csv", ".xlsx"}:
        raise AppError("Upload an invoice as a PDF, CSV, or Excel file.", "validation_error", 422,
                       {"fields": {"file": "Use PDF, CSV, or Excel."}})
    content = file.file.read(settings.upload_max_bytes + 1)
    if not content or len(content) > settings.upload_max_bytes:
        raise AppError("The invoice file is empty or too large.", "validation_error", 422,
                       {"fields": {"file": "Use a non-empty file up to 20 MB."}})
    folder = (Path(settings.storage_dir) / "provider-invoices").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{secrets.token_hex(16)}{suffix}"
    destination = folder / filename
    destination.write_bytes(content)
    try:
        row = finance_svc.add_provider_invoice(db, service=mapping[service], invoice_number=invoice_number,
            period_start=period_start, period_end=period_end, amount=amount, tax_amount=tax_amount, currency=currency,
            file_ref=f"provider-invoices/{filename}", uploaded_by_id=admin.id)
        db.commit()
    except Exception:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    return {"id": row.id, "invoice_number": row.invoice_number, "reconciled_at": row.reconciled_at}


@router.get("/finance/provider-invoices/{invoice_id}/file")
def provider_invoice_file(invoice_id: str, db: Session = Depends(get_db), _: User = Depends(require_super_admin)):
    row = db.get(ProviderInvoice, invoice_id)
    if not row or not row.file_ref:
        raise NotFound("Provider invoice file")
    root = (Path(settings.storage_dir) / "provider-invoices").resolve()
    path = (Path(settings.storage_dir) / row.file_ref).resolve()
    if root not in path.parents or not path.is_file():
        raise NotFound("Provider invoice file")
    return FileResponse(path, filename=f"invoice-{row.invoice_number}{path.suffix}")
