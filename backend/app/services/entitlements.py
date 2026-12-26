"""Plan limits for a workspace (plan + admin custom overrides) and current usage against them."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, LimitReached
from app.models import Agent, PhoneNumber, Subscription, Workspace, WorkspaceInvitation, WorkspaceMember

LIMIT_KEYS = ("max_agents", "max_numbers", "max_users", "max_concurrent_calls", "included_minutes", "included_ai_minutes")
NO_PLAN = {"max_agents": 1, "max_numbers": 0, "max_users": 1, "max_concurrent_calls": 0,
           "included_minutes": 0, "included_ai_minutes": 0}


def current_subscription(db: Session, workspace_id: str) -> Subscription | None:
    return db.scalar(select(Subscription).where(Subscription.workspace_id == workspace_id,
                                                Subscription.status.in_(["trialing", "active", "past_due"]))
                     .order_by(Subscription.created_at.desc()))


def limits(db: Session, ws: Workspace) -> dict:
    sub = current_subscription(db, ws.id)
    base = {k: getattr(sub.plan, k) for k in LIMIT_KEYS} if sub else dict(NO_PLAN)
    if sub:
        base["max_agents"] += sub.extra_agents
    base.update({k: v for k, v in (ws.custom_limits or {}).items() if k in LIMIT_KEYS})
    return base


def usage(db: Session, ws: Workspace) -> dict:
    count = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(m.workspace_id == ws.id, *w)) or 0
    return {
        "agents": count(Agent),
        "numbers": count(PhoneNumber, PhoneNumber.status != "released"),
        "users": count(WorkspaceMember, WorkspaceMember.status == "active")
                 + count(WorkspaceInvitation, WorkspaceInvitation.accepted_at.is_(None), WorkspaceInvitation.revoked_at.is_(None)),
    }


def ensure_capacity(db: Session, ws: Workspace, resource: str) -> None:
    sub = current_subscription(db, ws.id)
    if sub and sub.status == "past_due":
        raise AppError("Your subscription needs a payment update before you can make changes. Open billing to continue.",
                       "payment_past_due", 402)
    lim, use = limits(db, ws), usage(db, ws)
    key = {"agents": "max_agents", "numbers": "max_numbers", "users": "max_users"}[resource]
    if use[resource] >= lim[key]:
        raise LimitReached(f"Your plan allows {lim[key]} {resource}. Upgrade your plan or contact us to add more.")
