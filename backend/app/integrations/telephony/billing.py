"""Actual telephony costs: per-call Price from the call list API (basis=provider_api) and account balance."""
from decimal import Decimal, InvalidOperation

from .calls import list_calls
from .client import TelephonyCredentials


def call_costs(creds: TelephonyCredentials, date_from: str, date_to: str, max_pages: int = 50) -> list[dict]:
    out, cursor = [], None
    for _ in range(max_pages):
        calls, cursor = list_calls(creds, date_from, date_to, after=cursor)
        for c in calls:
            if c["price"] is None:
                continue
            try:
                amount = Decimal(c["price"])
            except InvalidOperation:
                continue
            out.append({"ref": c["ref"], "amount": amount, "duration": c["duration"], "direction": c["direction"],
                        "start_time": c["start_time"]})
        if not cursor:
            break
    return out
