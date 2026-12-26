"""Business analytics and opt-in email report settings."""
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError
from app.models import Agent, EmailReportSetting
from app.services import audit, reports

router = APIRouter(tags=["reports"])


class ReportSettingsIn(BaseModel):
    recipients: list[EmailStr] = Field(default_factory=list, max_length=10)
    enabled: bool = False
    per_call: bool = False
    daily: bool = True
    weekly: bool = False
    agent_ids: list[str] = Field(default_factory=list, max_length=100)


@router.get("/reports/settings")
def report_settings(ctx: WorkspaceContext = Depends(require_permission("reports.view"))):
    row = ctx.db.scalar(select(EmailReportSetting).where(EmailReportSetting.workspace_id == ctx.workspace_id))
    agents = ctx.db.scalars(select(Agent).order_by(Agent.name)).all()
    return {"recipients": row.recipients if row else [], "enabled": bool(row and row.enabled),
            "per_call": bool(row and row.per_call), "daily": row.daily if row else True,
            "weekly": bool(row and row.weekly), "agents": [{"id": a.id, "name": a.name,
                                                              "send_email_report": a.send_email_report} for a in agents]}


@router.put("/reports/settings")
def update_report_settings(body: ReportSettingsIn, request: Request,
                           ctx: WorkspaceContext = Depends(require_permission("reports.manage"))):
    recipients = [str(x).lower() for x in body.recipients]
    if body.enabled and (not recipients or not (body.per_call or body.daily or body.weekly)):
        raise AppError("Add a recipient and choose at least one report schedule.", "validation_error", 422)
    existing_agents = set(ctx.db.scalars(select(Agent.id).where(Agent.id.in_(body.agent_ids)))) if body.agent_ids else set()
    if existing_agents != set(body.agent_ids):
        raise AppError("One or more selected agents couldn't be found.", "not_found", 404)
    row = ctx.db.scalar(select(EmailReportSetting).where(EmailReportSetting.workspace_id == ctx.workspace_id))
    if not row:
        row = EmailReportSetting()
        ctx.db.add(row)
    row.recipients, row.enabled, row.per_call, row.daily, row.weekly = recipients, body.enabled, body.per_call, body.daily, body.weekly
    for agent in ctx.db.scalars(select(Agent)):
        agent.send_email_report = agent.id in set(body.agent_ids)
    audit.record(ctx.db, "reports.settings_updated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="email_reports", target_id=row.id,
                 details={"enabled": row.enabled, "per_call": row.per_call, "daily": row.daily, "weekly": row.weekly}, request=request)
    ctx.db.commit()
    return report_settings(ctx)


@router.get("/reports/analytics")
def analytics(start: date | None = None, end: date | None = None,
              ctx: WorkspaceContext = Depends(require_permission("reports.view"))):
    today = datetime.now(timezone.utc).date()
    end_day = end or today
    start_day = start or (end_day - timedelta(days=29))
    if start_day > end_day or (end_day - start_day).days > 366:
        raise AppError("Choose a date range of up to one year.", "validation_error", 422)
    data = reports.analytics(ctx.db, ctx.workspace_id,
                             datetime.combine(start_day, time.min, timezone.utc),
                             datetime.combine(end_day + timedelta(days=1), time.min, timezone.utc))
    return data
