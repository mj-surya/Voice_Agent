"""Business phone numbers: search and purchase managed provider numbers, route them to the voice AI engine and assign
agents. Provider identifiers never leave this layer."""
import hashlib
import logging
import re
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.errors import friendly
from app.integrations.telephony import numbers as tel_numbers
from app.integrations.voice_ai import client as voice_ai
from app.integrations.voice_ai import phone as voice_phone
from app.models import Agent, NumberAgentMapping, PhoneNumber, SystemSetting, TelephonyAccount
from app.services import connections, entitlements

log = logging.getLogger("auralink.numbers")
E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")
EXOTEL_TRIAL_NUMBER = "+919513886363"
EXOTEL_TRIAL_SETTING = "exotel_trial_voice_number"


def to_e164(raw: str | None, default_cc: str = "91") -> str | None:
    """Normalise provider/customer formats (0XXXXXXXXXX, 91XXXXXXXXXX, +91 XXXXX XXXXX) to E.164."""
    if not raw:
        return None
    digits = re.sub(r"[^\d+]", "", raw.strip())
    if digits.startswith("+"):
        out = "+" + re.sub(r"\D", "", digits)
    elif digits.startswith("00"):
        out = "+" + digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        out = f"+{default_cc}{digits[1:]}"
    elif len(digits) == 10:
        out = f"+{default_cc}{digits}"
    else:
        out = "+" + digits
    return out if E164.match(out) else None


def trial_number() -> str:
    """Configured Exotel trial caller ID, with the historical demo number as a fallback."""
    return to_e164(settings.exotel_trial_number) or EXOTEL_TRIAL_NUMBER


def require_account(db: Session) -> TelephonyAccount:
    account = connections.get_account(db)
    if not account or account.status != "verified":
        raise AppError("Auralink phone service is not ready yet.", "phone_service_unavailable", 503)
    if not account.routing_app_ref:
        raise AppError("Auralink inbound calling is not configured yet.", "phone_service_unavailable", 503)
    if not voice_ai.configured():
        raise AppError("Auralink AI calling is not configured yet.", "phone_service_unavailable", 503)
    return account


def trial_call_source_error(account: TelephonyAccount | None = None) -> str | None:
    """Return why the built-in trial caller ID cannot be offered by this deployment."""
    creds = connections.platform_credentials()
    if not creds:
        return "The phone service connection is not configured on this server."
    if creds.region not in ("in", "sg"):
        return "The shared trial caller ID is available only for supported Exotel regions."
    if not settings.exotel_voice_app_id:
        return "The Exotel voice app ID is missing from the server settings."
    if not voice_ai.configured():
        return "The AI voice service is not configured on this server."
    return None


def trial_call_source(account: TelephonyAccount | None = None) -> dict | None:
    """Expose the shared India trial caller ID when its outbound-call credentials exist."""
    if trial_call_source_error(account):
        return None
    return {"id": "trial_default", "number": trial_number(), "label": "Trial caller ID"}


def trial_phone_ref(db: Session) -> str:
    """Register Exotel's shared trial caller ID with the voice service and cache its opaque ID."""
    account = connections.get_account(db)
    error = trial_call_source_error(account)
    if error:
        raise AppError(error, "number_not_ready", 409)
    # Trial metadata in the database can predate a Render environment fix. The platform
    # credential settings are authoritative for this shared caller ID.
    creds = connections.platform_credentials()
    app_id = settings.exotel_voice_app_id
    caller_id = trial_number()
    if not creds:
        raise AppError("The phone service connection is not configured on this server.", "phone_service_unavailable", 503)
    fingerprint = hashlib.sha256(
        f"{creds.account_sid}|{creds.api_key}|{creds.api_token}|{creds.region}|{app_id}|{caller_id}".encode()
    ).hexdigest()
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == EXOTEL_TRIAL_SETTING).with_for_update())
    cached = setting.value if setting and isinstance(setting.value, dict) else {}
    if (cached.get("fingerprint") == fingerprint and cached.get("phone_number") == caller_id
            and cached.get("voice_phone_number_id")):
        return cached["voice_phone_number_id"]

    try:
        phone_ref = voice_phone.import_number(
            phone_number=caller_id, label="Trial caller ID", account_sid=creds.account_sid,
            api_key=creds.api_key, api_token=creds.api_token, api_subdomain=creds.host,
            app_id=app_id)
    except ProviderError as e:
        if e.service == "voice_ai" and "invalid_exotel_credentials" in e.detail:
            raise AppError("The calling account credentials configured for trial calls were rejected. "
                           "Check the account SID, API key, and API token in the server settings.",
                           "phone_credentials_invalid", 502) from e
        from app.integrations.errors import to_app_error
        raise to_app_error(e) from e
    if setting:
        old_ref = cached.get("voice_phone_number_id")
        setting.value = {"fingerprint": fingerprint, "phone_number": caller_id,
                         "voice_phone_number_id": phone_ref}
        if old_ref and old_ref != phone_ref:
            try:
                voice_phone.remove_number(old_ref)
            except ProviderError as e:
                if e.kind != "not_found":
                    log.warning("could not remove stale Exotel trial caller ID from voice service: %s", e)
    else:
        db.add(SystemSetting(key=EXOTEL_TRIAL_SETTING,
                             value={"fingerprint": fingerprint, "phone_number": caller_id,
                                    "voice_phone_number_id": phone_ref}))
    db.flush()
    return phone_ref


def available(db: Session, country: str = "IN", number_type: str = "Landline", region: str | None = None,
              contains: str | None = None) -> list[dict]:
    """Return numbers currently available to buy from Auralink's provider account."""
    account = require_account(db)
    try:
        items = tel_numbers.list_available(connections.credentials_for(db, account), country, number_type,
                                           region=region, contains=contains)
    except ProviderError as e:
        if e.kind == "not_found":
            return []  # The provider uses 404 to mean that no number matches the filters.
        from app.integrations.errors import to_app_error
        raise to_app_error(e)
    out = []
    for it in items:
        e164 = to_e164(it["number"])
        if not e164:
            continue
        out.append({"number": e164, "label": it.get("friendly_name") or None, "region": it.get("region"),
                    "country": it.get("country") or country.upper(), "number_type": it.get("number_type") or number_type,
                    "voice": it.get("voice", True),
                    "rental_price": it.get("rental_price"), "one_time_price": it.get("one_time_price"),
                    "currency": it.get("currency") or {"in": "INR", "sg": "SGD"}.get(account.region, "") or None})
    return out


def purchase(db: Session, *, number: str, country: str, number_type: str, region: str | None,
             label: str | None) -> PhoneNumber:
    account = require_account(db)
    e164 = to_e164(number)
    if not e164:
        raise AppError("Choose a valid phone number from the available list.", "validation_error", 422)
    # The purchase request can create a provider-side charge, so check capacity before contacting Exotel.
    from app.models import Workspace
    workspace = db.get(Workspace, account.workspace_id)
    lim, use = entitlements.limits(db, workspace), entitlements.usage(db, workspace)
    if use["numbers"] + 1 > lim["max_numbers"]:
        raise AppError(f"Your plan allows {lim['max_numbers']} numbers. Upgrade your plan or contact us to add more.",
                       "limit_reached", 402)
    try:
        catalogue = tel_numbers.list_available(connections.credentials_for(db, account), country, number_type,
                                               region=region, contains=e164[-7:])
    except ProviderError as e:
        from app.integrations.errors import to_app_error
        raise to_app_error(e)
    match = next((item for item in catalogue if to_e164(item.get("number")) == e164 and item.get("voice", True)), None)
    if not match:
        raise AppError("That number is no longer available. Search again and choose another number.", "number_unavailable", 409)
    if db.scalar(select(PhoneNumber.id).where(PhoneNumber.e164 == e164, PhoneNumber.status != "released")):
        raise AppError("That number is already assigned to a workspace.", "number_unavailable", 409)
    creds = connections.credentials_for(db, account)
    voice_url = tel_numbers.flow_url(creds, account.routing_app_ref)
    try:
        remote = tel_numbers.purchase_number(creds, e164, label, voice_url=voice_url)
    except ProviderError as e:
        from app.integrations.errors import to_app_error
        raise to_app_error(e)
    purchased = to_e164(remote.get("number")) or e164
    try:
        n = PhoneNumber(workspace_id=account.workspace_id, telephony_account_id=account.id, e164=purchased,
                        friendly_name=(label or remote.get("friendly_name") or purchased)[:120],
                        country=(remote.get("country") or country).upper(), status="inactive",
                        routing_status="not_configured", external_ref=remote.get("ref"),
                        purchase_cost=_decimal(remote.get("one_time_price") or match.get("one_time_price")),
                        monthly_rental_cost=_decimal(remote.get("rental_price") or match.get("rental_price")),
                        cost_currency=(remote.get("currency") or match.get("currency") or "")[:3] or None)
        db.add(n)
        db.flush()
        configure_routing(db, n)
    except Exception:
        db.rollback()
        remote_ref = remote.get("ref")
        if remote_ref:
            try:
                tel_numbers.release_number(creds, remote_ref)
            except ProviderError:
                log.exception("compensating release failed for a number purchase")
        raise
    return n


def _decimal(value: str | None) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
        return amount if amount >= 0 else None
    except InvalidOperation:
        return None


def compensate_purchase(provider_ref: str) -> None:
    """Release a provider number if its purchase could not be committed locally."""
    creds = connections.platform_credentials()
    if not creds:
        return
    try:
        tel_numbers.release_number(creds, provider_ref)
    except ProviderError as e:
        if e.kind != "not_found":
            log.exception("compensating provider release failed after a local purchase error")



def mapping(db: Session, number: PhoneNumber) -> NumberAgentMapping | None:
    return db.scalar(select(NumberAgentMapping).where(NumberAgentMapping.phone_number_id == number.id,
                                                      NumberAgentMapping.is_active.is_(True)))


def configure_routing(db: Session, number: PhoneNumber) -> bool:
    """Point the number at Auralink's platform AI call flow and register it with the voice AI engine.
    Records the outcome on the number; never raises for provider failures."""
    account = db.get(TelephonyAccount, number.telephony_account_id) if number.telephony_account_id else None
    if not account or not account.routing_app_ref:
        number.routing_status, number.routing_error = "not_configured", "Auralink's phone service is still being configured."
        return False
    if not voice_ai.configured():
        number.routing_status, number.routing_error = "not_configured", "The voice engine isn't enabled on this platform yet."
        return False
    creds = connections.credentials_for(db, account)
    m = mapping(db, number)
    agent = db.get(Agent, m.agent_id) if m else None
    try:
        tel_numbers.assign_flow(creds, number.external_ref, account.routing_app_ref)
        if not number.voice_link_ref:
            number.voice_link_ref = voice_phone.import_number(
                phone_number=number.e164, label=(number.friendly_name or number.e164)[:100], account_sid=creds.account_sid,
                api_key=creds.api_key, api_token=creds.api_token, api_subdomain=creds.host,
                app_id=account.routing_app_ref, agent_ref=agent.external_ref if agent else None)
        else:
            voice_phone.assign_agent(number.voice_link_ref, agent.external_ref if agent else None)
        number.routing_status, number.routing_error = "ready", None
    except ProviderError as e:
        log.warning("routing for number %s failed: %s", number.id, e)
        number.routing_status, number.routing_error = "failed", friendly(e)[:300]
    number.last_synced_at = utcnow()
    return number.routing_status == "ready"


def assign(db: Session, number: PhoneNumber, agent: Agent | None, direction: str = "both") -> None:
    for m in db.scalars(select(NumberAgentMapping).where(NumberAgentMapping.phone_number_id == number.id)):
        db.delete(m)
    db.flush()
    if agent:
        db.add(NumberAgentMapping(phone_number_id=number.id, agent_id=agent.id, direction=direction))
        db.flush()
    configure_routing(db, number)
    number.status = "active" if agent and number.routing_status == "ready" else "inactive"


def release(db: Session, number: PhoneNumber) -> None:
    """Release the rented number and detach its AI routing."""
    account = db.get(TelephonyAccount, number.telephony_account_id) if number.telephony_account_id else None
    if number.voice_link_ref and voice_ai.configured():
        try:
            voice_phone.remove_number(number.voice_link_ref)
        except ProviderError as e:
            if e.kind != "not_found":
                from app.integrations.errors import to_app_error
                raise to_app_error(e)
    if account and number.external_ref:
        try:
            tel_numbers.release_number(connections.credentials_for(db, account), number.external_ref)
        except ProviderError as e:
            if e.kind != "not_found":
                from app.integrations.errors import to_app_error
                raise to_app_error(e)
    for m in db.scalars(select(NumberAgentMapping).where(NumberAgentMapping.phone_number_id == number.id)):
        db.delete(m)
    number.status, number.routing_status, number.voice_link_ref = "released", "not_configured", None


def number_out(db: Session, n: PhoneNumber) -> dict:
    m = mapping(db, n)
    agent = db.get(Agent, m.agent_id) if m else None
    return {"id": n.id, "number": n.e164, "label": n.friendly_name, "country": n.country, "status": n.status,
            "routing_status": n.routing_status, "routing_error": n.routing_error, "last_synced_at": n.last_synced_at,
            "agent": {"id": agent.id, "name": agent.name, "status": agent.status} if agent else None,
            "direction": m.direction if m else None, "can_inbound": n.can_inbound, "can_outbound": n.can_outbound,
            "purchase_cost": str(n.purchase_cost) if n.purchase_cost is not None else None,
            "monthly_rental_cost": str(n.monthly_rental_cost) if n.monthly_rental_cost is not None else None,
            "cost_currency": n.cost_currency,
            "created_at": n.created_at}
