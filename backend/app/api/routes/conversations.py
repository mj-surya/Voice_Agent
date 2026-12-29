from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError, NotFound
from app.core.ratelimit import rate_limit
from app.integrations.base import ProviderError
from app.integrations.errors import to_app_error
from app.integrations.voice_ai import client as voice_ai
from app.integrations.voice_ai import conversations as conv_api
from app.models import Agent, CallRecord, CallSummary, Conversation, ConversationTranscript, PhoneNumber
from app.services import audit, connections
from app.services import agents as agents_svc
from app.services import calls as svc
from app.services import numbers as numbers_svc

router = APIRouter(tags=["calls"])
VIEW = require_permission("conversations.view")


def _row(conv: Conversation, rec: CallRecord | None, agent_name: str | None, summary: CallSummary | None) -> dict:
    return {"id": conv.id, "agent": {"id": conv.agent_id, "name": agent_name} if conv.agent_id else None,
            "channel": "phone" if rec else "browser", "direction": rec.direction if rec else None,
            "from_number": rec.from_number if rec else None, "to_number": rec.to_number if rec else None,
            "call_status": rec.status if rec else None, "status": conv.status, "outcome": conv.outcome,
            "started_at": conv.started_at, "duration_seconds": conv.duration_seconds, "is_demo": conv.is_demo,
            "summary": summary.summary if summary else None, "sentiment": summary.sentiment if summary else None,
            "follow_up_required": summary.follow_up_required if summary else False,
            "purpose": rec.purpose if rec else "test"}


@router.get("/conversations")
def list_conversations(ctx: WorkspaceContext = Depends(VIEW), q: str | None = Query(default=None, max_length=60),
                       agent_id: str | None = None, direction: Literal["inbound", "outbound"] | None = None,
                       outcome: str | None = None, channel: Literal["phone", "browser"] | None = None,
                       start: date | None = None, end: date | None = None,
                       page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100)):
    query = (select(Conversation, CallRecord, Agent.name, CallSummary)
             .outerjoin(CallRecord, CallRecord.id == Conversation.call_record_id)
             .outerjoin(Agent, Agent.id == Conversation.agent_id)
             .outerjoin(CallSummary, CallSummary.conversation_id == Conversation.id))
    if agent_id:
        query = query.where(Conversation.agent_id == agent_id)
    if direction:
        query = query.where(CallRecord.direction == direction)
    if channel == "phone":
        query = query.where(Conversation.call_record_id.is_not(None))
    elif channel == "browser":
        query = query.where(Conversation.call_record_id.is_(None))
    if outcome:
        query = query.where(Conversation.outcome == outcome)
    if start:
        query = query.where(Conversation.started_at >= datetime.combine(start, time.min, timezone.utc))
    if end:
        query = query.where(Conversation.started_at < datetime.combine(end + timedelta(days=1), time.min, timezone.utc))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(CallRecord.from_number.ilike(like), CallRecord.to_number.ilike(like),
                                CallSummary.summary.ilike(like)))
    total = ctx.db.scalar(select(func.count()).select_from(query.subquery()))
    rows = ctx.db.execute(query.order_by(Conversation.started_at.desc().nulls_last(), Conversation.created_at.desc())
                          .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_row(c, r, n, s) for c, r, n, s in rows], "total": total, "page": page, "page_size": page_size}


def _conv(ctx: WorkspaceContext, conv_id: str) -> Conversation:
    c = ctx.db.get(Conversation, conv_id)
    if not c or c.workspace_id != ctx.workspace_id:
        raise NotFound("Conversation")
    return c


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, ctx: WorkspaceContext = Depends(VIEW)):
    c = _conv(ctx, conv_id)
    rec = ctx.db.get(CallRecord, c.call_record_id) if c.call_record_id else None
    agent = ctx.db.get(Agent, c.agent_id) if c.agent_id else None
    summary = ctx.db.scalar(select(CallSummary).where(CallSummary.conversation_id == c.id))
    transcript = ctx.db.scalars(select(ConversationTranscript).where(ConversationTranscript.conversation_id == c.id)
                                .order_by(ConversationTranscript.seq))
    number = ctx.db.get(PhoneNumber, rec.phone_number_id) if rec and rec.phone_number_id else None
    out = _row(c, rec, agent.name if agent else None, summary)
    out.update(transcript=[{"role": t.role, "message": t.message, "time": t.time_in_call_secs} for t in transcript],
               collected_data=c.collected_data or {}, evaluation=c.analysis or {},
               intent=summary.intent if summary else None, failure_reason=rec.failure_reason if rec else None,
               business_number=number.e164 if number else (rec.from_number if rec else None),
               has_recording=bool(c.external_ref and not c.is_demo and c.status == "completed" and voice_ai.configured()))
    return out


@router.get("/conversations/{conv_id}/recording")
def recording(conv_id: str, request: Request, ctx: WorkspaceContext = Depends(VIEW)):
    c = _conv(ctx, conv_id)
    if not c.external_ref or c.is_demo:
        raise AppError("No recording is available for this conversation.", "not_found", 404)
    try:
        audio, ctype = conv_api.get_audio(c.external_ref)
    except ProviderError as e:
        if e.kind == "not_found":
            raise AppError("No recording is available for this conversation.", "not_found", 404)
        raise to_app_error(e)
    audit.record(ctx.db, "conversation.recording_accessed", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="conversation", target_id=c.id, request=request)
    ctx.db.commit()
    return Response(audio, media_type=ctype if ctype.startswith("audio/") else "audio/mpeg",
                    headers={"Cache-Control": "private, no-store"})


@router.post("/conversations/sync", dependencies=[Depends(rate_limit("conversations_sync", 6, 600))])
def sync(ctx: WorkspaceContext = Depends(VIEW)):
    if not voice_ai.configured():
        raise AppError("Call history sync isn't available until the voice engine is enabled.", "voice_ai_not_configured", 409)
    try:
        result = svc.sync_recent(ctx.db)
    except ProviderError as e:
        ctx.db.rollback()
        raise to_app_error(e)
    ctx.db.commit()
    return {"stored": result["stored"]}


class TestCallIn(BaseModel):
    number_id: str
    agent_id: str | None = None
    to_number: str = Field(min_length=8, max_length=20)


@router.post("/calls/test", status_code=201, dependencies=[Depends(rate_limit("test_call", 10, 600))])
def test_call(body: TestCallIn, request: Request, ctx: WorkspaceContext = Depends(require_permission("calls.place"))):
    number = None
    trial_requested = body.number_id == "trial_default"
    if trial_requested:
        account = connections.ensure_account(ctx.db, ctx.workspace_id)
        if not numbers_svc.trial_call_source(account):
            raise AppError("The Exotel trial caller ID is not available for this phone account.", "number_not_ready", 409)
    else:
        number = ctx.db.get(PhoneNumber, body.number_id)
        if not number or number.workspace_id != ctx.workspace_id or number.status == "released":
            raise NotFound("Phone number")
    from app.services.numbers import mapping
    agent_id = body.agent_id or (m.agent_id if number and (m := mapping(ctx.db, number)) else None)
    agent = ctx.db.get(Agent, agent_id) if agent_id else None
    if not agent or agent.workspace_id != ctx.workspace_id:
        raise AppError("Choose an agent for this call.", "validation_error", 422, {"fields": {"agent_id": "Choose an agent."}})
    voice_auto_assigned = False
    if not agent.voice_id:
        chosen_voice = agents_svc.ensure_default_test_voice(ctx.db, agent)
        if not chosen_voice:
            raise AppError("No usable voice is available for this agent. Add an available voice in the Voice library, then try again.",
                           "agent_not_ready", 409)
        agents_svc.save_version(ctx.db, agent, ctx.user.id, "Default voice selected for phone test")
        voice_auto_assigned = True
    if (voice_auto_assigned or agent.sync_status != "synced") and not agents_svc.sync_safely(ctx.db, agent):
        ctx.db.commit()
        raise AppError(agent.sync_error or "Save and sync the agent before placing a test call.",
                       "agent_sync_failed", 502)
    rec = svc.place_test_call(ctx.db, ctx.workspace, number=number, trial_source=trial_requested, agent=agent,
                              to_number=body.to_number, user_id=ctx.user.id)
    audit.record(ctx.db, "call.test_placed", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="call",
                 target_id=rec.id, details={"to": rec.to_number, "agent_id": agent.id,
                                            "voice_auto_assigned": voice_auto_assigned}, request=request)
    ctx.db.commit()
    conv = ctx.db.scalar(select(Conversation).where(Conversation.call_record_id == rec.id))
    message = ("A default voice was assigned to the agent. Calling now. The conversation appears in Conversations when the call ends."
               if voice_auto_assigned else "Calling now. The conversation appears in Conversations when the call ends.")
    return {"call_id": rec.id, "conversation_id": conv.id if conv else None, "status": rec.status,
            "voice_auto_assigned": voice_auto_assigned, "message": message}


@router.get("/calls/live")
def live(ctx: WorkspaceContext = Depends(VIEW)):
    from app.services import entitlements
    return {"live": svc.live_calls(ctx.db),
            "limit": entitlements.limits(ctx.db, ctx.workspace).get("max_concurrent_calls", 0)}
