"""Opt-in email reports and real-data performance summaries."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.core.tenancy import bind_workspace
from app.models import (Agent, CallRecord, CallSummary, Conversation, EmailReportDelivery,
                        EmailReportSetting, User, Workspace)
from app.services.email import send_email


def _period(db: Session, workspace_id: str, start: datetime, end: datetime) -> dict:
    calls = db.scalars(select(CallRecord).where(CallRecord.workspace_id == workspace_id,
                                                CallRecord.started_at >= start, CallRecord.started_at < end,
                                                CallRecord.is_demo.is_(False))).all()
    agent_rows: dict[str, dict] = {}
    for call in calls:
        key = call.agent_id or "unassigned"
        row = agent_rows.setdefault(key, {"agent_id": call.agent_id, "calls": 0, "completed": 0,
                                          "minutes": 0.0, "failed": 0, "converted": 0})
        row["calls"] += 1
        row["completed"] += call.status == "completed"
        row["failed"] += call.status in {"failed", "busy", "no_answer", "cancelled"}
        row["minutes"] += (call.duration_seconds or 0) / 60
    summaries = db.execute(select(Conversation.agent_id, Conversation.outcome).where(
        Conversation.workspace_id == workspace_id, Conversation.started_at >= start,
        Conversation.started_at < end, Conversation.is_demo.is_(False))).all()
    conversions = 0
    outcomes: dict[str, int] = {}
    for agent_id, outcome in summaries:
        value = (outcome or "unknown").strip().lower()
        outcomes[value] = outcomes.get(value, 0) + 1
        if value in {"converted", "qualified", "successful", "sale", "appointment_booked"}:
            conversions += 1
        if agent_id in agent_rows:
            agent_rows[agent_id]["converted"] += value in {"converted", "qualified", "successful", "sale", "appointment_booked"}
    return {"calls": len(calls), "completed": sum(c.status == "completed" for c in calls),
            "failed": sum(c.status in {"failed", "busy", "no_answer", "cancelled"} for c in calls),
            "minutes": round(sum((c.duration_seconds or 0) for c in calls) / 60, 1),
            "conversions": conversions, "outcomes": outcomes, "agents": list(agent_rows.values())}


def _agent_names(db: Session, rows: list[dict]) -> None:
    ids = [r["agent_id"] for r in rows if r["agent_id"]]
    names = {a.id: a.name for a in db.scalars(select(Agent).where(Agent.id.in_(ids)))} if ids else {}
    for row in rows:
        row["agent_name"] = names.get(row["agent_id"], "Unassigned")
        row["minutes"] = round(row["minutes"], 1)


def analytics(db: Session, workspace_id: str, start: datetime, end: datetime) -> dict:
    data = _period(db, workspace_id, start, end)
    _agent_names(db, data["agents"])
    data["answer_rate"] = round(data["completed"] / data["calls"], 4) if data["calls"] else 0
    data["conversion_rate"] = round(data["conversions"] / data["completed"], 4) if data["completed"] else 0
    data["start"], data["end"] = start, end
    return data


def send_post_call(db: Session, conversation: Conversation) -> int:
    setting = db.scalar(select(EmailReportSetting).where(EmailReportSetting.workspace_id == conversation.workspace_id))
    agent = db.get(Agent, conversation.agent_id) if conversation.agent_id else None
    if not setting or not setting.enabled or not setting.per_call or not agent or not agent.send_email_report:
        return 0
    recipients = [r for r in (setting.recipients or []) if isinstance(r, str)]
    if not recipients:
        workspace = db.get(Workspace, conversation.workspace_id)
        owner = db.get(User, workspace.owner_id) if workspace else None
        recipients = [owner.email] if owner else []
    rec = db.get(CallRecord, conversation.call_record_id) if conversation.call_record_id else None
    summary = db.scalar(select(CallSummary).where(CallSummary.conversation_id == conversation.id))
    sent = 0
    for recipient in recipients:
        previous = db.scalar(select(EmailReportDelivery.id).where(
            EmailReportDelivery.conversation_id == conversation.id, EmailReportDelivery.recipient == recipient,
            EmailReportDelivery.sent_at.is_not(None)))
        if previous:
            continue
        send_email(recipient, f"Call report: {agent.name}",
                   "\n".join([f"Agent: {agent.name}", f"Outcome: {conversation.outcome or 'Not classified'}",
                              f"Duration: {conversation.duration_seconds or 0} seconds",
                              f"Phone: {(rec.to_number if rec else '')}",
                              "", "Summary:", (summary.summary if summary and summary.summary else "No summary was recorded.")]))
        delivery = db.scalar(select(EmailReportDelivery).where(
            EmailReportDelivery.conversation_id == conversation.id, EmailReportDelivery.recipient == recipient))
        if not delivery:
            delivery = EmailReportDelivery(conversation_id=conversation.id, recipient=recipient)
            db.add(delivery)
        delivery.sent_at = utcnow()
        db.commit()
        sent += 1
    return sent


def send_periodic(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    total = 0
    settings = db.scalars(select(EmailReportSetting).where(EmailReportSetting.enabled.is_(True),
                                                           (EmailReportSetting.daily.is_(True) | EmailReportSetting.weekly.is_(True)))
                          .execution_options(skip_tenant_filter=True)).all()
    for setting in settings:
        workspace = db.get(Workspace, setting.workspace_id)
        if not workspace:
            continue
        bind_workspace(db, workspace.id)
        zone = ZoneInfo(workspace.timezone or "Asia/Kolkata")
        local_now = now.astimezone(zone)
        daily_due = setting.daily and (setting.last_daily_sent_at is None or setting.last_daily_sent_at.astimezone(zone).date() < local_now.date())
        weekly_due = setting.weekly and local_now.weekday() == 0 and (
            setting.last_weekly_sent_at is None or setting.last_weekly_sent_at.astimezone(zone).date() < local_now.date())
        if not daily_due and not weekly_due:
            continue
        recipients = [r for r in (setting.recipients or []) if isinstance(r, str)]
        if not recipients:
            owner = db.get(User, workspace.owner_id)
            recipients = [owner.email] if owner else []
        if daily_due:
            start_local = (local_now.date() - timedelta(days=1))
            start = datetime.combine(start_local, datetime.min.time(), zone).astimezone(timezone.utc)
            end = datetime.combine(local_now.date(), datetime.min.time(), zone).astimezone(timezone.utc)
            data = _period(db, workspace.id, start, end)
            subject, label = "Daily call summary", "Yesterday"
        else:
            start_local = local_now.date() - timedelta(days=7)
            start = datetime.combine(start_local, datetime.min.time(), zone).astimezone(timezone.utc)
            end = datetime.combine(local_now.date(), datetime.min.time(), zone).astimezone(timezone.utc)
            data = _period(db, workspace.id, start, end)
            subject, label = "Weekly call summary", "Last 7 days"
        body = f"{label}: {data['calls']} calls, {data['completed']} completed, {data['minutes']:.1f} minutes, {data['conversions']} conversions."
        for recipient in recipients:
            send_email(recipient, subject, body)
            total += 1
        if daily_due:
            setting.last_daily_sent_at = now
        if weekly_due:
            setting.last_weekly_sent_at = now
        db.commit()
    return total
