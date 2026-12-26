from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.telephony import accounts
from app.integrations.telephony.client import TelephonyCredentials
from app.integrations.voice_ai import client as voice_ai
from app.models import TelephonyAccount


def get_account(db: Session) -> TelephonyAccount | None:
    return db.scalar(select(TelephonyAccount).where(TelephonyAccount.status != "disconnected")
                     .order_by(TelephonyAccount.created_at.desc()))


def platform_credentials() -> TelephonyCredentials | None:
    if not (settings.exotel_account_sid and settings.exotel_api_key and settings.exotel_api_token):
        return None
    return TelephonyCredentials(settings.exotel_account_sid, settings.exotel_api_key,
                                settings.exotel_api_token, settings.exotel_region)


def platform_ready() -> bool:
    """Whether platform telephony, voice AI, and the shared call flow are all configured."""
    return bool(platform_credentials() and settings.exotel_voice_app_id and voice_ai.configured())


def credentials_for(db: Session, account: TelephonyAccount) -> TelephonyCredentials:
    creds = platform_credentials()
    if not creds:
        raise AppError("Auralink phone service is not configured yet.", "phone_service_unavailable", 503)
    return TelephonyCredentials(creds.account_sid, creds.api_key, creds.api_token, account.region or creds.region)


def ensure_account(db: Session, workspace_id: str) -> TelephonyAccount | None:
    """Provision a workspace view over Auralink's platform-owned phone account."""
    creds = platform_credentials()
    if not creds:
        return None
    account = get_account(db)
    if account:
        return account
    account = TelephonyAccount(workspace_id=workspace_id, display_name="Auralink phone service",
                              region=creds.region, routing_app_ref=settings.exotel_voice_app_id or None)
    db.add(account)
    db.flush()
    recheck(db, account)
    return account


def recheck(db: Session, account: TelephonyAccount) -> TelephonyAccount:
    creds = platform_credentials()
    if not creds:
        account.status, account.status_message = "failed", "Auralink phone service is not configured yet."
        account.checks = [{"key": "credentials", "label": "Auralink phone service", "status": "fail",
                           "message": account.status_message}]
        account.capabilities, account.last_checked_at = {}, utcnow()
        return account
    try:
        creds, checks, caps = accounts.run_checks(creds)
    except ProviderError as e:
        from app.integrations.errors import friendly
        account.status = "failed" if e.kind == "auth" else "restricted"
        account.status_message = friendly(e)
        account.checks = [{"key": "credentials", "label": "Auralink phone service", "status": "fail",
                           "message": account.status_message}]
        account.capabilities = {}
    else:
        account.region = creds.region
        account.routing_app_ref = settings.exotel_voice_app_id or None
        account.status, account.status_message = "verified", None
        account.checks, account.capabilities = checks, caps
    account.display_name = "Auralink phone service"
    account.last_checked_at = utcnow()
    return account


def account_out(a: TelephonyAccount | None) -> dict | None:
    if not a:
        return None
    return {"id": a.id, "display_name": a.display_name, "region": {"in": "India", "sg": "Singapore"}.get(a.region, a.region),
            "status": a.status, "status_message": a.status_message, "checks": a.checks or [],
            "number_count": None, "last_checked_at": a.last_checked_at,
            "connected_at": a.created_at, "managed_by_platform": True}
