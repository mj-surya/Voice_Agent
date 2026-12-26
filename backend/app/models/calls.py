from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import UTCDateTime, Base, IdMixin, TenantScoped, TimestampMixin


class CallRecord(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "call_records"
    direction: Mapped[str] = mapped_column(String(10))  # inbound|outbound
    from_number: Mapped[str] = mapped_column(String(20))
    to_number: Mapped[str] = mapped_column(String(20))
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    phone_number_id: Mapped[str | None] = mapped_column(ForeignKey("phone_numbers.id", ondelete="SET NULL"), index=True)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|ringing|in_progress|completed|failed|busy|no_answer|cancelled
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    telephony_ref: Mapped[str | None] = mapped_column(String(80), unique=True)
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    initiated_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    purpose: Mapped[str | None] = mapped_column(String(20))  # test|manual|campaign|inbound
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Conversation(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "conversations"
    call_record_id: Mapped[str | None] = mapped_column(ForeignKey("call_records.id", ondelete="SET NULL"), index=True)
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    external_ref: Mapped[str | None] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="in_progress")
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    outcome: Mapped[str | None] = mapped_column(String(60))
    collected_data: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    provider_cost_amount: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    provider_cost_currency: Mapped[str | None] = mapped_column(String(3))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class ConversationTranscript(IdMixin, TenantScoped, Base):
    __tablename__ = "conversation_transcripts"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))  # agent|user
    message: Mapped[str] = mapped_column(Text)
    time_in_call_secs: Mapped[float | None] = mapped_column(Float)


class CallRecording(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "call_recordings"
    call_record_id: Mapped[str] = mapped_column(ForeignKey("call_records.id", ondelete="CASCADE"), index=True)
    storage_ref: Mapped[str] = mapped_column(String(500))  # internal storage path or provider ref; served via signed proxy
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)


class CallSummary(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "call_summaries"
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), unique=True)
    summary: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(200))
    sentiment: Mapped[str | None] = mapped_column(String(20))
    lead_qualification: Mapped[str | None] = mapped_column(String(40))
    follow_up_required: Mapped[bool] = mapped_column(Boolean, default=False)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)
