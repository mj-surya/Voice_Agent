"""Voice AI engine client (platform-level key). Docs verified 2026-12 (docs/internal/PROVIDER_API_NOTES.md)."""
from app.core.config import settings

from ..base import NOT_CONFIGURED, HttpClient, ProviderError


def configured() -> bool:
    return bool(settings.voice_ai_api_key)


def client(timeout: float = 60.0) -> HttpClient:
    if not configured():
        raise ProviderError(NOT_CONFIGURED, "voice_ai", None, "voice AI key not set")
    return HttpClient("voice_ai", settings.voice_ai_base_url, headers={"xi-api-key": settings.voice_ai_api_key},
                      timeout=timeout)


def account() -> dict:
    data = client().json("GET", "/v1/user")
    sub = data.get("subscription") or {}
    return {"tier": sub.get("tier"), "character_count": sub.get("character_count"),
            "character_limit": sub.get("character_limit"), "status": sub.get("status")}
