"""Translate provider failures into calm, actionable, white-labelled messages."""
from app.core.errors import AppError

from .base import ProviderError

_MESSAGES = {
    "telephony": {
        "auth": "We couldn't verify your calling connection. Please check your account details.",
        "permission": "Your calling account doesn't allow this action yet. It may need to be enabled by your phone service — see the setup guide.",
        "not_found": "We couldn't find that item in your calling account. It may have been removed.",
        "validation": "Your calling account rejected the request. Please check the phone numbers and settings and try again.",
        "rate_limited": "Your calling account is receiving too many requests right now. Please try again in a minute.",
        "insufficient_balance": "Your calling account balance is too low to place calls. Please top up your phone service account.",
        "concurrency": "You've reached the number of simultaneous calls your calling account allows. Calls will continue as lines free up.",
        "unavailable": "The calling network is temporarily unavailable. We'll keep retrying — please try again shortly.",
        "network": "We couldn't reach the calling network. Please try again in a moment.",
        "not_configured": "Connect your business phone system first (Connections → Phone system).",
    },
    "voice_ai": {
        "auth": "The AI voice service is temporarily unavailable. Our team has been notified.",
        "permission": "This AI capability isn't included in the platform's current service level. Please contact support.",
        "not_found": "We couldn't find that AI agent resource. It may have been deleted.",
        "validation": "Some agent settings weren't accepted. Please review the highlighted settings and try again.",
        "rate_limited": "The AI service is busy right now. Please try again in a minute.",
        "insufficient_balance": "AI capacity for the platform is temporarily exhausted. Our team has been notified.",
        "concurrency": "Too many conversations are running at once. Please try again shortly.",
        "unavailable": "The AI voice service is temporarily unavailable. Please try again shortly.",
        "network": "We couldn't reach the AI voice service. Please try again in a moment.",
        "not_configured": "AI voice features haven't been enabled on this platform yet. Please contact support.",
    },
    "payments": {
        "not_configured": "Online payments aren't enabled yet. Please contact support to activate your plan.",
    },
}
_STATUS = {"auth": 502, "permission": 403, "not_found": 404, "validation": 422, "rate_limited": 429,
           "insufficient_balance": 402, "concurrency": 429, "unavailable": 503, "network": 503, "not_configured": 409}


def friendly(e: ProviderError) -> str:
    return _MESSAGES.get(e.service, {}).get(e.kind, "Something went wrong while contacting a connected service. Please try again.")


def to_app_error(e: ProviderError) -> AppError:
    """Customer-safe error. The raw provider detail is logged, never returned."""
    code = f"{e.service}_{e.kind}"
    # Telephony is a platform-owned service, so auth failures are an upstream platform error.
    status = 502 if (e.service == "telephony" and e.kind == "auth") else _STATUS.get(e.kind, 502)
    return AppError(friendly(e), code, status)
