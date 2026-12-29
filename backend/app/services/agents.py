"""Agent Studio domain logic: prompt composition, provider sync, activation checks and version snapshots.
Provider names stay inside app.integrations; this layer only sees ProviderError kinds."""
import logging
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import utcnow
from app.integrations.base import NOT_FOUND, ProviderError
from app.integrations.errors import friendly
from app.integrations.voice_ai import agents as agent_api
from app.integrations.voice_ai import client as voice_ai
from app.integrations.voice_ai import voices as voice_api
from app.models import Agent, AgentVersion, KnowledgeBase, Voice, agent_knowledge_bases
from app.services.knowledge import ready_locators

log = logging.getLogger("auralink.agents")

_VOICE_ACCOUNT_TIER: str | None = None
_VOICE_ACCOUNT_CHECKED_AT = 0.0

LANGUAGES = {
    "en": "English", "ja": "Japanese", "zh": "Chinese", "de": "German", "hi": "Hindi", "fr": "French",
    "ko": "Korean", "pt": "Portuguese", "it": "Italian", "es": "Spanish", "id": "Indonesian", "nl": "Dutch",
    "tr": "Turkish", "fil": "Filipino", "pl": "Polish", "sv": "Swedish", "bg": "Bulgarian", "ro": "Romanian",
    "ar": "Arabic", "cs": "Czech", "el": "Greek", "fi": "Finnish", "hr": "Croatian", "ms": "Malay",
    "sk": "Slovak", "da": "Danish", "uk": "Ukrainian", "ru": "Russian", "ta": "Tamil", "hu": "Hungarian",
    "no": "Norwegian", "vi": "Vietnamese", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam",
    "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi", "as": "Assamese", "or": "Odia",
    "ur": "Urdu", "sd": "Sindhi", "kok": "Konkani", "ks": "Kashmiri", "doi": "Dogri", "bhb": "Bhili",
}
# Customer-facing model tiers map to engine ids (verified against the agent config docs 2026-12).
MODEL_TIERS = {"fast": "gemini-2.5-flash", "balanced": "gpt-4o-mini", "advanced": "gpt-4o"}
DEFAULT_SETTINGS = {"personality": "", "speaking_style": "", "business_context": "", "instructions": "",
                    "data_collection": [], "model_tier": "balanced", "temperature": 0.3, "max_duration_seconds": 600,
                    "turn_timeout": 7, "silence_end_call_timeout": -1, "stability": 0.5, "similarity_boost": 0.8,
                    "speed": 1.0, "end_call_phrases": "", "fallback_message": ""}
SNAPSHOT_FIELDS = ("name", "description", "purpose", "language", "voice_id", "first_message", "system_prompt", "settings")


def merged_settings(agent: Agent) -> dict:
    return {**DEFAULT_SETTINGS, **(agent.settings or {})}


def voice_is_usable(voice: Voice | None) -> bool:
    """Check a voice against the connected ElevenLabs account before saving or syncing it."""
    if not voice or not voice.is_available:
        return False
    labels = voice.labels or {}
    if not labels.get("shared_owner_id") or labels.get("shared_added"):
        return True
    if labels.get("shared_add_blocked_reason"):
        return False
    allowed_on_free = labels.get("shared_free_users_allowed")
    global _VOICE_ACCOUNT_TIER, _VOICE_ACCOUNT_CHECKED_AT
    now = time.monotonic()
    if now - _VOICE_ACCOUNT_CHECKED_AT >= 60:
        try:
            _VOICE_ACCOUNT_TIER = (voice_ai.account().get("tier") or "").lower() or None
        except ProviderError:
            _VOICE_ACCOUNT_TIER = None
        _VOICE_ACCOUNT_CHECKED_AT = now
    if _VOICE_ACCOUNT_TIER == "free":
        return False
    if _VOICE_ACCOUNT_TIER is None and allowed_on_free is False:
        return False
    return True


def ensure_default_test_voice(db: Session, agent: Agent) -> Voice | None:
    """Give a phone test a usable default voice when an older draft has none configured."""
    configured = (merged_settings(agent).get("language_voices") or {}).get(agent.language)
    selected = db.get(Voice, configured) if configured else None
    if selected and selected.workspace_id in (None, agent.workspace_id) and voice_is_usable(selected):
        chosen = selected
    else:
        rows = list(db.scalars(select(Voice).where(
            Voice.is_available.is_(True),
            (Voice.workspace_id.is_(None) | (Voice.workspace_id == agent.workspace_id)))
            .order_by(Voice.name)))
        safe = [voice for voice in rows if not (voice.labels or {}).get("shared_owner_id")
                or (voice.labels or {}).get("shared_added")]
        compatible = [voice for voice in safe if agent.language in (
            (voice.labels or {}).get("supported_languages") or ([voice.language] if voice.language else []))]
        fallback = [voice for voice in safe if voice.language is None]
        candidates = [*compatible, *fallback, *safe]
        chosen = next((voice for voice in candidates if voice_is_usable(voice)), None)
    if chosen:
        agent.voice_id = chosen.id
        settings = dict(agent.settings or {})
        language_voices = dict(settings.get("language_voices") or {})
        language_voices[agent.language] = chosen.id
        settings["language_voices"] = language_voices
        agent.settings = settings
        db.flush()
    return chosen


def language_options(db: Session, workspace_id: str) -> list[dict[str, str]]:
    codes = set(LANGUAGES)
    for voice in db.scalars(select(Voice).where(
            Voice.is_available.is_(True), (Voice.workspace_id.is_(None) | (Voice.workspace_id == workspace_id)))):
        if voice.language:
            codes.add(voice.language)
        codes.update(code for code in (voice.labels or {}).get("supported_languages", []) if code)
    return [{"code": code, "name": LANGUAGES.get(code, code.upper())}
            for code in sorted(codes, key=lambda item: (LANGUAGES.get(item, item.upper()), item))]


def compose_prompt(agent: Agent) -> str:
    s = merged_settings(agent)
    parts = [agent.system_prompt or ""]
    if s["personality"]:
        parts.append(f"Personality: {s['personality']}.")
    if s["speaking_style"]:
        parts.append(f"Speaking style: {s['speaking_style']}.")
    if s["business_context"]:
        parts.append(f"About the business:\n{s['business_context']}")
    if s["instructions"]:
        parts.append(f"Additional instructions:\n{s['instructions']}")
    if s["fallback_message"]:
        parts.append(f"If you cannot help with a request, say: \"{s['fallback_message']}\"")
    if s["end_call_phrases"]:
        parts.append(f"End the call politely when the caller says something like: {s['end_call_phrases']}.")
    languages = list(dict.fromkeys(merged_settings(agent).get("supported_languages") or [agent.language]))
    if len(languages) > 1:
        names = ", ".join(LANGUAGES.get(code, code) for code in languages)
        parts.append(f"Your default language is {LANGUAGES.get(agent.language, agent.language)}. Speak only in these supported languages: {names}. "
                     "If the caller speaks another supported language or asks to switch, continue in that language.")
    elif agent.language != "en":
        parts.append(f"Speak in {LANGUAGES.get(agent.language, agent.language)} unless the caller prefers another language.")
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def provider_body(db: Session, agent: Agent) -> dict:
    s = merged_settings(agent)
    voice = db.get(Voice, agent.voice_id) if agent.voice_id else None
    supported_languages = list(dict.fromkeys(s.get("supported_languages") or [agent.language]))
    language_voices = s.get("language_voices") or {}
    multilingual = len(supported_languages) > 1
    tts = {"stability": s["stability"], "similarity_boost": s["similarity_boost"]}
    if multilingual:
        # Multilingual presets must select a TTS model that can speak every
        # configured language. v4 Turbo is the current Agents real-time model
        # with broad language coverage, and doesn't depend on per-language voices.
        tts["model_id"] = "eleven_v4_turbo"
    else:
        tts["speed"] = s["speed"]
    advanced = {"conversation_config": {
        "turn": {"turn_timeout": s["turn_timeout"], "silence_end_call_timeout": s["silence_end_call_timeout"]},
        "tts": tts,
        "agent": {"prompt": {"knowledge_base": ready_locators(db, agent)}},
    }}
    if multilingual:
        presets = {}
        for language in supported_languages:
            if language == agent.language:
                continue
            language_voice = db.get(Voice, language_voices.get(language)) if language_voices.get(language) else None
            tts_override = {"model_id": "eleven_v4_turbo"}
            if language_voice:
                tts_override["voice_id"] = language_voice.external_ref
            # A model override is required even when this language inherits the
            # default voice; otherwise ElevenLabs keeps its English-only TTS model.
            presets[language] = {"overrides": {"tts": tts_override}}
        advanced["conversation_config"]["language_presets"] = presets
        advanced["conversation_config"]["agent"]["prompt"]["built_in_tools"] = {
            "language_detection": {"type": "system", "name": "language_detection",
                                   "params": {"system_tool_type": "language_detection"}}
        }
    dc = {d["name"]: {"type": "string", "description": d.get("description", "")}
          for d in s["data_collection"] if d.get("name")}
    if dc:
        advanced["platform_settings"] = {"data_collection": dc}
    return agent_api.build_config(
        name=agent.name, first_message=agent.first_message, system_prompt=compose_prompt(agent),
        language=agent.language, voice_ref=voice.external_ref if voice else None,
        llm=MODEL_TIERS.get(s["model_tier"], MODEL_TIERS["balanced"]), temperature=s["temperature"],
        max_duration_seconds=s["max_duration_seconds"], advanced=advanced)


def sync(db: Session, agent: Agent) -> None:
    """Create or update the agent in the voice AI engine. Raises ProviderError."""
    voice_ids = list(dict.fromkeys([agent.voice_id, *(merged_settings(agent).get("language_voices") or {}).values()]))
    for voice_id in (item for item in voice_ids if item):
        selected = db.get(Voice, voice_id)
        labels = dict(selected.labels or {}) if selected else {}
        owner_id = labels.get("shared_owner_id")
        if selected and not voice_is_usable(selected):
            raise ProviderError("validation", "voice_ai", 422,
                                "selected shared voice cannot be added to the connected account")
        if selected and owner_id and not labels.get("shared_added"):
            source_ref = labels.get("shared_source_ref") or selected.external_ref
            selected.external_ref = voice_api.add_shared(owner_id, source_ref, selected.name)
            labels["shared_added"] = True
            selected.labels = labels
    body = provider_body(db, agent)
    if agent.external_ref:
        try:
            agent_api.update_agent(agent.external_ref, body)
        except ProviderError as e:
            # A new provider account does not contain resource IDs from the old one.
            # Recreate the agent when its stored provider reference is gone.
            if e.kind != NOT_FOUND:
                raise
            agent.external_ref = agent_api.create_agent(body)
    else:
        agent.external_ref = agent_api.create_agent(body)
    agent.sync_status, agent.sync_error, agent.last_synced_at = "synced", None, utcnow()


def sync_safely(db: Session, agent: Agent) -> bool:
    """Sync and record the outcome instead of raising. Used after saves and knowledge changes."""
    if not voice_ai.configured():
        agent.sync_status, agent.sync_error = "pending", "Voice engine not enabled on this platform yet."
        return False
    try:
        sync(db, agent)
        return True
    except ProviderError as e:
        log.warning("agent %s sync failed: %s", agent.id, e)
        message = ("The selected voice can't be used with the connected voice account. Choose another voice, then save."
                   if e.detail == "selected shared voice cannot be added to the connected account" else friendly(e))
        agent.sync_status, agent.sync_error = "failed", message[:300]
        return False


def activation_problems(db: Session, agent: Agent) -> list[str]:
    problems = []
    if not (agent.first_message or "").strip():
        problems.append("Add a greeting message.")
    if len((agent.system_prompt or "").strip()) < 20:
        problems.append("Write instructions for the agent (at least a sentence or two).")
    if not agent.voice_id:
        problems.append("Choose a voice.")
    elif not voice_is_usable(db.get(Voice, agent.voice_id)):
        problems.append("Choose a voice that is available on the connected voice account.")
    if not voice_ai.configured():
        problems.append("The voice engine isn't enabled on this platform yet. Please contact support.")
    return problems


def snapshot(agent: Agent, kb_ids: list[str]) -> dict:
    data = {f: getattr(agent, f) for f in SNAPSHOT_FIELDS}
    data["knowledge_base_ids"] = kb_ids
    return data


def kb_ids(db: Session, agent: Agent) -> list[str]:
    return list(db.scalars(select(agent_knowledge_bases.c.knowledge_base_id)
                           .where(agent_knowledge_bases.c.agent_id == agent.id)))


def save_version(db: Session, agent: Agent, user_id: str | None, note: str | None = None) -> AgentVersion:
    latest = db.scalar(select(func.max(AgentVersion.version)).where(AgentVersion.agent_id == agent.id)) or 0
    v = AgentVersion(agent_id=agent.id, version=latest + 1, snapshot=snapshot(agent, kb_ids(db, agent)),
                     created_by_id=user_id, note=note)
    agent.current_version = latest + 1
    db.add(v)
    return v


def set_knowledge_bases(db: Session, agent: Agent, ids: list[str]) -> None:
    ids = list(dict.fromkeys(ids))
    if ids:
        found = set(db.scalars(select(KnowledgeBase.id).where(KnowledgeBase.id.in_(ids))))  # tenant-filtered
        if found != set(ids):
            raise AppError("One or more knowledge bases were not found.", "validation_error", 422)
    db.execute(agent_knowledge_bases.delete().where(agent_knowledge_bases.c.agent_id == agent.id))
    for kid in ids:
        db.execute(agent_knowledge_bases.insert().values(agent_id=agent.id, knowledge_base_id=kid))


def voice_out(v: Voice | None) -> dict | None:
    if not v:
        return None
    languages = list(dict.fromkeys((v.labels or {}).get("supported_languages", []) or ([v.language] if v.language else [])))
    usable = voice_is_usable(v)
    return {"id": v.id, "name": v.name, "language": v.language, "languages": languages,
            "gender": v.gender, "accent": v.accent,
            "description": v.description, "category": "cloned" if v.is_cloned else (v.category or "library"),
            "is_cloned": v.is_cloned, "has_preview": bool(v.preview_url), "is_available": v.is_available,
            "is_usable": usable,
            "unavailable_reason": None if usable else "This voice cannot be added on the connected voice account."}


def agent_out(db: Session, agent: Agent, detail: bool = False) -> dict:
    voice = db.get(Voice, agent.voice_id) if agent.voice_id else None
    settings = merged_settings(agent)
    settings["supported_languages"] = settings.get("supported_languages") or [agent.language]
    language_voices = dict(settings.get("language_voices") or {})
    if agent.voice_id:
        language_voices.setdefault(agent.language, agent.voice_id)
    settings["language_voices"] = language_voices
    out = {"id": agent.id, "name": agent.name, "description": agent.description, "purpose": agent.purpose,
           "template_key": agent.template_key, "language": agent.language, "status": agent.status,
           "supported_languages": settings["supported_languages"], "language_voices": settings["language_voices"],
           "voice": voice_out(voice), "current_version": agent.current_version,
           "sync_status": agent.sync_status, "sync_error": agent.sync_error, "last_synced_at": agent.last_synced_at,
           "created_at": agent.created_at, "updated_at": agent.updated_at,
           "knowledge_base_ids": kb_ids(db, agent)}
    if detail:
        out.update(first_message=agent.first_message, system_prompt=agent.system_prompt,
                   settings=settings, activation_problems=activation_problems(db, agent))
    return out
