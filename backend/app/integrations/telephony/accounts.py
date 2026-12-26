"""Readiness checks for the platform-managed telephony account."""
from app.core.config import settings

from ..base import AUTH, NOT_FOUND, ProviderError
from .client import REGIONS, TelephonyCredentials, client, v1
from .numbers import list_numbers


def balance(creds: TelephonyCredentials) -> dict:
    """GET /v1/Accounts/{sid}/Balance.json -> {Account: {AccountSid, BalanceData: {Balance, Currency, PricingPlan}}}"""
    data = client(creds).json("GET", v1(creds, "/Balance.json"))
    acct = data.get("Account") or data
    bal = acct.get("BalanceData") or {}
    return {"balance": bal.get("Balance"), "currency": bal.get("Currency"), "pricing_plan": bal.get("PricingPlan")}


def detect_region(creds: TelephonyCredentials) -> str | None:
    """Try the given region first, then the others. Returns the region that authenticates, or None."""
    order = [creds.region] + [r for r in REGIONS if r != creds.region]
    for region in order:
        try:
            balance(TelephonyCredentials(creds.account_sid, creds.api_key, creds.api_token, region))
            return region
        except ProviderError as e:
            if e.kind in (AUTH, NOT_FOUND):
                continue
            raise
    return None


def run_checks(creds: TelephonyCredentials) -> tuple[TelephonyCredentials, list[dict], dict]:
    """Platform-service checks. Each check: {key, label, status: pass|warn|fail|manual, message}.
    Raises ProviderError(auth) if credentials don't work in any region."""
    checks: list[dict] = []
    region = detect_region(creds)
    if region is None:
        raise ProviderError(AUTH, "telephony", 401, "credentials rejected in all regions")
    creds = TelephonyCredentials(creds.account_sid, creds.api_key, creds.api_token, region)
    checks.append({"key": "credentials", "label": "Phone service connection", "status": "pass", "message": ""})
    checks.append({"key": "region", "label": "Account region detected", "status": "pass",
                   "message": "India" if region == "in" else "Singapore"})
    capabilities: dict = {"region": region}
    try:
        bal = balance(creds)
        capabilities["balance_available"] = bal["balance"] is not None
        low = bal["balance"] is not None and float(bal["balance"]) <= 0
        checks.append({"key": "status", "label": "Phone service is active", "status": "warn" if low else "pass",
                       "message": "Phone service balance is empty — top up before placing calls." if low else ""})
    except ProviderError:
        checks.append({"key": "status", "label": "Phone service is active", "status": "warn",
                       "message": "Phone service status is temporarily unavailable."})
    try:
        nums = list_numbers(creds)
        capabilities["number_count"] = len(nums)
        checks.append({"key": "numbers", "label": "Phone inventory",
                       "status": "pass" if nums else "warn",
                       "message": "Phone inventory is ready." if nums
                       else "No phone numbers are available yet. Search from the Phone numbers page."})
    except ProviderError as e:
        checks.append({"key": "numbers", "label": "Phone inventory", "status": "warn",
                       "message": "Phone inventory is not available yet." if e.kind != "permission"
                       else "Phone inventory is not available yet."})
    checks.append({"key": "voicebot", "label": "AI calling", "status": "pass" if settings.exotel_voice_app_id else "warn",
                   "message": "Platform call flow is configured." if settings.exotel_voice_app_id
                   else "Platform call flow is being configured."})
    checks.append({"key": "concurrency", "label": "Call capacity", "status": "pass",
                   "message": "Auralink applies your plan's concurrent-call limit."})
    return creds, checks, capabilities
