from ..base import HttpClient
from .client import client


def _norm(v: dict) -> dict:
    labels = v.get("labels") or {}
    verification = v.get("voice_verification") or {}
    verified_languages = v.get("verified_languages") or []
    languages = list(dict.fromkeys(item.get("language") for item in verified_languages
                                   if isinstance(item, dict) and item.get("language")))
    verified_language = languages[0] if languages else None
    return {"ref": v.get("voice_id"), "name": v.get("name"), "category": v.get("category"),
            "language": (labels.get("language") or verified_language or verification.get("language")
                         or v.get("language")),
            "languages": languages,
            "gender": labels.get("gender"), "accent": labels.get("accent"),
            "description": v.get("description") or labels.get("description"), "labels": labels,
            "preview_url": v.get("preview_url"),
            "free_users_allowed": v.get("free_users_allowed"),
            "add_blocked_reason": v.get("add_blocked_reason")}


def search(query: str | None = None, page_size: int = 50, next_page_token: str | None = None,
           voice_type: str | None = None, language: str | None = None) -> tuple[list[dict], str | None]:
    params: dict = {"page_size": min(max(page_size, 1), 100)}
    if query:
        params["search"] = query
    if next_page_token:
        params["next_page_token"] = next_page_token
    if voice_type:
        params["voice_type"] = voice_type
    if language:
        params["language"] = [language]
    data = client().json("GET", "/v2/voices", params=params)
    return [_norm(v) for v in data.get("voices", [])], (data.get("next_page_token") if data.get("has_more") else None)


def search_shared(language: str | None = None, page: int = 0, page_size: int = 100,
                  query: str | None = None, gender: str | None = None) -> tuple[list[dict], bool, int]:
    """Search a page of the public Voice Library, optionally filtered by language."""
    params: dict = {"page": max(page, 0), "page_size": min(max(page_size, 1), 100)}
    if language:
        params["language"] = language
    if query:
        params["search"] = query
    if gender:
        params["gender"] = gender
    data = client().json("GET", "/v1/shared-voices", params=params)
    items = []
    for voice in data.get("voices", []):
        item = _norm(voice)
        item.update(language=voice.get("language") or item["language"],
                    gender=voice.get("gender") or item["gender"],
                    accent=voice.get("accent") or item["accent"],
                    description=voice.get("description") or item["description"],
                    public_owner_id=voice.get("public_owner_id"),
                    free_users_allowed=voice.get("free_users_allowed"),
                    add_blocked_reason=voice.get("add_blocked_reason"))
        items.append(item)
    total = int(data.get("total_count") or 0)
    if not total:
        size = min(max(page_size, 1), 100)
        total = (page + 1) * size + 1 if data.get("has_more") else page * size + len(items)
    return items, bool(data.get("has_more")), total


def add_shared(public_owner_id: str, voice_ref: str, voice_name: str) -> str:
    """Add a shared Voice Library voice to the platform account so agents can use it."""
    result = client().json("POST", f"/v1/voices/add/{public_owner_id}/{voice_ref}",
                           json={"new_name": voice_name[:80], "bookmarked": True})
    return result["voice_id"]


def preview_speech(voice_ref: str, text: str, model_id: str = "eleven_flash_v2_5") -> bytes:
    r = client().request("POST", f"/v1/text-to-speech/{voice_ref}", json={"text": text[:500], "model_id": model_id},
                         headers={"Accept": "audio/mpeg"}, idempotent=True)
    return r.content


def fetch_preview(preview_url: str) -> bytes:
    """Download a catalogue preview sample server-side so the browser never sees the upstream URL."""
    if not preview_url.startswith("https://"):
        raise ValueError("preview url must be https")
    return HttpClient("voice_ai", "", timeout=30).request("GET", preview_url).content


def clone(name: str, samples: list[tuple[str, bytes, str]], description: str | None = None,
          remove_background_noise: bool = True) -> dict:
    """Instant voice clone (POST /v1/voices/add, multipart). Returns {ref, requires_verification}."""
    data = {"name": name, "remove_background_noise": str(remove_background_noise).lower()}
    if description:
        data["description"] = description
    files = [("files", (fn, content, mime)) for fn, content, mime in samples]
    r = client(timeout=180).json("POST", "/v1/voices/add", data=data, files=files)
    return {"ref": r["voice_id"], "requires_verification": bool(r.get("requires_verification"))}


def delete(voice_ref: str) -> None:
    client().request("DELETE", f"/v1/voices/{voice_ref}")
