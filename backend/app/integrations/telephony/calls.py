"""Call control: connect a number to a flow, fetch call details, list calls (with Price for reconciliation)."""
from .client import TelephonyCredentials, client, v1

TERMINAL = {"completed", "failed", "busy", "no-answer", "canceled"}


def connect_to_flow(creds: TelephonyCredentials, *, to_number: str, caller_id: str, app_id: str,
                    status_callback: str | None = None, time_limit: int = 1800, custom_field: str | None = None) -> dict:
    data = {
        "From": to_number, "CallerId": caller_id, "CallType": "trans",
        "Url": f"http://my.exotel.com/{creds.account_sid}/exoml/start_voice/{app_id}",
        "TimeLimit": str(min(time_limit, 14400)),
    }
    if status_callback:
        data["StatusCallback"] = status_callback
        data["StatusCallbackEvents[]"] = ["terminal", "answered"]
        data["StatusCallbackContentType"] = "application/json"
    if custom_field:
        data["CustomField"] = custom_field[:128]
    # Not idempotent: never auto-retry call creation.
    res = client(creds, timeout=45).json("POST", v1(creds, "/Calls/connect.json"), data=data, idempotent=False)
    return normalize_call(res.get("Call") or res)


def get_call(creds: TelephonyCredentials, call_sid: str) -> dict:
    res = client(creds).json("GET", v1(creds, f"/Calls/{call_sid}.json"))
    return normalize_call(res.get("Call") or res)


def list_calls(creds: TelephonyCredentials, date_from: str, date_to: str, page_size: int = 100,
               after: str | None = None) -> tuple[list[dict], str | None]:
    """DateCreated range must be ≤ 1 month. Returns (calls, next_cursor)."""
    params = {"DateCreated": f"gte:{date_from};lte:{date_to}", "PageSize": page_size}
    if after:
        params["After"] = after
    res = client(creds).json("GET", v1(creds, "/Calls.json"), params=params)
    calls = [normalize_call(c) for c in res.get("Calls", [])]
    nxt = (res.get("Metadata") or {}).get("NextPageUri")
    cursor = None
    if nxt and "After=" in nxt:
        cursor = nxt.split("After=", 1)[1].split("&", 1)[0]
    return calls, cursor


STATUS_MAP = {"queued": "queued", "ringing": "ringing", "in-progress": "in_progress", "completed": "completed",
              "failed": "failed", "busy": "busy", "no-answer": "no_answer", "canceled": "cancelled"}


def normalize_call(c: dict) -> dict:
    status = (c.get("Status") or "").lower()
    price = c.get("Price")
    return {
        "ref": c.get("Sid") or c.get("CallSid"), "status": STATUS_MAP.get(status, status or "unknown"),
        "raw_status": status, "from": c.get("From"), "to": c.get("To"), "direction": c.get("Direction"),
        "duration": int(c.get("Duration") or c.get("ConversationDuration") or 0),
        "price": None if price in (None, "") else str(price),
        "start_time": c.get("StartTime"), "end_time": c.get("EndTime"), "recording_url": c.get("RecordingUrl"),
        "custom_field": c.get("CustomField"),
    }
