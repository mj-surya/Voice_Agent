"""Turn provider analysis output into Auralink's structured post-call report."""


def build_report(conv: dict) -> dict:
    dc = conv.get("data_collection") or {}
    extracted = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in dc.items()}
    successful = conv.get("successful")
    return {
        "summary": conv.get("summary"),
        "outcome": {"success": "successful", "failure": "unsuccessful"}.get(successful, "unknown"),
        "extracted": extracted,
        "evaluation": {k: (v.get("result") if isinstance(v, dict) else v) for k, v in (conv.get("evaluation") or {}).items()},
        "intent": extracted.get("intent"),
        "sentiment": extracted.get("sentiment"),
        "follow_up_required": bool(extracted.get("follow_up_required")),
    }
