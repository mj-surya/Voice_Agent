from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .base import UTCDateTime, Base, IdMixin, PreciseMoney, TenantScoped, TimestampMixin


class IntegrationCredential(IdMixin, TimestampMixin, Base):
    """Encrypted secrets. workspace_id NULL = platform-level credential. Never serialised to clients."""
    __tablename__ = "integration_credentials"
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # telephony|voice_ai|payments|email
    encrypted_payload: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str | None] = mapped_column(String(16))
    rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class TelephonyAccount(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "telephony_accounts"
    display_name: Mapped[str] = mapped_column(String(120), default="Business phone system")
    region: Mapped[str] = mapped_column(String(10), default="in")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|verified|failed|restricted|disconnected
    status_message: Mapped[str | None] = mapped_column(String(300))
    capabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    checks: Mapped[list] = mapped_column(JSON, default=list)
    credential_id: Mapped[str | None] = mapped_column(ForeignKey("integration_credentials.id", ondelete="SET NULL"))
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    routing_app_ref: Mapped[str | None] = mapped_column(String(40))  # ID of the customer's AI call flow (internal)


class PhoneNumber(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "phone_numbers"
    __table_args__ = (Index("uq_phone_numbers_e164_active", "e164", unique=True,
                            sqlite_where=text("status != 'released'"),
                            postgresql_where=text("status != 'released'")),)
    telephony_account_id: Mapped[str | None] = mapped_column(ForeignKey("telephony_accounts.id", ondelete="SET NULL"))
    e164: Mapped[str] = mapped_column(String(20), index=True)
    friendly_name: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    purchase_cost: Mapped[float | None] = mapped_column(PreciseMoney)
    monthly_rental_cost: Mapped[float | None] = mapped_column(PreciseMoney)
    cost_currency: Mapped[str | None] = mapped_column(String(3))
    can_inbound: Mapped[bool] = mapped_column(Boolean, default=True)
    can_outbound: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|active|inactive|released
    external_ref: Mapped[str | None] = mapped_column(String(80))
    voice_link_ref: Mapped[str | None] = mapped_column(String(80))  # number registered with the voice AI engine
    business_hours: Mapped[dict] = mapped_column(JSON, default=dict)
    after_hours_behavior: Mapped[str] = mapped_column(String(20), default="agent")  # agent|voicemail|forward|reject
    forward_to: Mapped[str | None] = mapped_column(String(20))
    routing_status: Mapped[str] = mapped_column(String(20), default="not_configured", server_default="not_configured")  # not_configured|ready|failed
    routing_error: Mapped[str | None] = mapped_column(String(300))
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class NumberAgentMapping(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "number_agent_mappings"
    __table_args__ = (UniqueConstraint("phone_number_id", "direction"),)
    phone_number_id: Mapped[str] = mapped_column(ForeignKey("phone_numbers.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(10), default="both")  # inbound|outbound|both
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
