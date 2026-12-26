"""Background jobs. Webhook processing retries with backoff; events that keep failing are marked 'dead'
(the dead-letter state) and surface in the admin console for manual attention."""
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import utcnow
from app.core.tenancy import bind_admin, bind_workspace
from app.integrations.base import ProviderError
from app.models import (Agent, CallRecord, CallSummary, Conversation, ConversationTranscript, CostRecord,
                        Subscription, TelephonyAccount, User, WebhookEvent, Workspace)

from .celery_app import celery

log = logging.getLogger("auralink.worker")
MAX_ATTEMPTS = 6


@celery.task(name="app.workers.tasks.process_webhook_event", bind=True, max_retries=MAX_ATTEMPTS)
def process_webhook_event(self, event_id: str) -> str:
    db = SessionLocal()
    try:
        bind_admin(db)
        ev = db.get(WebhookEvent, event_id)
        if not ev or ev.status == "processed":
            return "skip"
        ev.attempts += 1
        try:
            handler = {"telephony": _telephony, "voice_ai": _voice_ai, "payments": _payments}[ev.source]
            note = handler(db, ev)
            ev.status, ev.processed_at, ev.last_error = "processed", utcnow(), note
            db.commit()
            return "processed"
        except Exception as e:  # noqa: BLE001 - every failure must be recorded
            db.rollback()
            bind_admin(db)
            ev = db.get(WebhookEvent, event_id)
            ev.attempts = (ev.attempts or 0) + 1
            ev.last_error = str(e)[:500]
            ev.status = "dead" if ev.attempts >= MAX_ATTEMPTS else "failed"
            db.commit()
            log.warning("webhook %s failed (attempt %s): %s", event_id, ev.attempts, e)
            if ev.status == "failed" and not celery.conf.task_always_eager:
                raise self.retry(countdown=min(3600, 30 * 2 ** ev.attempts))
            return ev.status
    finally:
        db.close()


def _telephony(db, ev: WebhookEvent) -> str | None:
    from app.integrations.telephony import calls
    from app.integrations.telephony import webhooks as tel
    from app.services.connections import credentials_for
    bind_workspace(db, ev.workspace_id)
    parsed = tel.parse_status(ev.payload)
    rec = db.scalar(select(CallRecord).where(CallRecord.telephony_ref == parsed["ref"]))
    if not rec:
        return "no matching call record"
    account = db.scalar(select(TelephonyAccount).where(TelephonyAccount.status == "verified"))
    if account:  # authoritative status comes from the API, not the unsigned callback
        try:
            parsed = calls.get_call(credentials_for(db, account), parsed["ref"])
        except ProviderError as e:
            if e.retryable:
                raise
    rec.status = parsed["status"]
    rec.duration_seconds = parsed["duration"] or rec.duration_seconds
    if parsed["status"] in ("completed", "failed", "busy", "no_answer", "cancelled"):
        rec.ended_at = rec.ended_at or utcnow()
        if rec.duration_seconds > 0:
            from app.services.billing import record_usage
            record_usage(db, rec, rec.duration_seconds)
        if rec.campaign_id:
            from app.services.campaigns import finalize_campaign_attempt
            finalize_campaign_attempt(db, rec)
    return None


def _voice_ai(db, ev: WebhookEvent) -> str | None:
    if ev.event_type != "post_call_transcription":
        return f"event type {ev.event_type} acknowledged"
    from app.integrations.voice_ai.conversations import normalize
    from app.services.calls import ingest
    bind_admin(db)
    data = normalize(ev.payload.get("data") or {})
    agent = db.scalar(select(Agent).where(Agent.external_ref == data["agent_ref"]).execution_options(skip_tenant_filter=True))
    if not agent:
        return "agent not managed by this platform"
    bind_workspace(db, agent.workspace_id)
    ev.workspace_id = agent.workspace_id
    conversation = ingest(db, data, agent)
    from app.services.reports import send_post_call
    send_post_call(db, conversation)
    return None


def _payments(db, ev: WebhookEvent) -> str | None:
    # Payment processing (subscription activation, refunds) ships with the billing phase. The verified event is
    # stored so it can be replayed once that handler exists — nothing is marked paid in the meantime.
    if not ev.signature_valid:
        raise ValueError("payment event signature was not verified")
    from app.services.billing import apply_payment_event
    return apply_payment_event(db, ev)


@celery.task(name="app.workers.tasks.retry_failed_webhooks")
def retry_failed_webhooks() -> int:
    db = SessionLocal()
    try:
        bind_admin(db)
        ids = list(db.scalars(select(WebhookEvent.id).where(WebhookEvent.status == "failed").limit(100)))
    finally:
        db.close()
    for i in ids:
        process_webhook_event.delay(i)
    return len(ids)


@celery.task(name="app.workers.tasks.recheck_phone_systems")
def recheck_phone_systems() -> int:
    from app.services.connections import recheck
    db = SessionLocal()
    n = 0
    try:
        bind_admin(db)
        for acct in db.scalars(select(TelephonyAccount).where(TelephonyAccount.status.in_(["verified", "restricted"])).execution_options(skip_tenant_filter=True)).all():
            bind_workspace(db, acct.workspace_id)
            recheck(db, acct)
            db.commit()
            n += 1
    finally:
        db.close()
    return n


@celery.task(name="app.workers.tasks.process_knowledge_document", bind=True, max_retries=2)
def process_knowledge_document(self, doc_id: str) -> str:
    from app.models import KnowledgeDocument
    from app.services import agents as agent_svc
    from app.services.knowledge import attached_agents, process
    db = SessionLocal()
    try:
        bind_admin(db)
        doc = db.get(KnowledgeDocument, doc_id)
        if not doc or doc.status == "ready":
            return "skip"
        bind_workspace(db, doc.workspace_id)
        process(db, doc)
        db.commit()
        if doc.status == "ready":
            for agent in attached_agents(db, doc.knowledge_base_id):
                agent_svc.sync_safely(db, agent)
            db.commit()
        return doc.status
    finally:
        db.close()


@celery.task(name="app.workers.tasks.sync_conversations")
def sync_conversations() -> int:
    """Backfill recent conversations for every workspace that has published agents."""
    from app.models import Workspace
    from app.services.calls import sync_recent
    db = SessionLocal()
    stored = 0
    try:
        bind_admin(db)
        ws_ids = db.scalars(select(Agent.workspace_id).where(Agent.external_ref.is_not(None)).distinct()
                            .execution_options(skip_tenant_filter=True)).all()
        for wid in ws_ids:
            bind_workspace(db, wid)
            try:
                stored += sync_recent(db)["stored"]
                db.commit()
            except ProviderError as e:
                db.rollback()
                log.warning("conversation sync failed for %s: %s", wid, e)
        return stored
    finally:
        db.close()


@celery.task(name="app.workers.tasks.campaign_tick")
def campaign_tick() -> int:
    from app.models import Campaign
    from app.services.campaigns import tick_campaign
    db = SessionLocal()
    dispatched = 0
    try:
        bind_admin(db)
        refs = db.execute(select(Campaign.id, Campaign.workspace_id).where(Campaign.status.in_(["scheduled", "running"]))
                          .execution_options(skip_tenant_filter=True)).all()
        for campaign_id, workspace_id in refs:
            bind_workspace(db, workspace_id)
            campaign = db.get(Campaign, campaign_id)
            if not campaign:
                continue
            try:
                dispatched += tick_campaign(db, campaign)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("campaign dispatch failed")
        return dispatched
    finally:
        db.close()


@celery.task(name="app.workers.tasks.send_periodic_reports")
def send_periodic_reports() -> int:
    from app.services.reports import send_periodic
    db = SessionLocal()
    try:
        bind_admin(db)
        return send_periodic(db)
    finally:
        db.close()


@celery.task(name="app.workers.tasks.sync_provider_costs")
def sync_provider_costs() -> int:
    """Fetch telephony Price actuals for completed calls not yet reconciled."""
    from app.integrations.telephony import calls
    from app.services.connections import credentials_for
    from app.services.finance import record_telephony_cost
    db = SessionLocal()
    saved = 0
    try:
        bind_admin(db)
        since = utcnow() - timedelta(days=30)
        rows = db.scalars(select(CallRecord).where(CallRecord.status == "completed", CallRecord.telephony_ref.is_not(None),
            CallRecord.ended_at >= since).order_by(CallRecord.ended_at.desc()).limit(500)
            .execution_options(skip_tenant_filter=True)).all()
        for rec in rows:
            bind_workspace(db, rec.workspace_id)
            if db.scalar(select(CostRecord.id).where(CostRecord.source_ref == f"telephony:{rec.telephony_ref}")):
                continue
            account = db.scalar(select(TelephonyAccount).where(TelephonyAccount.workspace_id == rec.workspace_id,
                TelephonyAccount.status == "verified").execution_options(skip_tenant_filter=True))
            if not account:
                continue
            try:
                detail = calls.get_call(credentials_for(db, account), rec.telephony_ref)
                if detail.get("price") in (None, ""):
                    continue
                amount = Decimal(str(detail["price"]))
                if amount < 0:
                    continue
                currency = {"in": "INR", "sg": "SGD"}.get(account.region, "INR")
                record_telephony_cost(db, workspace_id=rec.workspace_id, call_record_id=rec.id,
                    call_ref=rec.telephony_ref, amount=amount, currency=currency,
                    incurred_on=(rec.ended_at or utcnow()).date(), is_demo=rec.is_demo)
                db.commit()
                saved += 1
            except (ProviderError, InvalidOperation) as exc:
                db.rollback()
                log.info("cost sync skipped for completed call: %s", type(exc).__name__)
        return saved
    finally:
        db.close()


@celery.task(name="app.workers.tasks.billing_cycle_tick")
def billing_cycle_tick() -> int:
    from app.services.billing import create_overage_invoice
    db = SessionLocal()
    count = 0
    try:
        bind_admin(db)
        refs = db.execute(select(Subscription.id, Subscription.workspace_id).where(
            Subscription.status == "active", Subscription.current_period_end.is_not(None),
            Subscription.current_period_end <= utcnow()).execution_options(skip_tenant_filter=True)).all()
        for sub_id, workspace_id in refs:
            bind_workspace(db, workspace_id)
            sub = db.get(Subscription, sub_id)
            if not sub or not sub.current_period_start or not sub.current_period_end:
                continue
            invoice = create_overage_invoice(db, sub, sub.current_period_start.date(), sub.current_period_end.date())
            if invoice:
                count += 1
            db.commit()
        return count
    finally:
        db.close()


@celery.task(name="app.workers.tasks.dunning_tick")
def dunning_tick() -> int:
    from app.services.email import send_email
    db = SessionLocal()
    sent = 0
    try:
        bind_admin(db)
        refs = db.execute(select(Subscription.id, Subscription.workspace_id).where(
            Subscription.status == "past_due").execution_options(skip_tenant_filter=True)).all()
        now = utcnow()
        for sub_id, workspace_id in refs:
            bind_workspace(db, workspace_id)
            sub = db.get(Subscription, sub_id)
            if not sub or sub.dunning_attempts >= 5 or (sub.last_dunning_at and sub.last_dunning_at > now - timedelta(hours=24)):
                continue
            ws = db.get(Workspace, workspace_id)
            owner = db.get(User, ws.owner_id) if ws else None
            if not owner:
                continue
            try:
                send_email(owner.email, "Your Auralink payment needs attention",
                    "Your subscription payment couldn't be confirmed. Calls and account changes are paused until billing is updated. "
                    f"Open {settings.public_app_url.rstrip('/')}/app/billing to update payment details.")
                sub.dunning_attempts += 1
                sub.last_dunning_at = now
                db.commit()
                sent += 1
            except Exception:
                db.rollback()
                log.exception("billing reminder delivery failed")
        return sent
    finally:
        db.close()
