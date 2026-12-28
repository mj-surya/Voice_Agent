"""Voice catalogue: platform voices are synced from the voice AI engine into the voices table (workspace_id NULL);
cloned voices belong to one workspace. Upstream identifiers and preview URLs never leave the backend."""
import logging
import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.integrations.voice_ai import voices as voice_api
from app.models import Agent, SystemSetting, Voice

log = logging.getLogger("auralink.voices")
MAX_PAGES = 10
CATALOGUE_VERSION = 3
CATALOGUE_KEY = "voice_catalogue"

LANGUAGE_CODES = {
    "english": "en", "japanese": "ja", "chinese": "zh", "mandarin chinese": "zh", "german": "de",
    "hindi": "hi", "french": "fr", "korean": "ko", "portuguese": "pt", "italian": "it",
    "spanish": "es", "indonesian": "id", "dutch": "nl", "turkish": "tr", "filipino": "fil",
    "polish": "pl", "swedish": "sv", "bulgarian": "bg", "romanian": "ro", "arabic": "ar",
    "czech": "cs", "greek": "el", "finnish": "fi", "croatian": "hr", "malay": "ms",
    "slovak": "sk", "danish": "da", "ukrainian": "uk", "russian": "ru", "tamil": "ta",
    "hungarian": "hu", "norwegian": "no", "vietnamese": "vi", "telugu": "te", "kannada": "kn",
    "malayalam": "ml", "marathi": "mr", "bengali": "bn", "gujarati": "gu", "punjabi": "pa",
    "assamese": "as", "odia": "or", "oriya": "or", "urdu": "ur", "sindhi": "sd", "konkani": "kok",
    "kashmiri": "ks", "dogri": "doi", "bhili": "bhb",
}


def _language_code(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    value = raw.strip().lower().replace("_", "-")
    if value in LANGUAGE_CODES:
        return LANGUAGE_CODES[value]
    base = value.split("-", 1)[0].strip()
    if re.fullmatch(r"[a-z]{2,3}", base):
        return base
    return LANGUAGE_CODES.get(value.split("(", 1)[0].strip())


def _upsert(db: Session, existing: dict[str, Voice], item: dict, *, include_cloned: bool = False) -> bool:
    ref = item.get("ref")
    if not ref or (item.get("category") == "cloned" and not include_cloned):
        return False
    voice = existing.get(ref)
    if voice is None:
        voice = Voice(workspace_id=None, external_ref=ref)
        db.add(voice)
        existing[ref] = voice
    voice.name = (item.get("name") or "Voice")[:120]
    voice.language = _language_code(item.get("language"))
    voice.gender = (item.get("gender") or None) and item["gender"][:16]
    voice.accent = (item.get("accent") or None) and item["accent"][:60]
    voice.description = (item.get("description") or None) and item["description"][:300]
    labels = {k: str(val)[:60] for k, val in (item.get("labels") or {}).items()
              if k in ("age", "use_case", "descriptive")}
    labels.update({k: val for k, val in (voice.labels or {}).items()
                   if k in ("shared_owner_id", "shared_source_ref", "shared_added",
                            "shared_free_users_allowed", "shared_add_blocked_reason")})
    language_codes = list(dict.fromkeys(_language_code(code) for code in (item.get("languages") or [])
                                        if _language_code(code)))
    if voice.labels and voice.labels.get("supported_languages"):
        language_codes = list(dict.fromkeys([*voice.labels["supported_languages"], *language_codes]))
    if voice.language and voice.language not in language_codes:
        language_codes.insert(0, voice.language)
    if language_codes:
        labels["supported_languages"] = language_codes
    if item.get("public_owner_id"):
        labels.update(shared_owner_id=str(item["public_owner_id"])[:128], shared_source_ref=ref,
                      shared_free_users_allowed=item.get("free_users_allowed"),
                      shared_add_blocked_reason=(str(item["add_blocked_reason"])[:100]
                                                 if item.get("add_blocked_reason") else None))
    voice.labels = labels
    voice.preview_url = item.get("preview_url")
    voice.category = (item.get("category") or "library")[:30]
    voice.is_available = True
    return True


def upsert_shared_page(db: Session, items: list[dict]) -> list[Voice]:
    """Persist the currently browsed public library page so selected voices can be used by agents."""
    existing: dict[str, Voice] = {}
    for voice in db.scalars(select(Voice).where(Voice.workspace_id.is_(None))):
        existing[voice.external_ref] = voice
        if voice.labels and voice.labels.get("shared_source_ref"):
            existing[voice.labels["shared_source_ref"]] = voice
    result = []
    for item in items:
        if _upsert(db, existing, item, include_cloned=True):
            result.append(existing[item["ref"]])
    db.flush()
    return result


def _mark_catalogue_sync(db: Session, key: str = CATALOGUE_KEY, version: int = CATALOGUE_VERSION) -> None:
    marker = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if marker:
        marker.value = {"version": version}
    else:
        db.add(SystemSetting(key=key, value={"version": version}))
    db.flush()


def sync_catalogue(db: Session) -> dict:
    """Fetch premade/library voices available to the platform account and upsert them. Raises ProviderError."""
    seen, token, created, updated = set(), None, 0, 0
    existing = {v.external_ref: v for v in db.scalars(select(Voice).where(Voice.workspace_id.is_(None)))}
    for _ in range(MAX_PAGES):
        items, token = voice_api.search(page_size=100, next_page_token=token)
        for it in items:
            ref = it.get("ref")
            if not ref or it.get("category") == "cloned":
                continue  # account-level clones are not platform catalogue voices
            seen.add(ref)
            is_new = ref not in existing
            if _upsert(db, existing, it):
                created += int(is_new)
                updated += int(not is_new)
        if not token:
            break
    removed = 0
    for ref, v in existing.items():
        if not (v.labels or {}).get("shared_owner_id") and ref not in seen and v.is_available:
            v.is_available, removed = False, removed + 1  # keep row so agents referencing it don't break
    _mark_catalogue_sync(db)
    return {"created": created, "updated": updated, "unavailable": removed}


def sync_language_catalogue(db: Session, language: str) -> int:
    """Load account and shared library voices for one language without pulling the full catalogue."""
    existing = {}
    for voice in db.scalars(select(Voice).where(Voice.workspace_id.is_(None))):
        existing[voice.external_ref] = voice
        if voice.labels and voice.labels.get("shared_source_ref"):
            existing[voice.labels["shared_source_ref"]] = voice
    from app.integrations.base import ProviderError
    count = 0
    token = None
    for _ in range(MAX_PAGES):
        items, token = voice_api.search(page_size=100, next_page_token=token, language=language)
        for item in items:
            if _upsert(db, existing, item):
                count += 1
        if not token:
            break
    try:
        for page in range(MAX_PAGES):
            items, has_more, _total = voice_api.search_shared(language, page=page, page_size=100)
            for item in items:
                if _upsert(db, existing, item, include_cloned=True):
                    count += 1
            if not has_more:
                break
    except ProviderError as e:
        log.info("shared voice catalogue unavailable for %s (%s)", language, e.kind)
    _mark_catalogue_sync(db, f"voice_catalogue_language_{language}")
    return count


def visible_query(workspace_id: str):
    return select(Voice).where(Voice.is_available.is_(True),
                               or_(Voice.workspace_id.is_(None), Voice.workspace_id == workspace_id))


def usage_counts(db: Session, workspace_id: str) -> dict[str, int]:
    rows = db.execute(select(Agent.voice_id, func.count()).where(Agent.voice_id.is_not(None))
                      .group_by(Agent.voice_id)).all()  # Agent is tenant-filtered
    return {vid: n for vid, n in rows}


def ensure_catalogue(db: Session, language: str | None = None) -> None:
    """Populate the platform catalogue on first use. Silent if the engine is unavailable."""
    from app.integrations.base import ProviderError
    from app.integrations.voice_ai import client as voice_ai
    if not voice_ai.configured():
        return
    marker = db.scalar(select(SystemSetting).where(SystemSetting.key == CATALOGUE_KEY))
    needs_full_sync = (not marker or (marker.value or {}).get("version") != CATALOGUE_VERSION
                       or not db.scalar(select(func.count()).select_from(Voice).where(Voice.workspace_id.is_(None))))
    try:
        if needs_full_sync:
            sync_catalogue(db)
        # Public voices are fetched on demand by page and filter. The upstream library
        # has tens of thousands of entries, so importing it here would time out.
        db.flush()
    except ProviderError as e:
        log.warning("voice catalogue sync failed: %s", e)
