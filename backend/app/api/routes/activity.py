from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select

from app.api.deps import WorkspaceContext, require_permission
from app.models import Agent, AuditLog, CallRecord, Campaign, Conversation, PhoneNumber, User
from app.services import entitlements

router = APIRouter(tags=["dashboard"])


@router.get("/audit-logs")
def audit_logs(ctx: WorkspaceContext = Depends(require_permission("audit.view")),
               limit: int = Query(50, ge=1, le=200), before: datetime | None = None, action: str | None = None):
    q = (select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
         .where(AuditLog.workspace_id == ctx.workspace_id).order_by(AuditLog.created_at.desc()).limit(limit))
    if before:
        q = q.where(AuditLog.created_at < before)
    if action:
        q = q.where(AuditLog.action.startswith(action))
    return [{"id": a.id, "action": a.action, "actor": name, "target_type": a.target_type, "target_id": a.target_id,
             "details": a.details, "ip_address": a.ip_address, "created_at": a.created_at}
            for a, name in ctx.db.execute(q).all()]


@router.get("/dashboard/summary")
def summary(ctx: WorkspaceContext = Depends(require_permission("reports.view")),
            start: date | None = None, end: date | None = None):
    """All figures come from this workspace's own records. Demo rows are counted separately and flagged."""
    end = end or date.today()
    start = start or end - timedelta(days=29)
    t0 = datetime.combine(start, time.min, tzinfo=timezone.utc)
    t1 = datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc)
    db = ctx.db
    calls = select(CallRecord).where(CallRecord.started_at >= t0, CallRecord.started_at < t1).subquery()
    agg = db.execute(select(
        func.count(calls.c.id),
        func.sum(case((calls.c.status == "completed", 1), else_=0)),
        func.sum(case((calls.c.status.in_(["failed", "busy", "cancelled"]), 1), else_=0)),
        func.sum(case((calls.c.answered_at.is_not(None), 1), else_=0)),
        func.sum(case((calls.c.status == "no_answer", 1), else_=0)),
        func.sum(case((calls.c.direction == "inbound", 1), else_=0)),
        func.coalesce(func.sum(calls.c.duration_seconds), 0),
        func.sum(case((calls.c.is_demo.is_(True), 1), else_=0)),
    )).one()
    day = func.date(calls.c.started_at)
    daily = db.execute(select(day, func.count(calls.c.id),
                              func.sum(case((calls.c.answered_at.is_not(None), 1), else_=0)),
                              func.sum(case((calls.c.status.in_(["failed", "busy", "no_answer", "cancelled"]), 1), else_=0)),
                              func.sum(case((calls.c.direction == "inbound", 1), else_=0)),
                              func.coalesce(func.sum(calls.c.duration_seconds), 0))
                       .group_by(day).order_by(day)).all()
    by_day = {str(r[0]): r for r in daily}
    series = []
    d = start
    while d <= end:
        r = by_day.get(d.isoformat())
        series.append({"date": d.isoformat(), "calls": r[1] if r else 0, "answered": int(r[2] or 0) if r else 0,
                       "failed": int(r[3] or 0) if r else 0, "inbound": int(r[4] or 0) if r else 0,
                       "outbound": (r[1] - int(r[4] or 0)) if r else 0,
                       "minutes": round((r[5] or 0) / 60, 1) if r else 0})
        d += timedelta(days=1)
    recent = db.execute(select(Conversation, Agent.name).outerjoin(Agent, Agent.id == Conversation.agent_id)
                        .order_by(Conversation.started_at.desc()).limit(6)).all()
    upcoming = db.scalars(select(Campaign).where(Campaign.status == "scheduled").order_by(Campaign.schedule_at).limit(5)).all()
    activity = db.execute(select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
                          .where(AuditLog.workspace_id == ctx.workspace_id)
                          .order_by(AuditLog.created_at.desc()).limit(8)).all()
    total_seconds = int(agg[6] or 0)
    lim = entitlements.limits(db, ctx.workspace)
    used_minutes = round(total_seconds / 60, 1)
    sub = entitlements.current_subscription(db, ctx.workspace_id)
    alerts = []
    if lim["included_minutes"] and used_minutes >= 0.8 * lim["included_minutes"]:
        alerts.append({"level": "warning", "message": f"You've used {used_minutes:.0f} of {lim['included_minutes']} included minutes."})
    if sub is None:
        alerts.append({"level": "info", "message": "Choose a plan to unlock calling."})
    return {
        "range": {"start": start, "end": end},
        "counts": {
            "agents": db.scalar(select(func.count()).select_from(Agent)) or 0,
            "active_agents": db.scalar(select(func.count()).select_from(Agent).where(Agent.status == "active")) or 0,
            "numbers": db.scalar(select(func.count()).select_from(PhoneNumber).where(PhoneNumber.status == "active")) or 0,
            "calls": agg[0] or 0, "successful": int(agg[1] or 0), "failed": int(agg[2] or 0),
            "answered": int(agg[3] or 0), "missed": int(agg[4] or 0), "inbound": int(agg[5] or 0),
            "outbound": (agg[0] or 0) - int(agg[5] or 0), "minutes": used_minutes,
        },
        "includes_demo_data": bool(agg[7]),
        "limits": lim,
        "subscription": {"plan": sub.plan.name, "status": sub.status, "period_end": sub.current_period_end} if sub else None,
        "series": series,
        "recent_conversations": [{"id": c.id, "agent": name, "started_at": c.started_at, "duration_seconds": c.duration_seconds,
                                  "outcome": c.outcome, "is_demo": c.is_demo} for c, name in recent],
        "upcoming_campaigns": [{"id": c.id, "name": c.name, "schedule_at": c.schedule_at} for c in upcoming],
        "recent_activity": [{"action": a.action, "actor": n, "created_at": a.created_at} for a, n in activity],
        "alerts": alerts,
    }
