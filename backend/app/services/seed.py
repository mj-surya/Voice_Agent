"""Idempotent reference data: roles, permissions, default plans."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS, ROLES
from app.models import Permission, Role, SubscriptionPlan, SubscriptionPlanVersion

DEFAULT_PLANS = [
    dict(code="starter", name="Starter", description="For small businesses getting started with AI calling.",
         monthly_price=Decimal("2999"), yearly_price=Decimal("29990"), included_minutes=500, included_ai_minutes=500,
         max_agents=1, max_numbers=1, max_users=2, max_concurrent_calls=2, overage_per_minute=Decimal("6"),
         extra_agent_price=Decimal("999"), trial_days=14, sort_order=1,
         features=["1 AI agent", "1 business number", "500 calling minutes", "Call transcripts & summaries"]),
    dict(code="growth", name="Growth", description="For growing teams running inbound and outbound calling.",
         monthly_price=Decimal("9999"), yearly_price=Decimal("99990"), included_minutes=2500, included_ai_minutes=2500,
         max_agents=5, max_numbers=3, max_users=10, max_concurrent_calls=5, overage_per_minute=Decimal("5"),
         extra_agent_price=Decimal("799"), trial_days=14, sort_order=2,
         features=["5 AI agents", "3 business numbers", "2,500 calling minutes", "Campaigns & CRM", "Email reports"]),
    dict(code="scale", name="Scale", description="For high-volume operations with advanced needs.",
         monthly_price=Decimal("24999"), yearly_price=Decimal("249990"), included_minutes=8000, included_ai_minutes=8000,
         max_agents=20, max_numbers=10, max_users=50, max_concurrent_calls=20, overage_per_minute=Decimal("4"),
         extra_agent_price=Decimal("599"), trial_days=14, sort_order=3,
         features=["20 AI agents", "10 business numbers", "8,000 calling minutes", "Priority support", "Advanced analytics"]),
]


def plan_snapshot(p: SubscriptionPlan) -> dict:
    fields = ["code", "name", "currency", "monthly_price", "yearly_price", "included_minutes", "included_ai_minutes",
              "max_agents", "max_numbers", "max_users", "max_concurrent_calls", "overage_per_minute",
              "extra_agent_price", "trial_days", "is_active", "is_public", "is_enterprise", "features"]
    return {f: (str(getattr(p, f)) if isinstance(getattr(p, f), Decimal) else getattr(p, f)) for f in fields}


def seed_reference_data(db: Session) -> None:
    perms = {p.key: p for p in db.scalars(select(Permission))}
    for key, desc in PERMISSIONS.items():
        if key not in perms:
            perms[key] = Permission(key=key, description=desc)
            db.add(perms[key])
    db.flush()
    for key, spec in ROLES.items():
        role = db.scalar(select(Role).where(Role.key == key))
        if not role:
            role = Role(key=key, name=spec["name"], description=spec["description"], rank=spec["rank"])
            db.add(role)
        role.permissions = [perms[p] for p in sorted(spec["permissions"])]
    if not db.scalar(select(SubscriptionPlan.id).limit(1)):
        for spec in DEFAULT_PLANS:
            plan = SubscriptionPlan(**spec)
            db.add(plan)
            db.flush()
            db.add(SubscriptionPlanVersion(plan_id=plan.id, version=1, snapshot=plan_snapshot(plan)))
    db.commit()
