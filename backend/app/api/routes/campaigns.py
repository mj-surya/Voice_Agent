"""Campaign setup and lifecycle controls."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError, NotFound
from app.core.security import utcnow
from app.models import Agent, Campaign, CampaignContact, Contact, ContactTag, PhoneNumber
from app.services import audit, entitlements

router = APIRouter(tags=["campaigns"])


class CampaignIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    agent_id: str
    phone_number_id: str | None = None
    contact_ids: list[str] = Field(default_factory=list, max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    schedule_at: datetime | None = None
    timezone: str = "Asia/Kolkata"
    window_start: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    window_end: str = Field(default="21:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    max_concurrency: int = Field(default=1, ge=1, le=1000)
    max_attempts: int = Field(default=2, ge=1, le=5)
    retry_delay_minutes: int = Field(default=60, ge=5, le=10080)

    @model_validator(mode="after")
    def valid_window(self):
        if self.window_start >= self.window_end:
            raise ValueError("Calling hours must end after they start on the same day.")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError:
            raise ValueError("Choose a valid time zone.")
        if self.schedule_at and self.schedule_at.tzinfo is None:
            raise ValueError("Scheduled time must include a time zone.")
        return self


def _campaign(ctx: WorkspaceContext, campaign_id: str) -> Campaign:
    row = ctx.db.get(Campaign, campaign_id)
    if not row:
        raise NotFound("Campaign")
    return row


def _out(db, c: Campaign) -> dict:
    counts = {key: db.scalar(select(func.count()).select_from(CampaignContact).where(
        CampaignContact.campaign_id == c.id, CampaignContact.status == key)) or 0
              for key in ("queued", "retry", "calling", "in_progress", "completed", "failed", "skipped")}
    return {"id": c.id, "name": c.name, "agent_id": c.agent_id, "phone_number_id": c.phone_number_id,
            "status": c.status, "schedule_at": c.schedule_at, "timezone": c.timezone,
            "window_start": c.window_start, "window_end": c.window_end, "max_concurrency": c.max_concurrency,
            "max_attempts": c.max_attempts, "retry_delay_minutes": c.retry_delay_minutes,
            "progress": counts, "total": sum(counts.values()), "created_at": c.created_at}


@router.get("/campaigns")
def list_campaigns(ctx: WorkspaceContext = Depends(require_permission("campaigns.view"))):
    rows = ctx.db.scalars(select(Campaign).order_by(Campaign.created_at.desc()).limit(200)).all()
    return [_out(ctx.db, c) for c in rows]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, request: Request,
                    ctx: WorkspaceContext = Depends(require_permission("campaigns.manage"))):
    agent = ctx.db.get(Agent, body.agent_id)
    number = ctx.db.get(PhoneNumber, body.phone_number_id) if body.phone_number_id else None
    if not agent or agent.status != "active" or not agent.external_ref:
        raise AppError("Choose an active AI agent.", "agent_not_active", 409)
    if body.phone_number_id and (not number or number.status != "active" or number.routing_status != "ready"
                                 or not number.can_outbound or not number.voice_link_ref):
        raise AppError("Choose a live phone number that can place outgoing calls.", "number_not_ready", 409)
    limits = entitlements.limits(ctx.db, ctx.workspace)
    if body.max_concurrency > limits["max_concurrent_calls"]:
        raise AppError(f"Your plan allows up to {limits['max_concurrent_calls']} simultaneous calls.", "concurrency_limit", 422)
    contacts = {}
    if body.contact_ids:
        for contact in ctx.db.scalars(select(Contact).where(Contact.id.in_(set(body.contact_ids)))):
            contacts[contact.id] = contact
    if body.tags:
        tagged = ctx.db.scalars(select(Contact).join(ContactTag, ContactTag.contact_id == Contact.id)
                                .where(ContactTag.tag.in_({t.lower() for t in body.tags})).distinct()).all()
        contacts.update({c.id: c for c in tagged})
    if not contacts:
        raise AppError("Choose at least one contact or tag with contacts.", "empty_audience", 422)
    if len(contacts) > 5000:
        raise AppError("Campaigns can include up to 5,000 contacts.", "audience_limit", 422)
    schedule_at = body.schedule_at.astimezone(timezone.utc) if body.schedule_at else None
    if schedule_at and schedule_at <= utcnow():
        raise AppError("Choose a schedule time in the future.", "validation_error", 422)
    campaign = Campaign(name=body.name.strip(), agent_id=agent.id, phone_number_id=number.id if number else None,
                        status="draft", schedule_at=schedule_at, timezone=body.timezone,
                        window_start=body.window_start, window_end=body.window_end,
                        max_concurrency=body.max_concurrency, max_attempts=body.max_attempts,
                        retry_delay_minutes=body.retry_delay_minutes)
    ctx.db.add(campaign)
    ctx.db.flush()
    for contact in contacts.values():
        ctx.db.add(CampaignContact(campaign_id=campaign.id, contact_id=contact.id, status="queued"))
    audit.record(ctx.db, "campaign.created", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="campaign", target_id=campaign.id, details={"contacts": len(contacts)}, request=request)
    ctx.db.commit()
    ctx.db.refresh(campaign)
    return _out(ctx.db, campaign)


@router.get("/campaigns/{campaign_id}")
def campaign_detail(campaign_id: str, ctx: WorkspaceContext = Depends(require_permission("campaigns.view"))):
    campaign = _campaign(ctx, campaign_id)
    entries = ctx.db.execute(select(CampaignContact, Contact).join(Contact, Contact.id == CampaignContact.contact_id)
                             .where(CampaignContact.campaign_id == campaign.id)
                             .order_by(CampaignContact.created_at).limit(5000)).all()
    return {**_out(ctx.db, campaign), "contacts": [{"id": c.id, "first_name": c.first_name,
            "last_name": c.last_name, "phone_e164": c.phone_e164, "status": c.status,
            "attempts": cc.attempts, "outcome": cc.outcome, "campaign_status": cc.status} for cc, c in entries]}


def _set_status(ctx: WorkspaceContext, campaign: Campaign, status: str, request: Request) -> dict:
    campaign.status = status
    if status == "cancelled":
        ctx.db.query(CampaignContact).filter(CampaignContact.campaign_id == campaign.id,
                                              CampaignContact.status.in_(["queued", "retry"])).update(
            {CampaignContact.status: "skipped", CampaignContact.outcome: "cancelled"}, synchronize_session=False)
    audit.record(ctx.db, f"campaign.{status}", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="campaign", target_id=campaign.id, request=request)
    ctx.db.commit()
    ctx.db.refresh(campaign)
    if status == "running":
        from app.workers.tasks import campaign_tick
        campaign_tick.delay()
    return _out(ctx.db, campaign)


def _require_ready_to_start(ctx: WorkspaceContext, campaign: Campaign) -> None:
    agent = ctx.db.get(Agent, campaign.agent_id) if campaign.agent_id else None
    number = ctx.db.get(PhoneNumber, campaign.phone_number_id) if campaign.phone_number_id else None
    if not agent or agent.status != "active" or not agent.external_ref:
        raise AppError("Choose an active AI agent before starting this campaign.", "agent_not_active", 409)
    if not number or number.status != "active" or number.routing_status != "ready" or not number.can_outbound or not number.voice_link_ref:
        raise AppError("Connect a live outbound phone number before starting this campaign.", "number_not_ready", 409)


@router.post("/campaigns/{campaign_id}/start")
def start_campaign(campaign_id: str, request: Request,
                   ctx: WorkspaceContext = Depends(require_permission("campaigns.manage"))):
    campaign = _campaign(ctx, campaign_id)
    if campaign.status not in {"draft", "paused"}:
        raise AppError("This campaign can't be started in its current state.", "invalid_campaign_state", 409)
    _require_ready_to_start(ctx, campaign)
    status = "scheduled" if campaign.schedule_at and campaign.schedule_at > utcnow() else "running"
    return _set_status(ctx, campaign, status, request)


@router.post("/campaigns/{campaign_id}/pause")
def pause_campaign(campaign_id: str, request: Request,
                   ctx: WorkspaceContext = Depends(require_permission("campaigns.manage"))):
    campaign = _campaign(ctx, campaign_id)
    if campaign.status not in {"running", "scheduled"}:
        raise AppError("This campaign can't be paused in its current state.", "invalid_campaign_state", 409)
    return _set_status(ctx, campaign, "paused", request)


@router.post("/campaigns/{campaign_id}/resume")
def resume_campaign(campaign_id: str, request: Request,
                    ctx: WorkspaceContext = Depends(require_permission("campaigns.manage"))):
    campaign = _campaign(ctx, campaign_id)
    if campaign.status != "paused":
        raise AppError("This campaign isn't paused.", "invalid_campaign_state", 409)
    _require_ready_to_start(ctx, campaign)
    status = "scheduled" if campaign.schedule_at and campaign.schedule_at > utcnow() else "running"
    return _set_status(ctx, campaign, status, request)


@router.post("/campaigns/{campaign_id}/cancel")
def cancel_campaign(campaign_id: str, request: Request,
                    ctx: WorkspaceContext = Depends(require_permission("campaigns.manage"))):
    campaign = _campaign(ctx, campaign_id)
    if campaign.status in {"completed", "cancelled"}:
        raise AppError("This campaign has already finished.", "invalid_campaign_state", 409)
    return _set_status(ctx, campaign, "cancelled", request)
