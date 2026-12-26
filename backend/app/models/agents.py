from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import UTCDateTime, Base, IdMixin, TenantScoped, TimestampMixin


class Voice(IdMixin, TimestampMixin, Base):
    """Voice catalogue. workspace_id NULL = platform catalogue entry; otherwise a workspace's own (e.g. cloned) voice.
    Not TenantScoped because catalogue rows are shared; access is filtered explicitly in the voice service."""
    __tablename__ = "voices"
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    language: Mapped[str | None] = mapped_column(String(16))
    gender: Mapped[str | None] = mapped_column(String(16))
    accent: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(String(300))
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    preview_url: Mapped[str | None] = mapped_column(String(500))
    external_ref: Mapped[str] = mapped_column(String(80), index=True)  # internal only
    is_cloned: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str | None] = mapped_column(String(30))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    consent_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Agent(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "agents"
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    purpose: Mapped[str | None] = mapped_column(String(200))
    template_key: Mapped[str | None] = mapped_column(String(40))
    language: Mapped[str] = mapped_column(String(16), default="en")
    voice_id: Mapped[str | None] = mapped_column(ForeignKey("voices.id", ondelete="SET NULL"))
    first_message: Mapped[str | None] = mapped_column(Text)
    system_prompt: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # personality, timeouts, advanced config
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|active|inactive
    send_email_report: Mapped[bool] = mapped_column(Boolean, default=False)
    external_ref: Mapped[str | None] = mapped_column(String(80), index=True)  # internal only
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    sync_status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")  # pending|synced|failed
    sync_error: Mapped[str | None] = mapped_column(String(300))
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AgentVersion(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version"),)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(200))


class KnowledgeBase(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "knowledge_bases"
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))


class KnowledgeDocument(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "knowledge_documents"
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(10))  # file|url|text|faq
    source_url: Mapped[str | None] = mapped_column(String(1000))
    file_name: Mapped[str | None] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    content_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|processing|ready|failed
    error_message: Mapped[str | None] = mapped_column(String(500))
    external_ref: Mapped[str | None] = mapped_column(String(80))
    storage_path: Mapped[str | None] = mapped_column(String(500))  # local copy kept for retries
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


agent_knowledge_bases = Table(
    "agent_knowledge_bases",
    Base.metadata,
    Column("agent_id", ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True),
    Column("knowledge_base_id", ForeignKey("knowledge_bases.id", ondelete="CASCADE"), primary_key=True),
)


class AgentTestSession(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "agent_test_sessions"
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(10))  # voice|text
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    external_ref: Mapped[str | None] = mapped_column(String(80))
    result: Mapped[dict] = mapped_column(JSON, default=dict)
