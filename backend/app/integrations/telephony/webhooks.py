"""Status callbacks. The provider does not sign callbacks, so we (1) require a secret token in the callback URL and
(2) treat the payload as a hint: the authoritative status is re-fetched from the call-details API before use."""
import hmac

from app.core.config import settings

from .calls import normalize_call


def callback_url(workspace_id: str) -> str | None:
    if not settings.telephony_webhook_token or not settings.public_api_url.startswith("https://"):
        return None
    return f"{settings.public_api_url}/api/v1/webhooks/telephony/{workspace_id}/{settings.telephony_webhook_token}"


def token_valid(token: str) -> bool:
    return bool(settings.telephony_webhook_token) and hmac.compare_digest(token, settings.telephony_webhook_token)


def parse_status(payload: dict) -> dict:
    call = normalize_call(payload)
    call["event_type"] = payload.get("EventType") or "terminal"
    call["idempotency_key"] = f"{call['ref']}:{call['event_type']}:{call['raw_status']}"
    return call
