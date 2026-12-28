from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError, NotFound
from app.integrations.base import ProviderError
from app.integrations.errors import to_app_error
from app.integrations.voice_ai import agents as agent_api
from app.integrations.voice_ai import client as voice_ai
from app.integrations.voice_ai import voices as voice_api
from app.models import Agent, AgentTestSession, AgentVersion, Voice
from app.services import agents as svc
from app.services import audit, entitlements, templates

router = APIRouter(prefix="/agents", tags=["agents"])
VIEW, MANAGE, PLACE = (require_permission("agents.view"), require_permission("agents.manage"),
                       require_permission("calls.place"))
Lang = str


class DataItem(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    description: str = Field(default="", max_length=300)


class SettingsIn(BaseModel):
    personality: str = Field(default="", max_length=300)
    speaking_style: str = Field(default="", max_length=300)
    business_context: str = Field(default="", max_length=8000)
    instructions: str = Field(default="", max_length=8000)
    data_collection: list[DataItem] = Field(default_factory=list, max_length=20)
    model_tier: Literal["fast", "balanced", "advanced"] = "balanced"
    temperature: float = Field(default=0.3, ge=0, le=1)
    max_duration_seconds: int = Field(default=600, ge=60, le=3600)
    turn_timeout: float = Field(default=7, ge=1, le=30)
    silence_end_call_timeout: float = Field(default=-1, ge=-1, le=600)
    stability: float = Field(default=0.5, ge=0, le=1)
    similarity_boost: float = Field(default=0.8, ge=0, le=1)
    speed: float = Field(default=1.0, ge=0.7, le=1.2)
    end_call_phrases: str = Field(default="", max_length=500)
    fallback_message: str = Field(default="", max_length=300)


class AgentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    purpose: str | None = Field(default=None, max_length=200)
    language: Lang = Field(default="en", pattern=r"^[a-z]{2,3}$")
    supported_languages: list[Lang] | None = Field(default=None, min_length=1, max_length=32)
    language_voices: dict[Lang, str] | None = Field(default=None, max_length=32)
    voice_id: str | None = None
    first_message: str | None = Field(default=None, max_length=1000)
    system_prompt: str | None = Field(default=None, max_length=20000)
    settings: SettingsIn = Field(default_factory=SettingsIn)
    knowledge_base_ids: list[str] = Field(default_factory=list, max_length=20)
    version_note: str | None = Field(default=None, max_length=200)


class CreateIn(BaseModel):
    template_key: str | None = None
    name: str | None = Field(default=None, min_length=2, max_length=120)


def _agent(ctx: WorkspaceContext, agent_id: str) -> Agent:
    a = ctx.db.get(Agent, agent_id)
    if not a or a.workspace_id != ctx.workspace_id:
        raise NotFound("Agent")
    return a


def _check_voice(ctx: WorkspaceContext, voice_id: str | None) -> None:
    if not voice_id:
        return
    v = ctx.db.get(Voice, voice_id)
    if not v or (v.workspace_id not in (None, ctx.workspace_id)) or not v.is_available:
        raise AppError("Choose a voice from the voice library.", "validation_error", 422,
                       {"fields": {"voice_id": "Choose a voice from the voice library."}})
    if not svc.voice_is_usable(v):
        message = "This voice is not available on the connected voice account. Choose another voice."
        raise AppError(message, "validation_error", 422, {"fields": {"voice_id": message}})


def _default_voice(ctx: WorkspaceContext, language: str) -> str | None:
    from app.services.voices import ensure_catalogue
    ensure_catalogue(ctx.db)
    # New drafts start with an account-owned voice. A shared library voice may need
    # an explicit add operation and can be blocked by the platform account's plan.
    voices = list(ctx.db.scalars(select(Voice).where(
        Voice.workspace_id.is_(None), Voice.is_available.is_(True)).order_by(Voice.name)))
    safe = [voice for voice in voices if not (voice.labels or {}).get("shared_owner_id")
            or (voice.labels or {}).get("shared_added")]
    preferred = [voice for voice in safe if voice.language in (language, None)]
    return (preferred or safe)[0].id if (preferred or safe) else None


@router.get("/templates")
def list_templates(ctx: WorkspaceContext = Depends(VIEW)):
    business = ctx.workspace.name
    return [{k: v for k, v in templates.render(t, business).items()} for t in templates.TEMPLATES]


@router.get("/options")
def options(ctx: WorkspaceContext = Depends(VIEW)):
    return {"languages": svc.language_options(ctx.db, ctx.workspace_id),
            "model_tiers": [{"key": "fast", "name": "Fast", "description": "Lowest latency, best for simple flows"},
                            {"key": "balanced", "name": "Balanced", "description": "Good quality and speed (recommended)"},
                            {"key": "advanced", "name": "Advanced", "description": "Best reasoning for complex conversations"}],
            "engine_ready": voice_ai.configured()}


@router.get("")
def list_agents(ctx: WorkspaceContext = Depends(VIEW)):
    rows = ctx.db.scalars(select(Agent).order_by(Agent.created_at.desc()))
    return [svc.agent_out(ctx.db, a) for a in rows]


@router.post("", status_code=201)
def create_agent(body: CreateIn, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    entitlements.ensure_capacity(ctx.db, ctx.workspace, "agents")
    if body.template_key:
        t = templates.BY_KEY.get(body.template_key)
        if not t:
            raise AppError("That template doesn't exist.", "validation_error", 422)
        t = templates.render(t, ctx.workspace.name)
        a = Agent(name=body.name or t["name"], purpose=t["purpose"], template_key=t["key"], first_message=t["first_message"],
                  system_prompt=t["system_prompt"],
                  settings={**svc.DEFAULT_SETTINGS, "personality": t["personality"], "speaking_style": t["speaking_style"],
                            "data_collection": t["data_collection"]})
    else:
        a = Agent(name=body.name or "New agent", settings=dict(svc.DEFAULT_SETTINGS))
    a.voice_id = _default_voice(ctx, a.language)
    ctx.db.add(a)
    ctx.db.flush()
    svc.save_version(ctx.db, a, ctx.user.id, "Created")
    svc.sync_safely(ctx.db, a)
    audit.record(ctx.db, "agent.created", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=a.id, details={"template": body.template_key}, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


@router.get("/{agent_id}")
def get_agent(agent_id: str, ctx: WorkspaceContext = Depends(VIEW)):
    return svc.agent_out(ctx.db, _agent(ctx, agent_id), detail=True)


@router.put("/{agent_id}")
def update_agent(agent_id: str, body: AgentIn, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    _check_voice(ctx, body.voice_id)
    previous_settings = svc.merged_settings(a)
    supported_languages = body.supported_languages
    if supported_languages is None:
        supported_languages = [body.language]
    else:
        supported_languages = list(dict.fromkeys(supported_languages))
    if body.language not in supported_languages:
        raise AppError("The default language must also be supported by this agent.", "validation_error", 422,
                       {"fields": {"supported_languages": "Include the default language."}})
    available_languages = {item["code"] for item in svc.language_options(ctx.db, ctx.workspace_id)}
    unsupported = [code for code in supported_languages if code not in available_languages]
    if unsupported:
        raise AppError("Choose languages supported by the voice service.", "validation_error", 422,
                       {"fields": {"supported_languages": "One or more languages are not available."}})
    language_voices = dict(body.language_voices if body.language_voices is not None
                           else previous_settings.get("language_voices") or {})
    if body.voice_id:
        language_voices[body.language] = body.voice_id
    elif body.language == a.language:
        language_voices.pop(body.language, None)
    language_voices = {code: voice_id for code, voice_id in language_voices.items() if code in supported_languages}
    for voice_id in language_voices.values():
        _check_voice(ctx, voice_id)
    for f in ("name", "description", "purpose", "language", "voice_id", "first_message", "system_prompt"):
        setattr(a, f, getattr(body, f))
    a.name = a.name.strip()
    a.settings = body.settings.model_dump()
    a.settings["supported_languages"] = supported_languages
    a.settings["language_voices"] = language_voices
    svc.set_knowledge_bases(ctx.db, a, body.knowledge_base_ids)
    ctx.db.flush()
    svc.save_version(ctx.db, a, ctx.user.id, body.version_note)
    synced = svc.sync_safely(ctx.db, a)
    if a.status == "active" and svc.activation_problems(ctx.db, a):
        a.status = "inactive"  # an active agent must stay valid
    audit.record(ctx.db, "agent.updated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=a.id, details={"version": a.current_version, "synced": synced}, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


@router.post("/{agent_id}/duplicate", status_code=201)
def duplicate(agent_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    src = _agent(ctx, agent_id)
    entitlements.ensure_capacity(ctx.db, ctx.workspace, "agents")
    a = Agent(name=f"{src.name} (copy)"[:120], description=src.description, purpose=src.purpose,
              template_key=src.template_key, language=src.language, voice_id=src.voice_id,
              first_message=src.first_message, system_prompt=src.system_prompt, settings=dict(src.settings or {}))
    ctx.db.add(a)
    ctx.db.flush()
    svc.set_knowledge_bases(ctx.db, a, svc.kb_ids(ctx.db, src))
    svc.save_version(ctx.db, a, ctx.user.id, f"Duplicated from {src.name}"[:200])
    svc.sync_safely(ctx.db, a)  # a fresh engine agent from our config, not a provider-side copy
    audit.record(ctx.db, "agent.duplicated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=a.id, details={"source": src.id}, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


@router.post("/{agent_id}/activate")
def activate(agent_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    problems = svc.activation_problems(ctx.db, a)
    if problems:
        raise AppError("This agent isn't ready to go live yet.", "agent_not_ready", 409, {"problems": problems})
    if a.sync_status != "synced" and not svc.sync_safely(ctx.db, a):
        ctx.db.commit()
        raise AppError(a.sync_error or "We couldn't publish this agent. Please try again.", "agent_sync_failed", 502)
    a.status = "active"
    audit.record(ctx.db, "agent.activated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=a.id, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


@router.post("/{agent_id}/deactivate")
def deactivate(agent_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    a.status = "inactive"
    audit.record(ctx.db, "agent.deactivated", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=a.id, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


@router.post("/{agent_id}/sync")
def resync(agent_id: str, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    ok = svc.sync_safely(ctx.db, a)
    ctx.db.commit()
    if not ok:
        raise AppError(a.sync_error or "We couldn't publish this agent.", "agent_sync_failed",
                       409 if a.sync_status == "pending" else 502)
    return svc.agent_out(ctx.db, a, detail=True)


@router.delete("/{agent_id}")
def delete(agent_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    if a.status == "active":
        raise AppError("Deactivate the agent before deleting it.", "conflict", 409)
    ref = a.external_ref
    ctx.db.delete(a)
    audit.record(ctx.db, "agent.deleted", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="agent",
                 target_id=agent_id, details={"name": a.name}, request=request)
    ctx.db.commit()
    if ref and voice_ai.configured():
        try:
            agent_api.delete_agent(ref)
        except ProviderError:
            pass  # local delete already done; orphaned engine agent is harmless
    return {"message": "Agent deleted."}


@router.get("/{agent_id}/versions")
def versions(agent_id: str, ctx: WorkspaceContext = Depends(VIEW)):
    a = _agent(ctx, agent_id)
    rows = ctx.db.scalars(select(AgentVersion).where(AgentVersion.agent_id == a.id).order_by(AgentVersion.version.desc()))
    return [{"version": v.version, "note": v.note, "created_at": v.created_at, "created_by_id": v.created_by_id,
             "is_current": v.version == a.current_version, "snapshot": v.snapshot} for v in rows]


@router.post("/{agent_id}/versions/{version}/restore")
def restore(agent_id: str, version: int, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    a = _agent(ctx, agent_id)
    v = ctx.db.scalar(select(AgentVersion).where(AgentVersion.agent_id == a.id, AgentVersion.version == version))
    if not v:
        raise NotFound("Version")
    snap = v.snapshot
    for f in svc.SNAPSHOT_FIELDS:
        if f in snap:
            setattr(a, f, snap[f])
    if a.voice_id and not ctx.db.get(Voice, a.voice_id):
        a.voice_id = None
    from app.models import KnowledgeBase
    existing = [k for k in snap.get("knowledge_base_ids", []) if ctx.db.get(KnowledgeBase, k)]
    svc.set_knowledge_bases(ctx.db, a, existing)
    ctx.db.flush()
    svc.save_version(ctx.db, a, ctx.user.id, f"Restored version {version}")
    svc.sync_safely(ctx.db, a)
    if a.status == "active" and svc.activation_problems(ctx.db, a):
        a.status = "inactive"
    audit.record(ctx.db, "agent.version_restored", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="agent", target_id=a.id, details={"version": version}, request=request)
    ctx.db.commit()
    return svc.agent_out(ctx.db, a, detail=True)


class PreviewIn(BaseModel):
    text: str | None = Field(default=None, max_length=500)


@router.post("/{agent_id}/preview-greeting")
def preview_greeting(agent_id: str, body: PreviewIn, ctx: WorkspaceContext = Depends(VIEW)):
    a = _agent(ctx, agent_id)
    voice = ctx.db.get(Voice, a.voice_id) if a.voice_id else None
    text = (body.text or a.first_message or "").strip()
    if not voice or not text:
        raise AppError("Choose a voice and write a greeting first.", "validation_error", 422)
    try:
        audio = voice_api.preview_speech(voice.external_ref, text)
    except ProviderError as e:
        raise to_app_error(e)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


class TestIn(BaseModel):
    mode: Literal["voice", "text"] = "voice"


@router.post("/{agent_id}/test-session")
def test_session(agent_id: str, body: TestIn, request: Request, ctx: WorkspaceContext = Depends(PLACE)):
    """Short-lived browser connection for a voice or text test. The URL is signed and expires quickly;
    no API key reaches the browser."""
    a = _agent(ctx, agent_id)
    if not voice_ai.configured():
        raise AppError("Testing isn't available until the voice engine is enabled on this platform.",
                       "voice_ai_not_configured", 409)
    if a.sync_status != "synced" and not svc.sync_safely(ctx.db, a):
        ctx.db.commit()
        raise AppError(a.sync_error or "We couldn't prepare this agent for testing.", "agent_sync_failed", 502)
    try:
        url = agent_api.signed_url(a.external_ref)
    except ProviderError as e:
        raise to_app_error(e)
    s = AgentTestSession(agent_id=a.id, mode=body.mode, user_id=ctx.user.id)
    ctx.db.add(s)
    audit.record(ctx.db, "agent.test_started", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="agent", target_id=a.id, details={"mode": body.mode}, request=request)
    ctx.db.commit()
    return {"session_id": s.id, "connection_url": url, "mode": body.mode}


class TestResultIn(BaseModel):
    conversation_ref: str | None = Field(default=None, max_length=80)
    duration_seconds: int | None = Field(default=None, ge=0, le=7200)
    messages: int | None = Field(default=None, ge=0, le=5000)
    rating: Literal["good", "bad"] | None = None
    notes: str | None = Field(default=None, max_length=1000)


@router.post("/{agent_id}/test-session/{session_id}/result")
def test_result(agent_id: str, session_id: str, body: TestResultIn, ctx: WorkspaceContext = Depends(PLACE)):
    a = _agent(ctx, agent_id)
    s = ctx.db.get(AgentTestSession, session_id)
    if not s or s.agent_id != a.id:
        raise NotFound("Test session")
    s.external_ref = body.conversation_ref
    s.result = body.model_dump(exclude={"conversation_ref"}, exclude_none=True)
    ctx.db.commit()
    return {"message": "Test result saved."}
