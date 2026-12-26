from decimal import Decimal

from .client import client


def list_conversations(agent_ref: str | None = None, cursor: str | None = None, page_size: int = 50,
                       after_unix: int | None = None) -> tuple[list[dict], str | None]:
    params: dict = {"page_size": min(page_size, 100)}
    if agent_ref:
        params["agent_id"] = agent_ref
    if cursor:
        params["cursor"] = cursor
    if after_unix:
        params["call_start_after_unix"] = after_unix
    data = client().json("GET", "/v1/convai/conversations", params=params)
    return data.get("conversations", []), (data.get("next_cursor") if data.get("has_more") else None)


def get_conversation(ref: str) -> dict:
    return normalize(client().json("GET", f"/v1/convai/conversations/{ref}"))


def get_audio(ref: str) -> tuple[bytes, str]:
    r = client(timeout=120).request("GET", f"/v1/convai/conversations/{ref}/audio")
    return r.content, r.headers.get("content-type", "audio/mpeg")


def normalize(c: dict) -> dict:
    meta = c.get("metadata") or {}
    analysis = c.get("analysis") or {}
    cost_fiat = meta.get("cost_fiat")
    return {
        "ref": c.get("conversation_id"), "agent_ref": c.get("agent_id"), "status": c.get("status"),
        "started_unix": meta.get("start_time_unix_secs"), "duration": int(meta.get("call_duration_secs") or 0),
        "transcript": [{"role": t.get("role"), "message": t.get("message") or "", "time": t.get("time_in_call_secs")}
                       for t in (c.get("transcript") or []) if t.get("message")],
        "summary": analysis.get("transcript_summary"),
        "successful": analysis.get("call_successful"),
        "data_collection": analysis.get("data_collection_results") or {},
        "evaluation": analysis.get("evaluation_criteria_results") or {},
        # Actual provider-reported charge (fiat) when present; credits kept separately — never conflated.
        "cost_fiat": None if cost_fiat in (None, "") else Decimal(str(cost_fiat.get("amount") if isinstance(cost_fiat, dict) else cost_fiat)),
        "cost_currency": (cost_fiat or {}).get("currency") if isinstance(cost_fiat, dict) else None,
        "charging": meta.get("charging") or {},
        "has_audio": c.get("has_audio", False),
        "termination_reason": meta.get("termination_reason") or None,
        # metadata.phone_call (exotel/twilio/sip): type, direction, phone_number_id, agent_number, external_number, call_sid
        "phone": {k: (meta.get("phone_call") or {}).get(k) for k in
                  ("direction", "phone_number_id", "agent_number", "external_number", "call_sid")} if meta.get("phone_call") else None,
    }
