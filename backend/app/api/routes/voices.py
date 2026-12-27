from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import WorkspaceContext, require_permission, require_super_admin
from app.core.db import get_db
from app.core.errors import AppError, NotFound
from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.errors import to_app_error
from app.integrations.voice_ai import client as voice_ai
from app.integrations.voice_ai import voices as voice_api
from app.models import Agent, Voice
from app.services import audit
from app.services import voices as svc
from app.services.agents import LANGUAGES, voice_out

router = APIRouter(prefix="/voices", tags=["voices"])
VIEW, MANAGE = require_permission("agents.view"), require_permission("agents.manage")

AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".webm": "audio/webm", ".ogg": "audio/ogg"}
MAX_SAMPLE_BYTES = 10 * 1024 * 1024
MAX_SAMPLES = 5


def _voice(ctx: WorkspaceContext, voice_id: str) -> Voice:
    v = ctx.db.get(Voice, voice_id)
    if not v or v.workspace_id not in (None, ctx.workspace_id):
        raise NotFound("Voice")
    return v


@router.get("")
def list_voices(ctx: WorkspaceContext = Depends(VIEW), q: str | None = Query(default=None, max_length=60),
                language: str | None = None, gender: str | None = None, category: str | None = None,
                page: int = Query(default=1, ge=1), page_size: int = Query(default=24, ge=1, le=100)):
    svc.ensure_catalogue(ctx.db, language)
    rows, total, provider_success = [], 0, False
    if voice_ai.configured() and category != "cloned":
        try:
            shared, _has_more, public_total = voice_api.search_shared(
                language=language, query=q.strip() if q else None, gender=gender,
                page=page - 1, page_size=page_size)
            provider_success = True
            public_rows = svc.upsert_shared_page(ctx.db, shared)
            local_rows = list(ctx.db.scalars(svc.visible_query(ctx.workspace_id)))
            extras = []
            needle = q.strip().lower() if q else None
            for voice in local_rows:
                labels = voice.labels or {}
                if labels.get("shared_owner_id"):
                    continue  # shared voices are already in the provider's paginated results
                if category == "library" and voice.is_cloned:
                    continue
                if needle and needle not in " ".join((voice.name, voice.description or "", voice.accent or "")).lower():
                    continue
                if language and language not in (labels.get("supported_languages") or [voice.language]):
                    continue
                if gender and (voice.gender or "") != gender:
                    continue
                extras.append(voice)
            extras.sort(key=lambda voice: (voice.is_cloned is False, voice.name.lower()))
            total = public_total + len(extras)
            start = (page - 1) * page_size
            if start + page_size > public_total:
                extras_start = max(0, start - public_total)
                extras_count = page_size - max(0, public_total - start)
                public_rows.extend(extras[extras_start:extras_start + extras_count])
            rows = public_rows
            ctx.db.commit()
        except ProviderError:
            ctx.db.rollback()
    if not rows and not provider_success:
        query = svc.visible_query(ctx.workspace_id)
        if q:
            like = f"%{q.strip()}%"
            query = query.where(or_(Voice.name.ilike(like), Voice.description.ilike(like), Voice.accent.ilike(like)))
        if gender:
            query = query.where(Voice.gender == gender)
        if category == "cloned":
            query = query.where(Voice.is_cloned.is_(True))
        elif category == "library":
            query = query.where(Voice.is_cloned.is_(False))
        cached = list(ctx.db.scalars(query.order_by(Voice.is_cloned.desc(), Voice.name)))
        if language:
            cached = [voice for voice in cached
                      if language in ((voice.labels or {}).get("supported_languages") or ([voice.language] if voice.language else []))]
        total = len(cached)
        rows = cached[(page - 1) * page_size:page * page_size]
    counts = svc.usage_counts(ctx.db, ctx.workspace_id)
    base = svc.visible_query(ctx.workspace_id).subquery()
    catalogue_languages = {x for x in ctx.db.scalars(select(base.c.language).distinct()) if x}
    for voice in ctx.db.scalars(svc.visible_query(ctx.workspace_id)):
        catalogue_languages.update((voice.labels or {}).get("supported_languages", []))
    facets = {"languages": sorted(catalogue_languages | set(LANGUAGES)),
              "genders": sorted(x for x in ctx.db.scalars(select(base.c.gender).distinct()) if x)}
    return {"items": [{**voice_out(v), "used_by_agents": counts.get(v.id, 0)} for v in rows],
            "total": total, "page": page, "page_size": page_size, "facets": facets,
            "engine_ready": voice_ai.configured()}


@router.get("/{voice_id}/preview")
def preview(voice_id: str, ctx: WorkspaceContext = Depends(VIEW)):
    v = _voice(ctx, voice_id)
    try:
        if v.preview_url:
            audio = voice_api.fetch_preview(v.preview_url)
        else:
            audio = voice_api.preview_speech(v.external_ref, "Hello! This is how I sound. How can I help you today?")
    except ProviderError as e:
        raise to_app_error(e)
    except ValueError:
        raise AppError("A preview isn't available for this voice.", "not_found", 404)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@router.post("/{voice_id}/speak")
def speak(voice_id: str, body: SpeakIn, ctx: WorkspaceContext = Depends(VIEW)):
    v = _voice(ctx, voice_id)
    try:
        audio = voice_api.preview_speech(v.external_ref, body.text)
    except ProviderError as e:
        raise to_app_error(e)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


def _check_sample(filename: str, data: bytes) -> str:
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext not in AUDIO_TYPES:
        raise AppError("Upload audio samples as MP3, WAV, M4A, WEBM or OGG.", "validation_error", 422)
    if len(data) > MAX_SAMPLE_BYTES:
        raise AppError("Each sample must be 10 MB or smaller.", "validation_error", 422)
    if len(data) < 10_000:
        raise AppError("A sample is too short. Upload at least 30 seconds of clear speech.", "validation_error", 422)
    head = data[:12]
    ok = (head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")) if ext == ".mp3" else \
         (head[:4] == b"RIFF" and head[8:12] == b"WAVE") if ext == ".wav" else \
         (head[4:8] == b"ftyp") if ext == ".m4a" else \
         (head[:4] == b"\x1a\x45\xdf\xa3") if ext == ".webm" else head[:4] == b"OggS"
    if not ok:
        raise AppError("One of the files doesn't look like a valid audio recording.", "validation_error", 422)
    return AUDIO_TYPES[ext]


@router.post("/clone", status_code=201)
async def clone(request: Request, name: str = Form(min_length=2, max_length=80),
                description: str | None = Form(default=None, max_length=300),
                consent: bool = Form(...), consent_name: str = Form(min_length=2, max_length=120),
                samples: list[UploadFile] = File(...), ctx: WorkspaceContext = Depends(MANAGE)):
    if not consent:
        raise AppError("You must confirm you have the speaker's permission to clone their voice.", "consent_required", 422,
                       {"fields": {"consent": "Consent is required."}})
    if not voice_ai.configured():
        raise AppError("Voice cloning isn't enabled on this platform yet.", "voice_ai_not_configured", 409)
    if not 1 <= len(samples) <= MAX_SAMPLES:
        raise AppError(f"Upload between 1 and {MAX_SAMPLES} audio samples.", "validation_error", 422)
    staged = []
    for f in samples:
        data = await f.read()
        staged.append((f.filename or "sample", data, _check_sample(f.filename or "", data)))
    try:
        r = voice_api.clone(name.strip(), staged, description)
    except ProviderError as e:
        raise to_app_error(e)
    now = utcnow()
    v = Voice(workspace_id=ctx.workspace_id, name=name.strip(), description=description, external_ref=r["ref"],
              is_cloned=True, category="cloned", consent_recorded_at=now,
              is_available=not r["requires_verification"], labels={"consent_by": consent_name.strip()[:60]})
    ctx.db.add(v)
    ctx.db.flush()
    audit.record(ctx.db, "voice.cloned", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="voice",
                 target_id=v.id, details={"name": v.name, "consent_by": consent_name.strip(), "samples": len(staged),
                                          "consent_at": now.isoformat()}, request=request)
    ctx.db.commit()
    out = voice_out(v)
    if r["requires_verification"]:
        out["notice"] = "This voice needs verification before it can be used. Our team will contact you."
    return out


@router.delete("/{voice_id}")
def delete_voice(voice_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    v = _voice(ctx, voice_id)
    if not v.is_cloned or v.workspace_id != ctx.workspace_id:
        raise AppError("Only your own cloned voices can be deleted.", "forbidden", 403)
    in_use = ctx.db.scalar(select(func.count()).select_from(Agent).where(Agent.voice_id == v.id))
    if in_use:
        raise AppError(f"This voice is used by {in_use} agent(s). Choose another voice for them first.", "conflict", 409)
    ref = v.external_ref
    try:
        voice_api.delete(ref)
    except ProviderError as e:
        if e.kind != "not_found":
            raise to_app_error(e)
    ctx.db.delete(v)
    audit.record(ctx.db, "voice.deleted", actor_id=ctx.user.id, workspace_id=ctx.workspace_id, target_type="voice",
                 target_id=voice_id, request=request)
    ctx.db.commit()
    return {"message": "Voice deleted."}


admin_router = APIRouter(prefix="/admin/voices", tags=["admin"])


@admin_router.post("/sync")
def admin_sync(request: Request, user=Depends(require_super_admin), db=Depends(get_db)):
    try:
        result = svc.sync_catalogue(db)
    except ProviderError as e:
        raise to_app_error(e)
    audit.record(db, "admin.voices_synced", actor_id=user.id, details=result, request=request)
    db.commit()
    return result
