"""Inbound webhooks: verify, store once (idempotent), then process. Duplicate deliveries return 200 without reprocessing."""
import json
import logging

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Unauthorized
from app.core.security import utcnow
from app.core.tenancy import bind_admin
from app.integrations.payments import verify_webhook_signature as verify_payment
from app.integrations.telephony import webhooks as tel
from app.integrations.voice_ai.webhooks import verify_signature as verify_voice
from app.models import WebhookEvent, Workspace

router = APIRouter(prefix="/webhooks", tags=["webhooks"], include_in_schema=False)
log = logging.getLogger("auralink.webhooks")


def store(db: Session, source: str, key: str, event_type: str | None, payload: dict, workspace_id: str | None,
          signature_valid: bool) -> tuple[WebhookEvent, bool]:
    """Returns (event, is_new)."""
    # Signed provider callbacks can be global (billing / voice) or workspace-scoped (telephony).
    # The event inbox itself is platform-owned and stores secrets only in its verified payload.
    bind_admin(db)
    existing = db.scalar(select(WebhookEvent).where(WebhookEvent.source == source, WebhookEvent.idempotency_key == key))
    if existing:
        return existing, False
    ev = WebhookEvent(source=source, idempotency_key=key[:160], event_type=event_type, payload=payload,
                      workspace_id=workspace_id, signature_valid=signature_valid)
    db.add(ev)
    try:
        db.commit()
    except IntegrityError:  # concurrent duplicate delivery
        db.rollback()
        return db.scalar(select(WebhookEvent).where(WebhookEvent.source == source, WebhookEvent.idempotency_key == key)), False
    return ev, True


async def _payload(request: Request) -> tuple[bytes, dict]:
    raw = await request.body()
    ctype = request.headers.get("content-type", "")
    if "json" in ctype:
        try:
            return raw, json.loads(raw or b"{}")
        except ValueError:
            raise AppError("Invalid JSON", "bad_request", 400)
    form = await request.form()
    return raw, {k: v for k, v in form.items() if isinstance(v, str)}


@router.post("/telephony/{workspace_id}/{token}")
async def telephony_status(workspace_id: str, token: str, request: Request, db: Session = Depends(get_db)):
    if not tel.token_valid(token):
        raise Unauthorized("Invalid callback token")
    if not db.get(Workspace, workspace_id):
        return {"ok": True}  # don't reveal tenancy; nothing to do
    _, data = await _payload(request)
    parsed = tel.parse_status(data)
    if not parsed["ref"]:
        raise AppError("Missing call reference", "bad_request", 400)
    ev, new = store(db, "telephony", parsed["idempotency_key"], parsed["event_type"], data, workspace_id, True)
    if new:
        from app.workers.tasks import process_webhook_event
        process_webhook_event.delay(ev.id)
    return {"ok": True, "duplicate": not new}


@router.post("/voice-ai")
async def voice_ai(request: Request, db: Session = Depends(get_db),
                   elevenlabs_signature: str | None = Header(default=None)):
    raw = await request.body()
    if not verify_voice(raw, elevenlabs_signature):
        raise Unauthorized("Invalid signature")
    data = json.loads(raw or b"{}")
    conv_ref = (data.get("data") or {}).get("conversation_id") or ""
    key = f"{data.get('type')}:{conv_ref}:{data.get('event_timestamp')}"
    ev, new = store(db, "voice_ai", key, data.get("type"), data, None, True)
    if new:
        from app.workers.tasks import process_webhook_event
        process_webhook_event.delay(ev.id)
    return {"ok": True, "duplicate": not new}


@router.post("/payments")
async def payments(request: Request, db: Session = Depends(get_db),
                   x_razorpay_signature: str | None = Header(default=None),
                   x_razorpay_event_id: str | None = Header(default=None)):
    raw = await request.body()
    if not verify_payment(raw, x_razorpay_signature):
        raise Unauthorized("Invalid signature")
    data = json.loads(raw or b"{}")
    key = x_razorpay_event_id or f"{data.get('event')}:{data.get('created_at')}"
    ev, new = store(db, "payments", key, data.get("event"), data, None, True)
    if new:
        from app.workers.tasks import process_webhook_event
        process_webhook_event.delay(ev.id)
    return {"ok": True, "duplicate": not new}
