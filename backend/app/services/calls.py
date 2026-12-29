"""Calls and conversations: ingest post-call results (webhook or backfill), place outbound test calls, and enforce
concurrency limits. The same ingest path is used for webhooks and for the periodic backfill, so a missed webhook is
repaired by the next sync."""
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.errors import friendly
from app.integrations.voice_ai import conversations as conv_api
from app.integrations.voice_ai import phone as voice_phone
from app.integrations.voice_ai.analysis import build_report
from app.models import (Agent, CallRecord, CallSummary, Contact, Conversation, ConversationTranscript,
                        PhoneNumber, SuppressionEntry, Workspace)
from app.services import entitlements
from app.services.numbers import to_e164, trial_number, trial_phone_ref

log = logging.getLogger("auralink.calls")
LIVE = ("queued", "ringing", "in_progress")
STALE_AFTER = timedelta(hours=2)


def _ts(unix: int | None) -> datetime | None:
    return datetime.fromtimestamp(unix, timezone.utc) if unix else None


def ingest(db: Session, data: dict, agent: Agent) -> Conversation:
    """Store a finished conversation (normalised by conv_api.normalize). Idempotent."""
    conv = db.scalar(select(Conversation).where(Conversation.external_ref == data["ref"]))
    if not conv:
        conv = Conversation(external_ref=data["ref"], agent_id=agent.id)
        db.add(conv)
    report = build_report(data)
    failed = data.get("status") == "failed"
    conv.status = "failed" if failed else "completed"
    conv.duration_seconds = data["duration"]
    conv.started_at = _ts(data["started_unix"]) or conv.started_at
    conv.outcome, conv.collected_data, conv.analysis = report["outcome"], report["extracted"], report["evaluation"]
    conv.provider_cost_amount = data.get("cost_fiat")
    conv.provider_cost_currency = data.get("cost_currency") or ("INR" if data.get("cost_fiat") is not None else None)
    db.flush()

    phone = data.get("phone")
    rec = db.get(CallRecord, conv.call_record_id) if conv.call_record_id else None
    if not rec and phone and phone.get("call_sid"):
        rec = db.scalar(select(CallRecord).where(CallRecord.telephony_ref == phone["call_sid"]))
    if not rec and phone:
        direction = phone.get("direction") or "inbound"
        agent_no, ext_no = to_e164(phone.get("agent_number")) or "", to_e164(phone.get("external_number")) or ""
        number = db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == agent_no)) if agent_no else None
        rec = CallRecord(direction=direction, from_number=ext_no if direction == "inbound" else agent_no,
                         to_number=agent_no if direction == "inbound" else ext_no, agent_id=agent.id,
                         phone_number_id=number.id if number else None, telephony_ref=phone.get("call_sid"),
                         purpose="inbound" if direction == "inbound" else "manual")
        db.add(rec)
    if rec:
        rec.agent_id = rec.agent_id or agent.id
        rec.started_at = conv.started_at or rec.started_at
        rec.duration_seconds = data["duration"]
        rec.answered_at = rec.answered_at or (rec.started_at if data["duration"] else None)
        rec.ended_at = (rec.started_at + timedelta(seconds=data["duration"])) if rec.started_at else utcnow()
        rec.status = "failed" if failed else ("completed" if data["duration"] else "no_answer")
        if not failed and not data["duration"] and "busy" in (data.get("termination_reason") or "").lower():
            rec.status = "busy"
        if failed or not data["duration"]:
            rec.failure_reason = (data.get("termination_reason") or "")[:300] or rec.failure_reason
        db.flush()
        if rec.campaign_id:
            from app.services.campaigns import finalize_campaign_attempt
            finalize_campaign_attempt(db, rec)
        conv.call_record_id = rec.id
        if rec.duration_seconds > 0:
            from app.services.billing import record_usage
            record_usage(db, rec, rec.duration_seconds)

    from app.services.finance import record_conversation_cost
    record_conversation_cost(db, conv)

    existing = {t.seq for t in db.scalars(select(ConversationTranscript).where(ConversationTranscript.conversation_id == conv.id))}
    for i, t in enumerate(data["transcript"]):
        if i not in existing:
            db.add(ConversationTranscript(conversation_id=conv.id, seq=i, role="user" if t["role"] == "user" else "agent",
                                          message=t["message"], time_in_call_secs=t["time"]))
    summary = db.scalar(select(CallSummary).where(CallSummary.conversation_id == conv.id)) or CallSummary(conversation_id=conv.id)
    summary.summary, summary.intent, summary.sentiment = report["summary"], report["intent"], report["sentiment"]
    summary.follow_up_required, summary.extracted = report["follow_up_required"], report["extracted"]
    db.add(summary)
    return conv


def live_calls(db: Session) -> int:
    since = utcnow() - STALE_AFTER
    return db.scalar(select(func.count()).select_from(CallRecord).where(
        CallRecord.status.in_(LIVE), CallRecord.started_at >= since, CallRecord.is_demo.is_(False))) or 0


def ensure_call_capacity(db: Session, ws: Workspace) -> None:
    sub = entitlements.current_subscription(db, ws.id)
    if sub and sub.status == "past_due":
        raise AppError("Your subscription needs a payment update before calls can start. Open billing to continue.",
                       "payment_past_due", 402)
    lim = entitlements.limits(db, ws).get("max_concurrent_calls", 0)
    if lim <= 0:
        raise AppError("Your plan doesn't include phone calls yet. Choose a plan to start calling.", "limit_reached", 402)
    if live_calls(db) >= lim:
        raise AppError(f"You already have {lim} call(s) in progress, the most your plan allows at once. Try again shortly.",
                       "concurrency_limit", 429)


def place_test_call(db: Session, ws: Workspace, *, number: PhoneNumber | None, agent: Agent, to_number: str,
                    user_id: str, trial_source: bool = False) -> CallRecord:
    to = to_e164(to_number)
    if not to:
        raise AppError("Enter a valid phone number with country code, e.g. +91 98765 43210.", "validation_error", 422,
                       {"fields": {"to_number": "Enter a valid phone number."}})
    if number:
        if number.routing_status != "ready" or not number.voice_link_ref:
            raise AppError("This number isn't ready for outbound calls yet.", "number_not_ready", 409)
        if not number.can_outbound:
            raise AppError("This number can't place outgoing calls.", "number_not_ready", 409)
        from_number, number_ref = number.e164, number.voice_link_ref
    else:
        if not trial_source:
            raise AppError("The Exotel trial caller ID isn't ready for outbound calls yet.", "number_not_ready", 409)
        from_number, number_ref = trial_number(), None
    if not agent.external_ref or agent.sync_status != "synced":
        raise AppError("Save and sync the agent before placing a test call.", "agent_sync_failed", 409)
    if to == from_number:
        raise AppError("Choose a different number to call.", "validation_error", 422)
    if db.scalar(select(SuppressionEntry.id).where(SuppressionEntry.phone_e164 == to)):
        raise AppError("This number has asked not to receive calls.", "do_not_call", 409)
    contact = db.scalar(select(Contact).where(Contact.phone_e164 == to))
    if contact and contact.opt_out:
        raise AppError("This contact has asked not to receive calls.", "do_not_call", 409)
    ensure_call_capacity(db, ws)
    if trial_source:
        number_ref = trial_phone_ref(db)
    rec = CallRecord(direction="outbound", from_number=from_number, to_number=to, agent_id=agent.id,
                     phone_number_id=number.id if number else None, status="queued", started_at=utcnow(),
                     initiated_by_id=user_id, purpose="test")
    db.add(rec)
    db.flush()
    try:
        res = voice_phone.outbound_call(agent_ref=agent.external_ref, number_ref=number_ref, to_number=to)
    except ProviderError as e:
        rec.status, rec.failure_reason, rec.ended_at = "failed", friendly(e)[:300], utcnow()
        db.commit()
        from app.integrations.errors import to_app_error
        raise to_app_error(e)
    if not res["success"]:
        provider_message = str(res.get("message") or "")
        log.warning("outbound call rejected: %s", provider_message)
        rec.status, rec.ended_at = "failed", utcnow()
        if "HTTP 403" in provider_message:
            rec.failure_reason = (
                "Exotel rejected this outbound call (403). For trial accounts, verify the destination number "
                "in Exotel and confirm outbound calling is enabled, then try again."
            )
        else:
            rec.failure_reason = (
                "The connected phone service couldn't start this call. Check Exotel outbound permissions and "
                "account settings, then try again."
            )
        db.commit()
        raise AppError(rec.failure_reason, "call_failed", 502)
    rec.telephony_ref = res["call_ref"]
    if res["conversation_ref"]:
        db.add(Conversation(external_ref=res["conversation_ref"], agent_id=agent.id, call_record_id=rec.id,
                            status="in_progress", started_at=rec.started_at))
    return rec


def sync_recent(db: Session, hours: int = 48) -> dict:
    """Backfill finished conversations for this workspace's agents (repairs missed webhooks, closes stale calls)."""
    from app.integrations.voice_ai import client as voice_ai
    if not voice_ai.configured():
        return {"checked": 0, "stored": 0}
    after = int(time.time()) - hours * 3600
    checked = stored = 0
    for agent in db.scalars(select(Agent).where(Agent.external_ref.is_not(None))):
        cursor = None
        for _ in range(10):
            items, cursor = conv_api.list_conversations(agent_ref=agent.external_ref, cursor=cursor, page_size=100, after_unix=after)
            for it in items:
                checked += 1
                if it.get("status") not in ("done", "failed"):
                    continue
                existing = db.scalar(select(Conversation).where(Conversation.external_ref == it.get("conversation_id")))
                if existing and existing.status in ("completed", "failed"):
                    continue
                conversation = ingest(db, conv_api.get_conversation(it["conversation_id"]), agent)
                from app.services.reports import send_post_call
                send_post_call(db, conversation)
                stored += 1
            if not cursor:
                break
    for rec in db.scalars(select(CallRecord).where(CallRecord.status.in_(LIVE), CallRecord.started_at < utcnow() - STALE_AFTER)):
        rec.status, rec.failure_reason = "failed", rec.failure_reason or "No result was received for this call."
    return {"checked": checked, "stored": stored}
