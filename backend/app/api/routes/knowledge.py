from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError, NotFound
from app.integrations.voice_ai import client as voice_ai
from app.models import KnowledgeBase, KnowledgeDocument
from app.models.base import new_id
from app.services import audit, files, storage
from app.services.knowledge import doc_out, faq_to_text, kb_out

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge"])
VIEW, MANAGE = require_permission("agents.view"), require_permission("knowledge.manage")


class KBIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class UrlIn(BaseModel):
    url: HttpUrl
    name: str | None = Field(default=None, max_length=200)


class TextIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    text: str = Field(min_length=20, max_length=200_000)


class FaqItem(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=1, max_length=4000)


class FaqIn(BaseModel):
    name: str = Field(default="Frequently asked questions", min_length=2, max_length=200)
    items: list[FaqItem] = Field(min_length=1, max_length=200)


def _kb(ctx: WorkspaceContext, kb_id: str) -> KnowledgeBase:
    kb = ctx.db.get(KnowledgeBase, kb_id)
    if not kb or kb.workspace_id != ctx.workspace_id:
        raise NotFound("Knowledge base")
    return kb


def _doc(ctx: WorkspaceContext, doc_id: str) -> KnowledgeDocument:
    d = ctx.db.get(KnowledgeDocument, doc_id)
    if not d or d.workspace_id != ctx.workspace_id:
        raise NotFound("Document")
    return d


def _require_engine():
    if not voice_ai.configured():
        raise AppError("Knowledge processing isn't enabled on this platform yet. Please contact support.",
                       "voice_ai_not_configured", 409)


def _enqueue(ctx: WorkspaceContext, docs: list[KnowledgeDocument]) -> None:
    ctx.db.commit()
    from app.workers.tasks import process_knowledge_document
    for d in docs:
        process_knowledge_document.delay(d.id)
    for d in docs:
        ctx.db.refresh(d)


@router.get("")
def list_kbs(ctx: WorkspaceContext = Depends(VIEW)):
    return [kb_out(ctx.db, kb) for kb in ctx.db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()))]


@router.post("", status_code=201)
def create_kb(body: KBIn, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = KnowledgeBase(name=body.name.strip(), description=body.description)
    ctx.db.add(kb)
    ctx.db.flush()
    audit.record(ctx.db, "knowledge.base_created", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="knowledge_base", target_id=kb.id, request=request)
    ctx.db.commit()
    return kb_out(ctx.db, kb)


@router.get("/{kb_id}")
def get_kb(kb_id: str, ctx: WorkspaceContext = Depends(VIEW)):
    return kb_out(ctx.db, _kb(ctx, kb_id))


@router.patch("/{kb_id}")
def update_kb(kb_id: str, body: KBIn, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    kb.name, kb.description = body.name.strip(), body.description
    ctx.db.commit()
    return kb_out(ctx.db, kb)


@router.delete("/{kb_id}")
def delete_kb(kb_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    from app.services import agents as agent_svc
    from app.services.knowledge import attached_agents
    affected = attached_agents(ctx.db, kb.id)
    docs = ctx.db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.knowledge_base_id == kb.id)).all()
    refs = [d.external_ref for d in docs if d.external_ref]
    for d in docs:
        storage.delete(d.storage_path)
    ctx.db.delete(kb)
    ctx.db.flush()
    for a in affected:  # detach from agents first so the engine no longer references the documents
        agent_svc.sync_safely(ctx.db, a)
    _delete_remote(refs)
    audit.record(ctx.db, "knowledge.base_deleted", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="knowledge_base", target_id=kb_id, details={"documents": len(docs)}, request=request)
    ctx.db.commit()
    return {"message": "Knowledge base deleted."}


def _delete_remote(refs: list[str]) -> None:
    from app.integrations.base import ProviderError
    from app.integrations.voice_ai import knowledge as kb_api
    for r in refs:
        try:
            kb_api.delete(r)
        except ProviderError:
            pass  # orphaned remote docs are harmless; logged by the client


@router.post("/{kb_id}/documents/files", status_code=201)
async def upload_files(kb_id: str, request: Request, files_: list[UploadFile] = File(alias="files"),
                       ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    _require_engine()
    if not files_ or len(files_) > files.MAX_FILES_PER_REQUEST:
        raise AppError(f"Upload between 1 and {files.MAX_FILES_PER_REQUEST} files at a time.", "validation_error", 422)
    staged = []
    for f in files_:  # validate everything before storing anything
        data = await f.read()
        ext, mime = files.validate(f.filename or "", data)
        staged.append((f.filename, data, ext, mime))
        if sum(len(x[1]) for x in staged) > files.MAX_REQUEST_BYTES:
            raise AppError("These files are too large to upload together (50 MB total). Upload them in smaller batches.",
                           "validation_error", 422)
    docs = []
    for filename, data, ext, mime in staged:
        doc_id = new_id()
        path = storage.save(ctx.workspace_id, f"{doc_id}{ext}", data)
        d = KnowledgeDocument(id=doc_id, knowledge_base_id=kb.id, name=filename.rsplit(".", 1)[0][:200], source_type="file",
                              file_name=filename[:255], mime_type=mime, size_bytes=len(data), storage_path=path)
        ctx.db.add(d)
        docs.append(d)
    audit.record(ctx.db, "knowledge.files_uploaded", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="knowledge_base", target_id=kb.id, details={"count": len(docs)}, request=request)
    _enqueue(ctx, docs)
    return [doc_out(d) for d in docs]


@router.post("/{kb_id}/documents/url", status_code=201)
def add_url(kb_id: str, body: UrlIn, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    _require_engine()
    url = str(body.url)
    if not url.startswith(("https://", "http://")):
        raise AppError("Enter a website address starting with https://", "validation_error", 422)
    d = KnowledgeDocument(knowledge_base_id=kb.id, name=(body.name or url)[:200], source_type="url", source_url=url)
    ctx.db.add(d)
    _enqueue(ctx, [d])
    return doc_out(d)


@router.post("/{kb_id}/documents/text", status_code=201)
def add_text(kb_id: str, body: TextIn, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    _require_engine()
    d = KnowledgeDocument(knowledge_base_id=kb.id, name=body.name, source_type="text", content_text=body.text,
                          size_bytes=len(body.text.encode()))
    ctx.db.add(d)
    _enqueue(ctx, [d])
    return doc_out(d)


@router.post("/{kb_id}/documents/faq", status_code=201)
def add_faq(kb_id: str, body: FaqIn, ctx: WorkspaceContext = Depends(MANAGE)):
    kb = _kb(ctx, kb_id)
    _require_engine()
    text = faq_to_text([i.model_dump() for i in body.items])
    d = KnowledgeDocument(knowledge_base_id=kb.id, name=body.name, source_type="faq", content_text=text,
                          size_bytes=len(text.encode()))
    ctx.db.add(d)
    _enqueue(ctx, [d])
    return doc_out(d)


@router.post("/documents/{doc_id}/retry")
def retry(doc_id: str, ctx: WorkspaceContext = Depends(MANAGE)):
    d = _doc(ctx, doc_id)
    if d.status != "failed":
        raise AppError("Only failed documents can be retried.", "conflict", 409)
    _require_engine()
    d.status = "pending"
    _enqueue(ctx, [d])
    return doc_out(d)


@router.put("/documents/{doc_id}")
def update_text_doc(doc_id: str, body: TextIn, ctx: WorkspaceContext = Depends(MANAGE)):
    """Text/FAQ sources are replaced: a new upstream document is created and the old one removed."""
    d = _doc(ctx, doc_id)
    if d.source_type not in ("text", "faq"):
        raise AppError("Only text sources can be edited. Upload a new file or URL instead.", "conflict", 409)
    _require_engine()
    old = d.external_ref
    d.name, d.content_text, d.status, d.external_ref, d.size_bytes = body.name, body.text, "pending", None, len(body.text.encode())
    _enqueue(ctx, [d])
    if old:
        _delete_remote([old])
    return doc_out(d)


@router.delete("/documents/{doc_id}")
def delete_doc(doc_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    d = _doc(ctx, doc_id)
    from app.services import agents as agent_svc
    from app.services.knowledge import attached_agents
    ref, kb_id = d.external_ref, d.knowledge_base_id
    storage.delete(d.storage_path)
    ctx.db.delete(d)
    ctx.db.flush()
    for a in attached_agents(ctx.db, kb_id):
        agent_svc.sync_safely(ctx.db, a)
    if ref:
        _delete_remote([ref])
    audit.record(ctx.db, "knowledge.document_deleted", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="knowledge_document", target_id=doc_id, request=request)
    ctx.db.commit()
    return {"message": "Document deleted."}
