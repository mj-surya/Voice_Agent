import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.integrations.base import ProviderError
from app.integrations.errors import friendly
from app.integrations.voice_ai import knowledge as kb_api
from app.models import Agent, KnowledgeBase, KnowledgeDocument, agent_knowledge_bases
from app.services import storage

log = logging.getLogger("auralink.knowledge")
MAX_ATTEMPTS = 3


def doc_out(d: KnowledgeDocument) -> dict:
    return {"id": d.id, "knowledge_base_id": d.knowledge_base_id, "name": d.name, "source_type": d.source_type,
            "source_url": d.source_url, "file_name": d.file_name, "size_bytes": d.size_bytes, "status": d.status,
            "error_message": d.error_message, "created_at": d.created_at, "updated_at": d.updated_at,
            "can_retry": d.status == "failed"}


def kb_out(db: Session, kb: KnowledgeBase) -> dict:
    docs = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.knowledge_base_id == kb.id)
                      .order_by(KnowledgeDocument.created_at.desc())).all()
    agent_rows = db.execute(select(Agent.id, Agent.name).join(agent_knowledge_bases, agent_knowledge_bases.c.agent_id == Agent.id)
                            .where(agent_knowledge_bases.c.knowledge_base_id == kb.id)).all()
    return {"id": kb.id, "name": kb.name, "description": kb.description, "created_at": kb.created_at,
            "documents": [doc_out(d) for d in docs],
            "counts": {s: sum(d.status == s for d in docs) for s in ("ready", "processing", "pending", "failed")},
            "agents": [{"id": a, "name": n} for a, n in agent_rows]}


def process(db: Session, doc: KnowledgeDocument) -> None:
    """Push one document to the voice AI engine. Updates status; never raises for provider failures."""
    doc.status, doc.attempts, doc.error_message = "processing", (doc.attempts or 0) + 1, None
    db.flush()
    try:
        if doc.source_type == "file":
            ref = kb_api.create_from_file(doc.file_name, storage.load(doc.storage_path), doc.mime_type, doc.name)
        elif doc.source_type == "url":
            ref = kb_api.create_from_url(doc.source_url, doc.name)
        else:
            ref = kb_api.create_from_text(doc.content_text or "", doc.name)
        doc.external_ref, doc.status = ref, "ready"
    except ProviderError as e:
        log.warning("knowledge doc %s failed: %s", doc.id, e)
        doc.status = "failed"
        doc.error_message = {
            "validation": "We couldn't read this source. For websites, check the page is public; for files, check they aren't password-protected or scanned images only.",
            "not_found": "The page couldn't be found. Check the address and try again.",
        }.get(e.kind, friendly(e))
    except (OSError, ValueError):
        doc.status, doc.error_message = "failed", "The uploaded file is no longer available. Please upload it again."
    doc.updated_at = utcnow()


def attached_agents(db: Session, kb_id: str) -> list[Agent]:
    return list(db.scalars(select(Agent).join(agent_knowledge_bases, agent_knowledge_bases.c.agent_id == Agent.id)
                           .where(agent_knowledge_bases.c.knowledge_base_id == kb_id)))


def ready_locators(db: Session, agent: Agent) -> list[dict]:
    docs = db.scalars(select(KnowledgeDocument).join(agent_knowledge_bases,
                                                     agent_knowledge_bases.c.knowledge_base_id == KnowledgeDocument.knowledge_base_id)
                      .where(agent_knowledge_bases.c.agent_id == agent.id, KnowledgeDocument.status == "ready",
                             KnowledgeDocument.external_ref.is_not(None))).all()
    return [kb_api.locator(d.external_ref, d.name, d.source_type) for d in docs]


def faq_to_text(items: list[dict]) -> str:
    return "\n\n".join(f"Q: {i['question'].strip()}\nA: {i['answer'].strip()}" for i in items)
