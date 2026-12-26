"""One-at-a-time campaign dispatch with a fresh consent and suppression check for each dial."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.voice_ai import phone as voice_phone
from app.models import (Agent, CallRecord, Campaign, CampaignContact, Contact, Conversation, PhoneNumber,
                        SuppressionEntry, Workspace)
from app.services import entitlements
from app.services.calls import LIVE, ensure_call_capacity


def _local_time(campaign: Campaign, now: datetime) -> time | None:
    try:
        return now.astimezone(ZoneInfo(campaign.timezone)).time().replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        return None


def _eligible_window(campaign: Campaign, now: datetime) -> bool:
    local = _local_time(campaign, now)
    if local is None:
        return False
    start = time.fromisoformat(campaign.window_start)
    end = time.fromisoformat(campaign.window_end)
    return start <= local < end


def finalize_campaign_attempt(db: Session, rec: CallRecord) -> None:
    if not rec.campaign_id or not rec.contact_id:
        return
    row = db.scalar(select(CampaignContact).where(CampaignContact.campaign_id == rec.campaign_id,
                                                  CampaignContact.contact_id == rec.contact_id))
    if not row or row.status not in {"calling", "in_progress"}:
        return
    campaign = db.get(Campaign, rec.campaign_id)
    if not campaign:
        return
    row.outcome = rec.status
    if rec.status == "completed":
        row.status = "completed"
    elif rec.status in {"busy", "no_answer"} and row.attempts < campaign.max_attempts and campaign.status not in {"cancelled", "paused"}:
        row.status = "retry"
        row.next_attempt_at = utcnow() + timedelta(minutes=campaign.retry_delay_minutes)
    else:
        row.status = "failed"
    contact = db.get(Contact, rec.contact_id)
    if contact:
        contact.last_contacted_at = rec.ended_at or utcnow()


def dispatch_one(db: Session, campaign: Campaign, row: CampaignContact, now: datetime) -> str:
    """Recheck safeguards immediately before placing a dial; return a customer-safe outcome."""
    contact = db.get(Contact, row.contact_id)
    if not contact or contact.opt_out:
        row.status, row.outcome = "skipped", "opted_out"
        return "skipped"
    suppressed = db.scalar(select(SuppressionEntry.id).where(SuppressionEntry.phone_e164 == contact.phone_e164))
    if suppressed:
        contact.opt_out, contact.opted_out_at, contact.status = True, now, "do_not_contact"
        row.status, row.outcome = "skipped", "suppressed"
        return "skipped"
    if not contact.consent_at or not contact.consent_source:
        row.status, row.outcome = "skipped", "missing_consent"
        return "skipped"
    agent = db.get(Agent, campaign.agent_id) if campaign.agent_id else None
    number = db.get(PhoneNumber, campaign.phone_number_id) if campaign.phone_number_id else None
    ws = db.get(Workspace, campaign.workspace_id)
    if not agent or agent.status != "active" or not agent.external_ref or not number or not number.voice_link_ref:
        row.status, row.outcome = "failed", "configuration_changed"
        return "failed"
    if campaign.status != "running":
        row.status = "queued"
        return "paused"
    if not _eligible_window(campaign, now):
        row.status, row.next_attempt_at = "queued", now + timedelta(minutes=1)
        return "outside_calling_hours"

    try:
        ensure_call_capacity(db, ws)
    except Exception:
        row.status, row.next_attempt_at = "queued", now + timedelta(minutes=1)
        return "capacity_wait"
    current_campaign_calls = db.scalar(select(func.count()).select_from(CallRecord).where(
        CallRecord.campaign_id == campaign.id, CallRecord.status.in_(LIVE))) or 0
    if current_campaign_calls >= campaign.max_concurrency:
        row.status, row.next_attempt_at = "queued", now + timedelta(minutes=1)
        return "capacity_wait"

    row.status, row.attempts, row.last_attempt_at = "calling", row.attempts + 1, now
    contact.last_contacted_at = now
    rec = CallRecord(direction="outbound", from_number=number.e164, to_number=contact.phone_e164,
                     agent_id=agent.id, phone_number_id=number.id, campaign_id=campaign.id, contact_id=contact.id,
                     status="queued", started_at=now, purpose="campaign")
    db.add(rec)
    db.flush()
    try:
        result = voice_phone.outbound_call(agent_ref=agent.external_ref, number_ref=number.voice_link_ref,
                                           to_number=contact.phone_e164)
    except ProviderError:
        rec.status, rec.ended_at = "failed", utcnow()
        rec.failure_reason = "The call couldn't be started. Check the phone system connection and try again."
        row.status, row.outcome = "failed", "dispatch_failed"
        return "failed"
    if not result.get("success"):
        rec.status, rec.ended_at = "failed", utcnow()
        rec.failure_reason = "The call couldn't be started. Check the phone system connection and try again."
        row.status, row.outcome = "failed", "dispatch_failed"
        return "failed"
    rec.telephony_ref = result.get("call_ref")
    if result.get("conversation_ref"):
        db.add(Conversation(external_ref=result["conversation_ref"], agent_id=agent.id, call_record_id=rec.id,
                            status="in_progress", started_at=rec.started_at))
    row.status = "in_progress"
    return "started"


def tick_campaign(db: Session, campaign: Campaign, now: datetime | None = None) -> int:
    now = now or utcnow()
    if campaign.status == "scheduled" and campaign.schedule_at and campaign.schedule_at <= now:
        campaign.status = "running"
    if campaign.status != "running" or not _eligible_window(campaign, now):
        return 0
    active = db.scalar(select(func.count()).select_from(CallRecord).where(
        CallRecord.campaign_id == campaign.id, CallRecord.status.in_(LIVE))) or 0
    slots = max(0, campaign.max_concurrency - active)
    if not slots:
        return 0
    rows = db.scalars(select(CampaignContact).where(CampaignContact.campaign_id == campaign.id,
                                                    CampaignContact.status.in_(["queued", "retry"]),
                                                    (CampaignContact.next_attempt_at.is_(None) |
                                                     (CampaignContact.next_attempt_at <= now)))
                      .order_by(CampaignContact.next_attempt_at, CampaignContact.created_at)
                      .limit(500).with_for_update(skip_locked=True)).all()
    started = 0
    for row in rows:
        if campaign.status != "running":
            break
        if started >= slots:
            break
        if dispatch_one(db, campaign, row, now) == "started":
            started += 1
        db.flush()
    remaining = db.scalar(select(func.count()).select_from(CampaignContact).where(
        CampaignContact.campaign_id == campaign.id,
        CampaignContact.status.in_(["queued", "retry", "calling", "in_progress"]))) or 0
    if not remaining:
        campaign.status = "completed"
    campaign.stats = {"started": db.scalar(select(func.count()).select_from(CampaignContact).where(
        CampaignContact.campaign_id == campaign.id, CampaignContact.attempts > 0)) or 0,
                      "finished": db.scalar(select(func.count()).select_from(CampaignContact).where(
        CampaignContact.campaign_id == campaign.id, CampaignContact.status.in_(["completed", "failed", "skipped"]))) or 0}
    return started
