"""Customer-safe status for features that depend on platform configuration."""
from app.core.config import settings

IMPLEMENTED = "implemented"
NEEDS_CREDENTIALS = "awaiting_credentials"
NEEDS_ACTIVATION = "requires_activation"
NOT_IMPLEMENTED = "not_implemented"

_FEATURES: dict[str, tuple[str, str, str | None, bool]] = {
    "auth.accounts": ("Accounts, sign-in & sessions", "", None, True),
    "workspace.team": ("Team members & roles", "", None, True),
    "workspace.audit": ("Activity log", "", None, True),
    "billing.trial": ("Plan selection & free trial", "", None, True),
    "billing.checkout": ("Online payments & invoices", "Secure checkout is available once payment settings are configured.", "payments", True),
    "telephony.connect": ("Auralink phone service", "Auralink manages the phone connection for this workspace.", "telephony", True),
    "telephony.numbers": ("Phone numbers", "Search, buy, assign and release numbers in Auralink.", "telephony", True),
    "telephony.voicebot": ("Inbound AI calls", "Auralink manages inbound call routing for purchased numbers.", "telephony_inbound", True),
    "agents.studio": ("AI Agent Studio", "Templates, editor, versions, browser voice/text tests.", "voice_ai", True),
    "voices.library": ("Voice library", "Catalogue sync, previews, custom text, cloning with consent.", "voice_ai", True),
    "knowledge.base": ("Knowledge base", "Files, websites, text and FAQ sources attached to agents.", "voice_ai", True),
    "calls.inbound": ("Inbound AI calls", "Auralink routes inbound calls to the assigned AI agent.", "telephony_inbound", True),
    "calls.outbound": ("Outbound AI calls", "Manual test calls and safeguarded contact campaigns.", "voice_ai", True),
    "campaigns": ("Call campaigns", "Schedule and monitor safeguarded outbound calling.", "voice_ai", True),
    "contacts.crm": ("Leads & contacts", "Import contacts, track consent and manage do-not-call requests.", None, True),
    "conversations": ("Conversations & transcripts", "Call history, transcripts, summaries, extracted data, recordings.", "voice_ai", True),
    "reports.email": ("Business analytics & email reports", "Analytics and opt-in call summaries by email.", None, True),
    "finance.admin": ("Cost & profit analytics", "Actual costs, estimates and profit are shown by currency.", None, True),
}


def _dependency_ready(dep: str | None) -> bool:
    if dep is None:
        return True
    if dep == "telephony":
        return bool(settings.exotel_account_sid and settings.exotel_api_key and settings.exotel_api_token)
    if dep == "telephony_inbound":
        return bool(settings.exotel_account_sid and settings.exotel_api_key and settings.exotel_api_token
                    and settings.exotel_voice_app_id and settings.voice_ai_api_key)
    if dep == "voice_ai":
        return bool(settings.voice_ai_api_key)
    if dep == "payments":
        return bool(settings.payments_key_id and settings.payments_key_secret)
    return False


def registry() -> dict[str, dict]:
    return {
        key: {"label": label, "status": (NOT_IMPLEMENTED if not built else
                                              IMPLEMENTED if _dependency_ready(dep) else NEEDS_CREDENTIALS),
              "note": note}
        for key, (label, note, dep, built) in _FEATURES.items()
    }


def is_available(key: str) -> bool:
    return registry().get(key, {}).get("status") == IMPLEMENTED
